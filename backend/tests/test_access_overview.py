"""What a reader sees of the overview, with the answers of the real RegelHet.

Someone who sees only totals must not learn what one function costs. So each secret has two years that differ
in nothing but that secret. When both give this reader the same answer, no sum or difference can show it.
"""

import copy
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from regelhet_client import CLAIM, DAYS, GRANT, Fields, Records, RegelHet, accepted

from grip.access import Role
from grip.access.overview import OVERVIEW, Part, UnclassifiedFieldError, readable_overview

FULL = [Role.ADMINISTRATOR, Role.TEAM, Role.READER]


class Year:
    """The facts of an invented 2027, with amounts in euros."""

    def __init__(self, regelhet: RegelHet) -> None:
        accepted(regelhet.call("POST", "/api/backoffice/testomgeving/leegmaken", regelhet.administrator))
        accepted(regelhet.call("PUT", "/api/backoffice/klok", regelhet.administrator, {"datum": "2027-03-01"}))
        self.regelhet = regelhet
        self.planning = Records(regelhet, "planning_budget")
        self.claims = Records(regelhet, "claim_op_budget")
        for year in (2026, 2027):
            amounts = [{"jaar": year, "bedrag": 100000, "indicatief": False}]
            regelhet.record("toekenning_budget#1#TOEKENNING", GRANT | {"toekenning": f"TK-{year}", "jaren": amounts})

    def grant(self, name: str, amount: int) -> None:
        amounts = [{"jaar": 2027, "bedrag": amount * 100, "indicatief": False}]
        self.regelhet.record("toekenning_budget#1#TOEKENNING", GRANT | {"toekenning": name, "jaren": amounts})

    def line(self, name: str, activity: str, amount: int, *, function: bool = False, year: int = 2027) -> None:
        fields: Fields = {"begrotingsregel": name, "activiteit": activity, "functie": function}
        amounts = [{"jaar": year, "bedrag": amount * 100}]
        self.planning.record(name, "1#BEGROTINGSREGEL", fields | {"jaren": amounts})

    def function_line(self, name: str = "R-1", activity: str = "A-1", amount: int = 100, *, year: int = 2027) -> None:
        self.line(name, activity, amount, function=True, year=year)

    def change(self, line: str, amount: int) -> None:
        fields: Fields = {"jaren": [{"jaar": 2027, "bedrag": amount * 100}], "reden": "RE-1"}
        self.planning.record(f"wijziging {line}", "2#WIJZIGING", fields, line)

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
        fields = CLAIM | {"claim": name, "soort": "uitgave" if paid_from else "opdracht", "begrotingsjaar": year}
        fields |= {"schatting": amount * 100, "begrotingsregel": line, "betaald_uit": paid_from}
        fields |= {"opdrachtnemer": contractor} if contractor else {}
        self.claims.record(name, "1#CLAIM", fields)
        if letter:
            self.claims.record(f"brief {name}", "5#GRONDSLAG", {"bedrag": amount * 100} | DAYS[5], name)

    def raise_estimate(self, name: str, amount: int, line: str | None, paid_from: str | None) -> None:
        fields = CLAIM | {"schatting": amount * 100, "begrotingsregel": line, "betaald_uit": paid_from}
        self.claims.change(name, "1#WIJZIGING", fields)

    def withdraw(self, claim: str) -> None:
        self.claims.change(claim, "8#INTREKKING", {})

    def periods(self, claim: str, amount: int) -> None:
        part = {"begin": "2027-04-01", "eind": "2027-04-30", "bedrag": amount * 100}
        self.claims.record(f"perioden {claim}", "21#BETAALPERIODEN", {"perioden": [part]}, claim)

    def reason(self, claim: str) -> None:
        self.claims.record(f"reden {claim}", "7#REDEN_TEKORT", {"reden": "RE-1", "begrotingsjaar": 2027}, claim)

    def overview(self) -> dict[str, Any]:
        self.regelhet.ask(2027)
        assert self.regelhet.answer
        assert self.regelhet.response is not None
        overview: dict[str, Any] = self.regelhet.response.json()["systeem"]["overzicht"]
        return overview


