"""just laad-begroting, against the real RegelHet. The file is the invented one of docs/development.md.

The throwaway instance itself needs Podman and a compose provider, so these tests give the command the test
RegelHet instead. What they guard is that nothing of the file is ever printed.
"""

import contextlib
import logging
import os
import re
import signal
import subprocess
import sys
import uuid
import warnings
from collections.abc import Generator, Iterator
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from scratch_database import scratch_database
from test_example_data import empty_regelhet

import load_budget
from grip.app import create_app
from grip.regelhet import client as regelhet_module
from grip.settings import Settings

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = re.search(r"```csv\n(.*?)```", ROOT.joinpath("docs", "development.md").read_text(), re.DOTALL)
assert EXAMPLE is not None
FILE = EXAMPLE[1]
HEADER = FILE.splitlines()[0]
# As a spreadsheet saves it: with a mark in front, other line ends, quotes and an empty line.
SPREADSHEET = "\ufeff" + FILE.replace("Hosting", '"Hosting; en «beheer» 🧭"').replace("\n", "\r\n") + ";;;;;;;\r\n"
ADDS_UP = "De planning telt op tot het budget.\n"
DOES_NOT = "De planning telt niet op tot het budget.\n"
# Nothing with these may reach the output.
HIDDEN = "Geheim 98765"


@pytest.fixture(autouse=True)
def restore() -> Iterator[None]:
    """What the command changes for the whole process."""
    handlers = {number: signal.getsignal(number) for number in load_budget.SIGNALS}
    with warnings.catch_warnings():
        yield
    logging.disable(logging.NOTSET)
    for number, handler in handlers.items():
        signal.signal(number, handler)


