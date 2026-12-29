"""The people of this instance and their roles."""

import logging
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from grip import roles
from grip.access import BudgetLevel, DataClass, Permission, Role
from grip.access.routes import Requires
from grip.db import Database
from grip.db.models import Organisation, Person, RoleChange, RoleGrant
from grip.refusals import refusal
from grip.regelhet.client import RegelHet
from grip.regelhet.errors import BusyError, KeyReusedError, RefusedError, RegelHetError
from grip.roles import DifferenceKind
from grip.sessions import SignedIn, people_with_roles, signed_in, usable_here

router = APIRouter()

MANAGES_PEOPLE = Requires(Permission.MANAGE_PEOPLE)
type Manager = Annotated[SignedIn, Depends(MANAGES_PEOPLE)]
# A request can finish a waiting change before it fails. So these speak of the role that was asked about, and never say
# that nothing changed.
NOT_GIVEN = "De gevraagde rol is niet gegeven."
NOT_YET_GIVEN = "De gevraagde rol is nog niet gegeven."
NOT_REPAIRED = "Deze persoon heeft deze rol al, maar een verschil is nog niet hersteld."
OTHER_LEVEL = "Deze persoon heeft deze rol al, en ziet een ander deel van het budget. Beëindig die rol eerst."
NOT_ENDED = "De rol is niet beëindigd."
NOT_YET_ENDED = "De rol is nog niet beëindigd."
ENDED_WITH_A_DIFFERENCE = "De rol geldt niet meer, maar een verschil is nog niet hersteld."
READY = "De wijziging staat klaar: stuur hetzelfde verzoek nog eens, dan maakt Grip haar af."
LATER = "Grip kan dit nu niet vastleggen. Probeer het straks opnieuw."
NO_LONGER_ALLOWED = "Je mag geen rollen meer geven of beëindigen."
NOT_ALL_RECORDED = "Niet elk verschil is hersteld. Vraag de verschillen opnieuw op."
NOT_REPAIRABLE = "Dit kan Grip niet herstellen. Beëindig de rol, of geef haar opnieuw."
LAST_ADMINISTRATOR = "Er moet een beheerder zijn die kan inloggen. Geef eerst iemand anders die rol."
NOT_COMPARED = "Grip kan nu niet nagaan welke rollen zijn vastgelegd. Probeer het straks opnieuw."

log = logging.getLogger(__name__)


class OrganisationAnswer(BaseModel):
    id: Annotated[uuid.UUID, DataClass.BASIC]
    naam: Annotated[str, DataClass.BASIC]


class RoleAnswer(BaseModel):
    # What ends this role again.
    id: Annotated[uuid.UUID, DataClass.BASIC]
    rol: Annotated[Role, DataClass.BASIC]
    budgetinzage: Annotated[BudgetLevel, DataClass.BASIC]
    organisatie: Annotated[OrganisationAnswer, DataClass.BASIC]


class PersonAnswer(BaseModel):
    id: Annotated[uuid.UUID, DataClass.BASIC]
    # Empty after the name was removed.
    naam: Annotated[str | None, DataClass.BASIC]
    # The earliest first. Empty for someone who has no role.
    rollen: Annotated[list[RoleAnswer], DataClass.BASIC]


class RoleChoice(BaseModel):
    rol: Role
    # How much of the budget the person sees with this role.
    budgetinzage: BudgetLevel
    # On whose behalf the person acts in this role.
    organisatie: uuid.UUID

    @model_validator(mode="after")
    def an_administrator_sees_everything(self) -> RoleChoice:
        if self.rol is Role.ADMINISTRATOR and self.budgetinzage is not BudgetLevel.ALL:
            raise ValueError("An administrator sees the whole budget.")
        return self


