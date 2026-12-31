"""The read API of the budget: amounts arrive as RegelHet gave them, and nobody can work out what is withheld."""

import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from itertools import count
from threading import Event, Semaphore
from typing import Any, get_args

import httpx2
import pytest
from everyone import FULL, PERSON, TEAM, TOTALS, WITHOUT_FUNCTIONS
from fastapi.testclient import TestClient
from pydantic import BaseModel, ValidationError
from regelhet_client import CLAIM, DAYS, FUNCTION_HELD, GRANTER, INSTANCE, MANDATE, Fields, Records
from regelhet_client import RegelHet as Facts
from scratch_database import scratch_database
from test_access_overview import SECRETS, Year, the_only_claim, whether_the_only_claim_is_above_the_budget
from test_regelhet_client import CHRONICLE, OVERVIEW_PATH, InventedRegelHet, overview_answer

from grip import budgets
from grip.access import Access, DataClass
from grip.access.overview import OVERVIEW, Part, Situation, readable_overview
from grip.access.texts import ADDED, NeverAboutAFunction
from grip.app import create_app
from grip.example_instance.setup import ADMINISTRATOR
from grip.history import Details
from grip.regelhet import client as regelhet_module
from grip.regelhet.client import RegelHet
from grip.settings import Settings

BUDGET = "/api/v1/begrotingen/2027"
PARTS = ["", "/claims", "/planning", "/toekenningen", "/prognose"]


@pytest.fixture(scope="module")
def database_url() -> Iterator[str]:
    with scratch_database() as url:
        yield url


@pytest.fixture(autouse=True)
def in_2027(monkeypatch: pytest.MonkeyPatch) -> None:
    """The day of the facts in these tests."""
    monkeypatch.setattr(regelhet_module, "today", lambda: date(2027, 3, 1))


@pytest.fixture
def api(database_url: str) -> Iterator[dict[Access, TestClient]]:
    """The API on the test RegelHet, with a client per role."""
    url = os.environ["GRIP_REGELHET_TEST_URL"]
    app = create_app(Settings(database_url=database_url, example_instance=True, regelhet_url=url))
    with TestClient(app, base_url="https://grip.example"):
        clients = {role: TestClient(app, base_url="https://grip.example") for role in PERSON}
        for role, person in PERSON.items():
            assert clients[role].post("/api/v1/sessie", json={"persoon": person}).status_code == 201
        yield clients


def get(client: TestClient, path: str) -> Any:
    response = client.get(path)
    assert response.status_code == 200, response.text
    return response.json()


def read_all(client: TestClient) -> dict[str, Any]:
    return {part: get(client, f"{BUDGET}{part}") for part in PARTS}


def read_each_claim(client: TestClient) -> dict[str, Any]:
    """Every claim on the budget of 2027 and of 2026 by itself."""
    rows = [row for year in (2026, 2027) for row in get(client, f"/api/v1/begrotingen/{year}/claims")]
    return {row["claim"]: get(client, f"/api/v1/claims/{row['claim']}") for row in rows}


def expected(seen: dict[str, Any]) -> dict[str, Any]:
    """What the routes make of an overview that this reader may read."""
    planning = ("functieregels_totaal", "functieregels_afgeschermd")
    return {
        "": {name: seen[name] for name in seen if name in budgets.Budget.model_fields},
        "/claims": seen["claims"],
        "/planning": {**seen["planning"], **{name: seen[name] for name in planning}},
        "/toekenningen": seen["toekenningen"],
        "/prognose": seen["prognose"],
    }


def scrambled(value: Any, numbers: Iterator[int], name: str = "") -> Any:
    """The same overview with other amounts, so that no total is the sum of anything."""
    if isinstance(value, dict):
        return {key: scrambled(entry, numbers, key) for key, entry in value.items()}
    if isinstance(value, list):
        return [scrambled(entry, numbers, name) for entry in value]
    if isinstance(value, bool) or not isinstance(value, int) or name == "begrotingsjaar":
        return value
    return next(numbers)


