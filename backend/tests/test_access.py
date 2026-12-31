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
from everyone import BO, EVERY_ACCESS, MEES, PERSON, TEAM, TESS, called
from fastapi import APIRouter, Depends, FastAPI, WebSocket
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
from pydantic import BaseModel
from scratch_database import scratch_database
from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.orm import Session
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocketDisconnect

from grip import live
from grip.access import (
    ALLOWED,
    ALLOWED_AT,
    READABLE,
    Access,
    BudgetLevel,
    DataClass,
    Permission,
    Role,
    may_do,
    may_read,
)
from grip.access.routes import (
    PUBLIC,
    Everyone,
    Requires,
    RequiresOnSocket,
    UndeclaredRouteError,
    declared_permissions,
)
from grip.app import create_app
from grip.db.models import Draft, Person, RoleGrant, SignInMethod
from grip.drafts.document import new_document
from grip.example_instance.setup import ADMINISTRATOR, MINISTRY, PEOPLE, PROGRAMME
from grip.recording import APPROVAL, ASSIGNMENT, REQUEST
from grip.regelhet.client import RegelHet
from grip.sessions import CurrentPerson
from grip.settings import Settings

NEWCOMER = uuid.UUID("00000000-0000-4000-8000-000000000099")
# What fills the parameters of a path. A route with another parameter needs a line here.
# A claim and a draft have the same identifier.
A_CLAIM, NOTHING = uuid.UUID(int=1), uuid.UUID(int=0)
PARAMETERS = {"persoon": PERSON[TEAM], "roltoekenning": NOTHING, "jaar": 2027, "id": A_CLAIM}

APP = create_app(Settings(database_url="postgresql://grip@127.0.0.1:1/grip", example_instance=True))
ROUTES = declared_permissions(APP)
# Everyone who can send a request: the person to sign in as, and what that person may.
WHO: dict[str, tuple[str | None, Access | None]] = {
    "niemand": (None, None),
    "zonder rol": (str(NEWCOMER), None),
    **{called(access): (person, access) for access, person in PERSON.items()},
}


def record_facts() -> None:
    """Invented facts in the test RegelHet, so the routes that read have rows to show."""
    regelhet = RegelHet(regelhet_client.empty_regelhet(), regelhet_client.INSTANCE, regelhet_client.GRANTER)
    person, year = TESS, [{"jaar": 2027, "bedrag": 100000, "indicatief": False}]
    line = {"begrotingsregel": "R-1", "activiteit": "A-1", "functie": False, "jaren": [{"jaar": 2027, "bedrag": 500}]}
    facts_in_order: list[tuple[str, Any]] = [
        ("toekenning_budget#1#TOEKENNING", regelhet_client.GRANT | {"jaren": year}),
        ("planning_budget#1#BEGROTINGSREGEL", regelhet_client.MOZA | line),
        (
            "claim_op_budget#1#CLAIM",
            regelhet_client.MOZA | regelhet_client.CLAIM | {"claim": str(A_CLAIM), "soort": "opdracht"},
        ),
        (
            "mandaatregister#1#MANDAAT",
            regelhet_client.MOZA | regelhet_client.MANDATE | {"zelf_beslissen": True, "vanaf": "2026-01-01"},
        ),
        (
            "mandaatregister#2#FUNCTIEVERVULLING",
            regelhet_client.MOZA | regelhet_client.FUNCTION_HELD | {"persoon": str(person), "vanaf": "2026-01-01"},
        ),
    ]
    for fact, fields in facts_in_order:
        regelhet.record(person, uuid.uuid4(), fact, fields)
    asked: Any = regelhet_client.MOZA | regelhet_client.CLAIM | {"claim": "C-2", "soort": "uitgave"}
    claim = regelhet.record(person, uuid.uuid4(), "claim_op_budget#1#CLAIM", asked)
    about_it: list[tuple[str, Any]] = [
        (REQUEST, {"toelichting": "T-1", "ten_gunste_van": None}),
        (ASSIGNMENT, {"beslisser": str(person)}),
        (APPROVAL, {"mandaat": regelhet_client.MANDATE["mandaat"], "bedrag": asked["schatting"], "reden": None}),
    ]
    for fact, fields in about_it:
        regelhet.record(person, uuid.uuid4(), fact, regelhet_client.MOZA | fields, claim)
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
                database.add(Draft(id=A_CLAIM, description="Verzonnen", made_by=TESS, document=new_document()))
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
    assert [route for route, model in answers(APP).items() if not classes(model)] == [
        ("DELETE", "/api/v1/sessie"),
        ("DELETE", "/api/v1/concepten/{id}"),
    ]


