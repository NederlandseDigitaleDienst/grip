"""Everything an instance holds in two files, and back into an empty one: just export and just import (GDR 0030).

The files hold real data as soon as the instance does, so nothing in them is ever printed: not an amount, a name or
a line, also not in an error.
"""

import argparse
import hashlib
import json
import logging
import os
import re
import signal
import subprocess
import sys
import tempfile
import uuid
import warnings
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
from alembic.script import ScriptDirectory
from psycopg import sql
from psycopg.errors import InsufficientPrivilege, LockNotAvailable
from sqlalchemy import create_engine, make_url

import grip.db
from grip.db import migrate
from grip.db.models import Base, BudgetParty, SignInSession
from load_budget import SIGNALS, stopped

ROOT = Path(__file__).resolve().parent.parent
FORMAT = 1
# What RegelHet keeps, in the order in which it locks these tables itself, so that nobody waits in a circle. The
# receipts are part of it: without them a request that is sent again after an import would be recorded twice.
REGELHET = ("receipts", "heads", "grams", "test_clock")
# Who is signed in, how often a test was emptied, and which migrations RegelHet ran.
LEFT_BEHIND = {"sessions", "generation", "_sqlx_migrations"}
# Per file its tables, in the order that the references between them need.
PARTS = {
    "feiten": [f"regelhet.{name}" for name in REGELHET],
    "rijen": [table.name for table in Base.metadata.sorted_tables if table.name != SignInSession.__tablename__],
}
TABLES = [table for tables in PARTS.values() for table in tables]
COMMIT = re.compile(r"[0-9a-f]{40}(?:-dirty)?")
# The two files of one export say the same about these.
SHARED = ("export", "gemaakt_op", "grip", "regelrecht", "tabellen")
OPTIONS = "-c lock_timeout=10s -c TimeZone=UTC"

# Whose administration this is, and who grants its budget. Every fact holds these (GDR 0034).
IDENTIFIERS = {"budgetontvanger": "GRIP_INSTANCE_ID", "budgetverstrekker": "GRIP_GRANTER_ID"}
PARTIES = BudgetParty.__tablename__

DAMAGED = "De export is beschadigd of onvolledig. Er is niets geïmporteerd."

type Connection = psycopg.Connection[Any]


class ExportError(Exception):
    """What is wrong, without anything that is in the export."""


@dataclass(frozen=True)
class Row:
    columns: set[str]
    # As PostgreSQL wrote it. Only PostgreSQL reads it again, so no number changes on the way.
    line: str


def name_of(table: str) -> sql.Identifier:
    return sql.Identifier(*table.split("."))