class RoleDifference(BaseModel):
    roltoekenning: Annotated[str, DataClass.BASIC]
    persoon: Annotated[str, DataClass.BASIC]
    rol: Annotated[str, DataClass.BASIC]
    budgetinzage: Annotated[str, DataClass.BASIC]
    organisatie: Annotated[str, DataClass.BASIC]
    soort: Annotated[DifferenceKind, DataClass.BASIC]
    # Whether what is ready or was stopped ends the role, instead of giving it.
    beeindiging: Annotated[bool, DataClass.BASIC]


class Repair(BaseModel):
    # By name, so nobody records in their own name a role that they did not look at.
    roltoekenningen: Annotated[list[uuid.UUID], Field(max_length=100)]


@dataclass(frozen=True)
class Giving:
    """The question to give someone a role."""

    person: uuid.UUID
    choice: RoleChoice
    not_yet = NOT_YET_GIVEN

    def current(self, database: Session) -> RoleGrant | None:
        """The same role on behalf of the same organisation. It can show another part of the budget."""
        return roles.current(database, self.person, self.choice.rol, self.choice.organisatie)

    def is_done(self, database: Session) -> bool:
        row = self.current(database)
        return row is not None and row.level == self.choice.budgetinzage

    def is_about(self, change: RoleChange) -> bool:
        role = (change.person_id, change.role, change.organisation_id)
        return role == (self.person, self.choice.rol, self.choice.organisatie)

    def is_kept_as(self, change: RoleChange) -> bool:
        return self.is_about(change) and change.ends is None and change.level == self.choice.budgetinzage

    def is_right(self, database: Session, differences: list[roles.Difference]) -> bool:
        """Whether the facts say too that the person has this role. Giving it again puts that right."""
        row = self.current(database)
        wrong = (DifferenceKind.UNRECORDED, DifferenceKind.DEVIATING)
        return row is None or not any(one.grant == str(row.id) and one.kind in wrong for one in differences)

    def change(self, database: Session, differences: list[roles.Difference]) -> RoleChange | None:
        if self.is_done(database) and self.is_right(database, differences):
            return None
        if self.current(database) is not None and not self.is_done(database):
            # Both at the same time would show the widest, and that can be the opposite of what was meant.
            raise HTTPException(409, OTHER_LEVEL)
        return RoleChange(
            id=uuid.uuid4(),
            person_id=self.person,
            role=self.choice.rol,
            level=self.choice.budgetinzage,
            organisation_id=self.choice.organisatie,
        )

    def failed(self, database: Session) -> str:
        return NOT_REPAIRED if self.is_done(database) else NOT_GIVEN


@dataclass(frozen=True)
class Ending:
    """The question to end a role that someone has."""

    person: uuid.UUID
    grant: uuid.UUID
    not_yet = NOT_YET_ENDED

    def is_done(self, database: Session) -> bool:
        return database.get_one(RoleGrant, self.grant, populate_existing=True).granted_until is not None

    def is_about(self, change: RoleChange) -> bool:
        return change.ends == self.grant

    def is_kept_as(self, change: RoleChange) -> bool:
        return self.is_about(change)

    def is_right(self, _database: Session, _differences: list[roles.Difference]) -> bool:
        # Ending it again changes nothing. A person looks at what the facts say, in the list of differences.
        return True

    def change(self, database: Session, _differences: list[roles.Difference]) -> RoleChange | None:
        if self.is_done(database):
            return None
        row = database.get_one(RoleGrant, self.grant)
        return RoleChange(
            id=uuid.uuid4(),
            person_id=row.person_id,
            role=row.role,
            level=row.level,
            organisation_id=row.organisation_id,
            ends=row.id,
        )

    def failed(self, database: Session) -> str:
        return ENDED_WITH_A_DIFFERENCE if self.is_done(database) else NOT_ENDED


type Question = Giving | Ending


def as_answer(person: SignedIn) -> PersonAnswer:
    held = [
        RoleAnswer(
            id=one.grant_id,
            rol=one.access.role,
            budgetinzage=one.access.level,
            organisatie=OrganisationAnswer(id=one.organisation_id, naam=one.organisation),
        )
        for one in person.held
    ]
    return PersonAnswer(id=person.person_id, naam=person.name, rollen=held)