# The large ones do not fit in a floating point number.
@pytest.mark.parametrize("numbers", [count(1, 7), count(2**53 + 1, 2), count(-1, -7)], ids=["small", "large", "below"])
def test_every_amount_of_an_answer_is_the_one_of_regelhet(
    regelhet: Facts, api: dict[Access, TestClient], numbers: Iterator[int]
) -> None:
    year = Year(regelhet)
    year.function_line()
    year.function_line("R-2", "A-2", 200)
    year.line("R-3", "A-2", 50)
    year.function_line("R-4", "A-2", 90, year=2026)
    year.claim("C-1", 1090, "R-1", letter=True)
    year.claim("C-2", 80, "R-3", letter=True)
    year.claim("C-3", 20)
    year.claim("C-4", 40, "R-4", year=2026)
    year.reason("C-1")
    year.periods("C-2", 80)
    year.periods("C-4", 40)
    given = scrambled(year.overview(), numbers)
    invented = InventedRegelHet()
    invented.answers[OVERVIEW_PATH] = overview_answer(given)
    app: Any = api[TEAM].app
    facts = app.state.regelhet.chronicle()
    invented.answers[CHRONICLE] = lambda: httpx2.Response(200, json={"grammen": facts})
    app.state.regelhet = RegelHet("https://regelhet.invalid", INSTANCE, GRANTER, invented)
    for role, client in api.items():
        # Equal as JSON, so no amount is rounded or turned into another type.
        assert read_all(client) == expected(readable_overview([role], given))


@pytest.mark.parametrize("record", SECRETS, ids=lambda record: record.__name__)
def test_no_route_tells_who_sees_only_totals_what_a_function_costs(
    regelhet: Facts, api: dict[Access, TestClient], record: Any
) -> None:
    answers = []
    for secret in (0, 20):
        record(Year(regelhet), secret)
        totals, team = api[TOTALS], api[TEAM]
        refused = totals.get(f"{BUDGET}/geschiedenis")
        assert refused.status_code == 403
        answers.append(((read_all(totals), read_each_claim(totals), refused.json()), read_all(team)))
    (one, everything), (other, other_everything) = answers
    assert everything != other_everything
    assert one == other


class Asked(Year):
    """A year in which every claim is a request, but for what an expense is paid from."""

    def __init__(self, regelhet: Facts, assignments: set[str]) -> None:
        super().__init__(regelhet)
        self.assignments = assignments
        register = Records(regelhet, "mandaatregister")
        register.record("mandaat", "1#MANDAAT", MANDATE | {"maximum": None})
        register.record("functie", "2#FUNCTIEVERVULLING", FUNCTION_HELD)

    def claim(
        self,
        name: str,
        amount: int,
        line: str | None = None,
        *,
        letter: bool = False,
        paid_from: str | None = None,
        year: int = 2027,
        contractor: str | None = None,
    ) -> None:
        if name in self.assignments:
            super().claim(name, amount, line, letter=letter, paid_from=paid_from, year=year, contractor=contractor)
            return
        fields = CLAIM | {"claim": name, "soort": "uitgave", "begrotingsjaar": year, "schatting": amount * 100}
        self.claims.record(name, "1#CLAIM", fields | {"begrotingsregel": line, "betaald_uit": paid_from})
        self.claims.record(f"aanvraag {name}", "24#AANVRAAG", {"toelichting": "T-1", "ten_gunste_van": None}, name)
        if letter:
            # Nothing is claimed while a request waits.
            decision: Fields = {"mandaat": "M-0", "vastgelegd_door": "persoon-2", "bedrag": amount * 100}
            self.claims.record(f"toewijzing {name}", "25#TOEWIJZING", {"beslisser": "persoon-2"}, name)
            self.claims.record(f"goedkeuring {name}", "26#GOEDKEURING", decision | {"reden": "R-0"}, name)
            self.claims.record(f"brief {name}", "5#GRONDSLAG", {"bedrag": amount * 100} | DAYS[5], name)


@pytest.mark.parametrize("record", SECRETS, ids=lambda record: record.__name__)
def test_no_request_tells_who_sees_only_totals_what_a_function_costs(
    regelhet: Facts, api: dict[Access, TestClient], record: Any
) -> None:
    assignments = {"C-1"} if "paid_from" in record.__name__ else set()
    answers = []
    for secret in (0, 20):
        year = Asked(regelhet, assignments)
        record(year, secret)
        of_totals, of_team = (get(api[one], "/api/v1/aanvragen") for one in (TOTALS, TEAM))
        assert {row["claim"] for row in of_totals} == year.claims.facts.keys() & {"C-1", "C-2", "C-3"} - assignments
        assert all("bedrag" in row for row in of_team)
        answers.append((read_all(api[TOTALS]), of_totals))
    if record is whether_the_only_claim_is_above_the_budget:
        # The reason of an approval is that of a shortfall only when there is one. Everyone reads that there is one.
        reasons = [everything[""].pop("redenen") for everything, _ in answers]
        assert reasons == [[], [{"claim": "C-1", "reden": "R-0"}]]
    assert answers[0] == answers[1]


