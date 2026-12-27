from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy import create_engine
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from grip import health, own_session, people
from grip.access.routes import declared_permissions
from grip.example_instance import setup, sign_in
from grip.settings import Settings


class NeverStored:
    """What the API answers depends on who asks, so no browser or proxy keeps it. Errors are answers too."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_unstored(message: Message) -> None:
            if message["type"] == "http.response.start" and scope["path"].startswith("/api/"):
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        await self.app(scope, receive, send_unstored if scope["type"] == "http" else send)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    engine = create_engine(settings.database_url, pool_pre_ping=True)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        if settings.example_instance:
            setup.prepare(engine)
        yield
        engine.dispose()

    app = FastAPI(
        title="Grip",
        version="0.1.0",
        openapi_url="/api/v1/openapi.json",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.add_middleware(NeverStored)
    app.state.settings = settings
    app.state.engine = engine
    app.include_router(health.router, prefix="/api/v1")
    app.include_router(own_session.router, prefix="/api/v1")
    app.include_router(people.router, prefix="/api/v1")
    if settings.example_instance:
        app.include_router(sign_in.router, prefix="/api/v1")
    # Fails when a route declares nothing, so such a server never runs.
    declared_permissions(app)
    if settings.frontend_dir is not None:
        app.mount("/", StaticFiles(directory=settings.frontend_dir, html=True))
    return app
