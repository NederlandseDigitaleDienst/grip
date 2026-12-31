from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy import NullPool, create_engine
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from grip import budgets, health, live, own_session, people, requests, roles
from grip.access.routes import declared_permissions
from grip.drafts import rooms, workers
from grip.drafts import routes as drafts
from grip.example_instance import setup, sign_in
from grip.instance import keep_names
from grip.openapi import BASE, describe
from grip.problems import add_problem_handlers
from grip.recording import claims, grants, mandates, organisations, planning, texts
from grip.recording import requests as sending
from grip.regelhet.client import RegelHet
from grip.sessions import usable_here
from grip.settings import Settings

VERSION = "0.1.0"


class NeverStored:
    """What the API answers depends on who asks, so no browser or proxy keeps it. Errors are answers too."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_unstored(message: Message) -> None:
            if message["type"] == "http.response.start" and scope["path"].startswith("/api/"):
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"
                headers["API-Version"] = VERSION
                # The description is public, so tools on another site may read it.
                if scope["path"] == f"{BASE}/openapi.json":
                    headers["Access-Control-Allow-Origin"] = "*"
            await send(message)

        await self.app(scope, receive, send_unstored if scope["type"] == "http" else send)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    # For a second connection in one request. From the pool, many requests at once would wait for each other.
    engine_beside = create_engine(settings.database_url, poolclass=NullPool)
    regelhet = RegelHet(settings.regelhet_url, settings.instance_id, settings.granter_id)
    turns = roles.Turns(engine)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        if settings.example_instance:
            setup.prepare(engine)
        keep_names(engine, settings, regelhet)
        roles.catch_up_at_start(turns, regelhet, usable_here(settings.example_instance))
        yield
        app.state.workers.close()
        regelhet.close()
        engine.dispose()

    app = FastAPI(
        title="Grip",
        version=VERSION,
        openapi_url=f"{BASE}/openapi.json",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.add_middleware(NeverStored)
    add_problem_handlers(app)
    app.state.settings = settings
    app.state.engine = engine
    app.state.regelhet = regelhet
    app.state.role_turns = turns
    app.state.streams = live.Streams()
    app.state.engine_beside = engine_beside
    app.state.workers = workers.Workers()
    app.state.rooms = rooms.Rooms(engine, app.state.workers)
    app.state.sent_drafts = set()
    app.state.sent_drafts_asked = ("", 0.0)
    app.include_router(health.router, prefix="/api/v1")
    app.include_router(own_session.router, prefix="/api/v1")
    app.include_router(people.router, prefix="/api/v1")
    app.include_router(budgets.router, prefix="/api/v1")
    app.include_router(requests.router, prefix="/api/v1")
    app.include_router(live.router, prefix="/api/v1")
    for part in (texts, organisations, grants, planning, claims, mandates, drafts, sending):
        app.include_router(part.router, prefix="/api/v1")
    if settings.example_instance:
        app.include_router(sign_in.router, prefix="/api/v1")
    # Fails when a route declares nothing, so such a server never runs.
    permissions = declared_permissions(app)
    app.openapi = describe(app, permissions)
    if settings.frontend_dir is not None:
        app.mount("/", StaticFiles(directory=settings.frontend_dir, html=True))
    return app
