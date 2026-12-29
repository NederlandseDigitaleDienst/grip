"""The names of an instance: in the settings, and remembered in the database (GDR 0034)."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from scratch_database import scratch_database
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session

from grip.app import create_app
from grip.db import migrate
from grip.db.models import BudgetParty
from grip.instance import OtherInstanceError
from grip.settings import Settings

NAMES = {
    "instance_id": "proef_1",
    "instance_name": "Programma 's Proef",
    "granter_id": "gever",
    "granter_name": "Gever",
}
# Of a path or a file of RegelHet, or not on one line.
WRONG = ["Proef", "1proef", "_proef", "pro-ef", "pro/ef", "..", "proef\n", " proef", "a" * 64, "reductions"]


@pytest.fixture
def database_url() -> Iterator[str]:
    with scratch_database() as url:
        engine = create_engine(url)
        with engine.begin() as connection:
            migrate(connection)
        engine.dispose()
        yield url


def start(database_url: str, **changed: str) -> None:
    with TestClient(create_app(Settings.model_validate({"database_url": database_url, **NAMES, **changed}))) as client:
        assert client.get("/api/v1/gezondheid").status_code == 200


def remembered(database_url: str) -> dict[str, tuple[str, str]]:
    engine = create_engine(database_url)
    with Session(engine) as database:
        found = {party.role: (party.identifier, party.name) for party in database.scalars(select(BudgetParty))}
    engine.dispose()
    return found


def test_the_server_starts_again_with_the_same_identifiers(database_url: str) -> None:
    start(database_url)
    start(database_url)


@pytest.mark.parametrize("changed", ["instance_id", "granter_id"])
def test_the_server_refuses_to_start_with_another_identifier(database_url: str, changed: str) -> None:
    start(database_url)
    before = remembered(database_url)
    with pytest.raises(OtherInstanceError, match=r"set up as .* proef_1 .*, but the settings say .*anders.* once"):
        start(database_url, **{changed: "anders"}, instance_name="Anders")
    assert remembered(database_url) == before


def test_a_name_can_change(database_url: str) -> None:
    start(database_url)
    start(database_url, instance_name="Programma Nieuw")
    assert remembered(database_url) == {
        "budgetontvanger": ("proef_1", "Programma Nieuw"),
        "budgetverstrekker": ("gever", "Gever"),
    }


def test_an_example_does_not_start_with_another_identifier_either(database_url: str) -> None:
    settings = Settings.model_validate({"database_url": database_url, "example_instance": True, **NAMES})
    with TestClient(create_app(settings)):
        pass
    other = settings.model_copy(update={"instance_id": "anders"})
    with pytest.raises(OtherInstanceError), TestClient(create_app(other)):
        pass


def test_an_identifier_that_is_gone_is_not_filled_in(database_url: str) -> None:
    start(database_url)
    engine = create_engine(database_url)
    with Session(engine) as database, database.begin():
        database.execute(delete(BudgetParty).where(BudgetParty.role == "budgetverstrekker"))
    engine.dispose()
    with pytest.raises(OtherInstanceError):
        start(database_url)


def test_the_server_does_not_start_before_the_migrations() -> None:
    with scratch_database() as url, pytest.raises(OtherInstanceError, match="migrations"):
        start(url)


@pytest.mark.parametrize("identifier", ["", *WRONG])
@pytest.mark.parametrize("name", ["instance_id", "granter_id"])
def test_an_identifier_that_does_not_fit_in_a_path_is_refused(name: str, identifier: str) -> None:
    with pytest.raises(ValidationError, match=name):
        Settings.model_validate({"database_url": "", **NAMES, name: identifier})


@pytest.mark.parametrize("text", ["", " ", " Proef", "Proef\n", "Pro\nef", "Pro\u2028ef", "Pro\x85ef", "a" * 201])
@pytest.mark.parametrize("name", ["instance_name", "granter_name"])
def test_a_name_that_is_not_one_line_is_refused(name: str, text: str) -> None:
    with pytest.raises(ValidationError, match=name):
        Settings.model_validate({"database_url": "", **NAMES, name: text})


@pytest.mark.parametrize("text", ["X", "Één programma: 'deel' \"2\" #1 & co"])
def test_a_name_can_hold_anything_else(text: str) -> None:
    assert Settings.model_validate({"database_url": "", **NAMES, "instance_name": text}).instance_name == text


def test_an_instance_does_not_grant_its_own_budget() -> None:
    with pytest.raises(ValidationError, match="must differ"):
        Settings.model_validate({"database_url": "", **NAMES, "granter_id": NAMES["instance_id"]})
