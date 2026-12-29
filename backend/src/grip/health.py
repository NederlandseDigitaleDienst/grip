from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from grip.access import DataClass
from grip.access.routes import PUBLIC
from grip.settings import Settings

router = APIRouter()


class Health(BaseModel):
    status: Annotated[Literal["goed"], DataClass.BASIC]


# Public on purpose: it only tells whether Grip works.
@router.get("/gezondheid", summary="Controleer of Grip werkt", dependencies=[PUBLIC])
async def read_health(request: Request) -> Health:
    settings: Settings = request.app.state.settings
    try:
        async with await psycopg.AsyncConnection.connect(settings.database_url, connect_timeout=2) as connection:
            await connection.execute("SELECT 1")
    except psycopg.OperationalError as error:
        raise HTTPException(503, "Grip kan niet bij de database.") from error
    return Health(status="goed")
