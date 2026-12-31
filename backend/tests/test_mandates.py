"""The mandate register against the real RegelHet. One register for every test, so each looks at its own rows."""

import uuid
from collections.abc import Iterator
from datetime import date
from http import HTTPStatus
from typing import Any

import pytest
from everyone import PERSON, TOON, called
from fastapi.testclient import TestClient
from recorder import ADMINISTRATOR, TEAM, Recorder, new_key
from regelhet_client import FUNCTION_HELD, MANDATE, MOZA, empty_regelhet
from scratch_database import scratch_database
from sqlalchemy import update
from sqlalchemy.orm import Session
from test_budgets import compare
from test_recording import STRANGE

from grip.access import ALLOWED, Access, Permission, Role, may_do
from grip.access.overview import REGISTER, UnclassifiedFieldError, readable_register
from grip.app import create_app
from grip.db.models import Person, TypedText
from grip.example_instance.setup import MINISTRY, PROGRAMME
from grip.recording import mandates
from grip.regelhet import client as regelhet_module
from grip.regelhet.client import RegelHet
from grip.settings import Settings

CONFLICT, NOT_FOUND = HTTPStatus.CONFLICT, HTTPStatus.NOT_FOUND
NOTHING = "Er is niets vastgelegd."
OF_ANOTHER = "Deze sleutel hoort bij iets anders. Er is nu niets vastgelegd."
NO_END = "Er is geen laatste dag om in te trekken."
CHANGED = "De laatste dag is intussen veranderd. Kijk eerst wat er nu staat."
WITHDRAWN = "Dit is al ingetrokken."
BOTH = ["/mandaten", "/functievervullingen"]


@pytest.fixture(scope="module")
def api() -> Iterator[Recorder]:
    url = empty_regelhet()
    with pytest.MonkeyPatch.context() as patch, scratch_database() as database_url:
        patch.setattr(regelhet_module, "today", lambda: date(2027, 3, 1))
        app = create_app(Settings(database_url=database_url, example_instance=True, regelhet_url=url))
        with TestClient(app, base_url="https://grip.example", raise_server_exceptions=False) as client:
            yield Recorder(client)


@pytest.fixture(autouse=True)
def signed_in(api: Recorder) -> None:
    api.sign_in()


def content(api: Recorder, path: str, **others: object) -> dict[str, object]:
    return api.mandate(**others) if path == "/mandaten" else api.holding(**others)


def row(api: Recorder, held: str) -> dict[str, Any] | None:
    """The row of a path such as /mandaten/..., or nothing when it is not in the register."""
    _, table, identifier = held.split("/")
    name = {"mandaten": "mandaat", "functievervullingen": "functievervulling"}[table]
    return next((entry for entry in api.get("/mandaten")[table] if entry[name] == identifier), None)


def last_day(api: Recorder, held: str) -> str | None:
    found = row(api, held)
    assert found is not None
    day: str | None = found["laatste_dag"]
    return day


def end(api: Recorder, day: str = "2027-12-31") -> dict[str, object]:
    return {"laatste_dag": day, "bron": api.text("bron")}


def erase(api: Recorder, table: type[Person | TypedText], identifier: object, column: str) -> None:
    app: Any = api.client.app
    with Session(app.state.engine) as database, database.begin():
        database.execute(update(table).where(table.id == uuid.UUID(str(identifier))).values({column: None}))


def test_a_mandate_comes_back_as_it_was_recorded(api: Recorder) -> None:
    function = api.text("functie", f" {STRANGE} ")
    body = api.mandate(functie=function, organisatie=str(MINISTRY), maximum=4_500_000_01, zelf_beslissen=True)
    held = api.held("/mandaten", body)
    expected = {name: value for name, value in body.items() if name != "bron"}
    assert row(api, held) == {
        **expected,
        "mandaat": held.split("/")[-1],
        "functie_naam": STRANGE,
        "organisatie_naam": "Ministerie van Voorbeelden",
        "laatste_dag": None,
        "geldt": True,
    }
    without_maximum = row(api, api.held("/mandaten", api.mandate(maximum=None, vanaf="2027-03-02")))
    assert without_maximum is not None
    assert (without_maximum["maximum"], without_maximum["geldt"]) == (None, False)


def test_someone_in_a_function_comes_back_with_a_name(api: Recorder) -> None:
    long = "Zoë " * 499 + "Zoë!"
    body = api.holding(functie=api.text("functie", long))
    held = api.held("/functievervullingen", body)
    assert len(long) == 2000
    assert row(api, held) == {
        "functievervulling": held.split("/")[-1],
        "functie": body["functie"],
        "functie_naam": long,
        "persoon": TEAM,
        "persoon_naam": "Tess Team",
        "vanaf": "2027-01-01",
        "laatste_dag": None,
        "geldt": True,
    }


