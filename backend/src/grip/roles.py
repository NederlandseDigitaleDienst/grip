"""Who has which role: a row in the table that access reads, and a fact in RegelHet (GDR 0028).

No transaction covers both. So a change is first kept as decided, then recorded, and it counts only after that. What
stopped halfway is finished later with the same fact under the same key, which RegelHet records once.
"""

import logging
import uuid
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from threading import BoundedSemaphore

from psycopg.errors import LockNotAvailable
from sqlalchemy import ColumnElement, Engine, Executable, delete, func, select, text
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session

from grip.access import Role
from grip.db.models import RoleChange, RoleGrant, SignInMethod
from grip.regelhet.client import HERE, SERVER, RegelHet
from grip.regelhet.errors import BusyError, KeyReusedError, RefusedError, RegelHetError, UnexpectedAnswerError
from grip.sessions import SignedIn

ARTICLE = "roltoekenning#1"
FACT = f"{ARTICLE}#ROLTOEKENNING"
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
    organisation: str


# What is recorded, by the identifier of the role grant and in the order of recording.
type Recorded = dict[str, Held]


class DifferenceKind(StrEnum):
    # Decided, and not recorded or not counting yet. Grip finishes it.
    READY = "staat_klaar"
    # Decided, and Grip does not finish it. The role that the person had still counts.
    STOPPED = "gestopt"
    # In the table and not recorded.
    UNRECORDED = "niet_vastgelegd"
    # Recorded, and the table says something else. A person has to say what is right.
    NOT_COUNTING = "telt_niet"


@dataclass(frozen=True)
class Difference:
    grant: str
    held: Held
    kind: DifferenceKind


class GiverError(Exception):
    """Who gave this role has lost the right to, so it does not count. It may have been recorded."""


class LastAdministratorError(Exception):
    """With this change nobody is left who can give a role. It may have been recorded."""


# Why a change that was decided earlier is stopped.
CANNOT_COUNT = (RefusedError, KeyReusedError, GiverError, LastAdministratorError)


def held(row: RoleGrant | RoleChange) -> Held:
    return Held(str(row.person_id), row.role, str(row.organisation_id))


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


def current(database: Session, person: uuid.UUID) -> RoleGrant | None:
    return database.scalar(select(RoleGrant).where(RoleGrant.person_id == person, RoleGrant.granted_until.is_(None)))


def try_out(database: Session, change: RoleChange, usable: ColumnElement[bool]) -> None:
    """Check whether a change could count now, before RegelHet records it."""
    with database.begin_nested() as trial:
        _let_count(database, change, usable)
        trial.rollback()


