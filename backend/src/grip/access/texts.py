"""Who may read the texts and names that Grip itself adds to an answer (GDR 0031), and which part of the history.

A text can say who it is about, and it still does when the claim changes. So a text has the class of staffing as soon
as any fact used it for a function: in any year, and also when that fact was corrected or withdrawn later.
"""

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from grip.access import Access, DataClass, may_read
from grip.access.overview import BASIC, STAFFING, Row, UnclassifiedFieldError
from grip.history import CLAIM, LINE, Details, Entry, Gram, threads


@dataclass(frozen=True)
class NeverAboutAFunction:
    """The budget lines, claims and reasons that no fact ever used for a function. Any other may be about one."""

    lines: frozenset[str]
    claims: frozenset[str]
    reasons: frozenset[str]


def never_about_a_function(grams: Sequence[Gram]) -> NeverAboutAFunction:
    of_line, of_claim = _facts(grams, LINE, "begrotingsregel"), _facts(grams, CLAIM, "claim")
    lines = {line for line, facts in of_line.items() if _values(facts, "functie") == {False}}
    on_lines = {claim for claim, facts in of_claim.items() if _values(facts, "begrotingsregel") <= {None, *lines}}
    # An assignment is never paid from another one, so one step is enough.
    claims = {claim for claim in on_lines if _values(of_claim[claim], "betaald_uit") <= {None, *on_lines}}
    others = [*(of_line[line] for line in lines), *(of_claim[claim] for claim in claims)]
    functions = [
        *(facts for line, facts in of_line.items() if line not in lines),
        *(facts for claim, facts in of_claim.items() if claim not in claims),
    ]
    return NeverAboutAFunction(
        lines=frozenset(lines),
        claims=frozenset(claims),
        # One text can be the reason for more than one thing.
        reasons=frozenset(_reasons(others).difference(_reasons(functions))),
    )


def _facts(grams: Sequence[Gram], basis: str, name: str) -> dict[str, list[Gram]]:
    found: dict[str, list[Gram]] = {}
    for root, facts in threads(grams):
        if root["basis"] == basis:
            found.setdefault(root["fields"][name], []).extend(facts)
    return found


def _values(facts: Iterable[Gram], name: str) -> set[Any]:
    return {fact["fields"][name] for fact in facts if name in fact["fields"]}


def _reasons(parts: Iterable[Iterable[Gram]]) -> set[Any]:
    return {reason for facts in parts for reason in _values(facts, "reden")}


DETAILS = {
    name: next(mark for mark in field.metadata if isinstance(mark, DataClass))
    for name, field in Details.model_fields.items()
}

type Decide = Callable[[NeverAboutAFunction, Row], DataClass]


def of_the_line(others: NeverAboutAFunction, row: Row) -> DataClass:
    return BASIC if row["begrotingsregel"] in others.lines else STAFFING


def of_the_claim(others: NeverAboutAFunction, row: Row) -> DataClass:
    return BASIC if row["claim"] in others.claims else STAFFING


def of_the_reason(others: NeverAboutAFunction, row: Row) -> DataClass:
    return BASIC if row["reden"] in others.reasons else STAFFING


# Every field that Grip adds, by the table of the overview that it is added to, or to the history.
ADDED: Mapping[str, Mapping[str, DataClass | Decide]] = {
    "claims": {"omschrijving": of_the_claim, "opdrachtnemer_naam": of_the_claim},
    "geschiedenis": {"toelichting": of_the_reason},
    "redenen": {"toelichting": of_the_reason},
    "regels": {"omschrijving": of_the_line},
    "toekenningen": {"omschrijving": BASIC},
}


def may_read_added(held: Collection[Access], table: str, field: str, others: NeverAboutAFunction, row: Row) -> bool:
    data_class = ADDED.get(table, {}).get(field)
    if data_class is None:
        raise UnclassifiedFieldError(f"{table}.{field}")
    return may_read(held, data_class if isinstance(data_class, DataClass) else data_class(others, row))


def leave_out_contractors(held: Collection[Access], readable: Row, others: NeverAboutAFunction) -> None:
    """Where a contractor may not be named, its identifier goes too: another claim can name the same contractor."""
    for row in readable["claims"]:
        if not may_read_added(held, "claims", "opdrachtnemer_naam", others, row):
            row.pop("opdrachtnemer", None)


def readable_history(held: Collection[Access], entries: Iterable[Entry], others: NeverAboutAFunction) -> list[Entry]:
    """Without the entries about a claim or budget line that was ever about a function: they hold what it costs.

    Of the others a reader gets the fields of a class that they may read. This goes for the fields of Details itself,
    not for those of the rows in it, such as the amount of a year.
    """
    withheld = {name for name, data_class in DETAILS.items() if not may_read(held, data_class)}

    def class_of(entry: Entry) -> DataClass:
        if entry.claim is not None:
            return of_the_claim(others, {"claim": entry.claim})
        return of_the_line(others, {"begrotingsregel": entry.begrotingsregel})

    def readable(entry: Entry) -> Entry:
        given = entry.gegevens.model_dump(exclude=withheld, exclude_unset=True)
        return entry.model_copy(update={"gegevens": Details.model_validate(given)})

    return [readable(entry) for entry in entries if may_read(held, class_of(entry))]
