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