def _let_count(database: Session, change: RoleChange, usable: ColumnElement[bool]) -> None:
    """End the role that the person has, and start the new one."""
    # Not now(): that is when this transaction started, which can be before the role that it ends.
    moment = database.scalars(select(func.clock_timestamp())).one()
    previous = current(database, change.person_id)
    if previous is not None:
        moment = max(moment, previous.granted_from)
        previous.granted_until = moment
        database.flush()
    database.add(
        RoleGrant(
            id=change.id,
            person_id=change.person_id,
            role=change.role,
            organisation_id=change.organisation_id,
            granted_from=moment,
            granted_by=change.granted_by,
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


def carry_out(database: Session, regelhet: RegelHet, change: RoleChange, usable: ColumnElement[bool]) -> None:
    """Record a change that was decided, and then let it count."""
    origin = {"rol": change.acting_role, "namens": str(change.on_behalf_of)}
    try:
        _record(regelhet, change.granted_by, change, change.granted_at, origin)
        with database.begin():
            lock_table(database)
            # Both again: meanwhile someone can have changed a role by hand in the database.
            _check_giver(database, change)
            _let_count(database, change, usable)
            # With the changes for this person that were stopped, because this one comes in their place.
            database.execute(delete(RoleChange).where(RoleChange.person_id == change.person_id))
    finally:
        # The role counts only now, and a change that failed is a difference that a screen shows.
        regelhet.changed()


def _check_giver(database: Session, change: RoleChange) -> None:
    giver = current(database, change.granted_by)
    if giver is None or (giver.role, giver.organisation_id) != (change.acting_role, change.on_behalf_of):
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
    facts = [gram["fields"] for gram in regelhet.chronicle() if gram["basis"] == ARTICLE]
    return {
        fields["roltoekenning"]: Held(fields["persoon"], fields["toegekende_rol"], fields["organisatie"])
        for fields in facts
    }


def catch_up(database: Session, regelhet: RegelHet, usable: ColumnElement[bool]) -> Recorded:
    """Finish the change that stopped halfway, record what Grip set up itself, and give everything that is recorded."""
    with database.begin():
        change = database.scalar(select(RoleChange).where(RoleChange.stopped_at.is_(None)))
    if change is not None:
        try:
            with database.begin():
                lock_table(database)
                _check_giver(database, change)
                try_out(database, change, usable)
            carry_out(database, regelhet, change, usable)
        except CANNOT_COUNT as error:
            log.error("A role that was decided earlier is stopped and does not count: %s", type(error).__name__)
            stop(database, regelhet, change)
    recorded = recorded_roles(regelhet)
    with database.begin():
        own = current_rows(database, RoleGrant.granted_by.is_(None))
    for row in own:
        try:
            record_rows(regelhet, recorded, [row], None)
        except (RefusedError, KeyReusedError, UnexpectedAnswerError) as error:
            # Only this row stays a difference. RegelHet does answer, so the other changes can go on.
            log.error("A role that Grip gave itself is not recorded: %s", type(error).__name__)
    return recorded


def record_rows(regelhet: RegelHet, recorded: Recorded, rows: Sequence[RoleGrant], by: SignedIn | None) -> None:
    """Record rows of the table that have no fact, in the name of this person or of Grip itself.

    Only rows that count now. The last fact of a person says which role that person has, so the fact of a role that
    ended would contradict the table.
    """
    for row in rows:
        if str(row.id) in recorded:
            continue
        origin = {"rol": SERVER, "namens": str(row.organisation_id)}
        if by is not None:
            origin = {"rol": str(by.role), "namens": str(by.organisation_id)}
        _record(regelhet, None if by is None else by.person_id, row, row.granted_from, origin)
        recorded[str(row.id)] = held(row)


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
        rows = current_rows(database)
        changes = database.scalars(select(RoleChange).order_by(RoleChange.granted_at, RoleChange.id)).all()
    ready = {str(change.id) for change in changes if change.stopped_at is None}
    found = [
        Difference(str(row.id), held(row), DifferenceKind.UNRECORDED) for row in rows if str(row.id) not in recorded
    ]
    holds = {str(row.person_id): row for row in rows}
    last = {fact.person: grant for grant, fact in recorded.items()}
    for person, grant in last.items():
        wrong = _not_counting(recorded, grant, holds.get(person))
        if wrong is not None and wrong not in ready:
            found.append(Difference(wrong, recorded[wrong], DifferenceKind.NOT_COUNTING))
    shown = {entry.grant for entry in found}
    for change in changes:
        if str(change.id) not in shown:
            kind = DifferenceKind.READY if change.stopped_at is None else DifferenceKind.STOPPED
            found.append(Difference(str(change.id), held(change), kind))
    return found


def _not_counting(recorded: Recorded, last: str, row: RoleGrant | None) -> str | None:
    """Which recorded grant of a person should count by the facts, and does not by the table."""
    if row is None:
        # Nobody loses a role without getting another one.
        return last
    counts = str(row.id)
    if counts not in recorded:
        return None
    if recorded[counts] != held(row):
        return counts
    return None if last == counts else last


def current_rows(database: Session, *conditions: ColumnElement[bool]) -> Sequence[RoleGrant]:
    query = select(RoleGrant).where(RoleGrant.granted_until.is_(None), *conditions)
    return database.scalars(query.order_by(RoleGrant.granted_from, RoleGrant.id)).all()


def _record(
    regelhet: RegelHet,
    by: uuid.UUID | None,
    row: RoleGrant | RoleChange,
    granted_at: datetime,
    origin: Mapping[str, str],
) -> None:
    fields = {
        "roltoekenning": str(row.id),
        "persoon": str(row.person_id),
        "toegekende_rol": row.role,
        "organisatie": str(row.organisation_id),
        "dag_van_toekenning": granted_at.astimezone(HERE).date().isoformat(),
        "toegekend_door": SERVER if row.granted_by is None else str(row.granted_by),
        **origin,
    }
    try:
        # Not the identifier alone: everyone who may see it could then use it as the key of something else.
        regelhet.record(by, f"roltoekenning:{row.id}", FACT, fields)
    except UnexpectedAnswerError as error:
        # With an identifier it is recorded for certain. Sending it again gives the same answer, so waiting would
        # block every other change.
        if error.recorded is None:
            raise
        log.error("A role was recorded and RegelHet did not check it well: %s", error.recorded)
