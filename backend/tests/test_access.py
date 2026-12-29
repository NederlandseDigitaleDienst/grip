"""Every route has a permission, every field a data class, and nobody gets more than their role allows.

These tests are generated from the routes, so a new route or field is tested without a change here.
"""

import json
import os
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Annotated, Any, get_args

import httpx2
import pytest
import regelhet_client
from fastapi import APIRouter, Depends, FastAPI
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
from pydantic import BaseModel
from scratch_database import scratch_database
from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.orm import Session
from starlette.routing import Route

from grip import live
from grip.access import ALLOWED, READABLE, DataClass, Permission, Role, may_do, may_read
from grip.access.routes import PUBLIC, Everyone, Requires, UndeclaredRouteError, declared_permissions
from grip.app import create_app
from grip.db.models import Person, RoleGrant, SignInMethod
from grip.example_instance.setup import MINISTRY, PEOPLE, PROGRAMME
from grip.regelhet.client import RegelHet
from grip.sessions import CurrentPerson
from grip.settings import Settings

PERSON = {role: str(identifier) for identifier, _, role, _ in PEOPLE}
NEWCOMER = uuid.UUID("00000000-0000-4000-8000-000000000099")
# What fills the parameters of a path. A route with another parameter needs a line here.
PARAMETERS = {"persoon": PERSON[Role.TEAM], "jaar": 2027, "id": "C-1"}

APP = create_app(Settings(database_url="postgresql://grip@127.0.0.1:1/grip", example_instance=True))
ROUTES = declared_permissions(APP)
# Everyone who can send a request: the person to sign in as, and the role.
WHO: dict[str, tuple[str | None, Role | None]] = {
    "niemand": (None, None),
    "zonder rol": (str(NEWCOMER), None),
    **{role.value: (PERSON[role], role) for role in Role},
}


def record_facts() -> None:
    """Invented facts in the test RegelHet, so the routes of the budget have rows to show."""
    regelhet = RegelHet(regelhet_client.empty_regelhet(), regelhet_client.INSTANCE, regelhet_client.GRANTER)
    person, year = uuid.UUID(PERSON[Role.TEAM]), [{"jaar": 2027, "bedrag": 100000, "indicatief": False}]
    line = {"begrotingsregel": "R-1", "activiteit": "A-1", "functie": False, "jaren": [{"jaar": 2027, "bedrag": 500}]}
    facts_in_order: list[tuple[str, Any]] = [
        ("toekenning_budget#1#TOEKENNING", regelhet_client.GRANT | {"jaren": year}),
        ("planning_budget#1#BEGROTINGSREGEL", regelhet_client.MOZA | line),
        (
            "claim_op_budget#1#CLAIM",
            regelhet_client.MOZA | regelhet_client.CLAIM | {"claim": "C-1", "soort": "opdracht"},
        ),
    ]
    for fact, fields in facts_in_order:
        regelhet.record(person, uuid.uuid4(), fact, fields)
    regelhet.close()


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    record_facts()
    with scratch_database() as url:
        settings = Settings(database_url=url, example_instance=True, regelhet_url=os.environ["GRIP_REGELHET_TEST_URL"])
        # The stream of signals ends after the first one, because a test client waits for the whole answer.
        with (
            pytest.MonkeyPatch.context() as patch,
            TestClient(create_app(settings), base_url="https://grip.example") as client,
        ):
            patch.setattr(live, "CHECK", 0)
            patch.setattr(live, "may_still_follow", lambda _request: False)
            engine = create_engine(url)
            with Session(engine) as database, database.begin():
                database.add(Person(id=NEWCOMER, name="Nora Nieuw"))
                database.flush()
                database.add(SignInMethod(person_id=NEWCOMER, issuer="voorbeeld", subject="nora"))
            engine.dispose()
            yield client


def sign_in(client: TestClient, person: str | None) -> None:
    client.cookies.clear()
    if person is not None:
        assert client.post("/api/v1/sessie", json={"persoon": person}).status_code == 201


def classes(model: Any) -> dict[str, DataClass | None]:
    """The data class of every field in the answer of a route, by its path."""
    if isinstance(model, type) and issubclass(model, BaseModel):
        found: dict[str, DataClass | None] = {}
        for name, field in model.model_fields.items():
            declared = [entry for entry in field.metadata if isinstance(entry, DataClass)]
            found[name] = declared[0] if len(declared) == 1 else None
            found |= {f"{name}.{below}": value for below, value in classes(field.annotation).items()}
        return found
    return {name: value for argument in get_args(model) for name, value in classes(argument).items()}


