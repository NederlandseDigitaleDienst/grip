"""Every error is application/problem+json (RFC 9457), in Dutch and without technical text."""

import logging
from collections.abc import Sequence
from contextlib import suppress
from http import HTTPStatus
from typing import Annotated

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException
from starlette.websockets import WebSocket, WebSocketDisconnect, WebSocketState

from grip.access import DataClass
from grip.access.overview import UnclassifiedFieldError
from grip.refusals import NOTHING_RECORDED, refusal
from grip.regelhet.errors import (
    KeyReusedError,
    OccupiedError,
    RefusedError,
    RegelHetError,
    UnavailableError,
    UnexpectedAnswerError,
)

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

PERHAPS_RECORDED = "Misschien is dit al vastgelegd. Stuur hetzelfde verzoek nog eens met dezelfde sleutel."

log = logging.getLogger(__name__)


class Problem(BaseModel):
    title: Annotated[str, DataClass.BASIC]
    status: Annotated[int, DataClass.BASIC]
    detail: Annotated[str, DataClass.BASIC]


def problem(status: int, detail: str, headers: dict[str, str] | None = None) -> JSONResponse:
    body = Problem(title=TITLES.get(status, "Fout"), status=status, detail=detail)
    return JSONResponse(body.model_dump(), status, headers, media_type=MEDIA_TYPE)


async def refuse_socket(socket: WebSocket, error: HTTPException) -> None:
    """Close a WebSocket with 4000 and the status. A browser tells a page nothing of one that never opened."""
    # Who it is for can be gone already.
    with suppress(OSError, WebSocketDisconnect):
        if socket.application_state is WebSocketState.CONNECTING:
            await socket.accept()
        if socket.client_state is socket.application_state is WebSocketState.CONNECTED:
            await socket.close(4000 + error.status_code, str(error.detail))


async def _http(request: Request | WebSocket, error: HTTPException) -> JSONResponse | None:
    if isinstance(request, WebSocket):
        return await refuse_socket(request, error)
    # FastAPI and Starlette raise some themselves, with an English text: the name of the status, or this one.
    status, given = error.status_code, str(error.detail)
    if given == HTTPStatus(status).phrase:
        given = {404: "Dit bestaat niet.", 405: "Dit kan hier niet."}.get(status, TITLES.get(status, "Fout"))
    elif given == "There was an error parsing the body":
        given = "Het verzoek is niet te lezen."
    headers = None if error.headers is None else dict(error.headers)
    return problem(status, given, headers)


async def _invalid(request: Request, error: Exception) -> JSONResponse:
    found = error.errors() if isinstance(error, RequestValidationError) else []
    # Names from the description, and never what was sent. A name that Grip does not know was sent too.
    names = ["een onbekend veld" if entry["type"] == "extra_forbidden" else _field(entry["loc"]) for entry in found]
    where = ", ".join(dict.fromkeys(name for name in names if name))
    return problem(400, f"Het verzoek klopt niet. Kijk naar: {where}." if where else "Het verzoek klopt niet.")


def _field(place: Sequence[str | int]) -> str:
    # The first entry says in which part of the request, and a number is a position in a list.
    return next((entry for entry in reversed(place[1:]) if isinstance(entry, str)), "")


def _was_recording(request: Request) -> bool:
    return bool(getattr(request.state, "recording", False))


async def _regelhet(request: Request, error: Exception) -> JSONResponse:
    # Only the kind of error: the texts of RegelHet can hold amounts.
    log.error("RegelHet failed: %s", type(error).__name__)
    # The table of errors in docs/development.md says what each means.
    if isinstance(error, RefusedError):
        return problem(400, refusal(error.rule))
    if isinstance(error, KeyReusedError):
        return problem(409, "Deze sleutel hoort bij iets anders. Er is nu niets vastgelegd.")
    if isinstance(error, OccupiedError):
        # A write gets here only when its key was not used, see Recorder.unless_sent_before. So nothing was recorded.
        nothing = f" {NOTHING_RECORDED}" if "idempotency-key" in request.headers else ""
        return problem(503, f"Grip is druk met rekenen.{nothing} Probeer het straks opnieuw.")
    if isinstance(error, UnexpectedAnswerError):
        return problem(502, _untrusted(request, error))
    if isinstance(error, UnavailableError) and _was_recording(request):
        return problem(503, f"Grip kreeg geen antwoord. {PERHAPS_RECORDED}")
    again = f"{NOTHING_RECORDED} " if _was_recording(request) else ""
    return problem(503, f"Grip kan het budget nu niet bereiken. {again}Probeer het straks opnieuw.")


def _untrusted(request: Request, error: UnexpectedAnswerError) -> str:
    if error.recorded is not None:
        return "Dit is vastgelegd, maar het is niet goed gecontroleerd. Leg het niet nog eens vast en meld het."
    if _was_recording(request):
        return f"Grip kreeg een antwoord dat niet te vertrouwen is. {PERHAPS_RECORDED}"
    return "Grip kreeg een antwoord dat niet te vertrouwen is."


async def _unexpected(request: Request, error: Exception) -> JSONResponse:
    # The server logs the error itself. This answer skips the middleware, so it sets its own headers.
    headers = {"Cache-Control": "no-store", "API-Version": request.app.version}
    perhaps = f" {PERHAPS_RECORDED}" if _was_recording(request) else ""
    return problem(500, f"Grip kon dit niet afhandelen.{perhaps}", headers)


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
