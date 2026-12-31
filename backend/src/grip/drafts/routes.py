"""The drafts that people write a request in, and the connection over which they type (GDR 0035)."""

import asyncio
import logging
import uuid
from datetime import datetime
from functools import partial
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pycrdt import YMessageType, YSyncMessageType, write_message
from pydantic import AfterValidator, StringConstraints
from sqlalchemy import ColumnElement, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from starlette.websockets import WebSocket, WebSocketDisconnect

from grip.access import DataClass, Permission
from grip.access.routes import Requires
from grip.answers import Answer
from grip.db import Database
from grip.db.models import Draft, Person, TypedText
from grip.drafts import rooms, sent
from grip.drafts.document import IncompleteError, MalformedError, Reader, new_document
from grip.drafts.rooms import GONE, TYPES, Member, Room
from grip.drafts.workers import Workers
from grip.recording import Entered, Key, Recorded, readable_text
from grip.regelhet.errors import RegelHetError
from grip.sessions import SignedIn

router = APIRouter()
log = logging.getLogger(__name__)

OTHER_KEY = "Deze sleutel hoort bij iets anders. Er is nu niets vastgelegd."
ASKS = Depends(Requires(Permission.REQUEST_EXPENSE))


class NewDraft(Entered):
    omschrijving: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000), AfterValidator(readable_text)
    ]


class DraftAnswer(Answer):
    id: Annotated[str, DataClass.BASIC]
    omschrijving: Annotated[str, DataClass.BASIC]
    aangemaakt_door_naam: Annotated[str | None, DataClass.BASIC]
    aangemaakt_op: Annotated[datetime, DataClass.BASIC]
    # The text does not change any more, and the request was not recorded. Sending it again finishes it.
    vastgezet: Annotated[bool, DataClass.BASIC]


def _drafts(request: Request, database: Session, *which: ColumnElement[bool]) -> list[DraftAnswer]:
    """Those that are no request yet, the newest first."""
    query = (
        select(Draft.id, Draft.description, Person.name, Draft.made_at, Draft.fixed_at.is_not(None))
        .join(Person, Person.id == Draft.made_by)
        .where(*which)
        .order_by(Draft.made_at.desc(), Draft.id)
    )
    rows = database.execute(query).all()
    # RegelHet can take a while, and others need the connection.
    database.commit()
    fixed_ones = [row[0] for row in rows if row[4]]
    try:
        requests = sent(request.app, fixed_ones)
    except RegelHetError as error:
        # The other drafts have nothing to do with it, so the list goes on, with the fixed ones that can be unsent.
        log.warning("Whether a draft was sent is not known: %s", type(error).__name__)
        requests = {one for one in fixed_ones if str(one) in request.app.state.sent_drafts}
    return [
        DraftAnswer(
            id=str(identifier), omschrijving=text, aangemaakt_door_naam=name, aangemaakt_op=made_at, vastgezet=fixed
        )
        for identifier, text, name, made_at, fixed in rows
        if identifier not in requests
    ]


@router.get("/concepten", summary="De aanvragen die nog niet verstuurd zijn", dependencies=[ASKS])
def read_drafts(request: Request, database: Database) -> list[DraftAnswer]:
    return _drafts(request, database)


@router.get("/concepten/{id}", summary="Een aanvraag die nog niet verstuurd is", dependencies=[ASKS])
def read_draft(id: uuid.UUID, request: Request, database: Database) -> DraftAnswer:
    for draft in _drafts(request, database, Draft.id == id):
        return draft
    raise HTTPException(404, GONE)


@router.post("/concepten", status_code=201, summary="Begin een aanvraag")
def begin_draft(new: NewDraft, key: Key, database: Database, person: Annotated[SignedIn, ASKS]) -> Recorded:
    # The key becomes the identifier, so the same request again finds the draft that it made. A claim has the identifier
    # of its text, also while it is being recorded.
    if database.get(Draft, key) is None and database.get(TypedText, key) is not None:
        raise HTTPException(409, OTHER_KEY)
    row = {"id": key, "description": new.omschrijving, "made_by": person.person_id, "document": new_document()}
    database.execute(insert(Draft).values(row).on_conflict_do_nothing())
    if database.get_one(Draft, key).description != new.omschrijving:
        raise HTTPException(409, OTHER_KEY)
    return Recorded(id=str(key))


