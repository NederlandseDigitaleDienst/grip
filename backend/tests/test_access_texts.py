"""Which texts were never about a function, by the facts alone (GDR 0031). RegelHet refuses some of these facts."""

from dataclasses import replace
from typing import Any

import pytest

from grip.access.texts import NeverAboutAFunction, never_about_a_function
from grip.history import CLAIM, LINE

SAFE = NeverAboutAFunction(lines=frozenset(), claims=frozenset({"C-1"}), reasons=frozenset({"RE-1"}))
NOTHING = NeverAboutAFunction(lines=frozenset(), claims=frozenset(), reasons=frozenset())


def fact(basis: str, **fields: Any) -> dict[str, Any]:
    return {"id": f"{basis} {fields}", "basis": basis, "fact": "", "fields": fields}


def claim(name: str, line: str | None = None, paid_from: str | None = None) -> list[dict[str, Any]]:
    """A claim with the reason of the same number."""
    first = fact(CLAIM, claim=name, begrotingsregel=line, betaald_uit=paid_from)
    reason = fact("claim_op_budget#7", reden=name.replace("C", "RE"))
    return [first, reason | {"refers_to": first["id"]}]


@pytest.mark.parametrize(
    ("facts", "expected"),
    [
        (claim("C-1"), SAFE),
        (
            [fact(LINE, begrotingsregel="R-1", functie=False), *claim("C-1", "R-1")],
            replace(SAFE, lines=frozenset({"R-1"})),
        ),
        ([fact(LINE, begrotingsregel="R-1", functie=True), *claim("C-1", "R-1")], NOTHING),
        (claim("C-1", "R-9"), NOTHING),
        (claim("C-1", paid_from="C-9"), NOTHING),
        ([fact(LINE, begrotingsregel="R-1"), *claim("C-1", "R-1")], NOTHING),
        ([], NOTHING),
    ],
    ids=[
        "without a line",
        "on another line",
        "on a function line",
        "on an unknown line",
        "paid from an unknown claim",
        "on a line that does not say what it is",
        "no facts",
    ],
)
def test_what_the_facts_do_not_say_may_be_about_a_function(
    facts: list[dict[str, Any]], expected: NeverAboutAFunction
) -> None:
    assert never_about_a_function(facts) == expected


def test_a_claim_paid_from_another_goes_by_that_one() -> None:
    assert never_about_a_function([*claim("C-1"), *claim("C-2", paid_from="C-1")]).claims == {"C-1", "C-2"}
    assert never_about_a_function([*claim("C-1", "R-9"), *claim("C-2", paid_from="C-1")]).claims == frozenset()
