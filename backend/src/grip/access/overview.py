"""What a reader sees of the overview of RegelHet (GDR 0019 and 0023).

RegelHet returns everything in one answer. Each field has a data class here, and a field that this
reader may not read is left out. Nothing is added up: a field is there as RegelHet gave it, or not at all.
"""

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from typing import Any

from grip.access import Access, DataClass, may_read

BASIC, FINANCIAL = DataClass.BASIC, DataClass.FINANCIAL
DERIVABLE, STAFFING = DataClass.DERIVABLE, DataClass.STAFFING

type Row = dict[str, Any]


class UnclassifiedFieldError(Exception):
    """RegelHet returned a field without a data class, or left one out."""


@dataclass(frozen=True)
class Situation:
    """What decides whether an amount of this year would show what one function costs."""

    # The planned amounts would show the only function line of the year.
    single_function_line: bool
    # The claims that may be about one function.
    function_claims: frozenset[str]
    # Those, and the assignments they are paid from: what is left of an assignment shows what was paid.
    function_amounts: frozenset[str]


def situation(overview: Row) -> Situation:
    # A line that is not in this year may be a function line of another year, so only a known other line is safe.
    other_lines = {row["begrotingsregel"] for row in overview["planning"]["regels"] if row["functie"] is False}
    safe = {row["claim"] for row in overview["claims"] if row["begrotingsregel"] in {None, *other_lines}}
    # The same for what is paid from an assignment: one that was withdrawn is not in the list, but may have been
    # on a function line. An assignment is never paid from another one, so one step is enough.
    unsafe = {
        row["claim"]
        for row in overview["claims"]
        if row["claim"] not in safe or (row["betaald_uit"] is not None and row["betaald_uit"] not in safe)
    }
    paid_from = {row["betaald_uit"] for row in overview["claims"] if row["claim"] in unsafe}
    return Situation(
        single_function_line=overview["functieregels_afgeschermd"] is not False,
        function_claims=frozenset(unsafe),
        function_amounts=frozenset(unsafe | paid_from),
    )


type Decide = Callable[[Situation, Row], DataClass]


@dataclass(frozen=True)
class Part:
    """An object, or a table of them. A row of which the class may not be read is left out as a whole."""

    fields: Mapping[str, DataClass | Decide | Part]
    row_class: Decide = lambda _situation, _row: BASIC


def planned(situation: Situation, _row: Row) -> DataClass:
    return DERIVABLE if situation.single_function_line else FINANCIAL


def from_claims(situation: Situation, _row: Row) -> DataClass:
    """A total with claims in it, or an amount of a claim that is about no function.

    With one claim that may be about a function, a total minus the other claims shows that one, and so does
    the total of today minus that of yesterday.
    """
    return DERIVABLE if situation.function_claims else FINANCIAL


def of_one_claim(situation: Situation, row: Row) -> DataClass:
    return STAFFING if row["claim"] in situation.function_amounts else from_claims(situation, row)


def of_the_claim(situation: Situation, row: Row) -> DataClass:
    return STAFFING if row["claim"] in situation.function_claims else BASIC


def of_the_line(_situation: Situation, row: Row) -> DataClass:
    return BASIC if row["functie"] is False else STAFFING


PERIODS = Part({"begin": BASIC, "eind": BASIC, "bedrag": of_one_claim})

