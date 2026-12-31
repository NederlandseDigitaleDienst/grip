"""What was withdrawn leaves no trace: the overview is the same as when it was never recorded.

The histories are generated. RegelHet itself tells what the overview has to be, from the same history
without what was withdrawn, so no rule is written down twice.
"""

import random
from dataclasses import dataclass, replace
from itertools import combinations, count
from typing import Any

import pytest
from regelhet_client import (
    CLAIM,
    DAYS,
    FUNCTION_HELD,
    GRANT,
    MANDATE,
    MOZA,
    ROLE,
    ROLE_END,
    Fields,
    RegelHet,
    accepted,
    without,
)

YEARS_ASKED = (2027, 2028)
WITHDRAWALS = {"toekenning_budget": 4, "claim_op_budget": 8, "planning_budget": 3, "mandaatregister": 4}
# Every fact gets an amount of its own, so that a wrong one is always noticed.
AMOUNTS = count(10000, 137)


@dataclass(frozen=True)
class Fact:
    article: str
    kind: str
    fields: Fields
    about: str | None = None


# What is recorded or withdrawn, in order. True is a withdrawal.
type History = list[tuple[str, bool]]


def grant(article: int, kind: str, about: str | None = None, **fields: object) -> Fact:
    amount = next(AMOUNTS)
    years = [{"jaar": year, "bedrag": amount, "indicatief": False} for year in YEARS_ASKED]
    last_day = {"einddatum": "2028-12-31"} if article == 2 else {}
    origin = without(without(GRANT, "toekenning"), "ontvanger") if about else GRANT
    return Fact(f"toekenning_budget#{article}", kind, origin | {"jaren": years} | last_day | fields, about)


def claim(kind: str, about: str | None = None, **fields: object) -> Fact:
    parties = {"aanvrager": "persoon-3", "opdrachtnemer": "partij-2"} if about else {}
    return Fact("claim_op_budget#1", kind, MOZA | CLAIM | parties | {"schatting": next(AMOUNTS)} | fields, about)


def basis(article: int, kind: str, about: str) -> Fact:
    return Fact(f"claim_op_budget#{article}", kind, MOZA | DAYS[article] | {"bedrag": next(AMOUNTS)}, about)


def addendum(kind: str, about: str, **fields: object) -> Fact:
    day = {"dag_van_vastlegging": "2027-02-20"}
    return Fact("claim_op_budget#6", kind, MOZA | day | {"verschil": next(AMOUNTS)} | fields, about)


def reason(kind: str, identifier: str, about: str, **fields: object) -> Fact:
    return Fact("claim_op_budget#7", kind, MOZA | {"reden": identifier} | fields, about)


def line(article: int, kind: str, about: str | None = None, **fields: object) -> Fact:
    years = [{"jaar": year, "bedrag": next(AMOUNTS)} for year in YEARS_ASKED]
    more = {"reden": f"RE-{next(AMOUNTS)}"} if article == 2 else {"activiteit": "A-1", "functie": True}
    return Fact(f"planning_budget#{article}", kind, MOZA | {"jaren": years} | more | fields, about)


def periods(kind: str, about: str) -> Fact:
    days = [("2027-04-01", "2027-06-30"), ("2027-12-01", "2028-01-31")]
    parts = [{"begin": begin, "eind": end, "bedrag": next(AMOUNTS)} for begin, end in days]
    return Fact("claim_op_budget#21", kind, MOZA | {"perioden": parts}, about)


def request(article: int, kind: str, about: str, by: str = "persoon-1", **fields: object) -> Fact:
    return Fact(f"claim_op_budget#{article}", kind, MOZA | {"vastgelegd_door": by} | fields, about)


def mandate(article: int, kind: str, fields: Fields, about: str | None = None) -> Fact:
    return Fact(f"mandaatregister#{article}", kind, MOZA | fields, about)


