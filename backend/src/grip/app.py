from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from grip import health
from grip.settings import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title="Grip", version="0.1.0", openapi_url="/api/v1/openapi.json", docs_url=None, redoc_url=None)
    app.state.settings = settings
    app.include_router(health.router, prefix="/api/v1")
    if settings.frontend_dir is not None:
        app.mount("/", StaticFiles(directory=settings.frontend_dir, html=True))
    return app
