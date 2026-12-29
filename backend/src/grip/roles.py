"""Who has which role: a row in the table that access reads, and a fact in RegelHet (GDR 0033).

A person can have several, and each is given and ended on its own (GDR 0023). No transaction covers the row and the
fact. So a change is first kept as decided, then recorded, and it counts only after that. What stopped halfway is
finished later with the same fact under the same key, which RegelHet records once.
"""

import logging
import uuid
from collections.abc import Collection, Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from threading import BoundedSemaphore

from psycopg.errors import LockNotAvailable
from sqlalchemy import ColumnElement, Engine, Executable, delete, func, select, text
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session

from grip.access import BudgetLevel, Permission, Role
from grip.db.models import RoleChange, RoleGrant, SignInMethod
from grip.regelhet.client import HERE, SERVER, RegelHet
from grip.regelhet.errors import BusyError, KeyReusedError, RefusedError, RegelHetError, UnexpectedAnswerError
from grip.sessions import SignedIn

GIVEN, ENDED = "roltoekenning#1", "roltoekenning#2"
GIVES, ENDS = f"{GIVEN}#ROLTOEKENNING", f"{ENDED}#ROLBEEINDIGING"
# What a fact says that was recorded before a role had a level.
BEFORE_LEVELS = {"team_totalen": (Role.TEAM, BudgetLevel.TOTALS)}
# How long a change waits for the ones before it, as PostgreSQL writes it.
TURN = "10s"
# How many requests of one server have or wait for a turn. Each holds a connection beside the pool of the server.
AT_ONCE = 5

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Held:
    """A person with a role on behalf of an organisation, as a fact or a row says it."""

    person: str
    role: str
    level: str
    organisation: str


@dataclass(frozen=True)
class RecordedGrant:
    # The identifier of the fact, which its end refers to.
    fact: str
    held: Held
    ended: bool = False


# What is recorded, by the identifier of the role grant.
type Recorded = dict[str, RecordedGrant]


class DifferenceKind(StrEnum):
    # Decided, and not recorded or not counting yet. Grip finishes it.
    READY = "staat_klaar"
    # Decided, and Grip does not finish it. What held before it still does.
    STOPPED = "gestopt"
    # The role holds, and nobody recorded that it was given.
    UNRECORDED = "niet_vastgelegd"
    # By the facts the role was given and not ended, and it does not hold.
    NOT_COUNTING = "telt_niet"
    # The role holds, and by the facts it ended or is another one.
    DEVIATING = "wijkt_af"


@dataclass(frozen=True)
class Difference:
    grant: str
    held: Held
    kind: DifferenceKind
    # Whether the change that is ready or was stopped ends the role, instead of giving it.
    ending: bool = False


class GiverError(Exception):
    """Who decided this has lost the right to, so it does not count. It may have been recorded."""


class LastAdministratorError(Exception):
    """With this change nobody is left who can give a role. It may have been recorded."""


# Why a change that was decided earlier is stopped.
CANNOT_COUNT = (RefusedError, KeyReusedError, GiverError, LastAdministratorError)


def held(row: RoleGrant | RoleChange) -> Held:
    return Held(str(row.person_id), row.role, row.level, str(row.organisation_id))


