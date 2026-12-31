"""Talks to RegelHet the way the server of Grip will, for the worked examples."""

import os
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx2

from grip.regelhet.client import unknown_fields

FEATURES = Path(__file__).parents[2] / "regelhet" / "rekenvoorbeelden"

AMOUNT = r"-?\d{1,3}(?:\.\d{3})*,\d{2}"
YEARS = rf"{AMOUNT} euro voor \d+(?: en {AMOUNT} euro voor \d+)*"
GRANT_ARTICLES = {"structurele": 1, "incidentele": 2}

# In the example, MOZa and BZK. Another instance has other names, and every worked example holds for it too.
INSTANCE, GRANTER = os.environ["GRIP_INSTANCE_ID"], os.environ["GRIP_GRANTER_ID"]
# The granter has no instance of its own here, so an administrator records its facts.
RECORDS = {GRANTER: "/api/backoffice/beheer/vastleggingen", INSTANCE: "/api/backoffice/vastleggingen"}
CELLS = {
    "toekenning_budget": GRANTER,
    "claim_op_budget": INSTANCE,
    "planning_budget": INSTANCE,
    "roltoekenning": INSTANCE,
    "mandaatregister": INSTANCE,
}
CHRONICLE = f"/api/backoffice/cellen/{INSTANCE}/kroniek"

type Fields = dict[str, object]
# The fact as regulation#article#kind, its fields and the fact it refers to.
type Fact = tuple[str, Fields, str | None]

ORIGIN: Fields = {"bron": "bron-1", "vastgelegd_door": "persoon-1", "rol": "beheerder", "namens": GRANTER}
MOZA: Fields = ORIGIN | {"namens": INSTANCE}
GRANT: Fields = ORIGIN | {"toekenning": "TK-1", "ontvanger": INSTANCE, "basis": "brief"}
CLAIM: Fields = {
    "begrotingsjaar": 2027,
    "schatting": 10000,
    "aanvrager": "persoon-1",
    "opdrachtnemer": "partij-1",
    "budgethouder": "persoon-2",
}
ROLE: Fields = {
    "roltoekenning": "RT-0",
    "persoon": "persoon-2",
    "toegekende_rol": "team",
    "budgetinzage": "alles",
    "organisatie": "moza",
    "dag_van_toekenning": "2027-03-01",
    "toegekend_door": "persoon-1",
    "vastgelegd_door": "persoon-1",
    "rol": "beheerder",
    "namens": "moza",
}
ROLE_END: Fields = {
    "dag_van_beeindiging": "2027-03-01",
    "beeindigd_door": "persoon-1",
    "vastgelegd_door": "persoon-1",
    "rol": "beheerder",
    "namens": "moza",
}
MANDATE: Fields = {
    "mandaat": "M-0",
    "functie": "F-0",
    "organisatie": "odi",
    "maximum": 1000000,
    "zelf_beslissen": False,
    "vanaf": "2027-01-01",
}
FUNCTION_HELD: Fields = {"functievervulling": "V-0", "functie": "F-0", "persoon": "persoon-2", "vanaf": "2027-01-01"}
# A change and a correction name everything again, so these differ from what they replace.
OTHER_PARTIES: Fields = {"aanvrager": "persoon-3", "opdrachtnemer": "partij-2", "budgethouder": "persoon-4"}
BASES = {"toezegging": 2, "uitgebrachte offerte": 3, "aanvaarde offerte": 4, "opdrachtbrief": 5}
BASIS = "|".join(BASES)
DAYS: dict[int, Fields] = {
    2: {"dag_van_toezegging": "2027-02-01"},
    3: {},
    4: {"dag_van_vastlegging": "2027-02-15"},
    5: {"dag_van_vastlegging": "2027-02-15"},
}


def cents(text: str) -> int:
    assert re.fullmatch(AMOUNT, text), text
    return int(text.replace(".", "").replace(",", ""))


