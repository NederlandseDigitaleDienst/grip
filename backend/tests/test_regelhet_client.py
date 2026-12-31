"""The client that the server uses, against an invented RegelHet and against the real one."""

import json
import os
import uuid
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from contextlib import nullcontext
from datetime import UTC, date, datetime, timedelta, tzinfo
from itertools import count
from threading import Event, Lock, Semaphore
from typing import Any

import httpx2
import pytest
import regelhet_client
from everyone import FULL
from regelhet_client import CHRONICLE, FUNCTION_HELD, GRANTER, INSTANCE, MANDATE, accepted

from grip.access.overview import OVERVIEW, Part, readable_overview
from grip.regelhet import client as module
from grip.regelhet.client import PAUSES, SERVER, Fields, RegelHet
from grip.regelhet.errors import (
    BusyError,
    KeyReusedError,
    OccupiedError,
    RefusedError,
    RegelHetError,
    UnavailableError,
    UnexpectedAnswerError,
)

BO, TESS = uuid.UUID(int=1), uuid.UUID(int=2)
RECORD, EXTERNAL = "/api/backoffice/vastleggingen", "/api/backoffice/beheer/vastleggingen"
CLOCK, SET_CLOCK = "/api/klok", "/api/backoffice/klok"
OVERVIEW_PATH, SIGN_IN = "/api/formulier/systeem", "/auth/testlogin"
CASE = "/api/casus"

ORIGIN: Fields = {"bron": "bron-1", "rol": "beheerder", "namens": INSTANCE}
CLAIM: Fields = {
    **ORIGIN,
    "claim": "C-1",
    "soort": "uitgave",
    "begrotingsjaar": 2027,
    "schatting": 12345,
    "aanvrager": "persoon-1",
    "opdrachtnemer": "partij-1",
    "budgethouder": "persoon-2",
}
CHANGE: Fields = {name: value for name, value in CLAIM.items() if name not in ("claim", "soort")}

BUSY = httpx2.Response(409, json={"fout": "the chronicles changed 3 times while the step ran; try again"})
REUSED = httpx2.Response(409, json={"fout": "the idempotency key 'k' was used for another request"})
RECORDED = httpx2.Response(200, json={"id": "feit-1"})


class InventedRegelHet(httpx2.BaseTransport):
    """Gives the answers it is told to, and keeps what it was asked and by whom."""

    def __init__(self) -> None:
        self.answers: dict[str, Callable[[], httpx2.Response]] = {}
        self.asked: list[tuple[str, str, Any, httpx2.Headers]] = []
        self.sessions: dict[str, str] = {}
        self.numbers = count(1)
        self.day = "2026-12-01"

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        path, body = request.url.path, json.loads(request.content or "null")
        if path == SIGN_IN:
            assert "cookie" not in request.headers
            session = f"id={next(self.numbers)}"
            self.sessions[session] = body["sub"]
            self.asked.append(("", path, body, request.headers))
            return httpx2.Response(200, json={}, headers={"set-cookie": f"{session}; Path=/; Secure; HttpOnly"})
        account = self.sessions.get(request.headers["cookie"])
        self.asked.append((account or "", path, body, request.headers))
        if account is None:
            return httpx2.Response(401, json={"fout": "log in first"})
        if path in self.answers:
            return self.answers[path]()
        if path == CASE:
            return httpx2.Response(200, json={"cel": INSTANCE, "andere_cellen": [{"cel": GRANTER}]})
        if path == SET_CLOCK:
            self.day = body["datum"]
        return httpx2.Response(200, json={"datum": self.day})

    def requests(self, path: str) -> list[tuple[str, Any, httpx2.Headers]]:
        return [(account, body, headers) for account, asked, body, headers in self.asked if asked == path]


@pytest.fixture
def invented() -> InventedRegelHet:
    return InventedRegelHet()


@pytest.fixture
def client(invented: InventedRegelHet, monkeypatch: pytest.MonkeyPatch) -> Iterator[RegelHet]:
    monkeypatch.setattr("time.sleep", lambda _: None)
    # Over https a client would send a cookie that it kept along by itself.
    regelhet = RegelHet("https://regelhet.invalid", INSTANCE, GRANTER, invented)
    yield regelhet
    regelhet.close()


def overview_answer(overview: object) -> Callable[[], httpx2.Response]:
    return lambda: httpx2.Response(200, json={"systeem": {"lezer": SERVER, "overzicht": overview}, "controles": {}})


def inconsistent(part: Part, numbers: Iterator[int]) -> dict[str, Any]:
    """An overview with every field, in which no total is the sum of anything."""
    overview: dict[str, Any] = {}
    for name, field in part.fields.items():
        if not isinstance(field, Part):
            overview[name] = next(numbers)
        elif name in ("planning", "prognose"):
            overview[name] = inconsistent(field, numbers)
        else:
            overview[name] = [inconsistent(field, numbers) for _ in range(2)]
    return overview


# The large ones do not fit in a floating point number.
@pytest.mark.parametrize("numbers", [count(1, 7), count(2**53 + 1, 2), count(-1, -7)], ids=["small", "large", "below"])
def test_amounts_that_do_not_add_up_arrive_as_regelhet_gave_them(
    client: RegelHet, invented: InventedRegelHet, numbers: Iterator[int]
) -> None:
    given = inconsistent(OVERVIEW, numbers)
    invented.answers[OVERVIEW_PATH] = overview_answer(given)
    arrived = client.overview(2027)
    # As text, because in Python 1, 1.0 and True are equal.
    assert json.dumps(arrived) == json.dumps(given)
    for role in FULL:
        assert json.dumps(readable_overview([role], arrived)) == json.dumps(given)
    assert invented.requests(OVERVIEW_PATH)[0][:2] == (
        SERVER,
        {"artikel": "budget#1", "velden": {"begrotingsjaar": 2027}},
    )


