"""People write a request together, over real connections to a real server (GDR 0035)."""

import os
import signal
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from threading import Event, Timer
from typing import Any

import pytest
from everyone import BO, MEES, TESS, TOON, ZITA
from fastapi import HTTPException, Request
from pycrdt import Array, Doc, Map, Text, YMessageType, YSyncMessageType, write_message, write_var_uint
from running_server import Server, example_server, running
from sqlalchemy import create_engine, event, func, insert, select, update
from sqlalchemy.orm import Session
from typist import Typist, close_everything, closing_code, open_socket, presence, sync
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.sync.client import ClientConnection, connect

from grip import drafts
from grip.app import create_app
from grip.db.models import Draft, Person, RoleGrant, SignInMethod, SignInSession, TypedText
from grip.drafts import document, rooms
from grip.drafts.document import LONGEST_TEXT, TooLargeError, new_document, text_of
from grip.drafts.workers import Workers
from grip.example_instance.setup import PROGRAMME
from grip.recording import REQUEST
from grip.regelhet.errors import UnavailableError

NAMES = {BO: "Bo Beheer", TESS: "Tess Team", TOON: "Toon Totaal"}
STEP1, STEP2, UPDATE = YSyncMessageType.SYNC_STEP1, YSyncMessageType.SYNC_STEP2, YSyncMessageType.SYNC_UPDATE


@pytest.fixture(scope="module")
def running_server() -> Iterator[Server]:
    with example_server() as server:
        yield server


@pytest.fixture
def server(running_server: Server) -> Iterator[Server]:
    running_server.recorder.sign_in()
    yield running_server
    close_everything()
    wait_for_connections(running_server, 0)


@pytest.fixture
def draft(server: Server) -> str:
    return begin(server)


def begin(server: Server, description: str = "Een verzonnen cursus", key: str | None = None) -> str:
    return server.recorder.add("/concepten", {"omschrijving": description}, key)


def stored(server: Server, draft: str) -> str:
    with server.app.state.engine.connect() as connection:
        return text_of(connection.scalar(select(Draft.document).where(Draft.id == uuid.UUID(draft))))


def store_by_hand(server: Server, draft: str, content: str) -> None:
    document: Doc[Text] = Doc()
    document.get("toelichting", type=Text).insert(0, content)
    server.alter(update(Draft).where(Draft.id == uuid.UUID(draft)).values(document=document.get_update()))


def heard_before_closing(socket: ClientConnection) -> tuple[int, list[str | bytes]]:
    heard = []
    try:
        while True:
            heard.append(socket.recv(10))
    except ConnectionClosed as closed:
        assert closed.rcvd is not None
        return closed.rcvd.code, heard


def request_to(server: Server) -> Request:
    """As a route gets it, for what a route calls."""
    return Request({"type": "http", "app": server.app})


def fix(server: Server, draft: str) -> drafts.FixedDraft:
    with Session(server.app.state.engine) as database, database.begin():
        return drafts.fix(request_to(server), database, uuid.UUID(draft))


def wait_for_connections(server: Server, number: int) -> None:
    deadline = time.monotonic() + 10
    while len(server.app.state.rooms.connections()) != number:
        assert time.monotonic() < deadline
        time.sleep(0.01)


# Typing together


def test_two_people_who_type_at_the_same_moment_end_with_the_same_text(server: Server, draft: str) -> None:
    tess, bo = Typist(server, draft, TESS).come(), Typist(server, draft, BO).come()

    def write(one: Typist, letters: str) -> None:
        for place, letter in enumerate(letters):
            # Always in the same place, so everyone is in the way of everyone.
            one.type(letter, min(place, len(one.text)))
        one.settle()

    with ThreadPoolExecutor() as threads:
        list(threads.map(write, (tess, bo), ("abcdefghijklmnopqrstuvwxyz", "ABCDEFGHIJKLMNOPQRSTUVWXYZ")))
    for one in (tess, bo):
        one.until(lambda one=one: len(one.text) == 52)
    assert str(tess) == str(bo) == stored(server, draft)
    assert "".join(letter for letter in str(tess) if letter.islower()) == "abcdefghijklmnopqrstuvwxyz"
    assert "".join(letter for letter in str(tess) if letter.isupper()) == "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def test_what_someone_sees_of_another_is_stored_already(server: Server, draft: str) -> None:
    tess, bo = Typist(server, draft, TESS).come(), Typist(server, draft, BO).come()
    for word in ("Een ", "cursus ", "voor ", "Tess"):
        tess.type(word)
        bo.until(lambda word=word: str(bo).endswith(word))
        assert stored(server, draft) == str(bo)


def test_what_was_typed_without_a_connection_comes_along_later(server: Server, draft: str) -> None:
    tess, bo = Typist(server, draft, TESS).come(), Typist(server, draft, BO).come()
    tess.type("Een cursus.")
    bo.until(lambda: str(bo) == "Een cursus.")
    tess.go()
    tess.type("Voor twee mensen. ", 0)
    tess.type(" Eind maart.")
    tess.remove(0, 5)
    bo.type("Bijzondere ", 0)
    bo.settle()
    assert stored(server, draft) == "Bijzondere Een cursus."
    tess.come()
    bo.until(lambda: str(bo) == str(tess))
    assert stored(server, draft) == str(tess)
    assert sorted(str(tess).replace("Bijzondere ", "")) == sorted("twee mensen. Een cursus. Eind maart.")
    assert "Bijzondere " in str(tess)


def test_what_was_typed_reaches_a_server_that_started_again(server: Server, draft: str) -> None:
    tess = Typist(server, draft, TESS).come()
    tess.type("Een cursus")
    tess.settle()
    tess.go()
    tess.type(" in maart")
    with running(create_app(server.app.state.settings)) as again:
        tess.come(again)
        assert str(tess) == stored(server, draft) == "Een cursus in maart"