@pytest.fixture
def instance(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The test RegelHet and a database of its own instead of the containers."""
    url = os.environ["GRIP_REGELHET_TEST_URL"]
    empty_regelhet(url)
    monkeypatch.setattr(regelhet_module, "today", lambda: date(2027, 3, 1))
    with scratch_database() as database_url:
        settings = Settings(database_url=database_url, example_instance=True, regelhet_url=url)

        @contextlib.contextmanager
        def ready() -> Generator[TestClient]:
            with TestClient(create_app(settings), raise_server_exceptions=False) as client:
                yield client

        monkeypatch.setattr(load_budget, "throwaway_instance", ready)
        yield


def run(monkeypatch: pytest.MonkeyPatch, path: Path) -> int:
    monkeypatch.setattr(sys, "argv", ["load_budget.py", str(path)])
    return load_budget.main()


def written(directory: Path, content: str) -> Path:
    path = directory / f"{HIDDEN}.csv"
    path.write_text(content, encoding="utf-8")
    return path


@pytest.mark.usefixtures("instance")
@pytest.mark.parametrize(
    ("content", "code", "verdict"),
    [
        (FILE, 0, ADDS_UP),
        (SPREADSHEET, 0, ADDS_UP),
        (FILE.replace(";650000;", ";650000,01;"), 1, DOES_NOT),
    ],
    ids=["the example", "from a spreadsheet", "one cent more"],
)
def test_it_prints_only_whether_the_planning_adds_up(
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    tmp_path: Path,
    content: str,
    code: int,
    verdict: str,
) -> None:
    assert run(monkeypatch, written(tmp_path, content)) == code
    assert capfd.readouterr() == (verdict, "")


@pytest.mark.usefixtures("instance")
def test_a_line_that_grip_refuses_is_named_by_its_number(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    # A grant that ends before its first year.
    content = FILE.replace("2027-12-31", "2026-12-31").replace("Eenmalig budget", HIDDEN)
    assert run(monkeypatch, written(tmp_path, content)) == 2
    assert capfd.readouterr() == ("", "Regel 3 van het bestand: Grip neemt dit niet aan.\n")


@pytest.mark.usefixtures("instance")
@pytest.mark.parametrize("status", [500, 502, 503])
def test_a_breakdown_is_not_blamed_on_a_line(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str], tmp_path: Path, status: int
) -> None:
    record = load_budget.Grip.record

    def broken(grip: load_budget.Grip, path: str, body: object, key: uuid.UUID) -> str:
        if path == "/toekenningen":
            raise load_budget.RefusedError(status, HIDDEN)
        return record(grip, path, body, key)

    monkeypatch.setattr(load_budget.Grip, "record", broken)
    assert run(monkeypatch, written(tmp_path, FILE)) == 2
    assert capfd.readouterr() == ("", "Het controleren is mislukt: Grip geeft een storing.\n")


@pytest.mark.usefixtures("instance")
def test_a_year_with_a_grant_and_no_budget_lines_does_not_add_up(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    content = f"{FILE}toekenning;Structureel budget;;;2028;900000;nee;\n"
    assert run(monkeypatch, written(tmp_path, content)) == 1
    assert capfd.readouterr() == (DOES_NOT, "")


# A budget line that would be accepted. Each case changes what is wrong about it.
BUDGET_LINE = {
    "soort": "regel",
    "naam": HIDDEN,
    "activiteit": HIDDEN,
    "functie": "ja",
    "jaar": "2027",
    "bedrag": "98765",
    "indicatief": "",
    "einddatum": "",
}
A_GRANT = {"soort": "toekenning", "activiteit": "", "functie": "", "indicatief": "nee"}


def with_changes(changes: dict[str, str]) -> str:
    return ";".join((BUDGET_LINE | changes)[column] for column in HEADER.split(";"))


@pytest.mark.parametrize(
    "line",
    [
        with_changes({"bedrag": "98.765"}),
        with_changes({"bedrag": "-98765"}),
        with_changes({"bedrag": "98765,5"}),
        with_changes({"functie": HIDDEN}),
        with_changes({"activiteit": ""}),
        with_changes({"naam": ""}),
        with_changes({"jaar": "98765"}),
        with_changes({"soort": HIDDEN}),
        with_changes({"indicatief": HIDDEN}),
        with_changes(A_GRANT | {"indicatief": HIDDEN}),
        with_changes(A_GRANT | {"einddatum": HIDDEN}),
        with_changes(A_GRANT | {"activiteit": HIDDEN}),
        f"regel;{HIDDEN};98765",
        '"' + with_changes({}),
    ],
)
def test_a_line_that_is_wrong_is_named_by_its_number_only(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str], tmp_path: Path, line: str
) -> None:
    assert run(monkeypatch, written(tmp_path, f"{FILE}{line}\n")) == 2
    out, err = capfd.readouterr()
    assert out == ""
    assert err.startswith("Regel 7 van het bestand: ")
    assert "Geheim" not in err
    assert "98765" not in err


def test_an_unclosed_quote_is_named_by_the_line_where_it_starts(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    content = f'{FILE}"{HIDDEN}\n{HIDDEN}\n{HIDDEN}\n'
    assert run(monkeypatch, written(tmp_path, content)) == 2
    assert capfd.readouterr() == ("", "Regel 7 van het bestand: de aanhalingstekens kloppen niet.\n")


@pytest.mark.parametrize(
    "content",
    [f"{HIDDEN}\n", HEADER + "\n", "\n".join(FILE.splitlines()[:3]), FILE + FILE.splitlines()[1] + "\n"],
    ids=["no header", "empty", "no lines", "twice"],
)
def test_a_file_that_is_wrong_says_so_without_it(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str], tmp_path: Path, content: str
) -> None:
    assert run(monkeypatch, written(tmp_path, content)) == 2
    out, err = capfd.readouterr()
    assert out == ""
    assert "Geheim" not in err
    assert "Structureel" not in err


def test_an_error_that_nobody_expected_gives_only_its_kind(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    def broken(_path: Path) -> None:
        raise ValueError(HIDDEN)

    monkeypatch.setattr(load_budget, "read", broken)
    assert run(monkeypatch, written(tmp_path, FILE)) == 2
    assert capfd.readouterr() == ("", "Het controleren is mislukt (ValueError).\n")


def test_a_file_that_cannot_be_read_is_not_named(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert run(monkeypatch, tmp_path / HIDDEN) == 2
    assert capfd.readouterr() == ("", "Het bestand is niet te lezen.\n")


def test_a_file_in_the_repository_is_refused(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    assert run(monkeypatch, ROOT / "docs" / "development.md") == 2
    assert capfd.readouterr() == ("", "Zet het bestand buiten de repository.\n")


def test_the_repository_is_recognised_however_its_path_is_written(tmp_path: Path) -> None:
    link = tmp_path / "link"
    link.symlink_to(ROOT)
    assert load_budget.inside_the_repository(link / "docs" / "development.md")
    # Where the file system does not tell capitals apart, as on macOS.
    shouted = Path(str(ROOT / "docs" / "development.md").upper())
    if shouted.exists():
        assert load_budget.inside_the_repository(shouted)
    assert not load_budget.inside_the_repository(tmp_path / "begroting.csv")


def test_the_containers_are_removed_also_when_they_do_not_start(monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[list[str]] = []

    def refuse(command: list[str], **_options: object) -> subprocess.CompletedProcess[bytes]:
        commands.append(command)
        return subprocess.CompletedProcess(command, 1 if "up" in command else 0)

    monkeypatch.setattr(subprocess, "run", refuse)
    with pytest.raises(load_budget.FileError), load_budget.throwaway_instance():
        pass
    assert commands[-1][-2:] == ["down", "--volumes"]


def test_being_asked_to_stop_does_not_cut_off_a_command(monkeypatch: pytest.MonkeyPatch) -> None:
    def interrupted(command: list[str], **options: object) -> subprocess.CompletedProcess[bytes]:
        assert options["start_new_session"] is True
        signal.raise_signal(signal.SIGINT)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", interrupted)
    assert load_budget.undisturbed(["podman"], {}) == (0, True)


@pytest.mark.parametrize("number", load_budget.SIGNALS)
def test_it_says_once_that_it_is_cleaning_up(capfd: pytest.CaptureFixture[str], number: signal.Signals) -> None:
    signal.signal(number, load_budget.stopped)
    with pytest.raises(KeyboardInterrupt):
        signal.raise_signal(number)
    signal.raise_signal(number)
    assert capfd.readouterr() == ("", "Bezig met opruimen.\n")


def test_a_signal_just_before_the_removing_does_not_skip_it(monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[str] = []

    def interrupted(command: list[str], _env: dict[str, str]) -> tuple[int, bool]:
        commands.append(command[-1] if command[-1] == "--volumes" else "up")
        if commands == ["up", "--volumes"]:
            raise KeyboardInterrupt
        return (1 if commands == ["up"] else 0), False

    monkeypatch.setattr(load_budget, "undisturbed", interrupted)
    with pytest.raises(KeyboardInterrupt), load_budget.throwaway_instance():
        pass
    assert commands == ["up", "--volumes", "--volumes"]


def test_what_could_not_be_removed_is_named(monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(load_budget, "undisturbed", lambda *_arguments: (1, False))
    load_budget.remove([], "grip-load-1", {})
    assert "podman network rm grip-load-1_default grip-load-1_regelhet" in capfd.readouterr().err


@pytest.mark.parametrize(("amount", "cents"), [("0", 0), ("1250", 125000), ("1250,05", 125005), ("0,50", 50)])
def test_an_amount_in_euros_is_written_in_cents(amount: str, cents: int) -> None:
    assert load_budget.cents(1, amount) == cents
