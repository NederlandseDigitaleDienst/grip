"""Plays the worked examples in regelhet/rekenvoorbeelden against the pinned RegelHet."""

import os
import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx2
import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios(str(Path(__file__).parents[2] / "regelhet" / "rekenvoorbeelden"))

AMOUNT = r"\d{1,3}(?:\.\d{3})*,\d{2}"
YEARS = rf"{AMOUNT} euro voor \d+(?: en {AMOUNT} euro voor \d+)*"
ARTICLES = {"structurele": 1, "incidentele": 2}
RECORDS = "/api/backoffice/beheer/vastleggingen"

type Fields = dict[str, object]
type Fact = tuple[str, Fields, str | None]

ORIGIN: Fields = {"bron": "bron-1", "vastgelegd_door": "persoon-1", "rol": "beheerder", "namens": "bzk"}
GRANT: Fields = ORIGIN | {"toekenning": "TK-1", "ontvanger": "moza", "basis": "brief"}
CHANGE: Fields = ORIGIN | {"basis": "brief"}
YEAR: Fields = {"jaar": 2027, "bedrag": 100, "indicatief": False}


def cents(text: str) -> int:
    assert re.fullmatch(AMOUNT, text), text
    return int(text.replace(".", "").replace(",", ""))


def years(text: str, indicative: bool = False) -> list[Fields]:
    found = re.findall(rf"({AMOUNT}) euro voor (\d+)", text)
    return [{"jaar": int(year), "bedrag": cents(amount), "indicatief": indicative} for amount, year in found]


@dataclass
class Grant:
    article: int
    fact: str
    last_change: str = ""


@dataclass
class Regelhet:
    client: httpx2.Client
    administrator: str = ""
    reader: str = ""
    grants: dict[str, Grant] = field(default_factory=dict)
    sent: tuple[Fields, str] | None = None
    correct: Fact | None = None
    recorded: httpx2.Response | None = None
    response: httpx2.Response | None = None

    def sign_in(self, role: str, claims: dict[str, str]) -> str:
        response = self.client.post("/auth/testlogin", json={"sub": role, "rollen": [role], "claims": claims})
        assert response.status_code == 200, response.text
        # The cookie is marked Secure, so a client does not send it over http by itself.
        return response.headers["set-cookie"].split(";")[0]

    def call(
        self, method: str, path: str, session: str, body: object = None, key: str | None = None
    ) -> httpx2.Response:
        # Without a key, a request that is sent again records a second fact.
        headers = {"cookie": session, "idempotency-key": key or str(uuid.uuid4())}
        return self.client.request(method, path, json=body, headers=headers)

    def try_record(self, fact: str, fields: Fields, about: str | None = None) -> httpx2.Response:
        body: Fields = {"cel": "bzk", "feit": f"toekenning_budget#{fact}", "velden": fields}
        if about is not None:
            body["verwijst_naar"] = about
        key = str(uuid.uuid4())
        self.sent = (body, key)
        return self.call("POST", RECORDS, self.administrator, body, key)

    def record(self, fact: str, fields: Fields, about: str | None = None) -> str:
        self.recorded = accepted(self.try_record(fact, fields, about))
        identifier: str = self.recorded.json()["id"]
        return identifier

    @property
    def answer(self) -> dict[str, Any]:
        assert self.response is not None
        assert self.response.status_code == 200, self.response.text
        body = self.response.json()
        assert body["controles"] == {}
        answer: dict[str, Any] = body["systeem"]
        # RegelHet writes an unknown value as null.
        assert [name for name, value in answer.items() if value is None] == []
        for row in answer["toekenningen"]:
            unknown = {name for name, value in row.items() if value is None}
            assert unknown == (set() if row["incidenteel"] else {"einddatum"})
        return answer

    def row(self, grant: str) -> dict[str, Any]:
        [row] = [row for row in self.answer["toekenningen"] if row["toekenning"] == grant]
        return dict(row)


def accepted(response: httpx2.Response) -> httpx2.Response:
    assert response.is_success, response.text
    return response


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
    article = ARTICLES[kind]
    regelhet.grants[grant] = Grant(article, regelhet.record(f"{article}#TOEKENNING", fields))


