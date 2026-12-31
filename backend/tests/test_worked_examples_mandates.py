"""Plays the worked examples of the mandate register against the pinned RegelHet."""

from typing import Any

import pytest
from pytest_bdd import given, parsers, scenarios, then, when
from regelhet_client import (
    AMOUNT,
    CLAIM,
    FEATURES,
    FUNCTION_HELD,
    MANDATE,
    MOZA,
    Fields,
    Records,
    RegelHet,
    accepted,
    cents,
    without,
)

from grip.regelhet.client import unknown_fields

scenarios(str(FEATURES / "mandaten.feature"))

A_MANDATE, HELD, END, WITHDRAWAL = "1#MANDAAT", "2#FUNCTIEVERVULLING", "3#BEEINDIGING", "4#INTREKKING"
A_CLAIM = MOZA | CLAIM | {"claim": "C-1", "soort": "opdracht"}


@pytest.fixture
def before() -> list[dict[str, Any]]:
    """The answers about the budget before a mandate was recorded."""
    return []


@pytest.fixture
def register() -> dict[str, Any]:
    return {}


@given(parsers.parse('de intrekking van het einde van "{identifier}"'))
def end_withdrawn(mandates: Records, identifier: str) -> None:
    mandates.record("intrekking", WITHDRAWAL, {}, f"einde {identifier}")


@given(parsers.parse("MOZa heeft het budget van {year:d} opgevraagd"))
def asked_before(regelhet: RegelHet, before: list[dict[str, Any]], year: int) -> None:
    regelhet.ask(year)
    before.append(regelhet.answer)


@when("MOZa het mandaatregister opvraagt")
def ask_register(regelhet: RegelHet, register: dict[str, Any]) -> None:
    body = {"artikel": "budget#16", "velden": {}}
    answer = accepted(regelhet.call("POST", "/api/formulier/systeem", regelhet.reader, body)).json()
    register |= answer["systeem"]["mandaatregister"]
    assert list(unknown_fields(register)) == []


@when(parsers.re(rf"MOZa een mandaat vastlegt met een maximum van (?P<amount>{AMOUNT}) euro"))
def record_maximum(regelhet: RegelHet, mandates: Records, amount: str) -> None:
    fact, fields, about = mandates.in_full(A_MANDATE, MANDATE | {"maximum": cents(amount)}, None)
    regelhet.response = regelhet.try_record(fact, fields, about)


@when(parsers.parse('MOZa een mandaat "{identifier}" vastlegt zonder het maximum te noemen'))
def record_without_maximum(regelhet: RegelHet, mandates: Records, identifier: str) -> None:
    fact, fields, about = mandates.in_full(A_MANDATE, MANDATE | {"mandaat": identifier}, None)
    regelhet.response = regelhet.try_record(fact, without(fields, "maximum"), about)


@when(parsers.parse("MOZa een mandaat vastlegt met deze fout: {fault}"))
def record_faulty_mandate(regelhet: RegelHet, mandates: Records, fault: str) -> None:
    mandates.record("M-1", A_MANDATE, MANDATE | {"mandaat": "M-1"})
    mandates.record("M-2", A_MANDATE, MANDATE | {"mandaat": "M-2"})
    mandates.change("M-2", WITHDRAWAL, {})
    faults: dict[str, Fields] = {
        "een lege vastlegger": {"vastgelegd_door": ""},
        "een leeg namens wie": {"namens": ""},
        "een leeg kenmerk": {"mandaat": ""},
        "zonder kenmerk": {"mandaat": None},
        "een kenmerk dat al is gebruikt": {"mandaat": "M-1"},
        "een kenmerk dat is ingetrokken": {"mandaat": "M-2"},
        "een lege functie": {"functie": ""},
        "zonder functie": {"functie": None},
        "een lege organisatie": {"organisatie": ""},
        "zonder zelf beslissen": {"zelf_beslissen": None},
        "zonder eerste dag": {"vanaf": None},
        "een eerste dag voor 2000": {"vanaf": "1999-12-31"},
        "een eerste dag na 2100": {"vanaf": "2101-01-01"},
        "een naam erbij": {"naam": "Voorbeeld"},
    }
    try_faulty(regelhet, mandates, A_MANDATE, MANDATE, fault, faults)