def years(text: str, indicative: bool = False) -> list[Fields]:
    found = re.findall(rf"({AMOUNT}) euro voor (\d+)", text)
    return [{"jaar": int(year), "bedrag": cents(amount), "indicatief": indicative} for amount, year in found]


def without(fields: Fields, name: str) -> Fields:
    return {key: value for key, value in fields.items() if key != name}


def accepted(response: httpx2.Response) -> httpx2.Response:
    assert response.is_success, response.text
    return response


def empty_regelhet() -> str:
    """Empty the test RegelHet, which also sets its clock back, and give its address."""
    url = os.environ["GRIP_REGELHET_TEST_URL"]
    with httpx2.Client(base_url=url, timeout=30) as http:
        regelhet = RegelHet(http)
        regelhet.administrator = regelhet.sign_in("regelhet-admin", {})
        accepted(regelhet.call("POST", "/api/backoffice/testomgeving/leegmaken", regelhet.administrator))
    return url


def check_planning(answer: dict[str, Any]) -> None:
    lines, activities = answer["regels"], answer["activiteiten"]
    for table in (lines, activities):
        assert answer["ingediend"] == sum(row["ingediend"] for row in table)
        assert answer["gepland"] == sum(row["huidig"] for row in table)
        for total in ("geclaimd", "voorzien"):
            assert answer[total] == sum(row[total] for row in table) + answer[f"{total}_zonder_regel"]
        for row in table:
            assert row["verschil"] == row["huidig"] - row["ingediend"]
    assert answer["verschil_met_budget"] == answer["budget"] - answer["gepland"]
    # Nobody can read the amount of one function line from the totals, also not by leaving out a very small one.
    functions = [row for row in lines if row["functie"] and row["huidig"] > 0]
    large = [row for row in functions if row["huidig"] * 10 >= max(line["huidig"] for line in functions)]
    assert answer["functieregels_afgeschermd"] is (len(large) == 1)
    totals = answer["functieregels_totaal"]
    assert sum(row["bedrag"] for row in totals) == (0 if len(large) == 1 else sum(row["huidig"] for row in functions))
    for total in totals:
        assert sum(row["activiteit"] in total["activiteiten"] for row in large) > 1
    shown = [activity for total in totals for activity in total["activiteiten"]]
    assert len(shown) == len(set(shown))


def check_forecast(answer: dict[str, Any], year: int) -> None:
    with_period, without_period = answer["claims_met_periode"], answer["claims_zonder_periode"]
    # Every claim that counts is in one of the two, for its whole amount.
    counting = [(row["claim"], row["bedrag"]) for row in answer["claims"] if row["telt_mee"]]
    assert sorted((row["claim"], row["bedrag"]) for row in with_period + without_period) == sorted(counting)
    for row in with_period + answer["claims_op_ander_budget"]:
        assert row["in_het_jaar"] == sum(p["bedrag"] for p in row["perioden"] if p["eind"].startswith(f"{year}-"))
    for row in with_period:
        assert row["in_het_jaar"] + row["in_een_ander_jaar"] == sum(p["bedrag"] for p in row["perioden"])
        difference = row["bedrag"] - row["in_het_jaar"] - row["in_een_ander_jaar"]
        assert (row["niet_ingedeeld"], row["te_veel_ingedeeld"]) == (max(0, difference), max(0, -difference))
    assert answer["betaald_in_het_jaar"] == sum(row["in_het_jaar"] for row in with_period)
    assert answer["betaald_in_een_ander_jaar"] == sum(row["in_een_ander_jaar"] for row in with_period)
    for total in ("niet_ingedeeld", "te_veel_ingedeeld"):
        assert answer[total] == sum(row[total] for row in with_period)
    assert answer["bedrag_zonder_periode"] == sum(row["bedrag"] for row in without_period)
    assert answer["bedrag_op_ander_budget"] == sum(row["in_het_jaar"] for row in answer["claims_op_ander_budget"])
    assert answer["blijft_over"] == answer["budget"] - answer["betaald_in_het_jaar"]