@given(
    parsers.re(
        r'de (?P<kind>wijziging|correctie) van "(?P<grant>[^"]+)"(?: tot en met (?P<end>[\d-]+))?'
        rf' naar (?P<amounts>{YEARS})(?: op basis van "(?P<basis>[^"]+)")?'
        r"(?: gedateerd (?P<day>[\d-]+))?"
    )
)
def grant_changed(
    regelhet: Regelhet, kind: str, grant: str, end: str | None, amounts: str, basis: str | None, day: str | None
) -> None:
    changed = regelhet.grants[grant]
    fields: Fields = CHANGE | {"jaren": years(amounts)}
    dated = f"dag_van_{kind}"
    fields |= {name: value for name, value in [("einddatum", end), ("basis", basis), (dated, day)] if value}
    changed.last_change = regelhet.record(f"{changed.article}#{kind.upper()}", fields, changed.fact)


@given(parsers.parse('de intrekking van de toekenning "{grant}"'))
def grant_withdrawn(regelhet: Regelhet, grant: str) -> None:
    regelhet.record("4#INTREKKING", ORIGIN, regelhet.grants[grant].fact)


@given(parsers.parse('de intrekking van de laatste wijziging van "{grant}"'))
def change_withdrawn(regelhet: Regelhet, grant: str) -> None:
    regelhet.record("4#INTREKKING", ORIGIN, regelhet.grants[grant].last_change)


@when(parsers.parse("MOZa het budget van {number:d} opvraagt"))
def ask(regelhet: Regelhet, number: int) -> None:
    body = {"artikel": "budget_moza#1", "velden": {"begrotingsjaar": number}}
    regelhet.response = regelhet.call("POST", "/api/formulier/systeem", regelhet.reader, body)


@when("BZK het laatste verzoek nog eens stuurt")
def send_again(regelhet: Regelhet) -> None:
    assert regelhet.sent is not None
    body, key = regelhet.sent
    regelhet.response = regelhet.call("POST", RECORDS, regelhet.administrator, body, key)


@when(parsers.parse('BZK de {kind} toekenning "{grant}" nog eens vastlegt'))
def record_again(regelhet: Regelhet, kind: str, grant: str) -> None:
    fields = GRANT | {"toekenning": grant, "jaren": [YEAR]}
    if kind == "incidentele":
        fields["einddatum"] = "2027-12-31"
    regelhet.response = regelhet.try_record(f"{ARTICLES[kind]}#TOEKENNING", fields)


