"""The server stores and recalculates no amount (GDR 0009 and 0012). That it stores none is in test_tables.py.

Whether a number is an amount cannot be seen in the code, so every sum counts, and what is not about an amount
is listed here. This is a tripwire: it finds the usual ways to calculate or round, and not every way there is.
"""

import ast
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

import grip

SOURCE = Path(grip.__file__).parent
SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
# These put amounts into Grip, so they may not calculate either.
RECORDING_SCRIPTS = ("example_data.py", "grip_client.py", "load_budget.py")
NOT_ABOUT_AN_AMOUNT = {
    ("db/__init__.py", 'config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))'),
    # The length of a typed text, and how fast it is typed.
    ("drafts/__init__.py", 'before = " ".join(typed[:place].split())[-30:]'),
    (
        "drafts/__init__.py",
        "if not known.issuperset(map(str, fixed)) and (asked[0] != change or time.monotonic() - asked[1] > ASK_AGAIN):",
    ),
    ("drafts/document.py", "HIGHEST_NUMBER = 2**53 - 1"),
    ("drafts/document.py", "LARGEST_DOCUMENT = 1024 * 1024"),
    ("drafts/document.py", "MEMORY = 160 * 1024 * 1024"),
    ("drafts/document.py", "clock += part.length"),
    ("drafts/document.py", 'content += b"".join(write_var_uint(number) for number in numbers)'),
    ("drafts/document.py", 'content = write_var_uint(len(typed)) + b"".join(typed) + write_var_uint(len(gaps))'),
    ("drafts/document.py", "count += len(joined)"),
    ("drafts/document.py", "found |= (byte & 0x7F) << shift"),
    ("drafts/document.py", "if joined and part.follows(joined[-1][0], (tab, clock)):"),
    ("drafts/document.py", "if joined and start <= joined[-1][1]:"),
    ("drafts/document.py", "if letters > LONGEST_TEXT or max(count, sum(map(len, gaps.values()))) > MOST_PARTS:"),
    ("drafts/document.py", "if start + length > MOST_OF_ONE_TAB:"),
    ("drafts/document.py", "if time.process_time() - start > LONGEST_WORK:"),
    ("drafts/document.py", "joined[-1] = (joined[-1][0], max(end, joined[-1][1]))"),
    ("drafts/document.py", "joined[-1][0].length += part.length"),
    ("drafts/document.py", "joined[-1][1].append(part.letters)"),
    ("drafts/document.py", 'length = len(text.encode("utf-16-le")) // 2'),
    ("drafts/document.py", "letters += sum(len(content.decode()) for _, content in contents)"),
    (
        "drafts/document.py",
        "numbers = (tab, len(places), *(number for start, end in places for number in (start, end - start)))",
    ),
    ("drafts/document.py", "removed[tab].append((start, start + length))"),
    ("drafts/document.py", "return Update(starts, {tab: places[-1][1] for tab, places in gaps.items()}, content)"),
    ("drafts/document.py", "return [field() for _ in range(int(field()))]"),
    (
        "drafts/document.py",
        "return bytes([self.info]) + where + (_string(letters) if letters else write_var_uint(self.length))",
    ),
    ("drafts/document.py", "return bytes([self.info]) + write_var_uint(self.length)"),
    ("drafts/document.py", "return same_kind and self.left == (end[0], end[1] - 1) and self.right == previous.right"),
    ("drafts/document.py", "return self.data[self.place - 1]"),
    ("drafts/document.py", "return self.data[self.place - length : self.place]"),
    ("drafts/document.py", "return self.number(len(self.data) - self.place)"),
    ("drafts/document.py", "return write_var_uint(len(letters)) + letters"),
    ("drafts/document.py", "self.place += 1"),
    ("drafts/document.py", "self.place += length"),
    (
        "drafts/document.py",
        'stream.write(b"".join(len(field).to_bytes(4) + field for field in (b"%d" % len(fields), *fields)))',
    ),
    ("drafts/document.py", 'typed.append(numbers + b"".join(part.written(content) for part, content in contents))'),
    ("drafts/document.py", 'where = b"".join(places) or b"\\x01" + _string(NAME.encode())'),
    ("drafts/rooms.py", "LARGEST_MESSAGE = LARGEST_DOCUMENT + 100"),
    ("drafts/rooms.py", "WAITING_SIZE = 4 * LARGEST_DOCUMENT"),
    ("drafts/rooms.py", "_answer(asked, [error] * len(asked), NOTHING)"),
    ("drafts/rooms.py", "asked, self._asked = asked[:done], asked[done:] + self._asked"),
    ("drafts/rooms.py", "await asyncio.sleep(self._free - now)"),
    ("drafts/rooms.py", "if results and time.monotonic() - start > TURN:"),
    ("drafts/rooms.py", "return create_awareness_message(tab + said)"),
    ("drafts/rooms.py", "self._free = max(self._free, now - AT_FIRST / RATE) + (1 + size / SIZE) / RATE"),
    ("drafts/rooms.py", "self._waiting += len(message)"),
    ("drafts/rooms.py", "self._waiting -= len(message)"),
    ("drafts/routes.py", "return bytes([YMessageType.SYNC, step]) + write_message(content)"),
    (
        "drafts/workers.py",
        'if stopping or -code in (signal.SIGALRM, signal.SIGKILL, signal.SIGTERM) or work != "merge":',
    ),
    ("drafts/workers.py", "if used and not stopping and -code not in (signal.SIGPROF, signal.SIGALRM):"),
    ("problems.py", "await socket.close(4000 + error.status_code, str(error.detail))"),
    ("live.py", "check = clock.time() + CHECK"),
    ("live.py", "await asyncio.sleep(min(wait, LOOK))"),
    ("live.py", "def take_turn(self, stream: object, now: float) -> None:"),
    ("live.py", "def wait(self, stream: object, now: float) -> float:"),
    ("live.py", "return max(0, self._free - now) + APART * self._waiting.index(stream)"),
    ("live.py", "self._free = now + APART"),
    ("regelhet/client.py", "if shown > day + timedelta(days=1):"),
    ("roles.py", "moment = max(moment, previous.granted_from)"),
    ("sessions.py", "expires = func.now() + LIFETIME"),
    ("sessions.py", "max_age=int(lifetime.total_seconds()),"),
}

