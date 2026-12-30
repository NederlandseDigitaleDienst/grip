"""A role starts and ends in the table and in the facts of RegelHet, or in neither, against the real RegelHet.

What goes wrong on the way goes wrong in front of that RegelHet, so what it recorded is what it really recorded.
"""

import time
import uuid
from collections.abc import Callable, Generator, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import cycle, islice
from typing import Any

import httpx2
import pytest
import regelhet_client
from everyone import BO, MEES, TESS, TOON
from fastapi.testclient import TestClient
from recorder import Recorder
from regelhet_client import CLAIM, GRANTER, INSTANCE
from scratch_database import scratch_database
from sqlalchemy import Engine, create_engine, delete, func, select, text, update
from sqlalchemy.orm import Session

from grip import roles
from grip.access import BudgetLevel, Permission, Role
from grip.app import create_app
from grip.db.models import Person, RoleChange, RoleGrant, SignInMethod
from grip.example_instance.setup import MINISTRY, PEOPLE, PROGRAMME
from grip.regelhet.client import RegelHet, today
from grip.regelhet.errors import BusyError, KeyReusedError, RefusedError, UnavailableError, UnexpectedAnswerError
from grip.roles import GiverError
from grip.sessions import people_with_roles, usable_here
from grip.settings import Settings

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
        "Grip kan dit nu niet vastleggen. Probeer het straks opnieuw.",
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

    def give(
        self, person: uuid.UUID, role: str, organisation: uuid.UUID = PROGRAMME, level: str = "alles"
    ) -> tuple[int, Any]:
        body = {"rol": role, "budgetinzage": level, "organisatie": str(organisation)}
        response = self.client.post(f"/api/v1/personen/{person}/rollen", json=body)
        return response.status_code, response.json()

    def end(self, person: uuid.UUID, role: str, organisation: uuid.UUID = PROGRAMME) -> tuple[int, Any]:
        response = self.client.delete(f"/api/v1/personen/{person}/rollen/{self.grant(person, role, organisation)}")
        return response.status_code, response.json()

    def grant(self, person: uuid.UUID, role: str, organisation: uuid.UUID = PROGRAMME) -> uuid.UUID:
        """The last grant of this role to this person."""
        with Session(self.engine) as database:
            query = select(RoleGrant.id).where(
                RoleGrant.person_id == person, RoleGrant.role == role, RoleGrant.organisation_id == organisation
            )
            return database.scalars(query.order_by(RoleGrant.granted_from.desc()).limit(1)).one()

    def catch_up(self) -> None:
        """What a server does when it starts."""
        roles.catch_up_at_start(roles.Turns(self.engine), self.regelhet, usable_here(True))

    def by_hand(self, person: uuid.UUID, held: str, **values: Any) -> None:
        """Change a role that a person has in the row itself, in the database."""
        with Session(self.engine) as database, database.begin():
            change_by_hand(database, person, held, **values)

    def end_by_hand(self, person: uuid.UUID, role: str) -> None:
        self.by_hand(person, role, granted_until=func.clock_timestamp())

    def add_by_hand(self, person: uuid.UUID, role: str, **values: Any) -> uuid.UUID:
        """Give a role in the database, which tells nobody."""
        grant = uuid.uuid4()
        row = {"id": grant, "person_id": person, "role": role, "level": "alles", "organisation_id": PROGRAMME}
        with Session(self.engine) as database, database.begin():
            database.add(RoleGrant(**row | values))
        return grant

    def changes(self) -> list[tuple[uuid.UUID, str, bool]]:
        """The changes that do not count, and whether each was stopped."""
        with Session(self.engine) as database:
            rows = database.scalars(select(RoleChange))
            return [(row.person_id, row.role, row.stopped_at is not None) for row in rows]

    def list_of_differences(self) -> list[dict[str, Any]]:
        response = self.client.get("/api/v1/rolverschillen")
        assert response.status_code == 200, response.text
        found: list[dict[str, Any]] = response.json()
        return found

    def differences(self) -> list[tuple[uuid.UUID, str, str]]:
        return [(uuid.UUID(one["persoon"]), one["rol"], one["soort"]) for one in self.list_of_differences()]

    def repair(self, *grants: object) -> tuple[int, Any]:
        body = {"roltoekenningen": [str(grant) for grant in grants]}
        response = self.client.post("/api/v1/rolverschillen/herstel", json=body)
        return response.status_code, response.json()

    def repair_everything(self) -> None:
        assert self.repair(*[one["roltoekenning"] for one in self.list_of_differences()]) == (200, [])

    def grams(self, article: int) -> list[Any]:
        cut, self.line.cut = self.line.cut, ""
        found = [gram for gram in self.regelhet.chronicle() if gram["basis"] == f"roltoekenning#{article}"]
        self.line.cut = cut
        return found

    def facts(self, person: uuid.UUID | None = None) -> list[Fields]:
        """Every role that was given, by the facts."""
        facts = [gram["fields"] for gram in self.grams(1)]
        return [fields for fields in facts if person is None or fields["persoon"] == str(person)]

    def ends(self) -> dict[str, Fields]:
        """Every end of a role, by the grant that it ends."""
        given = {gram["id"]: gram["fields"]["roltoekenning"] for gram in self.grams(1)}
        ends = self.grams(2)
        found: dict[str, Fields] = {given[gram["refers_to"]]: gram["fields"] for gram in ends}
        assert len(found) == len(ends), "a role ended twice"
        return found

    def recorded(self) -> int:
        return len(self.facts()) + len(self.ends())

    def roles(self, person: uuid.UUID) -> list[str]:
        """What access reads, the earliest first."""
        with Session(self.engine) as database:
            query = select(RoleGrant.role).where(RoleGrant.person_id == person, RoleGrant.granted_until.is_(None))
            return list(database.scalars(query.order_by(RoleGrant.granted_from, RoleGrant.id)))

    def agrees(self) -> None:
        """The table and the facts say the same, and every role is given once and ended once."""
        with Session(self.engine) as database:
            assert database.scalar(select(RoleChange)) is None
            grants = list(database.scalars(select(RoleGrant)))
        rows = {
            (str(row.id), str(row.person_id), row.role, row.level, str(row.organisation_id)): row.granted_until is None
            for row in grants
        }
        names = ("roltoekenning", "persoon", "toegekende_rol", "budgetinzage", "organisatie")
        ends, given = self.ends(), self.facts()
        facts = {tuple(fields[name] for name in names): fields["roltoekenning"] not in ends for fields in given}
        # What was recorded and never counted is not in the table, and has ended by the facts.
        assert {fact: holds for fact, holds in facts.items() if holds or fact in rows} == rows
        assert len(facts) == len(given)
        assert self.list_of_differences() == []


def change_by_hand(database: Session, person: uuid.UUID, held: str, **values: Any) -> None:
    now = (RoleGrant.person_id == person, RoleGrant.role == held, RoleGrant.granted_until.is_(None))
    assert database.scalars(update(RoleGrant).where(*now).values(**values).returning(RoleGrant.id)).all()


