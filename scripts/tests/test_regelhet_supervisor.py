"""The script that runs every RegelHet that has to stay up. RegelHet, its start.sh and sleep are invented here."""

import os
import signal
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
SUPERVISOR = ROOT / "containers" / "regelhet-supervisor.sh"


def stand_in(directory: Path, name: str, script: str) -> None:
    path = directory / name
    path.write_text(f"#!/bin/sh\n{script}\n")
    path.chmod(0o755)


@pytest.fixture
def programs(tmp_path: Path) -> Path:
    stand_in(tmp_path, "sleep", f'echo "$1" >> {tmp_path}/pauses')
    # There is no /regelhet here. Like the real start.sh this ends as RegelHet itself.
    stand_in(tmp_path, "sh", '[ "$*" = /regelhet/start.sh ] && exec regelrecht-regelhet')
    return tmp_path


def environment(programs: Path) -> dict[str, str]:
    return {**os.environ, "PATH": f"{programs}{os.pathsep}{os.environ['PATH']}"}


def regelhet(programs: Path, then: str) -> None:
    """A RegelHet that writes down that it started, and then does this. The variable n is how often it started."""
    stand_in(programs, "regelrecht-regelhet", f"echo >> {programs}/runs\nn=$(($(wc -l < {programs}/runs)))\n{then}")


def supervise(programs: Path) -> tuple[int, int, list[str]]:
    done = subprocess.run(["/bin/sh", str(SUPERVISOR)], env=environment(programs), timeout=30, check=False)
    pauses = programs / "pauses"
    paused = pauses.read_text().split() if pauses.exists() else []
    return done.returncode, len((programs / "runs").read_text().splitlines()), paused


def test_a_regelhet_that_is_killed_starts_again_any_number_of_times(programs: Path) -> None:
    # Then it cannot start any more, so the test ends. The kills before that did not count.
    regelhet(programs, '[ "$n" -le 20 ] && kill -9 $$\nexit 3')
    assert supervise(programs) == (3, 25, ["2", "4", "8", "16"])


def test_a_regelhet_that_cannot_start_is_given_up(programs: Path) -> None:
    regelhet(programs, "exit 3")
    assert supervise(programs) == (3, 5, ["2", "4", "8", "16"])


def test_stopping_the_container_stops_regelhet(programs: Path) -> None:
    regelhet(programs, f"echo $$ > {programs}/pid\nexec /bin/sleep 60")
    supervisor = subprocess.Popen(["/bin/sh", str(SUPERVISOR)], env=environment(programs))
    pid_file = programs / "pid"
    deadline = time.monotonic() + 10
    while not (pid_file.exists() and pid_file.read_text().strip()):
        assert time.monotonic() < deadline
        time.sleep(0.01)
    supervisor.send_signal(signal.SIGTERM)
    assert supervisor.wait(10) == 0
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid_file.read_text()), 0)


@pytest.mark.parametrize("compose", ["compose.yml", "containers/preview/compose.yml", ".github/workflows/checks.yml"])
def test_every_regelhet_that_stays_up_runs_under_the_script(compose: str) -> None:
    content = (ROOT / compose).read_text()
    assert "regelhet-supervisor.sh:/supervisor.sh:ro" in content
