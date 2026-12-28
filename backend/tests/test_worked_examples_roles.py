"""Plays the worked examples of the roles against the pinned RegelHet."""

import uuid
from typing import Any

import pytest
from pytest_bdd import given, parsers, scenarios, then, when
from regelhet_client import FEATURES, ROLE, Fields, RegelHet

scenarios(str(FEATURES / "rollen.feature"))

FACT = "roltoekenning#1#ROLTOEKENNING"


def roles(regelhet: RegelHet, person: str | None = None) -> list[dict[str, Any]]:
    facts = [gram["fields"] for gram in regelhet.chronicle() if gram["basis"] == "roltoekenning#1"]
    return [fields for fields in facts if person in (None, fields["persoon"])]


@pytest.fixture
def before() -> list[dict[str, Any]]:
    """The answers about the budget before a role was given."""
    return []


@given(parsers.parse('"{giver}" geeft "{person}" de rol "{role}" namens "{organisation}"'))
def role_given(regelhet: RegelHet, giver: str, person: str, role: str, organisation: str) -> None:
    given_now = {"persoon": person, "toegekende_rol": role, "organisatie": organisation}
    origin = {"roltoekenning": str(uuid.uuid4()), "toegekend_door": giver, "vastgelegd_door": giver}
    regelhet.record(FACT, ROLE | given_now | origin)


@given(
    parsers.parse('Grip legt vast dat "{giver}" op {day} "{person}" de rol "{role}" gaf namens "{organisation}"'),
)
def role_recorded_later(regelhet: RegelHet, giver: str, day: str, person: str, role: str, organisation: str) -> None:
    given_then = {"persoon": person, "toegekende_rol": role, "organisatie": organisation, "toegekend_door": giver}
    regelhet.record(FACT, ROLE | given_then | {"dag_van_toekenning": day, "vastgelegd_door": "grip", "rol": "grip"})


@given("dezelfde wijziging wordt nog eens verstuurd")
def sent_again(regelhet: RegelHet) -> None:
    assert regelhet.recorded is not None
    assert regelhet.send_last().json() == regelhet.recorded.json()


@given(parsers.parse("MOZa heeft het budget van {year:d} opgevraagd"))
def asked_before(regelhet: RegelHet, before: list[dict[str, Any]], year: int) -> None:
    regelhet.ask(year)
    before.append(regelhet.answer)


@when(parsers.parse("Grip een rol vastlegt met deze fout: {fault}"))
def record_fault(regelhet: RegelHet, fault: str) -> None:
    other = regelhet.record(FACT, ROLE | {"roltoekenning": "RT-1"})
    faults: dict[str, Fields] = {
        "een lege vastlegger": {"vastgelegd_door": ""},
        "zonder vastlegger": {"vastgelegd_door": None},
        "een lege rol van de vastlegger": {"rol": ""},
        "een leeg namens wie": {"namens": ""},
        "een leeg kenmerk": {"roltoekenning": ""},
        "zonder kenmerk": {"roltoekenning": None},
        "een lege persoon": {"persoon": ""},
        "zonder persoon": {"persoon": None},
        "een lege organisatie": {"organisatie": ""},
        "zonder organisatie": {"organisatie": None},
        "een lege rol": {"toegekende_rol": ""},
        "zonder rol": {"toegekende_rol": None},
        "een rol die niet bestaat": {"toegekende_rol": "directeur"},
        "een rol met een hoofdletter": {"toegekende_rol": "Team"},
        "zonder dag waarop zij is toegekend": {"dag_van_toekenning": None},
        "een leeg toegekend door": {"toegekend_door": ""},
        "zonder toegekend door": {"toegekend_door": None},
        "een naam erbij": {"naam": "Voorbeeld"},
        "een verwijzing naar een andere rol": {},
    }
    regelhet.correct = (FACT, ROLE, None)
    about = other if fault == "een verwijzing naar een andere rol" else None
    regelhet.response = regelhet.try_record(FACT, ROLE | faults[fault], about)


@then(
    parsers.parse('is de laatste rol van "{person}" "{role}" namens "{organisation}", gegeven door "{giver}" op {day}')
)
def last_role(regelhet: RegelHet, person: str, role: str, organisation: str, giver: str, day: str) -> None:
    last = roles(regelhet, person)[-1]
    found = [last[name] for name in ("toegekende_rol", "organisatie", "toegekend_door", "dag_van_toekenning")]
    assert found == [role, organisation, giver, day]


@then(parsers.parse('had "{person}" eerder de rol "{role}"'))
def earlier_role(regelhet: RegelHet, person: str, role: str) -> None:
    assert roles(regelhet, person)[-2]["toegekende_rol"] == role


@then(parsers.parse("staat er {number:d} rol in de administratie"))
def number_of_roles(regelhet: RegelHet, number: int) -> None:
    assert len(roles(regelhet)) == number


@then("is er niets veranderd aan het budget")
def budget_is_the_same(regelhet: RegelHet, before: list[dict[str, Any]]) -> None:
    assert before == [regelhet.answer]
