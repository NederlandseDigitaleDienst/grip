import re
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from scratch_database import scratch_database
from sqlalchemy import Engine, create_engine, func, select, update
from sqlalchemy.orm import Session

from grip.access import BudgetLevel, Role
from grip.app import create_app
from grip.db import migrate
from grip.db.models import Base, Organisation, Person, RoleGrant, SignInMethod, SignInSession
from grip.example_instance.setup import MINISTRY, PEOPLE, NotAnExampleError
from grip.sessions import COOKIE, fingerprint, start_session
from grip.settings import Settings

ADMINISTRATOR = str(PEOPLE[0][0])
CADDYFILE = Path(__file__).parents[2] / "containers" / "preview" / "Caddyfile"


@pytest.fixture
def database_url() -> Iterator[str]:
    with scratch_database() as url:
        yield url


@pytest.fixture
def engine(database_url: str) -> Iterator[Engine]:
    engine = create_engine(database_url)
    yield engine
    engine.dispose()


def example(database_url: str) -> TestClient:
    # Over https, because the cookie is only sent back over https.
    settings = Settings(database_url=database_url, example_instance=True)
    return TestClient(create_app(settings), base_url="https://grip.example")


def real_instance(database_url: str) -> TestClient:
    return TestClient(create_app(Settings(database_url=database_url)), base_url="https://grip.example")


@pytest.fixture
def client(database_url: str) -> Iterator[TestClient]:
    with example(database_url) as client:
        yield client


def sign_in(client: TestClient, person: str = ADMINISTRATOR) -> str:
    response = client.post("/api/v1/sessie", json={"persoon": person})
    assert response.status_code == 201, response.text
    return client.cookies[COOKIE]


def status(client: TestClient, token: str) -> int:
    client.cookies.clear()
    return client.get("/api/v1/ik", headers={"cookie": f"{COOKIE}={token}"}).status_code


def test_every_role_has_an_invented_person(client: TestClient) -> None:
    people = client.get("/api/v1/personen/voorbeeld").json()
    held = [role for person in people for role in person["rollen"]]
    assert {role["rol"] for role in held} == set(Role)
    assert {role["budgetinzage"] for role in held} == set(BudgetLevel)
    assert all(person["naam"] for person in people)
    assert all(role["organisatie"]["naam"] for role in held)


def test_everyone_on_the_list_can_sign_in(client: TestClient) -> None:
    people = client.get("/api/v1/personen/voorbeeld").json()
    for person in people:
        assert client.post("/api/v1/sessie", json={"persoon": person["id"]}).json() == person
        assert client.get("/api/v1/ik").json() == person


def test_nobody_is_signed_in_without_a_session(client: TestClient) -> None:
    assert client.get("/api/v1/ik").json() == {
        "title": "Niet ingelogd",
        "status": 401,
        "detail": "Je bent niet ingelogd.",
    }
    for token in ["", '""', "x", "é", fingerprint("")]:
        client.cookies.clear()
        header = f"{COOKIE}={token}".encode()
        assert client.get("/api/v1/ik", headers=[(b"cookie", header)]).status_code == 401


def test_signing_out_ends_the_session_itself(client: TestClient) -> None:
    token = sign_in(client)
    assert client.delete("/api/v1/sessie").status_code == 204
    assert COOKIE not in client.cookies
    assert status(client, token) == 401
    assert client.delete("/api/v1/sessie").status_code == 204


def test_signing_out_leaves_the_sessions_of_others(client: TestClient) -> None:
    first = sign_in(client)
    client.cookies.clear()
    sign_in(client)
    client.delete("/api/v1/sessie")
    assert status(client, first) == 200


def test_signing_in_as_someone_else_ends_the_previous_session(client: TestClient) -> None:
    first = sign_in(client)
    second = sign_in(client, str(PEOPLE[1][0]))
    assert (status(client, first), status(client, second)) == (401, 200)


def test_a_session_expires_and_is_cleaned_up(client: TestClient, engine: Engine) -> None:
    token = sign_in(client)
    with Session(engine) as database, database.begin():
        remaining = database.scalar(select(SignInSession.expires_at - func.now()))
        assert remaining is not None
        assert 11.9 < remaining.total_seconds() / 3600 <= 12
        database.execute(update(SignInSession).values(expires_at=func.now()))
    assert status(client, token) == 401
    sign_in(client)
    with Session(engine) as database:
        assert database.scalar(select(func.count()).select_from(SignInSession)) == 1


