"""The texts and names in the answers of the budget: only for what the reader may read (GDR 0023 and 0031)."""

import os
import uuid
from collections.abc import Callable, Iterator
from datetime import date
from typing import Any

import pytest
from everyone import FULL, PERSON, TEAM, TOTALS, WITHOUT_FUNCTIONS
from fastapi.testclient import TestClient
from regelhet_client import CLAIM, Fields
from regelhet_client import RegelHet as Facts
from scratch_database import scratch_database
from sqlalchemy import create_engine, update
from sqlalchemy.orm import Session
from test_access_overview import Year

from grip import names
from grip.access import Access
from grip.access.overview import UnclassifiedFieldError
from grip.access.texts import ADDED, NeverAboutAFunction
from grip.app import create_app
from grip.db.models import TypedText
from grip.example_instance.setup import MINISTRY
from grip.regelhet import client as regelhet_module
from grip.settings import Settings

BUDGET = "/api/v1/begrotingen/2027"
PARTS = ["", "/claims", "/planning", "/toekenningen", "/prognose"]
ON_FUNCTION = "Inhuur van een verzonnen rol"
OTHER = "Verzonnen hosting"
REASON = "Een verzonnen reden"


@pytest.fixture(scope="module")
def database_url() -> Iterator[str]:
    with scratch_database() as url:
        yield url


