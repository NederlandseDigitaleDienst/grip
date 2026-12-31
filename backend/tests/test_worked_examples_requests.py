"""Plays the worked examples of the requests against the pinned RegelHet."""

from typing import Any

import pytest
from pytest_bdd import given, parsers, scenarios, then, when
from regelhet_client import (
    AMOUNT,
    BASES,
    BASIS,
    CLAIM,
    DAYS,
    FEATURES,
    FUNCTION_HELD,
    MANDATE,
    Fields,
    Records,
    RegelHet,
    accepted,
    cents,
    without,
)

from grip.regelhet.client import unknown_fields

scenarios(str(FEATURES / "aanvragen.feature"))

REQUEST, ASSIGNMENT, APPROVAL, REJECTION = "24#AANVRAAG", "25#TOEWIJZING", "26#GOEDKEURING", "27#AFWIJZING"
DECISION = rf'(?:met "(?P<mandate>[^"]+)")(?: voor (?P<amount>{AMOUNT}) euro)?(?: en reden "(?P<reason>[^"]+)")?'
# Not known yet when someone asks for an expense.
UNKNOWN_PARTIES: Fields = {"opdrachtnemer": None, "budgethouder": None}


def request(claim: str) -> Fields:
    return {"toelichting": f"T-{claim}", "ten_gunste_van": None}


def decision(person: str, mandate: str, amount: str | None, reason: str | None) -> Fields:
    fields: Fields = {"mandaat": mandate, "vastgelegd_door": person, "reden": reason}
    return fields if amount is None else fields | {"bedrag": cents(amount)}


@pytest.fixture
def requests() -> list[dict[str, Any]]:
    return []


@given(
    parsers.re(
        r'de aanvraag "(?P<claim>[^"]+)" van "(?P<person>[^"]+)" voor (?P<year>\d+), '
        rf"geschat op (?P<amount>{AMOUNT}) euro"
        r'(?:, ten gunste van "(?P<favoured>[^"]+)")?(?:, vastgelegd door "(?P<recorder>[^"]+)")?'
        r'(?:, betaald uit "(?P<paid_from>[^"]+)")?'
    )
)
def requested(
    claims: Records,
    claim: str,
    person: str,
    year: str,
    amount: str,
    favoured: str | None,
    recorder: str | None,
    paid_from: str | None,
) -> None:
    by: Fields = {"vastgelegd_door": recorder or person}
    expense: Fields = {"claim": claim, "soort": "uitgave", "begrotingsjaar": int(year), "schatting": cents(amount)}
    fields = CLAIM | UNKNOWN_PARTIES | expense | by | {"aanvrager": person, "betaald_uit": paid_from}
    claims.record(claim, "1#CLAIM", fields)
    claims.record(f"aanvraag {claim}", REQUEST, request(claim) | by | {"ten_gunste_van": favoured}, claim)


@given(parsers.parse('een nieuwe aanvraag bij de uitgave "{claim}"'))
def requested_again(claims: Records, claim: str) -> None:
    claims.record(f"aanvraag {claim}", REQUEST, request(claim), claim)


@given(parsers.parse('de toewijzing van "{claim}" aan "{person}"'))
def assigned(claims: Records, claim: str, person: str) -> None:
    claims.record(f"toewijzing {claim}", ASSIGNMENT, {"beslisser": person}, claim)


@given(parsers.re(rf'de goedkeuring van "(?P<claim>[^"]+)" door "(?P<person>[^"]+)" {DECISION}'))
def approved(claims: Records, claim: str, person: str, mandate: str, amount: str, reason: str | None) -> None:
    claims.record(f"goedkeuring {claim}", APPROVAL, decision(person, mandate, amount, reason), claim)


@given(parsers.re(rf'de afwijzing van "(?P<claim>[^"]+)" door "(?P<person>[^"]+)" {DECISION}'))
def rejected(claims: Records, claim: str, person: str, mandate: str, reason: str) -> None:
    claims.record(f"afwijzing {claim}", REJECTION, decision(person, mandate, None, reason), claim)


@given(parsers.re(r'de intrekking van de (?P<part>aanvraag|toewijzing|goedkeuring) bij "(?P<claim>[^"]+)"'))
def part_withdrawn(claims: Records, part: str, claim: str) -> None:
    claims.change(f"{part} {claim}", "8#INTREKKING", {})


@when("MOZa de aanvragen opvraagt")
def ask_requests(regelhet: RegelHet, requests: list[dict[str, Any]]) -> None:
    body = {"artikel": "budget#19", "velden": {}}
    answer = accepted(regelhet.call("POST", "/api/formulier/systeem", regelhet.reader, body)).json()
    assert list(unknown_fields(answer["systeem"])) == []
    requests[:] = answer["systeem"]["aanvragen"]
    for row in requests:
        decided = row["stand"] in ("goedgekeurd", "afgewezen")
        assert (row["besluit"] is not None) is decided
        assert not decided or (row["bevoegden"], row["besluit"]["beslisser"]) == ([], row["beslisser"])


