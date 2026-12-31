"""just export and just import, from one real RegelHet with its database to another one. Everything is invented."""

import hashlib
import json
import logging
import os
import signal
import stat
import sys
import uuid
import warnings
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any

import httpx2
import psycopg
import pytest
import regelhet_client
import running_server
from psycopg import sql
from recorder import Recorder
from regelhet_client import GRANTER, INSTANCE, accepted
from scratch_database import scratch_database
from sqlalchemy import create_engine, make_url
from sqlalchemy.orm import Session
from test_roles import MEES, TESS, TOON, Instance

import example_data
import export_import
from grip.db import migrate
from grip.db.models import Draft, Organisation, OrganisationIdentifier, Person, TypedText
from grip.example_instance.setup import MINISTRY
from grip.regelhet import client as regelhet_module

YEARS = (2026, 2027, 2028, 2029, 2030)
# What a spreadsheet, a shell or JSON could trip over.
AWKWARD = ' Zoë «reden»\n\t"\\u0041" \\N \u2028 🧭 {}; '
# Nothing with this may reach the output.
HIDDEN = "Geheim 98765"
SOURCE = os.environ["GRIP_REGELHET_TEST_DATABASE_URL"]
TARGET = os.environ["GRIP_REGELHET_IMPORT_TEST_DATABASE_URL"]
TARGET_REGELHET = os.environ["GRIP_REGELHET_IMPORT_TEST_URL"]
EXPORT_URL = make_url(SOURCE).set(username="grip_export_test").render_as_string(hide_password=False)
REAL_VERSIONS = export_import.versions
WITHOUT_NUMBER = "--zonder-controlegetal"


def execute(url: str, statement: str, *values: str) -> list[tuple[Any, ...]]:
    with psycopg.connect(url) as connection:
        cursor = connection.execute(statement.encode(), values)
        return cursor.fetchall() if cursor.description else []


def without_grip(url: str) -> None:
    """Take away the tables of Grip, and with them everything that was in them."""
    execute(url, "DROP SCHEMA public CASCADE; CREATE SCHEMA public")


def everything(url: str) -> dict[str, list[tuple[Any, ...]]]:
    """Every row that an export has to carry, with the types of the database."""
    with psycopg.connect(url) as connection:
        found = {}
        for table in export_import.TABLES:
            query = sql.SQL("SELECT entry::text FROM {} AS entry ORDER BY 1").format(export_import.name_of(table))
            found[table] = connection.execute(query).fetchall()
        return found


def is_untouched(url: str) -> bool:
    tables = execute(url, "SELECT count(*) FROM pg_class WHERE relnamespace = 'public'::regnamespace")
    facts = execute(url, "SELECT (SELECT count(*) FROM regelhet.grams) + (SELECT count(*) FROM regelhet.receipts)")
    return (tables, facts) == ([(0,)], [(0,)])


@contextmanager
def running(database_url: str, regelhet_url: str) -> Generator[Instance]:
    instance = Instance(database_url, regelhet_url)
    try:
        yield instance
    finally:
        instance.client.__exit__(None, None, None)
        instance.engine.dispose()


@pytest.fixture(autouse=True)
def restore() -> Iterator[None]:
    """What the command changes for the whole process."""
    handlers = {number: signal.getsignal(number) for number in export_import.SIGNALS}
    with warnings.catch_warnings():
        yield
    logging.disable(logging.NOTSET)
    for number, handler in handlers.items():
        signal.signal(number, handler)


@pytest.fixture(scope="module", autouse=True)
def on_one_day() -> Iterator[None]:
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(regelhet_module, "today", lambda: date(2027, 3, 1))
        patch.setenv("GRIP_DATABASE_URL", TARGET)
        patch.setenv("GRIP_EXPORT_DATABASE_URL", EXPORT_URL)
        # The tests also run in a checkout with changes that are not in a commit.
        clean = REAL_VERSIONS() | {"grip": REAL_VERSIONS()["grip"].removesuffix("-dirty")}
        patch.setattr(export_import, "versions", lambda: clean)
        yield


@pytest.fixture
def source() -> Iterator[Instance]:
    """An empty example instance, with Grip and RegelHet in one database as they really are."""
    without_grip(SOURCE)
    with running(SOURCE, regelhet_client.empty_regelhet()) as instance:
        export_import.make_account(SOURCE, EXPORT_URL)
        yield instance
    without_grip(SOURCE)


def empty_target_regelhet() -> None:
    with httpx2.Client(base_url=TARGET_REGELHET, timeout=30) as http:
        regelhet = regelhet_client.RegelHet(http)
        regelhet.administrator = regelhet.sign_in("regelhet-admin", {})
        accepted(regelhet.call("POST", "/api/backoffice/testomgeving/leegmaken", regelhet.administrator))


@pytest.fixture
def target() -> Iterator[None]:
    """An instance where nothing was recorded and Grip never ran."""
    without_grip(TARGET)
    empty_target_regelhet()
    yield
    without_grip(TARGET)
    empty_target_regelhet()


def run(monkeypatch: pytest.MonkeyPatch, *arguments: object) -> int:
    monkeypatch.setattr(sys, "argv", ["export_import.py", *map(str, arguments)])
    return export_import.main()


