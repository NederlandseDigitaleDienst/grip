"""The name of a budget line in the planning: only for what the reader may read (GDR 0023 and 0031)."""

from collections.abc import Callable
from typing import Any

import pytest
import test_names
from everyone import FULL, TOTALS
from fastapi.testclient import TestClient
from regelhet_client import Fields
from regelhet_client import RegelHet as Facts
from test_access_overview import Year
from test_names import BUDGET, ON_FUNCTION, OTHER, everything_without_functions, get, text

from grip.access import Access

# Assigned instead of imported by name, so the tests can take them as arguments.
api = test_names.api
database_url = test_names.database_url
in_2027 = test_names.in_2027


def lines(client: TestClient) -> dict[str, Any]:
    return {row["begrotingsregel"]: row for row in get(client, f"{BUDGET}/planning")["regels"]}


def test_a_line_has_its_name_and_a_function_line_only_for_who_may_read_it(
    regelhet: Facts, api: dict[Access, TestClient], database_url: str
) -> None:
    function = text(database_url, "begrotingsregel", ON_FUNCTION)
    other = text(database_url, "begrotingsregel", OTHER)
    removed = text(database_url, "begrotingsregel", None)
    wrong_kind = text(database_url, "claim", "Een verzonnen claim")
    year = Year(regelhet)
    year.function_line(function)
    for line in (other, removed, wrong_kind):
        year.line(line, "A-2", 200)
    unnamed = {removed: None, wrong_kind: None}
    for role in FULL:
        names = {line: row.get("omschrijving") for line, row in lines(api[role]).items()}
        assert names == {function: ON_FUNCTION, other: OTHER, **unnamed}
    names = {line: row.get("omschrijving") for line, row in lines(api[TOTALS]).items()}
    assert names == {other: OTHER, **unnamed}
    assert ON_FUNCTION not in everything_without_functions(api)


def correct_line(year: Year, line: str, *, function: bool) -> None:
    fields: Fields = {"activiteit": "A-1", "functie": function, "jaren": [{"jaar": 2027, "bedrag": 100}]}
    year.planning.record("correctie", "1#CORRECTIE", fields, line)


def once_a_function_line(year: Year, line: str) -> None:
    year.function_line(line)
    correct_line(year, line, function=False)


def once_a_function_line_of_another_year(year: Year, line: str) -> None:
    year.function_line(line, year=2026)
    correct_line(year, line, function=False)


def called_a_function_line_in_a_withdrawn_correction(year: Year, line: str) -> None:
    year.line(line, "A-1", 1)
    correct_line(year, line, function=True)
    year.planning.change("correctie", "3#INTREKKING", {})


@pytest.mark.parametrize(
    "record",
    [
        once_a_function_line,
        once_a_function_line_of_another_year,
        called_a_function_line_in_a_withdrawn_correction,
    ],
    ids=lambda record: record.__name__,
)
def test_a_line_that_was_ever_a_function_line_keeps_its_name_to_itself(
    regelhet: Facts, api: dict[Access, TestClient], database_url: str, record: Callable[[Year, str], None]
) -> None:
    line = text(database_url, "begrotingsregel", ON_FUNCTION)
    record(Year(regelhet), line)
    # Now it is another line, so the row itself is there.
    [row] = lines(api[TOTALS]).values()
    assert (row["begrotingsregel"], row["functie"]) == (line, False)
    assert "omschrijving" not in row
    assert ON_FUNCTION not in everything_without_functions(api)
    for role in FULL:
        assert lines(api[role])[line]["omschrijving"] == ON_FUNCTION
