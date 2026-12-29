"""An open screen hears that something was recorded, over a real connection to a real server (GDR 0032)."""

import json
import time
import uuid
from collections.abc import Generator, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from itertools import count, pairwise
from threading import Event, Thread
from typing import Any

import httpx2
import pytest
import regelhet_client
import uvicorn
from everyone import BO, MEES, TESS, TOON, ZITA
from fastapi import FastAPI
from fastapi.testclient import TestClient
from recorder import Recorder
from scratch_database import scratch_database
from sqlalchemy import create_engine, func, insert, update
from sqlalchemy.orm import Session

from grip import live
from grip.app import create_app
from grip.db.models import RoleGrant, SignInSession
from grip.example_instance.setup import MINISTRY
from grip.settings import Settings

SIGNALS = "/api/v1/gebeurtenissen"
# How many streams each of the five has, which is together more than the connections of the pool of a server.
EACH = 5


class Server:
    """A running example instance."""

    def __init__(self, app: FastAPI, address: str) -> None:
        self.app, self.address = app, address
        # In the process itself, so what is recorded here has to reach the streams of the running server.
        self.recorder = Recorder(TestClient(app, base_url="https://grip.example"))
        self.recorder.sign_in()

    def browser(self, person: uuid.UUID = TESS) -> httpx2.Client:
        client = httpx2.Client(base_url=self.address, timeout=10)
        assert client.post("/api/v1/sessie", json={"persoon": str(person)}).status_code == 201
        return client

    def alter(self, *changes: Any) -> None:
        engine = create_engine(self.app.state.settings.database_url)
        with Session(engine) as database, database.begin():
            for change in changes:
                database.execute(change)
        engine.dispose()

    def open_streams(self) -> int:
        return len(self.app.state.streams.open)

    def wait_for_streams(self, number: int) -> None:
        deadline = time.monotonic() + 10
        while self.open_streams() != number:
            assert time.monotonic() < deadline, f"{self.open_streams()} streams are open"
            time.sleep(0.01)


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[Server]:
    monkeypatch.setattr(live, "LOOK", 0.01)
    # No waiting for the other screens.
    monkeypatch.setattr(live, "APART", 0)
    with scratch_database() as url:
        settings = Settings(
            database_url=url,
            example_instance=True,
            secure_cookie=False,
            regelhet_url=regelhet_client.empty_regelhet(),
        )
        app = create_app(settings)
        running = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning", timeout_graceful_shutdown=1))
        thread = Thread(target=running.run)
        thread.start()
        while not running.started:
            assert thread.is_alive()
            time.sleep(0.01)
        port = running.servers[0].sockets[0].getsockname()[1]
        try:
            yield Server(app, f"http://127.0.0.1:{port}")
        finally:
            running.should_exit = True
            thread.join()


@contextmanager
def signals(browser: httpx2.Client, **known: str) -> Generator[Iterator[str]]:
    """The data of the stream, as text."""
    with browser.stream("GET", SIGNALS, params=known) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        assert response.headers["cache-control"] == "no-store"
        yield (line.removeprefix("data: ") for line in response.iter_lines() if line.startswith("data: "))


def test_everyone_who_reads_the_budget_hears_that_something_was_recorded_and_not_what(server: Server) -> None:
    claim = server.recorder.claim(2027, 12345)
    with ExitStack() as stack:
        streams = [stack.enter_context(signals(server.browser(person))) for person in (BO, TESS, TOON, MEES, ZITA)]
        first = [next(stream) for stream in streams]
        server.recorder.add("/claims", claim)
        second = [next(stream) for stream in streams]
    assert len(set(first)) == len(set(second)) == 1
    assert first != second
    for signal in (first[0], second[0]):
        [(name, value)] = json.loads(signal).items()
        assert (name, len(value)) == ("stand", 11)


