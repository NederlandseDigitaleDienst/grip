"""The open connections to a draft, over which people type in one text at the same time (GDR 0035).

What someone types is in the database before anyone else sees it. So a crash loses nothing that others saw, and two
servers never lose a letter: each merges into what is stored, one after another.
"""

import asyncio
import json
import logging
import time
import uuid
from collections.abc import Generator, Iterable, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass

from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool
from pycrdt import create_awareness_message, create_update_message, write_var_uint
from sqlalchemy import Engine, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.websockets import WebSocket

from grip.access import Permission
from grip.access.routes import RequiresOnSocket
from grip.db.models import Draft
from grip.drafts.document import (
    LARGEST_DOCUMENT,
    IncompleteError,
    MalformedError,
    Reader,
    TooLargeError,
)
from grip.drafts.workers import Workers
from grip.sessions import SignedIn

TYPES = RequiresOnSocket(Permission.REQUEST_EXPENSE)
# How many connections one server keeps open, and how many of those for one person.
AT_ONCE = 100
FOR_ONE_PERSON = 10
# In seconds, how often a connection is checked. The server says something then, so a screen knows that it is there.
CHECK = 30.0
# How many messages a second someone can keep sending, and how many at once. Who sends more waits.
RATE = 40
AT_FIRST = 200
# In bytes. A message with more counts for more than one.
SIZE = 10_000
LARGEST_MESSAGE = LARGEST_DOCUMENT + 100
# How many messages wait for someone with a slow connection before it is closed, and how many bytes.
WAITING = 200
WAITING_SIZE = 4 * LARGEST_DOCUMENT
# In seconds. Who comes after this in one turn goes in the next, so the lock on a draft does not last.
TURN = 0.5

GONE = "Dit concept is er niet meer."
FIXED = "Deze toelichting is al verstuurd en verandert niet meer."
NOTHING = b"\x00\x00"

log = logging.getLogger(__name__)


class Member:
    """One open connection."""

    def __init__(self, socket: WebSocket, person: SignedIn) -> None:
        self.socket, self.person = socket, person
        self._outgoing: asyncio.Queue[bytes | int] = asyncio.Queue(WAITING)
        self._waiting = 0
        # What to say about who else is looking, for each tab only the last. The queue holds the number of the tab.
        self._presences: dict[int, bytes] = {}
        # Why it has to end, when someone else decides that.
        self.end: asyncio.Future[HTTPException] = asyncio.get_running_loop().create_future()
        # Which tab this is, as Yjs numbers them, and what it said last about being there.
        self.tab: int | None = None
        self.clock = 0
        self.present = False
        self._free = 0.0

    def about(self, draft_id: uuid.UUID) -> str:
        """For the log, which never has a name or a text."""
        return f"draft {draft_id} of person {self.person.person_id}"

    def leave(self, reason: HTTPException) -> None:
        if not self.end.done():
            self.end.set_result(reason)

    def send(self, message: bytes) -> None:
        self._waiting += len(message)
        self._put(message)

    def show(self, other: Member) -> None:
        """Tell whether someone else is looking."""
        tab = other.tab or 0
        known = tab in self._presences
        self._presences[tab] = other.presence()
        if not known:
            self._put(tab)

    def _put(self, message: bytes | int) -> None:
        # It comes back and gets the whole text.
        if self._outgoing.full() or self._waiting > WAITING_SIZE:
            self.leave(HTTPException(503, "De verbinding is te langzaam."))
        else:
            self._outgoing.put_nowait(message)

    async def next(self) -> bytes:
        message = await self._outgoing.get()
        if isinstance(message, int):
            return self._presences.pop(message)
        self._waiting -= len(message)
        return message

    async def wait_for_its_turn(self, size: int) -> None:
        now = asyncio.get_running_loop().time()
        self._free = max(self._free, now - AT_FIRST / RATE) + (1 + size / SIZE) / RATE
        if self._free > now:
            await asyncio.sleep(self._free - now)

    def presence(self) -> bytes:
        """Whether this person is looking. The name comes from the session, and nothing from who sent it."""
        state = {"persoon": str(self.person.person_id), "naam": self.person.name} if self.present else None
        said = json.dumps(state, ensure_ascii=False).encode()
        tab = b"".join(write_var_uint(number) for number in (1, self.tab or 0, self.clock, len(said)))
        return create_awareness_message(tab + said)


@dataclass(frozen=True)
class Asked:
    """What someone typed, or nothing for who only wants to know what is stored."""

    member: Member
    update: bytes
    answer: asyncio.Future[bytes]


@dataclass(frozen=True)
class Outcome:
    state: bytes
    # What another server stored in the meantime.
    missed: bytes
    # What the others have to hear, or why it was refused. For each that asked, as far as this turn came.
    results: Sequence[bytes | Exception]


def store(
    engine: Engine, workers: Workers, draft_id: uuid.UUID, known: bytes | None, asked: Sequence[Asked]
) -> Outcome:
    """Merge into what is stored, under a lock on the row, for everyone who may still type in it."""
    with workers.one() as worker, Session(engine) as database, database.begin():
        query = select(Draft.document, Draft.fixed_at).where(Draft.id == draft_id).with_for_update()
        found = database.execute(query).one_or_none()
        stored = state = NOTHING if found is None else found.document
        results: list[bytes | Exception] = []
        start = time.monotonic()
        for one in asked:
            if results and time.monotonic() - start > TURN:
                break
            try:
                TYPES.check(one.member.socket, database)
                if found is None:
                    raise HTTPException(404, GONE)
                if found.fixed_at is not None:
                    raise HTTPException(409, FIXED)
                before, said = state, NOTHING
                if one.update != NOTHING:
                    state, said = worker.ask("merge", state, one.update, about=one.member.about(draft_id))
                results.append(NOTHING if state == before else said)
            except TooLargeError:
                results.append(HTTPException(413, "Deze toelichting is te lang."))
            except (HTTPException, IncompleteError, MalformedError) as error:
                results.append(error)
        if state != stored:
            database.execute(update(Draft).where(Draft.id == draft_id).values(document=state))
    missed = (
        NOTHING
        if known is None or known == stored
        else workers.ask("newer", stored, known, about=f"draft {draft_id}")[0]
    )
    return Outcome(state, missed, results)