@router.get("/personen", summary="De personen van deze omgeving met hun rollen")
def read_people(_manager: Manager, database: Database) -> list[PersonAnswer]:
    return [as_answer(person) for person in people_with_roles(database)]


@router.post(
    "/personen/{persoon}/rollen",
    summary="Geef een persoon een rol erbij",
    description="Een rol die de persoon al heeft, komt er niet nog eens bij. Hetzelfde verzoek kan dus opnieuw.",
)
def give_role(
    persoon: uuid.UUID, choice: RoleChoice, request: Request, _manager: Manager, database: Database
) -> PersonAnswer:
    if database.get(Person, persoon) is None:
        raise HTTPException(404, "Deze persoon bestaat niet.")
    if database.get(Organisation, choice.organisatie) is None:
        raise HTTPException(400, "Deze organisatie bestaat niet.")
    return change_role(request, database, Giving(persoon, choice))


@router.delete(
    "/personen/{persoon}/rollen/{roltoekenning}",
    summary="Beëindig een rol van een persoon",
    description="De andere rollen van de persoon blijven. Een rol die al is beëindigd, blijft dat.",
)
def end_role(
    persoon: uuid.UUID, roltoekenning: uuid.UUID, request: Request, _manager: Manager, database: Database
) -> PersonAnswer:
    grant = database.get(RoleGrant, roltoekenning)
    if grant is None or grant.person_id != persoon:
        raise HTTPException(404, "Deze persoon heeft deze rol nooit gehad.")
    return change_role(request, database, Ending(persoon, roltoekenning))


def change_role(request: Request, database: Session, question: Question) -> PersonAnswer:
    regelhet: RegelHet = request.app.state.regelhet
    usable = usable_here(request.app.state.settings.example_instance)
    try:
        with taking_a_turn(request, database) as changes:
            recorded = roles.catch_up(changes, regelhet, usable)
            change = decide(question, request, changes, usable, roles.differences(changes, recorded))
            if change is not None:
                carry_out(changes, regelhet, change, question, recorded, usable)
            with changes.begin():
                return read_person(changes, question.person)
    except RegelHetError as error:
        log.error("RegelHet failed: %s", type(error).__name__)
        after_failure(request, question)
        # What was asked for is so, and all that can be left is a difference. Without RegelHet nobody can see that one.
        turns: roles.Turns = request.app.state.role_turns
        try:
            with turns.beside():
                recorded = roles.recorded_roles(regelhet)
        except BusyError as busy:
            raise HTTPException(503, NOT_COMPARED) from busy
        except RegelHetError:
            # Only the facts can say whether what was stopped is recorded.
            return after_failure(request, question, may_be_stopped=False)
        return after_failure(request, question, recorded)


def after_failure(
    request: Request, question: Question, recorded: roles.Recorded | None = None, *, may_be_stopped: bool = True
) -> PersonAnswer:
    """What the table says after RegelHet failed. It is only good when it is as asked and nothing is left."""
    with Session(request.app.state.engine, expire_on_commit=False) as database:
        with database.begin():
            MANAGES_PEOPLE(signed_in(request, database))
            changes = [change for change in database.scalars(select(RoleChange)) if question.is_about(change)]
            done, failed = question.is_done(database), question.failed(database)
            answer = read_person(database, question.person)
        differences = [] if recorded is None else roles.differences(database, recorded)
        with database.begin():
            right = question.is_right(database, differences)
    waiting = [change for change in changes if change.stopped_at is None]
    if any(question.is_kept_as(change) for change in waiting):
        raise HTTPException(503, f"{failed if done else question.not_yet} {READY}")
    if not done or waiting or (changes and not may_be_stopped) or not right:
        raise HTTPException(503, f"{failed} {LATER}")
    return answer


def read_person(database: Session, person: uuid.UUID) -> PersonAnswer:
    [found] = people_with_roles(database, Person.id == person)
    return as_answer(found)