def test_a_claim_by_itself_is_its_row_with_what_belongs_to_it(regelhet: Facts, api: dict[Access, TestClient]) -> None:
    year = Year(regelhet)
    year.function_line()
    year.claim("C-1", 1090, "R-1", letter=True)
    year.claim("C-2", 80, letter=True)
    year.reason("C-1")
    year.periods("C-2", 80)
    for role, client in api.items():
        seen = readable_overview([role], year.overview())
        for row, payment in ((seen["claims"][0], None), (seen["claims"][1], seen["prognose"]["claims_met_periode"][0])):
            claim = row["claim"]
            own = {"begrotingsjaar": 2027, "redenen": [entry for entry in seen["redenen"] if entry["claim"] == claim]}
            own |= {"betaling": payment} if payment else {}
            assert get(client, f"/api/v1/claims/{claim}") == {**row, **own}


def test_a_claim_that_moved_is_found_in_its_year(regelhet: Facts, api: dict[Access, TestClient]) -> None:
    year = Year(regelhet)
    year.claim("C-1", 40)
    fields = CLAIM | {"begrotingsjaar": 2026, "schatting": 4000}
    year.claims.change("C-1", "1#CORRECTIE", fields)
    assert get(api[TEAM], "/api/v1/claims/C-1")["begrotingsjaar"] == 2026
    # Both years keep the whole story.
    for number in (2026, 2027):
        entries = get(api[TEAM], f"/api/v1/begrotingen/{number}/geschiedenis")
        assert [entry["handeling"] for entry in entries] == ["vastlegging", "correctie"]


def test_an_unknown_or_withdrawn_claim_does_not_exist(regelhet: Facts, api: dict[Access, TestClient]) -> None:
    year = Year(regelhet)
    year.claim("C-1", 40)
    year.withdraw("C-1")
    for claim in ("C-1", "C-9"):
        response = api[TEAM].get(f"/api/v1/claims/{claim}")
        assert (response.status_code, response.json()["detail"]) == (404, "Deze opdracht of uitgave bestaat niet.")


def test_the_history_holds_every_kind_of_fact_of_the_year(regelhet: Facts, api: dict[Access, TestClient]) -> None:
    year = Year(regelhet)
    year.function_line()
    year.change("R-1", 150)
    year.line("R-2", "A-1", 50)
    year.planning.change("R-2", "3#INTREKKING", {})
    year.line("R-3", "A-1", 50, year=2026)
    year.claim("C-1", 1090, "R-1", letter=True)
    year.claims.record("toezegging", "2#GRONDSLAG", {"bedrag": 700} | DAYS[2], "C-1")
    year.claims.record("offerte", "3#GRONDSLAG", {"bedrag": 700}, "C-1")
    year.claims.record("aanvaard", "4#GRONDSLAG", {"bedrag": 700} | DAYS[4], "C-1")
    addendum: Fields = {"addendum": "AD-1", "verschil": 10, "dag_van_vastlegging": "2027-02-20"}
    year.claims.record("addendum", "6#ADDENDUM", addendum, "brief C-1")
    year.reason("C-1")
    year.periods("C-1", 80)
    year.claim("C-2", 40, paid_from="C-1")
    year.raise_estimate("C-2", 45, None, "C-1")
    year.withdraw("C-2")
    for role in FULL:
        entries = get(api[role], f"{BUDGET}/geschiedenis")
        assert [(entry["handeling"], entry["onderdeel"]) for entry in entries] == [
            ("vastlegging", "begrotingsregel"),
            ("wijziging", "bedragen"),
            ("vastlegging", "begrotingsregel"),
            ("intrekking", "begrotingsregel"),
            ("vastlegging", "claim"),
            ("vastlegging", "opdrachtbrief"),
            ("vastlegging", "toezegging"),
            ("vastlegging", "uitgebrachte_offerte"),
            ("vastlegging", "aanvaarde_offerte"),
            ("vastlegging", "addendum"),
            ("vastlegging", "reden_tekort"),
            ("vastlegging", "betaalperioden"),
            ("vastlegging", "claim"),
            ("wijziging", "claim"),
            ("intrekking", "claim"),
        ]
        change, claim = entries[1], entries[4]
        assert change["begrotingsregel"] == "R-1"
        assert change["verwijst_naar"] == entries[0]["id"]
        assert change["gegevens"] == {"jaren": [{"jaar": 2027, "bedrag": 15000}], "reden": "RE-1"}
        assert claim["claim"] == "C-1"
        assert (claim["dag"], claim["gegevens"]["schatting"]) == ("2027-03-01", 109000)
        assert {entry["claim"] for entry in entries[4:12]} == {"C-1"}