def test_the_register_is_that_of_regelhet_with_names(api: Recorder) -> None:
    for path in BOTH:
        api.held(path, content(api, path))
    app: Any = api.client.app
    given, answer = app.state.regelhet.mandates(), api.get("/mandaten")
    assert given.keys() == answer.keys()
    for table, rows in answer.items():
        assert [{name: value for name, value in row.items() if not name.endswith("_naam")} for row in rows] == given[
            table
        ]


def test_a_fact_says_who_recorded_it_and_holds_no_name(api: Recorder) -> None:
    held = {path: api.held(path, content(api, path)) for path in BOTH}
    for path in BOTH:
        api.add(f"{held[path]}/beeindigingen", end(api))
    facts = api.facts()[-4:]
    origin = {"vastgelegd_door": ADMINISTRATOR, "rol": "beheerder", "namens": str(PROGRAMME)}
    assert all(origin.items() <= fact["fields"].items() for fact in facts)
    assert not any(name in str([fact["fields"] for fact in facts]) for name in ("Directeur", "Tess", "Programma"))


@pytest.mark.parametrize("path", BOTH)
def test_a_last_day_can_be_withdrawn_and_recorded_again(api: Recorder, path: str) -> None:
    held, seen = api.held(path, content(api, path)), end(api, "2027-02-28")
    assert api.refuse(f"{held}/beeindigingen/intrekkingen", seen, CONFLICT) == NO_END
    api.add(f"{held}/beeindigingen", end(api, "2027-02-28"))
    ended = row(api, held)
    assert ended is not None
    assert (ended["laatste_dag"], ended["geldt"]) == ("2027-02-28", False)
    again = api.refuse(f"{held}/beeindigingen", end(api))
    assert again == f"Dit heeft al een laatste dag, of is ingetrokken. {NOTHING}"
    api.add(f"{held}/beeindigingen/intrekkingen", seen)
    assert last_day(api, held) is None
    assert api.refuse(f"{held}/beeindigingen/intrekkingen", seen, CONFLICT) == NO_END
    # The last day itself still counts.
    api.add(f"{held}/beeindigingen", end(api, "2027-03-01"))
    ended = row(api, held)
    assert ended is not None
    assert (ended["laatste_dag"], ended["geldt"]) == ("2027-03-01", True)


@pytest.mark.parametrize("path", BOTH)
def test_only_the_last_day_that_was_seen_is_withdrawn(api: Recorder, path: str) -> None:
    held, seen, key = api.held(path, content(api, path)), end(api), new_key()
    api.add(f"{held}/beeindigingen", end(api))
    first = api.add(f"{held}/beeindigingen/intrekkingen", seen, key)
    # Someone else records another one in the meantime.
    api.add(f"{held}/beeindigingen", end(api, "2028-12-31"))
    before = api.facts()
    assert api.refuse(f"{held}/beeindigingen/intrekkingen", seen, CONFLICT) == CHANGED
    assert api.add(f"{held}/beeindigingen/intrekkingen", seen, key) == first
    other = seen | {"laatste_dag": "2028-12-31"}
    assert api.refuse(f"{held}/beeindigingen/intrekkingen", other, CONFLICT, key) == OF_ANOTHER
    without = {"bron": seen["bron"]}
    assert (
        api.refuse(f"{held}/beeindigingen/intrekkingen", without) == "Het verzoek klopt niet. Kijk naar: laatste_dag."
    )
    assert (last_day(api, held), api.facts()) == ("2028-12-31", before)


@pytest.mark.parametrize("path", BOTH)
def test_what_was_withdrawn_is_gone_and_takes_nothing_more(api: Recorder, path: str) -> None:
    held, source = api.held(path, content(api, path)), {"bron": api.text("bron")}
    api.add(f"{held}/beeindigingen", end(api))
    api.add(f"{held}/intrekkingen", source)
    assert row(api, held) is None
    assert api.refuse(f"{held}/intrekkingen", source, CONFLICT) == WITHDRAWN
    assert api.refuse(f"{held}/beeindigingen", end(api), CONFLICT) == WITHDRAWN
    assert api.refuse(f"{held}/beeindigingen/intrekkingen", end(api), CONFLICT) == WITHDRAWN


