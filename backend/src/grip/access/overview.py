"""What a reader sees of the overview of RegelHet (GDR 0019 and 0023).

RegelHet returns everything in one answer. Each field has a data class here, and a field that this
reader may not read is left out. Nothing is added up: a field is there as RegelHet gave it, or not at all.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from grip.access import DataClass, Role, may_read

BASIC, FINANCIAL, STAFFING = DataClass.BASIC, DataClass.FINANCIAL, DataClass.STAFFING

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
    return Situation(
        single_function_line=overview["functieregels_afgeschermd"] is not False,
        function_claims=frozenset(unsafe),
    )


type Decide = Callable[[Situation, Row], DataClass]


@dataclass(frozen=True)
class Part:
    """An object, or a table of them. A row of which the class may not be read is left out as a whole."""

    fields: Mapping[str, DataClass | Decide | Part]
    row_class: Decide = lambda _situation, _row: BASIC


def planned(situation: Situation, _row: Row) -> DataClass:
    return STAFFING if situation.single_function_line else FINANCIAL


def from_claims(situation: Situation, _row: Row) -> DataClass:
    """An amount of a claim, or a total with claims in it.

    With one claim that may be about a function, a total minus the other claims shows that one, and so does
    the total of today minus that of yesterday.
    """
    return STAFFING if situation.function_claims else FINANCIAL


def of_the_claim(situation: Situation, row: Row) -> DataClass:
    return STAFFING if row["claim"] in situation.function_claims else BASIC


def of_the_line(_situation: Situation, row: Row) -> DataClass:
    return BASIC if row["functie"] is False else STAFFING


PERIODS = Part({"begin": BASIC, "eind": BASIC, "bedrag": from_claims})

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
                "bedrag": from_claims,
                "geclaimd": from_claims,
                "voorzien": from_claims,
                "uitgaven_boven_opdracht": from_claims,
            }
        ),
        # The shortfall of an earlier moment is history, and next to that of today it shows what one claim changed.
        "redenen": Part({"claim": BASIC, "reden": BASIC, "tekort": STAFFING, "geldt_tot_tekort": STAFFING}),
        "planning": Part(
            {
                "ingediend": STAFFING,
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
                        "ingediend": STAFFING,
                        "verschil": STAFFING,
                        "geclaimd": from_claims,
                        "voorzien": from_claims,
                    },
                    row_class=of_the_line,
                ),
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
                        "bedrag": from_claims,
                        "in_het_jaar": from_claims,
                        "in_een_ander_jaar": from_claims,
                        "niet_ingedeeld": from_claims,
                        "te_veel_ingedeeld": from_claims,
                        "perioden": PERIODS,
                    }
                ),
                "claims_zonder_periode": Part({"claim": BASIC, "bedrag": from_claims}),
                # RegelHet does not say here whether these claims of another year are on a function line.
                "bedrag_op_ander_budget": STAFFING,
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
PREVIEW = Part({"telt_mee": BASIC, "beschikbaar": STAFFING, "tekort": STAFFING, "reden_nodig": STAFFING})
NO_YEAR = Situation(single_function_line=True, function_claims=frozenset())


def readable_overview(role: Role | None, overview: Row) -> Row:
    """The overview without what this role may not read."""
    return _readable(role, OVERVIEW, overview, situation(overview))


def readable_preview(role: Role | None, preview: Row) -> Row:
    """What a new claim would do, without what this role may not read."""
    return _readable(role, PREVIEW, preview, NO_YEAR)


def _readable(role: Role | None, part: Part, row: Row, now: Situation) -> Row:
    if row.keys() != part.fields.keys():
        raise UnclassifiedFieldError(", ".join(sorted(row.keys() ^ part.fields.keys())))
    answer: Row = {}
    for name, field in part.fields.items():
        value = row[name]
        if isinstance(field, Part):
            if isinstance(value, list):
                rows = [entry for entry in value if may_read(role, field.row_class(now, entry))]
                answer[name] = [_readable(role, field, entry, now) for entry in rows]
            else:
                answer[name] = _readable(role, field, value, now)
        elif may_read(role, field if isinstance(field, DataClass) else field(now, row)):
            answer[name] = value
    return answer