@dataclass(frozen=True)
class Asked:
    """Something that an administrator asks about a role of Tess, who has the role team."""

    ask: Callable[[Instance], tuple[int, Any]]
    role: str
    # The roles of Tess when it counts.
    after: list[str]
    not_done: str
    not_yet: str
    wrong: str


GIVE = Asked(
    ask=lambda instance: instance.give(TESS, "meelezer"),
    role="meelezer",
    after=["team", "meelezer"],
    not_done="De gevraagde rol is niet gegeven.",
    not_yet="De gevraagde rol is nog niet gegeven.",
    wrong="De rol, de persoon, de organisatie of wat iemand van het budget ziet klopt niet.",
)
END = Asked(
    ask=lambda instance: instance.end(TESS, "team"),
    role="team",
    after=[],
    not_done="De rol is niet beëindigd.",
    not_yet="De rol is nog niet beëindigd.",
    wrong="Dit einde hoort niet bij een rol.",
)
both = pytest.mark.parametrize("asked", [GIVE, END], ids=["give", "end"])
READY = "De wijziging staat klaar: stuur hetzelfde verzoek nog eens, dan maakt Grip haar af."
LATER = "Grip kan dit nu niet vastleggen. Probeer het straks opnieuw."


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
    recorded = {(fields["persoon"], fields["toegekende_rol"], fields["budgetinzage"]) for fields in instance.facts()}
    assert recorded == {(str(person), access.role, access.level) for person, _, access, _ in PEOPLE}
    for fields in instance.facts():
        assert [fields[name] for name in ("toegekend_door", "vastgelegd_door", "rol")] == ["grip"] * 3
        assert fields["namens"] == fields["organisatie"]
    instance.agrees()
    instance.start()
    instance.agrees()


def test_a_role_is_a_fact_with_who_gave_it_and_when_and_without_a_name(instance: Instance) -> None:
    status, answer = instance.give(TESS, "meelezer", MINISTRY, "zonder_functieregels")
    assert (status, [one["rol"] for one in answer["rollen"]]) == (200, ["team", "meelezer"])
    fields = instance.facts(TESS)[-1]
    grant = fields.pop("roltoekenning")
    assert grant == answer["rollen"][1]["id"]
    assert fields.pop("dag_van_roltoekenning") == today().isoformat()
    assert fields == {
        "persoon": str(TESS),
        "toegekende_rol": "meelezer",
        "budgetinzage": "zonder_functieregels",
        "organisatie": str(MINISTRY),
        "dag_van_toekenning": today().isoformat(),
        "toegekend_door": str(BO),
        "vastgelegd_door": str(BO),
        "rol": "beheerder",
        "namens": str(PROGRAMME),
    }
    instance.agrees()


def test_the_end_of_a_role_is_a_fact_about_that_role_alone(instance: Instance) -> None:
    assert instance.give(TESS, "meelezer")[0] == 200
    ended = instance.grant(TESS, "team")
    status, answer = instance.end(TESS, "team")
    assert (status, [one["rol"] for one in answer["rollen"]]) == (200, ["meelezer"])
    [(grant, fields)] = instance.ends().items()
    assert grant == str(ended)
    assert fields == {
        "dag_van_rolbeeindiging": today().isoformat(),
        "dag_van_beeindiging": today().isoformat(),
        "beeindigd_door": str(BO),
        "vastgelegd_door": str(BO),
        "rol": "beheerder",
        "namens": str(PROGRAMME),
    }
    instance.agrees()
    # Given again it is another grant, and the end of the first one stays.
    assert instance.give(TESS, "team")[0] == 200
    assert instance.roles(TESS) == ["meelezer", "team"]
    instance.agrees()


def test_a_fact_names_the_earliest_role_that_gives_the_permission(instance: Instance) -> None:
    recorder = Recorder(instance.client)

    def named() -> tuple[str, str]:
        """In whose name the last role and the last claim were recorded."""
        recorder.recorded_claim(today().year, 10)
        claim = instance.regelhet.chronicle()[-1]["fields"]
        fields = instance.facts()[-1]
        assert (claim["rol"], claim["namens"]) == (fields["rol"], fields["namens"])
        return str(claim["rol"]), str(claim["namens"])

    # Tess had another role before, and that one does not let her record.
    assert instance.give(TESS, "beheerder", MINISTRY)[0] == 200
    assert instance.give(TESS, "beheerder", PROGRAMME)[0] == 200
    instance.sign_in(instance.client, TESS)
    assert instance.give(TOON, "meelezer")[0] == 200
    assert named() == ("beheerder", str(MINISTRY))
    assert instance.end(TESS, "beheerder", MINISTRY)[0] == 200
    assert instance.give(MEES, "team")[0] == 200
    assert named() == ("beheerder", str(PROGRAMME))
    # At the same moment the identifier decides.
    instance.by_hand(BO, "beheerder", granted_from=func.now())
    with Session(instance.engine) as database, database.begin():
        moment = {"granted_from": func.now(), "level": "alles", "role": "beheerder", "person_id": BO}
        first, last = MINISTRY, uuid.UUID(int=2**128 - 1)
        database.execute(update(RoleGrant).where(RoleGrant.person_id == BO).values(id=last, granted_from=func.now()))
        database.add(RoleGrant(id=first, organisation_id=MINISTRY, **moment))
        database.flush()
        [person] = people_with_roles(database, Person.id == BO)
        assert [one.grant_id for one in person.held] == [first, last]
        assert person.acts_as(Permission.RECORD_BUDGET).grant_id == first


@both
def test_the_open_screens_hear_of_a_change_once_it_counts(instance: Instance, asked: Asked) -> None:
    counted = []
    instance.regelhet.changed = lambda: counted.append(instance.roles(TESS))
    assert asked.ask(instance)[0] == 200
    assert counted[-1] == asked.after


@both
@pytest.mark.parametrize(
    ("error", "left"),
    [(BusyError("others"), [False]), (RefusedError("no"), []), (roles.GiverError(), [True])],
    ids=["waits", "dropped", "stopped"],
)
def test_the_open_screens_hear_of_a_change_that_does_not_count(
    instance: Instance, monkeypatch: pytest.MonkeyPatch, error: Exception, left: list[bool], asked: Asked
) -> None:
    def fail(*_: object) -> None:
        raise error

    heard = []
    instance.regelhet.changed = lambda: heard.append(instance.changes())
    monkeypatch.setattr(roles, "_record", fail)
    assert asked.ask(instance)[0] != 200
    assert heard[-1] == [(TESS, asked.role, stopped) for stopped in left]


@both
def test_the_open_screens_hear_that_a_waiting_change_is_stopped_and_dropped(
    instance: Instance, monkeypatch: pytest.MonkeyPatch, asked: Asked
) -> None:
    instance.line.cut = "before"
    assert asked.ask(instance)[0] == 503
    instance.line.cut = ""

    def refuse(*_: object) -> None:
        raise RefusedError("no")

    heard = []
    instance.regelhet.changed = lambda: heard.append(instance.changes())
    monkeypatch.setattr(roles, "_record", refuse)
    assert instance.repair()[0] == 200
    assert (TESS, asked.role, True) in heard[-1]
    # Looking is no reason for others to look, or they would never stop.
    heard.clear()
    [difference] = instance.list_of_differences()
    assert (heard, difference["beeindiging"]) == ([], asked is END)
    assert instance.repair(difference["roltoekenning"]) == (200, [])
    assert heard == [[]]
    assert instance.roles(TESS) == ["team"]


