import hashlib
import io
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "check_data_files.py"


def git(repo: Path, *args: str) -> str:
    command = ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", "-c", "commit.gpgsign=false"]
    return subprocess.run([*command, *args], cwd=repo, capture_output=True, text=True, check=True).stdout


@pytest.fixture(params=["sha1", "sha256"])
def repo(tmp_path: Path, request: pytest.FixtureRequest) -> Path:
    path = tmp_path / "repo"
    path.mkdir()
    git(path, "init", "--quiet", f"--object-format={request.param}")
    return path


def add(repo: Path, name: str, content: bytes) -> None:
    target = repo / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    git(repo, "add", "--force", name)


def check(repo: Path, *args: str, terms: Path | None = None, stdin: str = "") -> subprocess.CompletedProcess[str]:
    env = {"PATH": "/usr/bin:/bin:/usr/local/bin", "GRIP_PRIVATE_TERMS": str(terms or repo / "no-terms")}
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=repo,
        env=env,
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )


def spreadsheet() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("xl/workbook.xml", "<workbook/>")
    return buffer.getvalue()


def table(rows: int) -> bytes:
    return "".join(f"post {row};vast;{10_000 + row}\n" for row in range(rows)).encode()


@pytest.mark.parametrize("name", ["x.xlsx", "notes.md", "backend/x.py", "begroting"])
def test_a_spreadsheet_is_refused_under_any_name(repo: Path, name: str) -> None:
    add(repo, name, spreadsheet())
    result = check(repo)
    assert result.returncode == 1
    assert name in result.stderr


@pytest.mark.parametrize("name", ["x.csv", "docs/x.md", "data.json"])
def test_a_table_with_amounts_is_refused(repo: Path, name: str) -> None:
    add(repo, name, table(20))
    assert check(repo).returncode == 1


def test_source_files_pass(repo: Path) -> None:
    add(repo, "README.md", "# Grip\n\nEen tekst met spaties en é.\n".encode())
    add(repo, "backend/src/grip/app.py", b"PORT = 8610\n")
    add(repo, "docs/small.md", table(3))
    add(repo, ".github/renovate.json", b"{}\n")
    result = check(repo)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "name",
    [
        "regelhet/versie.env",
        "regelhet/bron.yaml",
        "regelhet/ui_spec.yaml",
        "regelhet/casussen/begroting.yaml",
        "regelhet/cells/budgetontvanger/cel.yaml",
        "regelhet/cells/budgetverstrekker/reductions/reductie_toekenning/2026-01-01.yaml",
        "regelhet/rekenvoorbeelden/budget.feature",
        "regelhet/regulation/nl/uitvoeringsbeleid/budget/2026-01-01.yaml",
    ],
)
def test_the_files_of_regelhet_are_judged_by_their_content(repo: Path, name: str) -> None:
    add(repo, name, b"name: MOZa\n")
    result = check(repo)
    assert result.returncode == 0, result.stderr
    add(repo, name, table(20))
    assert check(repo).returncode == 1


@pytest.mark.parametrize(
    "name",
    [
        "regelhet/.env",
        "regelhet/gegevens.yaml",
        "regelhet/casussen/begroting.csv",
        "regelhet/cells/budgetontvanger/kroniek.yaml",
        "regelhet/cells/budgetverstrekker/reductions/kroniek.yaml",
        "regelhet/rekenvoorbeelden/budget.csv",
        "regelhet/regulation/nl/uitvoeringsbeleid/budget/begroting.yaml",
        "backend/regelhet/bron.yaml",
    ],
)
def test_other_files_beside_the_regulations_are_refused(repo: Path, name: str) -> None:
    add(repo, name, b"name: MOZa\n")
    assert check(repo).returncode == 1


def test_a_fixture_is_allowed_only_with_its_exact_content_and_path(repo: Path) -> None:
    content = table(20)
    digest = hashlib.sha256(content).hexdigest()
    add(repo, "scripts/data-files.sha256", f"{digest}  fixtures/fictional.csv\n".encode())
    add(repo, "fixtures/fictional.csv", content)
    assert check(repo).returncode == 0
    add(repo, "fixtures/fictional.csv", content + b"x")
    assert check(repo).returncode == 1
    add(repo, "fixtures/fictional.csv", content)
    add(repo, "fixtures/other.csv", content)
    assert check(repo).returncode == 1


def test_a_file_removed_in_a_later_commit_is_still_refused(repo: Path) -> None:
    add(repo, "README.md", b"# Grip\n")
    git(repo, "commit", "--quiet", "-m", "start")
    base = git(repo, "rev-parse", "HEAD").strip()
    add(repo, "x.xlsx", spreadsheet())
    git(repo, "commit", "--quiet", "-m", "add")
    git(repo, "rm", "--quiet", "x.xlsx")
    git(repo, "commit", "--quiet", "-m", "remove")
    assert check(repo).returncode == 0
    assert check(repo, "--commits", f"{base}..HEAD").returncode == 1