def test_a_withdrawal_leaves_the_others_as_they_are(api: Recorder) -> None:
    function = api.text("functie")
    first, second = (api.held("/mandaten", api.mandate(functie=function)) for _ in range(2))
    holding = api.held("/functievervullingen", api.holding(functie=function))
    for held in (first, second, holding):
        api.add(f"{held}/beeindigingen", end(api))
    api.add(f"{first}/beeindigingen/intrekkingen", end(api))
    assert [last_day(api, held) for held in (first, second, holding)] == [None, "2027-12-31", "2027-12-31"]
    api.add(f"{second}/intrekkingen", {"bron": api.text("bron")})
    assert [row(api, held) is None for held in (first, second, holding)] == [False, True, False]


@pytest.mark.parametrize("path", BOTH)
def test_a_request_that_is_sent_again_gets_its_first_answer(api: Recorder, path: str) -> None:
    key, body, source = new_key(), content(api, path), {"bron": api.text("bron")}
    held = f"{path}/{key}"
    sent: list[tuple[str, object, str, str]] = []

    def send(to: str, what: object, using: str) -> None:
        sent.append((to, what, using, api.add(to, what, using)))

    send(path, body, key)
    # Two ends, one after the other, so the second withdrawal is about another one than the first.
    for day in ("2027-12-31", "2028-12-31"):
        send(f"{held}/beeindigingen", end(api, day), new_key())
        send(f"{held}/beeindigingen/intrekkingen", end(api, day), new_key())
    send(f"{held}/beeindigingen", end(api, "2029-12-31"), new_key())

    def send_all_again() -> None:
        before = api.facts()
        assert [api.add(to, what, using) for to, what, using, _ in sent] == [first for *_, first in sent]
        assert api.facts() == before

    send_all_again()
    assert last_day(api, held) == "2029-12-31"
    send(f"{held}/intrekkingen", source, new_key())
    send_all_again()


@pytest.mark.parametrize("path", BOTH)
def test_a_key_belongs_to_one_request(api: Recorder, path: str) -> None:
    key, body = new_key(), content(api, path)
    api.add(path, body, key)
    assert api.refuse(path, body | {"vanaf": "2027-01-02"}, CONFLICT, key) == OF_ANOTHER
    held, last = f"{path}/{key}", end(api)
    assert api.refuse(f"{held}/beeindigingen/intrekkingen", last, CONFLICT, key) == OF_ANOTHER
    end_key, withdrawal_key = new_key(), new_key()
    api.add(f"{held}/beeindigingen", last, end_key)
    assert api.refuse(f"{held}/beeindigingen", last | {"laatste_dag": "2028-01-01"}, CONFLICT, end_key) == OF_ANOTHER
    assert api.refuse(f"{held}/beeindigingen/intrekkingen", last, CONFLICT, end_key) == OF_ANOTHER
    assert last_day(api, held) == "2027-12-31"
    api.add(f"{held}/beeindigingen/intrekkingen", last, withdrawal_key)
    other = end(api)
    assert api.refuse(f"{held}/beeindigingen/intrekkingen", other, CONFLICT, withdrawal_key) == OF_ANOTHER


UNKNOWN = {
    "functie": "Deze functie bestaat niet.",
    "organisatie": "Deze organisatie bestaat niet.",
    "persoon": "Deze persoon bestaat niet.",
    "bron": "Deze bron bestaat niet.",
}


@pytest.mark.parametrize(
    ("path", "name"),
    [
        ("/mandaten", "organisatie"),
        ("/functievervullingen", "persoon"),
        *((path, name) for path in BOTH for name in ("functie", "bron")),
    ],
)
def test_an_identifier_of_nothing_is_refused(api: Recorder, path: str, name: str) -> None:
    body = content(api, path)
    for typed in ("Jan Teamlid", "a/b", "", " ", 7, None):
        detail = api.refuse(path, body | {name: typed})
        assert name in detail
        assert "Teamlid" not in detail
    # A text of another kind, a person and an organisation are not what is needed here either.
    right = {"persoon": TEAM, "organisatie": str(PROGRAMME)}
    for identifier in {str(uuid.uuid4()), TEAM, str(PROGRAMME), api.text("reden")} - {right.get(name)}:
        assert api.refuse(path, body | {name: identifier}) == UNKNOWN[name]


@pytest.mark.parametrize("path", BOTH)
def test_the_source_of_an_end_or_a_withdrawal_has_to_exist(api: Recorder, path: str) -> None:
    held, unknown = api.held(path, content(api, path)), {"bron": str(uuid.uuid4())}
    assert api.refuse(f"{held}/beeindigingen", end(api) | unknown) == UNKNOWN["bron"]
    assert api.refuse(f"{held}/intrekkingen", unknown) == UNKNOWN["bron"]
    api.add(f"{held}/beeindigingen", end(api))
    assert api.refuse(f"{held}/beeindigingen/intrekkingen", end(api) | unknown) == UNKNOWN["bron"]