@dataclass
class Grant:
    article: int
    fact: str
    last_change: str = ""


@dataclass
class RegelHet:
    client: httpx2.Client
    administrator: str = ""
    reader: str = ""
    grants: dict[str, Grant] = field(default_factory=dict)
    sent: tuple[str, Fields, str] | None = None
    correct: Fact | None = None
    recorded: httpx2.Response | None = None
    response: httpx2.Response | None = None
    year: int = 0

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
        cell = CELLS[fact.split("#")[0]]
        body: Fields = {"cel": cell, "feit": fact, "velden": fields}
        if about is not None:
            body["verwijst_naar"] = about
        self.sent = (RECORDS[cell], body, str(uuid.uuid4()))
        return self.send_last()

    def send_last(self) -> httpx2.Response:
        assert self.sent is not None
        path, body, key = self.sent
        return self.call("POST", path, self.administrator, body, key)

    def record(self, fact: str, fields: Fields, about: str | None = None) -> str:
        self.recorded = accepted(self.try_record(fact, fields, about))
        # A check on an unknown value lets the fact through.
        assert "__unknown" not in self.recorded.text
        identifier: str = self.recorded.json()["id"]
        return identifier

    def chronicle(self) -> list[dict[str, Any]]:
        """The facts of the instance in the order of recording."""
        response = accepted(self.call("GET", CHRONICLE, self.administrator))
        facts: list[dict[str, Any]] = response.json()["grammen"]
        return facts

    def ask(self, year: int) -> None:
        self.year = year
        body = {"artikel": "budget#1", "velden": {"begrotingsjaar": year}}
        self.response = self.call("POST", "/api/formulier/systeem", self.reader, body)

    @property
    def answer(self) -> dict[str, Any]:
        assert self.response is not None
        assert self.response.status_code == 200, self.response.text
        body = self.response.json()
        assert body["controles"] == {}
        overview = body["systeem"]["overzicht"]
        answer: dict[str, Any] = overview | overview["planning"] | overview["prognose"]
        assert list(unknown_fields(overview)) == []
        for row in answer["toekenningen"]:
            assert (row["einddatum"] is None) is not row["incidenteel"]
        # Every amount can be traced back to its claims.
        for total in ("geclaimd", "voorzien"):
            assert answer[total] == sum(row[total] for row in answer["claims"])
        assert answer["geclaimd"] + answer["voorzien"] + answer["beschikbaar"] == answer["budget"]
        assert answer["tekort"] == max(0, -answer["beschikbaar"])
        assert answer["tekort"] > 0 or not answer["reden_ontbreekt"]
        for row in answer["claims"]:
            paid = sum(expense["bedrag"] for expense in answer["claims"] if expense["betaald_uit"] == row["claim"])
            excess = max(0, paid - row["bedrag"]) if row["soort"] == "opdracht" else 0
            assert row["uitgaven_boven_opdracht"] == excess
        check_planning(answer)
        check_forecast(answer, self.year)
        return answer

    def row(self, table: str, column: str, value: str) -> dict[str, Any]:
        [row] = [row for row in self.answer[table] if row[column] == value]
        return dict(row)


@dataclass
class Records:
    """The facts under one regulation of the instance, by what the example calls them."""

    regelhet: RegelHet
    regulation: str
    facts: dict[str, str] = field(default_factory=dict)

    def record(self, name: str, fact: str, fields: Fields, about: str | None = None) -> None:
        reference = None if about is None else self.facts[about]
        self.facts[name] = self.regelhet.record(f"{self.regulation}#{fact}", MOZA | fields, reference)

    def change(self, name: str, fact: str, fields: Fields) -> None:
        self.record(f"laatste vastlegging {name}", fact, fields, name)

    def in_full(self, fact: str, fields: Fields, about: str | None) -> Fact:
        return (f"{self.regulation}#{fact}", MOZA | fields, None if about is None else self.facts[about])
