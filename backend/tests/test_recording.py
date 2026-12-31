"""The write API against the real RegelHet, which keeps its facts. So every test has a budget year of its own."""

import os
import re
import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime
from http import HTTPStatus
from itertools import count
from pathlib import Path
from threading import Semaphore
from typing import Any

import httpx2
import pytest
import regelhet_client
from everyone import FULL, PERSON, WITHOUT_FUNCTIONS, called
from everyone import TOTALS as ONLY_TOTALS
from fastapi.testclient import TestClient
from recorder import ADMINISTRATOR, TEAM, Recorder, new_key, wish
from regelhet_client import accepted
from scratch_database import scratch_database
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from grip import recording
from grip.access import ALLOWED, Access, BudgetLevel, Permission, Role, may_do
from grip.access.overview import PREVIEW, readable_preview
from grip.app import create_app
from grip.db.models import RoleGrant, TypedText
from grip.example_instance.setup import MINISTRY, PROGRAMME
from grip.regelhet import client as regelhet_module
from grip.regelhet.errors import BusyError, RefusedError, UnavailableError, UnexpectedAnswerError
from grip.settings import Settings

STRANGE = "Zoë's «plan» 🧭\nop twee regels, met een / en een \\ en 'quotes\""
LETTER = {"soort": "opdrachtbrief", "dag_van_vastlegging": "2027-02-01"}
PROMISE = {"dag_van_toezegging": "2027-01-15", "dag_van_vastlegging": None}
YEARS = count(2030)
CONFLICT, NOT_FOUND = HTTPStatus.CONFLICT, HTTPStatus.NOT_FOUND


@pytest.fixture(scope="module")
def api() -> Iterator[Recorder]:
    url = os.environ["GRIP_REGELHET_TEST_URL"]
    with httpx2.Client(base_url=url, timeout=30) as http:
        regelhet = regelhet_client.RegelHet(http)
        regelhet.administrator = regelhet.sign_in("regelhet-admin", {})
        accepted(regelhet.call("POST", "/api/backoffice/testomgeving/leegmaken", regelhet.administrator))
    with pytest.MonkeyPatch.context() as patch, scratch_database() as database_url:
        patch.setattr(regelhet_module, "today", lambda: date(2027, 3, 1))
        app = create_app(Settings(database_url=database_url, example_instance=True, regelhet_url=url))
        with TestClient(app, base_url="https://grip.example", raise_server_exceptions=False) as client:
            yield Recorder(client)


@pytest.fixture(autouse=True)
def signed_in(api: Recorder) -> None:
    api.sign_in()


@pytest.fixture
def year() -> int:
    return next(YEARS)


def test_a_text_is_kept_as_it_was_typed(api: Recorder) -> None:
    identifier = api.text("activiteit", f"  {STRANGE}  ")
    app: Any = api.client.app
    with Session(app.state.engine) as database:
        text = database.get_one(TypedText, uuid.UUID(identifier))
        assert (text.kind, text.content) == ("activiteit", STRANGE)


def test_a_text_that_is_sent_again_is_one_text(api: Recorder) -> None:
    key, text = new_key(), {"soort": "bron", "inhoud": "Brief van 3 maart"}
    assert api.add("/teksten", text, key) == api.add("/teksten", text, key) == key
    assert api.refuse("/teksten", text | {"inhoud": "Brief van 4 maart"}, CONFLICT, key).startswith(
        "Deze sleutel hoort"
    )
    assert api.refuse("/teksten", text | {"soort": "reden"}, CONFLICT, key)
    app: Any = api.client.app
    with Session(app.state.engine) as database:
        assert database.scalar(select(func.count()).where(TypedText.id == uuid.UUID(key))) == 1


INVISIBLE = ["\u200b", "\u200b \u2060", "\ufeff", "\u2028", "\u3164", "\u2800", "\u115f\u1160", "\ufe0f", "\u00ad"]
TURNED = ["Brief \u202e3 maart", "\u202aBrief", "\u2066Brief\u2069", "Brief\u202c"]


@pytest.mark.parametrize(
    "content", ["", " \n ", "x" * 2001, "a\x00b", "a\x1bb", 7, None, *INVISIBLE, *TURNED], ids=ascii
)
def test_a_text_that_nobody_can_read_is_refused(api: Recorder, content: object) -> None:
    assert "inhoud" in api.refuse("/teksten", {"soort": "bron", "inhoud": content})


@pytest.mark.parametrize("content", ["👩\u200d🚀", "Zoë", "שלום 3", "نمی\u200cدن", "e\u0301", "?", "3"], ids=ascii)
def test_a_text_in_any_script_is_kept(api: Recorder, content: str) -> None:
    assert api.text("bron", content)


def test_a_text_of_an_unknown_kind_is_refused(api: Recorder) -> None:
    assert "soort" in api.refuse("/teksten", {"soort": "bericht", "inhoud": "Hallo"})


def test_a_budget_from_grant_to_withdrawal(api: Recorder, year: int) -> None:
    """Every route once, and each amount comes back as it was sent."""
    api.add("/toekenningen", api.grant(year, 100_000_01))
    line = api.line(year, 80_000_07)
    api.add("/begrotingsregels", line)
    path = f"/begrotingsregels/{line['begrotingsregel']}"
    amounts = {"jaren": [{"jaar": year, "bedrag": 70_000_03}], "reden": api.text("reden"), "bron": line["bron"]}
    change = api.add(f"{path}/wijzigingen", amounts)
    fixed = amounts | {"jaren": [{"jaar": year, "bedrag": 70_000_09}]}
    api.add(f"{path}/correcties", fixed | {"onderdeel": "bedragen", "verwijst_naar": change})

    claim = api.claim(year, 60_000_11, begrotingsregel=line["begrotingsregel"])
    api.add("/claims", claim)
    path = f"/claims/{claim['claim']}"
    source = {"bron": claim["bron"]}
    promise = api.add(f"{path}/grondslagen", {"soort": "toezegging", "bedrag": 61_000_13, **PROMISE, **source})
    changed = {"onderdeel": "toezegging", "verwijst_naar": promise, "bedrag": 62_000_17, **PROMISE, **source}
    api.add(f"{path}/wijzigingen", changed)
    [row] = api.get(f"/begrotingen/{year}/claims")
    assert (row["claim"], row["geclaimd"]) == (claim["claim"], 62_000_17)
    letter = api.add(f"{path}/grondslagen", {**LETTER, "bedrag": 63_000_19, **source})
    addendum = {"verwijst_naar": letter, "verschil": -1_000_01, "dag_van_vastlegging": "2027-02-15", **source}
    key = new_key()
    added = api.add(f"{path}/addenda", addendum, key)
    assert api.add(f"{path}/addenda", addendum, key) == added
    parts = [{"begin": f"{year}-01-01", "eind": f"{year}-06-30", "bedrag": 62_000_18}]
    api.add(f"{path}/betaalperioden", {"perioden": parts, **source})

    [row] = api.get(f"/begrotingen/{year}/claims")
    assert row["geclaimd"] == 62_000_18
    budget = api.get(f"/begrotingen/{year}")
    assert (budget["budget"], budget["geclaimd"]) == (100_000_01, 62_000_18)
    assert budget["beschikbaar"] == 37_999_83
    [planned] = api.get(f"/begrotingen/{year}/planning")["regels"]
    assert (planned["ingediend"], planned["huidig"]) == (80_000_07, 70_000_09)
    assert api.get(path)["betaling"]["perioden"][0]["bedrag"] == 62_000_18

    entries = api.get(f"/begrotingen/{year}/geschiedenis")
    [recorded] = [entry for entry in entries if entry["id"] == added]
    assert (recorded["vastgelegd_door"], recorded["rol"], recorded["namens"]) == (
        ADMINISTRATOR,
        "beheerder",
        str(PROGRAMME),
    )
    assert recorded["gegevens"]["verschil"] == -1_000_01

    api.add(f"{path}/intrekkingen", {"verwijst_naar": added, **source})
    assert api.get(f"/begrotingen/{year}")["geclaimd"] == 63_000_19
    [root] = [entry["id"] for entry in entries if entry["onderdeel"] == "claim"]
    api.add(f"{path}/intrekkingen", {"verwijst_naar": root, **source})
    assert api.get(f"/begrotingen/{year}/claims") == []


