"""The requests for an expense, and who has to do something about them (GDR 0037)."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import Field
from sqlalchemy.orm import Session

from grip.access import DataClass, Permission, may_do
from grip.access.overview import Row
from grip.access.requests import readable_request, reads_every_class
from grip.access.routes import Requires
from grip.access.texts import never_about_a_function
from grip.answers import Answer, Withheld
from grip.db import Database
from grip.db.models import RoleGrant
from grip.names import with_request_names
from grip.regelhet.client import RegelHet
from grip.sessions import SignedIn, people_with_roles

BASIC, FINANCIAL = DataClass.BASIC, DataClass.FINANCIAL
DERIVABLE, STAFFING = DataClass.DERIVABLE, DataClass.STAFFING

router = APIRouter()

type Reader = Annotated[SignedIn, Depends(Requires(Permission.READ_BUDGET))]
type Standing = Literal["wacht_op_toewijzing", "wacht_op_besluit", "goedgekeurd", "afgewezen"]
Day = Annotated[str, Field(json_schema_extra={"format": "date"})]
# Null when there is none or when it was removed. It is missing when this reader may not read it.
Name = str | None


class Authorised(Answer):
    persoon: Annotated[str, BASIC]
    persoon_naam: Annotated[Name, BASIC]
    mandaat: Annotated[str, BASIC]
    functie_naam: Annotated[Name, BASIC]
    organisatie_naam: Annotated[Name, BASIC]


class Decision(Answer):
    dag: Annotated[Day, BASIC]
    beslisser: Annotated[str, BASIC]
    beslisser_naam: Annotated[Name, BASIC]
    mandaat: Annotated[str, BASIC]
    reden: Annotated[str | None, BASIC]
    reden_tekst: Annotated[Name, BASIC] = None
    eigen_aanvraag: Annotated[bool, BASIC]
    # In the year of the request, at the moment of the decision.
    beschikbaar: Annotated[int | Withheld, DERIVABLE] = None


# The data class of a field is the lowest that it can have. See grip.access.requests.
class ExpenseRequest(Answer):
    claim: Annotated[str, BASIC]
    begrotingsjaar: Annotated[int, BASIC]
    bedrag: Annotated[int | Withheld, FINANCIAL] = None
    omschrijving: Annotated[Name, BASIC] = None
    aanvrager: Annotated[str, BASIC]
    aanvrager_naam: Annotated[Name, BASIC]
    # The one colleague who benefits, if there is one. Whoever assigns or decides reads it at every level.
    ten_gunste_van: Annotated[str | None, STAFFING] = None
    ten_gunste_van_naam: Annotated[Name, STAFFING] = None
    toelichting: Annotated[str, BASIC]
    toelichting_tekst: Annotated[Name, BASIC] = None
    begrotingsregel: Annotated[str | None, BASIC] = None
    begrotingsregel_naam: Annotated[Name, BASIC] = None
    # Null as long as nobody knows it.
    opdrachtnemer: Annotated[str | None, BASIC] = None
    opdrachtnemer_naam: Annotated[Name, BASIC] = None
    betaald_uit: Annotated[str | None, BASIC]
    betaald_uit_naam: Annotated[Name, BASIC] = None
    dag_van_aanvraag: Annotated[Day, BASIC]
    stand: Annotated[Standing, BASIC]
    beslisser: Annotated[str | None, BASIC]
    beslisser_naam: Annotated[Name, BASIC]
    # Who may decide on it today, and with which mandate. Someone with two of them is in it twice. Only whoever assigns
    # or decides reads it.
    bevoegden: Annotated[list[Authorised] | Withheld, BASIC] = None
    besluit: Annotated[Decision | None, BASIC]
    # Whether the reader has to decide on it, or to assign it.
    wacht_op_jou: Annotated[bool, BASIC]


class Colleague(Answer):
    id: Annotated[uuid.UUID, BASIC]
    naam: Annotated[Name, BASIC]


def assigns(reader: SignedIn) -> bool:
    return may_do(reader.access, Permission.RECORD_BUDGET)


def decides(reader: SignedIn, request: Row) -> bool:
    """Whether it was assigned to this reader. After a decision it is who took it."""
    return bool(request["beslisser"] == str(reader.person_id))


def waits_for(reader: SignedIn, request: Row) -> bool:
    if request["stand"] == "wacht_op_toewijzing":
        return assigns(reader)
    return decides(reader, request) if request["stand"] == "wacht_op_besluit" else False


@router.get("/aanvragen", summary="De aanvragen en hoe ze ervoor staan", response_model_exclude_unset=True)
def read_requests(request: Request, reader: Reader, database: Database) -> list[ExpenseRequest]:
    regelhet: RegelHet = request.app.state.regelhet
    # RegelHet can take a while, and others need the connection. After this the session cannot be used any more.
    database.commit()
    given = regelhet.requests()
    if not given:
        return []
    grams = regelhet.chronicle()
    years = set[int]() if reads_every_class(reader.access) else {row["begrotingsjaar"] for row in given}
    overviews = {year: regelhet.overview(year) for year in sorted(years)}
    others = never_about_a_function(grams)
    with Session(request.app.state.engine) as names:
        named = with_request_names(names, given, grams)
    return [
        ExpenseRequest.model_validate(
            readable_request(
                reader.access,
                {**row, "wacht_op_jou": waits_for(reader, row)},
                overviews.get(row["begrotingsjaar"]),
                others,
                judges=assigns(reader) or decides(reader, row),
            )
        )
        for row in named
    ]


@router.get(
    "/aanvragen/collegas",
    summary="De mensen voor wie een uitgave kan zijn",
    dependencies=[Depends(Requires(Permission.REQUEST_EXPENSE))],
)
def read_colleagues(database: Database) -> list[Colleague]:
    return [
        Colleague(id=one.person_id, naam=one.name) for one in people_with_roles(database, RoleGrant.id.is_not(None))
    ]