OVERVIEW = Part(
    {
        "budget": FINANCIAL,
        "structureel_budget": FINANCIAL,
        "incidenteel_budget": FINANCIAL,
        "indicatief_budget": FINANCIAL,
        "vervalt_na_dit_jaar": FINANCIAL,
        "toekenningen": Part(
            {
                "toekenning": BASIC,
                "basis": BASIC,
                "incidenteel": BASIC,
                "einddatum": BASIC,
                "telt_mee": BASIC,
                "vervalt_na_dit_jaar": BASIC,
                "bedrag": FINANCIAL,
                "indicatief_bedrag": FINANCIAL,
            }
        ),
        "geclaimd": from_claims,
        "voorzien": from_claims,
        "beschikbaar": from_claims,
        "tekort": from_claims,
        "reden_ontbreekt": from_claims,
        "claims": Part(
            {
                "claim": BASIC,
                "soort": BASIC,
                "grondslag": BASIC,
                "telt_mee": BASIC,
                "aanvrager": BASIC,
                "budgethouder": BASIC,
                "opdrachtnemer": of_the_claim,
                "begrotingsregel": of_the_claim,
                "betaald_uit": BASIC,
                "dag_van_toezegging": BASIC,
                "dag_van_vastlegging": BASIC,
                "vastgelegd_na_het_jaar": BASIC,
                "opdracht_volgt_nog": BASIC,
                "bedrag": of_one_claim,
                "geclaimd": of_one_claim,
                "voorzien": of_one_claim,
                "uitgaven_boven_opdracht": of_one_claim,
            }
        ),
        # The shortfall of an earlier moment is history, and next to that of today it shows what one claim changed.
        "redenen": Part({"claim": BASIC, "reden": BASIC, "tekort": DERIVABLE, "geldt_tot_tekort": DERIVABLE}),
        "planning": Part(
            {
                "ingediend": DERIVABLE,
                "gepland": planned,
                "verschil_met_budget": planned,
                "geclaimd_zonder_regel": from_claims,
                "voorzien_zonder_regel": from_claims,
                "regels": Part(
                    {
                        "begrotingsregel": BASIC,
                        "activiteit": BASIC,
                        "functie": BASIC,
                        "reden": BASIC,
                        "huidig": FINANCIAL,
                        "ingediend": DERIVABLE,
                        "verschil": DERIVABLE,
                        "geclaimd": from_claims,
                        "voorzien": from_claims,
                    },
                    row_class=of_the_line,
                ),
                # An activity can have one function line, so none of its amounts is a total that hides one.
                "activiteiten": Part(
                    {
                        "activiteit": BASIC,
                        "ingediend": STAFFING,
                        "huidig": STAFFING,
                        "verschil": STAFFING,
                        "geclaimd": STAFFING,
                        "voorzien": STAFFING,
                    }
                ),
            }
        ),
        # RegelHet merges these until no total holds the amount of one function line.
        "functieregels_totaal": Part({"activiteiten": BASIC, "bedrag": FINANCIAL}),
        "functieregels_afgeschermd": BASIC,
        "prognose": Part(
            {
                "betaald_in_het_jaar": from_claims,
                "blijft_over": from_claims,
                "betaald_in_een_ander_jaar": from_claims,
                "niet_ingedeeld": from_claims,
                "te_veel_ingedeeld": from_claims,
                "bedrag_zonder_periode": from_claims,
                "claims_met_periode": Part(
                    {
                        "claim": BASIC,
                        "bedrag": of_one_claim,
                        "in_het_jaar": of_one_claim,
                        "in_een_ander_jaar": of_one_claim,
                        "niet_ingedeeld": of_one_claim,
                        "te_veel_ingedeeld": of_one_claim,
                        "perioden": PERIODS,
                    }
                ),
                "claims_zonder_periode": Part({"claim": BASIC, "bedrag": of_one_claim}),
                # RegelHet does not say here whether these claims of another year are on a function line.
                "bedrag_op_ander_budget": DERIVABLE,
                "claims_op_ander_budget": Part(
                    {
                        "claim": BASIC,
                        "begrotingsjaar": BASIC,
                        "in_het_jaar": STAFFING,
                        "perioden": Part({"begin": BASIC, "eind": BASIC, "bedrag": STAFFING}),
                    }
                ),
            }
        ),
    }
)

# Whoever may ask what a claim would do can ask it with an estimate of zero, and reads the totals of today. So these
# have the class of a year in which they would show what one function costs, in every year (GDR 0026).
PREVIEW = Part({"telt_mee": BASIC, "beschikbaar": DERIVABLE, "tekort": DERIVABLE, "reden_nodig": DERIVABLE})
# With the names that Grip adds. Nothing in the register is about what someone costs, so no fact changes a class.
REGISTER = Part(
    {
        "mandaten": Part(
            {
                "mandaat": BASIC,
                "functie": BASIC,
                "functie_naam": BASIC,
                "organisatie": BASIC,
                "organisatie_naam": BASIC,
                "maximum": FINANCIAL,
                "zelf_beslissen": BASIC,
                "vanaf": BASIC,
                "laatste_dag": BASIC,
                "geldt": BASIC,
            }
        ),
        "functievervullingen": Part(
            {
                "functievervulling": BASIC,
                "functie": BASIC,
                "functie_naam": BASIC,
                "persoon": BASIC,
                "persoon_naam": BASIC,
                "vanaf": BASIC,
                "laatste_dag": BASIC,
                "geldt": BASIC,
            }
        ),
    }
)
NO_YEAR = Situation(single_function_line=True, function_claims=frozenset(), function_amounts=frozenset())


def readable_overview(held: Collection[Access], overview: Row) -> Row:
    """The overview without what this reader may not read."""
    return readable(held, OVERVIEW, overview, situation(overview))


def readable_preview(held: Collection[Access], preview: Row) -> Row:
    """What a new claim would do, without what this reader may not read."""
    return readable(held, PREVIEW, preview, NO_YEAR)


def readable_register(held: Collection[Access], register: Row) -> Row:
    """The mandate register with its names, without what this reader may not read."""
    return readable(held, REGISTER, register, NO_YEAR)


def readable(held: Collection[Access], part: Part, row: Row, now: Situation, above: Row | None = None) -> Row:
    """What is left of an object of this shape for this reader. It has to have every field, and no other."""
    if row.keys() != part.fields.keys():
        raise UnclassifiedFieldError(", ".join(sorted(row.keys() ^ part.fields.keys())))
    answer: Row = {}
    # A period of a claim does not say of which one it is, so a class can also depend on the row above.
    known = {**(above or {}), **row}
    for name, field in part.fields.items():
        value = row[name]
        if isinstance(field, Part):
            if isinstance(value, list):
                rows = [entry for entry in value if may_read(held, field.row_class(now, entry))]
                answer[name] = [readable(held, field, entry, now, known) for entry in rows]
            else:
                answer[name] = None if value is None else readable(held, field, value, now, known)
        elif may_read(held, field if isinstance(field, DataClass) else field(now, known)):
            answer[name] = value
    return answer