@pytest.mark.parametrize("names", [("anders", GRANTER), (INSTANCE, "anders"), (GRANTER, INSTANCE)])
def test_there_are_no_amounts_from_a_regelhet_with_other_names(names: tuple[str, str]) -> None:
    client = RegelHet(os.environ["GRIP_REGELHET_TEST_URL"], *names)
    with pytest.raises(UnexpectedAnswerError, match="RegelHet runs for"):
        client.overview(2027)
    with pytest.raises(UnexpectedAnswerError, match="RegelHet runs for"):
        client.preview_claim(2027, "uitgave", 100, None)
    client.close()


def failed() -> httpx2.Response:
    raise httpx2.ReadTimeout("cut")


@pytest.mark.parametrize(
    ("answer", "error", "tells"),
    [
        (lambda: RECORDED, None, True),
        # Perhaps recorded, or recorded and not checked.
        (failed, UnavailableError, True),
        (lambda: httpx2.Response(500), UnavailableError, True),
        (lambda: httpx2.Response(200, json={"id": "feit-1", "__unknown": True}), UnexpectedAnswerError, True),
        (lambda: httpx2.Response(422, json={"fout": "no"}), RefusedError, False),
        (lambda: REUSED, KeyReusedError, False),
        (lambda: BUSY, BusyError, False),
    ],
    ids=["recorded", "no answer", "failed", "unchecked", "refused", "another key", "busy"],
)
def test_open_screens_hear_of_what_was_or_can_have_been_recorded(
    client: RegelHet,
    invented: InventedRegelHet,
    answer: Callable[[], httpx2.Response],
    error: type[RegelHetError] | None,
    tells: bool,
) -> None:
    invented.answers[RECORD] = answer
    before = client.latest_change
    with pytest.raises(error) if error else nullcontext():
        client.record(BO, uuid.uuid4(), "claim_op_budget#1#CLAIM", CLAIM)
    assert (client.latest_change != before) is tells


def test_a_fact_goes_to_regelhet_as_it_is(client: RegelHet, invented: InventedRegelHet) -> None:
    invented.answers |= {RECORD: lambda: RECORDED, EXTERNAL: lambda: RECORDED}
    amounts = [{"jaar": 2027, "bedrag": 2**53 + 1}, {"jaar": 2028, "bedrag": 3}]
    key = uuid.uuid4()
    assert client.record(BO, key, "planning_budget#2#WIJZIGING", {**ORIGIN, "jaren": amounts}, "feit-0") == "feit-1"
    [(account, body, headers)] = invented.requests(RECORD)
    assert (account, headers["idempotency-key"]) == (str(BO), str(key))
    assert body == {
        "cel": INSTANCE,
        "feit": "planning_budget#2#WIJZIGING",
        "velden": {**ORIGIN, "jaren": amounts, "vastgelegd_door": str(BO)},
        "verwijst_naar": "feit-0",
    }
    client.record(BO, uuid.uuid4(), "toekenning_budget#4#INTREKKING", ORIGIN)
    assert invented.requests(EXTERNAL)[0][1]["cel"] == GRANTER
    assert "verwijst_naar" not in invented.requests(EXTERNAL)[0][1]


def test_everyone_acts_in_a_session_of_their_own(client: RegelHet, invented: InventedRegelHet) -> None:
    invented.answers |= {RECORD: lambda: RECORDED, OVERVIEW_PATH: overview_answer({})}
    for person in (BO, TESS, BO, TESS):
        # Whoever is named in the fields, the fact names who is signed in.
        client.record(person, uuid.uuid4(), "claim_op_budget#1#CLAIM", {**CLAIM, "vastgelegd_door": "iemand anders"})
        client.overview(2027)
    recorded = [(account, body["velden"]["vastgelegd_door"]) for account, body, _ in invented.requests(RECORD)]
    assert recorded == [(str(person), str(person)) for person in (BO, TESS, BO, TESS)]
    assert {account for account, *_ in invented.requests(SET_CLOCK) + invented.requests(OVERVIEW_PATH)} == {SERVER}
    assert Counter(body["sub"] for _, body, _ in invented.requests(SIGN_IN)) == {str(BO): 1, str(TESS): 1, SERVER: 1}


def test_an_ended_session_starts_again_for_the_same_person(client: RegelHet, invented: InventedRegelHet) -> None:
    invented.answers[RECORD] = lambda: RECORDED
    key = uuid.uuid4()
    client.record(BO, uuid.uuid4(), "claim_op_budget#1#CLAIM", CLAIM)
    invented.sessions.clear()
    client.record(BO, key, "claim_op_budget#1#CLAIM", CLAIM)
    before, ended, again = invented.requests(RECORD)
    assert [before[0], ended[0], again[0]] == [str(BO), "", str(BO)]
    assert ended[1] == again[1]
    assert ended[2]["idempotency-key"] == again[2]["idempotency-key"] == str(key)