def test_an_incidental_grant_expires(api: Recorder, year: int) -> None:
    grant = api.grant(year, 500_00, incidenteel=True, einddatum=f"{year}-12-31", basis="toezegging")
    api.add("/toekenningen", grant)
    [row] = api.get(f"/begrotingen/{year}/toekenningen")
    assert (row["toekenning"], row["incidenteel"], row["einddatum"]) == (grant["toekenning"], True, f"{year}-12-31")
    assert api.get(f"/begrotingen/{year}")["incidenteel_budget"] == 500_00


def test_a_reason_covers_a_shortfall(api: Recorder, year: int) -> None:
    path = api.recorded_claim(year, 100)
    reason = {"begrotingsjaar": year, "reden": api.text("reden"), "bron": api.text("bron")}
    assert "tekort" in api.refuse(f"{path}/redenen", reason | {"begrotingsjaar": 2099})
    first = api.add(f"{path}/redenen", reason)
    better = {**reason, "reden": api.text("reden")}
    del better["begrotingsjaar"]
    api.add(f"{path}/correcties", {"onderdeel": "reden_tekort", "verwijst_naar": first, **better})
    assert [row["reden"] for row in api.get(f"/begrotingen/{year}")["redenen"]] == [better["reden"]]


def test_each_part_of_a_claim_can_be_corrected(api: Recorder, year: int) -> None:
    source = api.text("bron")
    agreed = {"dag_van_vastlegging": "2027-02-01"}
    bases: dict[str, dict[str, Any]] = {
        "toezegging": PROMISE,
        "uitgebrachte_offerte": {},
        "aanvaarde_offerte": agreed,
        "opdrachtbrief": agreed,
    }
    for basis, days in bases.items():
        path = api.recorded_claim(year, 10)
        [root] = [fact["id"] for fact in api.facts() if fact["fields"].get("claim") == path.split("/")[-1]]
        fields = {**days, "bron": source, "bedrag": 20}
        fact = api.add(f"{path}/grondslagen", {"soort": basis, **fields})
        again = {**fields, "onderdeel": basis, "verwijst_naar": fact, "bedrag": 30}
        api.add(f"{path}/correcties", again)
        rows = {row["claim"]: row for row in api.get(f"/begrotingen/{year}/claims")}
        # A quote that was not accepted yet is expected and not claimed.
        name = "voorzien" if basis == "uitgebrachte_offerte" else "geclaimd"
        assert rows[path.split("/")[-1]][name] == 30, basis
        content = {"onderdeel": "claim", "verwijst_naar": root, **api.claim_content(year, 40)}
        api.add(f"{path}/correcties", content)
        if basis in ("aanvaarde_offerte", "opdrachtbrief"):
            # These change with an addendum.
            assert api.refuse(f"{path}/wijzigingen", again)
        else:
            api.add(f"{path}/wijzigingen", again | {"bedrag": 35})


@pytest.mark.parametrize(("again", "year"), [("wijzigingen", 2025), ("correcties", 2026)])
def test_a_claim_can_change_without_a_contractor_or_budget_holder(api: Recorder, again: str, year: int) -> None:
    known = api.recorded_claim(year, 10)
    fields = api.claim(year, 10) | {"soort": "uitgave", "opdrachtnemer": None, "budgethouder": None}
    app: Any = api.client.app
    origin = {"rol": "beheerder", "namens": regelhet_client.INSTANCE}
    person = uuid.UUID(ADMINISTRATOR)
    root = app.state.regelhet.record(person, uuid.uuid4(), "claim_op_budget#1#CLAIM", {**fields, **origin})
    path = f"/claims/{fields['claim']}"
    content = {"onderdeel": "claim", "verwijst_naar": root, **api.claim_content(year, 40)}
    [known_root] = [fact["id"] for fact in api.facts() if fact["fields"].get("claim") == known.split("/")[-1]]
    for name in ("opdrachtnemer", "budgethouder"):
        emptied = content | {"verwijst_naar": known_root, name: None}
        assert "al bekend" in api.refuse(f"{known}/{again}", emptied)
        # To leave it out is a mistake, and nobody in particular is a typing error.
        assert name in api.refuse(f"{path}/{again}", {key: value for key, value in content.items() if key != name})
        assert api.refuse(f"{path}/{again}", content | {name: str(uuid.uuid4())}) == IDENTIFIERS[name]
        assert name in api.refuse("/claims", api.claim(year, 10, **{name: None}))
    api.add(f"{path}/{again}", content | {"opdrachtnemer": None, "budgethouder": None})
    [row] = [row for row in api.get(f"/begrotingen/{year}/claims") if path.endswith(row["claim"])]
    assert (row["opdrachtnemer"], row["budgethouder"], row["voorzien"]) == (None, None, 40)