class Turns:
    """One change at a time over all servers, also while RegelHet records."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        self._room = BoundedSemaphore(AT_ONCE)
        self._room_beside = BoundedSemaphore(AT_ONCE)

    @contextmanager
    def take(self) -> Generator[Session]:
        """Give every step a transaction of its own.

        Hold no other connection while waiting for this one: then many requests at once wait for each other.
        """
        if not self._room.acquire(blocking=False):
            raise BusyError("too many wait for their turn to change a role")
        try:
            with self._engine.connect() as connection:
                # Out of the pool, so the end of this block closes the connection, and that always ends the lock.
                connection.detach()
                with Session(connection, expire_on_commit=False) as database:
                    with database.begin():
                        database.execute(select(func.set_config("lock_timeout", TURN, False)))
                        _wait_for(database, select(func.pg_advisory_lock(func.hashtext("grip-roles"))))
                    yield database
        finally:
            self._room.release()

    @contextmanager
    def beside(self) -> Generator[None]:
        """Read the facts without a turn, for who got none. Also a few at once, because RegelHet can take long."""
        if not self._room_beside.acquire(blocking=False):
            raise BusyError("too many read the facts without a turn")
        try:
            yield
        finally:
            self._room_beside.release()


def lock_table(database: Session) -> None:
    _wait_for(database, text("LOCK TABLE roltoekenning IN SHARE ROW EXCLUSIVE MODE"))
    # What was read before the lock may have changed since.
    database.expire_all()


def _wait_for(database: Session, lock: Executable) -> None:
    try:
        database.execute(lock)
    except OperationalError as error:
        if isinstance(error.orig, LockNotAvailable):
            raise BusyError("others kept changing roles") from error
        raise


def current(database: Session, person: uuid.UUID, role: str, organisation: uuid.UUID) -> RoleGrant | None:
    """The grant of this role to this person on behalf of this organisation, when it holds now."""
    return database.scalar(
        select(RoleGrant).where(
            RoleGrant.person_id == person,
            RoleGrant.role == role,
            RoleGrant.organisation_id == organisation,
            RoleGrant.granted_until.is_(None),
        )
    )


def try_out(database: Session, change: RoleChange, usable: ColumnElement[bool]) -> None:
    """Check whether a change could count now, before RegelHet records it."""
    with database.begin_nested() as trial:
        _let_count(database, change, usable)
        trial.rollback()


def _let_count(database: Session, change: RoleChange, usable: ColumnElement[bool]) -> None:
    """Start this role in the place of the same one, or only end it."""
    # Not now(): that is when this transaction started, which can be before the role that it ends.
    moment = database.scalars(select(func.clock_timestamp())).one()
    previous = current(database, change.person_id, change.role, change.organisation_id)
    if previous is not None and change.ends in (None, previous.id):
        moment = max(moment, previous.granted_from)
        previous.granted_until = moment
        previous.ended_by = change.decided_by
        database.flush()
    if change.ends is None:
        database.add(
            RoleGrant(
                id=change.id,
                person_id=change.person_id,
                role=change.role,
                level=change.level,
                organisation_id=change.organisation_id,
                granted_from=moment,
                granted_by=change.decided_by,
            )
        )
        database.flush()
    # Someone who cannot sign in here cannot give the role back, so that one does not count.
    administrators = (
        select(RoleGrant.id)
        .join(SignInMethod, SignInMethod.person_id == RoleGrant.person_id)
        .where(RoleGrant.role == Role.ADMINISTRATOR, RoleGrant.granted_until.is_(None), usable)
    )
    if database.scalar(administrators.limit(1)) is None:
        raise LastAdministratorError


def carry_out(
    database: Session, regelhet: RegelHet, change: RoleChange, recorded: Recorded, usable: ColumnElement[bool]
) -> None:
    """Record a change that was decided, and then let it count."""
    by, origin = change.decided_by, {"rol": change.acting_role, "namens": str(change.on_behalf_of)}
    try:
        with database.begin():
            if change.ends is None:
                previous = current(database, change.person_id, change.role, change.organisation_id)
            else:
                previous = database.get_one(RoleGrant, change.ends)
        if previous is not None:
            if change.ends is not None and str(previous.id) not in recorded:
                # An end refers to the fact that the role was given.
                _record_grant(regelhet, recorded, previous, (previous.granted_by, previous.granted_from), by, origin)
            if str(previous.id) in recorded:
                _record_end(regelhet, recorded, str(previous.id), (by, change.decided_at), by, origin)
        if change.ends is None:
            _record_grant(regelhet, recorded, change, (by, change.decided_at), by, origin)
        with database.begin():
            lock_table(database)
            # Both again: meanwhile someone can have changed a role by hand in the database.
            _check_giver(database, change)
            _let_count(database, change, usable)
            # With what was stopped before for this same role, because this one comes in its place.
            same = (
                RoleChange.person_id == change.person_id,
                RoleChange.role == change.role,
                RoleChange.organisation_id == change.organisation_id,
            )
            database.execute(delete(RoleChange).where(*same))
    finally:
        # The role counts only now, and a change that failed is a difference that a screen shows.
        regelhet.changed()


def _check_giver(database: Session, change: RoleChange) -> None:
    if current(database, change.decided_by, change.acting_role, change.on_behalf_of) is None:
        raise GiverError


def stop(database: Session, regelhet: RegelHet, change: RoleChange) -> None:
    """Keep a change that cannot be finished where a person sees it, and out of the way of the other ones."""
    with database.begin():
        change.stopped_at = database.scalars(select(func.clock_timestamp())).one()
    regelhet.changed()


def drop(database: Session, regelhet: RegelHet, change: RoleChange) -> None:
    with database.begin():
        database.delete(change)
    regelhet.changed()


def recorded_roles(regelhet: RegelHet) -> Recorded:
    recorded: Recorded = {}
    grants: dict[str, str] = {}
    # The last role of a person from before the levels, when a role took the place of the one before it.
    only: dict[str, str] = {}
    for gram in regelhet.chronicle():
        fields = gram["fields"]
        if gram["basis"] == GIVEN:
            grant, role = fields["roltoekenning"], fields["toegekende_rol"]
            level = fields.get("budgetinzage")
            if level is None:
                role, level = BEFORE_LEVELS.get(role, (role, BudgetLevel.ALL))
                replaced = only.get(fields["persoon"])
                if replaced is not None:
                    recorded[replaced] = replace(recorded[replaced], ended=True)
                only[fields["persoon"]] = grant
            grants[gram["id"]] = grant
            recorded[grant] = RecordedGrant(gram["id"], Held(fields["persoon"], role, level, fields["organisatie"]))
        elif gram["basis"] == ENDED:
            grant = grants[gram["refers_to"]]
            recorded[grant] = replace(recorded[grant], ended=True)
    return recorded


def catch_up(database: Session, regelhet: RegelHet, usable: ColumnElement[bool]) -> Recorded:
    """Finish the change that stopped halfway, record what Grip set up itself, and give everything that is recorded."""
    recorded = recorded_roles(regelhet)
    with database.begin():
        change = database.scalar(select(RoleChange).where(RoleChange.stopped_at.is_(None)))
    if change is not None:
        try:
            with database.begin():
                lock_table(database)
                _check_giver(database, change)
                try_out(database, change, usable)
            carry_out(database, regelhet, change, recorded, usable)
        except CANNOT_COUNT as error:
            log.error("A role that was decided earlier is stopped and does not count: %s", type(error).__name__)
            stop(database, regelhet, change)
    with database.begin():
        own = current_rows(database, RoleGrant.granted_by.is_(None))
    for row in own:
        if str(row.id) in recorded:
            continue
        try:
            origin = {"rol": SERVER, "namens": str(row.organisation_id)}
            _record_grant(regelhet, recorded, row, (None, row.granted_from), None, origin)
        except (RefusedError, KeyReusedError, UnexpectedAnswerError) as error:
            # Only this row stays a difference. RegelHet does answer, so the other changes can go on.
            log.error("A role that Grip gave itself is not recorded: %s", type(error).__name__)
    return recorded


def repair(
    database: Session, regelhet: RegelHet, recorded: Recorded, grants: Collection[uuid.UUID], by: SignedIn
) -> None:
    """Record what the table says about these grants, in the name of this person, and let go of what was stopped.

    This changes what is recorded, and never who has which role.
    """
    acting = by.acts_as(Permission.MANAGE_PEOPLE)
    origin = {"rol": str(acting.access.role), "namens": str(acting.organisation_id)}
    with database.begin():
        query = select(RoleGrant).where(RoleGrant.id.in_(grants)).order_by(RoleGrant.granted_from, RoleGrant.id)
        rows = {str(row.id): row for row in database.scalars(query)}
        now = database.scalars(select(func.clock_timestamp())).one()
    for grant in dict.fromkeys([*rows, *map(str, grants)]):
        row = rows.get(grant)
        if row is not None and row.granted_until is None:
            if grant not in recorded:
                _record_grant(regelhet, recorded, row, (row.granted_by, row.granted_from), by.person_id, origin)
        elif grant in recorded:
            # When nobody knows who ended it, this person does that now.
            ended = (by.person_id, now)
            if row is not None and row.granted_until is not None and row.ended_by is not None:
                ended = (row.ended_by, row.granted_until)
            _record_end(regelhet, recorded, grant, ended, by.person_id, origin)
    with database.begin():
        about = func.coalesce(RoleChange.ends, RoleChange.id)
        database.execute(delete(RoleChange).where(RoleChange.stopped_at.is_not(None), about.in_(grants)))
    regelhet.changed()


def catch_up_at_start(turns: Turns, regelhet: RegelHet, usable: ColumnElement[bool]) -> None:
    """The server also starts without RegelHet. What is not recorded then stays visible as a difference."""
    try:
        with turns.take() as database:
            catch_up(database, regelhet, usable)
    except (RegelHetError, SQLAlchemyError) as error:
        log.warning("Not every role is known to be recorded: %s", type(error).__name__)


def differences(database: Session, recorded: Recorded) -> list[Difference]:
    """Where the facts and the table disagree on who has which role now, and the changes that do not count."""
    with database.begin():
        rows = {str(row.id): held(row) for row in current_rows(database)}
        changes = database.scalars(select(RoleChange).order_by(RoleChange.decided_at, RoleChange.id)).all()
    # One for each grant, and what can still be finished comes before everything else about it.
    found = {entry.grant: entry for entry in map(_of_change, changes) if entry.kind is DifferenceKind.READY}
    for grant, row in rows.items():
        if grant not in recorded:
            found.setdefault(grant, Difference(grant, row, DifferenceKind.UNRECORDED))
        elif recorded[grant].ended or recorded[grant].held != row:
            found.setdefault(grant, Difference(grant, row, DifferenceKind.DEVIATING))
    for grant, given in recorded.items():
        if grant not in rows and not given.ended:
            found.setdefault(grant, Difference(grant, given.held, DifferenceKind.NOT_COUNTING))
    for entry in map(_of_change, changes):
        found.setdefault(entry.grant, entry)
    return list(found.values())


def _of_change(change: RoleChange) -> Difference:
    kind = DifferenceKind.READY if change.stopped_at is None else DifferenceKind.STOPPED
    return Difference(str(change.ends or change.id), held(change), kind, ending=change.ends is not None)


def current_rows(database: Session, *conditions: ColumnElement[bool]) -> Sequence[RoleGrant]:
    query = select(RoleGrant).where(RoleGrant.granted_until.is_(None), *conditions)
    return database.scalars(query.order_by(RoleGrant.granted_from, RoleGrant.id)).all()


def _record_grant(
    regelhet: RegelHet,
    recorded: Recorded,
    row: RoleGrant | RoleChange,
    given: tuple[uuid.UUID | None, datetime],
    by: uuid.UUID | None,
    origin: Mapping[str, str],
) -> None:
    """Record who gave this role and when, in the name of who records it. Without a person that is Grip itself."""
    giver, moment = given
    fields = {
        "roltoekenning": str(row.id),
        "persoon": str(row.person_id),
        "toegekende_rol": row.role,
        "budgetinzage": row.level,
        "organisatie": str(row.organisation_id),
        "dag_van_toekenning": _day(moment),
        "toegekend_door": SERVER if giver is None else str(giver),
        **origin,
    }
    # Not the identifier alone: everyone who may see it could then use it as the key of something else.
    fact = _record(regelhet, by, f"roltoekenning:{row.id}", GIVES, fields)
    recorded[str(row.id)] = RecordedGrant(fact, held(row))


def _record_end(
    regelhet: RegelHet,
    recorded: Recorded,
    grant: str,
    ended: tuple[uuid.UUID, datetime],
    by: uuid.UUID,
    origin: Mapping[str, str],
) -> None:
    """Record who ended this role and when, unless the facts say already that it ended."""
    given = recorded[grant]
    if given.ended:
        return
    ender, moment = ended
    fields = {"dag_van_beeindiging": _day(moment), "beeindigd_door": str(ender), **origin}
    _record(regelhet, by, f"rolbeeindiging:{grant}", ENDS, fields, given.fact)
    recorded[grant] = replace(given, ended=True)


def _day(moment: datetime) -> str:
    return moment.astimezone(HERE).date().isoformat()


def _record(
    regelhet: RegelHet, by: uuid.UUID | None, key: str, fact: str, fields: Mapping[str, str], about: str | None = None
) -> str:
    try:
        return regelhet.record(by, key, fact, fields, about)
    except UnexpectedAnswerError as error:
        # With an identifier it is recorded for certain. Sending it again gives the same answer, so waiting would
        # block every other change.
        if error.recorded is None:
            raise
        log.error("A role was recorded and RegelHet did not check it well: %s", error.recorded)
        return error.recorded
