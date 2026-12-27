"""The steps that the worked examples of every subject share."""

import os
from collections.abc import Iterator

import httpx2
import pytest
from pytest_bdd import given, parsers, then, when
from regelhet_client import AMOUNT, GRANT, GRANT_ARTICLES, YEARS, Fields, Grant, Regelhet, accepted, cents, years


@pytest.fixture
def regelhet() -> Iterator[Regelhet]:
    with httpx2.Client(base_url=os.environ["GRIP_REGELHET_TEST_URL"], timeout=30) as client:
        regelhet = Regelhet(client)
        regelhet.administrator = regelhet.sign_in("regelhet-admin", {})
        regelhet.reader = regelhet.sign_in("regelhet-burger", {"persoon": "persoon-1"})
        yield regelhet


@given(parsers.parse("een lege administratie op {day}"))
def empty(regelhet: Regelhet, day: str) -> None:
    accepted(regelhet.call("POST", "/api/backoffice/testomgeving/leegmaken", regelhet.administrator))
    accepted(regelhet.call("PUT", "/api/backoffice/klok", regelhet.administrator, {"datum": day}))


@given(
    parsers.re(
        r'de (?P<kind>structurele|incidentele) toekenning "(?P<grant>[^"]+)"(?: aan "(?P<recipient>[^"]+)")?'
        rf"(?: tot en met (?P<end>[\d-]+))? met (?P<indicative>indicatief )?(?P<amounts>{YEARS})"
        r'(?: op basis van "(?P<basis>[^"]+)")?'
    )
)
def grant_recorded(
    regelhet: Regelhet,
    kind: str,
    grant: str,
    recipient: str | None,
    end: str | None,
    indicative: str | None,
    amounts: str,
    basis: str | None,
) -> None:
    fields: Fields = GRANT | {"toekenning": grant, "jaren": years(amounts, bool(indicative))}
    fields |= {name: value for name, value in [("ontvanger", recipient), ("einddatum", end), ("basis", basis)] if value}
    article = GRANT_ARTICLES[kind]
    regelhet.grants[grant] = Grant(article, regelhet.record(f"toekenning_budget#{article}#TOEKENNING", fields))


@when(parsers.parse("MOZa het budget van {number:d} opvraagt"))
def ask(regelhet: Regelhet, number: int) -> None:
    regelhet.ask(number)


@then(parsers.re(rf"(?:is het|vervalt) (?P<name>[a-z ]+) (?P<amount>{AMOUNT}) euro"))
def amount_is(regelhet: Regelhet, name: str, amount: str) -> None:
    output = {
        "budget": "budget",
        "structurele budget": "structureel_budget",
        "incidentele budget": "incidenteel_budget",
        "indicatieve budget": "indicatief_budget",
        "na dit jaar": "vervalt_na_dit_jaar",
    }[name]
    assert regelhet.answer[output] == cents(amount)


@then("weigert RegelHet")
def refused(regelhet: Regelhet) -> None:
    assert regelhet.response is not None
    assert regelhet.response.status_code == 422, regelhet.response.text


@then("is hetzelfde feit zonder de fout wel vast te leggen")
def right_is_accepted(regelhet: Regelhet) -> None:
    assert regelhet.correct is not None
    regelhet.record(*regelhet.correct)
