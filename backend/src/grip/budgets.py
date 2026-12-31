"""The budget of a year, read from RegelHet. Every answer holds only what the reader may read (GDR 0023).

The amounts are whole cents, as RegelHet gave them. A field that is missing from an answer is one that this
reader may not read.
"""

import re
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BeforeValidator, Field
from sqlalchemy.orm import Session

from grip.access import DataClass, Permission
from grip.access.overview import readable_overview
from grip.access.routes import Requires
from grip.access.texts import never_about_a_function, readable_history
from grip.answers import Answer, Withheld
from grip.db import Database
from grip.history import Entry, history, years_of_claim
from grip.names import add_names, add_reasons
from grip.regelhet.client import RegelHet
from grip.sessions import SignedIn

BASIC, FINANCIAL = DataClass.BASIC, DataClass.FINANCIAL
DERIVABLE, STAFFING = DataClass.DERIVABLE, DataClass.STAFFING

router = APIRouter()

type Reader = Annotated[SignedIn, Depends(Requires(Permission.READ_BUDGET))]
type HistoryReader = Annotated[SignedIn, Depends(Requires(Permission.READ_HISTORY))]


def four_digits(value: object) -> object:
    # int() also takes "+2027", "2_027", " 2027" and "2027.0", and a year has one address.
    if not isinstance(value, str) or re.fullmatch("[0-9]{4}", value) is None:
        raise ValueError("A year is written as four digits.")
    return value


type Year = Annotated[int, BeforeValidator(four_digits), Path(ge=2000, le=2100)]
# The data class of a field here is the lowest that it can have. In a year where an amount would show what one
# function costs, grip.access.overview gives it a higher one and leaves it out.
# Not a "type" alias, which the description of the API would list as a schema of its own.
Cents = int | Withheld
Day = Annotated[str | None, Field(json_schema_extra={"format": "date"})]


class Reason(Answer):
    claim: Annotated[str, BASIC]
    reden: Annotated[str, BASIC]
    toelichting: Annotated[str | Withheld, BASIC] = None
    tekort: Annotated[Cents, DERIVABLE] = None
    geldt_tot_tekort: Annotated[Cents, DERIVABLE] = None


class Budget(Answer):
    budget: Annotated[Cents, FINANCIAL] = None
    structureel_budget: Annotated[Cents, FINANCIAL] = None
    incidenteel_budget: Annotated[Cents, FINANCIAL] = None
    indicatief_budget: Annotated[Cents, FINANCIAL] = None
    vervalt_na_dit_jaar: Annotated[Cents, FINANCIAL] = None
    geclaimd: Annotated[Cents, FINANCIAL] = None
    voorzien: Annotated[Cents, FINANCIAL] = None
    beschikbaar: Annotated[Cents, FINANCIAL] = None
    tekort: Annotated[Cents, FINANCIAL] = None
    reden_ontbreekt: Annotated[bool | Withheld, FINANCIAL] = None
    redenen: Annotated[list[Reason], BASIC]


class Claim(Answer):
    claim: Annotated[str, BASIC]
    omschrijving: Annotated[str | Withheld, BASIC] = None
    soort: Annotated[str, BASIC]
    grondslag: Annotated[str, BASIC]
    telt_mee: Annotated[bool, BASIC]
    aanvrager: Annotated[str, BASIC]
    # Null as long as nobody knows them, such as with a request.
    budgethouder: Annotated[str | None, BASIC]
    opdrachtnemer: Annotated[str | None, BASIC] = None
    opdrachtnemer_naam: Annotated[str | Withheld, BASIC] = None
    begrotingsregel: Annotated[str | None, BASIC] = None
    betaald_uit: Annotated[str | None, BASIC]
    dag_van_toezegging: Annotated[Day, BASIC]
    dag_van_vastlegging: Annotated[Day, BASIC]
    vastgelegd_na_het_jaar: Annotated[bool, BASIC]
    opdracht_volgt_nog: Annotated[bool, BASIC]
    bedrag: Annotated[Cents, FINANCIAL] = None
    geclaimd: Annotated[Cents, FINANCIAL] = None
    voorzien: Annotated[Cents, FINANCIAL] = None
    uitgaven_boven_opdracht: Annotated[Cents, FINANCIAL] = None