SUMS = (
    *(ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow, ast.MatMult, ast.USub),
    *(ast.LShift, ast.RShift),
)
# In lower case, because SQLAlchemy takes func.SUM as well.
FUNCTIONS = {
    *("abs", "accumulate", "avg", "ceil", "divmod", "floor", "fsum", "max", "min", "pow", "prod", "reduce", "sum"),
    *("total", "trunc"),
    # These round, or cut off the cents.
    *("decimal", "float", "format", "format_map", "fraction", "round"),
}
SQL_FUNCTION = re.compile(r"\b(abs|avg|ceil|floor|round|sum|total|trunc)\s*\(", re.IGNORECASE)
SQL_SUM = re.compile(r"[\w)\"]\s*[-+*/%]\s*[\w(\"]")
MODULES = {"decimal", "fractions", "math", "numpy", "operator", "pandas", "statistics"}


def sums(code: str) -> Iterator[str]:
    """The lines with a sum in them."""
    lines = code.splitlines()
    for node in ast.walk(ast.parse(code)):
        if not isinstance(node, ast.expr | ast.stmt):
            continue
        match node:
            case ast.BinOp(op=op) | ast.AugAssign(op=op) | ast.UnaryOp(op=op):
                found = isinstance(op, SUMS)
            case ast.FormattedValue(format_spec=ast.expr()):
                found = True
            # Only a call: as a type, int is everywhere.
            case ast.Call(func=ast.Name(id="int")) | ast.Call(func=ast.Name(id="map"), args=[ast.Name(id="int"), *_]):
                found = True
            case ast.Call(func=ast.Name(id="text") | ast.Attribute(attr="text"), args=arguments):
                parts = [part for argument in arguments for part in ast.walk(argument)]
                found = any(isinstance(part, ast.Constant) and SQL_SUM.search(str(part.value)) for part in parts)
            case ast.Name(id=name) | ast.Attribute(attr=name):
                found = name.lower() in FUNCTIONS
            case ast.Import(names=names):
                found = any(alias.name.split(".")[0] in MODULES for alias in names)
            case ast.ImportFrom(module=module, names=names):
                found = str(module).split(".")[0] in MODULES or any(alias.name.lower() in FUNCTIONS for alias in names)
            case ast.Constant(value=str(text)):
                found = SQL_FUNCTION.search(text) is not None
            case _:
                found = False
        if found:
            yield lines[node.lineno - 1].strip()


def test_the_server_calculates_nothing() -> None:
    found = {
        (path.relative_to(SOURCE).as_posix(), line) for path in SOURCE.rglob("*.py") for line in sums(path.read_text())
    }
    assert found == NOT_ABOUT_AN_AMOUNT


def test_the_scripts_that_record_calculate_nothing() -> None:
    found = {(name, line) for name in RECORDING_SCRIPTS for line in sums((SCRIPTS / name).read_text())}
    # It reads a year, and writes euros as cents by putting two digits behind them. The example data counts years.
    assert found == {
        ("example_data.py", "previous, year, following, third = range(start - 1, start + 3)"),
        ("load_budget.py", "return int(written)"),
        ("load_budget.py", """return int(f"{found['euros']}{found['cents'] or '00'}")"""),
    }


@pytest.mark.parametrize(
    "code",
    [
        "answer['budget'] - answer['geclaimd']",
        "total += row['bedrag']",
        "-answer['beschikbaar']",
        "bedrag / 100",
        "sum(row['bedrag'] for row in rows)",
        "list(map(sum, tables))",
        "max(0, tekort)",
        "select(func.sum(Row.bedrag))",
        "text('SELECT SUM (bedrag) FROM feit')",
        "from functools import reduce",
        "import math",
        "from decimal import Decimal",
        "bedrag.__class__(1) * 2",
        "int(bedrag)",
        "list(map(int, bedragen))",
        "bedrag >> 1",
        "f'{bedrag:.0f}'",
        "f'{bedrag:{precision}}'",
        "'{:,.2f}'.format(bedrag)",
        "format(bedrag, '.2f')",
        "'%d' % bedrag",
        "select(func.SUM(Row.bedrag))",
        "select(func.total(Row.bedrag))",
        "text('SELECT a.bedrag + b.bedrag FROM a, b')",
        "sqlalchemy.text('SELECT bedrag*2 FROM a')",
        "text(f'SELECT bedrag / 100 FROM {table}')",
    ],
)
def test_a_sum_is_found(code: str) -> None:
    assert list(sums(code)) != []


@pytest.mark.parametrize(
    "code",
    [
        "answer['budget']",
        "{**fields, 'bedrag': bedrag}",
        "left | right",
        "bedrag > 0",
        "f'{bedrag} cent'",
        "bedrag: int | None = None",
        "text('SELECT count(*) FROM persoon')",
    ],
)
def test_passing_an_amount_on_is_no_sum(code: str) -> None:
    assert list(sums(code)) == []