def test_two_servers_keep_what_both_get(server: Server, draft: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rooms, "CHECK", 0.2)
    with running(create_app(server.app.state.settings)) as other:
        tess, bo = Typist(server, draft, TESS).come(), Typist(other, draft, BO).come()

        def write(one: Typist, letters: str) -> None:
            for letter in letters:
                one.type(letter)
            one.settle()

        with ThreadPoolExecutor() as threads:
            list(threads.map(write, (tess, bo), ("abcdefghijklm" * 4, "ABCDEFGHIJKLM" * 4)))
        # Without anyone typing they still get what came in at the other server.
        for one in (tess, bo):
            one.until(lambda one=one: len(one.text) == 104)
        assert str(tess) == str(bo) == stored(server, draft)
        tess.remove(0, 100)
        bo.until(lambda: str(bo) == str(tess))
        tess.go()
        bo.go()


def test_a_server_only_writes_when_something_changed(server: Server, draft: str) -> None:
    tess, bo = Typist(server, draft, TESS).come(), Typist(server, draft, BO).come()
    tess.type("Een cursus")
    tess.remove(0, 4)
    tess.settle()
    bo.settle()
    written: list[str] = []
    engine = server.app.state.engine
    event.listen(engine, "before_cursor_execute", lambda *about: written.append(about[2]))
    for _ in range(3):
        # What a tab answers when it is asked what is missing: everything that it ever saw removed.
        tess.send(sync(STEP2, tess.document.get_update(tess.document.get_state())))
        tess.send(sync(STEP2, tess.document.get_update()))
    tess.settle()
    assert [statement for statement in written if statement.startswith("UPDATE")] == []
    with pytest.raises(TimeoutError):
        bo.hear(0.2)


AWKWARD = {
    "emoji": "Kompas 🧭, gezin 👩‍👩‍👧 en vlag 🇳🇱",
    "combining": "Zoe\u0308 en caf\u00e9 en cafe\u0301",
    "right to left": "\u05e9\u05dc\u05d5\u05dd \u200f(1)\u200e en verder",
    "markdown": "## Kop\n\n- **vet** en `code`\n- <script>alert(1)</script>\n",
    "spaces": "  Twee vooraan en twee achteraan  ",
    "control": "Een\x00 en\x07 en\u202e om",
    "long": "Een lange toelichting. " * 2000,
}


@pytest.mark.parametrize("content", AWKWARD.values(), ids=AWKWARD)
def test_every_text_arrives_as_it_was_typed(server: Server, draft: str, content: str) -> None:
    tess, bo = Typist(server, draft, TESS).come(), Typist(server, draft, BO).come()
    tess.type(content)
    tess.type(".")
    bo.until(lambda: str(bo) == f"{content}.")
    assert stored(server, draft) == f"{content}."
    # Between the letters of someone else, also behind an emoji.
    bo.type("🧭", len(b"Een") if content.startswith("Een") else 0)
    tess.until(lambda: str(tess) == str(bo))
    tess.go()
    assert str(tess.come()) == str(bo) == stored(server, draft)


# Who may, and for how long


@pytest.mark.parametrize(
    ("person", "code"), [(None, 4401), (MEES, 4403), (ZITA, 4403)], ids=["nobody", "reader", "other reader"]
)
def test_who_asks_for_nothing_does_not_get_in(server: Server, draft: str, person: Any, code: int) -> None:
    store_by_hand(server, draft, "Niet voor iedereen")
    socket = open_socket(server, draft, person)
    with pytest.raises(ConnectionClosed) as closed:
        socket.recv(5)
    # Nothing was said before that.
    assert closed.value.rcvd is not None
    assert closed.value.rcvd.code == code


@pytest.mark.parametrize(
    "origin", [None, "null", "https://kwaad.example", "http://127.0.0.1", "http://127.0.0.1:1", "127.0.0.1"]
)
def test_another_site_does_not_get_in_with_the_session_of_someone(server: Server, draft: str, origin: Any) -> None:
    with pytest.raises(InvalidStatus) as refused:
        open_socket(server, draft, TESS, origin)
    assert refused.value.response.status_code == 403


def test_a_page_without_https_does_not_get_in_where_the_cookie_needs_it(server: Server, draft: str) -> None:
    with running(create_app(server.app.state.settings.model_copy(update={"secure_cookie": True}))) as strict:
        cookie = f"grip_sessie={server.browser(TESS).cookies['grip_sessie']}"
        address = strict.address.replace("http", "ws", 1) + f"/api/v1/concepten/{draft}/document"
        with pytest.raises(InvalidStatus) as refused:
            connect(address, additional_headers={"Cookie": cookie, "Origin": strict.address}, proxy=None)
        assert refused.value.response.status_code == 403
        origin = strict.address.replace("http", "https", 1)
        with connect(address, additional_headers={"Cookie": cookie, "Origin": origin}, proxy=None) as socket:
            assert socket.recv(10)


def test_a_page_of_someone_who_was_signed_in_before_types_for_nobody_else(server: Server, draft: str) -> None:
    assert closing_code(open_socket(server, draft, TESS, page_of=BO)) == 4401
    assert open_socket(server, draft, TESS, page_of=TESS).recv(10)


def test_a_draft_that_does_not_exist_is_said_to_be_gone(server: Server) -> None:
    assert closing_code(open_socket(server, str(uuid.uuid4()), TESS)) == 4404
    with pytest.raises(InvalidStatus):
        open_socket(server, "geen-kenmerk", TESS)
    wait_for_connections(server, 0)


def ended_session(person: uuid.UUID) -> Any:
    method = select(SignInMethod.id).where(SignInMethod.person_id == person).scalar_subquery()
    return update(SignInSession).where(SignInSession.sign_in_method_id == method).values(expires_at=func.now())


def ended_role(person: uuid.UUID) -> Any:
    held = (RoleGrant.person_id == person, RoleGrant.granted_until.is_(None))
    return update(RoleGrant).where(*held).values(granted_until=func.now())


