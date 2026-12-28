"""The steps that the worked examples of every subject share."""

import os
from collections.abc import Iterator

import httpx2
import pytest
from pytest_bdd import given, parsers, then, when
from regelhet_client import (
    AMOUNT,
    BASES,
    BASIS,
    CLAIM,
    DAYS,
    GRANT,
    GRANT_ARTICLES,
    OTHER_PARTIES,
    YEARS,
    Fields,
    Grant,
    Records,
    RegelHet,
    accepted,
    cents,
    years,
)

# So no server in a test reaches the RegelHet that a developer works in. An example records its roles when it starts.
os.environ["GRIP_REGELHET_URL"] = os.environ["GRIP_REGELHET_TEST_URL"]


@pytest.fixture
def regelhet() -> Iterator[RegelHet]:
    with httpx2.Client(base_url=os.environ["GRIP_REGELHET_TEST_URL"], timeout=30) as client:
        regelhet = RegelHet(client)
        regelhet.administrator = regelhet.sign_in("regelhet-admin", {})
        regelhet.reader = regelhet.sign_in("regelhet-burger", {"persoon": "persoon-1"})
        yield regelhet


@pytest.fixture
def claims(regelhet: RegelHet) -> Records:
    return Records(regelhet, "claim_op_budget")


@given(parsers.parse("een lege administratie op {day}"))
def empty(regelhet: RegelHet, day: str) -> None:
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
    regelhet: RegelHet,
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


@given(
    parsers.re(
        rf'de (?P<kind>opdracht|uitgave) "(?P<claim>[^"]+)" voor (?P<year>\d+), geschat op (?P<amount>{AMOUNT}) euro'
        r'(?:, betaald uit "(?P<paid_from>[^"]+)")?(?:, bij regel "(?P<line>[^"]+)")?'
    )
)
def claim_recorded(
    claims: Records, kind: str, claim: str, year: str, amount: str, paid_from: str | None, line: str | None
) -> None:
    fields = CLAIM | {"claim": claim, "soort": kind, "begrotingsjaar": int(year), "schatting": cents(amount)}
    claims.record(claim, "1#CLAIM", fields | {"betaald_uit": paid_from, "begrotingsregel": line})


@given(
    parsers.re(
        rf'de (?P<kind>wijziging|correctie) van de claim "(?P<claim>[^"]+)" naar (?P<amount>{AMOUNT}) euro '
        r"voor (?P<year>\d+)"
    )
)
def claim_changed(claims: Records, kind: str, claim: str, amount: str, year: str) -> None:
    fields = CLAIM | OTHER_PARTIES | {"begrotingsjaar": int(year), "schatting": cents(amount)}
    claims.change(claim, f"1#{kind.upper()}", fields)


@given(parsers.parse('de intrekking van de claim "{claim}"'))
def claim_withdrawn(claims: Records, claim: str) -> None:
    claims.change(claim, "8#INTREKKING", {})


@given(
    parsers.re(
        rf'de (?P<basis>{BASIS}) bij "(?P<claim>[^"]+)" van (?P<amount>{AMOUNT}) euro'
        r"(?:, vastgelegd op (?P<day>[\d-]+))?"
    )
)
def basis_recorded(claims: Records, basis: str, claim: str, amount: str, day: str | None) -> None:
    article = BASES[basis]
    fields = {"bedrag": cents(amount)} | DAYS[article] | ({"dag_van_vastlegging": day} if day else {})
    claims.record(f"{basis} {claim}", f"{article}#GRONDSLAG", fields, claim)


@given(parsers.parse('de reden "{reason}" van het tekort van {year:d} bij "{claim}"'))
def reason_recorded(claims: Records, reason: str, year: int, claim: str) -> None:
    claims.record(f"reden {claim}", "7#REDEN_TEKORT", {"reden": reason, "begrotingsjaar": year}, claim)


@when(parsers.parse("MOZa het budget van {number:d} opvraagt"))
def ask(regelhet: RegelHet, number: int) -> None:
    regelhet.ask(number)


@then(parsers.re(rf"(?:is het|vervalt) (?P<name>[a-z ]+) (?P<amount>{AMOUNT}) euro"))
def amount_is(regelhet: RegelHet, name: str, amount: str) -> None:
    output = {
        "budget": "budget",
        "structurele budget": "structureel_budget",
        "incidentele budget": "incidenteel_budget",
        "indicatieve budget": "indicatief_budget",
        "na dit jaar": "vervalt_na_dit_jaar",
        "geclaimde bedrag": "geclaimd",
        "voorziene bedrag": "voorzien",
        "beschikbare bedrag": "beschikbaar",
        "tekort": "tekort",
        "ingediende bedrag": "ingediend",
        "geplande bedrag": "gepland",
        "verschil met het budget": "verschil_met_budget",
        "geclaimde bedrag zonder regel": "geclaimd_zonder_regel",
        "voorziene bedrag zonder regel": "voorzien_zonder_regel",
    }[name]
    assert regelhet.answer[output] == cents(amount)


@then("weigert RegelHet")
def refused(regelhet: RegelHet) -> None:
    assert regelhet.response is not None
    assert regelhet.response.status_code == 422, regelhet.response.text


@then("is hetzelfde feit zonder de fout wel vast te leggen")
def right_is_accepted(regelhet: RegelHet) -> None:
    assert regelhet.correct is not None
    regelhet.record(*regelhet.correct)