@pytest.fixture(autouse=True)
def in_2027(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(regelhet_module, "today", lambda: date(2027, 3, 1))


@pytest.fixture
def api(database_url: str) -> Iterator[dict[Access, TestClient]]:
    url = os.environ["GRIP_REGELHET_TEST_URL"]
    app = create_app(Settings(database_url=database_url, example_instance=True, regelhet_url=url))
    with TestClient(app, base_url="https://grip.example"):
        clients = {role: TestClient(app, base_url="https://grip.example") for role in PERSON}
        for role, person in PERSON.items():
            assert clients[role].post("/api/v1/sessie", json={"persoon": person}).status_code == 201
        yield clients


def text(database_url: str, kind: str, content: str | None) -> str:
    identifier = uuid.uuid4()
    engine = create_engine(database_url)
    with Session(engine) as database, database.begin():
        database.add(TypedText(id=identifier, kind=kind, content=content or "weg"))
        if content is None:
            database.flush()
            database.execute(update(TypedText).where(TypedText.id == identifier).values(content=None))
    engine.dispose()
    return str(identifier)


def get(client: TestClient, path: str) -> Any:
    response = client.get(path)
    assert response.status_code == 200, response.text
    return response.json()


def reason_for(year: Year, claim: str, reason: str, budget_year: int = 2027) -> None:
    fields: Fields = {"reden": reason, "begrotingsjaar": budget_year}
    year.claims.record(f"reden {claim}", "7#REDEN_TEKORT", fields, claim)


def everything_without_functions(api: dict[Access, TestClient], *claims: str) -> str:
    """Every answer about the budget that someone who sees no function lines or only totals can get."""
    years = [f"/api/v1/begrotingen/{year}" for year in (2026, 2027)]
    paths = [f"{year}{part}" for year in years for part in PARTS] + [f"/api/v1/claims/{claim}" for claim in claims]
    history = [get(api[WITHOUT_FUNCTIONS], f"{year}/geschiedenis") for year in years]
    return str([history, *(get(api[access], path) for access in (TOTALS, WITHOUT_FUNCTIONS) for path in paths)])


def test_a_claim_has_its_text_and_contractor_only_for_who_may_read_them(
    regelhet: Facts, api: dict[Access, TestClient], database_url: str
) -> None:
    on_function, other = text(database_url, "claim", ON_FUNCTION), text(database_url, "claim", OTHER)
    reason = text(database_url, "reden", REASON)
    year = Year(regelhet)
    year.function_line()
    year.line("R-2", "A-2", 200)
    year.claim(on_function, 2000, "R-1", letter=True, contractor=str(MINISTRY))
    year.claim(other, 80, "R-2", contractor=str(MINISTRY))
    reason_for(year, on_function, reason)
    for role in FULL:
        claims = {row["claim"]: row for row in get(api[role], f"{BUDGET}/claims")}
        assert claims[on_function]["omschrijving"] == ON_FUNCTION
        assert claims[on_function]["opdrachtnemer_naam"] == "Ministerie van Voorbeelden"
        assert get(api[role], BUDGET)["redenen"][0]["toelichting"] == REASON
        assert get(api[role], f"/api/v1/claims/{on_function}")["omschrijving"] == ON_FUNCTION
    totals = api[TOTALS]
    claims = {row["claim"]: row for row in get(totals, f"{BUDGET}/claims")}
    assert claims[other]["omschrijving"] == OTHER
    assert claims[other]["opdrachtnemer_naam"] == "Ministerie van Voorbeelden"
    assert {"omschrijving", "opdrachtnemer_naam"}.isdisjoint(claims[on_function])
    everything = everything_without_functions(api, on_function)
    assert ON_FUNCTION not in everything
    assert REASON not in everything


def test_a_grant_has_its_text_and_a_removed_or_unknown_text_is_left_out(
    regelhet: Facts, api: dict[Access, TestClient], database_url: str
) -> None:
    removed, wrong_kind = text(database_url, "claim", None), text(database_url, "bron", "Een verzonnen bron")
    year = Year(regelhet)
    grant = text(database_url, "toekenning", "Verzonnen budget")
    year.grant(grant, 100)
    year.claim(removed, 10)
    year.claim(wrong_kind, 10)
    year.claim("C-1", 10)
    client = api[TEAM]
    names = {row["toekenning"]: row.get("omschrijving") for row in get(client, f"{BUDGET}/toekenningen")}
    assert names == {"TK-2027": None, grant: "Verzonnen budget"}
    assert not [row for row in get(client, f"{BUDGET}/claims") if "omschrijving" in row]


def for_a_function_claim(year: Year, reason: str, budget_year: int = 2027) -> None:
    year.function_line(year=budget_year)
    year.claim("C-1", 1500, "R-1", letter=True, year=budget_year)
    reason_for(year, "C-1", reason, budget_year)


def for_a_function_claim_of_another_year(year: Year, reason: str) -> None:
    for_a_function_claim(year, reason, 2026)


def for_a_function_claim_that_was_withdrawn(year: Year, reason: str) -> None:
    for_a_function_claim(year, reason)
    year.withdraw("C-1")


def for_other_amounts_of_a_function_line(year: Year, reason: str) -> None:
    year.function_line()
    year.planning.record("wijziging", "2#WIJZIGING", {"jaren": [{"jaar": 2027, "bedrag": 1}], "reden": reason}, "R-1")


@pytest.mark.parametrize(
    "use",
    [
        for_a_function_claim,
        for_a_function_claim_of_another_year,
        for_a_function_claim_that_was_withdrawn,
        for_other_amounts_of_a_function_line,
    ],
    ids=lambda use: use.__name__,
)
def test_a_reason_that_was_also_used_for_a_function_is_never_shown_to_who_sees_only_totals(
    regelhet: Facts, api: dict[Access, TestClient], database_url: str, use: Callable[[Year, str], None]
) -> None:
    shared, own = text(database_url, "reden", REASON), text(database_url, "reden", "Een andere verzonnen reden")
    year = Year(regelhet)
    for claim, reason in (("C-2", shared), ("C-3", own)):
        year.claim(claim, 1200, letter=True)
        reason_for(year, claim, reason)
    assert REASON in everything_without_functions(api, "C-2")
    use(year, shared)
    assert REASON not in everything_without_functions(api, "C-2", "C-3")
    # The class goes by the text, so another reason stays.
    shown = {row["claim"]: row.get("toelichting") for row in get(api[TOTALS], BUDGET)["redenen"]}
    assert (shown["C-2"], shown["C-3"]) == (None, "Een andere verzonnen reden")
    for role in FULL:
        shown = {row["claim"]: row.get("toelichting") for row in get(api[role], BUDGET)["redenen"]}
        assert shown["C-2"] == REASON


def content(contractor: str, line: str | None, paid_from: str | None = None) -> Fields:
    parties: Fields = {name: CLAIM[name] for name in ("aanvrager", "budgethouder")}
    return {
        **parties,
        "begrotingsjaar": 2027,
        "schatting": 4000,
        "opdrachtnemer": contractor,
        "begrotingsregel": line,
        "betaald_uit": paid_from,
    }


def taken_off_with_a_correction(year: Year, claim: str) -> None:
    year.function_line()
    year.claim(claim, 40, "R-1", contractor=str(MINISTRY))
    year.claims.change(claim, "1#CORRECTIE", content(str(MINISTRY), None))


def moved_with_a_change(year: Year, claim: str) -> None:
    year.function_line()
    year.claim(claim, 40, "R-1", contractor=str(MINISTRY))
    year.claims.change(claim, "1#WIJZIGING", content(str(MINISTRY), "R-2"))


def on_a_line_that_was_corrected(year: Year, claim: str) -> None:
    year.function_line()
    year.claim(claim, 40, "R-1", contractor=str(MINISTRY))
    fields: Fields = {"activiteit": "A-1", "functie": False, "jaren": [{"jaar": 2027, "bedrag": 100}]}
    year.planning.change("R-1", "1#CORRECTIE", fields)


def no_longer_paid_from_one_on_a_function_line(year: Year, claim: str) -> None:
    year.function_line()
    year.claim("C-1", 50, "R-1", letter=True)
    year.claim(claim, 40, paid_from="C-1", contractor=str(MINISTRY))
    year.claims.change(claim, "1#CORRECTIE", content(str(MINISTRY), None))
    year.withdraw("C-1")


def paid_from_one_that_was_taken_off(year: Year, claim: str) -> None:
    """The expense does not count, so it has no reason of its own."""
    year.function_line()
    year.claim("C-1", 50, "R-1", letter=True)
    year.claim(claim, 40, paid_from="C-1", contractor=str(MINISTRY))
    year.claims.change("C-1", "1#CORRECTIE", content("partij-1", None))


@pytest.mark.parametrize(
    "record",
    [
        taken_off_with_a_correction,
        moved_with_a_change,
        on_a_line_that_was_corrected,
        no_longer_paid_from_one_on_a_function_line,
        paid_from_one_that_was_taken_off,
    ],
    ids=lambda record: record.__name__,
)
def test_a_claim_that_was_ever_about_a_function_keeps_its_texts_to_itself(
    regelhet: Facts, api: dict[Access, TestClient], database_url: str, record: Callable[[Year, str], None]
) -> None:
    claim, reason = text(database_url, "claim", ON_FUNCTION), text(database_url, "reden", REASON)
    year = Year(regelhet)
    year.line("R-2", "A-2", 200)
    record(year, claim)
    # A reason belongs to a shortfall, and to a claim that counts.
    year.claim("C-8", 1500, letter=True)
    reason_for(year, "C-1" if record is paid_from_one_that_was_taken_off else claim, reason)
    # Names the same contractor, so the identifier alone would tell who it is.
    year.claim("C-9", 10, "R-2", contractor=str(MINISTRY))
    rows = {row["claim"]: row for row in get(api[TOTALS], f"{BUDGET}/claims")}
    assert rows["C-9"]["opdrachtnemer_naam"] == "Ministerie van Voorbeelden"
    assert {"omschrijving", "opdrachtnemer", "opdrachtnemer_naam"}.isdisjoint(rows[claim])
    # The amount goes by the line of today (GDR 0023).
    assert rows[claim]["bedrag"] == 4000
    everything = everything_without_functions(api, claim)
    assert ON_FUNCTION not in everything
    assert REASON not in everything
    for role in FULL:
        detail = get(api[role], f"/api/v1/claims/{claim}")
        assert (detail["omschrijving"], detail["opdrachtnemer"]) == (ON_FUNCTION, str(MINISTRY))
        assert get(api[role], BUDGET)["redenen"][0]["toelichting"] == REASON


def test_a_line_of_another_year_only_hides_a_text_when_it_may_be_a_function_line(
    regelhet: Facts, api: dict[Access, TestClient], database_url: str
) -> None:
    on_function, other = text(database_url, "claim", ON_FUNCTION), text(database_url, "claim", OTHER)
    unknown = text(database_url, "claim", "Verzonnen claim op een onbekende regel")
    year = Year(regelhet)
    year.function_line(year=2026)
    year.line("R-2", "A-2", 50, year=2026)
    for claim, line in ((on_function, "R-1"), (other, "R-2"), (unknown, "R-9")):
        year.claim(claim, 40, line, contractor=str(MINISTRY))
    rows = {row["claim"]: row for row in get(api[TOTALS], f"{BUDGET}/claims")}
    assert rows[other]["omschrijving"] == OTHER
    # The overview does not know the line, so what GDR 0023 leaves out stays away.
    assert {"opdrachtnemer", "opdrachtnemer_naam", "bedrag"}.isdisjoint(rows[other])
    for claim in (on_function, unknown):
        assert {"omschrijving", "opdrachtnemer", "opdrachtnemer_naam"}.isdisjoint(rows[claim])
    everything = everything_without_functions(api, on_function, other, unknown)
    assert ON_FUNCTION not in everything
    assert "onbekende regel" not in everything
    for role in FULL:
        assert all("omschrijving" in row for row in get(api[role], f"{BUDGET}/claims"))


def test_a_reason_used_for_a_function_while_someone_reads_is_not_shown(
    regelhet: Facts, api: dict[Access, TestClient], database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    shared, own = text(database_url, "reden", REASON), text(database_url, "reden", "Een andere verzonnen reden")
    year = Year(regelhet)
    for_a_function_claim(year, own)
    year.claim("C-2", 40, letter=True)
    reason_for(year, "C-2", shared)
    assert REASON in everything_without_functions(api, "C-2")
    app: Any = api[TOTALS].app
    client = app.state.regelhet
    reads: list[str] = []

    def then_recording(name: str) -> Callable[..., Any]:
        read = getattr(client, name)

        def reading(*asked: Any) -> Any:
            answer = read(*asked)
            reads.append(name)
            if len(reads) == 1:
                reason_for(year, "C-1", shared)
            return answer

        return reading

    for name in ("overview", "chronicle"):
        monkeypatch.setattr(client, name, then_recording(name))
    shown = get(api[TOTALS], BUDGET)["redenen"]
    assert sorted(reads) == ["chronicle", "overview"]
    assert "C-2" in {row["claim"] for row in shown}
    assert REASON not in str(shown)


def test_another_spelling_of_an_identifier_gets_no_text_or_name(
    regelhet: Facts, api: dict[Access, TestClient], database_url: str
) -> None:
    claim = text(database_url, "claim", ON_FUNCTION)
    year = Year(regelhet)
    year.function_line()
    year.claim(claim, 40, "R-1")
    spellings = [claim.upper(), claim.replace("-", ""), f"{{{claim}}}", f"urn:uuid:{claim}"]
    for spelling in spellings:
        year.claim(spelling, 10, contractor=f"urn:uuid:{MINISTRY}")
    for client in api.values():
        rows = {row["claim"]: row for row in get(client, f"{BUDGET}/claims")}
        for spelling in spellings:
            assert {"omschrijving", "opdrachtnemer_naam"}.isdisjoint(rows[spelling])


def test_every_field_that_grip_adds_has_a_data_class(monkeypatch: pytest.MonkeyPatch) -> None:
    assert {(table, field) for table, field, *_ in names.FIELDS} == {
        (table, field) for table, fields in ADDED.items() for field in fields
    }
    unknown = ("claims", "nieuw_veld", "claim", lambda _database, _values: {})
    monkeypatch.setattr(names, "FIELDS", (unknown, *names.FIELDS))
    others = NeverAboutAFunction(lines=frozenset(), claims=frozenset(), reasons=frozenset())
    engine = create_engine("postgresql+psycopg://")
    for role in PERSON:
        readable: dict[str, Any] = {"claims": [{"claim": "C-1"}], "redenen": [], "toekenningen": []}
        readable["planning"] = {"regels": []}
        with Session(engine) as database, pytest.raises(UnclassifiedFieldError, match=r"claims\.nieuw_veld"):
            names.add_names(database, [role], readable, others)