def refusal(status: int, title: str, detail: str) -> dict[str, object]:
    return {"title": title, "status": status, "detail": detail}


@pytest.mark.parametrize("who", WHO)
@pytest.mark.parametrize("route", [route for route in ROUTES if route[0] != "WEBSOCKET"], ids=" ".join)
def test_nobody_gets_more_than_the_role_allows(client: TestClient, route: tuple[str, str], who: str) -> None:
    method, path = route
    person, access = WHO[who]
    permission = ROUTES[route]
    sign_in(client, person)
    # Without a body, so a write that is let through changes nothing. What would be thrown away does not exist.
    nothing = {"id": NOTHING} if method == "DELETE" else {}
    response = client.request(method, path.format(**PARAMETERS | nothing))
    if permission is Permission.PUBLIC:
        assert response.status_code not in (401, 403)
    elif person is None:
        assert response.status_code == 401
    elif permission is Permission.OWN_SESSION or (
        access is not None and permission in ALLOWED[access.role] | ALLOWED_AT[access.level]
    ):
        without_a_body = 404 if method == "DELETE" else 400
        assert response.status_code == (200 if method == "GET" else without_a_body)
    else:
        assert (response.status_code, response.json()) == (
            403,
            refusal(403, "Geen toegang", "Dit mag je niet zien of doen."),
        )
    if response.status_code == 200 and access is not None:
        known = classes(answers(APP)[route])
        for name in present(content(response)):
            data_class = known[name]
            assert data_class is not None
            assert may_read([access], data_class), f"{who} reads {name}"


@pytest.mark.parametrize("who", WHO)
@pytest.mark.parametrize("path", [path for method, path in ROUTES if method == "WEBSOCKET"])
def test_nobody_opens_a_socket_that_the_role_does_not_allow(client: TestClient, path: str, who: str) -> None:
    person, access = WHO[who]
    sign_in(client, person)
    address = f"wss://grip.example{path.format(**PARAMETERS)}"
    with client.websocket_connect(address, headers={"Origin": "https://grip.example"}) as socket:
        if access is not None and may_do([access], ROUTES["WEBSOCKET", path]):
            assert socket.receive_bytes()
        else:
            with pytest.raises(WebSocketDisconnect) as closed:
                socket.receive_bytes()
            assert closed.value.code == (4401 if person is None else 4403)


