"""Refuse files that may hold real data.

Deny by default: a file enters the repository only if its path is a known kind
of source file, or if its exact content is listed in scripts/data-files.sha256.
See docs/development.md for what this check cannot see.
"""

import argparse
import csv
import hashlib
import os
import re
import subprocess
import sys
import unicodedata
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

ALLOWLIST = Path("scripts/data-files.sha256")
PRIVATE_TERMS = Path(os.environ.get("GRIP_PRIVATE_TERMS", "~/.config/grip/private-terms.txt"))
MAX_ROWS = 7

# Formats that can carry data (json, yml, toml, html) are listed by path, not by extension.
SOURCE_PATHS = re.compile(
    r"""
    (?:.+/)?[^/]+\.(?:py|ts|vue|js|md)
  | (?:.+/)?(?:Containerfile|\.gitignore)
  | scripts/install_pre_push\.sh | regelhet/start\.sh
  | containers/regelhet-supervisor\.sh
  | LICENSE | justfile | compose\.yml | publiccode\.yml | ruff\.toml | \.nvmrc
  | \.pre-commit-config\.yaml
  | \.github/(?:[^/]+/)*[^/]+\.yml | \.claude/settings\.json
  | backend/(?:pyproject\.toml|uv\.lock|\.python-version)
  | frontend/(?:package|package-lock|tsconfig|\.nldd-lint)\.json
  | frontend/(?:index\.html|\.npmrc)
  | scripts/data-files\.sha256
  | containers/preview/(?:compose\.yml|Caddyfile)
  | regelhet/(?:versie\.env|(?:bron|instantie|ui_spec)\.yaml)
  | regelhet/casussen/[a-z_]+\.yaml | regelhet/cells/[a-z_]+/cel\.yaml
  | regelhet/cells/[a-z_]+/reductions/[a-z_]+/\d{4}-\d{2}-\d{2}\.yaml
  | regelhet/rekenvoorbeelden/[a-z_]+\.feature
  | regelhet/regulation/nl/uitvoeringsbeleid/[a-z_]+/\d{4}-\d{2}-\d{2}\.yaml
    """,
    re.VERBOSE,
)
MAX_ADDRESSES = 7
# An amount: with a currency sign, grouped in thousands, or three digits or more.
NUMBER = re.compile(
    r"""["'*_\s(+-]*(?:€|EUR)?\s*-?(?:\d{1,3}(?:[.,\s]\d{3})+|\d{3,}|\d+(?=\s*(?:€|EUR|,-)))(?:[.,](?:\d{1,2}|-))?\s*(?:€|EUR)?["'*_\s)]*"""
)
CURRENCY = re.compile(r"""["'*_\s(+-]*(?:€|EUR)\s*-?\d[\d.,\s]*-?["'*_\s)]*""")
ADDRESS = re.compile(r"[\w.+-]+@(?!example\.|users\.noreply\.)[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}", re.IGNORECASE)
THOUSANDS = re.compile(r"(?<=\d)[.,\s_](?=\d{3}(?!\d))")
DECIMAL_COMMA = re.compile(r"(?<=\d),(?=\d{1,2}(?!\d))")


@dataclass(frozen=True)
class Entry:
    mode: str
    blob: str
    path: str


def git(*args: str, stdin: bytes | None = None) -> bytes:
    return subprocess.run(["git", *args], input=stdin, stdout=subprocess.PIPE, check=True).stdout


def index_entries() -> list[Entry]:
    entries = []
    for item in filter(None, git("ls-files", "-s", "-z").decode().split("\0")):
        meta, path = item.split("\t", 1)
        mode, blob, _stage = meta.split()
        entries.append(Entry(mode, blob, path))
    return entries


def commit_entries(commit: str) -> list[Entry]:
    """Every version of every file that this commit adds or changes."""
    raw = git("diff-tree", "-r", "-z", "-m", "--root", "--no-commit-id", "--no-renames", "--diff-filter=d", commit)
    fields = raw.decode().split("\0")
    entries = set()
    for meta, path in zip(fields[::2], fields[1::2], strict=False):
        _old_mode, mode, _old_blob, blob, _status = meta.split()
        entries.add(Entry(mode, blob, path))
    return sorted(entries, key=lambda entry: (entry.path, entry.blob))


def pushed_tips(lines: str) -> list[str]:
    """The local object of every pushed ref. A deletion has an object of zeros only."""
    tips = [line.split()[1] for line in lines.splitlines() if line.strip()]
    return [tip for tip in tips if set(tip) != {"0"}]


def read_blobs(blobs: Iterable[str]) -> dict[str, bytes]:
    wanted = sorted(set(blobs))
    output = git("cat-file", "--batch", stdin="".join(f"{blob}\n" for blob in wanted).encode())
    contents = {}
    position = 0
    for blob in wanted:
        header_end = output.index(b"\n", position)
        size = int(output[position:header_end].split()[2])
        contents[blob] = output[header_end + 1 : header_end + 1 + size]
        position = header_end + size + 2
    return contents


def allowed_digests(text: str) -> set[tuple[str, str]]:
    lines = [line for line in text.splitlines() if line and not line.startswith("#")]
    return {(path, digest) for digest, path in (line.split("  ", 1) for line in lines)}


def normalise(text: str) -> str:
    text = " ".join(unicodedata.normalize("NFC", text).split())
    return DECIMAL_COMMA.sub(".", THOUSANDS.sub("", text)).casefold()


