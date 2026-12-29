"""Check that the planning in a local file adds up to the budget: just laad-begroting <path>.

The file can hold real data (GDR 0029). So it goes into an instance of its own, with databases in memory, that is
gone afterwards, and nothing of the file is ever printed: not an amount, a name or a line, also not in an error.
"""

import argparse
import contextlib
import csv
import logging
import os
import re
import signal
import socket
import subprocess
import sys
import uuid
import warnings
from collections.abc import Generator
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from types import FrameType
from typing import NoReturn

import httpx2
from fastapi.testclient import TestClient

from grip.app import create_app
from grip.settings import Settings
from grip_client import Grip, RefusedError

ROOT = Path(__file__).resolve().parent.parent
HEADER = ["soort", "naam", "activiteit", "functie", "jaar", "bedrag", "indicatief", "einddatum"]
# Whole euros, or euros with two decimals. No thousands separators, because those can be read in two ways.
AMOUNT = re.compile(r"(?P<euros>[0-9]{1,13})(?:,(?P<cents>[0-9]{2}))?")
FLAGS = {"ja": True, "nee": False}


class FileError(Exception):
    """What is wrong with the file, without anything that is in it."""


@dataclass
class Grant:
    row: int
    name: str
    end: str | None
    years: dict[int, tuple[int, bool]] = field(default_factory=dict)


@dataclass
class Line:
    row: int
    name: str
    activity: str
    function: bool
    years: dict[int, int] = field(default_factory=dict)


@dataclass(frozen=True)
class Plan:
    grants: list[Grant]
    lines: list[Line]


def fail(row: int, problem: str) -> NoReturn:
    raise FileError(f"Regel {row} van het bestand: {problem}")


def cents(row: int, written: str) -> int:
    """The same amount in cents. This rewrites the notation and calculates nothing."""
    found = AMOUNT.fullmatch(written)
    if found is None:
        fail(row, "het bedrag is niet geschreven als 1250 of 1250,50.")
    return int(f"{found['euros']}{found['cents'] or '00'}")


def flag(row: int, column: str, written: str) -> bool:
    if written not in FLAGS:
        fail(row, f"bij {column} hoort ja of nee.")
    return FLAGS[written]


def year_of(row: int, written: str) -> int:
    if re.fullmatch("20[0-9]{2}", written) is None:
        fail(row, "het jaar is niet geschreven als 2027.")
    return int(written)


def end_of(row: int, written: str) -> str | None:
    if written == "":
        return None
    try:
        if date.fromisoformat(written).isoformat() == written:
            return written
    except ValueError:
        pass
    fail(row, "de einddatum is niet geschreven als 2027-12-31.")


def read(path: Path) -> Plan:
    try:
        # With or without the mark that a spreadsheet puts in front.
        content = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise FileError("Het bestand is geen tekst in UTF-8.") from None
    except OSError:
        raise FileError("Het bestand is niet te lezen.") from None
    # The numbers of the lines of the record being read: a quoted value can span several.
    taken: list[int] = []

    def numbered() -> Generator[str]:
        for number, line in enumerate(content.splitlines(), start=1):
            taken.append(number)
            yield line

    rows = csv.reader(numbered(), delimiter=";", strict=True)
    grants: dict[str, Grant] = {}
    lines: dict[tuple[str, str], Line] = {}
    try:
        if [name.strip() for name in next(rows, [])] != HEADER:
            raise FileError(f"De eerste regel van het bestand moet zijn: {';'.join(HEADER)}")
        taken.clear()
        for values in rows:
            if any(value.strip() for value in values):
                add(taken[0], [value.strip() for value in values], grants, lines)
            taken.clear()
    except csv.Error:
        fail(taken[0], "de aanhalingstekens kloppen niet.")
    if not grants or not lines:
        raise FileError("Het bestand heeft minstens een toekenning en een begrotingsregel nodig.")
    return Plan(list(grants.values()), list(lines.values()))