@pytest.mark.parametrize(
    ("change", "detail"),
    [
        ({"maximum": -1}, "Het maximum is lager dan nul of te hoog."),
        ({"maximum": 1_000_000_000_001}, "Het maximum is lager dan nul of te hoog."),
        ({"vanaf": "1999-12-31"}, "De eerste dag ligt te ver terug of te ver vooruit."),
        ({"vanaf": "2101-01-01"}, "De eerste dag ligt te ver terug of te ver vooruit."),
    ],
)
def test_the_regulation_refuses_an_impossible_mandate(
    api: Recorder, change: dict[str, object], detail: str, caplog: pytest.LogCaptureFixture
) -> None:
    assert api.refuse("/mandaten", api.mandate(**change)) == f"{detail} {NOTHING}"
    assert str(next(iter(change.values()))) not in caplog.text


@pytest.mark.parametrize("path", BOTH)
def test_a_last_day_before_the_first_is_refused(api: Recorder, path: str) -> None:
    held = api.held(path, content(api, path))
    for day in ("2026-12-31", "2101-01-01"):
        detail = "De laatste dag ligt voor de eerste dag, of te ver vooruit."
        assert api.refuse(f"{held}/beeindigingen", end(api, day)) == f"{detail} {NOTHING}"
    api.add(f"{held}/beeindigingen", end(api, "2027-01-01"))


def test_a_field_that_does_not_fit_or_is_left_out_is_refused(api: Recorder) -> None:
    for path in BOTH:
        body = content(api, path)
        for name in body:
            # Also the maximum: leaving it out must not mean that there is none.
            assert name in api.refuse(path, {key: value for key, value in body.items() if key != name})
        for name in ("mandaat", "functievervulling", "vastgelegd_door", "rol", "namens", "naam"):
            assert "een onbekend veld" in api.refuse(path, body | {name: TEAM})
        for day in ("2027-02-30", "20270101", "", 20270101, None):
            assert "vanaf" in api.refuse(path, body | {"vanaf": day})
    for amount in (1.0, 10.5, "100", True, 10**15):
        assert "maximum" in api.refuse("/mandaten", api.mandate(maximum=amount))
    for flag in (0, 1, "true", None):
        assert "zelf_beslissen" in api.refuse("/mandaten", api.mandate(zelf_beslissen=flag))


def test_nothing_is_added_to_what_does_not_exist(api: Recorder) -> None:
    source = {"bron": api.text("bron")}
    mandate, holding = api.held("/mandaten", api.mandate()), api.held("/functievervullingen", api.holding())
    # A mandate is not someone in a function, and the other way round.
    crossed = {"/mandaten": holding.split("/")[-1], "/functievervullingen": mandate.split("/")[-1]}
    details = {
        "/mandaten": "Dit mandaat bestaat niet.",
        "/functievervullingen": "Dit staat niet in het mandaatregister.",
    }
    for path in BOTH:
        for identifier in (uuid.uuid4(), "M-1", "a%2Fb", "%00", crossed[path]):
            for rest, body in (
                ("beeindigingen", end(api)),
                ("beeindigingen/intrekkingen", end(api)),
                ("intrekkingen", source),
            ):
                detail = api.refuse(f"{path}/{identifier}/{rest}", body, NOT_FOUND)
                assert detail == (details[path] if identifier != "a%2Fb" else "Dit bestaat niet.")


def test_a_removed_name_is_null(api: Recorder) -> None:
    function = api.text("functie", "Directeur")
    mandate = api.held("/mandaten", api.mandate(functie=function))
    holding = api.held("/functievervullingen", api.holding(functie=function, persoon=str(TOON)))
    erase(api, TypedText, function, "content")
    erase(api, Person, TOON, "name")
    first, second = row(api, mandate), row(api, holding)
    assert first is not None and second is not None
    assert (first["functie_naam"], first["organisatie_naam"]) == (None, "Programma Voorbeeld")
    assert (second["functie_naam"], second["persoon_naam"]) == (None, None)
    # What it says stays, and the function can still get another mandate.
    assert (first["functie"], second["persoon"]) == (function, str(TOON))
    api.held("/mandaten", api.mandate(functie=function))


