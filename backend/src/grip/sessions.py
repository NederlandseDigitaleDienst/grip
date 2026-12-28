"""Who is signed in. How someone signs in is separate from this: see example_instance/sign_in.py."""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import ColumnElement, Row, Select, and_, delete, func, select
from sqlalchemy.orm import Session

from grip.access import Role
from grip.db import Database
from grip.db.models import Organisation, Person, RoleGrant, SignInMethod, SignInSession

COOKIE = "grip_sessie"
LIFETIME = timedelta(hours=12)
EXAMPLE = "voorbeeld"


@dataclass(frozen=True)
class SignedIn:
    """A person with the role that holds now. Without a role, a person can do nothing yet."""

    person_id: uuid.UUID
    name: str | None
    role: Role | None
    organisation_id: uuid.UUID | None
    organisation: str | None


def people_with_role() -> Select[uuid.UUID, str | None, str | None, uuid.UUID | None, str | None]:
    # SQLAlchemy does not type the columns of an outer join as optional.
    return (
        select(Person.id, Person.name, RoleGrant.role, Organisation.id, Organisation.name)  # ty: ignore[invalid-explicit-return]
        .outerjoin(RoleGrant, and_(RoleGrant.person_id == Person.id, RoleGrant.granted_until.is_(None)))
        .outerjoin(Organisation, Organisation.id == RoleGrant.organisation_id)
    )


def as_signed_in(row: Row[uuid.UUID, str | None, str | None, uuid.UUID | None, str | None]) -> SignedIn:
    person_id, name, role, organisation_id, organisation = row
    return SignedIn(person_id, name, None if role is None else Role(role), organisation_id, organisation)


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


def signed_in(request: Request, database: Database) -> SignedIn:
    token = request.cookies.get(COOKIE, "")
    usable = usable_here(request.app.state.settings.example_instance)
    query = (
        people_with_role()
        .join(SignInMethod, SignInMethod.person_id == Person.id)
        .join(SignInSession, SignInSession.sign_in_method_id == SignInMethod.id)
        .where(SignInSession.fingerprint == fingerprint(token), SignInSession.expires_at > func.now(), usable)
    )
    row = database.execute(query).one_or_none()
    if row is None:
        raise HTTPException(401, "Je bent niet ingelogd.")
    return as_signed_in(row)


type CurrentPerson = Annotated[SignedIn, Depends(signed_in)]