def test_a_symbolic_link_is_refused(repo: Path) -> None:
    (repo / "README.md").symlink_to("/etc/hosts")
    git(repo, "add", "README.md")
    assert check(repo).returncode == 1


@pytest.mark.parametrize("written", ["1234567", "1.234.567", "1 234 567"])
def test_a_private_term_is_found_and_never_printed(repo: Path, tmp_path: Path, written: str) -> None:
    terms = tmp_path / "terms.txt"
    terms.write_text("1234567\n")
    add(repo, "README.md", f"Het bedrag is {written}.\n".encode())
    result = check(repo, terms=terms)
    assert result.returncode == 1
    assert "1234567" not in result.stderr + result.stdout


def test_every_pushed_ref_is_checked(repo: Path) -> None:
    add(repo, "README.md", b"# Grip\n")
    git(repo, "commit", "--quiet", "-m", "start")
    clean = git(repo, "rev-parse", "HEAD").strip()
    git(repo, "checkout", "--quiet", "-b", "second")
    add(repo, "x.xlsx", spreadsheet())
    git(repo, "commit", "--quiet", "-m", "add")
    dirty = git(repo, "rev-parse", "HEAD").strip()
    git(repo, "checkout", "--quiet", "-")
    zero = "0" * len(clean)
    deletion = f"(delete) {zero} refs/heads/old {clean}\n"
    lines = f"refs/heads/a {clean} refs/heads/a {zero}\n{deletion}"
    assert check(repo, "--pre-push", "origin", stdin=lines).returncode == 0
    lines += f"refs/heads/b {dirty} refs/heads/b {zero}\n"
    assert check(repo, "--pre-push", "origin", stdin=lines).returncode == 1


@pytest.mark.parametrize(
    "row",
    ["| post {n} | € 12.345 |", "post {n};vast;950", 'post {n},vast,"12,345.67"', "post {n}    **12.345,-**"],
)
def test_ordinary_table_exports_are_refused(repo: Path, row: str) -> None:
    add(repo, "notes.md", "\n".join(row.format(n=n) for n in range(20)).encode())
    assert check(repo).returncode == 1


def test_a_list_of_people_is_refused(repo: Path) -> None:
    add(repo, "notes.md", "\n".join(f"persoon{n}@organisatie.nl" for n in range(20)).encode())
    assert check(repo).returncode == 1


def test_a_commit_that_only_another_remote_has_is_checked(repo: Path) -> None:
    add(repo, "x.xlsx", spreadsheet())
    git(repo, "commit", "--quiet", "-m", "add")
    tip = git(repo, "rev-parse", "HEAD").strip()
    git(repo, "update-ref", "refs/remotes/private/main", tip)
    line = f"refs/heads/main {tip} refs/heads/main {'0' * len(tip)}\n"
    assert check(repo, "--pre-push", "public", stdin=line).returncode == 1


def test_private_terms_in_messages_and_paths(repo: Path, tmp_path: Path) -> None:
    terms = tmp_path / "terms.txt"
    terms.write_text("\ufeffZandkasteel\n", encoding="utf-8")
    message = tmp_path / "message"
    message.write_text("Over het zandkasteel\n")
    assert check(repo, "--message", str(message), terms=terms).returncode == 1
    add(repo, "offerte-zandkasteel.md", b"tekst\n")
    result = check(repo, terms=terms)
    assert result.returncode == 1
    assert "zandkasteel" not in result.stderr.casefold()
    git(repo, "commit", "--quiet", "--allow-empty", "-m", "zandkasteel")
    tip = git(repo, "rev-parse", "HEAD").strip()
    line = f"refs/heads/main {tip} refs/heads/main {'0' * len(tip)}\n"
    assert "message contains" in check(repo, "--pre-push", "origin", terms=terms, stdin=line).stderr


def test_a_fixture_changed_twice_passes_commit_by_commit(repo: Path) -> None:
    add(repo, "README.md", b"# Grip\n")
    git(repo, "commit", "--quiet", "-m", "start")
    base = git(repo, "rev-parse", "HEAD").strip()
    for content in (table(20), table(21)):
        digest = hashlib.sha256(content).hexdigest()
        add(repo, "scripts/data-files.sha256", f"{digest}  fixtures/fictional.csv\n".encode())
        add(repo, "fixtures/fictional.csv", content)
        git(repo, "commit", "--quiet", "-m", "fixture")
    result = check(repo, "--commits", f"{base}..HEAD")
    assert result.returncode == 0, result.stderr