def attempt(regelhet: RegelHet, claims: Records, fact: str, fields: Fields, about: str | None) -> None:
    regelhet.response = regelhet.try_record(*claims.in_full(fact, fields, about))


@when(parsers.parse('MOZa "{claim}" toewijst aan "{person}"'))
def assign(regelhet: RegelHet, claims: Records, claim: str, person: str) -> None:
    attempt(regelhet, claims, ASSIGNMENT, {"beslisser": person}, claim)


@when(parsers.re(rf'"(?P<person>[^"]+)" "(?P<claim>[^"]+)" goedkeurt {DECISION}'))
def approve(
    regelhet: RegelHet, claims: Records, person: str, claim: str, mandate: str, amount: str, reason: str | None
) -> None:
    attempt(regelhet, claims, APPROVAL, decision(person, mandate, amount, reason), claim)


@when(parsers.parse('"{person}" "{claim}" afwijst met "{mandate}"'))
def reject(regelhet: RegelHet, claims: Records, person: str, claim: str, mandate: str) -> None:
    attempt(regelhet, claims, REJECTION, decision(person, mandate, None, "R-1"), claim)


@when(parsers.parse('MOZa een aanvraag vastlegt bij "{claim}"'))
def record_request(regelhet: RegelHet, claims: Records, claim: str) -> None:
    attempt(regelhet, claims, REQUEST, request(claim), claim)


@when(parsers.parse('MOZa een aanvraag vastlegt bij "{claim}" zonder te noemen wie voordeel heeft'))
def record_request_without_favoured(regelhet: RegelHet, claims: Records, claim: str) -> None:
    attempt(regelhet, claims, REQUEST, without(request(claim), "ten_gunste_van"), claim)


@when(
    parsers.re(rf'"(?P<person>[^"]+)" "(?P<claim>[^"]+)" goedkeurt voor (?P<amount>{AMOUNT}) euro zonder de reden .*')
)
def approve_without_reason(regelhet: RegelHet, claims: Records, person: str, claim: str, amount: str) -> None:
    attempt(regelhet, claims, APPROVAL, without(decision(person, "M-1", amount, None), "reden"), claim)


@when(parsers.re(r'MOZa een (?P<kind>wijziging|correctie) van de claim "(?P<claim>[^"]+)" vastlegt met alle partijen'))
def record_parties(regelhet: RegelHet, claims: Records, kind: str, claim: str) -> None:
    attempt(regelhet, claims, f"1#{kind.upper()}", CLAIM, claim)


@when(
    parsers.re(
        r'MOZa een (?P<kind>wijziging|correctie) van de claim "(?P<claim>[^"]+)" vastlegt '
        r"zonder (?P<party>opdrachtnemer|budgethouder)(?P<left_out> te noemen)?"
    )
)
def record_without_party(
    regelhet: RegelHet, claims: Records, kind: str, claim: str, party: str, left_out: str | None
) -> None:
    fields = without(CLAIM, party) if left_out else CLAIM | {party: None}
    attempt(regelhet, claims, f"1#{kind.upper()}", fields, claim)


@when(parsers.parse('MOZa opnieuw een uitgave "{claim}" vastlegt'))
def record_claim_again(regelhet: RegelHet, claims: Records, claim: str) -> None:
    attempt(regelhet, claims, "1#CLAIM", CLAIM | {"claim": claim, "soort": "uitgave"}, None)


@when(parsers.re(rf'MOZa de (?P<basis>{BASIS}) bij "(?P<claim>[^"]+)" vastlegt voor (?P<amount>{AMOUNT}) euro'))
def record_basis(regelhet: RegelHet, claims: Records, basis: str, claim: str, amount: str) -> None:
    article = BASES[basis]
    fields: Fields = {"bedrag": cents(amount)} | DAYS[article]
    if article == 2:
        fields |= {"dag_van_vastlegging": None}
    attempt(regelhet, claims, f"{article}#GRONDSLAG", fields, claim)


@when(parsers.parse('MOZa de afwijzing van "{claim}" intrekt'))
def withdraw_rejection(regelhet: RegelHet, claims: Records, claim: str) -> None:
    attempt(regelhet, claims, "8#INTREKKING", {}, f"afwijzing {claim}")