def the_only_function_line(year: Year, secret: int) -> None:
    year.function_line(amount=100 + secret)
    year.line("R-2", "A-1", 50)


def one_of_two_function_lines(year: Year, secret: int) -> None:
    year.function_line(amount=100 + secret)
    year.function_line("R-2", "A-2", 200 - secret)
    year.line("R-3", "A-2", 50)


def what_was_submitted_for_a_function_line(year: Year, secret: int) -> None:
    year.function_line(amount=100 + secret)
    year.function_line("R-2", "A-2", 200)
    year.change("R-1", 150)


def a_claim_on_a_function_line(year: Year, secret: int) -> None:
    year.function_line()
    year.line("R-2", "A-1", 100)
    year.claim("C-1", 90 + secret, "R-1", letter=True)
    year.claim("C-2", 80 - secret, "R-2", letter=True)
    year.claim("C-3", 20)


def a_claim_on_a_function_line_beside_one_without_a_line(year: Year, secret: int) -> None:
    year.function_line()
    year.claim("C-1", 90 + secret, "R-1", letter=True)
    year.claim("C-2", 80 - secret, letter=True)


def the_only_claim(year: Year, secret: int) -> None:
    year.function_line()
    year.claim("C-1", 90 + secret, "R-1", letter=True)


def whether_the_only_claim_is_above_the_budget(year: Year, secret: int) -> None:
    year.function_line()
    year.claim("C-1", 990 + secret, "R-1", letter=True)


def two_claims_on_the_same_function_line(year: Year, secret: int) -> None:
    year.function_line()
    year.claim("C-1", 90 + secret, "R-1", letter=True)
    year.claim("C-2", 10, "R-1", letter=True)


def the_only_one_that_is_claimed(year: Year, secret: int) -> None:
    year.function_line()
    year.claim("C-1", 90 + secret, "R-1", letter=True)
    year.claim("C-2", 80 - secret)


def the_only_one_that_is_expected(year: Year, secret: int) -> None:
    year.function_line()
    year.claim("C-1", 90 + secret, "R-1")
    year.claim("C-2", 80 - secret, letter=True)


def a_claim_on_a_line_of_another_year(year: Year, secret: int) -> None:
    year.function_line(year=2026)
    year.claim("C-1", 90 + secret, "R-1", letter=True)
    year.claim("C-2", 80 - secret, letter=True)


def a_payment_on_the_budget_of_another_year(year: Year, secret: int) -> None:
    year.function_line(year=2026)
    year.claim("C-1", 90 + secret, "R-1", year=2026)
    year.periods("C-1", 90 + secret)


def when_a_claim_on_a_function_line_is_paid(year: Year, secret: int) -> None:
    year.function_line()
    year.claim("C-1", 90 + secret, "R-1", letter=True)
    year.claim("C-2", 80 - secret, letter=True)
    year.periods("C-1", 60 + secret)
    year.periods("C-2", 95 - secret)


def the_shortfall_when_a_claim_was_recorded(year: Year, secret: int) -> None:
    year.function_line()
    year.claim("C-1", 1100 + secret, "R-1", letter=True)
    year.reason("C-1")
    year.claim("C-2", 80 - secret, letter=True)


def an_expense_above_the_assignment_it_is_paid_from(year: Year, secret: int) -> None:
    year.function_line()
    year.claim("C-1", 50 + secret, "R-1", letter=True)
    year.claim("C-2", 100, paid_from="C-1")
    year.claim("C-3", 80 - secret, letter=True)


def an_expense_paid_from_a_claim_on_a_function_line(year: Year, secret: int) -> None:
    year.function_line()
    year.claim("C-1", 500, "R-1", letter=True)
    year.claim("C-2", 100 + secret, paid_from="C-1")


def an_expense_paid_from_a_withdrawn_claim_on_a_function_line(year: Year, secret: int) -> None:
    an_expense_paid_from_a_claim_on_a_function_line(year, secret)
    year.withdraw("C-1")