def test_the_database_does_not_hold_what_is_in_the_cookie(client: TestClient, engine: Engine) -> None:
    token = sign_in(client)
    with Session(engine) as database:
        stored = database.scalars(select(SignInSession.fingerprint)).one()
    assert token not in stored
    assert status(client, stored) == 401


def test_someone_who_is_not_on_the_list_cannot_be_chosen(client: TestClient, engine: Engine) -> None:
    real = uuid.uuid4()
    with Session(engine) as database, database.begin():
        database.add(Person(id=real, name="Echt Voorbeeld"))
        database.flush()
        database.add(SignInMethod(person_id=real, issuer="https://inloggen.example.nl", subject="echt"))
    for person in (real, uuid.uuid4()):
        response = client.post("/api/v1/sessie", json={"persoon": str(person)})
        assert response.status_code == 400
        assert "set-cookie" not in response.headers


@pytest.mark.parametrize("content_type", [None, "text/plain", "application/x-www-form-urlencoded"])
def test_a_form_on_another_site_cannot_sign_someone_in(client: TestClient, content_type: str | None) -> None:
    headers = {"content-type": content_type} if content_type else {}
    body = f'{{"persoon": "{ADMINISTRATOR}"}}'.encode()
    assert client.post("/api/v1/sessie", content=body, headers=headers).status_code == 400


def test_an_example_that_starts_again_keeps_what_was_changed(database_url: str, engine: Engine) -> None:
    team = PEOPLE[1][0]
    with example(database_url):
        pass
    with Session(engine) as database, database.begin():
        database.execute(update(RoleGrant).where(RoleGrant.person_id == team).values(granted_until=func.now()))
        database.add(RoleGrant(person_id=team, role="meelezer", level="alles", organisation_id=MINISTRY))
        database.execute(update(Person).where(Person.id == team).values(name=None))
    with example(database_url) as client:
        people = {person["id"]: person for person in client.get("/api/v1/personen/voorbeeld").json()}
    assert len(people) == len(PEOPLE)
    [held] = people[str(team)]["rollen"]
    assert (people[str(team)]["naam"], held["rol"]) == (None, "meelezer")


@pytest.mark.parametrize(
    "stranger",
    [
        # Before the first time that someone signs in, there is only the person.
        Person(name="Nora Nieuw"),
        Organisation(name="Dienst Zonder Voorbeeld"),
        SignInMethod(person_id=PEOPLE[0][0], issuer="https://inloggen.example.nl", subject="echt"),
    ],
    ids=["a person", "an organisation", "a real way to sign in"],
)
def test_an_instance_with_anything_else_never_becomes_an_example(
    database_url: str, engine: Engine, stranger: Base
) -> None:
    with example(database_url):
        pass
    with Session(engine) as database, database.begin():
        database.add(stranger)
    with pytest.raises(NotAnExampleError), example(database_url):
        pass


def test_a_refused_example_leaves_the_database_as_it_was(database_url: str, engine: Engine) -> None:
    with engine.begin() as connection:
        migrate(connection)
    with Session(engine) as database, database.begin():
        organisation, person = uuid.uuid4(), uuid.uuid4()
        database.add_all([Organisation(id=organisation, name="Dienst Zonder Voorbeeld"), Person(id=person)])
        database.flush()
        database.add(RoleGrant(person_id=person, role="beheerder", level="alles", organisation_id=organisation))
    with pytest.raises(NotAnExampleError), example(database_url):
        pass
    with Session(engine) as database:
        assert database.scalars(select(Person.id)).all() == [person]
        assert database.scalars(select(SignInMethod.id)).all() == []