def test_a_request_is_in_the_budget_and_in_the_history(regelhet: Facts, api: dict[Access, TestClient]) -> None:
    year = Year(regelhet)
    register = Records(regelhet, "mandaatregister")
    register.record("mandaat", "1#MANDAAT", MANDATE)
    register.record("functie", "2#FUNCTIEVERVULLING", FUNCTION_HELD)
    decider: Fields = {"vastgelegd_door": "persoon-2", "mandaat": "M-0"}
    nobody_yet: Fields = {"opdrachtnemer": None, "budgethouder": None}
    decisions: dict[str, tuple[str, Fields]] = {
        "C-1": ("26#GOEDKEURING", {"bedrag": 10000, "reden": None}),
        "C-2": ("27#AFWIJZING", {"reden": "RE-2"}),
    }
    for claim, (fact, fields) in decisions.items():
        who = "persoon-4" if claim == "C-1" else None
        year.claims.record(claim, "1#CLAIM", CLAIM | nobody_yet | {"claim": claim, "soort": "uitgave"})
        year.claims.record("aanvraag", "24#AANVRAAG", {"toelichting": "T-1", "ten_gunste_van": who}, claim)
        year.claims.record("toewijzing", "25#TOEWIJZING", {"beslisser": "persoon-2"}, claim)
        year.claims.record("besluit", fact, decider | fields, claim)
    entries: list[dict[str, Any]] = []
    for role in FULL:
        [row] = get(api[role], f"{BUDGET}/claims")
        assert (row["claim"], row["grondslag"], row["geclaimd"]) == ("C-1", "goedkeuring", 10000)
        # Unknown is something else than withheld.
        assert (row["opdrachtnemer"], row["budgethouder"], "opdrachtnemer_naam" in row) == (None, None, False)
        entries = get(api[role], f"{BUDGET}/geschiedenis")
        assert [(entry["claim"], entry["onderdeel"]) for entry in entries] == [
            *(("C-1", part) for part in ("claim", "aanvraag", "toewijzing", "goedkeuring")),
            *(("C-2", part) for part in ("claim", "aanvraag", "toewijzing", "afwijzing")),
        ]
        assert {entry["handeling"] for entry in entries} == {"vastlegging"}
        request, assignment, approval, other, rejection = (entries[number]["gegevens"] for number in (1, 2, 3, 5, 7))
        assert request == {"toelichting_bij_aanvraag": "T-1", "ten_gunste_van": "persoon-4"}
        assert other == {"toelichting_bij_aanvraag": "T-1", "ten_gunste_van": None}
        assert assignment == {"beslisser": "persoon-2"}
        assert approval == {"mandaat": "M-0", "bedrag": 10000, "reden": None}
        assert rejection == {"mandaat": "M-0", "reden": "RE-2"}
    # Who an expense is for is about a person. That there is nobody is left out too, because it says the same.
    without = get(api[WITHOUT_FUNCTIONS], f"{BUDGET}/geschiedenis")
    for entry in entries:
        entry["gegevens"].pop("ten_gunste_van", None)
    assert without == entries