def present(answer: Any, path: str = "") -> set[str]:
    if isinstance(answer, list):
        return {name for entry in answer for name in present(entry, path)}
    if isinstance(answer, dict):
        below = {name for key, value in answer.items() for name in present(value, f"{path}{key}.")}
        return below | {f"{path}{key}" for key in answer}
    return set()


def answers(app: FastAPI) -> dict[tuple[str, str], Any]:
    contexts = [context for context in iter_route_contexts(app.routes) if context.path != app.openapi_url]
    return {
        # A route that keeps sending has the model of one signal.
        (method, str(context.path)): getattr(context.original_route, "response_model", None)
        or getattr(context.original_route, "stream_item_type", None)
        for context in contexts
        for method in context.methods or ()
    }


def content(response: httpx2.Response) -> Any:
    """What an answer holds. Of a stream that is every signal."""
    if response.headers["content-type"].startswith("text/event-stream"):
        lines = response.text.splitlines()
        return [json.loads(line.removeprefix("data: ")) for line in lines if line.startswith("data: ")]
    return response.json()


def test_every_field_of_an_answer_has_a_data_class() -> None:
    for route, model in answers(APP).items():
        assert [name for name, data_class in classes(model).items() if data_class is None] == [], route


def test_an_answer_without_a_model_is_only_an_empty_one() -> None:
    assert [route for route, model in answers(APP).items() if not classes(model)] == [("DELETE", "/api/v1/sessie")]


def refusal(status: int, title: str, detail: str) -> dict[str, object]:
    return {"title": title, "status": status, "detail": detail}


@pytest.mark.parametrize("who", WHO)
@pytest.mark.parametrize("route", ROUTES, ids=" ".join)
def test_nobody_gets_more_than_the_role_allows(client: TestClient, route: tuple[str, str], who: str) -> None:
    method, path = route
    person, role = WHO[who]
    permission = ROUTES[route]
    sign_in(client, person)
    # Without a body, so a write that is let through changes nothing.
    response = client.request(method, path.format(**PARAMETERS))
    if permission is Permission.PUBLIC:
        assert response.status_code not in (401, 403)
    elif person is None:
        assert response.status_code == 401
    elif permission is Permission.OWN_SESSION or (role is not None and permission in ALLOWED[role]):
        assert response.status_code == (200 if method == "GET" else 400)
    else:
        assert (response.status_code, response.json()) == (
            403,
            refusal(403, "Geen toegang", "Dit mag je niet zien of doen."),
        )
    if response.status_code == 200 and role is not None:
        known = classes(answers(APP)[route])
        for name in present(content(response)):
            data_class = known[name]
            assert data_class is not None
            assert may_read(role, data_class), f"{role} reads {name}"


@pytest.mark.parametrize("who", WHO)
def test_every_role_gets_the_organisations_and_nobody_else(client: TestClient, who: str) -> None:
    person, role = WHO[who]
    sign_in(client, person)
    response = client.get("/api/v1/organisaties")
    if role is None:
        assert response.status_code == (401 if person is None else 403)
        assert "Voorbeeld" not in response.text
    else:
        assert (response.status_code, response.json()) == (
            200,
            [
                {"id": str(MINISTRY), "naam": "Ministerie van Voorbeelden"},
                {"id": str(PROGRAMME), "naam": "Programma Voorbeeld"},
            ],
        )
    route = ("GET", "/api/v1/organisaties")
    assert ROUTES[route] is Permission.READ_BUDGET
    assert classes(answers(APP)[route]) == {"id": DataClass.BASIC, "naam": DataClass.BASIC}


def test_what_everyone_sees_is_basic() -> None:
    for route, permission in ROUTES.items():
        if permission in (Permission.PUBLIC, Permission.OWN_SESSION):
            assert set(classes(answers(APP)[route]).values()) <= {DataClass.BASIC}, route


def test_a_server_with_a_route_without_a_permission_does_not_start() -> None:
    def bare() -> None: ...

    def signed_in_only(person: CurrentPerson) -> None: ...

    def twice(person: Annotated[None, Depends(Requires(Permission.MANAGE_PEOPLE))]) -> None: ...

    router = APIRouter()
    router.add_api_route("/kaal", bare)
    routes: list[Callable[[FastAPI], object]] = [
        lambda app: app.add_api_route("/kaal", bare),
        lambda app: app.include_router(router),
        lambda app: app.add_api_route("/ingelogd", signed_in_only),
        lambda app: app.add_api_route("/dubbel", twice, dependencies=[PUBLIC]),
        lambda app: app.router.routes.append(Route("/starlette", bare)),
        lambda app: app.add_api_websocket_route("/ws", bare),
        lambda app: app.mount("/map", FastAPI()),
    ]
    for add in routes:
        app = FastAPI(docs_url=None, redoc_url=None)
        assert declared_permissions(app) == {}
        add(app)
        with pytest.raises(UndeclaredRouteError):
            declared_permissions(app)


