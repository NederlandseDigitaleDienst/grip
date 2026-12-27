"""Signing in as an invented person, without a password."""

import uuid

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import select

from grip.access.routes import PUBLIC
from grip.db import Database
from grip.db.models import Person, SignInMethod
from grip.people import PersonAnswer, as_answer
from grip.sessions import EXAMPLE, LIFETIME, as_signed_in, end_session, people_with_role, send_cookie, start_session

router = APIRouter()


class SignIn(BaseModel):
    persoon: uuid.UUID


# Public on purpose: this is the list on the page where you sign in, and everyone on it is invented.
@router.get("/personen/voorbeeld", summary="De verzonnen personen om als in te loggen", dependencies=[PUBLIC])
def read_example_people(database: Database) -> list[PersonAnswer]:
    query = (
        people_with_role()
        .join(SignInMethod, SignInMethod.person_id == Person.id)
        .where(SignInMethod.issuer == EXAMPLE)
        .order_by(Person.name)
    )
    return [as_answer(as_signed_in(row)) for row in database.execute(query)]


@router.post("/sessie", status_code=201, summary="Log in als een verzonnen persoon", dependencies=[PUBLIC])
def sign_in(choice: SignIn, request: Request, response: Response, database: Database) -> PersonAnswer:
    query = select(SignInMethod.id).where(SignInMethod.person_id == choice.persoon, SignInMethod.issuer == EXAMPLE)
    method = database.scalar(query)
    if method is None:
        raise HTTPException(400, "Deze persoon staat niet in de lijst met verzonnen personen.")
    end_session(database, request)
    send_cookie(request, response, start_session(database, method), LIFETIME)
    person = database.execute(people_with_role().where(Person.id == choice.persoon)).one()
    return as_answer(as_signed_in(person))
