"""The drafts that people write a request in, and the connection over which they type (GDR 0035)."""

import asyncio
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pycrdt import YMessageType, YSyncMessageType, write_message
from pydantic import AfterValidator, StringConstraints
from sqlalchemy import Select, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from starlette.websockets import WebSocket, WebSocketDisconnect

from grip.access import DataClass, Permission
from grip.access.routes import Requires
from grip.answers import Answer
from grip.db import Database
from grip.db.models import Draft, Person, TypedText
from grip.drafts import rooms
from grip.drafts.document import IncompleteError, MalformedError, Reader, new_document
from grip.drafts.rooms import GONE, TYPES, Member, Room
from grip.drafts.workers import Workers
from grip.recording import Entered, Key, Recorded, readable_text
from grip.sessions import SignedIn

router = APIRouter()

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


def _drafts() -> Select[uuid.UUID, str, str | None, datetime]:
    """Those that can still be typed in, the newest first."""
    return (
        select(Draft.id, Draft.description, Person.name, Draft.made_at)
        .join(Person, Person.id == Draft.made_by)
        .where(Draft.fixed_at.is_(None))
        .order_by(Draft.made_at.desc(), Draft.id)
    )


def _as_answer(identifier: uuid.UUID, description: str, name: str | None, made_at: datetime) -> DraftAnswer:
    return DraftAnswer(id=str(identifier), omschrijving=description, aangemaakt_door_naam=name, aangemaakt_op=made_at)


@router.get("/concepten", summary="De aanvragen die nog niet verstuurd zijn", dependencies=[ASKS])
def read_drafts(database: Database) -> list[DraftAnswer]:
    return [_as_answer(*row) for row in database.execute(_drafts())]


@router.get("/concepten/{id}", summary="Een aanvraag die nog niet verstuurd is", dependencies=[ASKS])
def read_draft(id: uuid.UUID, database: Database) -> DraftAnswer:
    row = database.execute(_drafts().where(Draft.id == id)).one_or_none()
    if row is None:
        raise HTTPException(404, GONE)
    return _as_answer(*row)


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
            raise HTTPException(409, "Deze aanvraag is al verstuurd.")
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
    await _ask_what_is_missing(room, member)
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
                [update] = await _ask(member, "missing", state, content)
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
    [vector] = await _ask(member, "vector", state)
    member.send(_sync(YSyncMessageType.SYNC_STEP1, vector))


async def _ask(member: Member, work: str, *fields: bytes) -> list[bytes]:
    workers: Workers = member.socket.app.state.workers
    return await run_in_threadpool(workers.ask, work, *fields)


async def _talk(_room: Room, member: Member) -> None:
    while True:
        await member.socket.send_bytes(await member.next())


async def _keep_checking(room: Room, member: Member) -> None:
    while True:
        await asyncio.sleep(rooms.CHECK)
        await _ask_what_is_missing(room, member)