def test_only_what_was_recorded_gives_a_signal(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    before = server.app.state.regelhet.latest_change
    claim = server.recorder.claim(2027, 12345)
    server.recorder.refuse("/claims", {**claim, "claim": str(uuid.uuid4())})
    question = {"begrotingsjaar": 2027, "soort": "opdracht", "schatting": 1, "betaald_uit": None}
    assert server.recorder.send("/claims/voorvertoning", question)[0] == 200
    server.recorder.get("/begrotingen/2027")
    assert server.app.state.regelhet.latest_change == before
    server.recorder.add("/claims", claim)
    assert server.app.state.regelhet.latest_change != before


def ended_session() -> Any:
    return update(SignInSession).values(expires_at=func.now())


def ended_role() -> Any:
    held = (RoleGrant.person_id == TESS, RoleGrant.granted_until.is_(None))
    return update(RoleGrant).where(*held).values(granted_until=func.now())


@pytest.mark.parametrize(("change", "status"), [(ended_session(), 401), (ended_role(), 403)], ids=["session", "role"])
def test_who_may_no_longer_read_gets_no_signal_any_more(server: Server, change: Any, status: int) -> None:
    browser = server.browser()
    with signals(browser) as stream:
        next(stream)
        server.alter(change)
        server.app.state.regelhet.changed()
        assert list(stream) == []
    assert browser.get(SIGNALS).status_code == status


def test_who_still_reads_with_another_role_keeps_hearing(server: Server) -> None:
    other = {"person_id": TESS, "role": "meelezer", "level": "alleen_totalen", "organisation_id": MINISTRY}
    with signals(server.browser()) as stream:
        first = next(stream)
        # Both times it still gives another value, so the stream did not end.
        server.alter(ended_role(), insert(RoleGrant).values(**other))
        server.app.state.regelhet.changed()
        second = next(stream)
        server.app.state.regelhet.changed()
        assert len({first, second, next(stream)}) == 3
        server.alter(ended_role())
        server.app.state.regelhet.changed()
        assert list(stream) == []


@pytest.mark.parametrize("change", [ended_session(), ended_role()], ids=["session", "role"])
def test_a_stream_also_ends_when_nothing_is_recorded(
    server: Server, change: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live, "CHECK", 0.1)
    with signals(server.browser()) as stream:
        first = next(stream)
        # The same value, which tells a screen that nothing was recorded.
        assert next(stream) == first
        server.alter(change)
        assert set(stream) <= {first}
    server.wait_for_streams(0)


def test_signing_out_ends_the_stream(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(live, "CHECK", 0.1)
    browser = server.browser()
    with signals(browser) as stream:
        first = next(stream)
        assert browser.delete("/api/v1/sessie").status_code == 204
        assert set(stream) <= {first}


def test_a_stream_ends_when_the_database_cannot_say_who_is_listening(
    server: Server, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    with signals(server.browser()) as stream:
        next(stream)
        nowhere = create_engine("postgresql+psycopg://grip@127.0.0.1:1/grip")
        monkeypatch.setattr(server.app.state, "engine", nowhere)
        server.app.state.regelhet.changed()
        assert list(stream) == []
    server.wait_for_streams(0)
    assert caplog.records == []


def test_open_streams_leave_the_connections_to_the_database_to_others(server: Server) -> None:
    with ExitStack() as stack:
        browser = server.browser()
        streams = [
            stack.enter_context(signals(server.browser(person))) for person in (BO, TESS, TOON, MEES, ZITA) * EACH
        ]
        for stream in streams:
            next(stream)
        assert server.app.state.engine.pool.checkedout() == 0
        assert browser.get("/api/v1/ik").status_code == 200
        server.app.state.regelhet.changed()
        assert len({next(stream) for stream in streams}) == 1


def test_a_server_keeps_a_limited_number_of_streams(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(live, "AT_ONCE", 1)
    browser = server.browser()
    with signals(browser) as stream:
        next(stream)
        assert browser.get(SIGNALS).json() == {
            "title": "Tijdelijk niet beschikbaar",
            "status": 503,
            "detail": "Er kijken nu te veel schermen mee. Probeer het straks opnieuw.",
        }
        # Without a session there is nothing to say about how many there are.
        assert httpx2.get(f"{server.address}{SIGNALS}").status_code == 401
    # The place comes back when the browser leaves.
    server.wait_for_streams(0)
    with signals(browser) as stream:
        next(stream)


def test_one_person_cannot_take_every_place(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(live, "FOR_ONE_PERSON", 2)
    with ExitStack() as stack:
        streams = [stack.enter_context(signals(server.browser())) for _ in range(2)]
        for stream in streams:
            next(stream)
        # Also with another session.
        assert server.browser().get(SIGNALS).status_code == 503
        assert next(stack.enter_context(signals(server.browser(BO))))
    assert live.AT_ONCE > 2 * live.FOR_ONE_PERSON


def moments(streams: list[Iterator[str]], known: str) -> list[float]:
    """When each of them gives another value than the one that is known, in order."""

    def moment(stream: Iterator[str]) -> float:
        assert next(value for value in stream if json.loads(value)["stand"] != known)
        return time.monotonic()

    with ThreadPoolExecutor() as threads:
        return sorted(threads.map(moment, streams))


@pytest.mark.parametrize("back", [False, True], ids=["changed", "started again"])
def test_screens_get_a_signal_one_after_another(server: Server, monkeypatch: pytest.MonkeyPatch, back: bool) -> None:
    monkeypatch.setattr(live, "APART", 0.3)
    # A turn is noted where the server takes it. What a client reads also holds the time of the check before it.
    turns: list[float] = []
    take_turn = live.Streams.take_turn

    def noted(streams: live.Streams, stream: object, now: float) -> None:
        turns.append(now)
        take_turn(streams, stream, now)

    monkeypatch.setattr(live.Streams, "take_turn", noted)
    known = "of before" if back else server.app.state.regelhet.latest_change
    with ExitStack() as stack:
        streams = [stack.enter_context(signals(server.browser(), stand=known)) for _ in range(4)]
        for stream in streams:
            assert json.loads(next(stream)) == {"stand": known}
        if not back:
            server.app.state.regelhet.changed()
        got = moments(streams, known)
    assert len(turns) == 4
    assert all(later - earlier > 0.29 for earlier, later in pairwise(turns))
    assert got[-1] - got[0] > 0.5


def test_who_opens_a_stream_again_and_again_holds_up_nobody(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(live, "APART", 0.3)
    known = server.app.state.regelhet.latest_change
    stop = Event()

    def come_back() -> None:
        browser = server.browser(TOON)
        for times in count():
            with signals(browser, stand="of before") as stream:
                next(stream)
            if stop.wait(0.02 if times < 12 else 0.25):
                return

    with ExitStack() as stack, ThreadPoolExecutor() as threads:
        streams = [stack.enter_context(signals(server.browser(), stand=known)) for _ in range(6)]
        for stream in streams:
            next(stream)
        coming_back = threads.submit(come_back)
        try:
            time.sleep(1)
            start = time.monotonic()
            server.app.state.regelhet.changed()
            got = moments(streams, known)
        finally:
            stop.set()
        coming_back.result(10)
    assert all(later - earlier > 0.2 for earlier, later in pairwise(got))
    # The last one waits for the five before it, and at most twice for who comes back.
    assert got[0] - start < 0.8
    assert got[-1] - start < 7 * 0.3 + 0.5


def test_who_waits_behind_a_stream_that_closes_moves_up() -> None:
    streams = live.Streams()
    first, leaving, last = object(), object(), object()
    streams.open = dict.fromkeys((first, leaving, last), TESS)
    assert [streams.wait(stream, 100.0) for stream in (first, leaving, last)] == [0, live.APART, 2 * live.APART]
    streams.close(leaving)
    assert [streams.wait(stream, 100.0) for stream in (first, last)] == [0, live.APART]
    streams.take_turn(first, 100.0)
    assert (streams.wait(last, 100.0), streams.wait(last, 100.0 + live.APART)) == (live.APART, 0)
    # A place that was given back stays given back.
    assert streams.wait(first, 100.0) == 2 * live.APART


def test_who_waits_for_a_turn_still_hears_the_server_and_is_still_checked(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live, "CHECK", 0.1)
    monkeypatch.setattr(server.app.state.streams, "wait", lambda _stream, _now: 60)
    with signals(server.browser()) as stream:
        first = next(stream)
        server.app.state.regelhet.changed()
        assert [next(stream) for _ in range(3)] == [first] * 3
        server.alter(ended_role())
        assert set(stream) <= {first}


def test_the_value_does_not_tell_how_much_was_recorded(server: Server) -> None:
    def values() -> list[str]:
        """What another server gives, for as many changes."""
        regelhet = create_app(server.app.state.settings).state.regelhet
        found: list[str] = []
        for _ in range(50):
            regelhet.changed()
            found.append(str(regelhet.latest_change))
        return found

    one, other = values(), values()
    # Not a number of changes, whatever it is made into, and nothing that goes up.
    assert len({*one, *other}) == 100
    assert one != sorted(one)


def test_a_server_that_starts_again_gives_another_value(server: Server) -> None:
    again = create_app(server.app.state.settings)
    assert again.state.regelhet.latest_change != server.app.state.regelhet.latest_change
