"""Tells an open screen that something was recorded, and never what (GDR 0032)."""

import asyncio
import uuid
from collections.abc import AsyncGenerator, AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.sse import EventSourceResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from grip.access import DataClass, Permission
from grip.access.routes import Requires
from grip.answers import Answer
from grip.regelhet.client import RegelHet
from grip.sessions import SignedIn, signed_in

router = APIRouter()

READS_BUDGET = Requires(Permission.READ_BUDGET)
# How many streams one server keeps open, and how many of those for one person.
AT_ONCE = 100
FOR_ONE_PERSON = 10
# In seconds: how often a stream looks for something new, and how often it checks who follows and says that it is there.
LOOK = 1.0
CHECK = 30.0
# In seconds, between one screen and the next. The overview makes RegelHet compute a year three times.
APART = 3.0


class Signal(Answer):
    # Another value than before means that something was recorded. The value itself is random.
    stand: Annotated[str, DataClass.BASIC]


class Streams:
    """The open streams of a server, and which of them wait to give a signal."""

    def __init__(self) -> None:
        self.open: dict[object, uuid.UUID] = {}
        self._waiting: list[object] = []
        self._free = 0.0

    def wait(self, stream: object, now: float) -> float:
        """How long until its turn. Every screen makes RegelHet compute, so they go one after another."""
        if stream not in self._waiting:
            self._waiting.append(stream)
        return max(0, self._free - now) + APART * self._waiting.index(stream)

    def take_turn(self, stream: object, now: float) -> None:
        self._waiting.remove(stream)
        self._free = now + APART

    def close(self, stream: object) -> None:
        """Whoever waits behind it moves up."""
        del self.open[stream]
        if stream in self._waiting:
            self._waiting.remove(stream)


async def follow(request: Request, reader: Annotated[SignedIn, Depends(READS_BUDGET)]) -> AsyncGenerator[object]:
    """A place among the open streams."""
    streams: Streams = request.app.state.streams
    people = list(streams.open.values())
    if len(people) >= AT_ONCE or people.count(reader.person_id) >= FOR_ONE_PERSON:
        raise HTTPException(503, "Er kijken nu te veel schermen mee. Probeer het straks opnieuw.")
    this = object()
    streams.open[this] = reader.person_id
    try:
        yield this
    finally:
        streams.close(this)


def may_still_follow(request: Request) -> bool:
    try:
        with Session(request.app.state.engine) as database:
            READS_BUDGET(signed_in(request, database))
    # Whoever cannot be checked gets nothing. The browser opens a new stream, which is checked as usual.
    except HTTPException, SQLAlchemyError:
        return False
    return True


# The permission comes first, so nobody without it takes a place.
@router.get("/gebeurtenissen", summary="Een seintje als er iets is vastgelegd", response_class=EventSourceResponse)
async def signal_changes(
    request: Request,
    _reader: Annotated[SignedIn, Depends(READS_BUDGET)],
    this: Annotated[object, Depends(follow)],
    stand: Annotated[
        str | None, Query(max_length=20, description="De stand die een scherm al heeft, na een verbroken verbinding")
    ] = None,
) -> AsyncIterator[Signal]:
    regelhet: RegelHet = request.app.state.regelhet
    streams: Streams = request.app.state.streams
    clock = asyncio.get_running_loop()
    # A screen that comes back takes its turn too, because after a restart they all come back at once.
    sent = stand or regelhet.latest_change
    while True:
        yield Signal(stand=sent)
        check = clock.time() + CHECK
        its_turn = False
        while not its_turn and clock.time() < check:
            wait = LOOK if regelhet.latest_change == sent else streams.wait(this, clock.time())
            if wait > 0:
                await asyncio.sleep(min(wait, LOOK))
            else:
                streams.take_turn(this, clock.time())
                its_turn = True
        if not await run_in_threadpool(may_still_follow, request):
            return
        if its_turn:
            sent = regelhet.latest_change