@when(parsers.parse("MOZa een functievervulling vastlegt met deze fout: {fault}"))
def record_faulty_function(regelhet: RegelHet, mandates: Records, fault: str) -> None:
    mandates.record("M-1", A_MANDATE, MANDATE | {"mandaat": "M-1"})
    mandates.record("V-1", HELD, FUNCTION_HELD | {"functievervulling": "V-1"})
    mandates.record("V-2", HELD, FUNCTION_HELD | {"functievervulling": "V-2"})
    mandates.change("V-2", WITHDRAWAL, {})
    faults: dict[str, Fields] = {
        "een lege bron": {"bron": ""},
        "een leeg kenmerk": {"functievervulling": ""},
        "een kenmerk dat al is gebruikt": {"functievervulling": "V-1"},
        "een kenmerk dat is ingetrokken": {"functievervulling": "V-2"},
        "een lege functie": {"functie": ""},
        "een lege persoon": {"persoon": ""},
        "zonder persoon": {"persoon": None},
        "een eerste dag voor 2000": {"vanaf": "1999-12-31"},
        "een eerste dag na 2100": {"vanaf": "2101-01-01"},
    }
    try_faulty(regelhet, mandates, HELD, FUNCTION_HELD, fault, faults)


@when(parsers.parse("MOZa een einde vastlegt met deze fout: {fault}"))
def record_faulty_end(regelhet: RegelHet, mandates: Records, fault: str) -> None:
    last_day: Fields = {"laatste_dag": "2027-12-31"}
    mandates.record("goed", A_MANDATE, MANDATE | {"mandaat": "M-1"})
    mandates.record("mandaat dat al eindigt", A_MANDATE, MANDATE | {"mandaat": "M-2"})
    mandates.record("ander einde", END, last_day, "mandaat dat al eindigt")
    mandates.record("functievervulling die al eindigt", HELD, FUNCTION_HELD | {"functievervulling": "V-1"})
    mandates.record("einde van V-1", END, last_day, "functievervulling die al eindigt")
    mandates.record("ingetrokken mandaat", A_MANDATE, MANDATE | {"mandaat": "M-3"})
    mandates.change("ingetrokken mandaat", WITHDRAWAL, {})
    mandates.record("ingetrokken functievervulling", HELD, FUNCTION_HELD | {"functievervulling": "V-2"})
    mandates.change("ingetrokken functievervulling", WITHDRAWAL, {})
    mandates.facts["claim"] = regelhet.record("claim_op_budget#1#CLAIM", A_CLAIM)
    faults: dict[str, Fields] = {
        "een lege rol van de vastlegger": {"rol": ""},
        "zonder laatste dag": {"laatste_dag": None},
        "een laatste dag voor de eerste": {"laatste_dag": "2026-12-31"},
        "een laatste dag na 2100": {"laatste_dag": "2101-01-01"},
        "een maximum erbij": {"maximum": 1},
        "zonder verwijzing": {},
    }
    about = None if fault == "zonder verwijzing" else about_of(fault, "goed")
    try_faulty(regelhet, mandates, END, last_day, fault, faults, about, "goed")


@when(parsers.parse("MOZa een intrekking in het register vastlegt met deze fout: {fault}"))
def record_faulty_withdrawal(regelhet: RegelHet, mandates: Records, fault: str) -> None:
    mandates.record("goed", A_MANDATE, MANDATE | {"mandaat": "M-1"})
    mandates.record("M-2", A_MANDATE, MANDATE | {"mandaat": "M-2"})
    mandates.record("intrekking", WITHDRAWAL, {}, "M-2")
    mandates.facts["claim"] = regelhet.record("claim_op_budget#1#CLAIM", A_CLAIM)
    about = None if fault == "zonder verwijzing" else about_of(fault, "goed")
    faults: dict[str, Fields] = {"een lege bron": {"bron": ""}, "zonder verwijzing": {}}
    try_faulty(regelhet, mandates, WITHDRAWAL, {}, fault, faults, about, "goed")


def about_of(fault: str, right: str) -> str:
    """The fact that the fault names, in "een verwijzing naar een ingetrokken mandaat"."""
    prefix = "een verwijzing naar een "
    return fault.removeprefix(prefix) if fault.startswith(prefix) else right