@pytest.mark.parametrize("who", WHO)
def test_every_role_gets_the_organisations_and_nobody_else(client: TestClient, who: str) -> None:
    person, access = WHO[who]
    sign_in(client, person)
    response = client.get("/api/v1/organisaties")
    if access is None:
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

    async def bare_socket(socket: WebSocket) -> None: ...

    # Holds a connection to the database for as long as the socket is open, and lets any site in.
    async def like_a_request(
        socket: WebSocket, person: Annotated[None, Depends(Requires(Permission.READ_BUDGET))]
    ) -> None: ...

    def on_a_request(person: Annotated[None, Depends(RequiresOnSocket(Permission.READ_BUDGET))]) -> None: ...

    router = APIRouter()
    router.add_api_route("/kaal", bare)
    sockets = APIRouter()
    sockets.add_api_websocket_route("/ws", bare_socket)
    routes: list[Callable[[FastAPI], object]] = [
        lambda app: app.add_api_route("/kaal", bare),
        lambda app: app.include_router(router),
        lambda app: app.add_api_route("/ingelogd", signed_in_only),
        lambda app: app.add_api_route("/dubbel", twice, dependencies=[PUBLIC]),
        lambda app: app.router.routes.append(Route("/starlette", bare)),
        lambda app: app.add_api_websocket_route("/ws", bare),
        lambda app: app.add_api_websocket_route("/ws", bare_socket),
        lambda app: app.add_api_websocket_route("/ws", bare_socket, dependencies=[PUBLIC]),
        lambda app: app.add_api_websocket_route("/ws", like_a_request),
        lambda app: app.include_router(sockets),
        lambda app: app.router.routes.append(WebSocketRoute("/starlette", bare_socket)),
        lambda app: app.add_api_route("/verkeerd", on_a_request),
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
    readers = {
        data_class: {access for access in EVERY_ACCESS if may_read([access], data_class)} for data_class in DataClass
    }
    levels = {data_class: {one.level for one in found} for data_class, found in readers.items()}
    assert readers[DataClass.BASIC] == readers[DataClass.FINANCIAL] == set(EVERY_ACCESS)
    assert levels[DataClass.DERIVABLE] == {BudgetLevel.ALL, BudgetLevel.WITHOUT_FUNCTIONS}
    assert levels[DataClass.STAFFING] == {BudgetLevel.ALL}
    assert readers[DataClass.RATE] == set()
    # What someone reads of the budget is up to the level alone.
    assert all(found == {one for one in EVERY_ACCESS if one.level in levels[each]} for each, found in readers.items())
    able = {permission: {one for one in EVERY_ACCESS if may_do([one], permission)} for permission in Permission}
    # Whether someone decides on a request is up to the mandate, and not to the role.
    assert able[Permission.DECIDE_REQUEST] == set(EVERY_ACCESS)
    for permission in (Permission.MANAGE_PEOPLE, Permission.RECORD_BUDGET, Permission.MANAGE_MANDATES):
        assert able[permission] == {ADMINISTRATOR}
    assert able[Permission.READ_BUDGET] == set(EVERY_ACCESS)
    assert able[Permission.REQUEST_EXPENSE] == {one for one in EVERY_ACCESS if one.role is not Role.READER}
    assert {one.level for one in able[Permission.READ_HISTORY]} == {BudgetLevel.ALL, BudgetLevel.WITHOUT_FUNCTIONS}
    assert (ALLOWED.keys(), ALLOWED_AT.keys(), READABLE.keys()) == (set(Role), set(BudgetLevel), set(BudgetLevel))
    assert not any(may_read([], data_class) for data_class in DataClass)
    assert not any(may_do([], permission) for permission in Permission)


@pytest.mark.parametrize("one", EVERY_ACCESS, ids=called)
@pytest.mark.parametrize("other", EVERY_ACCESS, ids=called)
def test_what_someone_may_is_the_sum_of_the_roles(one: Access, other: Access) -> None:
    both = [one, other]
    for data_class in DataClass:
        assert may_read(both, data_class) == (may_read([one], data_class) or may_read([other], data_class))
    for permission in Permission:
        assert may_do(both, permission) == (may_do([one], permission) or may_do([other], permission))
    # One level always holds the other, so the widest one counts and a lower one takes nothing away.
    assert READABLE[one.level] <= READABLE[other.level] or READABLE[other.level] <= READABLE[one.level]


@pytest.fixture
def administrator() -> Iterator[tuple[TestClient, Session]]:
    regelhet_client.empty_regelhet()
    with scratch_database() as url:
        settings = Settings(database_url=url, example_instance=True)
        with TestClient(create_app(settings), base_url="https://grip.example") as client:
            engine = create_engine(url)
            sign_in(client, str(BO))
            with Session(engine) as database:
                yield client, database
            engine.dispose()


def give(
    client: TestClient, person: uuid.UUID, role: str, organisation: uuid.UUID = PROGRAMME, level: str = "alles"
) -> tuple[int, Any]:
    body = {"rol": role, "budgetinzage": level, "organisatie": str(organisation)}
    response = client.post(f"/api/v1/personen/{person}/rollen", json=body)
    return response.status_code, response.json()


def end(client: TestClient, person: uuid.UUID, role: str, organisation: uuid.UUID = PROGRAMME) -> tuple[int, Any]:
    """End a role that the person has now."""
    [found] = [one for one in client.get("/api/v1/personen").json() if one["id"] == str(person)]
    [grant] = [
        one["id"] for one in found["rollen"] if (one["rol"], one["organisatie"]["id"]) == (role, str(organisation))
    ]
    response = client.delete(f"/api/v1/personen/{person}/rollen/{grant}")
    return response.status_code, response.json()


def roles_of(answer: Any) -> list[tuple[str, str, str]]:
    return [(one["rol"], one["budgetinzage"], one["organisatie"]["naam"]) for one in answer["rollen"]]


def test_an_administrator_gives_a_role_beside_the_others_and_ends_one(
    administrator: tuple[TestClient, Session],
) -> None:
    client, database = administrator
    status, answer = give(client, TESS, "meelezer", MINISTRY, "alleen_totalen")
    both = [
        ("team", "alles", "Programma Voorbeeld"),
        ("meelezer", "alleen_totalen", "Ministerie van Voorbeelden"),
    ]
    assert (status, roles_of(answer)) == (200, both)
    assert answer in client.get("/api/v1/personen").json()
    status, answer = end(client, TESS, "team")
    assert (status, roles_of(answer)) == (200, both[1:])
    assert answer in client.get("/api/v1/personen").json()
    ended, holds = database.scalars(
        select(RoleGrant).where(RoleGrant.person_id == TESS).order_by(RoleGrant.granted_from)
    )
    assert (ended.role, ended.granted_by, ended.ended_by) == ("team", None, BO)
    assert ended.granted_until is not None
    assert (holds.role, holds.level, holds.granted_by, holds.granted_until) == ("meelezer", "alleen_totalen", BO, None)


def test_the_same_question_again_changes_nothing(administrator: tuple[TestClient, Session]) -> None:
    client, database = administrator
    first = give(client, TESS, "meelezer")
    assert give(client, TESS, "meelezer") == first
    assert database.scalar(select(func.count()).select_from(RoleGrant)) == len(PEOPLE) + 1
    grant = first[1]["rollen"][1]["id"]
    ended = [client.delete(f"/api/v1/personen/{TESS}/rollen/{grant}") for _ in range(2)]
    assert [response.status_code for response in ended] == [200, 200]
    assert ended[0].json() == ended[1].json()


def test_a_role_with_another_level_first_needs_the_end_of_the_one_that_holds(
    administrator: tuple[TestClient, Session],
) -> None:
    client, _ = administrator
    status, answer = give(client, TESS, "team", level="alleen_totalen")
    assert (status, answer["detail"]) == (
        409,
        "Deze persoon heeft deze rol al, en ziet een ander deel van het budget. Beëindig die rol eerst.",
    )
    # On behalf of another organisation it is another role.
    assert give(client, TESS, "team", MINISTRY, "alleen_totalen")[0] == 200
    assert end(client, TESS, "team")[0] == 200
    status, answer = give(client, TESS, "team", level="alleen_totalen")
    assert (status, {level for _, level, _ in roles_of(answer)}) == (200, {"alleen_totalen"})


def test_an_administrator_always_sees_the_whole_budget(administrator: tuple[TestClient, Session]) -> None:
    client, _ = administrator
    for level in ("zonder_functieregels", "alleen_totalen"):
        assert give(client, TESS, "beheerder", level=level)[0] == 400
    body = {"rol": "team", "organisatie": str(MINISTRY)}
    assert client.post(f"/api/v1/personen/{TESS}/rollen", json=body).status_code == 400


def test_a_session_that_is_already_open_gets_the_sum_of_the_roles_that_hold(
    administrator: tuple[TestClient, Session],
) -> None:
    client, _ = administrator
    other = TestClient(client.app, base_url="https://grip.example")
    sign_in(other, PERSON[TEAM])
    assert other.get("/api/v1/personen").status_code == 403
    assert give(client, TESS, "beheerder", MINISTRY)[0] == 200
    assert (other.get("/api/v1/personen").status_code, other.get("/api/v1/organisaties").status_code) == (200, 200)
    assert end(client, TESS, "beheerder", MINISTRY)[0] == 200
    assert (other.get("/api/v1/personen").status_code, other.get("/api/v1/organisaties").status_code) == (403, 200)
    # Without any role there is nothing left but the session itself.
    assert end(client, TESS, "team")[0] == 200
    assert other.get("/api/v1/organisaties").status_code == 403
    assert other.get("/api/v1/ik").json() == {"id": str(TESS), "naam": "Tess Team", "rollen": []}


def test_the_last_administrator_stays(administrator: tuple[TestClient, Session]) -> None:
    client, database = administrator
    status, answer = end(client, BO, "beheerder")
    assert (status, answer["detail"]) == (
        409,
        "Er moet een beheerder zijn die kan inloggen. Geef eerst iemand anders die rol.",
    )
    # A role beside it takes nothing away.
    assert give(client, BO, "team")[0] == 200
    assert end(client, BO, "beheerder")[0] == 409
    # The same role on behalf of another organisation is enough, also of the same person.
    assert give(client, BO, "beheerder", MINISTRY)[0] == 200
    assert end(client, BO, "beheerder")[0] == 200
    assert end(client, BO, "beheerder", MINISTRY)[0] == 409
    assert give(client, TESS, "beheerder")[0] == 200
    assert end(client, BO, "beheerder", MINISTRY)[0] == 200
    assert client.get("/api/v1/personen").status_code == 403
    held = select(RoleGrant.person_id).where(RoleGrant.role == "beheerder", RoleGrant.granted_until.is_(None))
    assert database.scalars(held).all() == [TESS]


def test_someone_without_a_name_or_a_role_can_get_one(administrator: tuple[TestClient, Session]) -> None:
    client, database = administrator
    database.execute(update(RoleGrant).where(RoleGrant.person_id == TESS).values(granted_until=func.now()))
    database.execute(update(Person).where(Person.id == TESS).values(name=None))
    database.commit()
    [person] = [person for person in client.get("/api/v1/personen").json() if person["id"] == str(TESS)]
    assert person == {"id": str(TESS), "naam": None, "rollen": []}
    assert give(client, TESS, "meelezer")[0] == 200


def test_an_unknown_person_organisation_or_role_is_refused(administrator: tuple[TestClient, Session]) -> None:
    client, _ = administrator
    unknown = uuid.uuid4()
    assert give(client, unknown, "team") == (404, refusal(404, "Niet gevonden", "Deze persoon bestaat niet."))
    assert give(client, TESS, "team", unknown) == (
        400,
        refusal(400, "Ongeldig verzoek", "Deze organisatie bestaat niet."),
    )
    assert give(client, TESS, "directeur")[0] == 400
    # What was a role before is a level now.
    assert give(client, TESS, "team_totalen")[0] == 400
    [mine] = client.get("/api/v1/ik").json()["rollen"]
    for person, grant in ((TESS, unknown), (TESS, mine["id"]), (unknown, mine["id"])):
        response = client.delete(f"/api/v1/personen/{person}/rollen/{grant}")
        assert (response.status_code, response.json()["detail"]) == (404, "Deze persoon heeft deze rol nooit gehad.")
    assert client.get("/api/v1/ik").json()["rollen"] == [mine]


def test_an_administrator_who_cannot_sign_in_does_not_count(administrator: tuple[TestClient, Session]) -> None:
    client, database = administrator
    database.add(Person(id=NEWCOMER, name="Nora Nieuw"))
    database.commit()
    assert give(client, NEWCOMER, "beheerder")[0] == 200
    assert end(client, BO, "beheerder")[0] == 409
    # A real way to sign in is of no use on an example.
    method = SignInMethod(person_id=NEWCOMER, issuer="https://inloggen.example.nl", subject="nora")
    database.add(method)
    database.commit()
    assert end(client, BO, "beheerder")[0] == 409
    method.issuer = "voorbeeld"
    database.commit()
    assert end(client, BO, "beheerder")[0] == 200


def give_while_another_change_is_in_flight(
    client: TestClient, database: Session, change: Callable[[], None]
) -> tuple[int, Any]:
    """Let Mees become an administrator with a request that waits until this other change is committed."""
    database.execute(text("LOCK TABLE roltoekenning IN SHARE ROW EXCLUSIVE MODE"))
    with ThreadPoolExecutor() as pool:
        request = pool.submit(give, client, MEES, "beheerder")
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


def end_by_hand(database: Session, person: uuid.UUID) -> None:
    held = (RoleGrant.person_id == person, RoleGrant.granted_until.is_(None))
    database.execute(update(RoleGrant).where(*held).values(granted_until=func.clock_timestamp()))


def add_by_hand(database: Session, person: uuid.UUID, role: Role) -> None:
    moment = database.scalars(select(func.clock_timestamp())).one()
    row = RoleGrant(person_id=person, role=role, level="alles", organisation_id=PROGRAMME, granted_from=moment)
    database.add(row)
    database.flush()


def test_who_loses_the_role_while_a_request_waits_gives_no_role(administrator: tuple[TestClient, Session]) -> None:
    client, database = administrator

    def lose() -> None:
        add_by_hand(database, TESS, Role.ADMINISTRATOR)
        end_by_hand(database, BO)

    assert give_while_another_change_is_in_flight(client, database, lose)[0] == 403
    held = select(RoleGrant.role).where(RoleGrant.person_id == MEES, RoleGrant.granted_until.is_(None))
    assert database.scalars(held).all() == ["meelezer"]


def test_a_role_that_someone_adds_while_a_request_waits_stays_beside_it(
    administrator: tuple[TestClient, Session],
) -> None:
    client, database = administrator
    status, answer = give_while_another_change_is_in_flight(
        client, database, lambda: add_by_hand(database, MEES, Role.TEAM)
    )
    assert (status, [role for role, _, _ in roles_of(answer)]) == (200, ["meelezer", "team", "beheerder"])


def test_a_clock_that_was_set_back_does_not_stop_the_end_of_a_role(administrator: tuple[TestClient, Session]) -> None:
    client, database = administrator
    later = func.now() + timedelta(hours=1)
    database.execute(update(RoleGrant).where(RoleGrant.person_id == TESS).values(granted_from=later))
    database.commit()
    assert end(client, TESS, "team")[0] == 200