@when(parsers.parse("BZK een feit vastlegt met deze fout: {fault}"))
def record_fault(regelhet: Regelhet, fault: str) -> None:
    grant: Fields = GRANT | {"jaren": [YEAR]}
    incidental = grant | {"einddatum": "2027-12-31"}
    change: Fields = CHANGE | {"jaren": [YEAR]}
    other = regelhet.record("1#TOEKENNING", grant | {"toekenning": "TK-0"})
    withdrawn = regelhet.record("1#TOEKENNING", grant | {"toekenning": "TK-9"})
    withdrawal = regelhet.record("4#INTREKKING", ORIGIN, withdrawn)

    def without(fields: Fields, name: str) -> Fields:
        return {key: value for key, value in fields.items() if key != name}

    def grant_with(**fields: object) -> Fact:
        return "1#TOEKENNING", grant | fields, None

    def row_with(**cells: object) -> Fact:
        return grant_with(jaren=[YEAR | cells])

    right_grant = ("1#TOEKENNING", grant, None)
    right_change = ("1#WIJZIGING", change, other)
    right_correction = ("1#CORRECTIE", change, other)
    right_withdrawal = ("4#INTREKKING", ORIGIN, other)
    faults: dict[str, tuple[Fact, Fact]] = {
        "geen einddatum bij incidenteel": (("2#TOEKENNING", grant, None), ("2#TOEKENNING", incidental, None)),
        "een einddatum bij structureel": (("1#TOEKENNING", incidental, None), right_grant),
        "geen bron": (("1#TOEKENNING", without(grant, "bron"), None), right_grant),
        "een lege bron": (grant_with(bron=""), right_grant),
        "een lege vastlegger": (grant_with(vastgelegd_door=""), right_grant),
        "een lege rol": (grant_with(rol=""), right_grant),
        "een leeg namens wie": (grant_with(namens=""), right_grant),
        "een leeg kenmerk": (grant_with(toekenning=""), right_grant),
        "een lege ontvanger": (grant_with(ontvanger=""), right_grant),
        "een lege basis": (grant_with(basis=""), right_grant),
        "een naam erbij": (grant_with(naam="Voorbeeld"), right_grant),
        "een dag in de toekomst": (grant_with(dag_van_toekenning="2026-12-02"), right_grant),
        "een halve cent": (row_with(bedrag=0.5), right_grant),
        "een bedrag als tekst": (row_with(bedrag="100"), right_grant),
        "een negatief bedrag": (row_with(bedrag=-1), right_grant),
        "een bedrag boven tien miljard euro": (row_with(bedrag=10**12 + 1), row_with(bedrag=10**12)),
        "een leeg bedrag": (row_with(bedrag=None), right_grant),
        "niet gezegd of het bedrag indicatief is": (grant_with(jaren=[without(YEAR, "indicatief")]), right_grant),
        "geen jaar bij het bedrag": (grant_with(jaren=[without(YEAR, "jaar")]), right_grant),
        "geen enkel jaar": (grant_with(jaren=[]), right_grant),
        "een half jaartal": (row_with(jaar=2027.5), right_grant),
        "een jaartal voor 2000": (row_with(jaar=1999), row_with(jaar=2000)),
        "een jaartal na 2100": (row_with(jaar=2101), row_with(jaar=2100)),
        "twee bedragen voor één jaar": (grant_with(jaren=[YEAR, YEAR | {"indicatief": True}]), right_grant),
        "een toekenning die naar een andere verwijst": (("1#TOEKENNING", grant, other), right_grant),
        "een wijziging zonder verwijzing": (("1#WIJZIGING", change, None), right_change),
        "een wijziging zonder basis": (("1#WIJZIGING", change | {"basis": ""}, other), right_change),
        "een wijziging met een negatief bedrag": (
            ("1#WIJZIGING", change | {"jaren": [YEAR | {"bedrag": -1}]}, other),
            right_change,
        ),
        "een correctie met twee bedragen voor één jaar": (
            ("1#CORRECTIE", change | {"jaren": [YEAR, YEAR]}, other),
            right_correction,
        ),
        "een wijziging van structureel naar incidenteel": (
            ("2#WIJZIGING", change | {"einddatum": "2027-12-31"}, other),
            right_change,
        ),
        "een intrekking zonder verwijzing": (("4#INTREKKING", ORIGIN, None), right_withdrawal),
        "een intrekking zonder bron": (("4#INTREKKING", ORIGIN | {"bron": ""}, other), right_withdrawal),
        "een intrekking van een intrekking": (("4#INTREKKING", ORIGIN, withdrawal), right_withdrawal),
    }
    wrong, regelhet.correct = faults[fault]
    regelhet.response = regelhet.try_record(*wrong)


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


@then(parsers.parse('bestaat de tabel uit "{grants}"'))
def table_holds(regelhet: Regelhet, grants: str) -> None:
    assert sorted(row["toekenning"] for row in regelhet.answer["toekenningen"]) == grants.split(", ")


@then("is de tabel leeg")
def table_is_empty(regelhet: Regelhet) -> None:
    assert regelhet.answer["toekenningen"] == []


@then(parsers.parse('telt "{grant}" niet mee'))
def does_not_count(regelhet: Regelhet, grant: str) -> None:
    assert regelhet.row(grant)["telt_mee"] is False


@then(parsers.re(r'vervalt "(?P<grant>[^"]+)" (?P<stays>niet )?na dit jaar'))
def lapses(regelhet: Regelhet, grant: str, stays: str | None) -> None:
    assert regelhet.row(grant)["vervalt_na_dit_jaar"] is (stays is None)


@then(parsers.parse('heeft "{grant}" als basis "{basis}"'))
def has_basis(regelhet: Regelhet, grant: str, basis: str) -> None:
    assert regelhet.row(grant)["basis"] == basis


@then("weigert RegelHet")
def refused(regelhet: Regelhet) -> None:
    assert regelhet.response is not None
    assert regelhet.response.status_code == 422, regelhet.response.text


@then("is hetzelfde feit zonder de fout wel vast te leggen")
def right_is_accepted(regelhet: Regelhet) -> None:
    assert regelhet.correct is not None
    regelhet.record(*regelhet.correct)


@then("is het antwoord hetzelfde feit")
def same_fact(regelhet: Regelhet) -> None:
    assert regelhet.recorded is not None and regelhet.response is not None
    assert accepted(regelhet.response).json() == regelhet.recorded.json()


@then("heeft MOZa niets vastgelegd")
def nothing_recorded(regelhet: Regelhet) -> None:
    response = accepted(regelhet.call("GET", "/api/backoffice/cellen/moza/kroniek", regelhet.administrator))
    assert response.json()["kop"] == 0