def test_a_line_and_an_addendum_can_be_corrected(api: Recorder, year: int) -> None:
    line = api.line(year)
    root = api.add("/begrotingsregels", line)
    activity = api.text("activiteit")
    again = {name: line[name] for name in ("functie", "jaren", "bron")} | {"activiteit": activity}
    correction = {"onderdeel": "begrotingsregel", "verwijst_naar": root, **again}
    api.add(f"/begrotingsregels/{line['begrotingsregel']}/correcties", correction)
    [planned] = api.get(f"/begrotingen/{year}/planning")["regels"]
    assert planned["activiteit"] == activity

    path, source = api.recorded_claim(year, 10), line["bron"]
    letter = api.add(f"{path}/grondslagen", {**LETTER, "bedrag": 100, "bron": source})
    fields = {"dag_van_vastlegging": "2027-02-15", "bron": source}
    addendum = api.add(f"{path}/addenda", {"verwijst_naar": letter, "verschil": 5, **fields})
    api.add(f"{path}/correcties", {"onderdeel": "addendum", "verwijst_naar": addendum, "verschil": 7, **fields})
    assert api.get(path)["geclaimd"] == 107


def test_a_request_that_is_sent_again_gets_its_first_answer(api: Recorder, year: int) -> None:
    key, claim = new_key(), api.claim(year, 10)
    first = api.add("/claims", claim, key)
    before = api.facts()
    assert api.add("/claims", claim, key) == first
    assert api.facts() == before
    withdrawal, withdrawal_key = {"verwijst_naar": first, "bron": claim["bron"]}, new_key()
    path = f"/claims/{claim['claim']}"
    gone = api.add(f"{path}/intrekkingen", withdrawal, withdrawal_key)
    # The claim is gone by now, and the answers are still the first ones.
    assert api.add(f"{path}/intrekkingen", withdrawal, withdrawal_key) == gone
    assert api.add("/claims", claim, key) == first
    assert api.refuse(f"{path}/intrekkingen", withdrawal, CONFLICT) == "Dit is al ingetrokken."