@pytest.fixture
def leaving(server: Server) -> Iterator[uuid.UUID]:
    """Someone who loses the role in the test, and gets it back for the next one."""
    yield TOON
    role = {"rol": "team", "budgetinzage": "alleen_totalen", "organisatie": str(PROGRAMME)}
    assert server.recorder.send(f"/personen/{TOON}/rollen", role)[0] == 200


@pytest.mark.parametrize(("end", "code"), [(ended_session, 4401), (ended_role, 4403)], ids=["session", "role"])
def test_who_may_no_longer_type_is_refused_at_the_next_letter(
    server: Server, draft: str, leaving: uuid.UUID, end: Any, code: int
) -> None:
    toon = Typist(server, draft, leaving).come()
    toon.type("Nog wel")
    toon.settle()
    server.alter(end(leaving))
    toon.type(" en nu niet meer")
    assert toon.socket is not None
    assert closing_code(toon.socket) == code
    assert stored(server, draft) == "Nog wel"


@pytest.mark.parametrize(("end", "code"), [(ended_session, 4401), (ended_role, 4403)], ids=["session", "role"])
def test_who_may_no_longer_type_is_also_noticed_when_nobody_types(
    server: Server, draft: str, leaving: uuid.UUID, end: Any, code: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rooms, "CHECK", 0.1)
    toon = Typist(server, draft, leaving).come()
    server.alter(end(leaving))
    assert toon.socket is not None
    assert closing_code(toon.socket) == code
    wait_for_connections(server, 0)


def test_the_server_says_something_now_and_then(server: Server, draft: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rooms, "CHECK", 0.1)
    tess = Typist(server, draft, TESS).come()
    assert [tess.hear()[:2] for _ in range(3)] == [(YMessageType.SYNC, STEP1)] * 3


# Who is looking


def test_a_name_comes_from_the_session_and_not_from_who_sends_it(server: Server, draft: str) -> None:
    tess, bo = Typist(server, draft, TESS).come(), Typist(server, draft, BO).come()
    tess.until(lambda: tess.looking() == ["Bo Beheer"])
    bo.until(lambda: bo.looking() == ["Tess Team"])
    assert bo.others == {tess.tab: {"persoon": str(TESS), "naam": "Tess Team"}}
    # Bo says that Tess left, and that there is someone else.
    bo.send(presence(tess.tab, 99, None))
    bo.send(presence(123456, 1, {"naam": "Nog iemand"}))
    bo.send(presence(bo.tab, 2, {"naam": "Tess Team", "persoon": str(TESS), "extra": "x" * 50}))
    before = dict(tess.others)
    assert tess.hear()[0] == YMessageType.AWARENESS
    assert tess.others == before == {bo.tab: {"persoon": str(BO), "naam": "Bo Beheer"}}
    bo.go()
    tess.until(lambda: tess.looking() == [])


def test_someone_who_says_a_lot_about_looking_sends_nobody_away(
    server: Server, draft: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rooms, "WAITING", 3)
    tess, bo = Typist(server, draft, TESS).come(), Typist(server, draft, BO).come()
    tess.until(lambda: tess.looking() == ["Bo Beheer"])
    entries = b"".join(write_var_uint(number) for place in range(250) for number in (bo.tab, place + 2, 2, 0x7B, 0x7D))
    bo.send(bytes([YMessageType.AWARENESS]) + write_message(write_var_uint(250) + entries))
    for clock in range(150):
        bo.send(presence(bo.tab, 300 + clock, {} if clock % 2 else None))
    bo.settle()
    tess.settle()
    # Only the last matters, so that is what someone who was busy hears.
    assert tess.looking() == ["Bo Beheer"]
    wait_for_connections(server, 2)


def test_a_tab_that_is_back_before_the_server_knew_that_it_was_gone_stays(server: Server, draft: str) -> None:
    tess, bo = Typist(server, draft, TESS).come(), Typist(server, draft, BO).come()
    first = tess.socket
    assert first is not None
    tess.come()
    bo.until(lambda: bo.looking() == ["Tess Team"])
    first.close()
    wait_for_connections(server, 2)
    tess.type("Er nog")
    bo.until(lambda: str(bo) == "Er nog")
    assert bo.looking() == ["Tess Team"]


def test_who_looks_is_kept_nowhere(server: Server, draft: str) -> None:
    before = everything(server)
    tess, bo = Typist(server, draft, TESS).come(), Typist(server, draft, BO).come()
    tess.until(lambda: tess.looking() == ["Bo Beheer"])
    assert {name: rows for name, rows in everything(server).items() if name != "sessie"} == before
    assert "Bo" not in stored(server, draft)
    bo.go()


def everything(server: Server) -> dict[str, list[Any]]:
    with server.app.state.engine.connect() as connection:
        return {
            table.name: list(connection.execute(select(table)))
            for table in Draft.metadata.sorted_tables
            if table.name != "sessie"
        }


# What is refused

ROOT = b"\x0btoelichting"
ROOT_TEXT = b"\1" + ROOT
MALFORMED = {
    "nothing": b"",
    "random": b"\xff\xfe\xfd",
    "unknown kind": b"\x09\x00",
    "unknown step": sync(STEP1, b"")[:1] + b"\x07\x00",
    "shorter than it says": b"\x00\x02\x7f\x01",
    "longer than it says": sync(UPDATE, b"\x00\x00") + b"\x00",
    "a vector that is not one": sync(STEP1, b"\xff\xff\xff\xff\x0f"),
    # Makes pycrdt take 8 GB.
    "far too many tabs": sync(UPDATE, b"\xff\xff\xff\xff\x0f"),
    "far too many letters": sync(UPDATE, b"\x01\x01M\x00\x00\xff\xff\xff\xff\xff\xff\x7f\x00"),
    "another text": sync(UPDATE, b"\x01\x01M\x00\x04\x01\x06geheim\x01x\x00"),
    "a letter without a length": sync(UPDATE, b"\x01\x01M\x00\x04\x01" + ROOT + b"\x00\x00"),
    "not a letter": sync(UPDATE, b"\x01\x01M\x00\x04\x01" + ROOT + b"\x01\xff\x00"),
    "bold": sync(UPDATE, b"\x01\x01M\x00\x06\x01" + ROOT + b"\x04bold\x04true\x00"),
    "presence that is not one": bytes([YMessageType.AWARENESS]) + b"\x02\x05\x01",
}


