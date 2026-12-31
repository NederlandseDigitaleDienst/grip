"""Sends writes to the API the way a client would. Everything in here is invented."""

import uuid
from typing import Any

from fastapi.testclient import TestClient
from pycrdt import Doc, Text
from sqlalchemy import update
from sqlalchemy.orm import Session

from grip.db.models import Draft
from grip.example_instance.setup import PEOPLE, PROGRAMME

ADMINISTRATOR, TEAM, *_ = [str(identifier) for identifier, *_ in PEOPLE]

WHY = "Naar de **conferentie**"

type Answer = tuple[int, Any]


def new_key() -> str:
    return str(uuid.uuid4())


def wish(draft: str, year: int, estimate: int = 100_00, **others: object) -> dict[str, object]:
    """What someone sends to ask for an expense, with nothing known that may be unknown."""
    unknown = dict.fromkeys(("opdrachtnemer", "begrotingsregel", "betaald_uit", "ten_gunste_van"))
    return {"concept": draft, "begrotingsjaar": year, "schatting": estimate, **unknown, **others}


class Recorder:
    """Someone who is signed in and records."""

    def __init__(self, client: TestClient) -> None:
        self.client = client

    def sign_in(self, person: str = ADMINISTRATOR) -> None:
        self.client.cookies.clear()
        assert self.client.post("/api/v1/sessie", json={"persoon": person}).status_code == 201

    def send(self, path: str, body: object, key: str | None = None) -> Answer:
        response = self.client.post(f"/api/v1{path}", json=body, headers={"Idempotency-Key": key or new_key()})
        return response.status_code, response.json()

    def add(self, path: str, body: object, key: str | None = None) -> str:
        """Record something that has to be accepted, and give its identifier."""
        status, answer = self.send(path, body, key)
        assert status == 201, answer
        return str(answer["id"])

    def refuse(self, path: str, body: object, status: int = 400, key: str | None = None) -> str:
        """Send something that has to be refused, and give the reason."""
        before = self.facts()
        given, answer = self.send(path, body, key)
        assert (given, answer.get("status")) == (status, status), answer
        assert self.facts() == before
        return str(answer["detail"])

    def get(self, path: str) -> Any:
        response = self.client.get(f"/api/v1{path}")
        assert response.status_code == 200, response.text
        return response.json()

    @property
    def app(self) -> Any:
        return self.client.app

    def facts(self) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = self.app.state.regelhet.chronicle()
        return found

    def change(self, *changes: Any) -> None:
        """Change the database by hand."""
        with Session(self.app.state.engine) as database, database.begin():
            for one in changes:
                database.execute(one)

    def draft(self, description: str = "Treinreis", why: str = WHY) -> str:
        draft = self.add("/concepten", {"omschrijving": description})
        document: Doc[Text] = Doc()
        document.get("toelichting", type=Text).insert(0, why)
        self.change(update(Draft).where(Draft.id == uuid.UUID(draft)).values(document=document.get_update()))
        return draft

    def text(self, kind: str, content: str = "Een verzonnen tekst") -> str:
        return self.add("/teksten", {"soort": kind, "inhoud": content})

    def mandate(self, **others: object) -> dict[str, object]:
        return {
            "functie": self.text("functie", "Directeur"),
            "organisatie": str(PROGRAMME),
            "maximum": 50_000_00,
            "zelf_beslissen": False,
            "vanaf": "2027-01-01",
            "bron": self.text("bron"),
            **others,
        }

    def holding(self, **others: object) -> dict[str, object]:
        return {
            "functie": self.text("functie", "Directeur"),
            "persoon": TEAM,
            "vanaf": "2027-01-01",
            "bron": self.text("bron"),
            **others,
        }

    def held(self, path: str, body: object) -> str:
        """The path of a new mandate, or of someone in a function. Its identifier is the key."""
        key = new_key()
        self.add(path, body, key)
        return f"{path}/{key}"

    def grant(self, year: int, amount: int, **others: object) -> dict[str, object]:
        return {
            "toekenning": self.text("toekenning"),
            "basis": "brief",
            "incidenteel": False,
            "einddatum": None,
            "jaren": [{"jaar": year, "bedrag": amount, "indicatief": False}],
            "bron": self.text("bron"),
            **others,
        }

    def line(self, year: int, amount: int = 0, **others: object) -> dict[str, object]:
        return {
            "begrotingsregel": self.text("begrotingsregel"),
            "activiteit": self.text("activiteit"),
            "functie": False,
            "jaren": [{"jaar": year, "bedrag": amount}],
            "bron": self.text("bron"),
            **others,
        }

    def claim(self, year: int, estimate: int, **others: object) -> dict[str, object]:
        return {"claim": self.text("claim"), "soort": "opdracht", **self.claim_content(year, estimate), **others}

    def claim_content(self, year: int, estimate: int, **others: object) -> dict[str, object]:
        return {
            "begrotingsjaar": year,
            "schatting": estimate,
            "aanvrager": TEAM,
            "opdrachtnemer": str(PROGRAMME),
            "budgethouder": ADMINISTRATOR,
            "begrotingsregel": None,
            "betaald_uit": None,
            "bron": self.text("bron"),
            **others,
        }

    def recorded_claim(self, year: int, estimate: int, **others: object) -> str:
        """The path of a new claim."""
        claim = self.claim(year, estimate, **others)
        self.add("/claims", claim)
        return f"/claims/{claim['claim']}"