def add(row: int, values: list[str], grants: dict[str, Grant], lines: dict[tuple[str, str], Line]) -> None:
    if len(values) != len(HEADER):
        fail(row, "het aantal kolommen klopt niet.")
    kind, name, activity, function, written_year, written_amount, indicative, end = values
    if not name:
        fail(row, "de naam ontbreekt.")
    year, amount = year_of(row, written_year), cents(row, written_amount)
    if kind == "toekenning":
        if activity or function:
            fail(row, "een toekenning heeft geen activiteit en geen functie.")
        grant = grants.setdefault(name, Grant(row, name, end_of(row, end)))
        if grant.end != end_of(row, end):
            fail(row, "deze toekenning heeft op een andere regel een andere einddatum.")
        if year in grant.years:
            fail(row, "dit jaar staat al bij deze toekenning.")
        grant.years[year] = (amount, flag(row, "indicatief", indicative))
    elif kind == "regel":
        if indicative or end:
            fail(row, "een begrotingsregel heeft geen indicatief en geen einddatum.")
        if not activity:
            fail(row, "de activiteit ontbreekt.")
        is_function = flag(row, "functie", function)
        line = lines.setdefault((activity, name), Line(row, name, activity, is_function))
        if line.function != is_function:
            fail(row, "deze begrotingsregel heeft op een andere regel een andere waarde bij functie.")
        if year in line.years:
            fail(row, "dit jaar staat al bij deze begrotingsregel.")
        line.years[year] = amount
    else:
        fail(row, "de soort is niet toekenning of regel.")


def load(http: httpx2.Client, plan: Plan) -> bool:
    """Record the file in an empty instance, and say whether the planning adds up to the budget.

    It does when RegelHet finds no difference in any year that has a grant or a budget line.
    """
    grip = Grip(http)
    grip.sign_in()

    def record(path: str, body: object) -> str:
        return grip.record(path, body, uuid.uuid4())

    def text(kind: str, content: str) -> str:
        return record("/teksten", {"soort": kind, "inhoud": content})

    source = text("bron", "Lokaal bestand")
    activities: dict[str, str] = {}
    row = 0
    try:
        for grant in plan.grants:
            row = grant.row
            record(
                "/toekenningen",
                {
                    "toekenning": text("toekenning", grant.name),
                    "basis": "brief",
                    "incidenteel": grant.end is not None,
                    "einddatum": grant.end,
                    "jaren": [
                        {"jaar": year, "bedrag": amount, "indicatief": guess}
                        for year, (amount, guess) in grant.years.items()
                    ],
                    "bron": source,
                },
            )
        for line in plan.lines:
            row = line.row
            if line.activity not in activities:
                activities[line.activity] = text("activiteit", line.activity)
            record(
                "/begrotingsregels",
                {
                    "begrotingsregel": text("begrotingsregel", line.name),
                    "activiteit": activities[line.activity],
                    "functie": line.function,
                    "jaren": [{"jaar": year, "bedrag": amount} for year, amount in line.years.items()],
                    "bron": source,
                },
            )
    except RefusedError as error:
        # A breakdown says nothing about the line.
        if not 400 <= error.status < 500:
            raise FileError("Het controleren is mislukt: Grip geeft een storing.") from None
        fail(row, "Grip neemt dit niet aan.")
    granted = {year for grant in plan.grants for year in grant.years}
    years = sorted(granted | {year for line in plan.lines for year in line.years})
    differences = [grip.get(f"/begrotingen/{year}/planning")["verschil_met_budget"] for year in years]
    return all(difference == 0 for difference in differences)


SIGNALS = (signal.SIGINT, signal.SIGQUIT, signal.SIGTERM, signal.SIGHUP)


def announce_cleaning_up() -> None:
    # Straight to the file descriptor, which also works inside a signal handler. The terminal can be gone.
    with contextlib.suppress(OSError):
        os.write(2, b"Bezig met opruimen.\n")


def ignore_signals() -> None:
    for number in SIGNALS:
        signal.signal(number, signal.SIG_IGN)


def stopped(_signal: int, _frame: FrameType | None) -> NoReturn:
    # Only the first one counts, so that another one cannot cut off the cleaning up.
    ignore_signals()
    announce_cleaning_up()
    raise KeyboardInterrupt