# What someone asks for. Who approves names that amount again.
ASKED = next(AMOUNTS)
WISH: dict[str, Any] = {"soort": "uitgave", "opdrachtnemer": None, "budgethouder": None}
APPROVAL: dict[str, Any] = {"mandaat": "M-0", "bedrag": ASKED, "reden": "R-9"}
# These are never withdrawn, so they have to count the same whatever happens beside them.
BYSTANDERS = {
    "other grant": grant(1, "TOEKENNING", toekenning="TK-0"),
    "other order": claim("CLAIM", claim="C-0", soort="opdracht"),
    "other expense": claim("CLAIM", claim="E-0", soort="uitgave"),
    "other paid expense": claim("CLAIM", claim="E-9", soort="uitgave", betaald_uit="C-0"),
    "other line": line(1, "BEGROTINGSREGEL", begrotingsregel="R-0"),
    "other periods": periods("BETAALPERIODEN", "other expense"),
    "role": Fact("roltoekenning#1", "ROLTOEKENNING", ROLE),
    "end of the role": Fact("roltoekenning#2", "ROLBEEINDIGING", ROLE_END, "role"),
    "other mandate": mandate(1, "MANDAAT", MANDATE),
    "end of the other mandate": mandate(3, "BEEINDIGING", {"laatste_dag": "2027-12-31"}, "other mandate"),
    "other function": mandate(2, "FUNCTIEVERVULLING", FUNCTION_HELD),
    "other wish": claim("CLAIM", claim="E-8", **WISH),
    "other request": request(24, "AANVRAAG", "other wish", toelichting="T-8", ten_gunste_van="persoon-3"),
    "other assignment": request(25, "TOEWIJZING", "other wish", beslisser="persoon-2"),
}
# Every kind of fact, with everything that can refer to it.
FACTS = {
    "grant": grant(1, "TOEKENNING"),
    "grant changed": grant(1, "WIJZIGING", "grant"),
    "grant change corrected": grant(1, "CORRECTIE", "grant changed"),
    "grant corrected": grant(1, "CORRECTIE", "grant"),
    "one-off grant": grant(2, "TOEKENNING", toekenning="TK-2"),
    "one-off grant changed": grant(2, "WIJZIGING", "one-off grant"),
    "one-off grant change corrected": grant(2, "CORRECTIE", "one-off grant changed"),
    "order": claim("CLAIM", claim="C-1", soort="opdracht"),
    "order changed": claim("WIJZIGING", "order"),
    "order change corrected": claim("CORRECTIE", "order changed"),
    "order corrected": claim("CORRECTIE", "order"),
    "promise": basis(2, "GRONDSLAG", "order"),
    "promise changed": basis(2, "WIJZIGING", "promise"),
    "promise change corrected": basis(2, "CORRECTIE", "promise changed"),
    "quote": basis(3, "GRONDSLAG", "order"),
    "quote changed": basis(3, "WIJZIGING", "quote"),
    "quote change corrected": basis(3, "CORRECTIE", "quote changed"),
    "accepted quote": basis(4, "GRONDSLAG", "order"),
    "accepted quote corrected": basis(4, "CORRECTIE", "accepted quote"),
    "quote addendum": addendum("ADDENDUM", "accepted quote", addendum="A-1"),
    "quote addendum corrected": addendum("CORRECTIE", "quote addendum"),
    "letter": basis(5, "GRONDSLAG", "order"),
    "letter corrected": basis(5, "CORRECTIE", "letter"),
    "letter addendum": addendum("ADDENDUM", "letter corrected", addendum="A-2"),
    "letter addendum corrected": addendum("CORRECTIE", "letter addendum"),
    "second letter": basis(5, "GRONDSLAG", "order"),
    "reason": reason("REDEN_TEKORT", "R-1", "order", begrotingsjaar=2027),
    "reason corrected": reason("CORRECTIE", "R-2", "reason"),
    "paid expense": claim("CLAIM", claim="E-1", soort="uitgave", betaald_uit="C-1"),
    "paid expense changed": claim("WIJZIGING", "paid expense", betaald_uit="C-1"),
    "moving claim": claim("CLAIM", claim="E-2", soort="uitgave"),
    "claim moved": claim("WIJZIGING", "moving claim", begrotingsjaar=2028),
    "claim moved back": claim("CORRECTIE", "claim moved"),
    "letter of the moving claim": basis(5, "GRONDSLAG", "moving claim"),
    "line": line(1, "BEGROTINGSREGEL", begrotingsregel="R-1"),
    "line corrected": line(1, "CORRECTIE", "line", activiteit="A-2"),
    "line corrected again": line(1, "CORRECTIE", "line corrected"),
    "line changed": line(2, "WIJZIGING", "line"),
    "line change corrected": line(2, "CORRECTIE", "line changed"),
    "line change corrected again": line(2, "CORRECTIE", "line change corrected"),
    "line changed again": line(2, "WIJZIGING", "line"),
    "periods": periods("BETAALPERIODEN", "order"),
    "periods changed": periods("WIJZIGING", "periods"),
    "periods change corrected": periods("CORRECTIE", "periods changed"),
    "periods corrected": periods("CORRECTIE", "periods"),
    "periods of the expense": periods("BETAALPERIODEN", "paid expense"),
    "periods of the moving claim": periods("BETAALPERIODEN", "claim moved"),
    "claim on the line": claim("CLAIM", claim="E-3", soort="uitgave", begrotingsregel="R-1"),
    "mandate": mandate(1, "MANDAAT", MANDATE | {"mandaat": "M-1", "maximum": next(AMOUNTS)}),
    "end of the mandate": mandate(3, "BEEINDIGING", {"laatste_dag": "2027-02-28"}, "mandate"),
    "function": mandate(2, "FUNCTIEVERVULLING", FUNCTION_HELD | {"functievervulling": "V-1"}),
    "end of the function": mandate(3, "BEEINDIGING", {"laatste_dag": "2027-03-01"}, "function"),
    "wish": claim("CLAIM", claim="E-4", schatting=ASKED, **WISH),
    "request": request(24, "AANVRAAG", "wish", toelichting="T-4", ten_gunste_van=None),
    "assignment": request(25, "TOEWIJZING", "wish", beslisser="persoon-2"),
    "approval": request(26, "GOEDKEURING", "wish", by="persoon-2", **APPROVAL),
    "letter of the wish": basis(5, "GRONDSLAG", "wish"),
    "request again": request(24, "AANVRAAG", "wish", toelichting="T-5", ten_gunste_van=None),
    "rejected wish": claim("CLAIM", claim="E-5", **WISH),
    "rejected request": request(24, "AANVRAAG", "rejected wish", toelichting="T-6", ten_gunste_van=None),
    "rejected assignment": request(25, "TOEWIJZING", "rejected wish", beslisser="persoon-2"),
    "rejection": request(27, "AFWIJZING", "rejected wish", by="persoon-2", mandaat="M-0", reden="R-8"),
}
# These come after another fact than the one they refer to. RegelHet wants that order to hold, but not that line.
AFTER = {
    "paid expense": "order",
    "claim on the line": "line",
    "assignment": "request",
    "approval": "assignment",
    "letter of the wish": "approval",
    "request again": "request",
    "rejected assignment": "rejected request",
    "rejection": "rejected assignment",
}
# A rejection cannot be withdrawn, and what is withdrawn after it changes nothing.
REJECTED = ("rejected wish", "rejected request", "rejected assignment", "rejection")