SECRETS: list[Callable[[Year, int], None]] = [
    the_only_function_line,
    one_of_two_function_lines,
    what_was_submitted_for_a_function_line,
    a_claim_on_a_function_line,
    a_claim_on_a_function_line_beside_one_without_a_line,
    the_only_claim,
    whether_the_only_claim_is_above_the_budget,
    two_claims_on_the_same_function_line,
    the_only_one_that_is_claimed,
    the_only_one_that_is_expected,
    a_claim_on_a_line_of_another_year,
    a_payment_on_the_budget_of_another_year,
    when_a_claim_on_a_function_line_is_paid,
    the_shortfall_when_a_claim_was_recorded,
    an_expense_above_the_assignment_it_is_paid_from,
    an_expense_paid_from_a_claim_on_a_function_line,
    an_expense_paid_from_a_withdrawn_claim_on_a_function_line,
]


@pytest.mark.parametrize("record", SECRETS, ids=lambda record: record.__name__)
def test_who_sees_only_totals_cannot_tell_what_a_function_costs(
    regelhet: RegelHet, record: Callable[[Year, int], None]
) -> None:
    overviews = []
    for secret in (0, 20):
        year = Year(regelhet)
        record(year, secret)
        overviews.append(year.overview())
    one, other = overviews
    assert one != other
    assert readable_overview(Role.TEAM_TOTALS, one) == readable_overview(Role.TEAM_TOTALS, other)
    for role in FULL:
        assert readable_overview(role, one) == one
    assert "budget" not in readable_overview(None, one)


@pytest.fixture
def full_year(regelhet: RegelHet) -> dict[str, Any]:
    """A year in which every table has a row."""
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
    return year.overview()


def test_what_who_sees_only_totals_does_see(full_year: dict[str, Any]) -> None:
    seen = readable_overview(Role.TEAM_TOTALS, full_year)
    totals = {name: value for name, value in seen.items() if not isinstance(value, dict | list)}
    assert totals == {
        "budget": 100000,
        "structureel_budget": 100000,
        "incidenteel_budget": 0,
        "indicatief_budget": 0,
        "vervalt_na_dit_jaar": 0,
        "functieregels_afgeschermd": False,
    }
    assert seen["toekenningen"] == full_year["toekenningen"]
    assert seen["functieregels_totaal"] == [{"activiteiten": ["A-1", "A-2"], "bedrag": 30000}]
    assert seen["redenen"] == [{"claim": "C-1", "reden": "RE-1"}]
    on_function_line, other, _ = sorted(seen["claims"], key=lambda row: str(row["claim"]))
    amounts = {"bedrag", "geclaimd", "voorzien", "uitgaven_boven_opdracht"}
    everything = full_year["claims"][0].keys()
    assert other.keys() == everything - amounts
    assert on_function_line.keys() == everything - amounts - {"opdrachtnemer", "begrotingsregel"}
    line = {"begrotingsregel": "R-3", "activiteit": "A-2", "functie": False, "reden": None, "huidig": 5000}
    assert seen["planning"] == {
        "gepland": 35000,
        "verschil_met_budget": 65000,
        "regels": [line],
        "activiteiten": [{"activiteit": "A-1"}, {"activiteit": "A-2"}],
    }
    april = {"begin": "2027-04-01", "eind": "2027-04-30"}
    assert seen["prognose"] == {
        "claims_met_periode": [{"claim": "C-2", "perioden": [april]}],
        "claims_zonder_periode": [{"claim": "C-1"}, {"claim": "C-3"}],
        "claims_op_ander_budget": [{"claim": "C-4", "begrotingsjaar": 2026, "perioden": [april]}],
    }


def amounts(answer: Any, path: str = "") -> dict[str, int]:
    """Every amount in an answer, by its path. A row goes by what identifies it, because rows come and go."""
    if isinstance(answer, dict):
        name = next((str(answer[key]) for key in ("claim", "begrotingsregel", "toekenning") if answer.get(key)), "")
        fields = [amounts(value, f"{path}/{name}.{field}") for field, value in answer.items()]
        return {key: value for field in fields for key, value in field.items()}
    if isinstance(answer, list):
        return {key: value for entry in answer for key, value in amounts(entry, path).items()}
    return {path: answer} if isinstance(answer, int) and not isinstance(answer, bool) else {}