def test_the_history_without_function_lines_holds_nothing_that_was_ever_about_one(
    regelhet: Facts, api: dict[Access, TestClient]
) -> None:
    year = Year(regelhet)
    year.function_line()
    year.change("R-1", 150)
    year.line("R-2", "A-1", 50)
    year.claim("C-1", 90, "R-1", letter=True)
    year.claim("C-2", 40, "R-2", letter=True)
    year.periods("C-2", 40)
    year.claim("C-3", 20, paid_from="C-1")
    # On another line by now, and once it was about the function.
    year.claim("C-4", 30, "R-1")
    year.raise_estimate("C-4", 35, "R-2", None)
    year.withdraw("C-4")
    everything = get(api[TEAM], f"{BUDGET}/geschiedenis")
    seen = get(api[WITHOUT_FUNCTIONS], f"{BUDGET}/geschiedenis")
    assert {entry.get("claim") or entry["begrotingsregel"] for entry in seen} == {"C-2", "R-2"}
    assert seen == [entry for entry in everything if "C-2" in entry.values() or "R-2" in entry.values()]


def test_someone_without_a_session_reads_no_budget(api: dict[Access, TestClient]) -> None:
    client = api[TEAM]
    client.cookies.clear()
    for part in PARTS:
        assert client.get(f"{BUDGET}{part}").status_code == 401


def test_a_year_that_is_not_a_year_is_refused(api: dict[Access, TestClient]) -> None:
    for year in ("99", "tweeduizend", "3000"):
        assert api[TEAM].get(f"/api/v1/begrotingen/{year}").status_code == 400


@pytest.mark.parametrize("year", ["2027.0", "+2027", "2_027", "%202027", "2027%20", "02027", "2027%0A"])
def test_a_year_has_one_address(api: dict[Access, TestClient], year: str) -> None:
    assert api[TEAM].get(f"/api/v1/begrotingen/{year}").status_code == 400


def test_a_field_that_nobody_classified_gives_no_answer(regelhet: Facts, api: dict[Access, TestClient]) -> None:
    year = Year(regelhet)
    the_only_claim(year, 0)
    given = year.overview()
    given["claims"][0]["nieuw_veld"] = 12345
    invented = InventedRegelHet()
    invented.answers[OVERVIEW_PATH] = overview_answer(given)
    app: Any = api[TEAM].app
    app.state.regelhet = RegelHet("https://regelhet.invalid", INSTANCE, GRANTER, invented)
    client = TestClient(app, base_url="https://grip.example", raise_server_exceptions=False, cookies=api[TEAM].cookies)
    response = client.get(BUDGET)
    assert (response.status_code, response.headers["content-type"]) == (500, "application/problem+json")
    assert "nieuw_veld" not in response.text


def test_without_regelhet_the_budget_is_unavailable(api: dict[Access, TestClient]) -> None:
    app: Any = api[TEAM].app
    app.state.regelhet = RegelHet("http://127.0.0.1:1", INSTANCE, GRANTER)
    response = api[TEAM].get(BUDGET)
    assert (response.status_code, response.headers["content-type"]) == (503, "application/problem+json")


