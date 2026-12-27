"""Talks to RegelHet the way the server of Grip will, for the worked examples."""

import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx2

FEATURES = Path(__file__).parents[2] / "regelhet" / "rekenvoorbeelden"

AMOUNT = r"-?\d{1,3}(?:\.\d{3})*,\d{2}"
YEARS = rf"{AMOUNT} euro voor \d+(?: en {AMOUNT} euro voor \d+)*"
GRANT_ARTICLES = {"structurele": 1, "incidentele": 2}

# BZK has no instance of its own, so an administrator records its facts.
RECORDS = {"bzk": "/api/backoffice/beheer/vastleggingen", "moza": "/api/backoffice/vastleggingen"}
CELLS = {"toekenning_budget": "bzk"}

# The columns that may be empty. RegelHet writes an unknown value as null too, so every other null is an error.
MAY_BE_EMPTY = {
    "toekenningen": {"einddatum"},
}

type Fields = dict[str, object]
# The fact as regulation#article#kind, its fields and the fact it refers to.
type Fact = tuple[str, Fields, str | None]

ORIGIN: Fields = {"bron": "bron-1", "vastgelegd_door": "persoon-1", "rol": "beheerder", "namens": "bzk"}
GRANT: Fields = ORIGIN | {"toekenning": "TK-1", "ontvanger": "moza", "basis": "brief"}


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
    sent: tuple[str, Fields, str] | None = None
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
        identifier: str = self.recorded.json()["id"]
        return identifier

    def ask(self, year: int) -> None:
        body = {"artikel": "budget_moza#1", "velden": {"begrotingsjaar": year}}
        self.response = self.call("POST", "/api/formulier/systeem", self.reader, body)

    @property
    def answer(self) -> dict[str, Any]:
        assert self.response is not None
        assert self.response.status_code == 200, self.response.text
        body = self.response.json()
        assert body["controles"] == {}
        answer: dict[str, Any] = body["systeem"]
        assert [name for name, value in answer.items() if value is None] == []
        for table, may_be_empty in MAY_BE_EMPTY.items():
            for row in answer[table]:
                assert {name for name, value in row.items() if value is None} <= may_be_empty
        for row in answer["toekenningen"]:
            assert (row["einddatum"] is None) is not row["incidenteel"]
        return answer

    def row(self, table: str, column: str, value: str) -> dict[str, Any]:
        [row] = [row for row in self.answer[table] if row[column] == value]
        return dict(row)