def test_what_is_so_already_and_what_is_refused_record_nothing(instance: Instance) -> None:
    assert instance.end(TOON, "team")[0] == 200
    before = instance.recorded()
    assert instance.give(TESS, "team")[0] == 200
    assert instance.end(TOON, "team")[0] == 200
    assert instance.end(BO, "beheerder")[0] == 409
    assert instance.give(TESS, "team", level="alleen_totalen")[0] == 409
    assert instance.give(TESS, "team", uuid.uuid4())[0] == 400
    assert instance.give(uuid.uuid4(), "team")[0] == 404
    assert instance.recorded() == before
    instance.agrees()


@pytest.mark.parametrize("trouble", ["no RegelHet", "a long turn of someone else"])
def test_a_request_that_changes_nothing_does_not_need_regelhet(
    instance: Instance, trouble: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert instance.end(TOON, "team")[0] == 200
    monkeypatch.setattr(roles, "TURN", "200ms")

    def answers() -> None:
        status, answer = instance.give(TESS, "team")
        assert (status, answer["id"], [one["rol"] for one in answer["rollen"]]) == (200, str(TESS), ["team"])
        assert instance.end(TOON, "team") == (200, {"id": str(TOON), "naam": "Toon Totaal", "rollen": []})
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


def test_a_role_that_is_given_while_its_end_waits_starts_again(instance: Instance) -> None:
    instance.line.cut = "before"
    assert instance.end(TESS, "team")[0] == 503
    # She has it now, and not once the end is finished.
    assert instance.give(TESS, "team") == NOT_REPAIRED
    instance.line.cut = "everything"
    assert instance.give(TESS, "team") == NOT_REPAIRED
    # Another role of hers has nothing to do with it.
    instance.line.cut = ""
    assert instance.give(TESS, "team")[0] == 200
    assert (len(instance.facts(TESS)), len(instance.ends()), instance.roles(TESS)) == (2, 1, ["team"])
    instance.agrees()


@both
def test_without_regelhet_no_role_changes(instance: Instance, asked: Asked) -> None:
    instance.line.cut = "everything"
    status, answer = asked.ask(instance)
    assert (status, answer["detail"]) == (503, f"{asked.not_done} {LATER}")
    assert instance.roles(TESS) == ["team"]
    instance.line.cut = ""
    instance.agrees()


@both
@pytest.mark.parametrize("cut", ["before", "after"])
@pytest.mark.parametrize("finish", ["the same request", "another change", "a restart", "a repair"])
def test_a_change_that_stops_halfway_is_finished_once(instance: Instance, cut: str, finish: str, asked: Asked) -> None:
    recorded = instance.recorded()
    instance.line.cut = cut
    status, answer = asked.ask(instance)
    assert (status, answer["detail"]) == (503, f"{asked.not_yet} {READY}")
    # It does not count yet, and everyone who manages roles can see that.
    assert instance.roles(TESS) == ["team"]
    assert len({recorded, instance.recorded()}) == (1 if cut == "before" else 2)
    [difference] = instance.list_of_differences()
    assert (difference["rol"], difference["soort"]) == (asked.role, "staat_klaar")
    assert difference["beeindiging"] == (asked is END)

    # Another change does not pass it.
    status, answer = instance.give(TOON, "meelezer")
    assert (status, answer["status"], instance.roles(TOON)) == (503, 503, ["team"])
    # An end that is recorded already needs RegelHet no more, so then it is that other change that waits.
    recorded += 1 if finish == "another change" or (asked is END and cut == "after") else 0

    instance.line.cut = ""
    if finish == "the same request":
        assert asked.ask(instance)[0] == 200
    elif finish == "another change":
        assert instance.give(TOON, "meelezer")[0] == 200
    elif finish == "a restart":
        instance.start()
    else:
        assert instance.repair() == (200, [])
    assert instance.roles(TESS) == asked.after
    assert instance.recorded() - recorded == 1
    instance.agrees()


def test_changes_at_the_same_moment_on_two_servers_take_turns(instance: Instance) -> None:
    servers = [instance, Instance(instance.settings.database_url, instance.settings.regelhet_url)]
    questions: list[Callable[[Instance], tuple[int, Any]]] = [
        lambda server: server.give(TESS, "meelezer"),
        lambda server: server.end(TESS, "team"),
        lambda server: server.give(TESS, "beheerder"),
    ]
    wanted = list(islice(zip(cycle(servers), cycle(questions), strict=False), 2 * roles.AT_ONCE))
    with ThreadPoolExecutor(max_workers=len(wanted)) as pool:
        answers = list(pool.map(lambda one: one[1](one[0]), wanted))
    assert {status for status, _ in answers} == {200}
    assert set(instance.roles(TESS)) == {"meelezer", "beheerder"}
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
            assert other.get("/api/v1/ik").json()["rollen"][0]["rol"] == "meelezer"
            assert sum(not request.done() for request in requests) == roles.AT_ONCE
        assert [request.result(timeout=60) for request in requests].count(200) == roles.AT_ONCE
    # Every turn gave its place back, also those of who waited too long.
    monkeypatch.setattr(roles, "TURN", "1ms")
    with somebody_elses_turn(instance.engine):
        assert [instance.give(TOON, "meelezer")[0] for _ in range(roles.AT_ONCE)] == [503] * roles.AT_ONCE
    monkeypatch.setattr(roles, "TURN", "10s")
    assert instance.give(TESS, "meelezer")[0] == 200
    instance.agrees()


@both
def test_who_waits_too_long_for_a_turn_hears_that_nothing_changed(
    instance: Instance, monkeypatch: pytest.MonkeyPatch, asked: Asked
) -> None:
    monkeypatch.setattr(roles, "TURN", "200ms")
    with somebody_elses_turn(instance.engine):
        status, answer = asked.ask(instance)
        assert (status, answer["detail"]) == (503, f"{asked.not_done} {LATER}")
        for response in (instance.repair(), instance.client.get("/api/v1/rolverschillen")):
            status = response[0] if isinstance(response, tuple) else response.status_code
            assert status == 503
    instance.agrees()


@both
def test_a_server_that_stops_right_after_regelhet_recorded_finishes_at_the_next_start(
    instance: Instance, monkeypatch: pytest.MonkeyPatch, asked: Asked
) -> None:
    record, recorded = instance.regelhet.record, instance.recorded()

    def stop_after(*arguments: Any) -> str:
        record(*arguments)
        raise SystemError("the server stops here")

    with monkeypatch.context() as patch:
        patch.setattr(instance.regelhet, "record", stop_after)
        assert asked.ask(instance)[0] == 500
    assert (instance.roles(TESS), instance.recorded() - recorded) == (["team"], 1)
    instance.start()
    assert instance.roles(TESS) == asked.after
    instance.agrees()


@both
def test_a_change_that_regelhet_refuses_leaves_nothing_behind(
    instance: Instance, monkeypatch: pytest.MonkeyPatch, asked: Asked
) -> None:
    rule = "rolbeeindiging_klopt" if asked is END else "roltoekenning_klopt"

    def refuse(*_: object) -> str:
        raise RefusedError(f"{rule} is false", rule)

    with monkeypatch.context() as patch:
        patch.setattr(instance.regelhet, "record", refuse)
        status, answer = asked.ask(instance)
    assert (status, answer["detail"]) == (400, f"{asked.wrong} {asked.not_done}")
    assert instance.roles(TESS) == ["team"]
    instance.agrees()
    assert asked.ask(instance)[0] == 200


@both
def test_a_change_that_is_recorded_for_certain_counts(
    instance: Instance, monkeypatch: pytest.MonkeyPatch, asked: Asked
) -> None:
    record = instance.regelhet.record

    def doubt(*arguments: Any) -> str:
        raise UnexpectedAnswerError("a check on an unknown value", record(*arguments))

    with monkeypatch.context() as patch:
        patch.setattr(instance.regelhet, "record", doubt)
        assert asked.ask(instance)[0] == 200
    assert instance.roles(TESS) == asked.after
    instance.agrees()


@both
def test_a_change_of_which_nobody_knows_whether_it_was_recorded_waits(
    instance: Instance, monkeypatch: pytest.MonkeyPatch, asked: Asked
) -> None:
    def doubt(*_: object) -> str:
        raise UnexpectedAnswerError("no identifier")

    with monkeypatch.context() as patch:
        patch.setattr(instance.regelhet, "record", doubt)
        status, answer = asked.ask(instance)
    assert (status, answer["detail"]) == (503, f"{asked.not_yet} {READY}")
    assert instance.roles(TESS) == ["team"]
    assert instance.differences() == [(TESS, asked.role, "staat_klaar")]
    assert instance.repair() == (200, [])
    assert instance.roles(TESS) == asked.after
    instance.agrees()


@both
def test_nobody_can_take_the_key_of_a_change(instance: Instance, asked: Asked) -> None:
    assert instance.give(TESS, "beheerder")[0] == 200
    instance.line.cut = "before"
    assert asked.ask(instance)[0] == 503
    instance.line.cut = ""
    # Tess can read which change waits, and may record a budget.
    instance.sign_in(instance.client, TESS)
    [waiting] = instance.list_of_differences()
    recorder = Recorder(instance.client)
    recorder.add("/begrotingsregels", recorder.line(today().year), waiting["roltoekenning"])
    prefix = "rolbeeindiging" if asked is END else "roltoekenning"
    prefixed = {"Idempotency-Key": f"{prefix}:{waiting['roltoekenning']}"}
    body = recorder.line(today().year)
    assert instance.client.post("/api/v1/begrotingsregels", json=body, headers=prefixed).status_code == 400

    instance.sign_in(instance.client, BO)
    assert instance.give(TOON, "meelezer")[0] == 200
    assert set(instance.roles(TESS)) == {"beheerder", *asked.after}
    instance.agrees()


@both
def test_a_waiting_change_that_is_refused_stays_visible_and_blocks_nothing(instance: Instance, asked: Asked) -> None:
    instance.line.cut = "before"
    assert asked.ask(instance)[0] == 503
    instance.line.cut = ""
    [waiting] = instance.list_of_differences()
    # Nobody can do this through the API, so here something else writes to RegelHet.
    prefix = "rolbeeindiging" if asked is END else "roltoekenning"
    taken = f"{prefix}:{waiting['roltoekenning']}"
    instance.regelhet.record(BO, taken, "claim_op_budget#1#CLAIM", A_CLAIM)
    with pytest.raises(KeyReusedError):
        instance.regelhet.record(BO, taken, roles.GIVES, {})

    assert instance.give(TOON, "meelezer")[0] == 200
    expected = [(TESS, asked.role, "gestopt")]
    assert (instance.differences(), instance.roles(TESS)) == (expected, ["team"])
    assert instance.roles(TOON) == ["team", "meelezer"]
    instance.start()
    assert instance.end(TOON, "team")[0] == 200
    assert instance.repair()[0] == 200
    assert instance.differences() == expected
    # Someone looked at it, and lets it go.
    assert instance.repair(waiting["roltoekenning"]) == (200, [])
    assert instance.roles(TESS) == ["team"]
    instance.agrees()


def test_a_stopped_change_goes_when_the_same_role_is_given_after_all(
    instance: Instance, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(roles, "_check_giver", _refuse_the_giver)
        assert instance.give(TESS, "beheerder")[0] == 403
        assert instance.give(TESS, "meelezer")[0] == 403
    assert {kind for _, _, kind in instance.differences()} == {"telt_niet"}
    assert len(instance.changes()) == 2
    assert instance.give(TESS, "meelezer")[0] == 200
    # That of another role stays, and so does what was recorded before.
    assert instance.changes() == [(TESS, "beheerder", True)]
    assert len(instance.differences()) == 2
    instance.repair_everything()
    assert instance.roles(TESS) == ["team", "meelezer"]


def _refuse_the_giver(*_: object) -> None:
    raise GiverError


def test_a_refused_role_of_grip_itself_blocks_nothing(instance: Instance) -> None:
    refused = instance.add_by_hand(TESS, "meelezer")
    other = instance.add_by_hand(TOON, "meelezer")
    taken = f"roltoekenning:{refused}"
    instance.regelhet.record(BO, taken, "claim_op_budget#1#CLAIM", A_CLAIM)
    assert instance.give(MEES, "team")[0] == 200
    assert instance.facts(TOON)[-1]["roltoekenning"] == str(other)
    expected = [(TESS, "meelezer", "niet_vastgelegd")]
    assert instance.differences() == expected
    instance.start()
    assert (instance.repair()[0], instance.repair(refused)[0], instance.differences()) == (200, 409, expected)
    # Given again it is another grant, with a key of its own.
    assert instance.give(TESS, "meelezer")[0] == 200
    assert (instance.differences(), instance.roles(TESS)) == ([], ["team", "meelezer"])


@both
def test_a_waiting_change_that_the_regulation_refuses_blocks_nothing(
    instance: Instance, monkeypatch: pytest.MonkeyPatch, asked: Asked
) -> None:
    instance.line.cut = "before"
    assert asked.ask(instance)[0] == 503
    instance.line.cut = ""
    record = instance.regelhet.record

    def refuse(by: uuid.UUID | None, key: str, fact: str, fields: Fields, about: str | None) -> str:
        if about is not None or fields["persoon"] == str(TESS):
            raise RefusedError("refused", "roltoekenning_klopt")
        return record(by, key, fact, fields, about)

    with monkeypatch.context() as patch:
        patch.setattr(instance.regelhet, "record", refuse)
        assert instance.give(TOON, "meelezer")[0] == 200
    assert (instance.roles(TESS), instance.roles(TOON)) == (["team"], ["team", "meelezer"])
    assert instance.differences() == [(TESS, asked.role, "gestopt")]


@pytest.mark.parametrize("error", [UnexpectedAnswerError("no identifier"), RefusedError("refused")], ids=repr)
def test_a_role_of_grip_itself_that_regelhet_does_not_record_blocks_nothing(
    instance: Instance, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    instance.add_by_hand(TESS, "meelezer")
    record = instance.regelhet.record

    def fail(by: uuid.UUID | None, *arguments: Any) -> str:
        if by is None:
            raise error
        return record(by, *arguments)

    with monkeypatch.context() as patch:
        patch.setattr(instance.regelhet, "record", fail)
        assert instance.give(MEES, "team")[0] == 200
        assert instance.differences() == [(TESS, "meelezer", "niet_vastgelegd")]
    assert instance.repair() == (200, [])
    instance.agrees()


@both
@pytest.mark.parametrize("cut", ["before", "after"])
def test_a_waiting_change_stops_when_who_decided_it_lost_the_role_by_hand(
    instance: Instance, cut: str, asked: Asked
) -> None:
    assert instance.give(MEES, "beheerder")[0] == 200
    instance.line.cut = cut
    assert asked.ask(instance)[0] == 503
    recorded = instance.recorded()
    instance.end_by_hand(BO, "beheerder")
    instance.line.cut = ""
    instance.sign_in(instance.client, MEES)
    assert instance.give(TOON, "meelezer")[0] == 200
    assert (instance.roles(TESS), instance.roles(TOON)) == (["team"], ["team", "meelezer"])
    assert instance.recorded() == recorded + 1
    # When it was recorded already, the facts say something else than the table.
    kind = "gestopt" if cut == "before" else "wijkt_af" if asked is END else "telt_niet"
    assert set(instance.differences()) == {(TESS, asked.role, kind), (BO, "beheerder", "telt_niet")}
    if kind == "wijkt_af":
        # Grip does not say which of the two is right. A person ends the role, or gives it again.
        status, answer = instance.repair(instance.grant(TESS, "team"))
        assert (status, answer["detail"]) == (
            400,
            "Dit kan Grip niet herstellen. Beëindig de rol, of geef haar opnieuw.",
        )
        assert instance.end(TESS, "team")[0] == 200
        # It was recorded already.
        assert instance.recorded() == recorded + 1
    instance.repair_everything()
    assert instance.roles(BO) == []
    instance.agrees()


@both
def test_who_loses_the_role_while_regelhet_records_changes_nothing(
    instance: Instance, monkeypatch: pytest.MonkeyPatch, asked: Asked
) -> None:
    record = instance.regelhet.record

    def record_meanwhile(*arguments: Any) -> str:
        instance.end_by_hand(BO, "beheerder")
        return record(*arguments)

    assert instance.give(MEES, "beheerder")[0] == 200
    with monkeypatch.context() as patch:
        patch.setattr(instance.regelhet, "record", record_meanwhile)
        status, answer = asked.ask(instance)
    assert (status, answer["detail"]) == (403, f"Je mag geen rollen meer geven of beëindigen. {asked.not_done}")
    assert (instance.roles(TESS), instance.changes()) == (["team"], [(TESS, asked.role, True)])
    instance.sign_in(instance.client, MEES)
    kind = "wijkt_af" if asked is END else "telt_niet"
    assert (TESS, asked.role, kind) in instance.differences()


def test_a_change_waits_for_someone_who_works_in_the_table(instance: Instance, monkeypatch: pytest.MonkeyPatch) -> None:
    instance.line.cut = "before"
    assert instance.give(MEES, "beheerder")[0] == 503
    instance.line.cut = ""
    record = instance.regelhet.record
    with ThreadPoolExecutor() as pool, Session(instance.engine) as database:

        def record_meanwhile(*arguments: Any) -> str:
            change_by_hand(database, BO, "beheerder", granted_until=func.now())
            return record(*arguments)

        monkeypatch.setattr(instance.regelhet, "record", record_meanwhile)
        finishing = pool.submit(instance.catch_up)
        try:
            wait_until(instance.engine, "relation")
        finally:
            database.commit()
        finishing.result(timeout=20)
    assert instance.roles(MEES) == ["meelezer"]


@pytest.mark.parametrize("values", [{"role": "team"}, {"organisation_id": MINISTRY}], ids=["role", "organisation"])
@pytest.mark.parametrize("moment", ["before the fact is sent", "while RegelHet records"])
def test_a_waiting_change_stops_when_the_role_of_who_decided_it_is_another_one(
    instance: Instance, monkeypatch: pytest.MonkeyPatch, moment: str, values: dict[str, Any]
) -> None:
    assert instance.give(TESS, "beheerder")[0] == 200
    instance.line.cut = "before"
    assert instance.give(MEES, "beheerder")[0] == 503
    instance.line.cut = ""
    record = instance.regelhet.record

    def record_meanwhile(*arguments: Any) -> str:
        instance.by_hand(BO, "beheerder", **values)
        return record(*arguments)

    with monkeypatch.context() as patch:
        if moment == "while RegelHet records":
            patch.setattr(instance.regelhet, "record", record_meanwhile)
        else:
            instance.by_hand(BO, "beheerder", **values)
        instance.catch_up()
    assert (instance.roles(MEES), instance.changes()) == (["meelezer"], [(MEES, "beheerder", True)])
    assert len(instance.facts(MEES)) == (1 if moment == "before the fact is sent" else 2)


def test_a_waiting_change_counts_when_who_decided_it_only_lost_another_role(instance: Instance) -> None:
    assert instance.give(BO, "team")[0] == 200
    instance.line.cut = "before"
    assert instance.give(TESS, "meelezer")[0] == 503
    instance.line.cut = ""
    instance.end_by_hand(BO, "team")
    instance.start()
    assert (instance.roles(TESS), instance.changes()) == (["team", "meelezer"], [])


@pytest.mark.parametrize("cut", ["before", "after"])
def test_a_stopped_change_stays_stopped_when_who_decided_it_has_the_role_again(instance: Instance, cut: str) -> None:
    assert instance.give(TESS, "beheerder")[0] == 200
    instance.line.cut = cut
    assert instance.give(MEES, "beheerder")[0] == 503
    instance.line.cut = ""
    instance.end_by_hand(BO, "beheerder")
    instance.sign_in(instance.client, TESS)
    assert instance.give(TOON, "meelezer")[0] == 200
    assert instance.give(BO, "beheerder")[0] == 200
    instance.start()
    assert (instance.end(TOON, "team")[0], instance.repair()[0]) == (200, 200)
    assert instance.roles(MEES) == ["meelezer"]
    of_mees = [entry for entry in instance.differences() if entry[0] == MEES]
    assert of_mees == [(MEES, "beheerder", "gestopt" if cut == "before" else "telt_niet")]


@pytest.mark.parametrize("cut", ["before", "after"])
def test_a_waiting_change_never_takes_the_last_administrator_away(instance: Instance, cut: str) -> None:
    assert instance.give(TESS, "beheerder")[0] == 200
    instance.line.cut = cut
    assert instance.end(BO, "beheerder")[0] == 503
    instance.line.cut = ""
    instance.end_by_hand(TESS, "beheerder")
    instance.start()
    assert (instance.roles(BO), instance.changes()) == (["beheerder"], [(BO, "beheerder", True)])
    assert len(instance.ends()) == (0 if cut == "before" else 1)
    kind = "gestopt" if cut == "before" else "wijkt_af"
    assert set(instance.differences()) == {(BO, "beheerder", kind), (TESS, "beheerder", "telt_niet")}
    status, answer = instance.end(BO, "beheerder")
    assert (status, answer["detail"]) == (
        409,
        "Er moet een beheerder zijn die kan inloggen. Geef eerst iemand anders die rol.",
    )
    # What is right by now: Bo keeps the role, and Tess lost it.
    if kind == "wijkt_af":
        assert instance.give(BO, "beheerder")[0] == 200
    instance.repair_everything()
    assert (instance.roles(BO), instance.roles(TESS)) == (["beheerder"], ["team"])
    instance.agrees()


def test_the_last_administrator_stays_when_the_other_one_goes_while_regelhet_records(
    instance: Instance, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert instance.give(TESS, "beheerder")[0] == 200
    record = instance.regelhet.record

    def record_meanwhile(*arguments: Any) -> str:
        instance.end_by_hand(TESS, "beheerder")
        return record(*arguments)

    with monkeypatch.context() as patch:
        patch.setattr(instance.regelhet, "record", record_meanwhile)
        status, answer = instance.end(BO, "beheerder")
    assert (status, answer["detail"]) == (
        409,
        "Er moet een beheerder zijn die kan inloggen. Geef eerst iemand anders die rol.",
    )
    assert (instance.roles(BO), instance.changes()) == (["beheerder"], [(BO, "beheerder", True)])


@pytest.mark.parametrize("same", [True, False], ids=["the same", "another"])
def test_the_answer_is_true_when_regelhet_fails_after_a_waiting_change_was_finished(
    instance: Instance, same: bool
) -> None:
    instance.line.cut = "before"
    assert instance.end(TESS, "team")[0] == 503
    instance.line.cut = "reading after recording"
    status, answer = instance.end(TESS, "team") if same else instance.give(TESS, "meelezer")
    instance.line.cut = ""
    # The waiting change counts now, whatever this request asked for.
    assert instance.roles(TESS) == []
    if same:
        assert (status, answer["rollen"], instance.changes()) == (200, [], [])
    else:
        assert (status, answer["detail"]) == (503, f"{GIVE.not_yet} {READY}")
        assert instance.give(TESS, "meelezer")[0] == 200
    instance.agrees()


@both
@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (UnavailableError("gone"), "503 {not_yet} De wijziging staat klaar: stuur"),
        (RefusedError("no", "roltoekenning_klopt"), f"400 {GIVE.wrong} {{not_done}}"),
        (KeyReusedError("taken"), "409 Dit is geweigerd. {not_done}"),
        (GiverError(), "403 Je mag geen rollen meer geven of beëindigen. {not_done}"),
    ],
    ids=["unavailable", "refused", "key", "giver"],
)
def test_the_answer_is_true_when_only_the_waiting_change_before_it_counts(
    instance: Instance, monkeypatch: pytest.MonkeyPatch, error: Exception, expected: str, asked: Asked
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
        status, answer = asked.ask(instance)
    # Something was recorded and the roles did change, only not as was asked for.
    assert instance.roles(TESS) == ["team", "beheerder"]
    assert (len(instance.facts(TESS)), instance.ends()) == (2, {})
    wanted = expected.format(not_yet=asked.not_yet, not_done=asked.not_done)
    assert f"{status} {answer['detail']}".startswith(wanted)
    for untrue in ("niets vastgelegd", "gewijzigd"):
        assert untrue not in answer["detail"]


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (UnavailableError("gone"), "503 {} De wijziging staat klaar: stuur hetzelfde verzoek nog eens, dan maakt"),
        (RefusedError("no", "roltoekenning_klopt"), f"400 {GIVE.wrong} {{}}"),
        (KeyReusedError("taken"), "409 Dit is geweigerd. {}"),
        (GiverError(), "403 Je mag geen rollen meer geven of beëindigen. {}"),
    ],
    ids=["unavailable", "refused", "key", "giver"],
)
@pytest.mark.parametrize("meanwhile", ["nothing", "another role by hand"])
def test_a_failed_repair_only_says_that_the_role_is_missing_when_it_is(
    instance: Instance, monkeypatch: pytest.MonkeyPatch, error: Exception, expected: str, meanwhile: str
) -> None:
    instance.by_hand(TESS, "team", role="meelezer")
    assert instance.differences() == [(TESS, "meelezer", "wijkt_af")]

    def fail(*_: object) -> str:
        if meanwhile != "nothing":
            instance.by_hand(TESS, "meelezer", role="beheerder")
        raise error

    with monkeypatch.context() as patch:
        patch.setattr(instance.regelhet, "record", fail)
        status, answer = instance.give(TESS, "meelezer")
    outcome = "Deze persoon heeft deze rol al, maar een verschil is nog niet hersteld."
    if meanwhile != "nothing":
        outcome = f"De gevraagde rol is {'nog ' if status == 503 else ''}niet gegeven."
    assert f"{status} {answer['detail']}".startswith(expected.format(outcome))


def test_an_end_that_fails_after_someone_ended_the_role_by_hand_does_not_say_that_it_holds(
    instance: Instance, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object) -> str:
        instance.end_by_hand(TESS, "team")
        raise RefusedError("no", "rolbeeindiging_klopt")

    with monkeypatch.context() as patch:
        patch.setattr(instance.regelhet, "record", fail)
        status, answer = instance.end(TESS, "team")
    assert (status, answer["detail"]) == (
        400,
        "Dit einde hoort niet bij een rol. De rol geldt niet meer, maar een verschil is nog niet hersteld.",
    )


def test_a_repair_that_is_refused_halfway_does_not_say_that_nothing_was_recorded(
    instance: Instance, monkeypatch: pytest.MonkeyPatch
) -> None:
    grants = [instance.add_by_hand(person, "meelezer", granted_by=BO) for person in (TESS, TOON)]
    record = instance.regelhet.record

    def refuse_toon(by: uuid.UUID | None, key: str, fact: str, fields: Fields, about: str | None) -> str:
        if fields["persoon"] == str(TOON):
            raise RefusedError("no", "roltoekenning_klopt")
        return record(by, key, fact, fields, about)

    with monkeypatch.context() as patch:
        patch.setattr(instance.regelhet, "record", refuse_toon)
        status, answer = instance.repair(*grants)
    assert (status, answer["detail"]) == (
        400,
        f"{GIVE.wrong} Niet elk verschil is hersteld. Vraag de verschillen opnieuw op.",
    )
    assert instance.differences() == [(TOON, "meelezer", "niet_vastgelegd")]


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
    assert instance.give(TESS, "beheerder")[0] == 200
    instance.by_hand(TESS, "team", role="meelezer")
    difference = instance.differences()
    assert difference == [(TESS, "meelezer", "wijkt_af")]
    with every_place_taken(instance):
        assert instance.give(TESS, "meelezer") == NOT_REPAIRED
        # The difference of another role is no reason to refuse, also not of the same person.
        assert instance.give(TESS, "beheerder")[0] == 200
        assert instance.give(TOON, "team", level="alleen_totalen")[0] == 200
    assert instance.differences() == difference
    # The fact of before is ended with it, because the role that it names does not hold.
    assert instance.give(TESS, "meelezer")[0] == 200
    assert (instance.differences(), len(instance.ends())) == ([], 1)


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


def test_a_role_with_a_stopped_end_is_only_surely_right_when_the_facts_say_so(
    instance: Instance, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(roles, "_check_giver", _refuse_the_giver)
        instance.line.cut = "before"
        assert instance.end(TESS, "team")[0] == 503
        instance.line.cut = ""
        assert instance.repair()[0] == 200
    assert instance.differences() == [(TESS, "team", "gestopt")]
    instance.line.cut = "everything"
    assert instance.give(TESS, "team") == NOT_REPAIRED
    # Nothing finishes a stopped change, so it is not ready.
    status, answer = instance.end(TESS, "team")
    assert (status, answer["detail"]) == (503, f"{END.not_done} {LATER}")
    instance.line.cut = ""
    assert instance.give(TESS, "team")[0] == 200
    with every_place_taken(instance):
        assert instance.give(TESS, "team")[0] == 200


@both
def test_the_same_request_without_regelhet_says_that_the_change_is_ready(instance: Instance, asked: Asked) -> None:
    instance.line.cut = "before"
    first, again = asked.ask(instance), asked.ask(instance)
    assert first == again
    assert (again[0], again[1]["detail"]) == (503, f"{asked.not_yet} {READY}")


def test_an_answer_without_regelhet_says_which_role_counts_after_the_wait(
    instance: Instance, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(roles, "TURN", "1s")
    with ThreadPoolExecutor() as pool, somebody_elses_turn(instance.engine):
        # Tess has this role when the request comes in, and lost it when the answer goes out.
        request = pool.submit(instance.give, TESS, "team")
        wait_until(instance.engine, "advisory")
        instance.end_by_hand(TESS, "team")
        status, answer = request.result(timeout=20)
    assert (status, answer["detail"][:33]) == (503, "De gevraagde rol is niet gegeven.")


def test_who_loses_the_role_during_the_wait_reads_nothing(instance: Instance, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(roles, "TURN", "1s")
    with ThreadPoolExecutor() as pool, somebody_elses_turn(instance.engine):
        request = pool.submit(instance.give, TESS, "team")
        wait_until(instance.engine, "advisory")
        instance.end_by_hand(BO, "beheerder")
        assert request.result(timeout=20)[0] == 403


def test_who_loses_the_role_before_the_turn_comes_reads_nothing(instance: Instance) -> None:
    with ThreadPoolExecutor() as pool:
        with somebody_elses_turn(instance.engine):
            # Neither of these changes anything, and the answer would name the person.
            asked = [pool.submit(instance.give, TESS, "team"), pool.submit(instance.give, TOON, "team", level="alles")]
            wait_until(instance.engine, "advisory", len(asked))
            instance.end_by_hand(BO, "beheerder")
        assert [request.result(timeout=20)[0] for request in asked] == [403, 403]


def test_who_loses_the_role_while_the_facts_are_read_without_a_turn_reads_nothing(
    instance: Instance, monkeypatch: pytest.MonkeyPatch
) -> None:
    chronicle = instance.regelhet.chronicle
    reads: list[str] = []

    def fail_once() -> Any:
        reads.append("read")
        if len(reads) == 1:
            raise UnavailableError("gone")
        instance.end_by_hand(BO, "beheerder")
        return chronicle()

    monkeypatch.setattr(instance.regelhet, "chronicle", fail_once)
    status, answer = instance.give(TESS, "team")
    assert (status, len(reads)) == (403, 2)
    assert "rollen" not in answer


def test_reading_the_facts_without_a_turn_that_fails_keeps_no_place(instance: Instance) -> None:
    instance.line.cut = "everything"
    assert {instance.give(TESS, "team")[0] for _ in range(roles.AT_ONCE + 1)} == {200}


@both
def test_a_waiting_change_that_someone_in_the_table_holds_up_can_be_sent_again(
    instance: Instance, monkeypatch: pytest.MonkeyPatch, asked: Asked
) -> None:
    instance.line.cut = "before"
    assert asked.ask(instance)[0] == 503
    instance.line.cut = ""
    with Session(instance.engine) as database:
        change_by_hand(database, TESS, "team", granted_until=func.now())
        with monkeypatch.context() as patch:
            patch.setattr(roles, "TURN", "200ms")
            status, answer = asked.ask(instance)
        database.rollback()
    assert (status, answer["detail"]) == (503, f"{asked.not_yet} {READY}")
    assert asked.ask(instance)[0] == 200
    instance.agrees()


def test_after_the_table_lock_nothing_from_before_it_is_used(instance: Instance) -> None:
    with Session(instance.engine, expire_on_commit=False) as database:
        with database.begin():
            before = roles.current(database, TESS, "team", PROGRAMME)
        instance.by_hand(TESS, "team", role="meelezer")
        with database.begin():
            roles.lock_table(database)
            assert before is not None
            assert before.role == "meelezer"


def test_who_loses_the_role_while_a_repair_waits_records_nothing(instance: Instance) -> None:
    with ThreadPoolExecutor() as pool:
        with somebody_elses_turn(instance.engine):
            request = pool.submit(instance.repair)
            wait_until(instance.engine, "advisory")
            instance.by_hand(BO, "beheerder", role="team")
        assert request.result(timeout=10)[0] == 403


def test_the_first_administrator_that_someone_put_in_the_table_is_recorded(instance: Instance) -> None:
    first = uuid.uuid4()
    with Session(instance.engine) as database, database.begin():
        database.add(Person(id=first, name="Noor Nieuw"))
        database.flush()
        database.add(SignInMethod(person_id=first, issuer="voorbeeld", subject="noor"))
    instance.add_by_hand(first, Role.ADMINISTRATOR)
    assert instance.differences() == [(first, "beheerder", "niet_vastgelegd")]
    assert instance.give(TESS, "meelezer")[0] == 200
    [fields] = instance.facts(first)
    assert (fields["toegekend_door"], fields["vastgelegd_door"]) == ("grip", "grip")
    assert "Noor" not in str(instance.facts())
    instance.agrees()


def test_a_role_that_a_person_gave_outside_grip_is_only_recorded_by_someone_who_looked(instance: Instance) -> None:
    grant = instance.add_by_hand(TESS, "beheerder", granted_by=MEES)
    day_before = func.now() - func.make_interval(0, 0, 0, 1)
    earlier = instance.add_by_hand(TOON, "meelezer", granted_from=day_before, granted_by=MEES)
    expected = [(TOON, "meelezer", "niet_vastgelegd"), (TESS, "beheerder", "niet_vastgelegd")]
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
    instance.agrees()
    # Sent again it is all right already.
    assert instance.repair(grant, earlier) == (200, [])


def test_ending_a_role_that_nobody_recorded_first_records_that_it_was_given(instance: Instance) -> None:
    grant = instance.add_by_hand(TESS, "meelezer", granted_by=MEES)
    assert instance.end(TESS, "meelezer")[0] == 200
    fields = instance.facts(TESS)[-1]
    assert (fields["roltoekenning"], fields["toegekend_door"], fields["vastgelegd_door"]) == (
        str(grant),
        str(MEES),
        str(BO),
    )
    assert instance.ends()[str(grant)]["beeindigd_door"] == str(BO)
    instance.agrees()


def test_a_table_from_an_older_backup_is_seen_and_put_right_by_a_person(instance: Instance) -> None:
    assert instance.give(TESS, "meelezer")[0] == 200
    given = instance.grant(TESS, "meelezer")
    assert instance.end(TOON, "team")[0] == 200
    ended = instance.grant(TOON, "team")
    with Session(instance.engine) as database, database.begin():
        database.execute(delete(RoleGrant).where(RoleGrant.id == given))
        database.execute(update(RoleGrant).where(RoleGrant.id == ended).values(granted_until=None, ended_by=None))
    expected = {(TESS, "meelezer", "telt_niet"), (TOON, "team", "wijkt_af")}
    assert set(instance.differences()) == expected
    # Grip does not choose which of the two is right.
    instance.start()
    assert instance.repair() == (200, instance.list_of_differences())
    assert (set(instance.differences()), instance.roles(TESS)) == (expected, ["team"])
    # One that Grip cannot repair, so nothing of the request is recorded.
    assert instance.repair(given, ended)[0] == 400
    assert set(instance.differences()) == expected
    assert instance.repair(given)[0] == 200
    end = instance.ends()[str(given)]
    assert (end["beeindigd_door"], end["dag_van_beeindiging"]) == (str(BO), today().isoformat())
    before = instance.recorded()
    assert instance.end(TOON, "team")[0] == 200
    assert (instance.differences(), instance.recorded()) == ([], before)
    assert (instance.roles(TESS), instance.roles(TOON)) == (["team"], [])


def test_a_role_that_was_changed_by_hand_deviates_until_someone_ends_it(instance: Instance) -> None:
    by_hand: list[dict[str, Any]] = [
        {"role": "beheerder"},
        {"organisation_id": MINISTRY},
        {"level": "alleen_totalen"},
    ]
    for values in by_hand:
        instance.by_hand(TESS, "team", **values)
        [(person, _, kind)] = instance.differences()
        assert (person, kind) == (TESS, "wijkt_af")
        [role] = instance.roles(TESS)
        assert instance.end(TESS, role, values.get("organisation_id", PROGRAMME))[0] == 200
        assert (instance.differences(), instance.roles(TESS)) == ([], [])
        assert instance.give(TESS, "team")[0] == 200


def test_the_end_that_the_table_holds_is_recorded_with_its_own_day_and_person(instance: Instance) -> None:
    yesterday = datetime.now().astimezone() - timedelta(days=1)
    before = {"granted_from": yesterday - timedelta(days=9), "granted_until": yesterday}
    instance.by_hand(TESS, "team", **before, ended_by=MEES)
    instance.end_by_hand(TOON, "team")
    assert set(instance.differences()) == {(TESS, "team", "telt_niet"), (TOON, "team", "telt_niet")}
    instance.repair_everything()
    ends = instance.ends()
    of_tess, of_toon = (ends[str(instance.grant(person, "team"))] for person in (TESS, TOON))
    assert (of_tess["beeindigd_door"], of_tess["vastgelegd_door"]) == (str(MEES), str(BO))
    assert of_tess["dag_van_beeindiging"] == yesterday.date().isoformat()
    # Nobody knows who ended this one, so Bo says so now.
    assert (of_toon["beeindigd_door"], of_toon["vastgelegd_door"]) == (str(BO), str(BO))
    instance.agrees()


def test_a_role_that_ended_without_a_fact_is_never_recorded_afterwards(instance: Instance) -> None:
    ended = instance.add_by_hand(TESS, "beheerder", granted_by=BO)
    of_grip = instance.add_by_hand(TOON, "beheerder")
    for person in (TESS, TOON):
        instance.end_by_hand(person, "beheerder")
    before = instance.recorded()
    assert instance.differences() == []
    for grant in (ended, of_grip):
        status, answer = instance.repair(grant)
        assert (status, answer["detail"]) == (
            400,
            "Dit kan Grip niet herstellen. Beëindig de rol, of geef haar opnieuw.",
        )
    assert instance.repair()[0] == 200
    assert instance.recorded() == before


def test_a_fact_from_before_the_levels_says_the_same(instance: Instance, monkeypatch: pytest.MonkeyPatch) -> None:
    # Then a role took the place of the one before it, and nothing recorded an end.
    assert instance.give(TESS, "meelezer")[0] == 200
    assert instance.end(TESS, "team")[0] == 200
    chronicle = instance.regelhet.chronicle

    def as_recorded_before() -> list[Any]:
        grams: list[Any] = [dict(gram) for gram in chronicle() if gram["basis"] != "roltoekenning#2"]
        for gram in grams:
            if gram["basis"] == "roltoekenning#1":
                fields = dict(gram["fields"])
                if fields.pop("budgetinzage") == "alleen_totalen":
                    fields["toegekende_rol"] = "team_totalen"
                gram["fields"] = fields
        return grams

    without_a_level = [person for person, _, access, _ in PEOPLE if access.level is BudgetLevel.WITHOUT_FUNCTIONS]
    monkeypatch.setattr(instance.regelhet, "chronicle", as_recorded_before)
    # Nobody saw everything but the function lines before, so a fact cannot have said that.
    assert instance.differences() == [(person, "meelezer", "wijkt_af") for person in without_a_level]


def test_an_emptied_regelhet_gets_the_current_roles_of_grip_back_and_shows_the_others(instance: Instance) -> None:
    assert instance.give(TESS, "meelezer")[0] == 200
    assert instance.end(TOON, "team")[0] == 200
    regelhet_client.empty_regelhet()
    assert {kind for _, _, kind in instance.differences()} == {"niet_vastgelegd"}
    status, left = instance.repair()
    assert (status, [(entry["persoon"], entry["rol"]) for entry in left]) == (200, [(str(TESS), "meelezer")])
    assert instance.repair(left[0]["roltoekenning"]) == (200, [])
    assert len(instance.facts()) == len(PEOPLE)


def test_a_server_without_regelhet_starts_and_says_so(instance: Instance, caplog: pytest.LogCaptureFixture) -> None:
    instance.line.cut = "everything"
    client = instance.start()
    assert client.get("/api/v1/ik").json()["rollen"][0]["rol"] == "beheerder"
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
    assert instance.end(TESS, "team")[0] == 200
    after = [instance.client.get(f"/api/v1/begrotingen/{year}{part}").json() for part in ("", "/geschiedenis")]
    assert after == before
    assert after[1] == []
