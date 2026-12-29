"""The names of an instance: in the settings, remembered in the database and nowhere in the code (GDR 0034)."""

import os
import re
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from regelhet_client import GRANTER, INSTANCE
from scratch_database import scratch_database
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session

from grip.app import create_app
from grip.db import migrate
from grip.db.models import BudgetParty
from grip.instance import OtherInstanceError
from grip.settings import Settings

ROOT = Path(__file__).parents[2]
# The identifiers that the RegelHet of the tests runs for, and invented names.
NAMES = {
    "instance_id": INSTANCE,
    "instance_name": "Programma 's Proef",
    "granter_id": GRANTER,
    "granter_name": "Gever",
}
# Nothing listens there.
NOWHERE = "http://127.0.0.1:1"
# Of a path or a file of RegelHet, or not on one line.
WRONG = ["Proef", "1proef", "_proef", "pro-ef", "pro/ef", "..", "proef\n", " proef", "a" * 64, "reductions"]

# What every instance runs. The worked examples, the tests, the preview and the justfile are of the invented example.
GENERAL = ["backend/src", "frontend/src", "regelhet", "scripts", "containers", "compose.yml"]
OF_THE_EXAMPLE = {"regelhet/rekenvoorbeelden", "scripts/tests", "containers/preview"}
# The organisations that may be named in this repository. Left out: NLDD, which also is the design system, and KVK,
# which also is a kind of identifier.
ORGANISATION = re.compile(r"(?<![a-z])(?:moza|bzk|odi|logius|digi[ _-]?gilde)(?![a-z])", re.IGNORECASE)


@pytest.fixture
def database_url() -> Iterator[str]:
    with scratch_database() as url:
        engine = create_engine(url)
        with engine.begin() as connection:
            migrate(connection)
        engine.dispose()
        yield url


def start(database_url: str, **changed: str | bool) -> None:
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
    # From now on it does not need RegelHet to start.
    start(database_url, regelhet_url=NOWHERE)


@pytest.mark.parametrize("changed", ["instance_id", "granter_id"])
def test_the_server_refuses_to_start_with_another_identifier(database_url: str, changed: str) -> None:
    start(database_url)
    before = remembered(database_url)
    with pytest.raises(OtherInstanceError, match=rf"set up as .* {INSTANCE} .*, but the settings say .*anders.* once"):
        start(database_url, **{changed: "anders"}, instance_name="Anders")
    assert remembered(database_url) == before


def test_a_name_can_change(database_url: str) -> None:
    start(database_url)
    start(database_url, instance_name="Programma Nieuw")
    assert remembered(database_url) == {
        "budgetontvanger": (INSTANCE, "Programma Nieuw"),
        "budgetverstrekker": (GRANTER, "Gever"),
    }


@pytest.mark.parametrize("example", [True, False])
@pytest.mark.parametrize("changed", ["instance_id", "granter_id"])
def test_identifiers_that_regelhet_does_not_have_are_not_remembered(
    database_url: str, changed: str, example: bool
) -> None:
    with pytest.raises(OtherInstanceError, match=r"cannot be remembered: RegelHet runs for .*anders"):
        start(database_url, **{changed: "anders"}, example_instance=example)
    assert remembered(database_url) == {}


def test_a_real_instance_does_not_start_the_first_time_without_regelhet(database_url: str) -> None:
    with pytest.raises(OtherInstanceError, match="Start RegelHet first"):
        start(database_url, regelhet_url=NOWHERE)
    assert remembered(database_url) == {}


def test_an_example_starts_without_regelhet_and_remembers_later(
    database_url: str, caplog: pytest.LogCaptureFixture
) -> None:
    start(database_url, regelhet_url=NOWHERE, example_instance=True)
    assert "does not remember its identifiers yet" in caplog.text
    assert remembered(database_url) == {}
    start(database_url, example_instance=True)
    assert len(remembered(database_url)) == 2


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
    assert refused_by_start_sh({name: identifier})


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
    assert refused_by_start_sh({"granter_id": NAMES["instance_id"]})


def refused_by_start_sh(changed: dict[str, str]) -> bool:
    """Whether RegelHet does not start with them either. Here it cannot get further than its first checks."""
    names = {f"GRIP_{name.upper()}": value for name, value in {**NAMES, **changed}.items()}
    shell = ["/bin/sh", str(ROOT / "regelhet" / "start.sh")]
    done = subprocess.run(shell, env={"PATH": os.environ["PATH"], **names}, capture_output=True, text=True, check=False)
    return done.returncode != 0 and "GRIP_" in done.stderr


def general_files() -> Iterator[tuple[str, Path]]:
    for place in GENERAL:
        path = ROOT / place
        for file in [path] if path.is_file() else path.rglob("*"):
            name = file.relative_to(ROOT).as_posix()
            if (
                file.is_file()
                and "__pycache__" not in name
                and not any(name.startswith(f"{e}/") for e in OF_THE_EXAMPLE)
            ):
                yield name, file


def test_neither_the_code_nor_a_regulation_names_an_organisation() -> None:
    files = dict(general_files())
    # Whether the search still looks where it should.
    assert {"backend/src/grip/app.py", "regelhet/start.sh", "compose.yml"} < files.keys()
    assert sum(name.startswith("regelhet/regulation/") for name in files) >= 4
    found = [name for name in files if ORGANISATION.search(name)]
    for name, file in files.items():
        lines = enumerate(file.read_text(errors="replace").splitlines(), 1)
        found += [f"{name}:{number}: {line.strip()}" for number, line in lines if ORGANISATION.search(line)]
    assert found == []


@pytest.mark.parametrize("line", ["budget_moza#1", "MOZA: {value: moza}", "name: BZK", "van MOZa.", "digi_gilde"])
def test_the_search_finds_a_name_in_any_form(line: str) -> None:
    assert ORGANISATION.search(line)