def test_an_identifier_that_grip_does_not_know_has_no_name(api: Recorder) -> None:
    """An import, or whoever records in another way, can bring in anything."""
    app: Any = api.client.app
    known = api.text("functie", "Directeur")
    for number, function in enumerate(("F-0", known.upper(), api.text("bron"))):
        fields = {"mandaat": f"M-{number}", "functie": function}
        app.state.regelhet.record(None, f"test-{number}", "mandaatregister#1#MANDAAT", MOZA | MANDATE | fields)
        found = row(api, f"/mandaten/M-{number}")
        assert found is not None
        assert (found["functie"], found["functie_naam"], found["organisatie_naam"]) == (function, None, None)


@pytest.mark.parametrize("access", PERSON, ids=called)
def test_only_an_administrator_reads_or_changes_the_register(api: Recorder, access: Access) -> None:
    function = api.text("functie", "Geheim agent")
    source, last = {"bron": api.text("bron")}, end(api)
    bodies = {path: content(api, path, functie=function) for path in BOTH}
    held = [api.held(path, bodies[path]) for path in BOTH]
    before = api.facts()
    api.sign_in(PERSON[access])
    sent = [
        *(api.send(path, bodies[path]) for path in BOTH),
        *(api.send(f"{one}/beeindigingen", last) for one in held),
        *(api.send(f"{one}/beeindigingen/intrekkingen", last) for one in held),
        *(api.send(f"{one}/intrekkingen", source) for one in held),
        # Nobody without the permission learns what is in the register.
        *(api.send(f"{path}/{uuid.uuid4()}/intrekkingen", source) for path in BOTH),
    ]
    read = api.client.get("/api/v1/mandaten")
    allowed = access.role is Role.ADMINISTRATOR
    assert allowed == may_do([access], Permission.MANAGE_MANDATES)
    if allowed:
        assert [status for status, _ in sent] == [201] * 8 + [404] * 2
        assert read.status_code == 200
    else:
        assert [status for status, _ in sent] == [403] * 10
        assert read.status_code == 403
        assert "Geheim" not in read.text
        assert api.facts() == before


def test_the_register_has_a_permission_of_its_own(api: Recorder, monkeypatch: pytest.MonkeyPatch) -> None:
    mandate, claim = api.mandate(), api.claim(2027, 10)
    monkeypatch.setitem(ALLOWED, Role.TEAM, {Permission.MANAGE_MANDATES})
    api.sign_in(TEAM)
    key = new_key()
    recorded = api.add("/mandaten", mandate, key)
    assert api.add("/mandaten", mandate, key) == recorded
    assert next(fact["fields"]["rol"] for fact in api.facts() if fact["id"] == recorded) == "team"
    assert api.send("/claims", claim)[0] == 403
    monkeypatch.setitem(ALLOWED, Role.TEAM, {Permission.RECORD_BUDGET})
    assert api.send("/mandaten", mandate)[0] == 403
    assert api.send("/claims", claim)[0] == 201


def test_the_history_of_a_year_holds_nothing_of_the_register(api: Recorder) -> None:
    api.add("/claims", api.claim(2027, 10))
    held = [api.held(path, content(api, path)) for path in BOTH]
    for one in held:
        api.add(f"{one}/beeindigingen", end(api))
        api.add(f"{one}/beeindigingen/intrekkingen", end(api))
    of_the_register = {fact["id"] for fact in api.facts() if fact["basis"].startswith("mandaatregister")}
    assert len(of_the_register) >= 6
    for access, person in PERSON.items():
        api.sign_in(person)
        for year in (2026, 2027, 2028):
            response = api.client.get(f"/api/v1/begrotingen/{year}/geschiedenis")
            assert response.status_code == (200 if may_do([access], Permission.READ_HISTORY) else 403)
            assert not any(identifier in response.text for identifier in of_the_register)


def test_every_field_of_the_register_has_one_data_class() -> None:
    compare(mandates.Register, REGISTER)
    assert mandates.Register.model_fields.keys() == REGISTER.fields.keys()


def test_a_field_that_grip_does_not_know_gives_no_register(api: Recorder, monkeypatch: pytest.MonkeyPatch) -> None:
    holding = {**FUNCTION_HELD, "laatste_dag": None, "geldt": True, "salaris": 4321}
    monkeypatch.setattr(RegelHet, "mandates", lambda _: {"mandaten": [], "functievervullingen": [holding]})
    response = api.client.get("/api/v1/mandaten")
    assert (response.status_code, "4321" in response.text) == (500, False)
    with pytest.raises(UnclassifiedFieldError):
        readable_register([], {"mandaten": []})
