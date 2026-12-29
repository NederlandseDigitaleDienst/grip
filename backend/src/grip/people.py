"""The people of this instance and their roles."""

import logging
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from grip import roles
from grip.access import DataClass, Permission, Role
from grip.access.routes import Requires
from grip.db import Database
from grip.db.models import Organisation, Person, RoleChange, RoleGrant
from grip.refusals import refusal
from grip.regelhet.client import RegelHet
from grip.regelhet.errors import BusyError, KeyReusedError, RefusedError, RegelHetError
from grip.roles import DifferenceKind
from grip.sessions import SignedIn, as_signed_in, people_with_role, signed_in, usable_here

router = APIRouter()

MANAGES_PEOPLE = Requires(Permission.MANAGE_PEOPLE)
type Manager = Annotated[SignedIn, Depends(MANAGES_PEOPLE)]
# A request can finish a waiting change before it fails. So these speak of the role that was asked for, and never say
# that nothing changed.
NOT_GIVEN = "De gevraagde rol is niet gegeven."
NOT_YET_GIVEN = "De gevraagde rol is nog niet gegeven."
READY = "De wijziging staat klaar: stuur hetzelfde verzoek nog eens, dan maakt Grip haar af."
NOT_REPAIRED = "Deze persoon heeft deze rol al, maar een verschil is nog niet hersteld."
LATER = "Grip kan nu geen rol vastleggen. Probeer het straks opnieuw."
NOT_ALL_RECORDED = "Niet elke rol is vastgelegd. Vraag de verschillen opnieuw op."
LAST_ADMINISTRATOR = "Er moet een beheerder zijn die kan inloggen. Geef eerst iemand anders die rol."
NOT_COMPARED = "Grip kan nu niet nagaan welke rollen zijn vastgelegd. Probeer het straks opnieuw."

log = logging.getLogger(__name__)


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


class RoleDifference(BaseModel):
    roltoekenning: Annotated[str, DataClass.BASIC]
    persoon: Annotated[str, DataClass.BASIC]
    rol: Annotated[str, DataClass.BASIC]
    organisatie: Annotated[str, DataClass.BASIC]
    soort: Annotated[DifferenceKind, DataClass.BASIC]


class Repair(BaseModel):
    # By name, so nobody records in their own name a role that they did not look at.
    roltoekenningen: Annotated[list[uuid.UUID], Field(max_length=100)]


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
    regelhet: RegelHet = request.app.state.regelhet
    if database.get(Person, persoon) is None:
        raise HTTPException(404, "Deze persoon bestaat niet.")
    if database.get(Organisation, choice.organisatie) is None:
        raise HTTPException(400, "Deze organisatie bestaat niet.")
    usable = usable_here(request.app.state.settings.example_instance)
    try:
        with taking_a_turn(request, database) as changes:
            recorded = roles.catch_up(changes, regelhet, usable)
            change = decide(persoon, choice, request, changes, usable, roles.differences(changes, recorded))
            if change is not None:
                carry_out(changes, regelhet, change, choice, usable)
            with changes.begin():
                return read_person(changes, persoon)
    except RegelHetError as error:
        log.error("RegelHet failed: %s", type(error).__name__)
        after_failure(request, persoon, choice, None)
        # The person has the role, so all that can be left is a difference. Without RegelHet nobody can see that one.
        turns: roles.Turns = request.app.state.role_turns
        try:
            with turns.beside():
                recorded = roles.recorded_roles(regelhet)
        except BusyError as busy:
            raise HTTPException(503, NOT_COMPARED) from busy
        except RegelHetError:
            recorded = None
        return after_failure(request, persoon, choice, recorded)


def after_failure(
    request: Request, person: uuid.UUID, choice: RoleChoice, recorded: roles.Recorded | None
) -> PersonAnswer:
    """What the table says after RegelHet failed. It is only good when the person has the role and nothing is left."""
    with Session(request.app.state.engine, expire_on_commit=False) as database:
        with database.begin():
            MANAGES_PEOPLE(signed_in(request, database))
            changes = database.scalars(select(RoleChange).where(RoleChange.person_id == person)).all()
            has_it = is_choice(roles.current(database, person), choice)
            answer = read_person(database, person)
        differences = [] if recorded is None else roles.differences(database, recorded)
    if any(change.stopped_at is None and is_choice(change, choice) for change in changes):
        raise HTTPException(503, f"{NOT_REPAIRED if has_it else NOT_YET_GIVEN} {READY}")
    if not has_it:
        raise HTTPException(503, f"{NOT_GIVEN} {LATER}")
    if changes or concerns(differences, person):
        raise HTTPException(503, f"{NOT_REPAIRED} {LATER}")
    return answer


def concerns(differences: list[roles.Difference], person: uuid.UUID) -> bool:
    return any(entry.held.person == str(person) for entry in differences)


def is_choice(row: RoleGrant | RoleChange | None, choice: RoleChoice) -> bool:
    return row is not None and (row.role, row.organisation_id) == (choice.rol, choice.organisatie)


def read_person(database: Session, person: uuid.UUID) -> PersonAnswer:
    return as_answer(as_signed_in(database.execute(people_with_role().where(Person.id == person)).one()))


