"""A role changes in the table and in the facts of RegelHet, or in neither, against the real RegelHet.

What goes wrong on the way goes wrong in front of that RegelHet, so what it recorded is what it really recorded.
"""

import time
import uuid
from collections.abc import Generator, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import ExitStack, contextmanager
from itertools import islice
from typing import Any

import httpx2
import pytest
import regelhet_client
from fastapi.testclient import TestClient
from recorder import Recorder
from regelhet_client import CLAIM, GRANTER, INSTANCE
from scratch_database import scratch_database
from sqlalchemy import Engine, create_engine, delete, func, select, text, update
from sqlalchemy.orm import Session

from grip import roles
from grip.access import Role
from grip.app import create_app
from grip.db.models import Person, RoleChange, RoleGrant, SignInMethod
from grip.example_instance.setup import MINISTRY, PEOPLE, PROGRAMME
from grip.regelhet.client import RegelHet, today
from grip.regelhet.errors import BusyError, KeyReusedError, RefusedError, UnavailableError, UnexpectedAnswerError
from grip.roles import GiverError
from grip.sessions import usable_here
from grip.settings import Settings

BO, TESS, TOON, MEES = [identifier for identifier, *_ in PEOPLE]
RECORD = "/api/backoffice/vastleggingen"
A_CLAIM: Any = {**CLAIM, "claim": "C-1", "soort": "opdracht", "betaald_uit": None, "begrotingsregel": None}
A_CLAIM |= {"bron": "bron-1", "rol": "beheerder", "namens": INSTANCE}

type Fields = dict[str, str]

NOT_REPAIRED = (
    503,
    {
        "title": "Tijdelijk niet beschikbaar",
        "status": 503,
        "detail": "Deze persoon heeft deze rol al, maar een verschil is nog niet hersteld. "
        "Grip kan nu geen rol vastleggen. Probeer het straks opnieuw.",
    },
)


class Line(httpx2.BaseTransport):
    """The line to the real RegelHet. It can be cut before a fact arrives, or before the answer comes back."""

    def __init__(self) -> None:
        self.real = httpx2.HTTPTransport()
        self.cut = ""

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        if self.cut == "everything" or (self.cut == "before" and request.url.path == RECORD):
            raise httpx2.ConnectError("cut")
        response = self.real.handle_request(request)
        if self.cut == "reading after recording" and request.url.path == RECORD:
            self.cut = "everything"
        if self.cut == "after" and request.url.path == RECORD:
            response.read()
            raise httpx2.ReadTimeout("cut")
        return response


class Instance:
    """One example instance with its database and the test RegelHet, and an administrator who is signed in."""

    def __init__(self, database_url: str, regelhet_url: str) -> None:
        self.settings = Settings(database_url=database_url, example_instance=True, regelhet_url=regelhet_url)
        self.line = Line()
        self.engine: Engine = create_engine(database_url)
        self.client = self.start()

    def start(self) -> TestClient:
        """Start the server, as after a crash. It finds RegelHet over the line of this test."""
        self.regelhet = RegelHet(self.settings.regelhet_url, INSTANCE, GRANTER, self.line)
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr("grip.app.RegelHet", lambda *_: self.regelhet)
            app = create_app(self.settings)
        client = TestClient(app, base_url="https://grip.example", raise_server_exceptions=False)
        client.__enter__()
        self.sign_in(client)
        self.client = client
        return client

    def sign_in(self, client: TestClient, person: uuid.UUID = BO) -> None:
        client.cookies.clear()
        assert client.post("/api/v1/sessie", json={"persoon": str(person)}).status_code == 201

    def give(self, person: uuid.UUID, role: str, organisation: uuid.UUID = PROGRAMME) -> tuple[int, Any]:
        body = {"rol": role, "organisatie": str(organisation)}
        response = self.client.put(f"/api/v1/personen/{person}/rol", json=body)
        return response.status_code, response.json()

    def catch_up(self) -> None:
        """What a server does when it starts."""
        roles.catch_up_at_start(roles.Turns(self.engine), self.regelhet, usable_here(True))

    def by_hand(self, person: uuid.UUID, **values: Any) -> None:
        """Change the role that a person has in the row itself, in the database."""
        with Session(self.engine) as database, database.begin():
            held = (RoleGrant.person_id == person, RoleGrant.granted_until.is_(None))
            database.execute(update(RoleGrant).where(*held).values(**values))

    def changes(self) -> list[tuple[str, str, bool]]:
        """The changes that do not count, and whether each was stopped."""
        with Session(self.engine) as database:
            rows = database.scalars(select(RoleChange))
            return [(str(row.person_id), row.role, row.stopped_at is not None) for row in rows]

    def differences(self) -> list[tuple[str, str, str]]:
        response = self.client.get("/api/v1/rolverschillen")
        assert response.status_code == 200, response.text
        return [(entry["persoon"], entry["rol"], entry["soort"]) for entry in response.json()]

    def repair(self, *grants: object) -> tuple[int, Any]:
        body = {"roltoekenningen": [str(grant) for grant in grants]}
        response = self.client.post("/api/v1/rolverschillen/herstel", json=body)
        return response.status_code, response.json()

    def facts(self, person: uuid.UUID | None = None) -> list[Fields]:
        cut, self.line.cut = self.line.cut, ""
        facts = [gram["fields"] for gram in self.regelhet.chronicle() if gram["basis"] == "roltoekenning#1"]
        self.line.cut = cut
        return [fields for fields in facts if person is None or fields["persoon"] == str(person)]

    def role(self, person: uuid.UUID) -> str:
        """What access reads."""
        with Session(self.engine) as database:
            query = select(RoleGrant.role).where(RoleGrant.person_id == person, RoleGrant.granted_until.is_(None))
            return database.scalars(query).one()

    def agrees(self) -> None:
        """The table and the facts say the same, and every change is recorded once and in the order of the table."""
        with Session(self.engine) as database:
            assert database.scalar(select(RoleChange)) is None
            rows = {
                (str(row.id), str(row.person_id), row.role, str(row.organisation_id))
                for row in database.scalars(select(RoleGrant))
            }
        names = ("roltoekenning", "persoon", "toegekende_rol", "organisatie")
        facts = [tuple(fields[name] for name in names) for fields in self.facts()]
        assert len(facts) == len(rows)
        assert set(facts) == rows
        assert self.last_facts() == self.held()
        assert self.differences() == []

    def last_facts(self) -> dict[str, tuple[str, str]]:
        """The role of each person by the facts alone, which is that of the last one."""
        return {fields["persoon"]: (fields["roltoekenning"], fields["toegekende_rol"]) for fields in self.facts()}

    def held(self) -> dict[str, tuple[str, str]]:
        with Session(self.engine) as database:
            rows = database.scalars(select(RoleGrant).where(RoleGrant.granted_until.is_(None)))
            return {str(row.person_id): (str(row.id), row.role) for row in rows}

    def put_in_the_table(self, person: uuid.UUID, role: str, **values: Any) -> uuid.UUID:
        """Replace a role by hand in the database, which tells nobody."""
        grant = uuid.uuid4()
        with Session(self.engine) as database, database.begin():
            end_role(database, person)
            row = {"id": grant, "person_id": person, "role": role, "organisation_id": PROGRAMME} | values
            database.add(RoleGrant(**row))
        return grant


