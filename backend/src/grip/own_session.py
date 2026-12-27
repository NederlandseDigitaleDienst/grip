"""Your own session: who you are and signing out. This is the same however you signed in."""

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from grip.access import Permission
from grip.access.routes import PUBLIC, Requires
from grip.db import Database
from grip.people import PersonAnswer, as_answer
from grip.sessions import SignedIn, end_session, send_cookie

router = APIRouter()


# Public, because signing out also has to work when the session has already ended.
@router.delete("/sessie", status_code=204, summary="Log uit", dependencies=[PUBLIC])
def sign_out(request: Request, response: Response, database: Database) -> None:
    end_session(database, request)
    send_cookie(request, response, "", timedelta(0))


@router.get("/ik", summary="Wie er is ingelogd")
def read_me(person: Annotated[SignedIn, Depends(Requires(Permission.OWN_SESSION))]) -> PersonAnswer:
    return as_answer(person)