@when(parsers.re(r"MOZa een (?P<kind>aanvraag|toewijzing|goedkeuring|afwijzing) vastlegt met deze fout: (?P<fault>.+)"))
def record_fault(regelhet: RegelHet, claims: Records, mandates: Records, kind: str, fault: str) -> None:
    mandates.record("M-3", "1#MANDAAT", MANDATE | {"mandaat": "M-3", "functie": "F-3"})
    held: Fields = {"functievervulling": "V-3", "functie": "F-3", "persoon": "persoon-3"}
    mandates.record("V-3", "2#FUNCTIEVERVULLING", FUNCTION_HELD | held)
    claims.record("C-1", "1#CLAIM", CLAIM | {"claim": "C-1", "soort": "uitgave"})
    claims.record("offerte", "3#GRONDSLAG", {"bedrag": 10000}, "C-1")
    claims.record("wijziging van de claim", "1#WIJZIGING", CLAIM, "C-1")
    claims.record("correctie van de claim", "1#CORRECTIE", CLAIM, "C-1")
    letter: Fields = {"bedrag": 10000, "dag_van_vastlegging": "2027-02-15"}
    claims.record("ander", "1#CLAIM", CLAIM | {"claim": "C-2", "soort": "uitgave", "begrotingsjaar": 2030})
    claims.record("opdrachtbrief", "5#GRONDSLAG", letter, "ander")
    addendum: Fields = {"addendum": "A-1", "verschil": 1, "dag_van_vastlegging": "2027-02-15"}
    claims.record("addendum", "6#ADDENDUM", addendum, "opdrachtbrief")
    claims.record("reden", "7#REDEN_TEKORT", {"begrotingsjaar": 2030, "reden": "R-1"}, "ander")
    if kind != "aanvraag":
        claims.record("aanvraag", REQUEST, request("C-1"), "C-1")
    if kind in ("goedkeuring", "afwijzing"):
        claims.record("toewijzing", ASSIGNMENT, {"beslisser": "persoon-2"}, "C-1")
    facts: dict[str, tuple[str, Fields]] = {
        "aanvraag": (REQUEST, request("C-1")),
        "toewijzing": (ASSIGNMENT, {"beslisser": "persoon-2"}),
        "goedkeuring": (APPROVAL, decision("persoon-2", "M-1", "100,00", None)),
        "afwijzing": (REJECTION, decision("persoon-2", "M-1", None, "R-1")),
    }
    fact, right = facts[kind]
    faults: dict[str, Fields] = {
        "een lege bron": {"bron": ""},
        "een lege vastlegger": {"vastgelegd_door": ""},
        "een lege rol": {"rol": ""},
        "een leeg namens wie": {"namens": ""},
        "een lege toelichting": {"toelichting": ""},
        "zonder toelichting": {"toelichting": None},
        "een lege ten gunste van": {"ten_gunste_van": ""},
        "een bedrag erbij": {"bedrag": 10000},
        "een lege beslisser": {"beslisser": ""},
        "een beslisser zonder mandaat": {"beslisser": "persoon-4"},
        "een leeg mandaat": {"mandaat": ""},
        "een mandaat van een ander": {"mandaat": "M-3"},
        "een onbekend mandaat": {"mandaat": "M-9"},
        "een lege reden": {"reden": ""},
        "zonder reden": {"reden": None},
        "zonder bedrag": {},
    }
    references = {
        "zonder verwijzing": None,
        "een verwijzing naar een offerte": "offerte",
        "een verwijzing naar de aanvraag": "aanvraag",
        "een verwijzing naar een wijziging van de claim": "wijziging van de claim",
        "een verwijzing naar een correctie van de claim": "correctie van de claim",
        "een verwijzing naar een mandaat": "mandaat",
        "een verwijzing naar iemand in een functie": "functievervulling",
        "een verwijzing naar een addendum": "addendum",
        "een verwijzing naar een reden van een tekort": "reden",
    }
    claims.facts |= {"mandaat": mandates.facts["M-1"], "functievervulling": mandates.facts["V-1"]}
    regelhet.correct = claims.in_full(fact, right, "C-1")
    fields = without(right, "bedrag") if fault == "zonder bedrag" else right
    if fault not in references:
        fields |= faults[fault]
    attempt(regelhet, claims, fact, fields, references.get(fault, "C-1"))
    if fault in references and not fault.endswith("van de claim"):
        refused_by(regelhet, "verwijzing_klopt")


@then(parsers.parse("zijn er {number:d} aanvragen"))
def number_of_requests(requests: list[dict[str, Any]], number: int) -> None:
    assert len(requests) == number


def of(requests: list[dict[str, Any]], claim: str) -> dict[str, Any]:
    [found] = [row for row in requests if row["claim"] == claim]
    return found


@then(parsers.re(rf'is "(?P<claim>[^"]+)" "(?P<stage>[a-z_]+)" voor (?P<amount>{AMOUNT}) euro'))
def stage_is(requests: list[dict[str, Any]], claim: str, stage: str, amount: str) -> None:
    row = of(requests, claim)
    assert (row["stand"], row["bedrag"], row["toelichting"]) == (stage, cents(amount), f"T-{claim}")


