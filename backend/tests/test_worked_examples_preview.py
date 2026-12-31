"""Plays the worked examples of a claim that is looked at before it is recorded."""

from dataclasses import dataclass, field
from typing import Any

import pytest
from pytest_bdd import parsers, scenarios, then, when
from regelhet_client import AMOUNT, CHRONICLE, CLAIM, FEATURES, Fields, Records, RegelHet, accepted, cents

scenarios(str(FEATURES / "voorvertoning.feature"))

NEW = "C-10"


@dataclass
class Preview:
    asked: Fields = field(default_factory=dict)
    answer: dict[str, Any] = field(default_factory=dict)
    facts_before: int = 0


@pytest.fixture
def preview() -> Preview:
    return Preview()


def number_of_facts(regelhet: RegelHet) -> int:
    return len(accepted(regelhet.call("GET", CHRONICLE, regelhet.administrator)).json()["grammen"])


@when(
    parsers.re(
        r'MOZa vooraf een (?P<kind>opdracht|uitgave) voor (?P<year>\d+)(?: uit "(?P<paid_from>[^"]+)")? bekijkt, '
        rf"geschat op (?P<amount>{AMOUNT}) euro"
    )
)
def look(regelhet: RegelHet, preview: Preview, kind: str, year: str, paid_from: str | None, amount: str) -> None:
    preview.facts_before = number_of_facts(regelhet)
    preview.asked = {"begrotingsjaar": int(year), "soort": kind, "schatting": cents(amount), "betaald_uit": paid_from}
    body = {"artikel": "budget#13", "velden": preview.asked}
    answer = accepted(regelhet.call("POST", "/api/formulier/systeem", regelhet.reader, body)).json()
    preview.answer = answer["systeem"]["voorvertoning"]
    assert None not in preview.answer.values()


@then(parsers.re(rf"blijft er (?P<amount>{AMOUNT}) euro beschikbaar"))
def is_left(preview: Preview, amount: str) -> None:
    assert preview.answer["beschikbaar"] == cents(amount)


@then(parsers.re(rf"is er dan een tekort van (?P<amount>{AMOUNT}) euro"))
def shortfall(preview: Preview, amount: str) -> None:
    assert preview.answer["tekort"] == cents(amount)


@then(parsers.re(r"is er (?P<how>een|geen) reden nodig"))
def reason_needed(preview: Preview, how: str) -> None:
    assert preview.answer["reden_nodig"] is (how == "een")


@then(parsers.re(r"telt de claim dan (?P<no>niet )?mee"))
def counts(preview: Preview, no: str | None) -> None:
    assert preview.answer["telt_mee"] is (no is None)


@then("is er niets vastgelegd")
def nothing_recorded(regelhet: RegelHet, preview: Preview) -> None:
    assert number_of_facts(regelhet) == preview.facts_before


@then("geeft het vastleggen dezelfde bedragen")
def recording_gives_the_same(regelhet: RegelHet, claims: Records, preview: Preview) -> None:
    assert preview.answer["gegevens_kloppen"] and preview.answer["betaling_klopt"]
    year = preview.asked["begrotingsjaar"]
    assert isinstance(year, int)
    claims.record(NEW, "1#CLAIM", CLAIM | preview.asked | {"claim": NEW})
    regelhet.ask(year)
    assert regelhet.answer["beschikbaar"] == preview.answer["beschikbaar"]
    assert regelhet.answer["tekort"] == preview.answer["tekort"]
    assert regelhet.row("claims", "claim", NEW)["telt_mee"] is preview.answer["telt_mee"]
    if preview.answer["reden_nodig"]:
        assert regelhet.answer["reden_ontbreekt"] is True
        claims.record("reden", "7#REDEN_TEKORT", {"reden": "R-10", "begrotingsjaar": year}, NEW)
        regelhet.ask(year)
        assert regelhet.answer["reden_ontbreekt"] is False


@then(parsers.re(r"klopt (?P<what>de schatting|de betaling) niet"))
def is_wrong(preview: Preview, what: str) -> None:
    checks = {"de schatting": "gegevens_kloppen", "de betaling": "betaling_klopt"}
    assert {name for name in checks.values() if not preview.answer[name]} == {checks[what]}


@then("weigert RegelHet deze claim ook")
def refused_too(regelhet: RegelHet, claims: Records, preview: Preview) -> None:
    response = regelhet.try_record(*claims.in_full("1#CLAIM", CLAIM | preview.asked | {"claim": NEW}, None))
    assert response.status_code == 422, response.text