def load(monkeypatch: pytest.MonkeyPatch, directory: Path) -> int:
    """An import with the control number that belongs to the files as they are now."""
    content = b"".join(directory.joinpath(name).read_bytes() for name in ("feiten.jsonl", "rijen.jsonl"))
    return run(monkeypatch, "import", directory, hashlib.sha256(content).hexdigest())


def answers(instance: Instance) -> dict[str, Any]:
    """Everything that Grip says about the budget and the roles, as the one who may read it all."""
    found: dict[str, Any] = {}
    paths = ["/personen", "/personen/voorbeeld", "/rolverschillen"]
    for year in YEARS:
        paths += [f"/begrotingen/{year}{part}" for part in ("", *PARTS_OF_A_BUDGET)]
        found[f"overzicht {year}"] = instance.regelhet.overview(year)
        found[f"voorvertoning {year}"] = instance.regelhet.preview_claim(year, "uitgave", 1_000_00, None)
    for path in paths:
        response = instance.client.get(f"/api/v1{path}")
        assert response.status_code == 200, response.text
        found[path] = response.json()
    for claim in {claim["claim"] for year in YEARS for claim in found[f"/begrotingen/{year}/claims"]}:
        found[claim] = instance.client.get(f"/api/v1/claims/{claim}").json()
    found["feiten"] = instance.regelhet.chronicle()
    return found


PARTS_OF_A_BUDGET = ("/claims", "/planning", "/toekenningen", "/prognose", "/geschiedenis")


def fill(instance: Instance) -> None:
    # The script also types, which takes a real server.
    app: Any = instance.client.app
    with (
        running_server.running(app, lifespan="off") as server,
        httpx2.Client(base_url=server.address, timeout=30) as http,
    ):
        example_data.fill(http, date(2027, 3, 1))
    instance.sign_in(instance.client)


