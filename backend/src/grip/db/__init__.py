from collections.abc import Iterator
from pathlib import Path
from typing import Annotated

from alembic import command
from alembic.config import Config
from fastapi import Depends, Request
from sqlalchemy import Connection
from sqlalchemy.orm import Session


def alembic_config(connection: Connection) -> Config:
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    config.attributes["connection"] = connection
    return config


def migrate(connection: Connection) -> None:
    """Bring the tables up to date, in the transaction of the caller."""
    command.upgrade(alembic_config(connection), "head")


def open_transaction(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine) as session, session.begin():
        yield session


# Scope "function": the transaction is committed before the answer is sent, so an answer never promises too much.
type Database = Annotated[Session, Depends(open_transaction, scope="function")]
