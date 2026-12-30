"""Plays the worked examples of the roles against the pinned RegelHet."""

import uuid
from typing import Any

import pytest
from pytest_bdd import given, parsers, scenarios, then, when
from regelhet_client import CLAIM, FEATURES, MOZA, ROLE, ROLE_END, Fields, RegelHet

scenarios(str(FEATURES / "rollen.feature"))

FACT, END = "roltoekenning#1#ROLTOEKENNING", "roltoekenning#2#ROLBEEINDIGING"


def roles(regelhet: RegelHet, person: str | None = None) -> list[dict[str, Any]]:
    facts = [gram["fields"] for gram in regelhet.chronicle() if gram["basis"] == "roltoekenning#1"]
    return [fields for fields in facts if person in (None, fields["persoon"])]


def ends(regelhet: RegelHet) -> dict[str, dict[str, Any]]:
    """The end of a role, by the identifier of the fact that it was given."""
    return {gram["refers_to"]: gram["fields"] for gram in regelhet.chronicle() if gram["basis"] == "roltoekenning#2"}


def given_as(regelhet: RegelHet, person: str, role: str) -> str:
    """The identifier of the last fact that gave this person this role."""
    return [
        str(gram["id"])
        for gram in regelhet.chronicle()
        if (gram["fields"].get("persoon"), gram["fields"].get("toegekende_rol")) == (person, role)
    ][-1]


@pytest.fixture
def before() -> list[dict[str, Any]]:
    """The answers about the budget before a role was given."""
    return []


@given(
    parsers.re('"(?P<giver>[^"]*)" geeft "(?P<person>[^"]*)" de rol "(?P<role>[^"]*)" namens "(?P<organisation>[^"]*)"')
)
@given(
    parsers.re(
        '"(?P<giver>[^"]*)" geeft "(?P<person>[^"]*)" de rol "(?P<role>[^"]*)" '
        'met budgetinzage "(?P<level>[^"]*)" namens "(?P<organisation>[^"]*)"'
    )
)
def role_given(regelhet: RegelHet, giver: str, person: str, role: str, organisation: str, level: str = "alles") -> None:
    given_now = {"persoon": person, "toegekende_rol": role, "budgetinzage": level, "organisatie": organisation}
    origin = {"roltoekenning": str(uuid.uuid4()), "toegekend_door": giver, "vastgelegd_door": giver}
    regelhet.record(FACT, ROLE | given_now | origin)


@given(
    parsers.parse('Grip legt vast dat "{giver}" op {day} "{person}" de rol "{role}" gaf namens "{organisation}"'),
)
def role_recorded_later(regelhet: RegelHet, giver: str, day: str, person: str, role: str, organisation: str) -> None:
    given_then = {"persoon": person, "toegekende_rol": role, "organisatie": organisation, "toegekend_door": giver}
    regelhet.record(FACT, ROLE | given_then | {"dag_van_toekenning": day, "vastgelegd_door": "grip", "rol": "grip"})


@given(parsers.parse('"{ender}" beëindigt de rol "{role}" van "{person}"'))
def role_ended(regelhet: RegelHet, ender: str, role: str, person: str) -> None:
    fields = ROLE_END | {"beeindigd_door": ender, "vastgelegd_door": ender}
    regelhet.record(END, fields, given_as(regelhet, person, role))