class Grant(Answer):
    toekenning: Annotated[str, BASIC]
    omschrijving: Annotated[str | Withheld, BASIC] = None
    basis: Annotated[str, BASIC]
    incidenteel: Annotated[bool, BASIC]
    einddatum: Annotated[Day, BASIC]
    telt_mee: Annotated[bool, BASIC]
    vervalt_na_dit_jaar: Annotated[bool, BASIC]
    bedrag: Annotated[Cents, FINANCIAL] = None
    indicatief_bedrag: Annotated[Cents, FINANCIAL] = None


class BudgetLine(Answer):
    begrotingsregel: Annotated[str, BASIC]
    omschrijving: Annotated[str | Withheld, BASIC] = None
    activiteit: Annotated[str, BASIC]
    functie: Annotated[bool, BASIC]
    reden: Annotated[str | None, BASIC]
    huidig: Annotated[Cents, FINANCIAL] = None
    ingediend: Annotated[Cents, DERIVABLE] = None
    verschil: Annotated[Cents, DERIVABLE] = None
    geclaimd: Annotated[Cents, FINANCIAL] = None
    voorzien: Annotated[Cents, FINANCIAL] = None


class Activity(Answer):
    activiteit: Annotated[str, BASIC]
    ingediend: Annotated[Cents, STAFFING] = None
    huidig: Annotated[Cents, STAFFING] = None
    verschil: Annotated[Cents, STAFFING] = None
    geclaimd: Annotated[Cents, STAFFING] = None
    voorzien: Annotated[Cents, STAFFING] = None


class FunctionTotal(Answer):
    activiteiten: Annotated[list[str], BASIC]
    bedrag: Annotated[Cents, FINANCIAL] = None


class Planning(Answer):
    ingediend: Annotated[Cents, DERIVABLE] = None
    gepland: Annotated[Cents, FINANCIAL] = None
    verschil_met_budget: Annotated[Cents, FINANCIAL] = None
    geclaimd_zonder_regel: Annotated[Cents, FINANCIAL] = None
    voorzien_zonder_regel: Annotated[Cents, FINANCIAL] = None
    regels: Annotated[list[BudgetLine], BASIC]
    activiteiten: Annotated[list[Activity], BASIC]
    functieregels_totaal: Annotated[list[FunctionTotal], BASIC]
    functieregels_afgeschermd: Annotated[bool, BASIC]


class Period(Answer):
    begin: Annotated[str, BASIC, Field(json_schema_extra={"format": "date"})]
    eind: Annotated[str, BASIC, Field(json_schema_extra={"format": "date"})]
    bedrag: Annotated[Cents, FINANCIAL] = None


class Paid(Answer):
    claim: Annotated[str, BASIC]
    bedrag: Annotated[Cents, FINANCIAL] = None
    in_het_jaar: Annotated[Cents, FINANCIAL] = None
    in_een_ander_jaar: Annotated[Cents, FINANCIAL] = None
    niet_ingedeeld: Annotated[Cents, FINANCIAL] = None
    te_veel_ingedeeld: Annotated[Cents, FINANCIAL] = None
    perioden: Annotated[list[Period], BASIC]


class WithoutPeriod(Answer):
    claim: Annotated[str, BASIC]
    bedrag: Annotated[Cents, FINANCIAL] = None


class OtherPeriod(Answer):
    begin: Annotated[str, BASIC, Field(json_schema_extra={"format": "date"})]
    eind: Annotated[str, BASIC, Field(json_schema_extra={"format": "date"})]
    bedrag: Annotated[Cents, STAFFING] = None


class OtherBudget(Answer):
    claim: Annotated[str, BASIC]
    begrotingsjaar: Annotated[int, BASIC]
    in_het_jaar: Annotated[Cents, STAFFING] = None
    perioden: Annotated[list[OtherPeriod], BASIC]


class Forecast(Answer):
    betaald_in_het_jaar: Annotated[Cents, FINANCIAL] = None
    blijft_over: Annotated[Cents, FINANCIAL] = None
    betaald_in_een_ander_jaar: Annotated[Cents, FINANCIAL] = None
    niet_ingedeeld: Annotated[Cents, FINANCIAL] = None
    te_veel_ingedeeld: Annotated[Cents, FINANCIAL] = None
    bedrag_zonder_periode: Annotated[Cents, FINANCIAL] = None
    claims_met_periode: Annotated[list[Paid], BASIC]
    claims_zonder_periode: Annotated[list[WithoutPeriod], BASIC]
    bedrag_op_ander_budget: Annotated[Cents, DERIVABLE] = None
    claims_op_ander_budget: Annotated[list[OtherBudget], BASIC]