def try_faulty(
    regelhet: RegelHet,
    mandates: Records,
    fact: str,
    right: Fields,
    fault: str,
    faults: dict[str, Fields],
    about: str | None = None,
    right_about: str | None = None,
) -> None:
    regelhet.correct = mandates.in_full(fact, right, right_about)
    if fault == "een verwijzing naar een ander mandaat":
        about = "M-1"
    kind, fields, reference = mandates.in_full(fact, right | faults.get(fault, {}), about)
    if fault == "zonder bron":
        fields = without(fields, "bron")
    # An example whose fault nothing here knows would record the right fact.
    assert (fields, reference) != (regelhet.correct[1], regelhet.correct[2])
    regelhet.response = regelhet.try_record(kind, fields, reference)


@then("aanvaardt RegelHet")
def recorded(regelhet: RegelHet) -> None:
    assert regelhet.response is not None
    assert "__unknown" not in accepted(regelhet.response).text


@then(parsers.re(r"staan er (?P<number>\d+) (?P<table>mandaten|functievervullingen) in het register"))
def number_of_rows(register: dict[str, Any], number: str, table: str) -> None:
    assert len(register[table]) == int(number)


TABLES = {"het mandaat": ("mandaten", "mandaat"), "de functievervulling": ("functievervullingen", "functievervulling")}


def row(register: dict[str, Any], what: str, identifier: str) -> dict[str, Any]:
    table, name = TABLES[what]
    [found] = [row for row in register[table] if row[name] == identifier]
    return dict(found)


def mandate(register: dict[str, Any], identifier: str) -> dict[str, Any]:
    return row(register, "het mandaat", identifier)


@then(parsers.re(r'geldt (?P<what>het mandaat|de functievervulling) "(?P<identifier>[^"]+)"(?P<how> niet| wel)?'))
def holds(register: dict[str, Any], what: str, identifier: str, how: str | None) -> None:
    assert row(register, what, identifier)["geldt"] is (how != " niet")


@then(
    parsers.re(
        r'is de laatste dag van (?P<what>het mandaat|de functievervulling) "(?P<identifier>[^"]+)" (?P<day>[\d-]+)'
    )
)
def last_day_is(register: dict[str, Any], what: str, identifier: str, day: str) -> None:
    assert row(register, what, identifier)["laatste_dag"] == day


@then(parsers.parse('heeft het mandaat "{identifier}" geen laatste dag'))
def no_last_day(register: dict[str, Any], identifier: str) -> None:
    assert mandate(register, identifier)["laatste_dag"] is None


@then(parsers.re(rf'heeft het mandaat "(?P<identifier>[^"]+)" een maximum van (?P<amount>{AMOUNT}) euro'))
def maximum_is(register: dict[str, Any], identifier: str, amount: str) -> None:
    assert mandate(register, identifier)["maximum"] == cents(amount)


@then(parsers.parse('heeft het mandaat "{identifier}" geen maximum'))
def no_maximum(register: dict[str, Any], identifier: str) -> None:
    assert mandate(register, identifier)["maximum"] is None


@then(parsers.re(r'is met het mandaat "(?P<identifier>[^"]+)" (?P<how>wel|niet) over een eigen aanvraag te beslissen'))
def decides_on_own(register: dict[str, Any], identifier: str, how: str) -> None:
    assert mandate(register, identifier)["zelf_beslissen"] is (how == "wel")


@then(parsers.parse('hoort het mandaat "{identifier}" bij de functie "{function}" en de organisatie "{organisation}"'))
def belongs_to(register: dict[str, Any], identifier: str, function: str, organisation: str) -> None:
    found = mandate(register, identifier)
    assert (found["functie"], found["organisatie"]) == (function, organisation)


@then(parsers.parse('vervult "{person}" volgens "{identifier}" de functie "{function}"'))
def holds_function(register: dict[str, Any], person: str, identifier: str, function: str) -> None:
    found = row(register, "de functievervulling", identifier)
    assert (found["persoon"], found["functie"]) == (person, function)


@then("is er niets veranderd aan het budget")
def budget_is_the_same(regelhet: RegelHet, before: list[dict[str, Any]]) -> None:
    assert before == [regelhet.answer]