def end_role(database: Session, person: uuid.UUID) -> None:
    held = (RoleGrant.person_id == person, RoleGrant.granted_until.is_(None))
    database.execute(update(RoleGrant).where(*held).values(granted_until=func.now()))


def wait_until(engine: Engine, kind: str, number: int = 1) -> None:
    """Wait until so many requests wait for this kind of lock."""
    waiting = text(
        "SELECT count(*) FROM pg_locks WHERE NOT granted AND locktype = :kind "
        "AND database = (SELECT oid FROM pg_database WHERE datname = current_database())"
    )
    deadline = time.monotonic() + 20
    while True:
        with engine.connect() as database:
            found = database.scalar(waiting, {"kind": kind})
        if found is not None and found >= number:
            return
        assert time.monotonic() < deadline, f"{found} of {number} wait for a turn"
        time.sleep(0.01)


@contextmanager
def somebody_elses_turn(engine: Engine) -> Generator[None]:
    with engine.connect() as database:
        database.execute(text("SELECT pg_advisory_lock(hashtext('grip-roles'))"))
        database.commit()
        try:
            yield
        finally:
            database.execute(text("SELECT pg_advisory_unlock(hashtext('grip-roles'))"))


@pytest.fixture
def instance() -> Iterator[Instance]:
    with scratch_database() as url:
        instance = Instance(url, regelhet_client.empty_regelhet())
        yield instance
        instance.client.__exit__(None, None, None)
        instance.engine.dispose()


def test_an_example_records_its_invented_people_when_it_starts(instance: Instance) -> None:
    recorded = sorted((fields["persoon"], fields["toegekende_rol"]) for fields in instance.facts())
    assert recorded == sorted((str(person), role.value) for person, _, role, _ in PEOPLE)
    for fields in instance.facts():
        assert [fields[name] for name in ("toegekend_door", "vastgelegd_door", "rol")] == ["grip"] * 3
        assert fields["namens"] == fields["organisatie"]
    instance.agrees()
    instance.start()
    instance.agrees()


def test_a_role_is_a_fact_with_who_gave_it_and_when_and_without_a_name(instance: Instance) -> None:
    status, answer = instance.give(TESS, "meelezer", MINISTRY)
    assert (status, answer["rol"]) == (200, "meelezer")
    fields = instance.facts(TESS)[-1]
    grant = fields.pop("roltoekenning")
    assert fields.pop("dag_van_roltoekenning") == today().isoformat()
    assert fields == {
        "persoon": str(TESS),
        "toegekende_rol": "meelezer",
        "organisatie": str(MINISTRY),
        "dag_van_toekenning": today().isoformat(),
        "toegekend_door": str(BO),
        "vastgelegd_door": str(BO),
        "rol": "beheerder",
        "namens": str(PROGRAMME),
    }
    with Session(instance.engine) as database:
        row = database.get_one(RoleGrant, uuid.UUID(grant))
        assert (row.role, row.granted_by, row.granted_until) == ("meelezer", BO, None)
    instance.agrees()


def test_the_open_screens_hear_of_a_role_once_it_counts(instance: Instance) -> None:
    counted = []
    instance.regelhet.changed = lambda: counted.append(instance.role(TESS))
    assert instance.give(TESS, "meelezer")[0] == 200
    assert counted[-1] == "meelezer"


@pytest.mark.parametrize(
    ("error", "left"),
    [(BusyError("others"), [False]), (RefusedError("no"), []), (roles.GiverError(), [True])],
    ids=["waits", "dropped", "stopped"],
)
def test_the_open_screens_hear_of_a_change_that_does_not_count(
    instance: Instance, monkeypatch: pytest.MonkeyPatch, error: Exception, left: list[bool]
) -> None:
    def fail(*_: object) -> None:
        raise error

    heard = []
    instance.regelhet.changed = lambda: heard.append(instance.changes())
    monkeypatch.setattr(roles, "_record", fail)
    assert instance.give(TESS, "meelezer")[0] != 200
    assert heard[-1] == [(str(TESS), "meelezer", stopped) for stopped in left]


def test_the_open_screens_hear_that_a_waiting_change_is_stopped(
    instance: Instance, monkeypatch: pytest.MonkeyPatch
) -> None:
    instance.line.cut = "before"
    assert instance.give(TESS, "meelezer")[0] == 503
    instance.line.cut = ""

    def refuse(*_: object) -> None:
        raise RefusedError("no")

    heard = []
    instance.regelhet.changed = lambda: heard.append(instance.changes())
    monkeypatch.setattr(roles, "_record", refuse)
    assert instance.repair()[0] == 200
    assert heard[-1] == [(str(TESS), "meelezer", True)]
    # Looking is no reason for others to look, or they would never stop.
    heard.clear()
    instance.differences()
    assert heard == []


def test_the_same_role_again_and_a_refused_change_record_nothing(instance: Instance) -> None:
    before = instance.facts()
    assert instance.give(TESS, "team")[0] == 200
    assert instance.give(BO, "team")[0] == 409
    assert instance.give(TESS, "team", uuid.uuid4())[0] == 400
    assert instance.give(uuid.uuid4(), "team")[0] == 404
    assert instance.facts() == before
    instance.agrees()