def test_only_an_example_lets_someone_sign_in_as_an_invented_person(database_url: str) -> None:
    with example(database_url) as client:
        token = sign_in(client)
    with real_instance(database_url) as client:
        assert status(client, token) == 401
        assert client.get("/api/v1/personen/voorbeeld").status_code == 404
        # The path exists for signing out only.
        response = client.post("/api/v1/sessie", json={"persoon": ADMINISTRATOR})
        assert (response.status_code, response.headers["allow"]) == (405, "DELETE")
        assert "set-cookie" not in response.headers
        paths = client.get("/api/v1/openapi.json").json()["paths"]
        budget = ("", "/claims", "/planning", "/toekenningen", "/prognose", "/geschiedenis")
        routes = (
            "gezondheid",
            "gebeurtenissen",
            "personen",
            "personen/{persoon}/rollen/{roltoekenning}",
            "ik",
            "sessie",
            "claims/{id}",
            "rolverschillen",
            "organisaties",
            "concepten",
            "concepten/{id}",
            "mandaten",
            "aanvragen",
            "aanvragen/collegas",
        )
        line, claim = ("wijzigingen", "correcties", "intrekkingen"), ("grondslagen", "addenda", "betaalperioden")
        decisions = ("toewijzingen", "goedkeuringen", "afwijzingen", "intrekkingen")
        register = ("beeindigingen", "beeindigingen/intrekkingen", "intrekkingen")
        writes = {
            *("/teksten", "/toekenningen", "/begrotingsregels", "/claims", "/claims/voorvertoning"),
            "/rolverschillen/herstel",
            "/personen/{persoon}/rollen",
            *(f"/begrotingsregels/{{id}}/{part}" for part in line),
            *(f"/claims/{{id}}/{part}" for part in (*line, *claim, "redenen")),
            *("/mandaten", "/functievervullingen"),
            *(f"/aanvragen/{{id}}/{part}" for part in decisions),
            *(f"/{kind}/{{id}}/{part}" for kind in ("mandaten", "functievervullingen") for part in register),
        }
        reads = {f"/{path}" for path in (*routes, *(f"begrotingen/{{jaar}}{part}" for part in budget))}
        assert paths.keys() == reads | writes
        assert paths["/sessie"].keys() == {"delete"}


def test_every_instance_says_who_is_signed_in_and_lets_them_sign_out(database_url: str, engine: Engine) -> None:
    person, method = uuid.uuid4(), uuid.uuid4()
    with engine.begin() as connection:
        migrate(connection)
    with Session(engine) as database, database.begin():
        database.add(Person(id=person, name="Nora Nieuw"))
        database.flush()
        database.add(SignInMethod(id=method, person_id=person, issuer="https://inloggen.example.nl", subject="nora"))
        database.flush()
        token = start_session(database, method)
    with real_instance(database_url) as client:
        assert client.get("/api/v1/ik").status_code == 401
        client.cookies.set(COOKIE, token)
        answer = {"id": str(person), "naam": "Nora Nieuw", "rollen": []}
        assert client.get("/api/v1/ik").json() == answer
        assert client.delete("/api/v1/sessie").status_code == 204
        assert status(client, token) == 401


def test_an_instance_is_not_an_example_unless_someone_says_so() -> None:
    settings = Settings(database_url="postgresql://grip@127.0.0.1:1/grip")
    assert (settings.example_instance, settings.secure_cookie) == (False, True)


def test_only_an_example_goes_without_a_secure_cookie(database_url: str) -> None:
    with pytest.raises(ValidationError, match="GRIP_SECURE_COOKIE"):
        Settings(database_url=database_url, secure_cookie=False)
    settings = Settings(database_url=database_url, secure_cookie=False, example_instance=True)
    with TestClient(create_app(settings), base_url="http://grip.example") as client:
        sign_in(client)
        assert client.get("/api/v1/ik").status_code == 200


def test_no_answer_of_the_api_is_stored(client: TestClient) -> None:
    responses = [
        client.get("/api/v1/ik"),
        client.get("/api/v1/personen/voorbeeld"),
        client.post("/api/v1/sessie", json={"persoon": ADMINISTRATOR}),
        client.get("/api/v1/ik"),
        client.post("/api/v1/sessie"),
        client.delete("/api/v1/sessie"),
        client.get("/api/v1/bestaat-niet"),
    ]
    assert [response.status_code for response in responses] == [401, 200, 201, 200, 400, 204, 404]
    assert {response.headers.get("cache-control") for response in responses} == {"no-store"}


def test_the_proxy_of_the_previews_lets_exactly_our_cookie_through(client: TestClient) -> None:
    [pattern] = re.findall(r'header_down Set-Cookie "(.+)" "\$1"', CADDYFILE.read_text())
    signing_in = client.post("/api/v1/sessie", json={"persoon": ADMINISTRATOR}).headers["set-cookie"]
    signing_out = client.delete("/api/v1/sessie").headers["set-cookie"]
    for cookie in (signing_in, signing_out):
        assert re.sub(pattern, lambda match: match[1] or "", cookie, count=1) == cookie
    for cookie in ("ander=1; Path=/", signing_in + "; Domain=example.nl", f"x{signing_in}"):
        assert re.sub(pattern, lambda match: match[1] or "", cookie, count=1) == ""
