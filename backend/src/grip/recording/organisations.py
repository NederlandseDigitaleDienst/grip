"""The organisations that a fact can name, such as the contractor of a claim."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select

from grip.access import DataClass, Permission
from grip.access.routes import Requires
from grip.answers import Answer
from grip.db import Database
from grip.db.models import Organisation

router = APIRouter()


# Every role gets the list. Which claim names an organisation has a class of its own (GDR 0031).
class KnownOrganisation(Answer):
    id: Annotated[uuid.UUID, DataClass.BASIC]
    naam: Annotated[str, DataClass.BASIC]


@router.get(
    "/organisaties",
    summary="De organisaties om uit te kiezen bij het vastleggen",
    dependencies=[Depends(Requires(Permission.READ_BUDGET))],
)
def read_organisations(database: Database) -> list[KnownOrganisation]:
    rows = database.execute(select(Organisation.id, Organisation.name).order_by(Organisation.name, Organisation.id))
    return [KnownOrganisation(id=identifier, naam=name) for identifier, name in rows]