class Room:
    """Everyone who has one draft open on this server."""

    def __init__(self, engine: Engine, workers: Workers, draft_id: uuid.UUID) -> None:
        self.members: list[Member] = []
        self._engine, self._workers, self._draft_id = engine, workers, draft_id
        # What was in the database when this server last looked.
        self._state: bytes | None = None
        self._asked: list[Asked] = []
        self._storing: asyncio.Task[None] | None = None

    def tell(self, message: bytes, besides: Member | None = None) -> None:
        for member in self.members:
            if member is not besides:
                member.send(message)

    async def store(self, member: Member, typed: bytes = NOTHING) -> bytes:
        """Store what someone typed, tell the others, and give what is stored after that.

        A task of its own does it, because what this waits for can end while others wait for the same.
        """
        answer: asyncio.Future[bytes] = asyncio.get_running_loop().create_future()
        self._asked.append(Asked(member, typed, answer))
        if self._storing is None:
            self._storing = asyncio.create_task(self._store_all())
        return await answer

    async def _store_all(self) -> None:
        while self._asked:
            # Whatever comes while the database works goes together in the next turn.
            asked, self._asked = self._asked, []
            try:
                outcome = await run_in_threadpool(
                    store, self._engine, self._workers, self._draft_id, self._state, asked
                )
            except Exception as error:
                if isinstance(error, SQLAlchemyError):
                    log.error("A draft could not be stored: %s", type(error).__name__)
                    error = HTTPException(503, "Grip kan dit nu niet bewaren.")
                _answer(asked, [error] * len(asked), NOTHING)
                continue
            self._state = outcome.state
            done = len(outcome.results)
            asked, self._asked = asked[:done], asked[done:] + self._asked
            for typed, by in zip(
                (outcome.missed, *outcome.results), (None, *(one.member for one in asked)), strict=True
            ):
                if isinstance(typed, bytes) and typed != NOTHING:
                    self.tell(create_update_message(typed), besides=by)
            _answer(asked, outcome.results, outcome.state)
        self._storing = None

    def hear_presence(self, member: Member, said: bytes) -> None:
        """Tell the others that this person is looking. What a tab says about another tab is left out."""
        reader = Reader(said)
        entries = [(reader.number(), reader.number(), reader.content()) for _ in range(reader.count())]
        reader.end()
        others = {one.tab for one in self.members if one.person.person_id != member.person.person_id}
        for tab, clock, state in entries:
            if member.tab is None and tab not in others:
                member.tab = tab
            if tab == member.tab:
                member.clock, member.present = clock, state != b"null"
                self.show(member)
                return

    def show(self, member: Member) -> None:
        for one in self.members:
            if one is not member:
                one.show(member)

    def who_is_here(self, asker: Member) -> Iterable[Member]:
        return [one for one in self.members if one is not asker and one.present]

    def left(self, member: Member) -> None:
        self.members.remove(member)
        # A tab that lost its connection can be back before the server knows that it was gone.
        if member.present and member.tab not in {one.tab for one in self.members}:
            member.present = False
            self.show(member)


def _answer(asked: Sequence[Asked], results: Sequence[bytes | Exception], state: bytes) -> None:
    for one, result in zip(asked, results, strict=True):
        # Who asked can have left.
        if one.answer.done():
            continue
        if isinstance(result, Exception):
            one.answer.set_exception(result)
        else:
            one.answer.set_result(state)


class Rooms:
    """The drafts that are open on this server."""

    def __init__(self, engine: Engine, workers: Workers) -> None:
        self._engine, self._workers = engine, workers
        self._open: dict[uuid.UUID, Room] = {}
        self._loop: asyncio.AbstractEventLoop | None = None

    def connections(self) -> list[Member]:
        return [member for room in self._open.values() for member in room.members]

    @contextmanager
    def place(self, draft_id: uuid.UUID, socket: WebSocket, person: SignedIn) -> Generator[tuple[Room, Member]]:
        people = [member.person.person_id for member in self.connections()]
        if len(people) >= AT_ONCE or people.count(person.person_id) >= FOR_ONE_PERSON:
            raise HTTPException(503, "Er staan nu te veel teksten open. Probeer het straks opnieuw.")
        self._loop = asyncio.get_running_loop()
        room = self._open.setdefault(draft_id, Room(self._engine, self._workers, draft_id))
        member = Member(socket, person)
        room.members.append(member)
        try:
            yield room, member
        finally:
            room.left(member)
            if not room.members and self._open.get(draft_id) is room:
                del self._open[draft_id]

    def close(self, draft_id: uuid.UUID, reason: HTTPException) -> None:
        """End every connection to a draft on this server, from any thread. Other servers find out by themselves."""

        def leave() -> None:
            for member in self._open[draft_id].members if draft_id in self._open else ():
                member.leave(reason)

        # Nobody ever had one open, or the server is stopping.
        if self._loop is not None:
            with suppress(RuntimeError):
                self._loop.call_soon_threadsafe(leave)