def test_the_marker_of_a_public_route_cannot_carry_another_permission() -> None:
    assert Everyone().permission is Permission.PUBLIC


def test_who_may_read_and_do_what() -> None:
    readers = {data_class: {role for role in Role if may_read(role, data_class)} for data_class in DataClass}
    assert readers == {
        DataClass.BASIC: set(Role),
        DataClass.FINANCIAL: set(Role),
        DataClass.STAFFING: {Role.ADMINISTRATOR, Role.TEAM, Role.READER},
        DataClass.RATE: set(),
    }
    assert {role for role in Role if may_do(role, Permission.MANAGE_PEOPLE)} == {Role.ADMINISTRATOR}
    assert READABLE.keys() == ALLOWED.keys() == set(Role)
    assert not any(may_read(None, data_class) for data_class in DataClass)
    assert not any(may_do(None, permission) for permission in Permission)


@pytest.fixture
def administrator() -> Iterator[tuple[TestClient, Session]]:
    regelhet_client.empty_regelhet()
    with scratch_database() as url:
        settings = Settings(database_url=url, example_instance=True)
        with TestClient(create_app(settings), base_url="https://grip.example") as client:
            engine = create_engine(url)
            sign_in(client, PERSON[Role.ADMINISTRATOR])
            with Session(engine) as database:
                yield client, database
            engine.dispose()


def give(client: TestClient, person: str, role: str, organisation: uuid.UUID = PROGRAMME) -> tuple[int, Any]:
    response = client.put(f"/api/v1/personen/{person}/rol", json={"rol": role, "organisatie": str(organisation)})
    return response.status_code, response.json()


def test_an_administrator_gives_a_role_and_the_previous_one_stays_on_record(
    administrator: tuple[TestClient, Session],
) -> None:
    client, database = administrator
    status, answer = give(client, PERSON[Role.TEAM], "team_totalen", MINISTRY)
    assert (status, answer["rol"], answer["organisatie"]["id"]) == (200, "team_totalen", str(MINISTRY))
    assert answer in client.get("/api/v1/personen").json()
    query = (
        select(RoleGrant).where(RoleGrant.person_id == uuid.UUID(PERSON[Role.TEAM])).order_by(RoleGrant.granted_from)
    )
    before, now = database.scalars(query)
    assert (before.role, before.granted_until, before.granted_by) == ("team", now.granted_from, None)
    assert (now.role, now.granted_until, now.granted_by) == (
        "team_totalen",
        None,
        uuid.UUID(PERSON[Role.ADMINISTRATOR]),
    )


def test_the_same_role_again_records_nothing(administrator: tuple[TestClient, Session]) -> None:
    client, database = administrator
    assert give(client, PERSON[Role.TEAM], "team")[0] == 200
    assert database.scalar(select(func.count()).select_from(RoleGrant)) == len(PEOPLE)


def test_a_changed_role_counts_in_a_session_that_is_already_open(administrator: tuple[TestClient, Session]) -> None:
    client, _ = administrator
    assert give(client, PERSON[Role.TEAM], "beheerder")[0] == 200
    assert give(client, PERSON[Role.ADMINISTRATOR], "team")[0] == 200
    assert client.get("/api/v1/personen").status_code == 403


def test_the_last_administrator_stays(administrator: tuple[TestClient, Session]) -> None:
    client, database = administrator
    status, answer = give(client, PERSON[Role.ADMINISTRATOR], "team")
    assert (status, answer["detail"]) == (
        409,
        "Er moet een beheerder zijn die kan inloggen. Geef eerst iemand anders die rol.",
    )
    assert client.get("/api/v1/ik").json()["rol"] == "beheerder"
    assert database.scalar(select(func.count()).select_from(RoleGrant)) == len(PEOPLE)
    # On behalf of another organisation the person is still an administrator.
    assert give(client, PERSON[Role.ADMINISTRATOR], "beheerder", MINISTRY)[0] == 200


def test_someone_without_a_name_or_a_role_can_get_one(administrator: tuple[TestClient, Session]) -> None:
    client, database = administrator
    team = uuid.UUID(PERSON[Role.TEAM])
    database.execute(update(RoleGrant).where(RoleGrant.person_id == team).values(granted_until=func.now()))
    database.execute(update(Person).where(Person.id == team).values(name=None))
    database.commit()
    [person] = [person for person in client.get("/api/v1/personen").json() if person["id"] == str(team)]
    assert person == {"id": str(team), "naam": None, "rol": None, "organisatie": None}
    assert give(client, str(team), "meelezer")[0] == 200