def before(name: str) -> str | None:
    return AFTER.get(name, FACTS[name].about)


def restates(name: str) -> bool:
    """Whether the fact comes in the place of the one it refers to, instead of being added to it."""
    fact = FACTS[name]
    return fact.about is not None and fact.article == FACTS[fact.about].article


def restated(name: str) -> str:
    about = FACTS[name].about
    return restated(about) if about is not None and restates(name) else name


def its_request(history: History, name: str) -> str | None:
    """The request that an assignment or an approval belongs to: the last one before it."""
    if name not in ("assignment", "approval"):
        return None
    recorded = [other for other, withdrawal in history if not withdrawal]
    return next(other for other in reversed(recorded[: recorded.index(name)]) if other in ("request", "request again"))


def without_the_withdrawn(history: History) -> dict[str, Fact]:
    withdrawn = {name for name, withdrawal in history if withdrawal}
    if ("rejection", False) in history:
        withdrawn.difference_update(REJECTED)

    def holds(name: str) -> bool:
        first = restated(name)
        above = {FACTS[first].about, its_request(history, name)} - {None}
        return not {name, first} & withdrawn and all(holds(restated(other)) for other in above if other)

    # An approval stands without its assignment, but nobody can record it without one.
    if ("approval", False) in history and holds("approval"):
        withdrawn.discard("assignment")

    left: dict[str, Fact] = {}
    for name, withdrawal in history:
        if withdrawal or not holds(name):
            continue
        fact = FACTS[name]
        about = fact.about
        # A change that was corrected can be withdrawn. The correction names everything, so it still counts.
        while about in withdrawn:
            about = FACTS[about].about
        fields = fact.fields
        if fields.get("betaald_uit") == "C-1" and not holds("order"):
            fields = fields | {"betaald_uit": None}
        left[name] = replace(fact, about=about, fields=fields)
    return left