@pytest.mark.parametrize("trouble", ["no RegelHet", "a long turn of someone else"])
def test_a_request_that_changes_nothing_does_not_need_regelhet(
    instance: Instance, trouble: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(roles, "TURN", "200ms")

    def answers() -> None:
        status, answer = instance.give(TESS, "team")
        assert (status, answer["id"], answer["rol"]) == (200, str(TESS), "team")
        status, answer = instance.give(uuid.uuid4(), "team")
        assert (status, answer["detail"]) == (404, "Deze persoon bestaat niet.")
        status, answer = instance.give(TESS, "team", uuid.uuid4())
        assert (status, answer["detail"]) == (400, "Deze organisatie bestaat niet.")

    if trouble == "no RegelHet":
        instance.line.cut = "everything"
        answers()
    else:
        with somebody_elses_turn(instance.engine):
            answers()


def test_going_back_to_the_role_of_before_is_a_change_while_another_one_waits(instance: Instance) -> None:
    instance.line.cut = "before"
    assert instance.give(TESS, "beheerder")[0] == 503
    assert instance.give(TESS, "team") == NOT_REPAIRED
    instance.line.cut = ""
    assert instance.give(TESS, "team")[0] == 200
    assert [fields["toegekende_rol"] for fields in instance.facts(TESS)] == ["team", "beheerder", "team"]
    instance.agrees()


def test_without_regelhet_no_role_changes(instance: Instance) -> None:
    instance.line.cut = "everything"
    status, answer = instance.give(TESS, "meelezer")
    assert status == 503
    assert answer["detail"].startswith("De gevraagde rol is niet gegeven.")
    assert instance.role(TESS) == "team"
    instance.line.cut = ""
    instance.agrees()


@pytest.mark.parametrize("cut", ["before", "after"])
@pytest.mark.parametrize("finish", ["the same request", "another change", "a restart", "a repair"])
def test_a_change_that_stops_halfway_is_finished_once(instance: Instance, cut: str, finish: str) -> None:
    instance.line.cut = cut
    status, answer = instance.give(TESS, "beheerder")
    assert status == 503
    assert answer["detail"].startswith("De gevraagde rol is nog niet gegeven. De wijziging staat klaar")
    # It does not count yet, and everyone who manages roles can see that.
    assert instance.role(TESS) == "team"
    assert len(instance.facts(TESS)) == (1 if cut == "before" else 2)
    assert instance.differences() == [(str(TESS), "beheerder", "staat_klaar")]

    # Another change does not pass it.
    status, answer = instance.give(TOON, "team")
    assert (status, answer["status"], instance.role(TOON)) == (503, 503, "team_totalen")

    instance.line.cut = ""
    if finish == "the same request":
        assert instance.give(TESS, "beheerder")[0] == 200
    elif finish == "another change":
        assert instance.give(TOON, "meelezer")[0] == 200
    elif finish == "a restart":
        instance.start()
    else:
        assert instance.repair() == (200, [])
    assert instance.role(TESS) == "beheerder"
    assert len(instance.facts(TESS)) == 2
    instance.agrees()


def test_changes_at_the_same_moment_on_two_servers_take_turns(instance: Instance) -> None:
    servers = [instance, Instance(instance.settings.database_url, instance.settings.regelhet_url)]
    wanted = (["meelezer", "team", "beheerder"] * 4)[: 2 * roles.AT_ONCE]
    with ThreadPoolExecutor(max_workers=len(wanted)) as pool:
        answers = list(pool.map(lambda one: servers[one[0] % 2].give(TESS, one[1]), enumerate(wanted)))
    assert {status for status, _ in answers} == {200}
    instance.agrees()
    servers[1].client.__exit__(None, None, None)
    servers[1].engine.dispose()


def test_many_requests_at_once_leave_others_alone(instance: Instance, monkeypatch: pytest.MonkeyPatch) -> None:
    # Fewer than the forty requests that a server handles at once, and more than the connections it may have.
    number = 30
    monkeypatch.setattr(roles, "TURN", "60s")
    app: Any = instance.client.app
    other = TestClient(app, base_url="https://grip.example")
    instance.sign_in(other, MEES)
    with ThreadPoolExecutor(max_workers=number) as pool:
        with somebody_elses_turn(instance.engine):
            requests = [
                pool.submit(lambda: instance.give(TESS, "meelezer")[0])
                if turn % 3
                else pool.submit(lambda: instance.client.get("/api/v1/rolverschillen").status_code)
                for turn in range(number)
            ]
            refused = list(islice(as_completed(requests, timeout=20), number - roles.AT_ONCE))
            assert {request.result() for request in refused} == {503}
            wait_until(instance.engine, "advisory", roles.AT_ONCE)
            # Those that wait hold nothing of what the others need.
            assert app.state.engine.pool.checkedout() == 0
            assert other.get("/api/v1/ik").json()["rol"] == "meelezer"
            assert sum(not request.done() for request in requests) == roles.AT_ONCE
        assert [request.result(timeout=60) for request in requests].count(200) == roles.AT_ONCE
    # Every turn gave its place back, also those of who waited too long.
    monkeypatch.setattr(roles, "TURN", "1ms")
    with somebody_elses_turn(instance.engine):
        assert [instance.give(TOON, "team")[0] for _ in range(roles.AT_ONCE)] == [503] * roles.AT_ONCE
    monkeypatch.setattr(roles, "TURN", "10s")
    assert instance.give(TESS, "meelezer")[0] == 200
    instance.agrees()


def test_who_waits_too_long_for_a_turn_hears_that_nothing_changed(
    instance: Instance, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(roles, "TURN", "200ms")
    with somebody_elses_turn(instance.engine):
        status, answer = instance.give(TESS, "meelezer")
        assert (status, answer["detail"]) == (
            503,
            "De gevraagde rol is niet gegeven. Grip kan nu geen rol vastleggen. Probeer het straks opnieuw.",
        )
        for response in (instance.repair(), instance.client.get("/api/v1/rolverschillen")):
            status = response[0] if isinstance(response, tuple) else response.status_code
            assert status == 503
    instance.agrees()


def test_a_server_that_stops_right_after_regelhet_recorded_finishes_at_the_next_start(
    instance: Instance, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = instance.regelhet.record

    def stop_after(*arguments: Any) -> str:
        record(*arguments)
        raise SystemError("the server stops here")

    with monkeypatch.context() as patch:
        patch.setattr(instance.regelhet, "record", stop_after)
        assert instance.give(TESS, "meelezer")[0] == 500
    assert (instance.role(TESS), len(instance.facts(TESS))) == ("team", 2)
    instance.start()
    assert instance.role(TESS) == "meelezer"
    instance.agrees()


def test_a_change_that_regelhet_refuses_leaves_nothing_behind(
    instance: Instance, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object) -> str:
        raise RefusedError("roltoekenning_klopt is false", "roltoekenning_klopt")

    with monkeypatch.context() as patch:
        patch.setattr(instance.regelhet, "record", refuse)
        status, answer = instance.give(TESS, "meelezer")
    assert (status, answer["detail"]) == (
        400,
        "De rol, de persoon of de organisatie klopt niet. De gevraagde rol is niet gegeven.",
    )
    assert instance.role(TESS) == "team"
    instance.agrees()
    assert instance.give(TESS, "meelezer")[0] == 200


def test_a_change_that_is_recorded_for_certain_counts(instance: Instance, monkeypatch: pytest.MonkeyPatch) -> None:
    record = instance.regelhet.record

    def doubt(*arguments: Any) -> str:
        raise UnexpectedAnswerError("a check on an unknown value", record(*arguments))

    with monkeypatch.context() as patch:
        patch.setattr(instance.regelhet, "record", doubt)
        assert instance.give(TESS, "meelezer")[0] == 200
    assert instance.role(TESS) == "meelezer"
    instance.agrees()


def test_a_change_of_which_nobody_knows_whether_it_was_recorded_waits(
    instance: Instance, monkeypatch: pytest.MonkeyPatch
) -> None:
    def doubt(*_: object) -> str:
        raise UnexpectedAnswerError("no identifier")

    with monkeypatch.context() as patch:
        patch.setattr(instance.regelhet, "record", doubt)
        status, answer = instance.give(TESS, "meelezer")
    assert (status, answer["detail"][:42]) == (503, "De gevraagde rol is nog niet gegeven. De w")
    assert instance.role(TESS) == "team"
    assert instance.differences() == [(str(TESS), "meelezer", "staat_klaar")]
    assert instance.repair() == (200, [])
    assert instance.role(TESS) == "meelezer"
    instance.agrees()


def test_nobody_can_take_the_key_of_a_role(instance: Instance) -> None:
    assert instance.give(TESS, "beheerder")[0] == 200
    instance.line.cut = "before"
    assert instance.give(TESS, "team")[0] == 503
    instance.line.cut = ""
    # Tess can read which change waits, and may record a budget.
    instance.sign_in(instance.client, TESS)
    [waiting] = instance.client.get("/api/v1/rolverschillen").json()
    recorder = Recorder(instance.client)
    recorder.add("/begrotingsregels", recorder.line(today().year), waiting["roltoekenning"])
    prefixed = {"Idempotency-Key": f"roltoekenning:{waiting['roltoekenning']}"}
    body = recorder.line(today().year)
    assert instance.client.post("/api/v1/begrotingsregels", json=body, headers=prefixed).status_code == 400

    instance.sign_in(instance.client, BO)
    assert instance.give(TOON, "meelezer")[0] == 200
    assert instance.role(TESS) == "team"
    instance.agrees()


def test_a_waiting_change_that_is_refused_stays_visible_and_blocks_nothing(instance: Instance) -> None:
    instance.line.cut = "before"
    assert instance.give(TESS, "meelezer")[0] == 503
    instance.line.cut = ""
    [waiting] = instance.client.get("/api/v1/rolverschillen").json()
    # Nobody can do this through the API, so here something else writes to RegelHet.
    taken = f"roltoekenning:{waiting['roltoekenning']}"
    instance.regelhet.record(BO, taken, "claim_op_budget#1#CLAIM", A_CLAIM)
    with pytest.raises(KeyReusedError):
        instance.regelhet.record(BO, taken, roles.FACT, {})

    assert instance.give(TOON, "meelezer")[0] == 200
    expected = [(str(TESS), "meelezer", "gestopt")]
    assert (instance.differences(), instance.role(TESS), instance.role(TOON)) == (expected, "team", "meelezer")
    instance.start()
    assert instance.give(TOON, "team")[0] == 200
    assert instance.repair()[0] == 200
    assert instance.differences() == expected
    # A person says what it has to be, also when that is the role of before.
    assert instance.give(TESS, "team")[0] == 200
    instance.agrees()


def test_a_refused_role_of_grip_itself_blocks_nothing(instance: Instance) -> None:
    refused = instance.put_in_the_table(TESS, "meelezer")
    other = instance.put_in_the_table(TOON, "meelezer")
    taken = f"roltoekenning:{refused}"
    instance.regelhet.record(BO, taken, "claim_op_budget#1#CLAIM", A_CLAIM)
    assert instance.give(MEES, "team")[0] == 200
    assert instance.last_facts()[str(TOON)] == (str(other), "meelezer")
    expected = [(str(TESS), "meelezer", "niet_vastgelegd")]
    assert instance.differences() == expected
    instance.start()
    assert (instance.repair()[0], instance.repair(refused)[0], instance.differences()) == (200, 409, expected)
    assert instance.give(TESS, "meelezer")[0] == 200
    assert (instance.differences(), instance.last_facts()) == ([], instance.held())


def test_a_waiting_change_that_the_regulation_refuses_blocks_nothing(
    instance: Instance, monkeypatch: pytest.MonkeyPatch
) -> None:
    instance.line.cut = "before"
    assert instance.give(TESS, "meelezer")[0] == 503
    instance.line.cut = ""
    record = instance.regelhet.record

    def refuse(by: uuid.UUID | None, key: str, fact: str, fields: Fields) -> str:
        if fields["persoon"] == str(TESS):
            raise RefusedError("roltoekenning_klopt is false", "roltoekenning_klopt")
        return record(by, key, fact, fields)

    with monkeypatch.context() as patch:
        patch.setattr(instance.regelhet, "record", refuse)
        assert instance.give(TOON, "meelezer")[0] == 200
    assert (instance.role(TESS), instance.role(TOON)) == ("team", "meelezer")
    assert instance.differences() == [(str(TESS), "meelezer", "gestopt")]


@pytest.mark.parametrize("error", [UnexpectedAnswerError("no identifier"), RefusedError("refused")], ids=repr)
def test_a_role_of_grip_itself_that_regelhet_does_not_record_blocks_nothing(
    instance: Instance, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    instance.put_in_the_table(TESS, "meelezer")
    record = instance.regelhet.record

    def fail(by: uuid.UUID | None, *arguments: Any) -> str:
        if by is None:
            raise error
        return record(by, *arguments)

    with monkeypatch.context() as patch:
        patch.setattr(instance.regelhet, "record", fail)
        assert instance.give(MEES, "team")[0] == 200
        assert instance.differences() == [(str(TESS), "meelezer", "niet_vastgelegd")]
    assert instance.repair() == (200, [])
    instance.agrees()


@pytest.mark.parametrize("cut", ["before", "after"])
def test_a_waiting_change_stops_when_its_giver_lost_the_role_by_hand(instance: Instance, cut: str) -> None:
    assert instance.give(TESS, "beheerder")[0] == 200
    instance.line.cut = cut
    assert instance.give(MEES, "beheerder")[0] == 503
    recorded = len(instance.facts(MEES))
    with Session(instance.engine) as database, database.begin():
        end_role(database, BO)
    instance.line.cut = ""
    instance.sign_in(instance.client, TESS)
    assert instance.give(TOON, "meelezer")[0] == 200
    assert (instance.role(MEES), instance.role(TOON)) == ("meelezer", "meelezer")
    assert len(instance.facts(MEES)) == recorded
    # When it was recorded already, the facts say something else than the table.
    kind = "gestopt" if cut == "before" else "telt_niet"
    assert set(instance.differences()) == {(str(MEES), "beheerder", kind), (str(BO), "beheerder", "telt_niet")}
    assert instance.give(MEES, "meelezer")[0] == 200
    assert instance.give(BO, "team")[0] == 200
    assert (instance.differences(), instance.last_facts()) == ([], instance.held())


def test_a_giver_who_loses_the_role_while_regelhet_records_changes_nothing(
    instance: Instance, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = instance.regelhet.record

    def record_meanwhile(*arguments: Any) -> str:
        with Session(instance.engine) as database, database.begin():
            end_role(database, BO)
        return record(*arguments)

    assert instance.give(TESS, "beheerder")[0] == 200
    with monkeypatch.context() as patch:
        patch.setattr(instance.regelhet, "record", record_meanwhile)
        status, answer = instance.give(MEES, "beheerder")
    assert (status, answer["detail"]) == (403, "Je mag geen rollen meer geven. De gevraagde rol is niet gegeven.")
    assert (instance.role(MEES), instance.changes()) == ("meelezer", [(str(MEES), "beheerder", True)])
    instance.sign_in(instance.client, TESS)
    assert (str(MEES), "beheerder", "telt_niet") in instance.differences()


def test_a_change_waits_for_someone_who_works_in_the_table(instance: Instance, monkeypatch: pytest.MonkeyPatch) -> None:
    instance.line.cut = "before"
    assert instance.give(MEES, "beheerder")[0] == 503
    instance.line.cut = ""
    record = instance.regelhet.record
    with ThreadPoolExecutor() as pool, Session(instance.engine) as database:

        def record_meanwhile(*arguments: Any) -> str:
            end_role(database, BO)
            return record(*arguments)

        monkeypatch.setattr(instance.regelhet, "record", record_meanwhile)
        finishing = pool.submit(instance.catch_up)
        try:
            wait_until(instance.engine, "relation")
        finally:
            database.commit()
        finishing.result(timeout=20)
    assert instance.role(MEES) == "meelezer"


@pytest.mark.parametrize("values", [{"role": "team"}, {"organisation_id": MINISTRY}], ids=["role", "organisation"])
@pytest.mark.parametrize("moment", ["before the fact is sent", "while RegelHet records"])
def test_a_waiting_change_stops_when_the_role_of_its_giver_is_another_one(
    instance: Instance, monkeypatch: pytest.MonkeyPatch, moment: str, values: dict[str, Any]
) -> None:
    assert instance.give(TESS, "beheerder")[0] == 200
    instance.line.cut = "before"
    assert instance.give(MEES, "beheerder")[0] == 503
    instance.line.cut = ""
    record = instance.regelhet.record

    def record_meanwhile(*arguments: Any) -> str:
        instance.by_hand(BO, **values)
        return record(*arguments)

    with monkeypatch.context() as patch:
        if moment == "while RegelHet records":
            patch.setattr(instance.regelhet, "record", record_meanwhile)
        else:
            instance.by_hand(BO, **values)
        instance.catch_up()
    assert (instance.role(MEES), instance.changes()) == ("meelezer", [(str(MEES), "beheerder", True)])
    assert len(instance.facts(MEES)) == (1 if moment == "before the fact is sent" else 2)


@pytest.mark.parametrize("cut", ["before", "after"])
def test_a_stopped_change_stays_stopped_when_its_giver_has_the_role_again(instance: Instance, cut: str) -> None:
    assert instance.give(TESS, "beheerder")[0] == 200
    instance.line.cut = cut
    assert instance.give(MEES, "beheerder")[0] == 503
    instance.line.cut = ""
    instance.by_hand(BO, role="team")
    instance.sign_in(instance.client, TESS)
    assert instance.give(TOON, "meelezer")[0] == 200
    assert instance.give(BO, "beheerder")[0] == 200
    instance.start()
    assert (instance.give(TOON, "team")[0], instance.repair()[0]) == (200, 200)
    assert instance.role(MEES) == "meelezer"
    assert instance.differences() == [(str(MEES), "beheerder", "gestopt" if cut == "before" else "telt_niet")]


@pytest.mark.parametrize("cut", ["before", "after"])
def test_a_waiting_change_never_takes_the_last_administrator_away(instance: Instance, cut: str) -> None:
    assert instance.give(TESS, "beheerder")[0] == 200
    instance.line.cut = cut
    assert instance.give(BO, "team")[0] == 503
    instance.line.cut = ""
    instance.by_hand(TESS, role="team")
    instance.start()
    assert (instance.role(BO), instance.changes()) == ("beheerder", [(str(BO), "team", True)])
    assert len(instance.facts(BO)) == (1 if cut == "before" else 2)
    kind = "gestopt" if cut == "before" else "telt_niet"
    assert set(instance.differences()) == {(str(BO), "team", kind), (str(TESS), "beheerder", "telt_niet")}
    status, answer = instance.give(BO, "team")
    assert (status, answer["detail"][:42]) == (409, "Er moet een beheerder zijn die kan inlogge")
    assert (instance.give(BO, "beheerder")[0], instance.give(TESS, "team")[0]) == (200, 200)
    assert (instance.differences(), instance.last_facts()) == ([], instance.held())


def test_the_last_administrator_stays_when_the_other_one_goes_while_regelhet_records(
    instance: Instance, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert instance.give(TESS, "beheerder")[0] == 200
    record = instance.regelhet.record

    def record_meanwhile(*arguments: Any) -> str:
        instance.by_hand(TESS, role="team")
        return record(*arguments)

    with monkeypatch.context() as patch:
        patch.setattr(instance.regelhet, "record", record_meanwhile)
        status, answer = instance.give(BO, "team")
    assert (status, answer["detail"]) == (
        409,
        "Er moet een beheerder zijn die kan inloggen. Geef eerst iemand anders die rol.",
    )
    assert (instance.role(BO), instance.changes()) == ("beheerder", [(str(BO), "team", True)])


@pytest.mark.parametrize(("wanted", "status"), [("team", 200), ("meelezer", 503)])
def test_the_answer_is_true_when_regelhet_fails_after_a_waiting_change_was_finished(
    instance: Instance, wanted: str, status: int
) -> None:
    assert instance.give(TESS, "beheerder")[0] == 200
    instance.line.cut = "before"
    assert instance.give(TESS, "team")[0] == 503
    instance.line.cut = "reading after recording"
    given, answer = instance.give(TESS, wanted)
    instance.line.cut = ""
    # The waiting change counts now, whatever this request asked for.
    assert (given, instance.role(TESS), instance.changes()) == (status, "team", [])
    if status == 200:
        assert answer["rol"] == "team"
    else:
        assert answer["detail"].startswith("De gevraagde rol is niet gegeven.")
    instance.agrees()


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (UnavailableError("gone"), "503 De gevraagde rol is nog niet gegeven. De wijziging staat klaar: stuur"),
        (
            RefusedError("no", "roltoekenning_klopt"),
            "400 De rol, de persoon of de organisatie klopt niet. De gevraagde rol",
        ),
        (KeyReusedError("taken"), "409 Dit is geweigerd. De gevraagde rol is niet gegeven."),
        (GiverError(), "403 Je mag geen rollen meer geven. De gevraagde rol is niet gegeven."),
    ],
    ids=["unavailable", "refused", "key", "giver"],
)
def test_the_answer_is_true_when_only_the_waiting_change_before_it_was_given(
    instance: Instance, monkeypatch: pytest.MonkeyPatch, error: Exception, expected: str
) -> None:
    instance.line.cut = "before"
    assert instance.give(TESS, "beheerder")[0] == 503
    instance.line.cut = ""
    record = instance.regelhet.record
    sent: list[object] = []

    def only_the_first(*arguments: Any) -> str:
        sent.append(arguments)
        if len(sent) > 1:
            raise error
        return record(*arguments)

    with monkeypatch.context() as patch:
        patch.setattr(instance.regelhet, "record", only_the_first)
        status, answer = instance.give(TESS, "meelezer")
    # Something was recorded and the role did change, only not to the one that was asked for.
    assert instance.role(TESS) == "beheerder"
    assert [fields["toegekende_rol"] for fields in instance.facts(TESS)] == ["team", "beheerder"]
    assert f"{status} {answer['detail']}".startswith(expected)
    for untrue in ("niets vastgelegd", "gewijzigd"):
        assert untrue not in answer["detail"]


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (UnavailableError("gone"), "503 {} De wijziging staat klaar: stuur hetzelfde verzoek nog eens, dan maakt"),
        (RefusedError("no", "roltoekenning_klopt"), "400 De rol, de persoon of de organisatie klopt niet. {}"),
        (KeyReusedError("taken"), "409 Dit is geweigerd. {}"),
        (GiverError(), "403 Je mag geen rollen meer geven. {}"),
    ],
    ids=["unavailable", "refused", "key", "giver"],
)
@pytest.mark.parametrize("meanwhile", ["nothing", "another role by hand"])
def test_a_failed_repair_only_says_that_the_role_is_missing_when_it_is(
    instance: Instance, monkeypatch: pytest.MonkeyPatch, error: Exception, expected: str, meanwhile: str
) -> None:
    instance.by_hand(TESS, role="meelezer")
    assert instance.differences() == [(str(TESS), "team", "telt_niet")]

    def fail(*_: object) -> str:
        if meanwhile != "nothing":
            instance.by_hand(TESS, role="team_totalen")
        raise error

    with monkeypatch.context() as patch:
        patch.setattr(instance.regelhet, "record", fail)
        status, answer = instance.give(TESS, "meelezer")
    outcome = "Deze persoon heeft deze rol al, maar een verschil is nog niet hersteld."
    if meanwhile != "nothing":
        outcome = f"De gevraagde rol is {'nog ' if status == 503 else ''}niet gegeven."
    assert f"{status} {answer['detail']}".startswith(expected.format(outcome))


def test_a_repair_that_is_refused_halfway_does_not_say_that_nothing_was_recorded(
    instance: Instance, monkeypatch: pytest.MonkeyPatch
) -> None:
    grants = [instance.put_in_the_table(person, "meelezer", granted_by=BO) for person in (TESS, TOON)]
    record = instance.regelhet.record

    def refuse_toon(by: uuid.UUID | None, key: str, fact: str, fields: Fields) -> str:
        if fields["persoon"] == str(TOON):
            raise RefusedError("no", "roltoekenning_klopt")
        return record(by, key, fact, fields)

    with monkeypatch.context() as patch:
        patch.setattr(instance.regelhet, "record", refuse_toon)
        status, answer = instance.repair(*grants)
    assert (status, answer["detail"]) == (
        400,
        "De rol, de persoon of de organisatie klopt niet. Niet elke rol is vastgelegd. "
        "Vraag de verschillen opnieuw op.",
    )
    assert instance.differences() == [(str(TOON), "meelezer", "niet_vastgelegd")]


@contextmanager
def every_place_taken(instance: Instance) -> Generator[None]:
    """So many requests wait for a turn that the next one gets none."""
    with ThreadPoolExecutor() as pool:
        with somebody_elses_turn(instance.engine):
            waiting = [pool.submit(instance.client.get, "/api/v1/rolverschillen") for _ in range(roles.AT_ONCE)]
            wait_until(instance.engine, "advisory", roles.AT_ONCE)
            yield
        assert [request.result(timeout=30).status_code for request in waiting] == [200] * roles.AT_ONCE


def test_a_role_that_is_given_again_without_a_turn_only_succeeds_without_a_difference(instance: Instance) -> None:
    instance.by_hand(TESS, role="meelezer")
    difference = instance.differences()
    assert difference == [(str(TESS), "team", "telt_niet")]
    with every_place_taken(instance):
        assert instance.give(TESS, "meelezer") == NOT_REPAIRED
        # The difference of someone else is no reason to refuse.
        assert instance.give(TOON, "team_totalen")[0] == 200
    assert instance.differences() == difference
    assert instance.give(TESS, "meelezer")[0] == 200
    assert (instance.differences(), instance.last_facts()) == ([], instance.held())


def test_only_a_few_read_the_facts_without_a_turn(instance: Instance) -> None:
    app: Any = instance.client.app
    turns: roles.Turns = app.state.role_turns
    with every_place_taken(instance):
        with ExitStack() as reading:
            for _ in range(roles.AT_ONCE):
                reading.enter_context(turns.beside())
            status, answer = instance.give(TESS, "team")
            not_given = instance.give(TESS, "beheerder")
        assert (status, answer["detail"]) == (
            503,
            "Grip kan nu niet nagaan welke rollen zijn vastgelegd. Probeer het straks opnieuw.",
        )
        # The table alone can say this.
        assert (not_given[0], not_given[1]["detail"][:33]) == (503, "De gevraagde rol is niet gegeven.")
        assert [instance.give(TESS, "team")[0] for _ in range(roles.AT_ONCE)] == [200] * roles.AT_ONCE


def test_a_role_that_is_given_again_does_not_succeed_while_another_one_waits(instance: Instance) -> None:
    instance.line.cut = "before"
    assert instance.give(TESS, "beheerder")[0] == 503
    instance.line.cut = "everything"
    assert instance.give(TESS, "team") == NOT_REPAIRED
    instance.line.cut = ""
    assert instance.give(TESS, "team")[0] == 200
    assert (instance.differences(), instance.last_facts()) == ([], instance.held())


@pytest.mark.parametrize("cut", ["everything", "before"])
def test_a_role_that_is_given_again_for_a_stopped_change_never_succeeds_without_regelhet(
    instance: Instance, cut: str
) -> None:
    assert instance.give(TESS, "beheerder")[0] == 200
    instance.line.cut = "before"
    assert instance.give(BO, "team")[0] == 503
    instance.line.cut = ""
    instance.by_hand(TESS, role="team")
    instance.start()
    assert (str(BO), "team", "gestopt") in instance.differences()

    instance.line.cut = cut
    status, answer = instance.give(BO, "beheerder")
    if cut == "everything":
        assert (status, answer) == NOT_REPAIRED
        # Nothing finishes a stopped change, so it is not ready.
        status, answer = instance.give(BO, "team")
        assert (status, answer["detail"][:33]) == (503, "De gevraagde rol is niet gegeven.")
    else:
        # This time the repair itself was decided, so it waits.
        assert (status, answer["detail"]) == (
            503,
            "Deze persoon heeft deze rol al, maar een verschil is nog niet hersteld. "
            "De wijziging staat klaar: stuur hetzelfde verzoek nog eens, dan maakt Grip haar af.",
        )
    instance.line.cut = ""
    assert instance.give(BO, "beheerder")[0] == 200
    assert (instance.changes(), instance.differences()) == ([], [(str(TESS), "beheerder", "telt_niet")])


def test_the_same_request_without_regelhet_says_that_the_change_is_ready(instance: Instance) -> None:
    instance.line.cut = "before"
    first, again = instance.give(TESS, "meelezer"), instance.give(TESS, "meelezer")
    assert first == again
    assert (again[0], again[1]["detail"][:42]) == (503, "De gevraagde rol is nog niet gegeven. De w")


def test_an_answer_without_regelhet_says_which_role_counts_after_the_wait(
    instance: Instance, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(roles, "TURN", "1s")
    with ThreadPoolExecutor() as pool, somebody_elses_turn(instance.engine):
        # Tess has this role when the request comes in, and lost it when the answer goes out.
        request = pool.submit(instance.give, TESS, "team")
        wait_until(instance.engine, "advisory")
        instance.by_hand(TESS, role="meelezer")
        status, answer = request.result(timeout=20)
    assert (status, answer["detail"][:33]) == (503, "De gevraagde rol is niet gegeven.")


def test_who_loses_the_role_during_the_wait_reads_nothing(instance: Instance, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(roles, "TURN", "1s")
    with ThreadPoolExecutor() as pool, somebody_elses_turn(instance.engine):
        request = pool.submit(instance.give, TESS, "team")
        wait_until(instance.engine, "advisory")
        instance.by_hand(BO, role="team")
        assert request.result(timeout=20)[0] == 403


def test_who_loses_the_role_while_the_facts_are_read_without_a_turn_reads_nothing(
    instance: Instance, monkeypatch: pytest.MonkeyPatch
) -> None:
    chronicle = instance.regelhet.chronicle
    reads: list[str] = []

    def fail_once() -> Any:
        reads.append("read")
        if len(reads) == 1:
            raise UnavailableError("gone")
        instance.by_hand(BO, role="meelezer")
        return chronicle()

    monkeypatch.setattr(instance.regelhet, "chronicle", fail_once)
    status, answer = instance.give(TESS, "team")
    assert (status, len(reads)) == (403, 2)
    assert "rol" not in answer


def test_reading_the_facts_without_a_turn_that_fails_keeps_no_place(instance: Instance) -> None:
    instance.line.cut = "everything"
    assert {instance.give(TESS, "team")[0] for _ in range(roles.AT_ONCE + 1)} == {200}


def test_a_waiting_change_that_someone_in_the_table_holds_up_can_be_sent_again(
    instance: Instance, monkeypatch: pytest.MonkeyPatch
) -> None:
    instance.line.cut = "before"
    assert instance.give(TESS, "meelezer")[0] == 503
    instance.line.cut = ""
    with Session(instance.engine) as database:
        end_role(database, TESS)
        with monkeypatch.context() as patch:
            patch.setattr(roles, "TURN", "200ms")
            status, answer = instance.give(TESS, "meelezer")
        database.rollback()
    assert (status, answer["detail"][:42]) == (503, "De gevraagde rol is nog niet gegeven. De w")
    assert instance.give(TESS, "meelezer")[0] == 200
    instance.agrees()


def test_after_the_table_lock_nothing_from_before_it_is_used(instance: Instance) -> None:
    with Session(instance.engine, expire_on_commit=False) as database:
        with database.begin():
            before = roles.current(database, TESS)
        instance.by_hand(TESS, role="meelezer")
        with database.begin():
            roles.lock_table(database)
            assert before is not None
            assert before.role == "meelezer"


def test_who_loses_the_role_while_a_repair_waits_records_nothing(instance: Instance) -> None:
    with ThreadPoolExecutor() as pool:
        with somebody_elses_turn(instance.engine):
            request = pool.submit(instance.repair)
            wait_until(instance.engine, "advisory")
            with Session(instance.engine) as database, database.begin():
                database.execute(update(RoleGrant).where(RoleGrant.person_id == BO).values(role="team"))
        assert request.result(timeout=10)[0] == 403


def test_the_first_administrator_that_someone_put_in_the_table_is_recorded(instance: Instance) -> None:
    first = uuid.uuid4()
    with Session(instance.engine) as database, database.begin():
        database.add(Person(id=first, name="Noor Nieuw"))
        database.flush()
        database.add(SignInMethod(person_id=first, issuer="voorbeeld", subject="noor"))
        database.add(RoleGrant(person_id=first, role=Role.ADMINISTRATOR, organisation_id=PROGRAMME))
    assert instance.differences() == [(str(first), "beheerder", "niet_vastgelegd")]
    assert instance.give(TESS, "meelezer")[0] == 200
    [fields] = instance.facts(first)
    assert (fields["toegekend_door"], fields["vastgelegd_door"]) == ("grip", "grip")
    assert "Noor" not in str(instance.facts())
    instance.agrees()


def test_a_role_that_a_person_gave_outside_grip_is_only_recorded_by_someone_who_looked(instance: Instance) -> None:
    by_hand: dict[str, Any] = {"granted_by": MEES}
    grant = instance.put_in_the_table(TESS, "beheerder", **by_hand)
    earlier = instance.put_in_the_table(TOON, "meelezer", granted_from=func.now() - func.make_interval(1), **by_hand)
    expected = [(str(TOON), "meelezer", "niet_vastgelegd"), (str(TESS), "beheerder", "niet_vastgelegd")]
    assert instance.differences() == expected
    instance.start()
    assert instance.give(MEES, "team")[0] == 200
    assert instance.differences() == expected
    assert instance.repair(uuid.uuid4(), grant)[0] == 400
    assert instance.differences() == expected
    assert instance.repair(grant, earlier, grant) == (200, [])
    # In the order in which they were given, whatever the order of the request.
    *_, first, second = instance.facts()
    assert (first["roltoekenning"], second["roltoekenning"]) == (str(earlier), str(grant))
    assert first["dag_van_toekenning"] < today().isoformat() == second["dag_van_toekenning"]
    for fields in (first, second):
        assert (fields["toegekend_door"], fields["vastgelegd_door"], fields["rol"]) == (str(MEES), str(BO), "beheerder")
    assert instance.last_facts() == instance.held()


def test_a_table_from_an_older_backup_is_seen_and_put_right_by_giving_the_role(instance: Instance) -> None:
    assert instance.give(TESS, "meelezer")[0] == 200
    with Session(instance.engine) as database, database.begin():
        database.execute(delete(RoleGrant).where(RoleGrant.person_id == TESS, RoleGrant.role == "meelezer"))
        database.execute(update(RoleGrant).where(RoleGrant.person_id == TESS).values(granted_until=None))
    expected = [(str(TESS), "meelezer", "telt_niet")]
    assert instance.differences() == expected
    # Grip does not choose which of the two is right.
    instance.start()
    assert instance.repair() == (200, instance.client.get("/api/v1/rolverschillen").json())
    assert (instance.differences(), instance.role(TESS)) == (expected, "team")
    # The role that the table has already, so without the difference this would record nothing.
    assert instance.give(TESS, "team")[0] == 200
    assert (instance.differences(), instance.role(TESS)) == ([], "team")
    assert [fields["toegekende_rol"] for fields in instance.facts(TESS)] == ["team", "meelezer", "team"]


@pytest.mark.parametrize("values", [{"role": "beheerder"}, {"granted_until": func.clock_timestamp()}], ids=str)
def test_a_row_that_was_changed_by_hand_is_seen(instance: Instance, values: dict[str, Any]) -> None:
    with Session(instance.engine) as database, database.begin():
        database.execute(update(RoleGrant).where(RoleGrant.person_id == TESS).values(**values))
    assert instance.differences() == [(str(TESS), "team", "telt_niet")]
    assert instance.give(TESS, "meelezer")[0] == 200
    assert instance.differences() == []


def test_a_role_that_ended_is_never_recorded_afterwards(instance: Instance) -> None:
    ended = instance.put_in_the_table(TESS, "beheerder", granted_by=BO)
    of_grip = instance.put_in_the_table(TOON, "beheerder")
    for person in (TESS, TOON):
        instance.put_in_the_table(person, "meelezer", granted_by=BO)
    before = instance.facts()
    for grant in (ended, of_grip):
        status, answer = instance.repair(grant)
        assert (status, answer["detail"]) == (400, "Dit kan Grip niet herstellen. Geef de persoon de rol die klopt.")
    assert instance.repair()[0] == 200
    assert instance.facts() == before
    assert instance.repair(*[grant for grant, _ in instance.held().values()]) == (200, [])
    assert instance.last_facts() == instance.held()


def test_a_fact_that_came_after_that_of_the_current_role_is_a_difference(instance: Instance) -> None:
    ended = instance.put_in_the_table(TESS, "beheerder", granted_by=BO)
    assert instance.give(TESS, "meelezer")[0] == 200
    with Session(instance.engine) as database:
        row = database.get_one(RoleGrant, ended)
        # Grip never does this, so it goes around the check of the route.
        roles.record_rows(instance.regelhet, {}, [row], None)
    assert instance.differences() == [(str(TESS), "beheerder", "telt_niet")]
    assert instance.give(TESS, "meelezer")[0] == 200
    assert (instance.differences(), instance.last_facts()) == ([], instance.held())


def test_an_emptied_regelhet_gets_the_current_roles_of_grip_back_and_shows_the_others(instance: Instance) -> None:
    assert instance.give(TESS, "meelezer")[0] == 200
    regelhet_client.empty_regelhet()
    assert {kind for _, _, kind in instance.differences()} == {"niet_vastgelegd"}
    status, left = instance.repair()
    assert (status, [(entry["persoon"], entry["rol"]) for entry in left]) == (200, [(str(TESS), "meelezer")])
    assert instance.repair(left[0]["roltoekenning"]) == (200, [])
    assert instance.last_facts() == instance.held()


def test_a_server_without_regelhet_starts_and_says_so(instance: Instance, caplog: pytest.LogCaptureFixture) -> None:
    instance.line.cut = "everything"
    client = instance.start()
    assert client.get("/api/v1/ik").json()["rol"] == "beheerder"
    assert "Not every role is known to be recorded: UnavailableError" in caplog.text
    answer = client.get("/api/v1/rolverschillen")
    assert (answer.status_code, answer.json()["detail"]) == (
        503,
        "Grip kan nu niet nagaan welke rollen zijn vastgelegd. Probeer het straks opnieuw.",
    )


def test_a_role_does_not_show_in_what_is_read_of_the_budget(instance: Instance) -> None:
    year = today().year
    before = [instance.client.get(f"/api/v1/begrotingen/{year}{part}").json() for part in ("", "/geschiedenis")]
    assert instance.give(TESS, "meelezer")[0] == 200
    after = [instance.client.get(f"/api/v1/begrotingen/{year}{part}").json() for part in ("", "/geschiedenis")]
    assert after == before
    assert after[1] == []