def versions() -> dict[str, str]:
    described = subprocess.run(
        ["git", "describe", "--always", "--dirty", "--abbrev=40", "--exclude=*"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    regelrecht = re.search(
        r"^REGELRECHT_COMMIT=([0-9a-f]{40})$", ROOT.joinpath("regelhet", "versie.env").read_text(), re.MULTILINE
    )
    tables = ScriptDirectory(str(Path(grip.db.__file__).parent / "migrations")).get_current_head()
    if COMMIT.fullmatch(described) is None or regelrecht is None or tables is None:
        raise ExportError("Grip weet niet welke versie dit is. Voer dit uit in een checkout met git.")
    return {"grip": described, "regelrecht": regelrecht[1], "tabellen": tables}


def check_place(directory: Path) -> None:
    # By looking for .git itself: a comparison of names misses a path in other capitals on a Mac.
    if any(parent.joinpath(".git").exists() for parent in (directory, *directory.parents)):
        raise ExportError("Zet de export buiten elke git-repository.")


def check_regelhet(connection: Connection) -> None:
    """Every table and sequence of RegelHet is known here, so a new one is never forgotten without a word."""
    found = connection.execute(
        "SELECT relname FROM pg_class WHERE relnamespace = to_regnamespace('regelhet') AND relkind IN ('r', 'p', 'S')"
    )
    names = {name for (name,) in found}
    if not names:
        raise ExportError("RegelHet heeft hier nog geen tabellen. Start RegelHet eerst.")
    if names != {*REGELHET, *LEFT_BEHIND}:
        raise ExportError("RegelHet heeft hier andere tabellen dan deze versie van Grip kent.")


def may_change_something(connection: Connection, account: str) -> bool:
    """Whether it has a right beyond reading. Belonging to a role counts too, because it gets the rights of that one."""
    query = """
        SELECT rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication OR rolbypassrls
            OR has_database_privilege(role.oid, current_database(), 'CREATE')
            OR EXISTS (SELECT FROM pg_auth_members WHERE member = role.oid)
            OR EXISTS (
                SELECT FROM pg_namespace AS place
                WHERE nspname IN ('regelhet', 'public') AND has_schema_privilege(role.oid, place.oid, 'CREATE')
            )
            OR EXISTS (
                SELECT FROM pg_class AS thing
                WHERE relnamespace IN (to_regnamespace('regelhet'), to_regnamespace('public')) AND CASE
                    WHEN relkind = 'S' THEN has_sequence_privilege(role.oid, thing.oid, 'USAGE, UPDATE')
                    WHEN relkind IN ('r', 'p', 'v', 'm', 'f') THEN
                        has_table_privilege(role.oid, thing.oid, 'DELETE, TRUNCATE, TRIGGER')
                        OR has_any_column_privilege(role.oid, thing.oid, 'INSERT, UPDATE, REFERENCES')
                    ELSE false
                END
            )
        FROM pg_roles AS role WHERE rolname = %s
    """
    row = connection.execute(query, [account]).fetchone()
    return row is None or row[0] is not False


def place_of(url: str) -> tuple[object, ...]:
    """Which database this is, without the account."""
    parts = make_url(url)
    return parts.host, parts.port or 5432, parts.database, parts.query


def make_account(owner_url: str, export_url: str, *, new_password: bool = False) -> None:
    """Make the account that reads what an export holds and nothing else, or give it what it lacks.

    An account that exists keeps its password, unless a new one was asked for.
    """
    # Otherwise an account with the password of one database is made in another one.
    if place_of(owner_url) != place_of(export_url):
        raise ExportError("GRIP_DATABASE_URL en GRIP_EXPORT_DATABASE_URL wijzen niet naar dezelfde database.")
    wanted = make_url(export_url)
    if not wanted.username or not wanted.password:
        raise ExportError("GRIP_EXPORT_DATABASE_URL heeft een account met een wachtwoord nodig.")
    with psycopg.connect(owner_url, options=OPTIONS) as connection:
        check_regelhet(connection)
        exists = connection.execute("SELECT FROM pg_roles WHERE rolname = %s", [wanted.username]).fetchone()
        # An account of someone or something else.
        if exists is not None and may_change_something(connection, wanted.username):
            raise ExportError("Het account voor de export bestaat al en mag meer dan lezen. Kies een ander account.")
        account = sql.Identifier(wanted.username)
        if exists is None or new_password:
            # Hashed here, so the password itself never reaches a log of the database.
            password = connection.pgconn.encrypt_password(
                str(wanted.password).encode(), wanted.username.encode(), b"scram-sha-256"
            )
            connection.execute(
                sql.SQL("{} ROLE {} LOGIN PASSWORD {}").format(
                    sql.SQL("CREATE" if exists is None else "ALTER"), account, sql.Literal(password.decode())
                )
            )
        connection.execute(sql.SQL("GRANT USAGE ON SCHEMA public, regelhet TO {}").format(account))
        readable = sql.SQL(", ").join(map(name_of, [*TABLES, "alembic_version"]))
        connection.execute(sql.SQL("GRANT SELECT ON {} TO {}").format(readable, account))


def lines_of(connection: Connection, table: str) -> list[bytes]:
    query = sql.SQL(
        "SELECT json_build_object('tabel', {}::text, 'rij', to_json(entry))::text"
        " FROM (SELECT * FROM {} ORDER BY 1, 2) AS entry"
    ).format(sql.Literal(table), name_of(table))
    return [line.encode() + b"\n" for (line,) in connection.execute(query)]


def contents(url: str) -> dict[str, bytes]:
    """The two files, from one moment of the database."""
    header = {
        "grip_export": FORMAT,
        "export": str(uuid.uuid4()),
        "gemaakt_op": datetime.now(UTC).isoformat(timespec="seconds"),
        **versions(),
    }
    files = {}
    try:
        opened = psycopg.connect(url, options=OPTIONS)
    except psycopg.OperationalError:
        raise ExportError("Het account voor de export kan niet inloggen op de database.") from None
    with opened as connection:
        connection.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        connection.read_only = True
        # Before anything is read, because emptying a table also empties it for who started reading before that.
        tables = sql.SQL(", ").join(map(name_of, TABLES))
        connection.execute(sql.SQL("LOCK TABLE {} IN ACCESS SHARE MODE").format(tables))
        check_regelhet(connection)
        if may_change_something(connection, connection.info.user):
            raise ExportError("Het account voor de export mag meer dan lezen. Maak er een aan met just export-account.")
        if connection.execute("SELECT version_num FROM alembic_version").fetchall() != [(header["tabellen"],)]:
            raise ExportError("De tabellen zijn van een andere versie van Grip. Voer eerst just migrate uit.")
        if len(connection.execute(sql.SQL("SELECT FROM {}").format(name_of(PARTIES))).fetchall()) != len(IDENTIFIERS):
            raise ExportError(
                "Deze omgeving heeft haar kenmerken nog niet onthouden, en zonder die is een export niet te "
                "importeren. Start de server opnieuw terwijl RegelHet draait."
            )
        for part, names in PARTS.items():
            body = b"".join(line for table in names for line in lines_of(connection, table))
            first = header | {"deel": part, "sha256": hashlib.sha256(body).hexdigest()}
            files[part] = json.dumps(first).encode() + b"\n" + body
    return files


def control_number(files: dict[str, bytes]) -> str:
    """The same as cat feiten.jsonl rijen.jsonl | shasum -a 256."""
    return hashlib.sha256(b"".join(files[part] for part in PARTS)).hexdigest()


def write_export(directory: Path, url: str) -> str:
    """Write an export into a new directory that only its owner can open, and give its control number."""
    check_place(directory)
    if directory.exists() or directory.is_symlink():
        raise ExportError("Deze map bestaat al. Kies een nieuwe map voor de export.")
    files = contents(url)
    try:
        # Beside its place, so that a half export never gets the name of a whole one.
        with tempfile.TemporaryDirectory(prefix=".grip-export-", dir=directory.parent) as temporary:
            half = Path(temporary, "export")
            half.mkdir(mode=0o700)
            for part, content in files.items():
                opened = os.open(half / f"{part}.jsonl", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(opened, "wb") as file:
                    file.write(content)
                    file.flush()
                    os.fsync(file.fileno())
            half.rename(directory)
    except OSError:
        raise ExportError("De export is daar niet te schrijven.") from None
    return control_number(files)


def rows_of(part: str, content: bytes) -> tuple[dict[str, str], dict[str, list[Row]]]:
    """The header and the rows of one file, when it is whole."""
    first, _, body = content.partition(b"\n")
    rows: dict[str, list[Row]] = {table: [] for table in PARTS[part]}
    try:
        header = json.loads(first)
        if header["grip_export"] != FORMAT:
            raise ExportError("Deze export heeft een vorm die deze versie van Grip niet kent.")
        if header["deel"] != part or header["sha256"] != hashlib.sha256(body).hexdigest():
            raise ExportError(DAMAGED)
        shared = {name: str(header[name]) for name in SHARED}
        # The last one is empty, because every line has an end.
        for line in body.decode().split("\n")[:-1]:
            entry = json.loads(line)
            rows[entry["tabel"]].append(Row(set(entry["rij"]), line))
    except (ValueError, KeyError, TypeError) as error:
        raise ExportError(DAMAGED) from error
    if COMMIT.fullmatch(shared["grip"]) is None:
        raise ExportError(DAMAGED)
    return shared, rows


def read_export(directory: Path, expected: str | None) -> tuple[dict[str, str], dict[str, list[Row]]]:
    check_place(directory)
    try:
        files = {part: directory.joinpath(f"{part}.jsonl").read_bytes() for part in PARTS}
    except OSError:
        raise ExportError("In deze map staan geen leesbare feiten.jsonl en rijen.jsonl.") from None
    if expected is not None and expected != control_number(files):
        raise ExportError("Het controlegetal klopt niet. Er is niets geïmporteerd.")
    header: dict[str, str] | None = None
    rows: dict[str, list[Row]] = {}
    for part, content in files.items():
        shared, found = rows_of(part, content)
        if header not in (None, shared):
            raise ExportError("De twee bestanden horen niet bij dezelfde export. Er is niets geïmporteerd.")
        header = shared
        rows |= found
    assert header is not None  # noqa: S101
    return header, rows


def insert(connection: Connection, table: str, rows: Sequence[Row]) -> None:
    columns = {
        name
        for (name,) in connection.execute(
            "SELECT attname FROM pg_attribute WHERE attrelid = %s::regclass AND attnum > 0 AND NOT attisdropped",
            [table],
        )
    }
    # PostgreSQL would leave out what it does not know and make empty what it misses.
    if any(row.columns != columns for row in rows):
        raise ExportError("De export past niet op de tabellen die hier staan. Er is niets geïmporteerd.")
    # In one statement, because an organisation can come before the one that it falls under. In a function that catches
    # its own error, because the database writes any other error in its log, together with the row that was wrong.
    function = sql.SQL("""
        CREATE OR REPLACE FUNCTION pg_temp.insert_lines(lines text[]) RETURNS text LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO {0} SELECT entry.* FROM unnest(lines) AS line,
                json_populate_record(NULL::{0}, line::json -> 'rij') AS entry;
            RETURN NULL;
        EXCEPTION WHEN OTHERS THEN
            RETURN SQLSTATE;
        END $$
    """)
    connection.execute(function.format(name_of(table)))
    for (state,) in connection.execute("SELECT pg_temp.insert_lines(%s::text[])", [[row.line for row in rows]]):
        if state is not None:
            raise psycopg.errors.lookup(state)


def check_identifiers(rows: Sequence[Row]) -> None:
    """The facts hold the identifiers, so under others nobody would find them again."""
    entries = [json.loads(row.line)["rij"] for row in rows]
    exported = {entry.get("rol"): entry.get("kenmerk") for entry in entries}
    if exported != identifiers_of_this_instance():
        raise ExportError(
            "De kenmerken in deze export zijn niet die in GRIP_INSTANCE_ID en GRIP_GRANTER_ID. Importeren kan alleen "
            "in een omgeving met dezelfde kenmerken."
        )


def check_what_is_remembered(connection: Connection) -> None:
    """A server that has started before has kept its identifiers, and these cannot change any more."""
    found = dict(connection.execute(sql.SQL("SELECT rol, kenmerk FROM {}").format(name_of(PARTIES))).fetchall())
    if found and found != identifiers_of_this_instance():
        raise ExportError("Deze database hoort bij een omgeving met andere kenmerken. Gebruik een lege database.")


def check_empty(connection: Connection) -> None:
    for table in TABLES:
        # RegelHet can have set its clock already, or have a head of zero for a cell without facts. The server
        # remembers its identifiers when it first starts.
        if table in ("regelhet.heads", "regelhet.test_clock", PARTIES):
            continue
        row = connection.execute(sql.SQL("SELECT EXISTS (SELECT FROM {})").format(name_of(table))).fetchone()
        if row != (False,):
            raise ExportError("Grip is hier niet leeg. Importeren kan alleen in een lege omgeving.")


def check_numbers(connection: Connection) -> None:
    """RegelHet goes on counting from the head of a cell, and reads nothing of a cell with a fact that is not whole."""
    wrong = connection.execute("""
        SELECT FROM regelhet.heads LEFT JOIN (
            SELECT cell, count(*) AS number, max(seq) AS last,
                bool_and(
                    format_version = 1
                    AND (gram ->> 'sequence', gram ->> 'id') IS NOT DISTINCT FROM (seq::text, gram_id)
                    AND jsonb_path_exists(gram, '$ ? (@.kind.type() == "string" && @.basis.type() == "string"
                        && @.recording_actor.type() == "string" && @.recorded_on.type() == "string"
                        && @.fields.type() == "object")')
                ) AS sound
            FROM regelhet.grams GROUP BY cell
        ) AS recorded USING (cell)
        WHERE (head, head) IS DISTINCT FROM (coalesce(number, 0), coalesce(last, 0)) OR NOT coalesce(sound, true)
    """)
    if wrong.rowcount:
        raise ExportError("De feiten in deze export kloppen niet of zijn niet compleet. Er is niets geïmporteerd.")


def load_export(directory: Path, expected: str | None, url: str) -> bool:
    """Load an export into an empty instance, all of it or nothing, and say whether it is surely of this Grip."""
    header, rows = read_export(directory, expected)
    here = versions()
    if any(header[name] != here[name] for name in ("regelrecht", "tabellen")):
        raise ExportError(
            f"Deze export hoort bij een andere versie van Grip. Importeer haar met versie {header['grip']} "
            "en werk Grip daarna bij."
        )
    check_identifiers(rows[PARTIES])
    engine = create_engine(url, connect_args={"options": OPTIONS})
    try:
        with engine.begin() as transaction:
            migrate(transaction)
            connection: Connection = transaction.connection.driver_connection  # ty: ignore[invalid-assignment]
            check_regelhet(connection)
            tables = sql.SQL(", ").join(map(name_of, TABLES))
            connection.execute(sql.SQL("LOCK TABLE {} IN ACCESS EXCLUSIVE MODE").format(tables))
            check_empty(connection)
            check_what_is_remembered(connection)
            for table in ("regelhet.heads", "regelhet.test_clock", PARTIES):
                connection.execute(sql.SQL("DELETE FROM {}").format(name_of(table)))
            for table in TABLES:
                insert(connection, table, rows[table])
            check_numbers(connection)
    finally:
        engine.dispose()
    # Two checkouts with different changes that are not in a commit have the same version.
    return header["grip"] == here["grip"] and not here["grip"].endswith("-dirty")


def address_of_the_owner() -> str:
    found = os.environ.get("GRIP_DATABASE_URL")
    if not found:
        raise ExportError("Zet GRIP_DATABASE_URL, met het account dat eigenaar van de tabellen is.")
    return found


def address_to_export() -> str:
    found = os.environ.get("GRIP_EXPORT_DATABASE_URL")
    if not found:
        raise ExportError("Zet GRIP_EXPORT_DATABASE_URL, met een eigen account en wachtwoord voor de export.")
    return found


def identifiers_of_this_instance() -> dict[str, str]:
    found = {role: os.environ.get(name, "") for role, name in IDENTIFIERS.items()}
    if not all(found.values()):
        raise ExportError("Zet GRIP_INSTANCE_ID en GRIP_GRANTER_ID, de kenmerken van deze omgeving.")
    return found


def carry_out(options: argparse.Namespace) -> None:
    if options.wat == "account":
        make_account(address_of_the_owner(), address_to_export(), new_password=options.nieuw_wachtwoord)
    elif options.wat == "export":
        number = write_export(options.map.resolve(), address_to_export())
        print(f"De export staat klaar. Bewaar het controlegetal ergens anders dan de bestanden: {number}")
    else:
        if (options.controlegetal is None) != options.zonder_controlegetal:
            raise ExportError(
                "Geef het controlegetal van deze export mee, of --zonder-controlegetal als je het niet meer hebt."
            )
        if options.zonder_controlegetal:
            print(
                "Let op: zonder controlegetal kan Grip niet zien of iemand deze export heeft gewijzigd, "
                "ook niet wie welke rol heeft.",
                file=sys.stderr,
            )
        if not load_export(options.map.resolve(), options.controlegetal, address_of_the_owner()):
            print(
                "Let op: het is niet zeker dat de export van precies deze versie van Grip komt. De tabellen en "
                "RegelRecht zijn hetzelfde, maar bij andere regelingen kunnen bedragen verschillen.",
                file=sys.stderr,
            )
        print("De import is klaar.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Exporteer alles van deze omgeving, of importeer het in een lege.")
    commands = parser.add_subparsers(dest="wat", required=True)
    account = commands.add_parser("account", help="maak het account dat alleen leest wat in een export staat")
    account.add_argument("--nieuw-wachtwoord", action="store_true", help="ook als het account al bestaat")
    commands.add_parser("export").add_argument("map", type=Path, help="een nieuwe map buiten elke git-repository")
    importing = commands.add_parser("import")
    importing.add_argument("map", type=Path, help="de map van een export")
    importing.add_argument("controlegetal", nargs="?", help="wat de export liet zien")
    importing.add_argument("--zonder-controlegetal", action="store_true", help="als je het niet meer hebt")
    options = parser.parse_args()
    # Libraries can put a value in a log or a warning.
    logging.disable(logging.CRITICAL)
    warnings.simplefilter("ignore")
    for number in SIGNALS:
        signal.signal(number, stopped)
    try:
        carry_out(options)
    except ExportError as error:
        print(error, file=sys.stderr)
        return 1
    # An error of the database can hold a row, so of every other error only its kind is shown.
    except BaseException as error:
        # SQLAlchemy keeps the error of the database in its own.
        reason = getattr(error, "orig", None) or error
        if isinstance(reason, InsufficientPrivilege):
            print("Dit account van de database mag dit niet. Zie docs/development.md.", file=sys.stderr)
            return 1
        if isinstance(reason, LockNotAvailable):
            print("Iets anders gebruikt de tabellen. Stop de server en probeer het opnieuw.", file=sys.stderr)
            return 1
        print(f"Het is mislukt ({type(reason).__name__}).", file=sys.stderr)
        if options.wat == "import":
            # Only when the connection broke at the very last moment, nobody knows.
            print(
                "Probeer het opnieuw. Is er toch iets geïmporteerd, dan zegt Grip dat het niet leeg is.",
                file=sys.stderr,
            )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