@pytest.mark.parametrize("message", MALFORMED.values(), ids=MALFORMED)
def test_a_malformed_message_ends_only_the_connection_that_sent_it(
    server: Server, draft: str, message: bytes, caplog: pytest.LogCaptureFixture
) -> None:
    tess, bo = Typist(server, draft, TESS).come(), Typist(server, draft, BO).come()
    tess.send(message)
    assert tess.socket is not None
    assert closing_code(tess.socket) == 4400
    bo.type("Gaat door")
    bo.settle()
    assert stored(server, draft) == "Gaat door"
    assert caplog.records == []


def test_a_message_of_text_is_malformed(server: Server, draft: str) -> None:
    tess = Typist(server, draft, TESS).come()
    assert tess.socket is not None
    tess.socket.send("Hallo")
    assert closing_code(tess.socket) == 4400


@pytest.mark.parametrize("kind", [Array(["x"]), Map({"x": "y"})], ids=["array", "map"])
def test_only_text_fits_in_a_draft(server: Server, draft: str, kind: Any) -> None:
    other: Doc[Any] = Doc({"toelichting": kind})
    tess = Typist(server, draft, TESS).come()
    tess.send(sync(UPDATE, other.get_update()))
    assert tess.socket is not None
    assert closing_code(tess.socket) == 4400


@pytest.mark.parametrize("half", [1, 2])
def test_half_an_emoji_is_refused(server: Server, draft: str, half: int) -> None:
    tess = Typist(server, draft, TESS).come()
    tess.type("a🧭b")
    tess.settle()
    # Yjs counts an emoji as two.
    tess.send(sync(UPDATE, b"\x00\x01" + write_var_uint(tess.tab) + bytes([1, half, 1])))
    assert tess.socket is not None
    assert closing_code(tess.socket) == 4400
    assert stored(server, draft) == "a🧭b"


def test_what_builds_on_something_that_is_missing_is_asked_for(server: Server, draft: str) -> None:
    tess, bo = Typist(server, draft, TESS).come(), Typist(server, draft, BO).come()
    lost: list[bytes] = []
    tess.document.observe(lambda event: lost.append(event.update))
    socket, tess.socket = tess.socket, None
    tess.type("Een")
    tess.type(" cursus")
    tess.socket = socket
    # The first one got lost on the way.
    tess.send(sync(UPDATE, lost[1]))
    tess.settle()
    bo.until(lambda: str(bo) == "Een cursus")
    assert stored(server, draft) == "Een cursus"


def test_removing_something_that_is_missing_is_asked_for_too(server: Server, draft: str) -> None:
    tess, bo = Typist(server, draft, TESS).come(), Typist(server, draft, BO).come()
    lost: list[bytes] = []
    tess.document.observe(lambda event: lost.append(event.update))
    socket, tess.socket = tess.socket, None
    tess.type("Een dure cursus")
    tess.remove(4, 9)
    tess.socket = socket
    tess.send(sync(UPDATE, lost[1]))
    tess.settle()
    bo.until(lambda: str(bo) == "Een cursus")
    assert stored(server, draft) == "Een cursus"


# What takes Yjs a lot of work


def begin_with(word: bytes) -> bytes:
    return bytes([4]) + ROOT_TEXT + write_message(word)


def beside(left: int, right: int | None = None) -> bytes:
    """A removed letter next to one of tab 5, or between two of them."""
    places = [write_var_uint(number) for place in (left, right) if place is not None for number in (5, place)]
    return bytes([0x81 if right is None else 0xC1, *b"".join(places), 1])


def typed_by(*tabs: tuple[int, list[bytes]]) -> bytes:
    parts = [write_var_uint(number) for number in (len(tabs),)]
    for tab, content in tabs:
        parts += [write_var_uint(len(content)), write_var_uint(tab), b"\0", *content]
    return b"".join(parts) + b"\0"


def poison(many: int) -> list[bytes]:
    """All next to a letter in one row of removed ones."""
    row = bytes([1]) + ROOT_TEXT + write_var_uint(many + 1)
    return [typed_by((5, [row]), (9, [beside(place) for place in reversed(range(many))]))]


def cut_and_joined(many: int, known: bool) -> list[bytes]:
    """All inside an emoji of a long text, so Yjs cuts it there and joins it again. It took 1 GB."""
    text, places = begin_with("🧭".encode() * 50_000), [8 * number + 1 for number in range(many)]
    # Between the halves of each emoji too, but these never arrive: they are known, or come after something missing.
    between = [beside(place, place + 1) for place in places]
    missing = [] if known else [bytes([0x81, 77, 0, 1])]
    message = typed_by((5, [text]), (9, [beside(place) for place in places]), (8, missing + between))
    return [typed_by((8, [bytes([1]) + ROOT_TEXT + write_var_uint(many)])), message] if known else [message]


TOO_MUCH = {
    "poison": poison(4000),
    "more poison": poison(20_000),
    "cut and joined": cut_and_joined(12_000, known=False),
    "cut and joined, next to what is known": cut_and_joined(12_000, known=True),
}


@pytest.fixture
def workers() -> Iterator[Workers]:
    workers = Workers()
    yield workers
    workers.close()


def processes(workers: Workers) -> list[int]:
    return [worker._process.pid for worker in workers._all if worker._process]


def is_gone(process: int) -> bool:
    try:
        os.kill(process, 0)
    except ProcessLookupError:
        return True
    return False