@given(parsers.parse('Grip legt vast dat "{ender}" op {day} de rol "{role}" van "{person}" beëindigde'))
def end_recorded_later(regelhet: RegelHet, ender: str, day: str, role: str, person: str) -> None:
    fields = ROLE_END | {"beeindigd_door": ender, "dag_van_beeindiging": day}
    regelhet.record(END, fields, given_as(regelhet, person, role))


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
        "een rol die niet meer bestaat": {"toegekende_rol": "team_totalen"},
        "zonder budgetinzage": {"budgetinzage": None},
        "een lege budgetinzage": {"budgetinzage": ""},
        "een budgetinzage die niet bestaat": {"budgetinzage": "niets"},
        "een beheerder die niet alles ziet": {"toegekende_rol": "beheerder", "budgetinzage": "alleen_totalen"},
        "zonder dag waarop zij is toegekend": {"dag_van_toekenning": None},
        "een leeg toegekend door": {"toegekend_door": ""},
        "zonder toegekend door": {"toegekend_door": None},
        "een naam erbij": {"naam": "Voorbeeld"},
        "een verwijzing naar een andere rol": {},
    }
    regelhet.correct = (FACT, ROLE, None)
    about = other if fault == "een verwijzing naar een andere rol" else None
    regelhet.response = regelhet.try_record(FACT, ROLE | faults[fault], about)


@when(parsers.parse("Grip het einde van een rol vastlegt met deze fout: {fault}"))
def record_faulty_end(regelhet: RegelHet, fault: str) -> None:
    role = regelhet.record(FACT, ROLE)
    faults: dict[str, Fields] = {
        "een lege vastlegger": {"vastgelegd_door": ""},
        "zonder vastlegger": {"vastgelegd_door": None},
        "een lege rol van de vastlegger": {"rol": ""},
        "een leeg namens wie": {"namens": ""},
        "een leeg beëindigd door": {"beeindigd_door": ""},
        "zonder beëindigd door": {"beeindigd_door": None},
        "zonder dag van beëindiging": {"dag_van_beeindiging": None},
        "een naam erbij": {"naam": "Voorbeeld"},
        "zonder verwijzing": {},
        "een verwijzing naar een ander einde": {},
        "een verwijzing naar een claim": {},
    }
    about: str | None = role
    if fault == "zonder verwijzing":
        about = None
    elif fault == "een verwijzing naar een ander einde":
        about = regelhet.record(END, ROLE_END, regelhet.record(FACT, ROLE | {"roltoekenning": "RT-1"}))
    elif fault == "een verwijzing naar een claim":
        about = regelhet.record("claim_op_budget#1#CLAIM", MOZA | CLAIM | {"claim": "C-1", "soort": "opdracht"})
    regelhet.correct = (END, ROLE_END, role)
    regelhet.response = regelhet.try_record(END, ROLE_END | faults[fault], about)


@then(
    parsers.parse('is de laatste rol van "{person}" "{role}" namens "{organisation}", gegeven door "{giver}" op {day}')
)
def last_role(regelhet: RegelHet, person: str, role: str, organisation: str, giver: str, day: str) -> None:
    last = roles(regelhet, person)[-1]
    found = [last[name] for name in ("toegekende_rol", "organisatie", "toegekend_door", "dag_van_toekenning")]
    assert found == [role, organisation, giver, day]


@then(parsers.re('heeft "(?P<person>[^"]*)" de rollen "(?P<expected>[^"]*)"'))
def roles_that_hold(regelhet: RegelHet, person: str, expected: str) -> None:
    ended = ends(regelhet)
    held = [
        f"{gram['fields']['toegekende_rol']} namens {gram['fields']['organisatie']}"
        for gram in regelhet.chronicle()
        if gram["fields"].get("persoon") == person and gram["id"] not in ended
    ]
    assert ", ".join(held) == expected


@then(parsers.parse('is de rol "{role}" van "{person}" beëindigd door "{ender}" op {day}'))
def end_of_a_role(regelhet: RegelHet, role: str, person: str, ender: str, day: str) -> None:
    end = ends(regelhet)[given_as(regelhet, person, role)]
    assert (end["beeindigd_door"], end["dag_van_beeindiging"]) == (ender, day)


@then(parsers.parse("staat er {number:d} rol in de administratie"))
def number_of_roles(regelhet: RegelHet, number: int) -> None:
    assert len(roles(regelhet)) == number


@then("is er niets veranderd aan het budget")
def budget_is_the_same(regelhet: RegelHet, before: list[dict[str, Any]]) -> None:
    assert before == [regelhet.answer]