@contextmanager
def taking_a_turn(request: Request, database: Session) -> Generator[Session]:
    """Use only the session that this gives. That of the request ends here, because a turn needs a connection too."""
    database.commit()
    turns: roles.Turns = request.app.state.role_turns
    with turns.take() as changes:
        yield changes


def decide(
    question: Question,
    request: Request,
    changes: Session,
    usable: ColumnElement[bool],
    differences: list[roles.Difference],
) -> RoleChange | None:
    """Check a change and keep it as decided, or keep nothing when it is so already."""
    with changes.begin():
        roles.lock_table(changes)
        # Again: while this request waited for its turn, the manager may have lost the role or the session.
        manager = MANAGES_PEOPLE(signed_in(request, changes))
        change = question.change(changes, differences)
        if change is None:
            return None
        acting = manager.acts_as(Permission.MANAGE_PEOPLE)
        change.decided_at = changes.scalars(select(func.clock_timestamp())).one()
        change.decided_by = manager.person_id
        change.acting_role = acting.access.role
        change.on_behalf_of = acting.organisation_id
        try:
            roles.try_out(changes, change, usable)
        except roles.LastAdministratorError as error:
            raise HTTPException(409, LAST_ADMINISTRATOR) from error
        changes.add(change)
    return change


def carry_out(
    changes: Session,
    regelhet: RegelHet,
    change: RoleChange,
    question: Question,
    recorded: roles.Recorded,
    usable: ColumnElement[bool],
) -> None:
    try:
        roles.carry_out(changes, regelhet, change, recorded, usable)
    except (RefusedError, KeyReusedError) as error:
        # The answer tells who asked for it, so nothing has to stay behind.
        roles.drop(changes, regelhet, change)
        raise refused(error, outcome(changes, question)) from error
    except roles.GiverError as error:
        roles.stop(changes, regelhet, change)
        raise HTTPException(403, f"{NO_LONGER_ALLOWED} {outcome(changes, question)}") from error
    except roles.LastAdministratorError as error:
        roles.stop(changes, regelhet, change)
        raise HTTPException(409, LAST_ADMINISTRATOR) from error


def outcome(changes: Session, question: Question) -> str:
    with changes.begin():
        return question.failed(changes)


@router.get("/rolverschillen", summary="Waar de rollen die gelden afwijken van wat er is vastgelegd")
def read_role_differences(_manager: Manager, request: Request, database: Database) -> list[RoleDifference]:
    with comparing(), taking_a_turn(request, database) as changes:
        return compared(changes, roles.recorded_roles(request.app.state.regelhet))


@router.post("/rolverschillen/herstel", summary="Leg vast wat er geldt, en laat vervallen wat is gestopt")
def repair_roles(repair: Repair, _manager: Manager, request: Request, database: Database) -> list[RoleDifference]:
    regelhet: RegelHet = request.app.state.regelhet
    with comparing(), taking_a_turn(request, database) as changes:
        recorded = roles.catch_up(changes, regelhet, usable_here(request.app.state.settings.example_instance))
        with changes.begin():
            # Again, as in decide.
            manager = MANAGES_PEOPLE(signed_in(request, changes))
        kinds = {entry.grant: entry.kind for entry in roles.differences(changes, recorded)}
        for grant in map(str, repair.roltoekenningen):
            # Recorded and without a difference is fine, because someone can send this again.
            if kinds.get(grant, None if grant in recorded else DifferenceKind.DEVIATING) is DifferenceKind.DEVIATING:
                raise HTTPException(400, NOT_REPAIRABLE)
        roles.repair(changes, regelhet, recorded, repair.roltoekenningen, manager)
        return compared(changes, recorded)


def compared(changes: Session, recorded: roles.Recorded) -> list[RoleDifference]:
    return [
        RoleDifference(
            roltoekenning=entry.grant,
            persoon=entry.held.person,
            rol=entry.held.role,
            budgetinzage=entry.held.level,
            organisatie=entry.held.organisation,
            soort=entry.kind,
            beeindiging=entry.ending,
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