class ClaimDetail(Claim):
    begrotingsjaar: Annotated[int, BASIC]
    redenen: Annotated[list[Reason], BASIC]
    # Missing when the claim has no payment periods, or does not count.
    betaling: Annotated[Paid | Withheld, BASIC] = None


def overview_for(request: Request, reader: SignedIn, year: int, database: Session) -> dict[str, Any]:
    """The only way from RegelHet into an answer."""
    regelhet: RegelHet = request.app.state.regelhet
    readable = readable_overview(reader.access, regelhet.overview(year))
    # The facts after the overview, so they hold everything that the overview is about.
    add_names(database, reader.access, readable, never_about_a_function(regelhet.chronicle()))
    return readable


def pick[Part: Answer](model: type[Part], row: dict[str, Any]) -> Part:
    """The fields of this model that the row has."""
    return model.model_validate({name: value for name, value in row.items() if name in model.model_fields})


@router.get("/begrotingen/{jaar}", summary="Het budget van een jaar", response_model_exclude_unset=True)
def read_budget(jaar: Year, request: Request, reader: Reader, database: Database) -> Budget:
    return pick(Budget, overview_for(request, reader, jaar, database))


@router.get("/begrotingen/{jaar}/claims", summary="De claims op het budget", response_model_exclude_unset=True)
def read_claims(jaar: Year, request: Request, reader: Reader, database: Database) -> list[Claim]:
    return [Claim.model_validate(row) for row in overview_for(request, reader, jaar, database)["claims"]]


@router.get("/begrotingen/{jaar}/planning", summary="De planning van het budget", response_model_exclude_unset=True)
def read_planning(jaar: Year, request: Request, reader: Reader, database: Database) -> Planning:
    overview = overview_for(request, reader, jaar, database)
    totals = ("functieregels_totaal", "functieregels_afgeschermd")
    return Planning.model_validate({**overview["planning"], **{name: overview[name] for name in totals}})


@router.get("/begrotingen/{jaar}/toekenningen", summary="De toekenningen", response_model_exclude_unset=True)
def read_grants(jaar: Year, request: Request, reader: Reader, database: Database) -> list[Grant]:
    return [Grant.model_validate(row) for row in overview_for(request, reader, jaar, database)["toekenningen"]]


@router.get(
    "/begrotingen/{jaar}/prognose", summary="Wat er naar verwachting wordt betaald", response_model_exclude_unset=True
)
def read_forecast(jaar: Year, request: Request, reader: Reader, database: Database) -> Forecast:
    return Forecast.model_validate(overview_for(request, reader, jaar, database)["prognose"])


@router.get("/begrotingen/{jaar}/geschiedenis", summary="Wat er is vastgelegd", response_model_exclude_unset=True)
def read_history(jaar: Year, request: Request, reader: HistoryReader, database: Database) -> list[Entry]:
    regelhet: RegelHet = request.app.state.regelhet
    grams = regelhet.chronicle()
    others = never_about_a_function(grams)
    entries = readable_history(reader.access, history(grams, jaar), others)
    add_reasons(database, reader.access, entries, others)
    return entries


@router.get("/claims/{id}", summary="Een claim op het budget", response_model_exclude_unset=True)
def read_claim(id: str, request: Request, reader: Reader, database: Database) -> ClaimDetail:
    regelhet: RegelHet = request.app.state.regelhet
    # A claim is in the overview of one year. The facts say which years to look in.
    for year in years_of_claim(regelhet.chronicle(), id):
        overview = overview_for(request, reader, year, database)
        row = next((row for row in overview["claims"] if row["claim"] == id), None)
        if row is None:
            continue
        detail = {**row, "begrotingsjaar": year}
        detail["redenen"] = [reason for reason in overview["redenen"] if reason["claim"] == id]
        payment = next((paid for paid in overview["prognose"]["claims_met_periode"] if paid["claim"] == id), None)
        if payment is not None:
            detail["betaling"] = payment
        return ClaimDetail.model_validate(detail)
    raise HTTPException(404, "Deze opdracht of uitgave bestaat niet.")