@pytest.mark.parametrize("messages", TOO_MUCH.values(), ids=TOO_MUCH)
def test_what_takes_a_lot_of_work_ends_at_a_limit(workers: Workers, messages: list[bytes]) -> None:
    state = new_document()
    with workers.one() as worker:
        for message in messages[:-1]:
            state = worker.ask("merge", state, message)[0]
        start = time.monotonic()
        with pytest.raises((TooLargeError, HTTPException)):
            worker.ask("merge", state, messages[-1])
        assert time.monotonic() - start < document.DEADLINE + 0.5
    # The next one gets an answer.
    assert workers.ask("text", state) == [b""]


@pytest.mark.skipif(sys.platform != "linux", reason="macOS keeps to no limit on memory")
def test_a_worker_has_a_limit_on_its_memory(workers: Workers) -> None:
    workers.ask("text", new_document())
    [process] = processes(workers)
    limits = Path(f"/proc/{process}/limits").read_text().splitlines()
    assert [line.split()[3] for line in limits if line.startswith("Max address space")] == [str(document.MEMORY)]


@pytest.mark.parametrize("many", [250, 500, 1000, 2000])
def test_whatever_is_stored_can_be_opened(workers: Workers, many: int) -> None:
    try:
        state, _ = workers.ask("merge", new_document(), *poison(many))
    except TooLargeError:
        assert many > 250
    else:
        start = time.process_time()
        assert text_of(state) == ""
        assert time.process_time() - start < 2 * document.LONGEST_WORK


def test_a_long_text_stays_within_the_limits(workers: Workers) -> None:
    typed = begin_with(b"a"), *(bytes([0x84, 5]) + write_var_uint(place) + b"\1a" for place in range(LONGEST_TEXT - 1))
    state, _ = workers.ask("merge", new_document(), typed_by((5, list(typed))))
    long: Doc[Text] = Doc()
    long.apply_update(state)
    text = long.get("toelichting", type=Text)
    # Corrected in a thousand places.
    for place in range(0, LONGEST_TEXT, 50):
        text[place : place + 1] = "b"
    state, _ = workers.ask("merge", state, long.get_update())
    before = long.get_state()
    text[7:8] = "c"
    state, _ = workers.ask("merge", state, long.get_update(before))
    assert workers.ask("text", state) == [str(text).encode()]
    assert len(str(text)) == LONGEST_TEXT


