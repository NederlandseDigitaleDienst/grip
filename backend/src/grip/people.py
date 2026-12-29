"""The people of this instance and their roles."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select, text

from grip.access import DataClass, Permission, Role
from grip.access.routes import Requires
from grip.db import Database
from grip.db.models import Organisation, Person, RoleGrant, SignInMethod
from grip.sessions import SignedIn, as_signed_in, people_with_role, signed_in, usable_here

router = APIRouter()

MANAGES_PEOPLE = Requires(Permission.MANAGE_PEOPLE)
type Manager = Annotated[SignedIn, Depends(MANAGES_PEOPLE)]


class OrganisationAnswer(BaseModel):
    id: Annotated[uuid.UUID, DataClass.BASIC]
    naam: Annotated[str, DataClass.BASIC]


class PersonAnswer(BaseModel):
    id: Annotated[uuid.UUID, DataClass.BASIC]
    # Empty after the name was removed.
    naam: Annotated[str | None, DataClass.BASIC]
    # Empty for someone who has no role yet.
    rol: Annotated[Role | None, DataClass.BASIC]
    organisatie: Annotated[OrganisationAnswer | None, DataClass.BASIC]


class RoleChoice(BaseModel):
    rol: Role
    # On whose behalf the person acts in this role.
    organisatie: uuid.UUID


def as_answer(person: SignedIn) -> PersonAnswer:
    organisation = None
    if person.organisation_id is not None and person.organisation is not None:
        organisation = OrganisationAnswer(id=person.organisation_id, naam=person.organisation)
    return PersonAnswer(id=person.person_id, naam=person.name, rol=person.role, organisatie=organisation)


@router.get("/personen", summary="De personen van deze omgeving met hun rol")
def read_people(_manager: Manager, database: Database) -> list[PersonAnswer]:
    rows = database.execute(people_with_role().order_by(Person.name, Person.id))
    return [as_answer(as_signed_in(row)) for row in rows]


@router.put("/personen/{persoon}/rol", summary="Geef een persoon een rol")
def give_role(
    persoon: uuid.UUID, choice: RoleChoice, request: Request, _manager: Manager, database: Database
) -> PersonAnswer:
    # One change at a time, so two administrators cannot take the role from each other at the same moment.
    database.execute(text("LOCK TABLE roltoekenning IN SHARE ROW EXCLUSIVE MODE"))
    # Again: while this request waited for the lock, the manager may have lost the role or the session.
    manager = MANAGES_PEOPLE(signed_in(request, database))
    if database.get(Person, persoon) is None:
        raise HTTPException(404, "Deze persoon bestaat niet.")
    if database.get(Organisation, choice.organisatie) is None:
        raise HTTPException(400, "Deze organisatie bestaat niet.")
    holds = RoleGrant.granted_until.is_(None)
    current = database.scalar(select(RoleGrant).where(RoleGrant.person_id == persoon, holds))
    if current is None or (current.role, current.organisation_id) != (choice.rol, choice.organisatie):
        # Not now(): that is when this request started, which can be before the role that it ends.
        moment = database.scalars(select(func.clock_timestamp())).one()
        if current is not None:
            moment = max(moment, current.granted_from)
            current.granted_until = moment
            database.flush()
        database.add(
            RoleGrant(
                person_id=persoon,
                role=choice.rol,
                organisation_id=choice.organisatie,
                granted_from=moment,
                granted_by=manager.person_id,
            )
        )
        database.flush()
        # Someone who cannot sign in here cannot give the role back, so that one does not count.
        administrators = (
            select(RoleGrant.id)
            .join(SignInMethod, SignInMethod.person_id == RoleGrant.person_id)
            .where(RoleGrant.role == Role.ADMINISTRATOR, holds, usable_here(request))
        )
        if database.scalar(administrators.limit(1)) is None:
            raise HTTPException(409, "Er moet een beheerder zijn die kan inloggen. Geef eerst iemand anders die rol.")
    return as_answer(as_signed_in(database.execute(people_with_role().where(Person.id == persoon)).one()))
