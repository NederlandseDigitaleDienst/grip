"""Who is signed in. How someone signs in is separate from this: see example_instance/sign_in.py."""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta
from itertools import groupby
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response
from fastapi.requests import HTTPConnection
from sqlalchemy import ColumnElement, and_, delete, func, select
from sqlalchemy.orm import Session

from grip.access import Access, BudgetLevel, Permission, Role, may_do
from grip.db import Database
from grip.db.models import Organisation, Person, RoleGrant, SignInMethod, SignInSession

COOKIE = "grip_sessie"
LIFETIME = timedelta(hours=12)
EXAMPLE = "voorbeeld"


@dataclass(frozen=True)
class HeldRole:
    """A role that a person has now, on behalf of an organisation."""

    grant_id: uuid.UUID
    access: Access
    organisation_id: uuid.UUID
    organisation: str


@dataclass(frozen=True)
class SignedIn:
    """A person with every role that holds now, the earliest first. Without a role, a person can do nothing yet."""

    person_id: uuid.UUID
    name: str | None
    held: tuple[HeldRole, ...]

    @property
    def access(self) -> frozenset[Access]:
        return frozenset(one.access for one in self.held)

    def acts_as(self, permission: Permission) -> HeldRole:
        """The role that gives this permission, which a fact then names. Of several that is the earliest (GDR 0033)."""
        for one in self.held:
            if may_do([one.access], permission):
                return one
        raise HTTPException(403, "Dit mag je niet zien of doen.")


def people_with_roles(database: Session, *conditions: ColumnElement[bool]) -> list[SignedIn]:
    grant = (RoleGrant.id, RoleGrant.role, RoleGrant.level, Organisation.id, Organisation.name)
    query = (
        select(Person.id, Person.name, *grant)
        .outerjoin(RoleGrant, and_(RoleGrant.person_id == Person.id, RoleGrant.granted_until.is_(None)))
        .outerjoin(Organisation, Organisation.id == RoleGrant.organisation_id)
        .where(*conditions)
        .order_by(Person.name, Person.id, RoleGrant.granted_from, RoleGrant.id)
    )
    people = groupby(database.execute(query), key=lambda row: (row[0], row[1]))
    return [
        SignedIn(
            *person,
            tuple(
                HeldRole(grant_id, Access(Role(role), BudgetLevel(level)), organisation_id, organisation)
                for _, _, grant_id, role, level, organisation_id, organisation in rows
                # Someone without a role is one row with nothing in it.
                if grant_id is not None
            ),
        )
        for person, rows in people
    ]


def fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(database: Session, sign_in_method_id: uuid.UUID) -> str:
    database.execute(delete(SignInSession).where(SignInSession.expires_at <= func.now()))
    token = secrets.token_urlsafe(32)
    expires = func.now() + LIFETIME
    database.add(SignInSession(fingerprint=fingerprint(token), sign_in_method_id=sign_in_method_id, expires_at=expires))
    return token


def end_session(database: Session, request: Request) -> None:
    token = request.cookies.get(COOKIE, "")
    database.execute(delete(SignInSession).where(SignInSession.fingerprint == fingerprint(token)))


def send_cookie(request: Request, response: Response, token: str, lifetime: timedelta) -> None:
    # The proxy of the previews lets a cookie of exactly this shape through. A test compares the two.
    response.set_cookie(
        COOKIE,
        token,
        max_age=int(lifetime.total_seconds()),
        path="/api",
        secure=request.app.state.settings.secure_cookie,
        httponly=True,
        samesite="strict",
    )


def usable_here(example_instance: bool) -> ColumnElement[bool]:
    """The sign-in methods that this instance accepts: of invented people on an example, and of real ones elsewhere."""
    if example_instance:
        return SignInMethod.issuer == EXAMPLE
    return SignInMethod.issuer != EXAMPLE


def signed_in(request: HTTPConnection, database: Database) -> SignedIn:
    token = request.cookies.get(COOKIE, "")
    usable = usable_here(request.app.state.settings.example_instance)
    person = (
        select(SignInMethod.person_id)
        .join(SignInSession, SignInSession.sign_in_method_id == SignInMethod.id)
        .where(SignInSession.fingerprint == fingerprint(token), SignInSession.expires_at > func.now(), usable)
    )
    for found in people_with_roles(database, Person.id == person.scalar_subquery()):
        return found
    raise HTTPException(401, "Je bent niet ingelogd.")


type CurrentPerson = Annotated[SignedIn, Depends(signed_in)]