def test_a_regelhet_that_keeps_refusing_the_session_is_not_asked_forever(
    client: RegelHet, invented: InventedRegelHet
) -> None:
    invented.answers[OVERVIEW_PATH] = lambda: httpx2.Response(401, json={"fout": "log in first"})
    with pytest.raises(UnexpectedAnswerError):
        client.overview(2027)
    assert len(invented.requests(OVERVIEW_PATH)) == 2


def test_the_clock_is_set_to_today_before_every_read_and_every_attempt_to_write(
    client: RegelHet, invented: InventedRegelHet, monkeypatch: pytest.MonkeyPatch
) -> None:
    days = [date(2027, 3, day) for day in range(1, 5)]
    today = iter(days)
    monkeypatch.setattr(module, "today", lambda: next(today))
    answers = iter([BUSY, BUSY, RECORDED])
    invented.answers |= {RECORD: lambda: next(answers), OVERVIEW_PATH: overview_answer({})}
    client.record(BO, uuid.uuid4(), "claim_op_budget#1#CLAIM", CLAIM)
    client.overview(2027)
    steps = [path for _, path, _, _ in invented.asked if path not in (SIGN_IN, CASE)]
    assert steps[::3] == [CLOCK] * 4
    assert steps[1::3] == [SET_CLOCK] * 4
    assert steps[2::3] == [RECORD, RECORD, RECORD, OVERVIEW_PATH]
    assert [body["datum"] for _, body, _ in invented.requests(SET_CLOCK)] == [day.isoformat() for day in days]


@pytest.mark.parametrize("ahead", [0, 1])
def test_the_clock_is_never_set_back(client: RegelHet, invented: InventedRegelHet, ahead: int) -> None:
    invented.day = (module.today() + timedelta(days=ahead)).isoformat()
    invented.answers |= {RECORD: lambda: RECORDED, OVERVIEW_PATH: overview_answer({})}
    client.record(BO, uuid.uuid4(), "claim_op_budget#1#CLAIM", CLAIM)
    client.overview(2027)
    assert len(invented.requests(CLOCK)) == 2
    assert invented.requests(SET_CLOCK) == []


@pytest.mark.parametrize("day", [(module.today() + timedelta(days=2)).isoformat(), "morgen", None])
def test_a_wrong_clock_stops_everything(client: RegelHet, invented: InventedRegelHet, day: Any) -> None:
    invented.day = day
    with pytest.raises(UnexpectedAnswerError, match="clock"):
        client.record(BO, uuid.uuid4(), "claim_op_budget#1#CLAIM", CLAIM)
    with pytest.raises(UnexpectedAnswerError, match="clock"):
        client.overview(2027)
    assert invented.requests(SET_CLOCK) + invented.requests(RECORD) + invented.requests(OVERVIEW_PATH) == []


def test_a_request_that_waits_for_the_clock_past_midnight_sets_the_new_day(
    client: RegelHet, invented: InventedRegelHet, monkeypatch: pytest.MonkeyPatch
) -> None:
    waits = Event()

    class Watched:
        def __init__(self) -> None:
            self.lock = Lock()

        def __enter__(self) -> None:
            waits.set()
            self.lock.acquire()

        def __exit__(self, *_: object) -> None:
            self.lock.release()

    watched = Watched()
    monkeypatch.setattr(client, "_setting_the_clock", watched)
    monkeypatch.setattr(module, "today", lambda: date(2026, 12, 31))
    invented.answers[OVERVIEW_PATH] = overview_answer({})
    with ThreadPoolExecutor(1) as pool:
        with watched.lock:
            asked = pool.submit(client.overview, 2027)
            assert waits.wait(5), "the clock is set without waiting for a turn"
            monkeypatch.setattr(module, "today", lambda: date(2027, 1, 1))
        asked.result(5)
    assert [body["datum"] for _, body, _ in invented.requests(SET_CLOCK)] == ["2027-01-01"]