def test_an_import_gives_the_same_rows_numbers_and_answers(
    source: Instance, target: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    fill(source)
    assert source.give(TOON, "meelezer", MINISTRY, "zonder_functieregels")[0] == 200
    assert source.end(TOON, "team")[0] == 200
    before, said = everything(SOURCE), answers(source)
    assert said["/begrotingen/2027"]["budget"] > 0

    assert run(monkeypatch, "export", tmp_path / "export") == 0
    number = capfd.readouterr().out.split()[-1]
    assert run(monkeypatch, "import", tmp_path / "export", number) == 0
    assert capfd.readouterr() == ("De import is klaar.\n", "")
    assert everything(TARGET) == before
    assert everything(SOURCE) == before

    with running(TARGET, TARGET_REGELHET) as copy:
        assert answers(copy) == said
        copy.agrees()

        # The keys came along, so the same requests again record nothing.
        fill(copy)
        assert everything(TARGET)["regelhet.grams"] == before["regelhet.grams"]

        # Both count on from the same number.
        for instance in (source, copy):
            recorder = Recorder(instance.client)
            recorder.sign_in()
            recorder.recorded_claim(2027, 1_00)
            facts = instance.regelhet.chronicle()
            assert facts[-1]["sequence"] == said["feiten"][-1]["sequence"] + 1 == len(facts)
            assert instance.end(TOON, "meelezer", MINISTRY)[0] == 200
            assert instance.give(MEES, "beheerder")[0] == 200
            instance.agrees()


def test_every_table_comes_along_with_whatever_is_in_it(
    source: Instance, target: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source.line.cut = "before"
    assert source.give(TESS, "beheerder")[0] == 503
    with Session(source.engine) as database, database.begin():
        # The one that comes first in the file falls under the one after it.
        parent, child = uuid.UUID(int=2**128 - 1), uuid.UUID(int=1)
        database.add(Organisation(id=parent, name="Dienst Verzonnen"))
        database.flush()
        database.add(Organisation(id=child, name="Team Verzonnen", parent_id=parent))
        database.add(OrganisationIdentifier(organisation_id=parent, kind="kvk", value="00000001"))
        # A name that was removed, and a text with everything that can go wrong in a file.
        nobody = Person(name=None)
        database.add_all([nobody, TypedText(kind="reden", content=AWKWARD)])
        database.flush()
        # Every byte there is.
        database.add(Draft(description=AWKWARD, document=bytes(range(256)), made_by=nobody.id))
    before = everything(SOURCE)
    assert all(before.values()), "a table without rows proves nothing"
    assert run(monkeypatch, "export", tmp_path / "export") == 0
    assert load(monkeypatch, tmp_path / "export") == 0
    assert everything(TARGET) == before
    texts = execute(TARGET, "SELECT inhoud FROM tekst")
    assert texts == [(AWKWARD,)]
    assert execute(TARGET, "SELECT omschrijving, document FROM concept") == [(AWKWARD, bytes(range(256)))]


@pytest.mark.parametrize("cut", ["before", "after"])
def test_a_change_of_a_role_that_waits_is_finished_once_after_an_import(
    source: Instance, target: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, cut: str
) -> None:
    source.line.cut = cut
    assert source.give(TESS, "beheerder")[0] == 503
    source.line.cut = ""
    assert len(source.facts(TESS)) == (1 if cut == "before" else 2)
    assert run(monkeypatch, "export", tmp_path / "export") == 0
    assert load(monkeypatch, tmp_path / "export") == 0
    with running(TARGET, TARGET_REGELHET) as copy:
        assert copy.roles(TESS) == ["team", "beheerder"]
        assert len(copy.facts(TESS)) == 2
        copy.agrees()
    # Where it came from, nothing happened.
    assert source.differences() == [(TESS, "beheerder", "staat_klaar")]


def test_a_change_of_a_role_that_was_stopped_stays_stopped(
    source: Instance, target: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    assert source.give(TESS, "beheerder")[0] == 200
    source.sign_in(source.client, TESS)
    source.line.cut = "after"
    assert source.give(TOON, "meelezer")[0] == 503
    source.line.cut = ""
    source.sign_in(source.client)
    source.end_by_hand(TESS, "beheerder")
    source.catch_up()
    found = source.differences()
    assert (TOON, "meelezer", "telt_niet") in found
    assert source.changes() == [(TOON, "meelezer", True)]
    assert run(monkeypatch, "export", tmp_path / "export") == 0
    assert load(monkeypatch, tmp_path / "export") == 0
    with running(TARGET, TARGET_REGELHET) as copy:
        assert copy.changes() == [(TOON, "meelezer", True)]
        assert copy.roles(TOON) == ["team"]
        assert (TOON, "meelezer", "telt_niet") in copy.differences()


def exported(monkeypatch: pytest.MonkeyPatch, directory: Path) -> Path:
    assert run(monkeypatch, "export", directory) == 0
    return directory


def with_a_secret(instance: Instance) -> None:
    with Session(instance.engine) as database, database.begin():
        database.add(TypedText(kind="reden", content=HIDDEN))


def test_both_files_are_from_one_moment(
    source: Instance, target: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    before = everything(SOURCE)
    real = export_import.lines_of

    def while_someone_records(connection: Any, table: str) -> list[bytes]:
        lines = real(connection, table)
        if table == export_import.TABLES[0]:
            assert connection.execute("SHOW transaction_read_only").fetchone() == ("on",)
            Recorder(source.client).recorded_claim(2027, 1_00)
        return lines

    monkeypatch.setattr(export_import, "lines_of", while_someone_records)
    directory = exported(monkeypatch, tmp_path / "export")
    assert everything(SOURCE) != before
    assert load(monkeypatch, directory) == 0
    assert everything(TARGET) == before


def test_nobody_can_empty_a_table_while_an_export_reads(
    source: Instance, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    assert source.differences() == []
    real, refused = export_import.lines_of, []

    def while_someone_empties(connection: Any, table: str) -> list[bytes]:
        lines = real(connection, table)
        if table == export_import.TABLES[0]:
            for name in export_import.TABLES:
                with psycopg.connect(SOURCE, options="-c lock_timeout=50ms") as other:
                    with pytest.raises(psycopg.errors.LockNotAvailable):
                        other.execute(sql.SQL("TRUNCATE {} CASCADE").format(export_import.name_of(name)))
                    refused.append(name)
        return lines

    monkeypatch.setattr(export_import, "lines_of", while_someone_empties)
    exported(monkeypatch, tmp_path / "export")
    assert refused == export_import.TABLES


def test_an_export_of_tables_that_were_not_updated_is_refused(
    source: Instance, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    assert source.differences() == []
    execute(SOURCE, "UPDATE alembic_version SET version_num = '0001_eerder'")
    assert run(monkeypatch, "export", tmp_path / "export") == 1
    assert "Voer eerst just migrate uit" in capfd.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_an_import_does_not_wait_forever_for_someone_else(
    source: Instance, target: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    assert source.differences() == []
    directory = exported(monkeypatch, tmp_path / "export")
    capfd.readouterr()
    monkeypatch.setattr(export_import, "OPTIONS", "-c lock_timeout=200ms")
    with psycopg.connect(TARGET) as connection:
        connection.execute("LOCK TABLE regelhet.grams IN ROW EXCLUSIVE MODE")
        assert load(monkeypatch, directory) == 1
    assert "Stop de server" in capfd.readouterr().err
    assert is_untouched(TARGET)


def test_only_the_owner_can_open_an_export_and_names_are_only_in_one_file(
    source: Instance, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    with_a_secret(source)
    directory = exported(monkeypatch, tmp_path / "export")
    assert [path.name for path in tmp_path.iterdir()] == ["export"]
    assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    files = {path.name: path for path in directory.iterdir()}
    assert set(files) == {"feiten.jsonl", "rijen.jsonl"}
    assert {stat.S_IMODE(path.stat().st_mode) for path in files.values()} == {0o600}
    facts, rows = files["feiten.jsonl"].read_text(), files["rijen.jsonl"].read_text()
    assert HIDDEN in rows
    assert "Bo Beheer" in rows
    assert HIDDEN not in facts
    assert "Bo Beheer" not in facts
    # Whoever has the files cannot go on with a session of someone.
    session = execute(SOURCE, "SELECT vingerafdruk FROM sessie")[0][0]
    assert session not in facts + rows
    out, err = capfd.readouterr()
    assert "Geheim" not in out + err
    assert out.split()[-1] == hashlib.sha256((facts + rows).encode()).hexdigest()


def test_the_account_of_an_export_reads_nothing_else_and_changes_nothing(source: Instance) -> None:
    assert source.differences() == []
    for statement in (
        "SELECT * FROM sessie",
        "SELECT * FROM regelhet.sessions",
        "DELETE FROM regelhet.heads",
        "INSERT INTO persoon VALUES (gen_random_uuid(), 'Jan Teamlid')",
        "CREATE TABLE public.van_mij (id int)",
    ):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            execute(EXPORT_URL, statement)


def test_an_account_that_can_change_something_exports_nothing(
    source: Instance, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    assert source.differences() == []
    monkeypatch.setenv("GRIP_EXPORT_DATABASE_URL", SOURCE)
    assert run(monkeypatch, "export", tmp_path / "export") == 1
    monkeypatch.setenv("GRIP_DATABASE_URL", SOURCE)
    assert run(monkeypatch, "account") == 1
    assert capfd.readouterr().err.count("mag meer dan lezen") == 2
    assert list(tmp_path.iterdir()) == []


RIGHTS = {
    "a table": ("GRANT DELETE ON persoon TO {0}", "REVOKE DELETE ON persoon FROM {0}"),
    "a table of RegelHet": ("GRANT INSERT ON regelhet.heads TO {0}", "REVOKE INSERT ON regelhet.heads FROM {0}"),
    "a column": ("GRANT UPDATE (naam) ON persoon TO {0}", "REVOKE UPDATE (naam) ON persoon FROM {0}"),
    "a schema": ("GRANT CREATE ON SCHEMA regelhet TO {0}", "REVOKE CREATE ON SCHEMA regelhet FROM {0}"),
    "the database": ("GRANT CREATE ON DATABASE grip TO {0}", "REVOKE CREATE ON DATABASE grip FROM {0}"),
    "another role": ("GRANT pg_write_all_data TO {0}", "REVOKE pg_write_all_data FROM {0}"),
    "a role that it does not use by itself": (
        "ALTER ROLE {0} NOINHERIT; GRANT pg_write_all_data TO {0}",
        "REVOKE pg_write_all_data FROM {0}; ALTER ROLE {0} INHERIT",
    ),
    "making accounts": ("ALTER ROLE {0} CREATEROLE", "ALTER ROLE {0} NOCREATEROLE"),
}


@pytest.mark.parametrize("right", RIGHTS)
def test_every_right_beyond_reading_is_noticed(
    source: Instance,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
    right: str,
) -> None:
    assert source.differences() == []
    monkeypatch.setenv("GRIP_DATABASE_URL", SOURCE)
    give, take = (statement.format("grip_export_test") for statement in RIGHTS[right])
    execute(SOURCE, give)
    try:
        assert run(monkeypatch, "export", tmp_path / "export") == 1
        assert run(monkeypatch, "account") == 1
    finally:
        execute(SOURCE, take)
    assert capfd.readouterr().err.count("mag meer dan lezen") == 2
    assert run(monkeypatch, "account") == 0
    assert run(monkeypatch, "export", tmp_path / "export") == 0


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("GRIP_DATABASE_URL", ["account"]),
        ("GRIP_DATABASE_URL", ["import", "export", WITHOUT_NUMBER]),
        ("GRIP_EXPORT_DATABASE_URL", ["account"]),
        ("GRIP_EXPORT_DATABASE_URL", ["export", "export"]),
    ],
)
def test_an_address_that_is_missing_is_named(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
    name: str,
    arguments: list[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(name)
    assert run(monkeypatch, *arguments) == 1
    assert f"Zet {name}, met " in capfd.readouterr().err


def test_an_export_needs_no_account_that_can_change_something(
    source: Instance, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    assert source.differences() == []
    monkeypatch.delenv("GRIP_DATABASE_URL")
    exported(monkeypatch, tmp_path / "export")


def test_the_account_is_only_made_in_the_database_that_it_is_for(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    accounts = execute(SOURCE, "SELECT rolname FROM pg_roles ORDER BY 1")
    monkeypatch.setenv("GRIP_DATABASE_URL", SOURCE)
    wanted = make_url(EXPORT_URL).set(username="grip_elders")
    for other in (wanted.set(host="elders.example"), wanted.set(port=1), wanted.set(database="postgres")):
        monkeypatch.setenv("GRIP_EXPORT_DATABASE_URL", other.render_as_string(hide_password=False))
        assert run(monkeypatch, "account") == 1
        assert "niet naar dezelfde database" in capfd.readouterr().err
    for missing in ("", wanted.set(password="").render_as_string(hide_password=False)):
        monkeypatch.setenv("GRIP_EXPORT_DATABASE_URL", missing)
        assert run(monkeypatch, "account") == 1
        assert "GRIP_EXPORT_DATABASE_URL" in capfd.readouterr().err
    assert execute(SOURCE, "SELECT rolname FROM pg_roles ORDER BY 1") == accounts


def test_an_account_that_exists_keeps_its_password_until_someone_asks(
    source: Instance, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    assert source.differences() == []
    changed = EXPORT_URL.replace("grip-dev", "een-ander-wachtwoord")
    assert changed != EXPORT_URL
    monkeypatch.setenv("GRIP_DATABASE_URL", SOURCE)
    monkeypatch.setenv("GRIP_EXPORT_DATABASE_URL", changed)
    assert run(monkeypatch, "account") == 0
    assert run(monkeypatch, "export", tmp_path / "nieuw") == 1
    assert "kan niet inloggen" in capfd.readouterr().err
    assert execute(EXPORT_URL, "SELECT 1") == [(1,)]
    assert run(monkeypatch, "account", "--nieuw-wachtwoord") == 0
    assert run(monkeypatch, "export", tmp_path / "nieuw") == 0
    assert "wachtwoord" not in "".join(capfd.readouterr())
    export_import.make_account(SOURCE, EXPORT_URL, new_password=True)


def test_an_export_never_goes_into_a_repository_or_over_something_else(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    link = tmp_path / "link"
    link.symlink_to(export_import.ROOT)
    places = [export_import.ROOT / "export", export_import.ROOT / "backend" / "src" / "export", link / "export"]
    # Where the file system does not tell capitals apart, as on macOS.
    shouted = Path(str(export_import.ROOT).upper())
    if shouted.exists():
        places.append(shouted / "export")
    for place in places:
        for command in (["export", place], ["import", place, "0" * 64]):
            assert run(monkeypatch, *command) == 1
            assert capfd.readouterr() == ("", "Zet de export buiten elke git-repository.\n")
        assert not place.exists()
    tmp_path.joinpath("bestaat").mkdir()
    assert run(monkeypatch, "export", tmp_path / "bestaat") == 1
    assert "bestaat al" in capfd.readouterr().err


def test_a_table_that_nobody_knows_stops_everything(
    source: Instance, target: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    assert source.differences() == []
    directory = exported(monkeypatch, tmp_path / "export")
    capfd.readouterr()
    for url in (SOURCE, TARGET):
        execute(url, "CREATE TABLE regelhet.nieuw (id int)")
    try:
        assert run(monkeypatch, "export", tmp_path / "nog een") == 1
        assert load(monkeypatch, directory) == 1
        monkeypatch.setenv("GRIP_DATABASE_URL", SOURCE)
        assert run(monkeypatch, "account") == 1
    finally:
        for url in (SOURCE, TARGET):
            execute(url, "DROP TABLE regelhet.nieuw")
    assert capfd.readouterr() == ("", "RegelHet heeft hier andere tabellen dan deze versie van Grip kent.\n" * 3)
    assert list(tmp_path.iterdir()) == [directory]
    assert is_untouched(TARGET)


def test_an_import_and_the_account_need_the_tables_of_regelhet(
    source: Instance, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    assert source.differences() == []
    directory = exported(monkeypatch, tmp_path / "export")
    capfd.readouterr()
    with scratch_database() as url:
        name = make_url(url).database
        elsewhere = make_url(SOURCE).set(database=name).render_as_string(hide_password=False)
        monkeypatch.setenv("GRIP_DATABASE_URL", elsewhere)
        monkeypatch.setenv(
            "GRIP_EXPORT_DATABASE_URL", make_url(EXPORT_URL).set(database=name).render_as_string(hide_password=False)
        )
        assert load(monkeypatch, directory) == 1
        assert run(monkeypatch, "account") == 1
        assert capfd.readouterr() == ("", "RegelHet heeft hier nog geen tabellen. Start RegelHet eerst.\n" * 2)
        assert execute(elsewhere, "SELECT count(*) FROM pg_class WHERE relnamespace = 'public'::regnamespace") == [(0,)]


def test_a_row_that_is_wrong_never_reaches_the_log_of_the_database(source: Instance) -> None:
    assert source.differences() == []
    row = {"id": str(uuid.uuid4()), "soort": HIDDEN, "inhoud": HIDDEN}
    lines = [export_import.Row(set(row), json.dumps({"tabel": "tekst", "rij": row}))]
    with psycopg.connect(SOURCE) as connection:
        with pytest.raises(psycopg.errors.CheckViolation) as caught:
            export_import.insert(connection, "tekst", lines)
        # An error that the database reports itself, and so writes in its log, would have broken the transaction.
        assert connection.info.transaction_status == psycopg.pq.TransactionStatus.INTRANS
    assert HIDDEN not in str(caught.value)


def test_an_import_replaces_the_heads_and_the_clock_of_an_empty_regelhet(
    source: Instance, target: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fill(source)
    execute(
        SOURCE,
        "INSERT INTO regelhet.test_clock (day) VALUES ('2027-03-01') ON CONFLICT (singleton) DO UPDATE"
        " SET day = excluded.day",
    )
    before = everything(SOURCE)
    assert before["regelhet.heads"]
    for cell in (GRANTER, INSTANCE, "nergens"):
        execute(TARGET, "INSERT INTO regelhet.heads VALUES (%s, 0) ON CONFLICT DO NOTHING", cell)
    execute(TARGET, "INSERT INTO regelhet.test_clock (day) VALUES ('2020-01-01') ON CONFLICT DO NOTHING")
    exported(monkeypatch, tmp_path / "export")
    assert load(monkeypatch, tmp_path / "export") == 0
    assert everything(TARGET) == before


def rewritten(path: Path, old: str, new: str) -> None:
    """Change the content, and then the checksum so that it fits again."""
    header, _, body = path.read_text().partition("\n")
    assert old in body
    body = body.replace(old, new, 1)
    first = json.loads(header) | {"sha256": hashlib.sha256(body.encode()).hexdigest()}
    path.write_text(json.dumps(first) + "\n" + body)


def with_header(path: Path, **changes: object) -> None:
    header, _, body = path.read_text().partition("\n")
    path.write_text(json.dumps(json.loads(header) | changes) + "\n" + body)


def second_fact(facts: Path) -> str:
    return next(line for line in facts.read_text().splitlines(keepends=True) if '"seq":2,' in line)


def changed_fact(facts: Path, old: str, new: str) -> None:
    line = second_fact(facts)
    assert old in line
    rewritten(facts, line, line.replace(old, new, 1))


def damage(kind: str, directory: Path) -> None:
    facts, rows = directory / "feiten.jsonl", directory / "rijen.jsonl"
    content = facts.read_bytes()
    match kind:
        case "cut off":
            facts.write_bytes(content[:-1])
        case "cut off after a line":
            facts.write_bytes(content[: content.rindex(b"\n", 0, -1) + 1])
        case "only a header":
            rows.write_bytes(rows.read_bytes().partition(b"\n")[0])
        case "empty":
            rows.write_bytes(b"")
        case "one letter":
            rows.write_text(rows.read_text().replace(HIDDEN, HIDDEN.lower()))
        case "a file is missing":
            rows.rename(directory / "elders.jsonl")
        case "the files are swapped":
            rows.write_bytes(content)
        case "not an export":
            facts.write_text(f"{HIDDEN}\n")
        case "a later form":
            with_header(facts, grip_export=2)
        case "of another export":
            with_header(rows, export=str(uuid.uuid4()))
        case "another RegelRecht":
            for path in (facts, rows):
                with_header(path, regelrecht="0" * 40)
        case "other tables":
            for path in (facts, rows):
                with_header(path, tabellen="0002")
        case "a header that says more":
            for path in (facts, rows):
                with_header(path, grip=HIDDEN, regelrecht="0" * 40)
        case "a fact is missing":
            rewritten(facts, second_fact(facts), "")
        case "another number in a fact":
            changed_fact(facts, '"sequence": 2', '"sequence": 7')
        case "a head that is wrong":
            rewritten(facts, '"head":5', '"head":9')
        case "a fact without its id":
            changed_fact(facts, '"id": "', '"ie": "')
        case "another id in a fact":
            changed_fact(facts, '"id": "', '"id": "0')
        case "a fact without a number":
            changed_fact(facts, '"sequence": 2', '"sequense": 2')
        case "a fact of another form":
            changed_fact(facts, '"format_version":1', '"format_version":2')
        case "a fact without its basis":
            changed_fact(facts, '"basis": "', '"bases": "')
        case "a column is missing":
            rewritten(rows, '"soort":"reden",', "")
        case "a column too many":
            rewritten(rows, '"soort":"reden",', f'"soort":"reden","{HIDDEN}":1,')
        case "a kind that does not exist":
            rewritten(rows, '"soort":"reden"', f'"soort":"{HIDDEN}"')
        case "an unknown table":
            rewritten(rows, '"tabel" : "tekst"', f'"tabel" : "{HIDDEN}"')
        case "a line that is no JSON":
            rewritten(rows, '{"tabel" : "tekst"', HIDDEN)
        case _:
            raise ValueError(kind)


DAMAGES = {
    "cut off": "beschadigd of onvolledig",
    "cut off after a line": "beschadigd of onvolledig",
    "only a header": "beschadigd of onvolledig",
    "empty": "beschadigd of onvolledig",
    "one letter": "beschadigd of onvolledig",
    "a file is missing": "geen leesbare",
    "the files are swapped": "beschadigd of onvolledig",
    "not an export": "beschadigd of onvolledig",
    "a later form": "een vorm die deze versie",
    "of another export": "niet bij dezelfde export",
    "another RegelRecht": "Importeer haar met versie",
    "other tables": "Importeer haar met versie",
    "a header that says more": "beschadigd of onvolledig",
    "a fact is missing": "feiten in deze export kloppen niet",
    "another number in a fact": "feiten in deze export kloppen niet",
    "a head that is wrong": "feiten in deze export kloppen niet",
    "a fact without its id": "feiten in deze export kloppen niet",
    "another id in a fact": "feiten in deze export kloppen niet",
    "a fact without a number": "feiten in deze export kloppen niet",
    "a fact of another form": "feiten in deze export kloppen niet",
    "a fact without its basis": "feiten in deze export kloppen niet",
    "a column is missing": "past niet op de tabellen",
    "a column too many": "past niet op de tabellen",
    "a kind that does not exist": "mislukt (CheckViolation)",
    "an unknown table": "beschadigd of onvolledig",
    "a line that is no JSON": "beschadigd of onvolledig",
}


def test_an_export_that_is_wrong_leaves_nothing_behind_and_shows_nothing(
    source: Instance, target: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    with_a_secret(source)
    said = {}
    for number, kind in enumerate(DAMAGES):
        directory = exported(monkeypatch, tmp_path / str(number))
        damage(kind, directory)
        capfd.readouterr()
        assert run(monkeypatch, "import", directory, WITHOUT_NUMBER) == 1, kind
        out, said[kind] = capfd.readouterr()
        assert out == "", kind
        assert is_untouched(TARGET), kind
    assert {kind: DAMAGES[kind] in error for kind, error in said.items()} == dict.fromkeys(DAMAGES, True), said
    assert not any("geheim" in error.lower() or "98765" in error for error in said.values())


def test_the_control_number_shows_a_change_that_the_checksum_cannot(
    source: Instance, target: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    with_a_secret(source)
    directory = exported(monkeypatch, tmp_path / "export")
    number = capfd.readouterr().out.split()[-1]
    rewritten(directory / "rijen.jsonl", '"budgetinzage":"alleen_totalen"', '"budgetinzage":"alles"')
    assert run(monkeypatch, "import", directory, number) == 1
    assert "controlegetal klopt niet" in capfd.readouterr().err
    assert is_untouched(TARGET)
    # Without the number nobody can tell, so someone has to ask for that.
    for arguments in ([], [number, WITHOUT_NUMBER]):
        assert run(monkeypatch, "import", directory, *arguments) == 1
        assert capfd.readouterr() == (
            "",
            "Geef het controlegetal van deze export mee, of --zonder-controlegetal als je het niet meer hebt.\n",
        )
        assert is_untouched(TARGET)
    assert run(monkeypatch, "import", directory, WITHOUT_NUMBER) == 0
    assert capfd.readouterr().err == (
        "Let op: zonder controlegetal kan Grip niet zien of iemand deze export heeft gewijzigd, "
        "ook niet wie welke rol heeft.\n"
    )


def test_an_export_of_another_commit_with_the_same_tables_is_loaded_with_a_warning(
    source: Instance, target: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    assert source.differences() == []
    directory = exported(monkeypatch, tmp_path / "export")
    for path in directory.iterdir():
        with_header(path, grip="0" * 40)
    assert load(monkeypatch, directory) == 0
    assert "niet zeker dat de export van precies deze versie van Grip komt" in capfd.readouterr().err


def test_an_export_of_a_checkout_with_loose_changes_is_never_surely_the_same(
    source: Instance, target: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    assert source.differences() == []
    here = export_import.versions()
    monkeypatch.setattr(export_import, "versions", lambda: here | {"grip": here["grip"] + "-dirty"})
    directory = exported(monkeypatch, tmp_path / "export")
    assert load(monkeypatch, directory) == 0
    assert "niet zeker dat de export van precies deze versie van Grip komt" in capfd.readouterr().err


def test_the_versions_are_those_of_this_checkout() -> None:
    found = REAL_VERSIONS()
    assert export_import.COMMIT.fullmatch(found["grip"])
    pinned = export_import.ROOT.joinpath("regelhet", "versie.env").read_text()
    assert f"REGELRECHT_COMMIT={found['regelrecht']}\n" in pinned
    revisions = export_import.ROOT.joinpath("backend", "src", "grip", "db", "migrations", "versions")
    assert list(revisions.glob(f"{found['tabellen']}*.py"))


COUNTED = "SELECT count(*), max(recorded_at), (SELECT count(*) FROM regelhet.receipts) FROM regelhet.grams"


@pytest.mark.parametrize("what", ["the same import again", "a person", "a fact", "a request"])
def test_an_import_into_an_instance_that_is_not_empty_changes_nothing(
    source: Instance,
    target: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
    what: str,
) -> None:
    assert source.differences() == []
    directory = exported(monkeypatch, tmp_path / "export")
    if what == "the same import again":
        assert load(monkeypatch, directory) == 0
    elif what == "a request":
        execute(TARGET, "INSERT INTO regelhet.receipts (key, request, response) VALUES ('verzonnen', '{}', '{}')")
    else:
        with running(TARGET, TARGET_REGELHET):
            pass
        if what == "a fact":
            without_grip(TARGET)
        else:
            execute(TARGET, "TRUNCATE sessie, roltoekenning, inlogmiddel, organisatie CASCADE")
            empty_target_regelhet()
    before = execute(TARGET, COUNTED)
    capfd.readouterr()
    assert load(monkeypatch, directory) == 1
    assert capfd.readouterr() == ("", "Grip is hier niet leeg. Importeren kan alleen in een lege omgeving.\n")
    assert execute(TARGET, COUNTED) == before


def remembered(url: str) -> list[tuple[Any, ...]]:
    return execute(url, "SELECT rol, kenmerk FROM budgetpartij ORDER BY rol")


THE_SAME = [("budgetontvanger", INSTANCE), ("budgetverstrekker", GRANTER)]


def test_the_identifiers_come_along(
    source: Instance, target: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    assert source.differences() == []
    directory = exported(monkeypatch, tmp_path / "export")
    lines = [json.loads(line) for line in directory.joinpath("rijen.jsonl").read_text().splitlines()[1:]]
    parties = [line["rij"] for line in lines if line["tabel"] == "budgetpartij"]
    assert [(party["rol"], party["kenmerk"]) for party in parties] == THE_SAME
    assert load(monkeypatch, directory) == 0
    assert remembered(TARGET) == THE_SAME
    # The server recognises them, and starts.
    with running(TARGET, TARGET_REGELHET) as copy:
        copy.agrees()


@pytest.mark.parametrize("name", export_import.IDENTIFIERS.values())
def test_an_import_under_other_identifiers_is_refused(
    source: Instance,
    target: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
    name: str,
) -> None:
    fill(source)
    directory = exported(monkeypatch, tmp_path / "export")
    capfd.readouterr()
    with monkeypatch.context() as elsewhere:
        elsewhere.setenv(name, "iemand_anders")
        assert load(monkeypatch, directory) == 1
        assert "De kenmerken in deze export zijn niet die in GRIP_INSTANCE_ID" in capfd.readouterr().err
        elsewhere.delenv(name)
        assert load(monkeypatch, directory) == 1
        assert capfd.readouterr() == (
            "",
            "Zet GRIP_INSTANCE_ID en GRIP_GRANTER_ID, de kenmerken van deze omgeving.\n",
        )
    assert is_untouched(TARGET)


def test_an_import_goes_into_a_database_that_only_remembers_the_same_identifiers(
    source: Instance, target: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    assert source.differences() == []
    directory = exported(monkeypatch, tmp_path / "export")
    capfd.readouterr()
    engine = create_engine(TARGET)
    with engine.begin() as connection:
        migrate(connection)
    engine.dispose()
    execute(
        TARGET,
        "INSERT INTO budgetpartij (rol, kenmerk, naam) VALUES ('budgetontvanger', %s, 'Eerder'),"
        " ('budgetverstrekker', 'iemand_anders', 'Iemand anders')",
        INSTANCE,
    )
    assert load(monkeypatch, directory) == 1
    assert "hoort bij een omgeving met andere kenmerken" in capfd.readouterr().err
    assert ("budgetverstrekker", "iemand_anders") in remembered(TARGET)

    execute(TARGET, "UPDATE budgetpartij SET kenmerk = %s WHERE rol = 'budgetverstrekker'", GRANTER)
    assert load(monkeypatch, directory) == 0
    assert everything(TARGET) == everything(SOURCE)


def test_an_export_without_identifiers_is_refused(
    source: Instance, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    assert source.differences() == []
    execute(SOURCE, "DELETE FROM budgetpartij")
    assert run(monkeypatch, "export", tmp_path / "export") == 1
    assert "nog niet onthouden" in capfd.readouterr().err
    assert list(tmp_path.iterdir()) == []


TRY_AGAIN = "Probeer het opnieuw. Is er toch iets geïmporteerd, dan zegt Grip dat het niet leeg is.\n"


@pytest.mark.parametrize("number", export_import.SIGNALS)
def test_an_export_that_is_interrupted_leaves_no_half_files(
    source: Instance,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
    number: signal.Signals,
) -> None:
    assert source.differences() == []

    def interrupted(_descriptor: int) -> None:
        # The first file is written by now, beside its place.
        assert list(tmp_path.rglob("feiten.jsonl"))
        signal.raise_signal(number)

    monkeypatch.setattr(os, "fsync", interrupted)
    assert run(monkeypatch, "export", tmp_path / "export") == 1
    assert capfd.readouterr() == ("", "Bezig met opruimen.\nHet is mislukt (KeyboardInterrupt).\n")
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("how", ["an error of the database", *export_import.SIGNALS])
def test_an_import_that_stops_halfway_leaves_nothing_behind(
    source: Instance,
    target: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
    how: str | signal.Signals,
) -> None:
    with_a_secret(source)
    directory = exported(monkeypatch, tmp_path / "export")
    real, done = export_import.insert, []

    def stop_at_the_texts(connection: Any, table: str, rows: Any) -> None:
        if table == "tekst":
            # The facts and most rows are in the database by now, only for this transaction.
            assert connection.execute("SELECT count(*) > 0 FROM regelhet.grams").fetchone() == (True,)
            done.append(table)
            if isinstance(how, signal.Signals):
                signal.raise_signal(how)
            connection.execute("SELECT 1 / 0")
        real(connection, table, rows)

    monkeypatch.setattr(export_import, "insert", stop_at_the_texts)
    capfd.readouterr()
    assert load(monkeypatch, directory) == 1
    assert done == ["tekst"]
    said = "Het is mislukt (DivisionByZero).\n"
    if isinstance(how, signal.Signals):
        said = "Bezig met opruimen.\nHet is mislukt (KeyboardInterrupt).\n"
    assert capfd.readouterr() == ("", said + TRY_AGAIN)
    assert is_untouched(TARGET)

    monkeypatch.setattr(export_import, "insert", real)
    assert load(monkeypatch, directory) == 0
    assert everything(TARGET) == everything(SOURCE)
