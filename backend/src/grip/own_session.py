"""Your own session: who you are and signing out. This is the same however you signed in."""

from datetime import timedelta

from fastapi import APIRouter, Request, Response

from grip.db import Database
from grip.people import PersonAnswer, as_answer
from grip.sessions import CurrentPerson, end_session, send_cookie

router = APIRouter()


@router.delete("/sessie", status_code=204, summary="Log uit")
def sign_out(request: Request, response: Response, database: Database) -> None:
    end_session(database, request)
    send_cookie(request, response, "", timedelta(0))


@router.get("/ik", summary="Wie er is ingelogd")
def read_me(person: CurrentPerson) -> PersonAnswer:
    return as_answer(person)
