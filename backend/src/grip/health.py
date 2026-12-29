from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from grip.access import DataClass
from grip.access.routes import PUBLIC
from grip.settings import Settings

router = APIRouter()


class Health(BaseModel):
    status: Annotated[Literal["goed", "fout"], DataClass.BASIC]


# Public on purpose: it only tells whether Grip works.
@router.get(
    "/gezondheid", summary="Controleer of Grip werkt", responses={503: {"model": Health}}, dependencies=[PUBLIC]
)
async def read_health(request: Request, response: Response) -> Health:
    settings: Settings = request.app.state.settings
    try:
        async with await psycopg.AsyncConnection.connect(settings.database_url, connect_timeout=2) as connection:
            await connection.execute("SELECT 1")
    except psycopg.OperationalError:
        response.status_code = 503
        return Health(status="fout")
    return Health(status="goed")
