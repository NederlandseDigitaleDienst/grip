"""What was recorded about a claim or a budget line, read from the facts of the instance.

The grants are not in it: RegelHet gives nobody the facts of the granter. An entry about a function is only for who may
read that (grip.access.texts). What is left can still help to work out what a function costs, so an amount here has
that class (GDR 0025 and 0023).
"""

from collections.abc import Mapping, Sequence
from typing import Annotated, Any

from pydantic import Field

from grip.access import DataClass
from grip.access.overview import UnclassifiedFieldError
from grip.answers import Answer, Withheld

BASIC, DERIVABLE, STAFFING = DataClass.BASIC, DataClass.DERIVABLE, DataClass.STAFFING

type Gram = Mapping[str, Any]
Day = Annotated[str | None, Field(json_schema_extra={"format": "date"})]

CLAIM = "claim_op_budget#1"
REQUEST = "claim_op_budget#24"
LINE = "planning_budget#1"
MANDATE = "mandaatregister#1"
LINE_AMOUNTS = "planning_budget#2"
# By the article that a fact rests on. A withdrawal takes the part of what it withdraws.
PARTS = {
    CLAIM: "claim",
    "claim_op_budget#2": "toezegging",
    "claim_op_budget#3": "uitgebrachte_offerte",
    "claim_op_budget#4": "aanvaarde_offerte",
    "claim_op_budget#5": "opdrachtbrief",
    "claim_op_budget#6": "addendum",
    "claim_op_budget#7": "reden_tekort",
    "claim_op_budget#21": "betaalperioden",
    REQUEST: "aanvraag",
    "claim_op_budget#25": "toewijzing",
    "claim_op_budget#26": "goedkeuring",
    "claim_op_budget#27": "afwijzing",
    LINE: "begrotingsregel",
    LINE_AMOUNTS: "bedragen",
}
WITHDRAWAL = "INTREKKING"
ACTIONS = {"WIJZIGING": "wijziging", "CORRECTIE": "correctie", WITHDRAWAL: "intrekking"}
ORIGIN = ("vastgelegd_door", "rol", "namens", "bron")
# The day of the act, which the entry gives as "dag".
ACT_DATES = {
    f"dag_van_{kind}"
    for kind in (
        "aanvraag",
        "addendum",
        "afwijzing",
        "betaalperioden",
        "claim",
        "correctie",
        "goedkeuring",
        "grondslag",
        "intrekking",
        "reden",
        "regel",
        "toewijzing",
        "wijziging",
    )
}


class YearAmount(Answer):
    jaar: Annotated[int, BASIC]
    bedrag: Annotated[int | Withheld, DERIVABLE] = None


class PeriodAmount(Answer):
    begin: Annotated[str, BASIC, Field(json_schema_extra={"format": "date"})]
    eind: Annotated[str, BASIC, Field(json_schema_extra={"format": "date"})]
    bedrag: Annotated[int | Withheld, DERIVABLE] = None


class Details(Answer):
    """What was entered. An entry holds only what its part and action have."""

    soort: Annotated[str | Withheld, BASIC] = None
    begrotingsjaar: Annotated[int | Withheld, BASIC] = None
    schatting: Annotated[int | Withheld, DERIVABLE] = None
    bedrag: Annotated[int | Withheld, DERIVABLE] = None
    verschil: Annotated[int | Withheld, DERIVABLE] = None
    aanvrager: Annotated[str | Withheld, BASIC] = None
    # Null when nobody knew it yet.
    budgethouder: Annotated[str | None, BASIC] = None
    opdrachtnemer: Annotated[str | None, BASIC] = None
    begrotingsregel: Annotated[str | None, BASIC] = None
    betaald_uit: Annotated[str | None, BASIC] = None
    dag_van_toezegging: Annotated[Day, BASIC] = None
    dag_van_vastlegging: Annotated[Day, BASIC] = None
    addendum: Annotated[str | Withheld, BASIC] = None
    # Null when an approval has none.
    reden: Annotated[str | None, BASIC] = None
    # The text of the reason, which grip.names adds.
    toelichting: Annotated[str | Withheld, BASIC] = None
    # The identifier of what someone wrote with a request.
    toelichting_bij_aanvraag: Annotated[str | Withheld, BASIC] = None
    # A person that an expense is for, such as the one who follows a training.
    ten_gunste_van: Annotated[str | None, STAFFING] = None
    beslisser: Annotated[str | Withheld, BASIC] = None
    mandaat: Annotated[str | Withheld, BASIC] = None
    activiteit: Annotated[str | Withheld, BASIC] = None
    functie: Annotated[bool | Withheld, BASIC] = None
    jaren: Annotated[list[YearAmount] | Withheld, BASIC] = None
    perioden: Annotated[list[PeriodAmount] | Withheld, BASIC] = None