def test_today_is_the_day_in_the_netherlands(monkeypatch: pytest.MonkeyPatch) -> None:
    class LateInTheEvening(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> LateInTheEvening:
            return cls(2026, 12, 31, 23, 30, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(module, "datetime", LateInTheEvening)
    assert module.today() == date(2027, 1, 1)


def test_a_busy_regelhet_gets_the_same_fact_with_the_same_key_again(
    client: RegelHet, invented: InventedRegelHet
) -> None:
    answers = iter([BUSY] * len(PAUSES) + [RECORDED])
    invented.answers[RECORD] = lambda: next(answers)
    assert client.record(BO, uuid.uuid4(), "claim_op_budget#1#CLAIM", CLAIM) == "feit-1"
    sent = {
        (account, json.dumps(body), headers["idempotency-key"]) for account, body, headers in invented.requests(RECORD)
    }
    assert len(sent) == 1


def test_a_regelhet_that_stays_busy_is_an_error_and_the_next_write_goes_on(
    client: RegelHet, invented: InventedRegelHet
) -> None:
    invented.answers[RECORD] = lambda: BUSY
    with pytest.raises(BusyError):
        client.record(BO, uuid.uuid4(), "claim_op_budget#1#CLAIM", CLAIM)
    assert len(invented.requests(RECORD)) == len(PAUSES) + 1
    invented.answers[RECORD] = lambda: RECORDED
    assert client.record(BO, uuid.uuid4(), "claim_op_budget#1#CLAIM", CLAIM) == "feit-1"


def test_a_write_does_not_wait_forever_for_its_turn(
    client: RegelHet, invented: InventedRegelHet, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(module, "TURN", 0.01)
    with client._recording, pytest.raises(BusyError):
        client.record(BO, uuid.uuid4(), "claim_op_budget#1#CLAIM", CLAIM)
    assert invented.requests(RECORD) == []


PREVIEW: dict[str, object] = {"gegevens_kloppen": True, "betaling_klopt": True}


class Computing:
    """A RegelHet that keeps every question about the budget until it may answer, and counts how many it has."""

    def __init__(self, invented: InventedRegelHet) -> None:
        self.started, self.go_on, self._counting = Semaphore(0), Event(), Lock()
        self.now = self.most = 0
        invented.answers[OVERVIEW_PATH] = self.answer

    def answer(self) -> httpx2.Response:
        with self._counting:
            self.now += 1
            self.most = max(self.most, self.now)
        self.started.release()
        assert self.go_on.wait(5)
        with self._counting:
            self.now -= 1
        return httpx2.Response(200, json={"systeem": {"overzicht": {}, "voorvertoning": dict(PREVIEW)}})


def test_regelhet_gets_one_question_about_the_budget_at_a_time(client: RegelHet, invented: InventedRegelHet) -> None:
    computing = Computing(invented)
    with ThreadPoolExecutor(4) as pool:
        asked: list[Future[object]] = [pool.submit(client.overview, 2027) for _ in range(2)]
        asked += [pool.submit(client.preview_claim, 2027, "uitgave", 1, None) for _ in range(2)]
        assert computing.started.acquire(timeout=5)
        assert not computing.started.acquire(timeout=0.2), "a second question reached RegelHet"
        computing.go_on.set()
        for question in asked:
            question.result(5)
    assert (computing.most, len(invented.requests(OVERVIEW_PATH))) == (1, 4)


def test_a_question_does_not_wait_forever_and_holds_up_nothing_else(
    client: RegelHet, invented: InventedRegelHet, monkeypatch: pytest.MonkeyPatch
) -> None:
    computing = Computing(invented)
    invented.answers |= {RECORD: lambda: RECORDED, CHRONICLE: lambda: httpx2.Response(200, json={"grammen": []})}
    monkeypatch.setattr(module, "QUESTION_TURN", 0.05)
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(client.overview, 2027)
        assert computing.started.acquire(timeout=5)
        with pytest.raises(OccupiedError):
            client.overview(2027)
        assert client.record(BO, uuid.uuid4(), "claim_op_budget#1#CLAIM", CLAIM) == "feit-1"
        assert client.chronicle() == []
        computing.go_on.set()
        first.result(5)
    assert len(invented.requests(OVERVIEW_PATH)) == 1
    assert client.overview(2027) == {}


def test_only_a_few_questions_wait_for_their_turn(client: RegelHet, invented: InventedRegelHet) -> None:
    computing = Computing(invented)
    with ThreadPoolExecutor(module.QUESTIONS_AT_ONCE + 1) as pool:
        asked = [pool.submit(client.overview, 2027) for _ in range(module.QUESTIONS_AT_ONCE + 1)]
        # The one that finds no room is refused at once, long before a turn would time out.
        refused = next(as_completed(asked, timeout=5))
        assert isinstance(refused.exception(), OccupiedError)
        computing.go_on.set()
        answered = [question for question in asked if question is not refused]
        assert [question.result(5) for question in answered] == [{}] * module.QUESTIONS_AT_ONCE
    assert computing.most == 1


@pytest.mark.parametrize("failure", [httpx2.Response(500), httpx2.ConnectError("gone")], ids=["answer", "no answer"])
def test_a_question_that_fails_gives_its_turn_back(
    client: RegelHet,
    invented: InventedRegelHet,
    monkeypatch: pytest.MonkeyPatch,
    failure: httpx2.Response | httpx2.ConnectError,
) -> None:
    def fails() -> httpx2.Response:
        if isinstance(failure, Exception):
            raise failure
        return failure

    monkeypatch.setattr(module, "QUESTION_TURN", 0.01)
    invented.answers[OVERVIEW_PATH] = fails
    for _ in range(module.QUESTIONS_AT_ONCE + 1):
        with pytest.raises(UnavailableError):
            client.overview(2027)


REFUSED = httpx2.Response(422, json={"fout": "refused"})
WRITE_ERRORS: dict[str, tuple[httpx2.Response, type[RegelHetError]]] = {
    "refused": (REFUSED, RefusedError),
    "an unknown fact": (httpx2.Response(404, json={"fout": "there is no record with this id"}), RefusedError),
    "a key of another fact": (REUSED, KeyReusedError),
    "failed": (httpx2.Response(500, json={"fout": "the server failed"}), UnavailableError),
    "at capacity": (httpx2.Response(503, json={"fout": "try again in a moment"}), UnavailableError),
    "not allowed": (httpx2.Response(403, json={"fout": "you may not do this"}), UnexpectedAnswerError),
    "a wrong request": (httpx2.Response(422, text="Failed to deserialize"), UnexpectedAnswerError),
    "another address": (httpx2.Response(404), UnexpectedAnswerError),
    "a redirect": (httpx2.Response(302, headers={"location": "https://elsewhere.invalid"}), UnexpectedAnswerError),
    "no identifier": (httpx2.Response(200, json={}), UnexpectedAnswerError),
    "no object": (httpx2.Response(200, json=["feit-1"]), UnexpectedAnswerError),
}


@pytest.mark.parametrize("name", WRITE_ERRORS)
def test_an_error_while_writing_is_sent_once(client: RegelHet, invented: InventedRegelHet, name: str) -> None:
    response, error = WRITE_ERRORS[name]
    invented.answers[RECORD] = lambda: response
    with pytest.raises(RegelHetError) as raised:
        client.record(BO, uuid.uuid4(), "claim_op_budget#1#CLAIM", CLAIM)
    assert raised.type is error
    assert len(invented.requests(RECORD)) == 1
    assert getattr(raised.value, "recorded", None) is None


def test_a_check_on_an_unknown_value_is_an_error_that_names_the_fact(
    client: RegelHet, invented: InventedRegelHet
) -> None:
    checks = [{"klopt": {"__unknown": True, "missing": []}}]
    invented.answers[RECORD] = lambda: httpx2.Response(200, json={"id": "feit-1", "controles": checks})
    with pytest.raises(UnexpectedAnswerError, match="feit-1") as raised:
        client.record(BO, uuid.uuid4(), "claim_op_budget#1#CLAIM", CLAIM)
    assert raised.value.recorded == "feit-1"


def test_a_recorded_fact_has_its_identifier_whatever_else_the_answer_holds(
    client: RegelHet, invented: InventedRegelHet
) -> None:
    invented.answers[RECORD] = lambda: httpx2.Response(200, json={"id": "feit-1", "outputs": {"deel": 0.5}})
    assert client.record(BO, uuid.uuid4(), "claim_op_budget#1#CLAIM", CLAIM) == "feit-1"


def test_a_fact_of_an_unknown_regulation_is_refused(client: RegelHet, invented: InventedRegelHet) -> None:
    with pytest.raises(RefusedError):
        client.record(BO, uuid.uuid4(), "verzonnen_regeling#1#CLAIM", CLAIM)
    assert invented.asked == []


READ_ERRORS: dict[str, tuple[httpx2.Response, type[RegelHetError]]] = {
    "refused": (REFUSED, UnexpectedAnswerError),
    "failed": (httpx2.Response(500, json={"fout": "the server failed"}), UnavailableError),
    "no json": (httpx2.Response(200, text="<html>"), UnexpectedAnswerError),
    "nothing filled": (httpx2.Response(200, json={"systeem": {}, "systeem_fout": "x"}), UnexpectedAnswerError),
    "an unknown overview": (overview_answer(None)(), UnexpectedAnswerError),
    "an unknown amount": (overview_answer({"budget": None})(), UnexpectedAnswerError),
    "an unknown amount in a table": (overview_answer({"claims": [{"bedrag": None}]})(), UnexpectedAnswerError),
    "half a cent": (overview_answer({"budget": 100.5})(), UnexpectedAnswerError),
    "a rounded amount": (overview_answer({"budget": 100.0})(), UnexpectedAnswerError),
    "not a number": (httpx2.Response(200, text='{"systeem": {"overzicht": {"budget": NaN}}}'), UnexpectedAnswerError),
}


@pytest.mark.parametrize("name", READ_ERRORS)
def test_an_error_while_reading_gives_no_overview(client: RegelHet, invented: InventedRegelHet, name: str) -> None:
    response, error = READ_ERRORS[name]
    invented.answers[OVERVIEW_PATH] = lambda: response
    with pytest.raises(RegelHetError) as raised:
        client.overview(2027)
    assert raised.type is error


def preview_answer(preview: object) -> Callable[[], httpx2.Response]:
    return lambda: httpx2.Response(200, json={"systeem": {"voorvertoning": preview}, "controles": {}})


PREVIEW = {
    "telt_mee": True,
    "beschikbaar": 2**53 + 1,
    "tekort": -7,
    "reden_nodig": False,
    "gegevens_kloppen": True,
    "betaling_klopt": True,
}


def test_a_preview_comes_as_regelhet_gave_it_and_asks_for_no_fact(client: RegelHet, invented: InventedRegelHet) -> None:
    invented.answers[OVERVIEW_PATH] = preview_answer(PREVIEW)
    checks = ("gegevens_kloppen", "betaling_klopt")
    assert client.preview_claim(2027, "uitgave", 12345, "C-1") == {
        name: value for name, value in PREVIEW.items() if name not in checks
    }
    [(account, body, headers)] = invented.requests(OVERVIEW_PATH)
    fields = {"begrotingsjaar": 2027, "soort": "uitgave", "schatting": 12345, "betaald_uit": "C-1"}
    assert (account, body) == (SERVER, {"artikel": "budget#13", "velden": fields})
    assert "idempotency-key" not in headers
    assert not invented.requests(RECORD)


@pytest.mark.parametrize("check", ["gegevens_kloppen", "betaling_klopt"])
def test_a_preview_of_an_impossible_claim_is_refused(client: RegelHet, invented: InventedRegelHet, check: str) -> None:
    invented.answers[OVERVIEW_PATH] = preview_answer(PREVIEW | {check: False})
    with pytest.raises(RefusedError) as refused:
        client.preview_claim(2027, "uitgave", 12345, None)
    assert refused.value.rule == check
    for wrong in ({name: value for name, value in PREVIEW.items() if name != check}, PREVIEW | {check: "ja"}):
        invented.answers[OVERVIEW_PATH] = preview_answer(wrong)
        with pytest.raises(UnexpectedAnswerError):
            client.preview_claim(2027, "uitgave", 12345, None)


@pytest.mark.parametrize("amount", [None, 0.5])
def test_a_preview_with_an_unusable_amount_is_an_error(
    client: RegelHet, invented: InventedRegelHet, amount: float | None
) -> None:
    invented.answers[OVERVIEW_PATH] = preview_answer(PREVIEW | {"tekort": amount})
    with pytest.raises(UnexpectedAnswerError):
        client.preview_claim(2027, "uitgave", 12345, None)


MANDATES: dict[str, list[dict[str, object]]] = {
    "mandaten": [{"mandaat": "M-1", "maximum": None, "laatste_dag": None, "geldt": True}],
    "functievervullingen": [{"functievervulling": "V-1", "persoon": "persoon-1", "laatste_dag": None}],
}


def test_the_mandates_come_as_regelhet_gave_them(client: RegelHet, invented: InventedRegelHet) -> None:
    invented.answers[OVERVIEW_PATH] = lambda: httpx2.Response(200, json={"systeem": {"mandaatregister": MANDATES}})
    assert client.mandates() == MANDATES
    [(account, body, _)] = invented.requests(OVERVIEW_PATH)
    assert (account, body) == (SERVER, {"artikel": "budget#16", "velden": {}})


REQUEST: dict[str, object] = {
    "claim": "C-1",
    "bedrag": 2**53 + 1,
    "beslisser": None,
    "besluit": None,
    "bevoegden": [{"persoon": "persoon-1", "mandaten": ["M-1", "M-2"]}, {"persoon": "persoon-2", "mandaten": ["M-1"]}],
}


def requests_answer(requests: object) -> Callable[[], httpx2.Response]:
    return lambda: httpx2.Response(200, json={"systeem": {"aanvragen": requests}})


def test_the_requests_say_who_may_decide_with_which_mandate(client: RegelHet, invented: InventedRegelHet) -> None:
    decided = REQUEST | {"claim": "C-2", "bevoegden": [], "besluit": {"dag": "2027-03-01", "reden": None}}
    invented.answers[OVERVIEW_PATH] = requests_answer([REQUEST, decided])
    pairs = [("persoon-1", "M-1"), ("persoon-1", "M-2"), ("persoon-2", "M-1")]
    may_decide = [{"persoon": person, "mandaat": mandate} for person, mandate in pairs]
    assert client.requests() == [REQUEST | {"bevoegden": may_decide}, decided]
    [(account, body, _)] = invented.requests(OVERVIEW_PATH)
    assert (account, body) == (SERVER, {"artikel": "budget#19", "velden": {}})


def test_without_requests_the_list_is_empty(client: RegelHet, invented: InventedRegelHet) -> None:
    invented.answers[OVERVIEW_PATH] = requests_answer([])
    assert client.requests() == []


@pytest.mark.parametrize("wrong", [None, {}, [REQUEST | {"bedrag": None}], [REQUEST | {"besluit": {"dag": None}}]])
def test_requests_with_an_unknown_value_are_an_error(
    client: RegelHet, invented: InventedRegelHet, wrong: object
) -> None:
    invented.answers[OVERVIEW_PATH] = requests_answer(wrong)
    with pytest.raises(UnexpectedAnswerError):
        client.requests()


@pytest.mark.parametrize(("table", "field"), [("mandaten", "geldt"), ("functievervullingen", "persoon")])
def test_an_unknown_value_in_the_mandates_is_an_error(
    client: RegelHet, invented: InventedRegelHet, table: str, field: str
) -> None:
    wrong = {**MANDATES, table: [MANDATES[table][0] | {field: None}]}
    invented.answers[OVERVIEW_PATH] = lambda: httpx2.Response(200, json={"systeem": {"mandaatregister": wrong}})
    with pytest.raises(UnexpectedAnswerError, match=f"{table}.{field}"):
        client.mandates()


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        (httpx2.Response(500, json={"fout": "x"}), UnavailableError),
        (httpx2.Response(422, text=""), UnexpectedAnswerError),
        (httpx2.Response(409, json={"fout": "try again"}), UnexpectedAnswerError),
        (RECORDED, UnexpectedAnswerError),
    ],
)
def test_an_unclear_answer_about_a_key_is_an_error(
    client: RegelHet, invented: InventedRegelHet, answer: httpx2.Response, error: type[RegelHetError]
) -> None:
    invented.answers[RECORD] = lambda: answer
    with pytest.raises(error):
        client.used_before(BO, uuid.uuid4())


def test_the_facts_come_as_regelhet_gave_them(client: RegelHet, invented: InventedRegelHet) -> None:
    facts = [{"id": "feit-1", "fields": {"schatting": 2**53 + 1}}]
    invented.answers[CHRONICLE] = lambda: httpx2.Response(200, json={"grammen": facts})
    assert client.chronicle() == facts
    assert [account for account, *_ in invented.requests(CHRONICLE)] == [SERVER]


def test_an_answer_without_facts_is_an_error(client: RegelHet, invented: InventedRegelHet) -> None:
    invented.answers[CHRONICLE] = lambda: httpx2.Response(200, json={})
    with pytest.raises(UnexpectedAnswerError):
        client.chronicle()


def test_what_may_be_empty_stays_empty(client: RegelHet, invented: InventedRegelHet) -> None:
    given = {"claims": [{"betaald_uit": None}], "planning": {"regels": [{"reden": None}]}}
    invented.answers[OVERVIEW_PATH] = overview_answer(given)
    assert client.overview(2027) == given


@pytest.mark.parametrize("path", [SIGN_IN, CLOCK, SET_CLOCK])
def test_without_a_session_or_a_clock_nothing_is_recorded(
    client: RegelHet, invented: InventedRegelHet, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    broken = httpx2.Response(500, json={"fout": "the server failed"})
    handle = invented.handle_request
    monkeypatch.setattr(invented, "handle_request", lambda asked: broken if asked.url.path == path else handle(asked))
    with pytest.raises(UnavailableError):
        client.record(BO, uuid.uuid4(), "claim_op_budget#1#CLAIM", CLAIM)
    assert invented.requests(RECORD) == []


# From here on the real RegelHet.


@pytest.fixture
def real(regelhet: regelhet_client.RegelHet) -> Iterator[RegelHet]:
    accepted(regelhet.call("POST", "/api/backoffice/testomgeving/leegmaken", regelhet.administrator))
    client = RegelHet(os.environ["GRIP_REGELHET_TEST_URL"], INSTANCE, GRANTER)
    yield client
    client.close()


def chronicle(regelhet: regelhet_client.RegelHet) -> dict[str, Any]:
    response = accepted(regelhet.call("GET", CHRONICLE, regelhet.administrator))
    answer: dict[str, Any] = response.json()
    return answer


def test_a_grant_and_a_claim_show_up_in_the_overview(real: RegelHet, regelhet: regelhet_client.RegelHet) -> None:
    years = [{"jaar": 2027, "bedrag": 100000, "indicatief": False}]
    grant = {**ORIGIN, "namens": GRANTER, "toekenning": "TK-1", "ontvanger": INSTANCE, "basis": "brief", "jaren": years}
    real.record(BO, uuid.uuid4(), "toekenning_budget#1#TOEKENNING", grant)
    claim = real.record(TESS, uuid.uuid4(), "claim_op_budget#1#CLAIM", CLAIM)
    real.record(TESS, uuid.uuid4(), "claim_op_budget#1#WIJZIGING", {**CHANGE, "schatting": 200}, claim)
    overview = real.overview(2027)
    assert (overview["budget"], overview["voorzien"], overview["beschikbaar"]) == (100000, 200, 99800)
    assert readable_overview([FULL[0]], overview) == overview
    clock = accepted(regelhet.call("GET", "/api/klok", regelhet.administrator)).json()
    assert clock["datum"] == module.today().isoformat()


def test_a_mandate_and_who_holds_its_function_show_up_in_the_register(real: RegelHet) -> None:
    given: dict[str, Any] = {**ORIGIN, **MANDATE}
    held: dict[str, Any] = {**ORIGIN, **FUNCTION_HELD, "persoon": str(TESS)}
    mandate = real.record(BO, uuid.uuid4(), "mandaatregister#1#MANDAAT", given)
    real.record(BO, uuid.uuid4(), "mandaatregister#2#FUNCTIEVERVULLING", held)
    real.record(BO, uuid.uuid4(), "mandaatregister#3#BEEINDIGING", {**ORIGIN, "laatste_dag": "2027-12-31"}, mandate)
    register = real.mandates()
    [found], [holder] = register["mandaten"], register["functievervullingen"]
    assert (found["mandaat"], found["laatste_dag"]) == ("M-0", "2027-12-31")
    assert (holder["functievervulling"], holder["persoon"]) == ("V-0", str(TESS))


class KeptAnswers(httpx2.HTTPTransport):
    """The real RegelHet, with what it says that it recorded. It gives nobody the facts of the granter later on."""

    def __init__(self) -> None:
        super().__init__()
        self.recorded: list[Any] = []

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        response = super().handle_request(request)
        if request.url.path == EXTERNAL:
            response.read()
            self.recorded.append(response.json())
        return response


@pytest.mark.usefixtures("real")
def test_every_fact_about_a_grant_names_its_granter() -> None:
    """So a second granter can come later without a change to what was recorded (GDR 0034)."""
    kept = KeptAnswers()
    client = RegelHet(os.environ["GRIP_REGELHET_TEST_URL"], INSTANCE, GRANTER, kept)
    origin = {**ORIGIN, "namens": "iemand anders"}
    change = {**origin, "basis": "brief", "jaren": [{"jaar": 2027, "bedrag": 100, "indicatief": False}]}
    given = {**change, "toekenning": "TK-1", "ontvanger": INSTANCE}
    grant = client.record(BO, uuid.uuid4(), "toekenning_budget#1#TOEKENNING", given)
    client.record(BO, uuid.uuid4(), "toekenning_budget#1#WIJZIGING", change, grant)
    client.record(BO, uuid.uuid4(), "toekenning_budget#1#CORRECTIE", change, grant)
    without = {name: value for name, value in origin.items() if name != "namens"}
    client.record(BO, uuid.uuid4(), "toekenning_budget#4#INTREKKING", without, grant)
    client.close()
    assert [(f["recording_actor"], f["fields"]["namens"]) for f in kept.recorded] == [(GRANTER, GRANTER)] * 4


def test_regelhet_knows_who_acts(real: RegelHet) -> None:
    for account in (str(BO), str(TESS), SERVER, str(BO)):
        assert real._request(account, "GET", "/api/ik", None).json()["sub"] == account


def test_the_same_key_records_once(real: RegelHet, regelhet: regelhet_client.RegelHet) -> None:
    key = uuid.uuid4()
    first = real.record(BO, key, "claim_op_budget#1#CLAIM", CLAIM)
    assert real.record(BO, key, "claim_op_budget#1#CLAIM", CLAIM) == first
    with pytest.raises(KeyReusedError):
        real.record(BO, key, "claim_op_budget#1#CLAIM", {**CLAIM, "schatting": 1})
    with pytest.raises(KeyReusedError):
        real.record(TESS, key, "claim_op_budget#1#CLAIM", CLAIM)
    assert chronicle(regelhet)["kop"] == 1


def test_regelhet_knows_whether_a_key_was_used_and_records_nothing(
    real: RegelHet, regelhet: regelhet_client.RegelHet
) -> None:
    keys = [uuid.uuid4(), uuid.uuid4()]
    assert not any(real.used_before(BO, key) for key in keys)
    # Asking does not use up the key.
    real.record(BO, keys[0], "claim_op_budget#1#CLAIM", CLAIM)
    before = chronicle(regelhet)
    assert [real.used_before(person, key) for person in (BO, TESS) for key in keys] == [True, False, True, False]
    assert chronicle(regelhet) == before


def test_a_refusal_names_the_check_that_failed(real: RegelHet) -> None:
    real.record(BO, uuid.uuid4(), "claim_op_budget#1#CLAIM", CLAIM)
    for wrong, rule in ((CLAIM, "claim_is_nieuw"), ({**CLAIM, "claim": "C-2", "schatting": -1}, "gegevens_kloppen")):
        with pytest.raises(RefusedError) as refused:
            real.record(BO, uuid.uuid4(), "claim_op_budget#1#CLAIM", wrong)
        assert refused.value.rule == rule


def test_a_value_that_looks_like_an_unknown_one_is_just_a_value(
    real: RegelHet, regelhet: regelhet_client.RegelHet
) -> None:
    real.record(BO, uuid.uuid4(), "claim_op_budget#1#CLAIM", {**CLAIM, "opdrachtnemer": "partij__unknown"})
    assert chronicle(regelhet)["kop"] == 1


def test_two_servers_around_midnight(
    real: RegelHet, regelhet: regelhet_client.RegelHet, monkeypatch: pytest.MonkeyPatch
) -> None:
    today = module.today()
    ahead = RegelHet(os.environ["GRIP_REGELHET_TEST_URL"], INSTANCE, GRANTER)
    monkeypatch.setattr(module, "today", lambda: today + timedelta(days=1))
    ahead.record(TESS, uuid.uuid4(), "claim_op_budget#1#CLAIM", CLAIM)
    ahead.close()
    monkeypatch.setattr(module, "today", lambda: today)
    real.record(BO, uuid.uuid4(), "claim_op_budget#1#CLAIM", {**CLAIM, "claim": "C-2"})
    assert {row["claim"] for row in real.overview(2027)["claims"]} == {"C-1", "C-2"}


def test_regelhet_refuses_a_wrong_fact(real: RegelHet, regelhet: regelhet_client.RegelHet) -> None:
    with pytest.raises(RefusedError):
        real.record(BO, uuid.uuid4(), "claim_op_budget#1#CLAIM", {**CLAIM, "schatting": -1})
    with pytest.raises(RefusedError):
        real.record(BO, uuid.uuid4(), "claim_op_budget#8#INTREKKING", ORIGIN, "bestaat-niet")
    assert chronicle(regelhet)["kop"] == 0


def test_a_session_that_ended_in_regelhet_starts_again(real: RegelHet, regelhet: regelhet_client.RegelHet) -> None:
    real.record(BO, uuid.uuid4(), "claim_op_budget#1#CLAIM", CLAIM)
    for account in (str(BO), SERVER):
        assert regelhet.call("GET", "/auth/logout", real._session(account)).status_code == 303
    real.record(BO, uuid.uuid4(), "claim_op_budget#1#CLAIM", {**CLAIM, "claim": "C-2"})
    assert chronicle(regelhet)["kop"] == 2


def test_simultaneous_writes_of_several_servers_all_arrive_once(
    real: RegelHet, regelhet: regelhet_client.RegelHet
) -> None:
    people = [uuid.uuid4() for _ in range(4)]
    # Each has turns of its own, so these get in each other's way.
    servers = [RegelHet(os.environ["GRIP_REGELHET_TEST_URL"], INSTANCE, GRANTER) for _ in range(4)]

    def record(number: int) -> tuple[str, str]:
        person = people[number % 3]
        fields = {**CLAIM, "claim": f"C-{number}", "schatting": number}
        return servers[number % 4].record(person, uuid.uuid4(), "claim_op_budget#1#CLAIM", fields), str(person)

    with ThreadPoolExecutor(8) as pool:
        recorded = dict(pool.map(record, range(24)))
    found = {gram["id"]: gram for gram in chronicle(regelhet)["grammen"]}
    assert found.keys() == recorded.keys()
    assert len(recorded) == 24
    for identifier, person in recorded.items():
        assert f'"{person}"' in json.dumps(found[identifier])
    shown = {row["claim"]: row["bedrag"] for row in real.overview(2027)["claims"]}
    assert shown == {f"C-{number}": number for number in range(24)}
    for server in servers:
        server.close()


@pytest.mark.usefixtures("real")
def test_a_proxy_in_the_environment_is_not_used(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:1")
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    client = RegelHet(os.environ["GRIP_REGELHET_TEST_URL"], INSTANCE, GRANTER)
    assert client.overview(2027)
    client.close()


def test_a_regelhet_that_is_not_there_is_unavailable() -> None:
    client = RegelHet("http://127.0.0.1:1", INSTANCE, GRANTER)
    with pytest.raises(UnavailableError):
        client.overview(2027)
    client.close()