@pytest.mark.parametrize(
    ("line", "paid_from"),
    [("R-1", None), ("R-9", None), (None, "C-9"), (None, "C-8")],
    ids=["on a function line", "on an unknown line", "paid from one on a function line", "paid from a withdrawn one"],
)
def test_looking_again_after_a_claim_on_a_function_line_shows_no_difference(
    regelhet: RegelHet, line: str | None, paid_from: str | None
) -> None:
    year = Year(regelhet)
    year.function_line()
    year.line("R-2", "A-1", 50)
    year.claim("C-2", 40, "R-2", letter=True)
    year.claim("C-3", 30)
    year.periods("C-2", 40)
    looks = [year.overview()]
    if paid_from:
        year.claim(paid_from, 60, "R-1", letter=True)
        looks.append(year.overview())
    year.claim("C-1", 93, line, paid_from=paid_from)
    looks.append(year.overview())
    year.periods("C-1", 95)
    looks.append(year.overview())
    if paid_from == "C-8":
        year.withdraw("C-8")
        looks.append(year.overview())
    year.withdraw("C-1")
    looks.append(year.overview())
    if line:
        year.claim("C-4", 70, line)
        looks.append(year.overview())
        year.raise_estimate("C-4", 75, line, None)
        looks.append(year.overview())

    def differences(role: Role) -> set[str]:
        seen = [amounts(readable_overview(role, overview)) for overview in looks]
        return {
            path for one in seen for other in seen for path in one.keys() & other.keys() if one[path] != other[path]
        }

    assert differences(Role.TEAM_TOTALS) == set()
    assert differences(Role.TEAM) != set()
    assert "geclaimd" in readable_overview(Role.TEAM_TOTALS, looks[0])


def test_an_expense_from_an_assignment_that_is_about_no_function_keeps_its_amount(regelhet: RegelHet) -> None:
    year = Year(regelhet)
    year.line("R-1", "A-1", 50)
    year.claim("C-1", 40, "R-1", letter=True)
    year.claim("C-2", 10, paid_from="C-1")
    overview = year.overview()
    assert readable_overview(Role.TEAM_TOTALS, overview)["claims"] == overview["claims"]


def test_without_a_claim_on_a_function_line_every_claim_has_its_amount(regelhet: RegelHet) -> None:
    year = Year(regelhet)
    year.line("R-1", "A-1", 50)
    year.claim("C-1", 40, "R-1", letter=True)
    year.periods("C-1", 40)
    overview = year.overview()
    seen = readable_overview(Role.TEAM_TOTALS, overview)
    for name in ("geclaimd", "voorzien", "beschikbaar", "tekort", "claims"):
        assert seen[name] == overview[name]
    assert seen["prognose"] == {
        name: value for name, value in overview["prognose"].items() if name != "bedrag_op_ander_budget"
    }


def rows(part: Part, value: Any, path: str = "overzicht") -> Iterator[tuple[str, dict[str, Any]]]:
    """Every object in the answer, at least one of every table."""
    entries = value if isinstance(value, list) else [value]
    assert entries, f"{path} has no row, so this test would not see it"
    yield path, entries[-1]
    for name, field in part.fields.items():
        if isinstance(field, Part):
            yield from rows(field, entries[-1][name], f"{path}.{name}")


@pytest.mark.parametrize("role", Role)
def test_a_field_without_a_data_class_stops_the_answer(full_year: dict[str, Any], role: Role) -> None:
    paths = [path for path, _ in rows(OVERVIEW, full_year)]
    assert len(paths) == 14
    for index in range(len(paths)):
        changed = copy.deepcopy(full_year)
        list(rows(OVERVIEW, changed))[index][1]["nieuw_veld"] = 12345
        with pytest.raises(UnclassifiedFieldError, match="nieuw_veld"):
            readable_overview(role, changed)