def test_a_regelhet_that_computes_for_others_holds_up_nothing_but_the_budget(
    api: dict[Access, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    computing, go_on, invented = Event(), Event(), InventedRegelHet()

    def answer() -> httpx2.Response:
        computing.set()
        assert go_on.wait(30)
        return httpx2.Response(500)

    invented.answers[OVERVIEW_PATH] = answer
    app: Any = api[TEAM].app
    app.state.regelhet = RegelHet("https://regelhet.invalid", INSTANCE, GRANTER, invented)
    places, taken = app.state.regelhet._room_to_ask, Semaphore(0)
    acquire = places.acquire

    def acquire_and_count(**how: Any) -> bool:
        got = acquire(**how)
        if got:
            taken.release()
        return got

    monkeypatch.setattr(places, "acquire", acquire_and_count)
    preview = {"begrotingsjaar": 2027, "soort": "uitgave", "schatting": 100, "betaald_uit": None}
    with ThreadPoolExecutor(regelhet_module.QUESTIONS_AT_ONCE) as pool:
        waiting = [pool.submit(api[TEAM].get, BUDGET) for _ in range(regelhet_module.QUESTIONS_AT_ONCE)]
        assert computing.wait(5)
        # A request holds a connection before it has its place, so the connections do not tell who waits.
        for _ in range(regelhet_module.QUESTIONS_AT_ONCE):
            assert taken.acquire(timeout=5), "not every question waits"
        # Every place is taken and each holds a connection, and the rest of Grip still answers.
        assert app.state.engine.pool.checkedout() == regelhet_module.QUESTIONS_AT_ONCE
        assert api[TEAM].get("/api/v1/ik").status_code == 200
        refused = api[ADMINISTRATOR].get(BUDGET)
        assert (refused.status_code, refused.headers["content-type"]) == (503, "application/problem+json")
        assert refused.json()["detail"] == "Grip is druk met rekenen. Probeer het straks opnieuw."
        asked = api[ADMINISTRATOR].post("/api/v1/claims/voorvertoning", json=preview)
        assert (asked.status_code, asked.json()["detail"]) == (503, refused.json()["detail"])
        go_on.set()
        assert {request.result(30).status_code for request in waiting} == {503}


def lowest(field: Any) -> DataClass:
    """The data class of a field in a year where no amount shows what one function costs."""
    if isinstance(field, DataClass):
        return field
    nothing = Situation(single_function_line=False, function_claims=frozenset(), function_amounts=frozenset())
    found: DataClass = field(nothing, {"claim": "C-1"})
    return found


def lowest_added(field: Any) -> DataClass:
    """The data class of a field that Grip adds, when nothing was ever about a function."""
    if isinstance(field, DataClass):
        return field
    others = NeverAboutAFunction(lines=frozenset({"R-1"}), claims=frozenset({"C-1"}), reasons=frozenset({"RE-1"}))
    found: DataClass = field(others, {"begrotingsregel": "R-1", "claim": "C-1", "reden": "RE-1"})
    return found


def declared(model: type[BaseModel], name: str) -> DataClass:
    [data_class] = [entry for entry in model.model_fields[name].metadata if isinstance(entry, DataClass)]
    return data_class


def inner(annotation: Any) -> type[BaseModel] | None:
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return annotation
    return next((found for found in map(inner, get_args(annotation)) if found), None)


def compare(model: type[BaseModel], part: Part, table: str = "") -> None:
    added = ADDED.get(table, {})
    for name, data_class in added.items():
        assert declared(model, name) == lowest_added(data_class), f"{model.__name__}.{name}"
    for name in model.model_fields.keys() - added.keys():
        field = part.fields[name]
        if isinstance(field, Part):
            below = inner(model.model_fields[name].annotation)
            assert below is not None
            assert set(below.model_fields) == field.fields.keys() | ADDED.get(name, {}).keys(), name
            compare(below, field, name)
        else:
            assert declared(model, name) == lowest(field), f"{model.__name__}.{name}"


def test_the_answers_give_every_field_of_the_overview_its_own_data_class() -> None:
    planning = OVERVIEW.fields["planning"]
    forecast = OVERVIEW.fields["prognose"]
    assert isinstance(planning, Part) and isinstance(forecast, Part)
    totals = {name: OVERVIEW.fields[name] for name in ("functieregels_totaal", "functieregels_afgeschermd")}
    routes: dict[type[BaseModel], Part] = {
        budgets.Budget: OVERVIEW,
        budgets.Planning: Part({**planning.fields, **totals}),
        budgets.Forecast: forecast,
    }
    tables: dict[str, type[BaseModel]] = {"claims": budgets.Claim, "toekenningen": budgets.Grant}
    for model, part in routes.items():
        compare(model, part)
    for name, row in tables.items():
        table = OVERVIEW.fields[name]
        assert isinstance(table, Part)
        assert set(row.model_fields) == table.fields.keys() | ADDED[name].keys()
        compare(row, table, name)
    assert set(budgets.Planning.model_fields) == {*planning.fields, *totals}
    assert set(budgets.Forecast.model_fields) == set(forecast.fields)
    served = {*budgets.Budget.model_fields, *tables, *totals, "planning", "prognose"}
    assert served == set(OVERVIEW.fields)
    # The reasons are a table of the budget itself, and the lines one of the planning.
    assert ADDED.keys() == {*tables, "redenen", "regels", "geschiedenis"}
    for name, data_class in ADDED["geschiedenis"].items():
        assert declared(Details, name) == lowest_added(data_class), name


def test_an_error_about_an_amount_does_not_repeat_it() -> None:
    with pytest.raises(ValidationError) as raised:
        budgets.Budget.model_validate({"budget": "1234567", "redenen": []})
    assert "1234567" not in str(raised.value)