def test_a_request_that_is_sent_again_while_regelhet_is_occupied_gets_its_first_answer(
    api: Recorder, year: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    line = api.line(year)
    api.add("/begrotingsregels", line)
    # A claim on a line is checked against the planning, which is a question about the whole year.
    claim = api.claim(year, 10, begrotingsregel=line["begrotingsregel"])
    key = new_key()
    first = api.add("/claims", claim, key)
    app: Any = api.client.app
    monkeypatch.setattr(app.state.regelhet, "_room_to_ask", Semaphore(0))
    assert api.add("/claims", claim, key) == first
    other = api.claim(year, 10, begrotingsregel=line["begrotingsregel"])
    detail = api.refuse("/claims", other, HTTPStatus.SERVICE_UNAVAILABLE)
    assert detail == "Grip is druk met rekenen. Er is niets vastgelegd. Probeer het straks opnieuw."


def test_a_line_that_is_sent_again_after_a_change_gets_its_first_answer(api: Recorder, year: int) -> None:
    key, line = new_key(), api.line(year, 100)
    first = api.add("/begrotingsregels", line, key)
    change = {"jaren": line["jaren"], "reden": api.text("reden"), "bron": line["bron"]}
    api.add(f"/begrotingsregels/{line['begrotingsregel']}/wijzigingen", change)
    assert api.add("/begrotingsregels", line, key) == first


def test_a_request_that_is_sent_again_after_the_role_ended_gets_its_first_answer(api: Recorder) -> None:
    year = 2028
    app: Any = api.client.app
    administrator = {"person_id": uuid.UUID(ADMINISTRATOR), "role": Role.ADMINISTRATOR, "level": BudgetLevel.ALL}
    long_ago = datetime(2020, 1, 1, tzinfo=UTC)
    earliest = RoleGrant(id=uuid.uuid4(), organisation_id=MINISTRY, granted_from=long_ago, **administrator)
    with Session(app.state.engine) as database, database.begin():
        database.add(earliest)
        earliest_id = earliest.id
    key, claim = new_key(), api.claim(year, 10)
    first = api.add("/claims", claim, key)
    before = api.facts()
    named = next(fact["fields"] for fact in before if fact["id"] == first)
    assert named["namens"] == str(MINISTRY)
    with Session(app.state.engine) as database, database.begin():
        database.execute(update(RoleGrant).where(RoleGrant.id == earliest_id).values(granted_until=func.now()))
    assert api.add("/claims", claim, key) == first
    assert api.facts() == before
    detail = "Deze sleutel hoort bij iets anders. Er is nu niets vastgelegd."
    assert api.refuse("/claims", claim | {"schatting": 11}, CONFLICT, key) == detail
    # A new request names the role that holds now.
    later = api.add("/claims", api.claim(year, 10))
    assert next(fact["fields"]["namens"] for fact in api.facts() if fact["id"] == later) == str(PROGRAMME)


def test_a_key_belongs_to_one_request_of_one_person(api: Recorder, year: int, monkeypatch: pytest.MonkeyPatch) -> None:
    key, claim = new_key(), api.claim(year, 10)
    api.add("/claims", claim, key)
    detail = "Deze sleutel hoort bij iets anders. Er is nu niets vastgelegd."
    assert api.refuse("/claims", claim | {"schatting": 11}, CONFLICT, key) == detail
    # Also when the other request would be refused by itself.
    assert api.refuse("/claims", claim | {"bron": str(uuid.uuid4())}, CONFLICT, key) == detail
    monkeypatch.setitem(ALLOWED, Role.TEAM, ALLOWED[Role.ADMINISTRATOR])
    api.sign_in(TEAM)
    assert api.refuse("/claims", claim, CONFLICT, key) == detail


@pytest.mark.parametrize("key", [None, "", "1", "geen-sleutel"])
def test_a_write_without_a_usable_key_is_refused(api: Recorder, year: int, key: str | None) -> None:
    before = api.facts()
    for path, body in (("/claims", api.claim(year, 10)), ("/teksten", {"soort": "bron", "inhoud": "Brief"})):
        headers = {} if key is None else {"Idempotency-Key": key}
        response = api.client.post(f"/api/v1{path}", json=body, headers=headers)
        assert (response.status_code, "Idempotency-Key" in response.json()["detail"]) == (400, True)
    assert api.facts() == before


IDENTIFIERS = {
    "claim": "Voor deze opdracht of uitgave is nog geen tekst vastgelegd.",
    "bron": "Deze bron bestaat niet.",
    "aanvrager": "Deze aanvrager bestaat niet.",
    "opdrachtnemer": "Deze opdrachtnemer bestaat niet.",
    "budgethouder": "Deze budgethouder bestaat niet.",
    "begrotingsregel": "Deze begrotingsregel staat niet in de planning van dit jaar.",
}


@pytest.mark.parametrize("name", [*IDENTIFIERS, "betaald_uit"])
def test_an_identifier_of_nothing_is_refused(api: Recorder, year: int, name: str) -> None:
    claim = api.claim(year, 10)
    # A slash would make a claim that no address can read, and a name would stay for ever.
    for typed in ("C/1", "Jan Jansen", " ", "", 7, "../teksten"):
        detail = api.refuse("/claims", claim | {name: typed})
        assert name in detail
        assert "Jansen" not in detail
    refused = api.refuse("/claims", claim | {name: str(uuid.uuid4())})
    # RegelHet knows which assignments count.
    assert refused == IDENTIFIERS.get(
        name,
        "Alleen een uitgave wordt betaald uit een opdracht, en die opdracht geldt in hetzelfde jaar. "
        "Er is niets vastgelegd.",
    )


def test_a_text_of_another_kind_is_not_the_one_that_is_needed(api: Recorder, year: int) -> None:
    reason = api.text("reden")
    assert api.refuse("/claims", api.claim(year, 10, claim=reason)) == IDENTIFIERS["claim"]
    assert api.refuse("/claims", api.claim(year, 10, bron=reason)) == IDENTIFIERS["bron"]
    assert api.refuse("/begrotingsregels", api.line(year, activiteit=reason)) == "Deze activiteit bestaat niet."
    line = api.refuse("/begrotingsregels", api.line(year, begrotingsregel=reason))
    assert line == "Voor deze begrotingsregel is nog geen tekst vastgelegd."
    grant = api.refuse("/toekenningen", api.grant(year, 10, toekenning=reason))
    assert grant == "Voor deze toekenning is nog geen tekst vastgelegd."
    # An organisation is not a person, and the other way round.
    assert api.refuse("/claims", api.claim(year, 10, aanvrager=str(MINISTRY))) == IDENTIFIERS["aanvrager"]
    assert api.refuse("/claims", api.claim(year, 10, opdrachtnemer=TEAM)) == IDENTIFIERS["opdrachtnemer"]


def test_an_identifier_is_used_once(api: Recorder, year: int) -> None:
    claim, line, grant = api.claim(year, 10), api.line(year), api.grant(year, 10)
    for path, body, detail in (
        ("/claims", claim, "Deze opdracht of uitgave bestaat al, of is ingetrokken."),
        ("/begrotingsregels", line, "Deze begrotingsregel bestaat al, of is ingetrokken."),
        ("/toekenningen", grant, "Deze toekenning bestaat al."),
    ):
        api.add(path, body)
        assert api.refuse(path, body) == f"{detail} Er is niets vastgelegd."


@pytest.mark.parametrize("amount", [1.0, 10.5, "100", True, None, 10**15, 10**400, "NaN"])
def test_an_amount_is_a_whole_number_of_cents(api: Recorder, year: int, amount: object) -> None:
    assert "schatting" in api.refuse("/claims", api.claim(year, 0, schatting=amount))
    years = [{"jaar": year, "bedrag": amount, "indicatief": False}]
    assert "bedrag" in api.refuse("/toekenningen", api.grant(year, 0, jaren=years))
    preview = {"begrotingsjaar": year, "soort": "opdracht", "schatting": amount, "betaald_uit": None}
    assert "schatting" in api.refuse("/claims/voorvertoning", preview)


@pytest.mark.parametrize("amount", [-1, 1_000_000_000_001])
def test_the_regulation_refuses_an_impossible_amount(
    api: Recorder, year: int, amount: int, caplog: pytest.LogCaptureFixture
) -> None:
    detail = api.refuse("/claims", api.claim(year, amount))
    assert detail == "De schatting is lager dan nul of te hoog, of er ontbreekt iets. Er is niets vastgelegd."
    assert str(amount) not in caplog.text
    preview = {"begrotingsjaar": year, "soort": "opdracht", "schatting": amount, "betaald_uit": None}
    assert api.refuse("/claims/voorvertoning", preview) == detail


@pytest.mark.parametrize(
    "day", ["2027-02-30", "20270201", "2027-W05-1", "1 februari", "", 20270201, "2027-02-01T00:00"]
)
def test_a_day_that_does_not_exist_is_refused(api: Recorder, year: int, day: object) -> None:
    path = api.recorded_claim(year, 10)
    letter = {**LETTER, "bedrag": 10, "bron": api.text("bron"), "dag_van_vastlegging": day}
    assert "dag_van_vastlegging" in api.refuse(f"{path}/grondslagen", letter)


def test_a_day_in_the_future_is_refused(api: Recorder, year: int) -> None:
    path = api.recorded_claim(year, 10)
    letter = {**LETTER, "bedrag": 10, "bron": api.text("bron"), "dag_van_vastlegging": "2027-03-02"}
    detail = "Een van de dagen ligt in de toekomst of te ver terug. Er is niets vastgelegd."
    assert api.refuse(f"{path}/grondslagen", letter) == detail


def test_a_field_that_is_unknown_or_left_out_is_refused(api: Recorder, year: int) -> None:
    claim = api.claim(year, 10)
    detail = api.refuse("/claims", claim | {"Jan Jansen": 4321})
    assert detail == "Het verzoek klopt niet. Kijk naar: een onbekend veld."
    for name in claim:
        assert name in api.refuse("/claims", {key: value for key, value in claim.items() if key != name})
    # Who recorded it and in which role is not up to the one who sends it.
    for name in ("vastgelegd_door", "rol", "namens"):
        assert api.refuse("/claims", claim | {name: TEAM}) == detail
        assert api.refuse("/toekenningen", api.grant(year, 10, **{name: TEAM})) == detail


def test_something_refers_only_to_what_belongs_to_it(api: Recorder, year: int) -> None:
    source = api.text("bron")
    mine, other = api.recorded_claim(year, 10), api.recorded_claim(year, 10)
    quote = {"soort": "uitgebrachte_offerte", "bedrag": 10, "bron": source}
    foreign, own = api.add(f"{other}/grondslagen", quote), api.add(f"{mine}/grondslagen", quote)
    elsewhere = "Dit verwijst naar iets dat hier niet bij hoort."
    for reference in (foreign, "bestaat-niet", "", STRANGE):
        assert api.refuse(f"{mine}/intrekkingen", {"verwijst_naar": reference, "bron": source}) == elsewhere
    promise = {"onderdeel": "toezegging", "verwijst_naar": own, "bedrag": 1, **PROMISE, "bron": source}
    detail = "Dit verwijst naar iets van een andere soort. Er is niets vastgelegd."
    assert api.refuse(f"{mine}/wijzigingen", promise) == detail
    addendum = {"verwijst_naar": own, "verschil": 1, "dag_van_vastlegging": "2027-02-01", "bron": source}
    assert api.refuse(f"{mine}/addenda", addendum) == detail


def test_nothing_is_added_to_what_does_not_exist(api: Recorder, year: int) -> None:
    source = api.text("bron")
    withdrawal = {"verwijst_naar": "x", "bron": source}
    for identifier in (uuid.uuid4(), "C-1", "a%2Fb", "%00"):
        assert api.refuse(f"/claims/{identifier}/intrekkingen", withdrawal, NOT_FOUND)
        assert api.refuse(f"/begrotingsregels/{identifier}/intrekkingen", withdrawal, NOT_FOUND)
    # A line is not a claim.
    line = api.line(year)
    api.add("/begrotingsregels", line)
    detail = api.refuse(f"/claims/{line['begrotingsregel']}/intrekkingen", withdrawal, NOT_FOUND)
    assert detail == "Deze opdracht of uitgave bestaat niet."


def test_what_was_withdrawn_takes_nothing_more(api: Recorder, year: int) -> None:
    claim, source = api.claim(year, 10), api.text("bron")
    root = api.add("/claims", claim)
    path = f"/claims/{claim['claim']}"
    quote = {"soort": "uitgebrachte_offerte", "bedrag": 10, "bron": source}
    basis = api.add(f"{path}/grondslagen", quote)
    api.add(f"{path}/intrekkingen", {"verwijst_naar": basis, "bron": source})
    again = {"onderdeel": "uitgebrachte_offerte", "verwijst_naar": basis, "bedrag": 12, "bron": source}
    assert api.refuse(f"{path}/correcties", again, CONFLICT) == "Dit is al ingetrokken."
    # Another one can come in its place.
    basis = api.add(f"{path}/grondslagen", quote)
    api.add(f"{path}/intrekkingen", {"verwijst_naar": root, "bron": source})
    for reference in (root, basis):
        assert api.refuse(f"{path}/intrekkingen", {"verwijst_naar": reference, "bron": source}, CONFLICT)
    assert api.refuse(f"{path}/grondslagen", quote, CONFLICT)

    line = api.line(year)
    root = api.add("/begrotingsregels", line)
    path = f"/begrotingsregels/{line['begrotingsregel']}"
    api.add(f"{path}/intrekkingen", {"verwijst_naar": root, "bron": source})
    amounts = {"jaren": line["jaren"], "reden": api.text("reden"), "bron": source}
    assert api.refuse(f"{path}/wijzigingen", amounts, CONFLICT) == "Dit is al ingetrokken."


def test_what_hangs_under_something_withdrawn_cannot_be_withdrawn(api: Recorder, year: int) -> None:
    path, source = api.recorded_claim(year, 10), api.text("bron")
    quote = {"bedrag": 20, "bron": source}
    basis = api.add(f"{path}/grondslagen", {"soort": "uitgebrachte_offerte", **quote})
    corrected = {"onderdeel": "uitgebrachte_offerte", "verwijst_naar": basis, **quote}
    correction = api.add(f"{path}/correcties", corrected)
    api.add(f"{path}/intrekkingen", {"verwijst_naar": basis, "bron": source})
    nothing_left = {"verwijst_naar": correction, "bron": source}
    assert api.refuse(f"{path}/intrekkingen", nothing_left, CONFLICT) == "Dit is al ingetrokken."

    line = api.line(year, 10)
    api.add("/begrotingsregels", line)
    path = f"/begrotingsregels/{line['begrotingsregel']}"
    amounts = {"jaren": [{"jaar": year, "bedrag": 20}], "reden": api.text("reden"), "bron": source}
    change = api.add(f"{path}/wijzigingen", amounts)
    correction = api.add(f"{path}/correcties", {"onderdeel": "bedragen", "verwijst_naar": change, **amounts})
    api.add(f"{path}/intrekkingen", {"verwijst_naar": change, "bron": source})
    nothing_left = {"verwijst_naar": correction, "bron": source}
    assert api.refuse(f"{path}/intrekkingen", nothing_left, CONFLICT) == "Dit is al ingetrokken."


def test_what_a_request_takes_along() -> None:
    kinds = {
        "claim": "1#CLAIM",
        "request": "24#AANVRAAG",
        "assignment": "25#TOEWIJZING",
        "approval": "26#GOEDKEURING",
        "letter": "5#GRONDSLAG",
        "second request": "24#AANVRAAG",
        "second assignment": "25#TOEWIJZING",
    }

    def fact(name: str, kind: str, about: str | None) -> dict[str, Any]:
        article, kind = kind.split("#")
        return {"id": name, "basis": f"claim_op_budget#{article}", "fact": kind, "refers_to": about}

    facts = [fact(name, kind, None if name == "claim" else "claim") for name, kind in kinds.items()]
    withdrawal = fact("withdrawal", "8#INTREKKING", "request")
    assert recording.withdrawn(facts) == set()
    assert recording.withdrawn([*facts, withdrawal]) == {"request", "assignment", "approval"}
    # A rejection takes the claim away, and so everything that refers to it.
    rejection = fact("rejection", "27#AFWIJZING", "claim")
    assert recording.withdrawn([*facts, rejection]) == {*kinds, "rejection"}


def test_a_correction_that_still_counts_can_be_withdrawn(api: Recorder, year: int) -> None:
    """A correction of a change takes its place, also when only that change is withdrawn."""
    claim = api.claim(year, 10)
    root = api.add("/claims", claim)
    path = f"/claims/{claim['claim']}"
    letter = api.add(f"{path}/grondslagen", {**LETTER, "bedrag": 10, "bron": claim["bron"]})
    api.add(f"{path}/intrekkingen", {"verwijst_naar": letter, "bron": claim["bron"]})

    def expected() -> int:
        [row] = api.get(f"/begrotingen/{year}/claims")
        amount: int = row["voorzien"]
        return amount

    def say(kind: str, about: str, estimate: int) -> str:
        content = api.claim_content(year, estimate)
        return api.add(f"{path}/{kind}", {"onderdeel": "claim", "verwijst_naar": about, **content})

    change = say("wijzigingen", root, 50)
    correction = say("correcties", change, 60)
    api.add(f"{path}/intrekkingen", {"verwijst_naar": change, "bron": claim["bron"]})
    assert expected() == 60
    better = say("correcties", correction, 70)
    assert expected() == 70
    for fact in (better, correction):
        api.add(f"{path}/intrekkingen", {"verwijst_naar": fact, "bron": claim["bron"]})
    assert expected() == 10


def test_a_claim_has_one_basis_of_a_kind(api: Recorder, year: int) -> None:
    path = api.recorded_claim(year, 10)
    quote = {"soort": "uitgebrachte_offerte", "bedrag": 10, "bron": api.text("bron")}
    api.add(f"{path}/grondslagen", quote)
    assert api.refuse(f"{path}/grondslagen", quote).startswith("Dit past niet bij de opdracht of uitgave.")


def test_a_claim_names_a_line_of_its_own_year(api: Recorder, year: int) -> None:
    line = api.line(year)
    api.add("/begrotingsregels", line)
    identifier = line["begrotingsregel"]
    assert api.refuse("/claims", api.claim(2099, 10, begrotingsregel=identifier)) == IDENTIFIERS["begrotingsregel"]
    claim = api.claim(year, 10, begrotingsregel=identifier)
    root = api.add("/claims", claim)
    content = api.claim_content(2099, 10, begrotingsregel=identifier)
    moved = {"onderdeel": "claim", "verwijst_naar": root, **content}
    assert api.refuse(f"/claims/{claim['claim']}/wijzigingen", moved) == IDENTIFIERS["begrotingsregel"]


def test_a_new_line_starts_at_zero_after_the_planning_changed(api: Recorder, year: int) -> None:
    first, later = api.line(year, 100), api.line(year, 50)
    api.add("/begrotingsregels", first)
    change = {"jaren": [{"jaar": year, "bedrag": 90}], "reden": api.text("reden"), "bron": first["bron"]}
    path = f"/begrotingsregels/{first['begrotingsregel']}"
    recorded = api.add(f"{path}/wijzigingen", change)
    assert "wijziging met een reden" in api.refuse("/begrotingsregels", later, CONFLICT)
    api.add("/begrotingsregels", api.line(year, 0))
    # A change that was withdrawn does not say that the plan was submitted.
    api.add(f"{path}/intrekkingen", {"verwijst_naar": recorded, "bron": first["bron"]})
    api.add("/begrotingsregels", later)


def correction_of(line: dict[str, object], root: str, **others: object) -> dict[str, object]:
    again = {name: line[name] for name in ("activiteit", "functie", "jaren", "bron")}
    return {"onderdeel": "begrotingsregel", "verwijst_naar": root, **again, **others}


def test_a_correction_gives_no_amount_to_a_line_that_was_not_submitted(api: Recorder, year: int) -> None:
    other = next(YEARS)
    submitted, elsewhere, later = api.line(year, 100), api.line(other, 10), api.line(year)
    roots = [api.add("/begrotingsregels", line) for line in (submitted, elsewhere)]
    change = {"jaren": [{"jaar": year, "bedrag": 90}], "reden": api.text("reden"), "bron": later["bron"]}
    api.add(f"/begrotingsregels/{submitted['begrotingsregel']}/wijzigingen", change)
    roots.append(api.add("/begrotingsregels", later))
    amount = [{"jaar": year, "bedrag": 50}]
    for line, root in ((elsewhere, roots[1]), (later, roots[2])):
        path = f"/begrotingsregels/{line['begrotingsregel']}/correcties"
        jaren = [*amount, {"jaar": other, "bedrag": 10}]
        assert "wijziging met een reden" in api.refuse(path, correction_of(line, root, jaren=jaren), CONFLICT)
        api.add(path, correction_of(line, root, functie=True))
    # A typing error in what was submitted can still be corrected.
    path = f"/begrotingsregels/{submitted['begrotingsregel']}/correcties"
    api.add(path, correction_of(submitted, roots[0], jaren=amount))


def test_a_line_stays_in_the_year_of_a_claim_on_it(api: Recorder, year: int) -> None:
    line, other = api.line(year, 10), next(YEARS)
    root = api.add("/begrotingsregels", line)
    path = f"/begrotingsregels/{line['begrotingsregel']}"
    moved = correction_of(line, root, jaren=[{"jaar": other, "bedrag": 0}])
    both = [{"jaar": year, "bedrag": 0}, {"jaar": other, "bedrag": 10}]
    amounts = {"jaren": both, "reden": api.text("reden"), "bron": line["bron"]}
    claim = api.recorded_claim(year, 10, begrotingsregel=line["begrotingsregel"])
    detail = "Op deze begrotingsregel staat een opdracht of uitgave in een jaar dat je weglaat."
    assert api.refuse(f"{path}/correcties", moved, CONFLICT).startswith(detail)
    # The year of a claim can also come from a change.
    change = api.add(f"{path}/wijzigingen", amounts)
    api.add(f"{path}/correcties", moved)
    dropped = amounts | {"jaren": moved["jaren"]}
    assert api.refuse(f"{path}/wijzigingen", dropped, CONFLICT).startswith(detail)
    correction = {"onderdeel": "bedragen", "verwijst_naar": change, **dropped}
    assert api.refuse(f"{path}/correcties", correction, CONFLICT).startswith(detail)
    [row] = api.get(f"/begrotingen/{year}/claims")
    assert row["begrotingsregel"] == line["begrotingsregel"]
    # Without the claim it can go.
    [claimed] = [fact["id"] for fact in api.facts() if fact["fields"].get("claim") == claim.split("/")[-1]]
    api.add(f"{claim}/intrekkingen", {"verwijst_naar": claimed, "bron": line["bron"]})
    api.add(f"{path}/correcties", correction)
    assert api.get(f"/begrotingen/{year}/planning")["regels"] == []


def test_a_grant_that_ends_before_it_starts_is_refused(api: Recorder, year: int) -> None:
    ends = api.grant(year, 10, incidenteel=True, einddatum=f"{year - 1}-12-31")
    assert api.refuse("/toekenningen", ends) == "De einddatum ligt voor het eerste jaar van de toekenning."
    assert api.refuse("/toekenningen", api.grant(year, 10, einddatum=f"{year}-12-31"))
    assert api.refuse("/toekenningen", api.grant(year, 10, incidenteel=True))
    assert "basis" in api.refuse("/toekenningen", api.grant(year, 10, basis="gerucht"))


NO_ROOM = "Grip kan hier niets meer van vastleggen. Meld dit bij wie Grip beheert."


def test_recording_stops_before_regelhet_does(api: Recorder, year: int, monkeypatch: pytest.MonkeyPatch) -> None:
    key, claim = new_key(), api.claim(year, 10)
    first = api.add("/claims", claim, key)
    monkeypatch.setattr(recording, "ROOM", 1)
    assert api.refuse("/claims", api.claim(year, 10), CONFLICT) == NO_ROOM
    assert api.add("/claims", claim, key) == first


# Every write, and whether it stops when RegelHet is nearly full.
STOPS = {
    "/claims": True,
    "/claims/{id}/grondslagen toezegging": True,
    "/claims/{id}/grondslagen uitgebrachte_offerte": True,
    "/claims/{id}/grondslagen aanvaarde_offerte": True,
    "/claims/{id}/grondslagen opdrachtbrief": True,
    "/claims/{id}/addenda": True,
    "/claims/{id}/betaalperioden": True,
    "/claims/{id}/redenen": True,
    "/claims/{id}/intrekkingen": True,
    "/claims/{id}/wijzigingen": False,
    "/claims/{id}/correcties": False,
    "/begrotingsregels": True,
    "/begrotingsregels/{id}/wijzigingen": True,
    "/begrotingsregels/{id}/intrekkingen": True,
    "/begrotingsregels/{id}/correcties begrotingsregel": False,
    "/begrotingsregels/{id}/correcties bedragen": False,
    "/toekenningen": False,
    "/teksten": False,
    "/mandaten": True,
    "/mandaten/{id}/beeindigingen": False,
    "/mandaten/{id}/beeindigingen/intrekkingen": True,
    "/mandaten/{id}/intrekkingen": True,
    "/functievervullingen": True,
    "/functievervullingen/{id}/beeindigingen": False,
    "/functievervullingen/{id}/beeindigingen/intrekkingen": True,
    "/functievervullingen/{id}/intrekkingen": True,
    "/aanvragen": True,
    "/aanvragen/{id}/toewijzingen": False,
    "/aanvragen/{id}/goedkeuringen": False,
    "/aanvragen/{id}/afwijzingen": True,
    "/aanvragen/{id}/intrekkingen": True,
}


@pytest.mark.parametrize("write", STOPS)
def test_only_what_fills_regelhet_stops(api: Recorder, monkeypatch: pytest.MonkeyPatch, write: str) -> None:
    # No amount is read here, so these share a year. There are not enough for one each.
    year = 2029
    claim, line = api.claim(year, 10), api.line(year)
    root, line_root = api.add("/claims", claim), api.add("/begrotingsregels", line)
    source = {"bron": claim["bron"]}
    amounts = {"jaren": line["jaren"], "reden": api.text("reden"), **source}
    change = api.add(f"/begrotingsregels/{line['begrotingsregel']}/wijzigingen", amounts)
    letter = api.add(f"/claims/{claim['claim']}/grondslagen", {**LETTER, "bedrag": 10, **source})
    route, _, kind = write.partition(" ")
    parts = [{"begin": f"{year}-01-01", "eind": f"{year}-06-30", "bedrag": 10}]
    agreed = {"bedrag": 10, "dag_van_vastlegging": "2027-02-01", **source}
    again = {"onderdeel": "claim", "verwijst_naar": root, **api.claim_content(year, 20)}
    end = {"laatste_dag": "2027-12-31", **source}
    mandate, holding = api.held("/mandaten", api.mandate()), api.held("/functievervullingen", api.holding())
    if route.endswith("/beeindigingen/intrekkingen"):
        for held in (mandate, holding):
            api.add(f"{held}/beeindigingen", end)
    draft, function = api.draft(), api.text("functie")
    of_admin = api.held("/mandaten", api.mandate(functie=function, zelf_beslissen=True)).split("/")[-1]
    if route.startswith("/aanvragen/"):
        api.held("/functievervullingen", api.holding(functie=function, persoon=ADMINISTRATOR))
        api.add("/aanvragen", wish(draft, year, 10))
        api.add(f"/aanvragen/{draft}/toewijzingen", {"beslisser": ADMINISTRATOR})
    # A year without money has a shortfall.
    decision = {"mandaat": of_admin, "reden_tekst": "Het moet"}
    bodies: dict[str, dict[str, Any]] = {
        "/aanvragen": wish(draft, year, 10),
        "/aanvragen/{id}/toewijzingen": {"beslisser": ADMINISTRATOR},
        "/aanvragen/{id}/goedkeuringen": decision | {"bedrag": 10},
        "/aanvragen/{id}/afwijzingen": decision,
        "/aanvragen/{id}/intrekkingen": {},
        "/claims": api.claim(year, 10),
        "toezegging": {"soort": kind, "bedrag": 10, **PROMISE, **source},
        "uitgebrachte_offerte": {"soort": kind, "bedrag": 10, **source},
        "aanvaarde_offerte": {"soort": kind, **agreed},
        "opdrachtbrief": {"soort": kind, **agreed},
        "/claims/{id}/addenda": {
            "verwijst_naar": letter,
            "verschil": 1,
            "dag_van_vastlegging": "2027-02-02",
            **source,
        },
        "/claims/{id}/betaalperioden": {"perioden": parts, **source},
        "/claims/{id}/redenen": {"begrotingsjaar": year, "reden": amounts["reden"], **source},
        "/claims/{id}/intrekkingen": {"verwijst_naar": letter, **source},
        "/claims/{id}/wijzigingen": again,
        "/claims/{id}/correcties": again,
        "/begrotingsregels": api.line(year),
        "/begrotingsregels/{id}/wijzigingen": amounts,
        "/begrotingsregels/{id}/intrekkingen": {"verwijst_naar": change, **source},
        "begrotingsregel": correction_of(line, line_root),
        "bedragen": {"onderdeel": kind, "verwijst_naar": change, **amounts},
        "/toekenningen": api.grant(year, 10),
        "/teksten": {"soort": "bron", "inhoud": "Brief"},
        "/mandaten": api.mandate(),
        "/functievervullingen": api.holding(),
        **{
            f"{held}/{{id}}/{rest}": body
            for held in ("/mandaten", "/functievervullingen")
            for rest, body in (
                ("beeindigingen", end),
                ("beeindigingen/intrekkingen", end),
                ("intrekkingen", source),
            )
        },
    }
    monkeypatch.setattr(recording, "ROOM", 0)
    paths = [
        f"/claims/{claim['claim']}",
        f"/begrotingsregels/{line['begrotingsregel']}",
        mandate,
        holding,
        f"/aanvragen/{draft}",
    ]
    kinds = {path.rpartition("/")[0]: path for path in paths}
    subject, has_identifier, rest = route.partition("/{id}")
    path = f"{kinds[subject]}{rest}" if has_identifier else route
    body = bodies[kind or route]
    if STOPS[write]:
        assert api.refuse(path, body, CONFLICT) == NO_ROOM
    else:
        api.add(path, body)


# A draft is no fact, so RegelHet has nothing to do with it.
NO_FACT = {"/concepten"}


def test_every_write_is_known_to_stop_or_to_go_on(api: Recorder) -> None:
    described = api.get("/openapi.json")["paths"]
    writes = {path for path, item in described.items() if "409" in item.get("post", {}).get("responses", {})}
    assert writes - NO_FACT == {write.partition(" ")[0] for write in STOPS}


def test_what_stops_is_what_regelhet_keeps_a_row_of() -> None:
    per = r"per: \{kind: \w+#(\w+), article: (\w+#\d+)\}"
    reductions = Path(__file__).parents[2] / "regelhet" / "cells" / "budgetontvanger" / "reductions"
    found = [match for path in reductions.rglob("*.yaml") for match in re.findall(per, path.read_text())]
    rows = {f"{article}#{kind}" for kind, article in found}
    assert rows == recording.LIMITED


def preview_of(claim: dict[str, object]) -> dict[str, object]:
    return {name: claim[name] for name in ("begrotingsjaar", "soort", "schatting", "betaald_uit")}


def test_a_preview_says_what_recording_would_do_and_records_nothing(api: Recorder, year: int) -> None:
    api.add("/toekenningen", api.grant(year, 100_00))
    for estimate, available, shortfall in ((40_03, 59_97, 0), (70_00, 0, 10_03)):
        claim = api.claim(year, estimate)
        before = api.facts()
        status, answer = api.send("/claims/voorvertoning", preview_of(claim))
        assert status == 200, answer
        assert api.facts() == before
        api.add("/claims", claim)
        # An estimate is expected and not yet claimed.
        budget = api.get(f"/begrotingen/{year}")
        assert (answer["beschikbaar"], answer["tekort"]) == (budget["beschikbaar"], budget["tekort"])
        assert answer["tekort"] == shortfall
        assert answer["reden_nodig"] is (shortfall > 0)
        assert (answer["telt_mee"], available >= 0) == (True, True)


def test_a_preview_needs_no_key_and_refuses_what_recording_refuses(api: Recorder, year: int) -> None:
    question = {"begrotingsjaar": year, "soort": "opdracht", "schatting": 10, "betaald_uit": None}
    assert api.client.post("/api/v1/claims/voorvertoning", json=question).status_code == 200
    detail = api.refuse("/claims/voorvertoning", question | {"betaald_uit": str(uuid.uuid4())})
    assert detail.startswith("Alleen een uitgave wordt betaald uit een opdracht")
    assert "een onbekend veld" in api.refuse("/claims/voorvertoning", question | {"claim": str(uuid.uuid4())})


def test_a_preview_hides_every_amount_from_who_sees_only_totals() -> None:
    preview = {"telt_mee": True, "beschikbaar": 123, "tekort": 0, "reden_nodig": False}
    assert preview.keys() == PREVIEW.fields.keys()
    assert readable_preview([ONLY_TOTALS], preview) == {"telt_mee": True}
    assert readable_preview([], preview) == {}
    for role in (*FULL, WITHOUT_FUNCTIONS):
        assert readable_preview([role], preview) == preview


@pytest.mark.parametrize("access", PERSON, ids=called)
def test_only_an_administrator_records(api: Recorder, year: int, access: Access) -> None:
    claim, line, grant = api.claim(year, 10), api.line(year), api.grant(year, 10)
    api.sign_in(PERSON[access])
    sent = [
        api.send("/teksten", {"soort": "bron", "inhoud": "Brief"}),
        api.send("/toekenningen", grant),
        api.send("/begrotingsregels", line),
        api.send("/claims/voorvertoning", preview_of(claim)),
        api.send("/claims", claim),
    ]
    allowed = access.role is Role.ADMINISTRATOR
    assert allowed == may_do([access], Permission.RECORD_BUDGET)
    assert [status for status, _ in sent] == ([201, 201, 201, 200, 201] if allowed else [403] * 5)


def test_a_claim_is_recorded_with_a_line_and_a_contractor_chosen_by_name(api: Recorder, year: int) -> None:
    content = api.line(year, 100) | {"begrotingsregel": api.text("begrotingsregel", STRANGE)}
    api.add("/begrotingsregels", content)
    lines = {row["omschrijving"]: row["begrotingsregel"] for row in api.get(f"/begrotingen/{year}/planning")["regels"]}
    organisations = {row["naam"]: row["id"] for row in api.get("/organisaties")}
    chosen = {"begrotingsregel": lines[STRANGE], "opdrachtnemer": organisations["Ministerie van Voorbeelden"]}
    claim = api.get(api.recorded_claim(year, 10, **chosen))
    assert (claim["begrotingsregel"], claim["opdrachtnemer_naam"]) == (lines[STRANGE], "Ministerie van Voorbeelden")


@pytest.mark.parametrize(
    ("error", "status", "expected"),
    [
        (BusyError("4321"), HTTPStatus.SERVICE_UNAVAILABLE, "Er is niets vastgelegd. Probeer het straks opnieuw."),
        (UnavailableError("4321"), HTTPStatus.SERVICE_UNAVAILABLE, "Misschien is dit al vastgelegd."),
        (UnexpectedAnswerError("4321"), HTTPStatus.BAD_GATEWAY, "Misschien is dit al vastgelegd."),
        (
            UnexpectedAnswerError("4321", "feit-1"),
            HTTPStatus.BAD_GATEWAY,
            "Dit is vastgelegd, maar het is niet goed gecontroleerd.",
        ),
        (RefusedError("4321"), HTTPStatus.BAD_REQUEST, "Dit is geweigerd. Er is niets vastgelegd."),
        (RuntimeError("4321"), HTTPStatus.INTERNAL_SERVER_ERROR, "Misschien is dit al vastgelegd."),
    ],
    ids=["busy", "no answer", "wrong answer", "recorded", "refused", "unexpected"],
)
def test_an_error_says_whether_something_was_recorded(
    api: Recorder, year: int, monkeypatch: pytest.MonkeyPatch, error: Exception, status: int, expected: str
) -> None:
    claim = api.claim(year, 10)

    def fail(*_: object) -> None:
        raise error

    monkeypatch.setattr(regelhet_module.RegelHet, "record", fail)
    given, answer = api.send("/claims", claim)
    assert (given, expected in answer["detail"], "4321" in str(answer)) == (status, True, False)


def test_an_error_before_recording_does_not_say_that_something_was_recorded(
    api: Recorder, year: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = api.recorded_claim(year, 10)

    def fail(_: object) -> None:
        raise UnavailableError("no answer")

    monkeypatch.setattr(regelhet_module.RegelHet, "chronicle", fail)
    status, answer = api.send(f"{path}/intrekkingen", {"verwijst_naar": "x", "bron": str(uuid.uuid4())})
    assert (status, answer["detail"]) == (503, "Grip kan het budget nu niet bereiken. Probeer het straks opnieuw.")


def test_neither_an_answer_nor_the_log_repeats_what_was_sent(
    api: Recorder, year: int, caplog: pytest.LogCaptureFixture
) -> None:
    path = api.recorded_claim(year, 10)
    secret = {
        "soort": "opdrachtbrief",
        "bedrag": -987654,
        "dag_van_vastlegging": "2027-02-01",
        "bron": api.text("bron"),
    }
    details = [
        api.refuse(f"{path}/grondslagen", secret),
        api.refuse(f"{path}/grondslagen", secret | {"bedrag": "987654"}),
        api.refuse(f"{path}/grondslagen", secret | {"soort": "987654"}),
        api.refuse(f"{path}/grondslagen", secret | {"bron": "987654"}),
        api.refuse(f"{path}/grondslagen", secret | {"987654": 1}),
        api.refuse(f"{path}/grondslagen", [987654]),
    ]
    assert not any("987654" in text for text in [*details, caplog.text])