@then(parsers.parse('is "{claim}" nu aangevraagd door "{person}"'))
def asked_now_by(requests: list[dict[str, Any]], claim: str, person: str) -> None:
    assert of(requests, claim)["aanvrager"] == person


@then(parsers.parse('heeft bij "{claim}" niemand in het bijzonder voordeel'))
def nobody_favoured(requests: list[dict[str, Any]], claim: str) -> None:
    assert of(requests, claim)["ten_gunste_van"] is None


@then(parsers.parse('heeft "{claim}" geen beslisser'))
def not_assigned(requests: list[dict[str, Any]], claim: str) -> None:
    assert of(requests, claim)["beslisser"] is None


@then(parsers.parse('beslist "{person}" over "{claim}"'))
def assigned_to(requests: list[dict[str, Any]], claim: str, person: str) -> None:
    assert of(requests, claim)["beslisser"] == person


@then(parsers.parse('is over "{claim}" te beslissen door "{person}" met "{mandates}"'))
def may_decide(requests: list[dict[str, Any]], claim: str, person: str, mandates: str) -> None:
    assert of(requests, claim)["bevoegden"] == [{"persoon": person, "mandaten": mandates.split(", ")}]


@then(parsers.parse('is over "{claim}" door niemand te beslissen'))
def nobody_may_decide(requests: list[dict[str, Any]], claim: str) -> None:
    assert of(requests, claim)["bevoegden"] == []


@then(
    parsers.parse('is "{claim}" aangevraagd door "{person}" voor {year:d}, ten gunste van "{favoured}"'),
)
def asked_by(requests: list[dict[str, Any]], claim: str, person: str, year: int, favoured: str) -> None:
    names = ("aanvrager", "begrotingsjaar", "ten_gunste_van", "opdrachtnemer", "betaald_uit", "dag_van_aanvraag")
    row = of(requests, claim)
    assert [row[name] for name in names] == [person, year, favoured, None, None, "2027-03-01"]


@then(parsers.re(rf'staat bij het besluit over "(?P<claim>[^"]+)" dat (?P<amount>{AMOUNT}) euro beschikbaar was'))
def available_then(requests: list[dict[str, Any]], claim: str, amount: str) -> None:
    assert of(requests, claim)["besluit"]["beschikbaar"] == cents(amount)


@then(parsers.parse('noemt het besluit over "{claim}" het mandaat "{mandate}" en de dag {day}'))
def rests_on(requests: list[dict[str, Any]], claim: str, mandate: str, day: str) -> None:
    decided = of(requests, claim)["besluit"]
    assert (decided["mandaat"], decided["dag"]) == (mandate, day)


@then(parsers.parse('noemt het besluit over "{claim}" de reden "{reason}"'))
def decided_because(requests: list[dict[str, Any]], claim: str, reason: str) -> None:
    assert of(requests, claim)["besluit"]["reden"] == reason


@then(parsers.re(r'is het besluit over "(?P<claim>[^"]+)" (?P<how>wel|niet) over een eigen aanvraag'))
def own_request(requests: list[dict[str, Any]], claim: str, how: str) -> None:
    assert of(requests, claim)["besluit"]["eigen_aanvraag"] is (how == "wel")


@then(parsers.parse('is de grondslag van "{claim}" "{basis}"'))
def basis_is(regelhet: RegelHet, claim: str, basis: str) -> None:
    assert regelhet.row("claims", "claim", claim)["grondslag"] == basis


@then(parsers.parse('staat "{claim}" niet in het budget'))
def not_in_the_budget(regelhet: RegelHet, claim: str) -> None:
    assert claim not in [row["claim"] for row in regelhet.answer["claims"]]


@then(parsers.re(rf'dekt de reden "(?P<reason>[^"]+)" bij "(?P<claim>[^"]+)" een tekort tot (?P<amount>{AMOUNT}) euro'))
def reason_covers(regelhet: RegelHet, claim: str, reason: str, amount: str) -> None:
    [row] = regelhet.answer["redenen"]
    assert (row["claim"], row["reden"], row["geldt_tot_tekort"]) == (claim, reason, cents(amount))


@then("zijn er geen redenen")
def no_reasons(regelhet: RegelHet) -> None:
    assert regelhet.answer["redenen"] == []


@then(parsers.re(r"ontbreekt er (?P<how>een|geen) reden"))
def reason_missing(regelhet: RegelHet, how: str) -> None:
    assert regelhet.answer["reden_ontbreekt"] is (how == "een")


@then(parsers.parse('weigert RegelHet op "{check}"'))
def refused_by(regelhet: RegelHet, check: str) -> None:
    assert regelhet.response is not None
    assert regelhet.response.status_code == 422, regelhet.response.text
    assert f"output '{check}' of claim_op_budget evaluated to null" in regelhet.response.text