class Entry(Answer):
    id: Annotated[str, BASIC]
    volgnummer: Annotated[int, BASIC]
    dag: Annotated[str, BASIC, Field(json_schema_extra={"format": "date"})]
    handeling: Annotated[str, BASIC]
    onderdeel: Annotated[str, BASIC]
    # The entry that this one changes, corrects, withdraws or adds to.
    verwijst_naar: Annotated[str | Withheld, BASIC] = None
    claim: Annotated[str | Withheld, BASIC] = None
    begrotingsregel: Annotated[str | Withheld, BASIC] = None
    vastgelegd_door: Annotated[str, BASIC]
    rol: Annotated[str, BASIC]
    namens: Annotated[str, BASIC]
    bron: Annotated[str, BASIC]
    gegevens: Annotated[Details, BASIC]


def threads(grams: Sequence[Gram]) -> list[tuple[Gram, list[Gram]]]:
    """Each claim or budget line, with every fact about it in the order of recording."""
    roots: dict[str, str] = {}
    found: dict[str, tuple[Gram, list[Gram]]] = {}
    for gram in grams:
        root = roots[gram["refers_to"]] if gram.get("refers_to") else gram["id"]
        roots[gram["id"]] = root
        found.setdefault(root, (gram, []))[1].append(gram)
    return list(found.values())


def _years(gram: Gram) -> set[int]:
    fields = gram["fields"]
    named = {row["jaar"] for row in fields.get("jaren") or ()}
    years: set[int] = named | ({fields["begrotingsjaar"]} if "begrotingsjaar" in fields else set())
    return years


def years_of_claim(grams: Sequence[Gram], claim: str) -> list[int]:
    """Every year that a fact put this claim in. Which one counts now is for RegelHet to say."""
    found: set[int] = set()
    for root, facts in threads(grams):
        if root["basis"] == CLAIM and root["fields"].get("claim") == claim:
            found.update(*(_years(fact) for fact in facts if fact["basis"] == CLAIM))
    return sorted(found, reverse=True)


def _entry(gram: Gram, root: Gram, parts: dict[str, str]) -> Entry:
    fields = gram["fields"]
    if gram["fact"] == WITHDRAWAL:
        part = parts[gram["refers_to"]]
    elif gram["basis"] in PARTS:
        part = PARTS[gram["basis"]]
    else:
        raise UnclassifiedFieldError(gram["basis"])
    parts[gram["id"]] = part
    of_claim = root["basis"] == CLAIM
    identifier = "claim" if of_claim else "begrotingsregel"
    if gram["basis"] == REQUEST and "toelichting" in fields:
        # In the history that name is for the text of a reason.
        fields = {**fields, "toelichting_bij_aanvraag": fields["toelichting"]}
        del fields["toelichting"]
    left_out = {*ORIGIN, *ACT_DATES}
    if gram is root:
        left_out.add(identifier)
    entry = {
        "id": gram["id"],
        "volgnummer": gram["sequence"],
        "dag": gram["recorded_on"],
        "handeling": ACTIONS.get(gram["fact"], "vastlegging"),
        "onderdeel": part,
        identifier: root["fields"][identifier],
        **{name: fields[name] for name in ORIGIN},
        "gegevens": Details.model_validate({name: value for name, value in fields.items() if name not in left_out}),
    }
    if gram.get("refers_to"):
        entry["verwijst_naar"] = gram["refers_to"]
    return Entry.model_validate(entry)


def history(grams: Sequence[Gram], year: int) -> list[Entry]:
    """Everything about the claims and budget lines that a fact ever put in this year."""
    parts: dict[str, str] = {}
    entries: list[Entry] = []
    for root, facts in threads(grams):
        if year in set().union(*(_years(fact) for fact in facts)):
            entries.extend(_entry(fact, root, parts) for fact in facts)
    return sorted(entries, key=lambda entry: entry.volgnummer)