def private_terms() -> list[str]:
    path = PRIVATE_TERMS.expanduser()
    if not path.exists():
        return []
    lines = [line.strip() for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    if any(len(line) < 3 for line in lines):
        print("Warning: private terms of one or two characters are not used.", file=sys.stderr)
    return [normalise(line) for line in lines if len(line) >= 3]


def contains_term(text: str, terms: list[str]) -> bool:
    normalised = normalise(text)
    return any(term in normalised for term in terms)


def cells(line: str) -> Iterator[list[str]]:
    """The ways this line can be read as a row of a table."""
    stripped = line.strip().strip("|")
    for delimiter in ("\t", ";", "|"):
        if delimiter in stripped:
            yield stripped.split(delimiter)
    yield re.split(r"\s{2,}", stripped)
    # A comma also separates arguments in code, so it needs three cells.
    try:
        row = next(csv.reader([stripped], skipinitialspace=True), [])
    except csv.Error:
        return
    if len(row) >= 3:
        yield row


def looks_like_data_row(line: str) -> bool:
    return any(
        len(row) >= 2 and any(NUMBER.fullmatch(cell) or CURRENCY.fullmatch(cell) for cell in row) for row in cells(line)
    )


def problems(path: str, content: bytes, mode: str, allowed: set[tuple[str, str]], terms: list[str]) -> Iterator[str]:
    if mode in {"120000", "160000"}:
        yield "symbolic links and submodules are not allowed"
        return
    try:
        text = content.decode()
    except UnicodeDecodeError:
        text = None
    # The message never repeats the term: output ends up in logs.
    if contains_term(path, terms) or (text is not None and contains_term(text, terms)):
        yield "contains a term from your private list"
    if (path, hashlib.sha256(content).hexdigest()) in allowed:
        return
    if not SOURCE_PATHS.fullmatch(path):
        yield "this kind of file is not allowed here"
    elif text is None or "\0" in text or text.startswith(("%PDF", "PK\x03", "{\\rtf")):
        yield "the content is not text"
    elif not path.endswith(("uv.lock", "package-lock.json")):
        rows = sum(map(looks_like_data_row, text.splitlines()))
        if rows > MAX_ROWS:
            yield f"{rows} lines look like rows of a table with amounts"
        addresses = len({address.casefold() for address in ADDRESS.findall(text)})
        if addresses > MAX_ADDRESSES:
            yield f"{addresses} email addresses, which looks like a list of people"


def check(entries: list[Entry], revision: str, terms: list[str]) -> list[str]:
    """The problems of these files, judged by the allowed list of that revision (empty for the index)."""
    contents = read_blobs(entry.blob for entry in entries if entry.mode != "160000")
    allowlist = subprocess.run(["git", "show", f"{revision}:{ALLOWLIST}"], capture_output=True, check=False)
    allowed = allowed_digests(allowlist.stdout.decode())
    return [
        f"  {'<a path with a private term>' if contains_term(entry.path, terms) else entry.path}: {problem}"
        for entry in entries
        for problem in problems(entry.path, contents.get(entry.blob, b""), entry.mode, allowed, terms)
    ]


def check_commits(revisions: list[str], terms: list[str]) -> list[str]:
    refused: list[str] = []
    for commit in git("rev-list", *revisions).decode().split():
        if contains_term(git("log", "-1", "--format=%B", commit).decode(errors="replace"), terms):
            refused.append(f"  commit {commit[:12]}: its message contains a term from your private list")
        refused += check(commit_entries(commit), commit, terms)
    return refused


def check_push(lines: str, remote: str | None, terms: list[str]) -> list[str]:
    refused = []
    commits = []
    for tip in pushed_tips(lines):
        kind = git("cat-file", "-t", tip).decode().strip()
        while kind == "tag":
            tag = git("cat-file", "tag", tip).decode(errors="replace")
            if contains_term(tag, terms):
                refused.append("  a tag: its message contains a term from your private list")
            tip = tag.split()[1]
            kind = git("cat-file", "-t", tip).decode().strip()
        if kind == "commit":
            commits.append(tip)
        else:
            refused.append(f"  a tag of a {kind}: only commits can be checked")
    if commits:
        # Only what this remote has counts as published: another remote may be private.
        published = f"--remotes={remote}" if remote else "--remotes"
        refused += check_commits([*commits, "--not", published], terms)
    return refused


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--pre-push", metavar="REMOTE", help="check the refs that git passes to a pre-push hook of this remote"
    )
    group.add_argument("--commits", metavar="RANGE", help="check every commit in a range such as BASE..HEAD")
    group.add_argument("--message", type=Path, metavar="FILE", help="check a commit message for private terms")
    options = parser.parse_args()

    terms = private_terms()
    if options.message:
        if contains_term(options.message.read_text(errors="replace"), terms):
            print("Refused: the commit message contains a term from your private list.", file=sys.stderr)
            return 1
        return 0

    if options.pre_push is not None:
        refused = check_push(sys.stdin.read(), options.pre_push, terms)
    elif options.commits:
        refused = check_commits([options.commits], terms)
    else:
        refused = check(index_entries(), "", terms)
    if refused:
        print("Refused, because real data must never enter this repository:", *refused, sep="\n", file=sys.stderr)
        print("Do not work around this. Read docs/development.md, section Real data.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