def start(regelhet: RegelHet) -> dict[str, str]:
    accepted(regelhet.call("POST", "/api/backoffice/testomgeving/leegmaken", regelhet.administrator))
    accepted(regelhet.call("PUT", "/api/backoffice/klok", regelhet.administrator, {"datum": "2027-03-01"}))
    recorded: dict[str, str] = {}
    for name, fact in BYSTANDERS.items():
        record(regelhet, recorded, name, fact)
    return recorded


def record(regelhet: RegelHet, recorded: dict[str, str], name: str, fact: Fact) -> None:
    about = None if fact.about is None else recorded[fact.about]
    recorded[name] = regelhet.record(f"{fact.article}#{fact.kind}", fact.fields, about)


def withdraw(regelhet: RegelHet, recorded: dict[str, str], name: str) -> None:
    regulation = FACTS[name].article.split("#")[0]
    origin = without(without(without(GRANT, "toekenning"), "ontvanger"), "basis")
    fields = MOZA if regulation != "toekenning_budget" else origin
    regelhet.record(f"{regulation}#{WITHDRAWALS[regulation]}#INTREKKING", fields, recorded[name])


def overviews(regelhet: RegelHet) -> list[dict[str, Any]]:
    answers = []
    for year in YEARS_ASKED:
        regelhet.ask(year)
        answers.append(regelhet.answer)
    return answers


def lists(regelhet: RegelHet) -> list[Any]:
    """The mandates and the requests, which are about no year."""
    answers = []
    for article in ("budget#16", "budget#19"):
        body = {"artikel": article, "velden": {}}
        response = accepted(regelhet.call("POST", "/api/formulier/systeem", regelhet.reader, body))
        answers.append(response.json()["systeem"])
    for row in answers[1]["aanvragen"]:
        # A decision keeps what was available at its moment, and that moment is another one below.
        if row["besluit"]:
            del row["besluit"]["beschikbaar"]
    return answers


def check(regelhet: RegelHet, history: History) -> None:
    found, listed = overviews(regelhet), lists(regelhet)
    left = without_the_withdrawn(history)
    # A reason keeps the shortfall of the moment it was recorded, and that moment is another one below.
    reasons = [name for name in left if FACTS[restated(name)].kind == "REDEN_TEKORT"]
    recorded = start(regelhet)
    # A request that waits for a decision has a letter only when an approval was withdrawn after it.
    waits = "letter of the wish" in left and {"request", "request again"} & left.keys()
    for_the_letter = [name for name in ("assignment", "approval") if waits and name not in left]
    for name, fact in left.items():
        if name == "letter of the wish":
            for needed in for_the_letter:
                record(regelhet, recorded, needed, FACTS[needed])
        if name not in reasons:
            record(regelhet, recorded, name, fact)
    for needed in reversed(for_the_letter):
        withdraw(regelhet, recorded, needed)
    for year, answer, expected in zip(YEARS_ASKED, found, overviews(regelhet), strict=True):
        shown = [(row["claim"], row["reden"]) for row in answer["redenen"]]
        if ("E-4", "R-9") in shown:
            assert "approval" in left and year == 2027, history
            shown.remove(("E-4", "R-9"))
        assert shown == ([("C-1", left[reasons[-1]].fields["reden"])] if reasons and year == 2027 else []), history
        rows = {row["claim"] for row in answer["claims"]}
        for row in answer["claims"]:
            if row["betaald_uit"] not in rows:
                row["betaald_uit"] = None
        for name in ("redenen", "reden_ontbreekt"):
            del answer[name], expected[name]
        assert answer == expected, history
    assert listed == lists(regelhet), history


