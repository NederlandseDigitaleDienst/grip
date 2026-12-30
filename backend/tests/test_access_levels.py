"""How much of the budget each level shows, and what several roles show together."""

from collections.abc import Callable
from typing import Any

import pytest
import test_access_overview
from everyone import EVERY_ACCESS, WITHOUT_FUNCTIONS, called
from regelhet_client import RegelHet
from test_access_overview import SECRETS, Year, amounts

from grip.access import Access, BudgetLevel
from grip.access.overview import readable_overview

full_year = test_access_overview.full_year


@pytest.mark.parametrize("record", SECRETS, ids=lambda record: record.__name__)
def test_who_sees_no_function_lines_gets_no_amount_of_one(
    regelhet: RegelHet, record: Callable[[Year, int], None]
) -> None:
    year = Year(regelhet)
    record(year, 20)
    overview = year.overview()
    seen = readable_overview([WITHOUT_FUNCTIONS], overview)
    # In every one of these years, R-1 is a function line and C-1 is the claim on it.
    parts = {name: value for name, value in seen.items() if name != "redenen"}
    paths = [path for path in amounts(parts) if not path.endswith(".begrotingsjaar")]
    assert not [path for path in paths if "/C-1." in path or "/R-1." in path or "/.activiteiten/" in path]
    assert "R-1" not in {line["begrotingsregel"] for line in seen["planning"]["regels"]}
    for name in ("geclaimd", "voorzien", "beschikbaar", "tekort", "redenen", "functieregels_totaal"):
        assert seen[name] == overview[name]


def test_what_who_sees_no_function_lines_does_see(full_year: dict[str, Any]) -> None:
    seen = readable_overview([WITHOUT_FUNCTIONS], full_year)
    parts = {"claims", "planning", "prognose"}
    assert {name: value for name, value in seen.items() if name not in parts} == {
        name: value for name, value in full_year.items() if name not in parts
    }
    on_function_line, *others = sorted(full_year["claims"], key=lambda row: str(row["claim"]))
    of_the_function = {"bedrag", "geclaimd", "voorzien", "uitgaven_boven_opdracht", "opdrachtnemer", "begrotingsregel"}
    rest = {name: value for name, value in on_function_line.items() if name not in of_the_function}
    assert sorted(seen["claims"], key=lambda row: str(row["claim"])) == [rest, *others]
    planning = full_year["planning"]
    assert seen["planning"] == planning | {
        "regels": [line for line in planning["regels"] if line["begrotingsregel"] == "R-3"],
        "activiteiten": [{"activiteit": "A-1"}, {"activiteit": "A-2"}],
    }
    april = {"begin": "2027-04-01", "eind": "2027-04-30"}
    forecast = full_year["prognose"]
    without_period = [row for row in forecast["claims_zonder_periode"] if row["claim"] != "C-1"]
    assert seen["prognose"] == forecast | {
        "claims_zonder_periode": [{"claim": "C-1"}, *without_period],
        "claims_op_ander_budget": [{"claim": "C-4", "begrotingsjaar": 2026, "perioden": [april]}],
    }


def test_what_is_left_of_an_assignment_does_not_show_what_was_paid_for_a_function(regelhet: RegelHet) -> None:
    year = Year(regelhet)
    year.function_line()
    year.claim("C-1", 500, letter=True)
    year.claim("C-2", 100, "R-1", paid_from="C-1")
    year.claim("C-3", 30, letter=True)
    year.periods("C-1", 60)
    year.periods("C-3", 30)
    overview = year.overview()
    seen = readable_overview([WITHOUT_FUNCTIONS], overview)
    assert not [path for path in amounts(seen) if "/C-1." in path or "/C-2." in path]
    assert amounts(seen["prognose"])["/.claims_met_periode/C-3.perioden/.bedrag"] == 3000
    assert [row for row in seen["claims"] if row["claim"] == "C-3"] == [
        row for row in overview["claims"] if row["claim"] == "C-3"
    ]


@pytest.mark.parametrize("one", EVERY_ACCESS, ids=called)
@pytest.mark.parametrize("other", EVERY_ACCESS, ids=called)
def test_two_roles_together_show_what_the_widest_level_shows(
    full_year: dict[str, Any], one: Access, other: Access
) -> None:
    widest = max(one, other, key=lambda access: [*reversed(BudgetLevel)].index(access.level))
    assert readable_overview([one, other], full_year) == readable_overview([widest], full_year)