def undisturbed(command: list[str], env: dict[str, str]) -> tuple[int, bool]:
    """Run a command to its end, and say how it ended and whether someone asked to stop meanwhile.

    Stopping it halfway can leave containers behind, so it runs in a session of its own.
    """
    asked: list[int] = []

    def ask(number: int, _frame: FrameType | None) -> None:
        # Noted before saying so: the same signal can arrive again while the line is written.
        asked.append(number)
        if len(asked) == 1:
            announce_cleaning_up()

    heeded = [number for number in SIGNALS if signal.getsignal(number) != signal.SIG_IGN]
    before = {number: signal.signal(number, ask) for number in heeded}
    try:
        done = subprocess.run(command, env=env, capture_output=True, check=False, start_new_session=True)
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)
    return done.returncode, bool(asked)


def free_port() -> str:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return str(probe.getsockname()[1])


@contextlib.contextmanager
def throwaway_instance() -> Generator[httpx2.Client]:
    """A database and a RegelHet in memory, with the server in this process, so its API listens nowhere."""
    database, regelhet = free_port(), free_port()
    env = os.environ | {"GRIP_LOAD_DB_PORT": database, "GRIP_LOAD_REGELHET_PORT": regelhet}
    project = f"grip-load-{os.getpid()}"
    file = str(ROOT.joinpath("compose.yml"))
    compose = ["podman", "compose", "--project-name", project, "--file", file, "--profile", "load"]
    try:
        up = [*compose, "up", "--detach", "--wait", "database-load", "regelhet-load"]
        failed, asked = undisturbed(up, env)
        if asked:
            ignore_signals()
            raise KeyboardInterrupt
        if failed:
            raise FileError("De tijdelijke omgeving start niet. Is Podman gestart?")
        settings = Settings(
            database_url=f"postgresql://grip:grip-dev@127.0.0.1:{database}/grip",
            regelhet_url=f"http://127.0.0.1:{regelhet}",
            example_instance=True,
            secure_cookie=False,
            frontend_dir=None,
        )
        with TestClient(create_app(settings), raise_server_exceptions=False) as client:
            yield client
    finally:
        # A first signal can arrive before the removing is protected against it. There is no second one.
        try:
            remove(compose, project, env)
        except KeyboardInterrupt:
            remove(compose, project, env)
            raise


def remove(compose: list[str], project: str, env: dict[str, str]) -> None:
    failed, _asked = undisturbed([*compose, "down", "--volumes"], env)
    if failed:
        containers = f"{project}-regelhet-load-1 {project}-database-load-1"
        networks = f"{project}_default {project}_regelhet"
        by_hand = f"podman rm --force {containers} && podman network rm {networks}"
        print(f"Ruim zelf op: {by_hand}", file=sys.stderr)


def inside_the_repository(path: Path) -> bool:
    """Also the main checkout, when this one is a worktree of it."""
    command = ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"]
    found = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    checkouts = [ROOT]
    if found.returncode == 0:
        checkouts.append(Path(found.stdout.strip()).resolve().parent)
    # By identity: one folder can be written in more than one way, such as in capitals on macOS.
    folders = [folder for folder in (path, *path.parents) if folder.exists()]
    return any(os.path.samefile(folder, checkout) for folder in folders for checkout in checkouts)


def main() -> int:
    """0 when the planning adds up, 1 when it does not, 2 when that could not be checked."""
    parser = argparse.ArgumentParser(description="Controleer of de planning in een bestand optelt tot het budget.")
    parser.add_argument("bestand", type=Path, help="een bestand buiten de repository")
    path = parser.parse_args().bestand.resolve()
    # Libraries and the server can put what they were sent in a log or a warning.
    logging.disable(logging.CRITICAL)
    warnings.simplefilter("ignore")
    for number in SIGNALS:
        signal.signal(number, stopped)
    try:
        if inside_the_repository(path):
            raise FileError("Zet het bestand buiten de repository.")
        plan = read(path)
        with throwaway_instance() as http:
            adds_up = load(http, plan)
    except FileError as error:
        print(error, file=sys.stderr)
        return 2
    # Every error, because a traceback or a message can hold what is in the file.
    except BaseException as error:
        print(f"Het controleren is mislukt ({type(error).__name__}).", file=sys.stderr)
        return 2
    print("De planning telt op tot het budget." if adds_up else "De planning telt niet op tot het budget.")
    return 0 if adds_up else 1


if __name__ == "__main__":
    sys.exit(main())