def path(name: str) -> list[str]:
    previous = before(name)
    return [*(path(previous) if previous else []), name]


# RegelHet refuses a second request as long as the first one holds, so that one is only in the histories further down.
LAST = sorted(set(FACTS) - {before(name) for name in FACTS} - {"request again"})


@pytest.mark.parametrize("last", LAST)
def test_every_withdrawal_along_a_reference(regelhet: RegelHet, last: str) -> None:
    names = path(last)
    can_be_withdrawn = [name for name in names if name != "rejection"]
    for size in range(1, len(can_be_withdrawn) + 1):
        for withdrawn in combinations(can_be_withdrawn, size):
            for order in {withdrawn, withdrawn[::-1]}:
                recorded = start(regelhet)
                for name in names:
                    record(regelhet, recorded, name, FACTS[name])
                for name in order:
                    withdraw(regelhet, recorded, name)
                history = [(name, False) for name in names] + [(name, True) for name in order]
                check(regelhet, history)


REQUESTS = ["request", "assignment", "approval"]


@pytest.mark.parametrize("asked_again", range(1, 4))
def test_a_request_after_one_that_was_withdrawn(regelhet: RegelHet, asked_again: int) -> None:
    first, later = REQUESTS[:asked_again], REQUESTS[asked_again:]
    for last in (None, "request again", *later):
        recorded = start(regelhet)
        history: History = []
        for name in ("wish", *first):
            record(regelhet, recorded, name, FACTS[name])
            history.append((name, False))
        withdraw(regelhet, recorded, "request")
        history.append(("request", True))
        for name in ("request again", *later):
            # The assignment of the first request says nothing about the second, so nobody can approve that one.
            if name == "approval" and "assignment" in first:
                fact = FACTS[name]
                response = regelhet.try_record(f"{fact.article}#{fact.kind}", fact.fields, recorded["wish"])
                assert response.status_code == 422
                continue
            record(regelhet, recorded, name, FACTS[name])
            history.append((name, False))
        if last in recorded:
            withdraw(regelhet, recorded, last)
            history.append((last, True))
        check(regelhet, history)


@pytest.mark.parametrize("seed", range(40))
def test_withdrawals_between_other_facts(regelhet: RegelHet, seed: int) -> None:
    chance = random.Random(seed)  # noqa: S311
    recorded = start(regelhet)
    history: History = []
    for _ in range(25):
        withdrawn = {name for name, withdrawal in history if withdrawal}
        can_be_withdrawn = [
            name for name in recorded if name in FACTS and name not in withdrawn and name != "rejection"
        ]
        if can_be_withdrawn and chance.random() < 0.3:
            name = chance.choice(can_be_withdrawn)
            withdraw(regelhet, recorded, name)
            history.append((name, True))
            continue
        name = chance.choice([n for n in FACTS if n not in recorded and (before(n) is None or before(n) in recorded)])
        fact = FACTS[name]
        about = None if fact.about is None else recorded[fact.about]
        # RegelHet refuses what does not fit any more, such as a letter for an order that was withdrawn.
        response = regelhet.try_record(f"{fact.article}#{fact.kind}", fact.fields, about)
        if response.status_code != 422:
            assert "__unknown" not in accepted(response).text
            recorded[name] = response.json()["id"]
            history.append((name, False))
    check(regelhet, history)
