"""Every error is application/problem+json (RFC 9457), in Dutch and without technical text."""

import logging
from http import HTTPStatus
from typing import Annotated

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException

from grip.access import DataClass
from grip.access.overview import UnclassifiedFieldError
from grip.regelhet.errors import BusyError, KeyReusedError, RefusedError, RegelHetError, UnavailableError

MEDIA_TYPE = "application/problem+json"

TITLES = {
    400: "Ongeldig verzoek",
    401: "Niet ingelogd",
    403: "Geen toegang",
    404: "Niet gevonden",
    405: "Methode niet toegestaan",
    409: "Conflict",
    500: "Er ging iets mis",
    502: "Geen bruikbaar antwoord",
    503: "Tijdelijk niet beschikbaar",
}

log = logging.getLogger(__name__)


class Problem(BaseModel):
    title: Annotated[str, DataClass.BASIC]
    status: Annotated[int, DataClass.BASIC]
    detail: Annotated[str, DataClass.BASIC]


def problem(status: int, detail: str, headers: dict[str, str] | None = None) -> JSONResponse:
    body = Problem(title=TITLES.get(status, "Fout"), status=status, detail=detail)
    return JSONResponse(body.model_dump(), status, headers, media_type=MEDIA_TYPE)


async def _http(request: Request, error: HTTPException) -> JSONResponse:
    # FastAPI and Starlette raise some themselves, with an English text: the name of the status, or this one.
    status, given = error.status_code, str(error.detail)
    if given == HTTPStatus(status).phrase:
        given = {404: "Dit bestaat niet.", 405: "Dit kan hier niet."}.get(status, TITLES.get(status, "Fout"))
    elif given == "There was an error parsing the body":
        given = "Het verzoek is niet te lezen."
    headers = None if error.headers is None else dict(error.headers)
    return problem(status, given, headers)


async def _invalid(request: Request, error: Exception) -> JSONResponse:
    return problem(400, "Het verzoek klopt niet.")


async def _regelhet(request: Request, error: Exception) -> JSONResponse:
    # Only the kind of error: the texts of RegelHet can hold amounts.
    log.error("RegelHet failed: %s", type(error).__name__)
    # The table of errors in docs/development.md says what each means.
    if isinstance(error, RefusedError):
        return problem(400, "Dit is geweigerd. Er is niets vastgelegd.")
    if isinstance(error, KeyReusedError):
        return problem(409, "Deze sleutel hoort bij iets anders. Er is nu niets vastgelegd.")
    if isinstance(error, BusyError | UnavailableError):
        return problem(503, "Grip kan het budget nu niet bereiken. Probeer het straks opnieuw.")
    return problem(502, "Grip kreeg een antwoord dat niet te vertrouwen is.")


async def _unexpected(request: Request, error: Exception) -> JSONResponse:
    # The server logs the error itself. This answer skips the middleware, so it sets its own headers.
    headers = {"Cache-Control": "no-store", "API-Version": request.app.version}
    return problem(500, "Grip kon dit niet afhandelen.", headers)


async def _unclassified(request: Request, error: Exception) -> JSONResponse:
    # The text of this error holds names of fields and never their values.
    log.error("Fields without a data class, or left out by RegelHet: %s", error)
    return await _unexpected(request, error)


def add_problem_handlers(app: FastAPI) -> None:
    app.exception_handler(HTTPException)(_http)
    app.add_exception_handler(RequestValidationError, _invalid)
    app.add_exception_handler(RegelHetError, _regelhet)
    app.add_exception_handler(UnclassifiedFieldError, _unclassified)
    app.add_exception_handler(Exception, _unexpected)