@router.delete("/concepten/{id}", status_code=204, summary="Gooi een aanvraag weg die nog niet verstuurd is")
def throw_away_draft(id: uuid.UUID, request: Request, _person: Annotated[SignedIn, ASKS]) -> None:
    # A transaction of its own, so the draft is really gone when the others hear it.
    with Session(request.app.state.engine_beside) as database, database.begin():
        draft = database.get(Draft, id, with_for_update=True)
        if draft is None:
            raise HTTPException(404, GONE)
        if draft.fixed_at is not None:
            raise HTTPException(409, "Deze aanvraag wordt al verstuurd, en kan niet meer weg.")
        database.delete(draft)
    request.app.state.rooms.close(id, HTTPException(404, GONE))


@router.websocket("/concepten/{id}/document")
async def type_together(
    id: uuid.UUID, socket: WebSocket, person: Annotated[SignedIn, Depends(TYPES)], persoon: uuid.UUID | None = None
) -> None:
    # Another tab can sign in as someone else, and what was typed here before is not of that person.
    if persoon not in (None, person.person_id):
        raise HTTPException(401, "Er is nu iemand anders ingelogd.")
    with socket.app.state.rooms.place(id, socket, person) as (room, member):
        await socket.accept()
        tasks = [asyncio.create_task(work(room, member)) for work in (_listen, _talk, _keep_checking)]
        try:
            await asyncio.wait([*tasks, member.end], return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.wait(tasks)
        if member.end.done():
            raise member.end.result()
        for error in (task.exception() for task in tasks if not task.cancelled()):
            if isinstance(error, MalformedError):
                raise HTTPException(400, "Dit bericht is niet te lezen.")
            if error is not None and not isinstance(error, WebSocketDisconnect):
                raise error


async def _listen(room: Room, member: Member) -> None:
    try:
        await _ask_what_is_missing(room, member)
    except HTTPException as error:
        if error.status_code == 409:
            await _show_fixed(room, member)
        raise
    for other in room.who_is_here(member):
        member.show(other)
    while (message := await member.socket.receive())["type"] != "websocket.disconnect":
        data = message.get("bytes")
        if data is None:
            raise MalformedError
        if len(data) > rooms.LARGEST_MESSAGE:
            raise HTTPException(413, "Dit bericht is te groot.")
        await member.wait_for_its_turn(len(data))
        await _handle(room, member, data)


def _sync(step: YSyncMessageType, content: bytes) -> bytes:
    return bytes([YMessageType.SYNC, step]) + write_message(content)


async def _handle(room: Room, member: Member, data: bytes) -> None:
    """One message as y-websocket sends it."""
    reader = Reader(data)
    match reader.number():
        case YMessageType.SYNC:
            step, content = reader.number(), reader.content()
            reader.end()
            if step == YSyncMessageType.SYNC_STEP1:
                state = await room.store(member)
                [update] = await _ask(room, member, "missing", state, content)
                member.send(_sync(YSyncMessageType.SYNC_STEP2, update))
            elif step in (YSyncMessageType.SYNC_STEP2, YSyncMessageType.SYNC_UPDATE):
                try:
                    await room.store(member, content)
                except IncompleteError:
                    await _ask_what_is_missing(room, member)
            else:
                raise MalformedError
        case YMessageType.AWARENESS:
            said = reader.content()
            reader.end()
            room.hear_presence(member, said)
        case _:
            raise MalformedError


async def _ask_what_is_missing(room: Room, member: Member) -> None:
    """Also a check of who is typing, and of whether the draft is still there."""
    state = await room.store(member)
    [vector] = await _ask(room, member, "vector", state)
    member.send(_sync(YSyncMessageType.SYNC_STEP1, vector))


async def _ask(room: Room, member: Member, work: str, *fields: bytes) -> list[bytes]:
    workers: Workers = member.socket.app.state.workers
    return await run_in_threadpool(partial(workers.ask, about=member.about(room.draft_id)), work, *fields)


async def _show_fixed(room: Room, member: Member) -> None:
    """The text of a request that was not recorded yet. After that the request has it, for who may read it there."""
    try:
        requests = await run_in_threadpool(sent, member.socket.app, [room.draft_id])
    except RegelHetError as error:
        log.warning("Whether a draft was sent is not known: %s", type(error).__name__)
        return
    if room.draft_id not in requests and room.state is not None:
        await member.socket.send_bytes(_sync(YSyncMessageType.SYNC_STEP2, room.state))


async def _talk(_room: Room, member: Member) -> None:
    while True:
        await member.socket.send_bytes(await member.next())


async def _keep_checking(room: Room, member: Member) -> None:
    while True:
        await asyncio.sleep(rooms.CHECK)
        await _ask_what_is_missing(room, member)