@contextmanager
def taking_a_turn(request: Request, database: Session) -> Generator[Session]:
    """Use only the session that this gives. That of the request ends here, because a turn needs a connection too."""
    database.commit()
    turns: roles.Turns = request.app.state.role_turns
    with turns.take() as changes:
        yield changes


def decide(
    person: uuid.UUID,
    choice: RoleChoice,
    request: Request,
    changes: Session,
    usable: ColumnElement[bool],
    differences: list[roles.Difference],
) -> RoleChange | None:
    """Check a new role and keep it as decided, or keep nothing when the person has it already."""
    with changes.begin():
        roles.lock_table(changes)
        # Again: while this request waited for its turn, the manager may have lost the role or the session.
        manager = MANAGES_PEOPLE(signed_in(request, changes))
        # When the facts say something else, giving the same role again puts it right.
        if is_choice(roles.current(changes, person), choice) and not concerns(differences, person):
            return None
        change = RoleChange(
            id=uuid.uuid4(),
            person_id=person,
            role=choice.rol,
            organisation_id=choice.organisatie,
            granted_at=changes.scalars(select(func.clock_timestamp())).one(),
            granted_by=manager.person_id,
            acting_role=manager.role,
            on_behalf_of=manager.organisation_id,
        )
        try:
            roles.try_out(changes, change, usable)
        except roles.LastAdministratorError as error:
            raise HTTPException(409, LAST_ADMINISTRATOR) from error
        changes.add(change)
    return change


def carry_out(
    changes: Session, regelhet: RegelHet, change: RoleChange, choice: RoleChoice, usable: ColumnElement[bool]
) -> None:
    try:
        roles.carry_out(changes, regelhet, change, usable)
    except (RefusedError, KeyReusedError) as error:
        # The answer tells who asked for it, so nothing has to stay behind.
        roles.drop(changes, regelhet, change)
        raise refused(error, without_the_change(changes, change.person_id, choice)) from error
    except roles.GiverError as error:
        roles.stop(changes, regelhet, change)
        outcome = without_the_change(changes, change.person_id, choice)
        raise HTTPException(403, f"Je mag geen rollen meer geven. {outcome}") from error
    except roles.LastAdministratorError as error:
        roles.stop(changes, regelhet, change)
        raise HTTPException(409, LAST_ADMINISTRATOR) from error


def without_the_change(changes: Session, person: uuid.UUID, choice: RoleChoice) -> str:
    """Giving the role that a person has already is a repair, so a failure does not mean that the role is missing."""
    with changes.begin():
        return NOT_REPAIRED if is_choice(roles.current(changes, person), choice) else NOT_GIVEN


@router.get("/rolverschillen", summary="Waar de rollen die gelden afwijken van wat er is vastgelegd")
def read_role_differences(_manager: Manager, request: Request, database: Database) -> list[RoleDifference]:
    with comparing(), taking_a_turn(request, database) as changes:
        return compared(changes, roles.recorded_roles(request.app.state.regelhet))


@router.post("/rolverschillen/herstel", summary="Leg rollen vast die gelden en niet zijn vastgelegd")
def record_roles(repair: Repair, _manager: Manager, request: Request, database: Database) -> list[RoleDifference]:
    regelhet: RegelHet = request.app.state.regelhet
    with comparing(), taking_a_turn(request, database) as changes:
        recorded = roles.catch_up(changes, regelhet, usable_here(request.app.state.settings.example_instance))
        with changes.begin():
            # Again, as in decide.
            manager = MANAGES_PEOPLE(signed_in(request, changes))
            rows = roles.current_rows(changes, RoleGrant.id.in_(repair.roltoekenningen))
        if {row.id for row in rows} != set(repair.roltoekenningen):
            raise HTTPException(400, "Dit kan Grip niet herstellen. Geef de persoon de rol die klopt.")
        roles.record_rows(regelhet, recorded, rows, manager)
        return compared(changes, recorded)


def compared(changes: Session, recorded: roles.Recorded) -> list[RoleDifference]:
    return [
        RoleDifference(
            roltoekenning=entry.grant,
            persoon=entry.held.person,
            rol=entry.held.role,
            organisatie=entry.held.organisation,
            soort=entry.kind,
        )
        for entry in roles.differences(changes, recorded)
    ]


@contextmanager
def comparing() -> Generator[None]:
    """Say what a failure of RegelHet means for the roles. The usual answer is about the budget."""
    try:
        yield
    except (RefusedError, KeyReusedError) as error:
        raise refused(error, NOT_ALL_RECORDED) from error
    except RegelHetError as error:
        log.error("RegelHet failed: %s", type(error).__name__)
        raise HTTPException(503, NOT_COMPARED) from error


def refused(error: RefusedError | KeyReusedError, outcome: str) -> HTTPException:
    """The usual answer says that nothing was recorded, and here something else can have been recorded before."""
    log.error("RegelHet refused a role: %s", type(error).__name__)
    if isinstance(error, RefusedError):
        return HTTPException(400, refusal(error.rule, outcome))
    # The key is one of Grip itself, so there is nothing to say about it.
    return HTTPException(409, f"Dit is geweigerd. {outcome}")