def test_an_attack_on_one_draft_holds_up_nobody_in_another(server: Server, draft: str) -> None:
    other = begin(server)
    tess, bo = Typist(server, draft, TESS).come(), Typist(server, other, BO).come()
    attacking = Event()

    def attack() -> list[int]:
        codes = []
        for _ in range(3):
            socket = open_socket(server, draft, TOON)
            socket.send(sync(UPDATE, poison(20_000)[0]))
            attacking.set()
            codes.append(closing_code(socket))
        return codes

    waited = []
    with ThreadPoolExecutor() as threads:
        attacked = threads.submit(attack)
        attacking.wait(10)
        while not attacked.done():
            start = time.monotonic()
            bo.type("x")
            bo.settle()
            waited.append(time.monotonic() - start)
        assert set(attacked.result()) <= {4413, 4503}
    # Many letters came through during each attack.
    assert len(waited) > 30
    assert sorted(waited)[len(waited) // 2] < 0.2
    assert stored(server, other) == "x" * len(waited)
    # Who types in the same draft waits, and goes on.
    tess.type("Nog hier")
    tess.settle()
    assert stored(server, draft) == "Nog hier"


@pytest.mark.parametrize("how", [signal.SIGKILL, signal.SIGSEGV, signal.SIGABRT])
@pytest.mark.parametrize("halfway", [False, True], ids=["idle", "halfway"])
def test_what_ends_a_worker_is_not_blamed_on_the_next_message(
    workers: Workers, how: signal.Signals, halfway: bool, caplog: pytest.LogCaptureFixture
) -> None:
    workers.ask("text", new_document())
    [process] = processes(workers)

    def end() -> None:
        os.kill(process, how)
        os.kill(process, signal.SIGCONT)

    if halfway:
        os.kill(process, signal.SIGSTOP)
        Timer(0.3, end).start()
    else:
        os.kill(process, how)
    assert len(workers.ask("merge", new_document(), poison(1)[0], about="draft 1 of person 2")) == 2
    assert processes(workers) != [process]
    [said] = [record.getMessage() for record in caplog.records]
    assert str(-how) in said
    assert ("draft 1 of person 2" in said) or not halfway


def test_a_message_is_not_too_large_when_the_server_stops(workers: Workers) -> None:
    workers.ask("text", new_document())
    Timer(0.3, workers.close).start()
    with pytest.raises(HTTPException) as busy:
        workers.ask("merge", new_document(), poison(20_000)[0])
    assert busy.value.status_code == 503
    assert processes(workers) == []


@pytest.mark.skipif(sys.platform != "darwin", reason="Linux keeps to the limit itself")
def test_a_worker_that_took_a_lot_of_memory_makes_room(workers: Workers) -> None:
    workers.ask("text", new_document())
    [process] = processes(workers)
    # Refused by itself, without an end to the process.
    with pytest.raises(TooLargeError):
        workers.ask("merge", new_document(), cut_and_joined(6000, known=False)[0])
    assert len(workers.ask("merge", new_document(), poison(1)[0])) == 2
    assert processes(workers) != [process]
    assert is_gone(process)


def test_no_process_stays_when_the_server_stops(server: Server) -> None:
    with running(create_app(server.app.state.settings)) as other:
        Typist(other, begin(other), TESS).come().go()
        used = processes(other.app.state.workers)
        assert used
    assert all(is_gone(process) for process in used)


KILLED = """
import os, signal, sys, threading, time
from grip.drafts.workers import Workers

workers = Workers()
with workers.one() as worker:
    print(worker._process.pid, flush=True)
    threading.Timer(0.3, os.kill, (os.getpid(), signal.SIGKILL)).start()
    worker.ask("merge", b"\\0\\0", sys.stdin.buffer.read())
"""


@pytest.mark.parametrize("message", [poison(20_000)[0], poison(1)[0]], ids=["busy", "idle"])
def test_no_process_stays_when_the_server_is_killed(message: bytes) -> None:
    script = [sys.executable, "-c", KILLED + "time.sleep(9)"]
    done = subprocess.run(script, input=message, stdout=subprocess.PIPE, timeout=30, check=False)
    assert done.returncode == -signal.SIGKILL
    deadline = time.monotonic() + document.DEADLINE + 1
    while not is_gone(int(done.stdout)):
        assert time.monotonic() < deadline
        time.sleep(0.05)


def test_a_text_that_is_too_long_is_refused_and_can_be_made_shorter(server: Server, draft: str) -> None:
    tess, bo = Typist(server, draft, TESS).come(), Typist(server, draft, BO).come()
    tess.type("é" * (LONGEST_TEXT - 1))
    tess.settle()
    tess.type("xy")
    assert tess.socket is not None
    assert closing_code(tess.socket) == 4413
    assert len(stored(server, draft)) == LONGEST_TEXT - 1
    tess.go()
    tess.remove(0, 4)
    tess.come()
    assert stored(server, draft) == str(tess)
    bo.until(lambda: str(bo) == str(tess))


def test_a_message_and_a_document_that_are_too_large_are_refused(
    server: Server, draft: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    tess = Typist(server, draft, TESS).come()
    tess.send(b"\x00" * (rooms.LARGEST_MESSAGE + 1))
    assert tess.socket is not None
    assert closing_code(tess.socket) == 4413
    monkeypatch.setattr(document, "LARGEST_DOCUMENT", 1000)
    # Short in the end, but the document remembers every place.
    for _ in range(300):
        tess.text.insert(0, "x")
        tess.text += "y"
        del tess.text[0:1]
    with pytest.raises(TooLargeError):
        document.merged(new_document(), tess.document.get_update())


def test_one_server_keeps_a_limited_number_of_connections(
    server: Server, draft: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rooms, "AT_ONCE", 3)
    monkeypatch.setattr(rooms, "FOR_ONE_PERSON", 2)
    tess = [Typist(server, draft, TESS).come() for _ in range(2)]
    # Also with another session, and for another draft.
    assert closing_code(open_socket(server, begin(server), TESS)) == 4503
    bo = Typist(server, draft, BO).come()
    assert closing_code(open_socket(server, draft, TOON)) == 4503
    # Without a role there is nothing to say about how many there are.
    assert closing_code(open_socket(server, draft, MEES)) == 4403
    tess[0].go()
    wait_for_connections(server, 2)
    Typist(server, draft, TOON).come().go()
    bo.go()


def test_who_sends_a_lot_waits_and_loses_nothing(server: Server, draft: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rooms, "RATE", 50)
    monkeypatch.setattr(rooms, "AT_FIRST", 10)
    tess, bo = Typist(server, draft, TESS).come(), Typist(server, draft, BO).come()
    start = time.monotonic()
    for _ in range(60):
        tess.type("x")
    # Nobody else waits for that.
    bo.type("Bo ", 0)
    bo.settle()
    assert time.monotonic() - start < 0.8
    tess.settle()
    assert time.monotonic() - start > 0.9
    assert stored(server, draft).count("x") == 60


@pytest.mark.parametrize("limit", [{"WAITING": 5}, {"WAITING_SIZE": 200_000}], ids=["messages", "bytes"])
def test_who_does_not_read_is_let_go_and_holds_up_nobody(
    server: Server, draft: str, limit: dict[str, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, most in limit.items():
        monkeypatch.setattr(rooms, name, most)
    monkeypatch.setattr(rooms, "RATE", 10_000)
    slow = open_socket(server, draft, BO, compression=None, max_queue=1)
    tess = Typist(server, draft, TESS).come()
    for _ in range(200):
        tess.type("x" * 40_000)
        tess.remove(0, 40_000)
        tess.settle()
    wait_for_connections(server, 1)
    slow.close()


def test_open_connections_leave_the_database_to_others(server: Server, draft: str) -> None:
    people = (BO, TESS, TOON)
    typists = [Typist(server, draft, person).come() for person in people * 8]
    assert server.app.state.engine.pool.checkedout() == 0
    assert server.browser(TESS).get("/api/v1/concepten").status_code == 200
    typists[0].type("Voor iedereen")
    for one in typists:
        one.until(lambda one=one: str(one) == "Voor iedereen")
        one.go()


def test_what_cannot_be_stored_is_shown_to_nobody_and_comes_later(
    server: Server, draft: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    tess, bo = Typist(server, draft, TESS).come(), Typist(server, draft, BO).come()
    room = next(iter(server.app.state.rooms._open.values()))
    works = room._engine
    room._engine = create_engine("postgresql+psycopg://grip@127.0.0.1:1/grip")
    tess.type("Niet bewaard")
    assert tess.socket is not None
    assert closing_code(tess.socket) == 4503
    room._engine = works
    bo.settle()
    assert str(bo) == stored(server, draft) == ""
    tess.come()
    bo.until(lambda: str(bo) == "Niet bewaard")
    # Only the kind of error, never what was typed.
    assert [record.getMessage() for record in caplog.records] == ["A draft could not be stored: OperationalError"]


# From a draft to a request


def test_fixing_takes_the_text_and_ends_every_connection(server: Server) -> None:
    draft = begin(server, "Een cursus")
    tess, bo = Typist(server, draft, TESS).come(), Typist(server, draft, BO).come()
    tess.type("\n Omdat het nodig is. 🧭 \n")
    tess.settle()
    with running(create_app(server.app.state.settings)) as other:
        toon = Typist(other, draft, TOON).come()
        fixed = fix(server, draft)
        for one in (tess, bo):
            assert one.socket is not None
            assert closing_code(one.socket) == 4409
        # Another server notices it at the next letter.
        toon.type("Te laat")
        assert toon.socket is not None
        assert closing_code(toon.socket) == 4409
    assert (str(fixed.id), fixed.description) == (draft, "Een cursus")
    with Session(server.app.state.engine) as database:
        explanation = database.get_one(TypedText, fixed.explanation)
        assert (explanation.kind, explanation.content) == ("toelichting", "Omdat het nodig is. 🧭")
    assert "Te laat" not in stored(server, draft)
    assert closing_code(open_socket(server, draft, TESS)) == 4409
    # The same request again.
    assert fix(server, draft) == fixed


def test_nothing_is_lost_between_typing_and_fixing(server: Server, draft: str) -> None:
    """Whatever anyone saw of another is in the text that was taken, however close the moments are."""
    tess, bo = Typist(server, draft, TESS).come(), Typist(server, draft, BO).come()

    def write() -> None:
        try:
            while True:
                tess.type("x")
        except ConnectionClosed:
            return

    def read() -> None:
        try:
            while True:
                bo.hear()
        except ConnectionClosed:
            return

    with ThreadPoolExecutor() as threads:
        both = [threads.submit(work) for work in (write, read)]
        time.sleep(0.3)
        fixed = fix(server, draft)
        for work in both:
            work.result(10)
    with Session(server.app.state.engine) as database:
        taken = database.get_one(TypedText, fixed.explanation).content
    assert taken is not None
    assert taken == stored(server, draft)
    assert 0 < len(str(bo)) <= len(taken)


@pytest.mark.parametrize("content", ["", " \n\t ", "\u200b", "\u3164", "\x00\x07", "\u2066 \u2069"])
def test_a_draft_without_anything_to_read_is_not_fixed(server: Server, draft: str, content: str) -> None:
    store_by_hand(server, draft, content)
    with pytest.raises(HTTPException) as refused:
        fix(server, draft)
    assert (refused.value.status_code, refused.value.detail) == (400, drafts.NOTHING_TO_READ)
    assert Typist(server, draft, TESS).come().text is not None


def test_what_nobody_sees_does_not_stop_a_request(server: Server, draft: str) -> None:
    typed = "\tEen\x00 \u2066cursus\u2069\r\n\n- in\tmaart\x07 \u200f(1)\u200e 👩‍👩‍👧\n"
    store_by_hand(server, draft, typed)
    fixed = fix(server, draft)
    with Session(server.app.state.engine) as database:
        taken = database.get_one(TypedText, fixed.explanation).content
    assert taken == "Een cursus\n\n- in    maart \u200f(1)\u200e 👩‍👩‍👧"


@pytest.mark.parametrize(
    ("content", "place"), [("Een  cursus\nvoor \u202egnaleb", " na 'Een cursus voor'"), ("\u202dx", " vooraan")]
)
def test_a_text_that_is_turned_around_says_where(server: Server, draft: str, content: str, place: str) -> None:
    store_by_hand(server, draft, content)
    with pytest.raises(HTTPException) as refused:
        fix(server, draft)
    assert refused.value.status_code == 400
    assert f"Haal het weg{place}, en stuur" in refused.value.detail


def test_many_requests_at_once_do_not_wait_for_each_other(server: Server, draft: str) -> None:
    store_by_hand(server, draft, "Een cursus")
    engine = server.app.state.engine
    with Session(engine) as database, database.begin(), ExitStack() as others:
        # Every other connection of the server is of a request that is busy too.
        for _ in range(engine.pool.size() + engine.pool._max_overflow - 1):
            others.enter_context(engine.connect())
        drafts.fix(request_to(server), database, uuid.UUID(draft))
        drafts.release(request_to(server), uuid.UUID(draft))


def test_a_draft_that_is_gone_is_not_fixed(server: Server) -> None:
    with pytest.raises(HTTPException) as refused:
        fix(server, str(uuid.uuid4()))
    assert refused.value.status_code == 400


def test_a_request_that_was_refused_gives_the_draft_back(server: Server, draft: str) -> None:
    tess = Typist(server, draft, TESS).come()
    tess.type("Een cursus")
    tess.settle()
    first = fix(server, draft)
    drafts.release(request_to(server), uuid.UUID(draft))
    tess.come()
    tess.type(" in maart")
    tess.settle()
    second = fix(server, draft)
    with Session(server.app.state.engine) as database:
        contents = [database.get(TypedText, one.explanation) for one in (first, second)]
        # No fact names the first.
        assert [one and one.content for one in contents] == [None, "Een cursus in maart"]


def test_a_request_that_was_recorded_stays_fixed(server: Server) -> None:
    draft = begin(server)
    store_by_hand(server, draft, "Een cursus")
    # Under the same identifier, as a request is.
    server.recorder.add("/teksten", {"soort": "claim", "inhoud": "Een cursus"}, draft)
    fixed = fix(server, draft)
    # Without its request, so it was only half sent.
    server.recorder.add("/claims", server.recorder.claim(2027, 100, claim=draft, soort="uitgave"))
    drafts.release(request_to(server), uuid.UUID(draft))
    assert fix(server, draft) == fixed


def test_a_draft_that_was_half_sent_is_found_again(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    draft = begin(server, "Een cursus")
    store_by_hand(server, draft, "Omdat het nodig is")
    server.recorder.add("/teksten", {"soort": "claim", "inhoud": "Een cursus"}, draft)
    fix(server, draft)

    def silent() -> None:
        raise UnavailableError

    def listed() -> bool:
        return any(one["id"] == draft for one in server.recorder.get("/concepten"))

    assert server.recorder.get(f"/concepten/{draft}")["vastgezet"] is True
    assert listed()
    # Who comes back sees what was sent.
    tess = Typist(server, draft, TESS)
    tess.socket = open_socket(server, draft, TESS)
    with pytest.raises(ConnectionClosed) as closed:
        tess.until(lambda: False)
    assert (closed.value.rcvd and closed.value.rcvd.code, str(tess)) == (4409, "Omdat het nodig is")
    with monkeypatch.context() as patch:
        patch.setattr(server.app.state.regelhet, "chronicle", silent)
        # Nothing was recorded since, so nobody has to ask.
        assert listed()
        server.app.state.regelhet.changed()
        assert listed()
        assert server.recorder.get(f"/concepten/{draft}")["vastgezet"] is True
        # Not shown, because it could be a request that this person may not read.
        assert heard_before_closing(open_socket(server, draft, TESS)) == (4409, [])

    claim = server.recorder.add("/claims", server.recorder.claim(2027, 100, claim=draft, soort="uitgave"))
    assert listed()
    explanation = server.recorder.text("bron")
    request = {"toelichting": explanation, "ten_gunste_van": None, "bron": explanation}
    origin = {"vastgelegd_door": str(TESS), "rol": "team", "namens": str(PROGRAMME)}
    server.app.state.regelhet.record(TESS, uuid.uuid4(), REQUEST, request | origin, claim)
    assert server.recorder.client.get(f"/api/v1/concepten/{draft}").status_code == 404
    assert not listed()
    # That it was recorded does not change, so nobody asks RegelHet again.
    monkeypatch.setattr(server.app.state.regelhet, "chronicle", silent)
    assert server.recorder.client.get(f"/api/v1/concepten/{draft}").status_code == 404
    assert heard_before_closing(open_socket(server, draft, TESS)) == (4409, [])
    # Also when RegelHet cannot tell about another one.
    other = begin(server)
    store_by_hand(server, other, "Nog een cursus")
    fix(server, other)
    server.app.state.regelhet.changed()
    shown = {one["id"] for one in server.recorder.get("/concepten")}
    assert other in shown
    assert draft not in shown


def test_a_request_of_which_nobody_knows_the_outcome_stays_fixed(
    server: Server, draft: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    store_by_hand(server, draft, "Een cursus")
    fixed = fix(server, draft)

    def silent() -> None:
        raise UnavailableError

    monkeypatch.setattr(server.app.state.regelhet, "chronicle", silent)
    with pytest.raises(UnavailableError):
        drafts.release(request_to(server), uuid.UUID(draft))
    assert fix(server, draft) == fixed


def test_one_draft_is_sent_by_one_person_at_a_time(server: Server, draft: str) -> None:
    store_by_hand(server, draft, "Een cursus")
    other = begin(server)
    store_by_hand(server, other, "Iets anders")
    with Session(server.app.state.engine) as database, database.begin():
        fixed = drafts.fix(request_to(server), database, uuid.UUID(draft))
        with pytest.raises(HTTPException) as refused:
            fix(server, draft)
        assert (refused.value.status_code, refused.value.detail) == (503, drafts.BUSY)
        assert str(fix(server, other).id) == other
    assert fix(server, draft) == fixed


# The list of drafts


def test_a_draft_is_begun_once_per_key(server: Server) -> None:
    server.recorder.sign_in(str(TESS))
    key = str(uuid.uuid4())
    assert begin(server, " Een cursus ", key) == begin(server, "Een cursus", key) == key
    status, answer = server.recorder.send("/concepten", {"omschrijving": "Iets anders"}, key)
    assert (status, answer["detail"]) == (409, "Deze sleutel hoort bij iets anders. Er is nu niets vastgelegd.")
    draft = server.recorder.get(f"/concepten/{key}")
    assert draft in server.recorder.get("/concepten")
    made_at = datetime.fromisoformat(draft.pop("aangemaakt_op"))
    assert made_at.tzinfo is not None
    assert draft == {"id": key, "omschrijving": "Een cursus", "aangemaakt_door_naam": "Tess Team", "vastgezet": False}


def test_a_draft_does_not_get_the_identifier_of_a_claim(server: Server) -> None:
    claim = server.recorder.add("/teksten", {"soort": "claim", "inhoud": "Een cursus"})
    status, answer = server.recorder.send("/concepten", {"omschrijving": "Een cursus"}, claim)
    assert (status, answer["detail"]) == (409, "Deze sleutel hoort bij iets anders. Er is nu niets vastgelegd.")
    assert server.recorder.client.get(f"/api/v1/concepten/{claim}").status_code == 404


@pytest.mark.parametrize("description", ["", "  ", "x" * 2001, "a\x00b", "\u202eabc", None, 3])
def test_a_description_holds_something_to_read(server: Server, description: Any) -> None:
    status, answer = server.recorder.send("/concepten", {"omschrijving": description})
    assert (status, answer["detail"]) == (400, "Het verzoek klopt niet. Kijk naar: omschrijving.")


def test_a_draft_of_someone_without_a_name_is_still_there(server: Server) -> None:
    nobody = uuid.uuid4()
    draft = uuid.uuid4()
    server.alter(
        insert(Person).values(id=nobody),
        insert(Draft).values(id=draft, description="Verzonnen", made_by=nobody, document=new_document()),
    )
    assert server.recorder.get(f"/concepten/{draft}")["aangemaakt_door_naam"] is None


def test_a_draft_that_is_thrown_away_is_gone_for_everyone(server: Server, draft: str) -> None:
    tess = Typist(server, draft, TESS).come()
    assert server.browser(BO).delete(f"/api/v1/concepten/{draft}").status_code == 204
    assert tess.socket is not None
    assert closing_code(tess.socket) == 4404
    assert closing_code(open_socket(server, draft, TESS)) == 4404
    assert server.recorder.client.delete(f"/api/v1/concepten/{draft}").status_code == 404


def test_a_draft_that_was_sent_is_not_thrown_away(server: Server, draft: str) -> None:
    store_by_hand(server, draft, "Een cursus")
    fix(server, draft)
    response = server.recorder.client.delete(f"/api/v1/concepten/{draft}")
    assert (response.status_code, response.json()["detail"]) == (
        409,
        "Deze aanvraag wordt al verstuurd, en kan niet meer weg.",
    )
