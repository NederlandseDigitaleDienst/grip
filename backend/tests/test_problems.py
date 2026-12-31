"""Every error is application/problem+json, without technical text."""

import re
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.exceptions import HTTPException

from grip.access.overview import UnclassifiedFieldError
from grip.access.routes import PUBLIC
from grip.app import create_app
from grip.refusals import SENTENCES
from grip.regelhet.errors import (
    BusyError,
    KeyReusedError,
    OccupiedError,
    RefusedError,
    RegelHetError,
    UnavailableError,
    UnexpectedAnswerError,
)
from grip.settings import Settings

ERRORS: dict[type[Exception], int] = {
    UnavailableError: 503,
    BusyError: 503,
    OccupiedError: 503,
    UnexpectedAnswerError: 502,
    RefusedError: 400,
    KeyReusedError: 409,
    UnclassifiedFieldError: 500,
    RuntimeError: 500,
}


def client() -> TestClient:
    app = create_app(Settings(database_url="postgresql://grip@127.0.0.1:1/grip"))

    def raising(error: type[Exception]) -> Callable[[], None]:
        def route() -> None:
            raise error("secret technical text")

        return route

    for error in ERRORS:
        app.add_api_route(f"/api/v1/proef/{error.__name__}", raising(error), dependencies=[PUBLIC])

    @app.get("/api/v1/heel/{getal}", dependencies=[PUBLIC])
    def whole(getal: int) -> None: ...

    @app.post("/api/v1/tekst", dependencies=[PUBLIC])
    def text(data: dict[str, str]) -> None: ...

    @app.get("/api/v1/weiger/{status}", dependencies=[PUBLIC])
    def refuse(status: int) -> None:
        raise HTTPException(status)

    @app.get("/api/v1/veld", dependencies=[PUBLIC])
    def unclassified() -> None:
        raise UnclassifiedFieldError("nieuw_veld")

    return TestClient(app, raise_server_exceptions=False)


def check(method: str, path: str, status: int, content: bytes | None = None) -> None:
    response = client().request(method, path, content=content, headers={"Content-Type": "application/json"})
    assert response.status_code == status
    assert response.headers["content-type"] == "application/problem+json"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["api-version"] == "0.1.0"
    body = response.json()
    assert (sorted(body), body["status"]) == (["detail", "status", "title"], status)
    assert not any(
        word in response.text
        for word in ("secret", "Error", "Not Found", "Field required", "parsing", "Unauthorized", "Forbidden")
    )


@pytest.mark.parametrize("error", ERRORS, ids=lambda error: error.__name__)
def test_a_failure_is_a_problem(error: type[Exception]) -> None:
    check("GET", f"/api/v1/proef/{error.__name__}", ERRORS[error])


def test_a_write_that_could_not_be_checked_says_that_nothing_was_recorded() -> None:
    path = "/api/v1/proef/OccupiedError"
    assert client().get(path).json()["detail"] == "Grip is druk met rekenen. Probeer het straks opnieuw."
    written = client().get(path, headers={"Idempotency-Key": "00000000-0000-0000-0000-000000000001"})
    assert written.json()["detail"] == "Grip is druk met rekenen. Er is niets vastgelegd. Probeer het straks opnieuw."


@pytest.mark.parametrize(
    ("method", "path", "status"),
    [("GET", "/api/v1/bestaat-niet", 404), ("PATCH", "/api/v1/gezondheid", 405), ("GET", "/api/v1/heel/x", 400)],
)
def test_a_wrong_request_is_a_problem(method: str, path: str, status: int) -> None:
    check(method, path, status)


@pytest.mark.parametrize(
    "error", [kind for kind in ERRORS if issubclass(kind, RegelHetError)], ids=lambda e: e.__name__
)
def test_the_text_of_regelhet_is_not_logged(error: type[Exception], caplog: pytest.LogCaptureFixture) -> None:
    client().get(f"/api/v1/proef/{error.__name__}")
    assert error.__name__ in caplog.text
    assert "secret" not in caplog.text


def test_an_answer_names_the_version_of_the_api() -> None:
    assert client().get("/api/v1/bestaat-niet").headers["api-version"] == "0.1.0"


@pytest.mark.parametrize("status", [401, 403])
def test_a_status_without_a_text_is_in_dutch(status: int) -> None:
    check("GET", f"/api/v1/weiger/{status}", status)


def test_a_body_that_is_not_utf_8_is_a_problem() -> None:
    check("POST", "/api/v1/tekst", 400, content=b'{"a": "\xff\xfe"}')


def test_a_field_without_a_data_class_is_logged_by_name(caplog: pytest.LogCaptureFixture) -> None:
    client().get("/api/v1/veld")
    assert "nieuw_veld" in caplog.text


def test_a_wrong_request_names_the_field_and_not_what_was_sent() -> None:
    response = client().get("/api/v1/heel/4321")
    assert response.status_code == 200
    response = client().get("/api/v1/heel/Jansen")
    assert response.json()["detail"] == "Het verzoek klopt niet. Kijk naar: getal."


def test_every_check_of_the_regulations_has_a_sentence() -> None:
    checks, output = [], ""
    for path in (Path(__file__).parents[2] / "regelhet/regulation").rglob("*.yaml"):
        for line in path.read_text().splitlines():
            if line.startswith("          - output: "):
                output = line.split()[-1]
            # An answer that is there only when the check passes.
            elif line == "              combine: ONLY":
                checks.append(output)
    # Nobody can submit the overview, so the first one refuses nothing that Grip sends. The second is no check: it is
    # empty for a mandate without a maximum.
    assert set(checks) - {"indienen_kan", "maximum_bij_besluit"} == SENTENCES.keys()
    assert len(checks) > len(SENTENCES)
    for sentence in SENTENCES.values():
        assert sentence.endswith(".")
        assert not re.search(r"\d|feit|kroniek|cel\b|regel(geving|ing)", sentence)