def test_an_unknown_person_organisation_or_role_is_refused(administrator: tuple[TestClient, Session]) -> None:
    client, _ = administrator
    unknown = uuid.uuid4()
    assert give(client, str(unknown), "team") == (404, refusal(404, "Niet gevonden", "Deze persoon bestaat niet."))
    assert give(client, PERSON[Role.TEAM], "team", unknown) == (
        400,
        refusal(400, "Ongeldig verzoek", "Deze organisatie bestaat niet."),
    )
    assert give(client, PERSON[Role.TEAM], "directeur")[0] == 400


def test_an_administrator_who_cannot_sign_in_does_not_count(administrator: tuple[TestClient, Session]) -> None:
    client, database = administrator
    database.add(Person(id=NEWCOMER, name="Nora Nieuw"))
    database.commit()
    assert give(client, str(NEWCOMER), "beheerder")[0] == 200
    assert give(client, PERSON[Role.ADMINISTRATOR], "team")[0] == 409
    # A real way to sign in is of no use on an example.
    method = SignInMethod(person_id=NEWCOMER, issuer="https://inloggen.example.nl", subject="nora")
    database.add(method)
    database.commit()
    assert give(client, PERSON[Role.ADMINISTRATOR], "team")[0] == 409
    method.issuer = "voorbeeld"
    database.commit()
    assert give(client, PERSON[Role.ADMINISTRATOR], "team")[0] == 200


def give_while_another_change_is_in_flight(
    client: TestClient, database: Session, change: Callable[[], None]
) -> tuple[int, Any]:
    """Let Mees become an administrator with a request that waits until this other change is committed."""
    database.execute(text("LOCK TABLE roltoekenning IN SHARE ROW EXCLUSIVE MODE"))
    with ThreadPoolExecutor() as pool:
        request = pool.submit(give, client, PERSON[Role.READER], "beheerder")
        waiting = text(
            "SELECT count(*) FROM pg_locks WHERE NOT granted AND mode = 'ShareRowExclusiveLock' "
            "AND database = (SELECT oid FROM pg_database WHERE datname = current_database())"
        )
        deadline = time.monotonic() + 10
        while database.scalar(waiting) == 0:
            assert time.monotonic() < deadline, "the request never waited for the lock"
            time.sleep(0.01)
        change()
        database.commit()
        return request.result(timeout=10)


def replace_role(database: Session, person: str, role: Role) -> None:
    held = (RoleGrant.person_id == uuid.UUID(person), RoleGrant.granted_until.is_(None))
    moment = database.scalars(select(func.clock_timestamp())).one()
    database.execute(update(RoleGrant).where(*held).values(granted_until=moment))
    grant = RoleGrant(person_id=uuid.UUID(person), role=role, organisation_id=PROGRAMME, granted_from=moment)
    database.add(grant)
    database.flush()


def test_who_loses_the_role_while_a_request_waits_gives_no_role(administrator: tuple[TestClient, Session]) -> None:
    client, database = administrator

    def lose() -> None:
        replace_role(database, PERSON[Role.TEAM], Role.ADMINISTRATOR)
        replace_role(database, PERSON[Role.ADMINISTRATOR], Role.TEAM)

    assert give_while_another_change_is_in_flight(client, database, lose)[0] == 403
    held = select(RoleGrant.role).where(
        RoleGrant.person_id == uuid.UUID(PERSON[Role.READER]), RoleGrant.granted_until.is_(None)
    )
    assert database.scalars(held).all() == ["meelezer"]


def test_a_role_given_while_a_request_waits_ends_after_it_began(administrator: tuple[TestClient, Session]) -> None:
    client, database = administrator
    reader = uuid.UUID(PERSON[Role.READER])
    status, _ = give_while_another_change_is_in_flight(
        client, database, lambda: replace_role(database, str(reader), Role.TEAM)
    )
    assert status == 200
    grants = database.scalars(
        select(RoleGrant).where(RoleGrant.person_id == reader).order_by(RoleGrant.granted_from)
    ).all()
    assert [grant.role for grant in grants] == ["meelezer", "team", "beheerder"]
    assert grants[1].granted_from < grants[2].granted_from
    assert [grant.granted_until for grant in grants] == [grants[1].granted_from, grants[2].granted_from, None]


def test_a_clock_that_was_set_back_does_not_stop_a_new_role(administrator: tuple[TestClient, Session]) -> None:
    client, database = administrator
    team = uuid.UUID(PERSON[Role.TEAM])
    later = func.now() + timedelta(hours=1)
    database.execute(update(RoleGrant).where(RoleGrant.person_id == team).values(granted_from=later))
    database.commit()
    assert give(client, str(team), "meelezer")[0] == 200
