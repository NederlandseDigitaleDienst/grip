"""Asking for an expense and deciding on it, against the real RegelHet and database (GDR 0037).

Every test has a budget year of its own. They share one mandate register.
"""

import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from itertools import count
from typing import Any

import pytest
from everyone import BO, EVERY_ACCESS, MEES, PERSON, TESS, TOON, TOTALS, ZITA, called
from everyone import READER as READS_ALL
from fastapi.testclient import TestClient
from recorder import WHY, Recorder, new_key, wish
from regelhet_client import empty_regelhet
from scratch_database import scratch_database
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_budgets import declared
from test_recording import CONFLICT, LETTER, NOT_FOUND, STRANGE

from grip.access import ALLOWED, Access, DataClass, Permission, may_do
from grip.access.overview import Part, Situation
from grip.access.requests import WHO_BENEFITS, requests_part
from grip.access.texts import NeverAboutAFunction
from grip.app import create_app
from grip.db.models import Draft, Person, RoleGrant, TypedText
from grip.drafts import BUSY
from grip.drafts.document import text_of
from grip.example_instance.setup import MINISTRY, PROGRAMME
from grip.recording import APPROVAL, ASSIGNMENT, REJECTION, REQUEST, kind_of, withdrawn
from grip.recording import requests as sending
from grip.regelhet import client as regelhet_module
from grip.regelhet.errors import RefusedError, UnavailableError
from grip.requests import Authorised, Decision, ExpenseRequest
from grip.settings import Settings

YEARS = count(2030)
NOTHING = "Er is niets vastgelegd."
DECIDED = "Over deze aanvraag is al beslist."
GONE = "Deze aanvraag is ingetrokken."
NOT_AUTHORISED = f"Met dit mandaat mag deze persoon niet over deze aanvraag beslissen. {NOTHING}"
OF_ANOTHER = "Deze sleutel hoort bij iets anders. Er is nu niets vastgelegd."

type Everyone = dict[uuid.UUID, Someone]


class Someone(Recorder):
    """A person with a browser of their own, and what that person does with requests."""

    def __init__(self, client: TestClient, person: uuid.UUID) -> None:
        super().__init__(client)
        self.id = str(person)
        self.sign_in(self.id)

    def ask(self, year: int, estimate: int = 100_00, description: str = "Treinreis", **others: object) -> str:
        draft = self.draft(description)
        self.add("/aanvragen", wish(draft, year, estimate, **others))
        return draft

    def request(self, claim: str) -> dict[str, Any] | None:
        return next((one for one in self.get("/aanvragen") if one["claim"] == claim), None)

    def existing(self, claim: str) -> dict[str, Any]:
        found = self.request(claim)
        assert found is not None
        return found

    def drafts(self) -> dict[str, dict[str, Any]]:
        return {one["id"]: one for one in self.get("/concepten")}

    def assign(self, claim: str, person: uuid.UUID) -> str:
        return self.add(f"/aanvragen/{claim}/toewijzingen", {"beslisser": str(person)})


class Register:
    """Bo decides without a maximum, also on an own request. Mees decides up to 500 euro, and so does Toon."""

    def __init__(self, bo: Someone) -> None:
        self.manager, self.director = bo.text("functie", "Programmamanager"), bo.text("functie", "Directeur")
        self.without_maximum = self.mandate(bo, functie=self.manager, maximum=None, zelf_beslissen=True)
        self.small = self.mandate(bo, functie=self.director, maximum=500_00, organisatie=str(MINISTRY))
        self.held = {
            person: bo.held("/functievervullingen", bo.holding(functie=function, persoon=str(person)))
            for person, function in ((BO, self.manager), (MEES, self.director), (TOON, self.director))
        }

    def mandate(self, bo: Someone, **others: object) -> str:
        return bo.held("/mandaten", bo.mandate(**others)).split("/")[-1]


@pytest.fixture(scope="module")
def everyone() -> Iterator[Everyone]:
    url = empty_regelhet()
    with pytest.MonkeyPatch.context() as patch, scratch_database() as database_url:
        patch.setattr(regelhet_module, "today", lambda: date(2027, 3, 1))
        app = create_app(Settings(database_url=database_url, example_instance=True, regelhet_url=url))
        with TestClient(app):
            yield {
                person: Someone(TestClient(app, base_url="https://grip.example", raise_server_exceptions=False), person)
                for person in (BO, TESS, TOON, MEES, ZITA)
            }


@pytest.fixture(scope="module")
def register(everyone: Everyone) -> Register:
    return Register(everyone[BO])


@pytest.fixture
def bo(everyone: Everyone, register: Register) -> Someone:
    return everyone[BO]


@pytest.fixture
def tess(everyone: Everyone, register: Register) -> Someone:
    return everyone[TESS]


@pytest.fixture
def mees(everyone: Everyone, register: Register) -> Someone:
    return everyone[MEES]


@pytest.fixture
def year(bo: Someone) -> int:
    year = next(YEARS)
    bo.add("/toekenningen", bo.grant(year, 1_000_00))
    return year


def approval(mandate: str, amount: int = 100_00, reason: str | None = None) -> dict[str, object]:
    return {"mandaat": mandate, "bedrag": amount, "reden_tekst": reason}


def rejection(mandate: str, reason: str = "Er is geen geld") -> dict[str, object]:
    return {"mandaat": mandate, "reden_tekst": reason}


def budget(someone: Someone, year: int) -> tuple[int, int]:
    given = someone.get(f"/begrotingen/{year}")
    return int(given["voorzien"]), int(given["geclaimd"])


def kinds(someone: Someone, claim: str) -> list[str]:
    """What was recorded about a claim, in order."""
    grams = someone.facts()
    root = next(gram["id"] for gram in grams if gram["fields"].get("claim") == claim)
    return [kind_of(gram).split("#")[-1] for gram in grams if root in (gram["id"], gram.get("refers_to"))]


# From a draft to a decision


def test_a_request_from_a_draft_to_an_approval(
    bo: Someone, tess: Someone, mees: Someone, register: Register, year: int
) -> None:
    line = bo.line(year, 300_00, begrotingsregel=bo.text("begrotingsregel", "Reizen"))
    bo.add("/begrotingsregels", line)
    assignment = bo.claim(year, 400_00, claim=bo.text("claim", "Raamopdracht"))
    bo.add("/claims", assignment)
    claim = tess.draft(STRANGE, f" {STRANGE} ")
    parts = {
        "opdrachtnemer": str(PROGRAMME),
        "begrotingsregel": line["begrotingsregel"],
        "betaald_uit": assignment["claim"],
        "ten_gunste_van": str(TOON),
    }
    tess.add("/aanvragen", wish(claim, year, 100_01, **parts))
    explanation = tess.facts()[-1]["fields"]["toelichting"]
    directors = {"functie_naam": "Directeur", "organisatie_naam": "Ministerie van Voorbeelden"}
    managers = {"functie_naam": "Programmamanager", "organisatie_naam": "Programma Voorbeeld"}
    expected = {
        "claim": claim,
        "begrotingsjaar": year,
        "bedrag": 100_01,
        "omschrijving": STRANGE,
        "aanvrager": tess.id,
        "aanvrager_naam": "Tess Team",
        **parts,
        "ten_gunste_van_naam": "Toon Totaal",
        "toelichting": explanation,
        "toelichting_tekst": STRANGE,
        "begrotingsregel_naam": "Reizen",
        "opdrachtnemer_naam": "Programma Voorbeeld",
        "betaald_uit_naam": "Raamopdracht",
        "dag_van_aanvraag": "2027-03-01",
        "stand": "wacht_op_toewijzing",
        "beslisser": None,
        "beslisser_naam": None,
        # Not Toon, who benefits.
        "bevoegden": [
            {"persoon": bo.id, "persoon_naam": "Bo Beheer", "mandaat": register.without_maximum, **managers},
            {"persoon": mees.id, "persoon_naam": "Mees Meelezer", "mandaat": register.small, **directors},
        ],
        "besluit": None,
        "wacht_op_jou": True,
    }
    assert bo.existing(claim) == expected
    of_tess = {name: value for name, value in expected.items() if name != "bevoegden"}
    assert tess.existing(claim) == {**of_tess, "wacht_op_jou": False}

    bo.assign(claim, MEES)
    waiting = {"stand": "wacht_op_besluit", "beslisser": mees.id, "beslisser_naam": "Mees Meelezer"}
    assert mees.existing(claim) == {**expected, **waiting}
    assert not bo.existing(claim)["wacht_op_jou"]

    mees.add(f"/aanvragen/{claim}/goedkeuringen", approval(register.small, 100_01, f" {STRANGE} "))
    decided = mees.existing(claim)
    decision = decided.pop("besluit")
    assert decided == {
        **{name: value for name, value in (expected | waiting).items() if name != "besluit"},
        "stand": "goedgekeurd",
        "bevoegden": [],
        "wacht_op_jou": False,
    }
    assert uuid.UUID(decision.pop("reden"))
    assert decision == {
        "dag": "2027-03-01",
        "beslisser": mees.id,
        "beslisser_naam": "Mees Meelezer",
        "mandaat": register.small,
        "reden_tekst": STRANGE,
        "eigen_aanvraag": False,
        "beschikbaar": 600_00,
    }


def test_an_approval_moves_the_amount_and_a_rejection_takes_it_away(
    bo: Someone, tess: Someone, mees: Someone, register: Register, year: int
) -> None:
    one, other = tess.ask(year, 100_00), tess.ask(year, 40_00, "Hotel")
    assert budget(bo, year) == (140_00, 0)
    for claim in (one, other):
        bo.assign(claim, MEES)
    mees.add(f"/aanvragen/{one}/goedkeuringen", approval(register.small))
    mees.add(f"/aanvragen/{other}/afwijzingen", rejection(register.small))
    assert budget(bo, year) == (0, 100_00)
    [row] = bo.get(f"/begrotingen/{year}/claims")
    assert (row["claim"], row["grondslag"], row["omschrijving"]) == (one, "goedkeuring", "Treinreis")
    rejected = tess.existing(other)
    assert (rejected["stand"], rejected["bedrag"], rejected["omschrijving"]) == ("afgewezen", 40_00, "Hotel")
    assert rejected["toelichting_tekst"] == WHY
    assert (rejected["besluit"]["reden_tekst"], rejected["besluit"]["beslisser_naam"]) == (
        "Er is geen geld",
        "Mees Meelezer",
    )
    assert not {one, other} & tess.drafts().keys()
    history = bo.get(f"/begrotingen/{year}/geschiedenis")
    parts = ["claim", "aanvraag", "toewijzing"]
    for claim, last in ((one, "goedkeuring"), (other, "afwijzing")):
        entries = [entry for entry in history if entry.get("claim") == claim]
        assert sorted(entry["onderdeel"] for entry in entries) == sorted([*parts, last])


def test_the_facts_of_a_request_say_who_did_what(
    bo: Someone, tess: Someone, mees: Someone, register: Register, year: int
) -> None:
    claim = tess.ask(year)
    bo.assign(claim, MEES)
    mees.add(f"/aanvragen/{claim}/goedkeuringen", approval(register.small))
    facts = tess.facts()[-4:]
    assert [kind_of(fact).split("#")[-1] for fact in facts] == ["CLAIM", "AANVRAAG", "TOEWIJZING", "GOEDKEURING"]
    explanation = facts[1]["fields"]["toelichting"]
    # An assignment is of whoever may record the budget, and a decision takes any role.
    who = [(tess.id, "team"), (tess.id, "team"), (bo.id, "beheerder"), (mees.id, "meelezer")]
    assert [(fact["fields"]["vastgelegd_door"], fact["fields"]["rol"]) for fact in facts] == who
    assert {fact["fields"]["bron"] for fact in facts} == {explanation}
    assert (
        facts[0]["fields"]
        | {
            "claim": claim,
            "soort": "uitgave",
            "aanvrager": tess.id,
            "opdrachtnemer": None,
            "budgethouder": None,
        }
        == (facts[0]["fields"])
    )
    assert not any(word in str(facts) for word in ("Treinreis", "conferentie", "Tess"))


def test_what_waits_for_whom(everyone: Everyone, bo: Someone, tess: Someone, year: int) -> None:
    claim = tess.ask(year)

    def waiting() -> set[uuid.UUID]:
        return {person for person, one in everyone.items() if one.existing(claim)["wacht_op_jou"]}

    assert waiting() == {BO}
    bo.assign(claim, MEES)
    assert waiting() == {MEES}
    # The last assignment counts.
    bo.assign(claim, BO)
    assert waiting() == {BO}


def test_a_long_text_arrives_as_it_was_typed(
    bo: Someone, tess: Someone, mees: Someone, register: Register, year: int
) -> None:
    long = "Zoë 🧭 " * 5000 + "!"
    claim = tess.draft("Zoë " * 499 + "Zoë!", long)
    tess.add("/aanvragen", wish(claim, year))
    found = tess.existing(claim)
    assert (found["toelichting_tekst"], len(found["omschrijving"])) == (long, 2000)
    bo.assign(claim, MEES)
    reason = "é" * 2000
    refused = mees.refuse(f"/aanvragen/{claim}/afwijzingen", rejection(register.small, reason + "é"))
    assert refused == "Het verzoek klopt niet. Kijk naar: reden_tekst."
    mees.add(f"/aanvragen/{claim}/afwijzingen", rejection(register.small, reason))
    assert tess.existing(claim)["besluit"]["reden_tekst"] == reason


# Sending it again


def test_everything_that_is_sent_again_is_recorded_once(
    bo: Someone, tess: Someone, mees: Someone, register: Register, year: int
) -> None:
    one, other, taken_back = tess.draft(), tess.draft("Hotel"), tess.draft("Cursus")
    writes: list[tuple[Someone, str, object]] = [
        *((tess, "/aanvragen", wish(draft, year)) for draft in (one, other, taken_back)),
        *((bo, f"/aanvragen/{claim}/toewijzingen", {"beslisser": mees.id}) for claim in (one, other)),
        (mees, f"/aanvragen/{one}/goedkeuringen", approval(register.small, reason="Het moet")),
        (mees, f"/aanvragen/{other}/afwijzingen", rejection(register.small)),
        (tess, f"/aanvragen/{taken_back}/intrekkingen", None),
    ]
    sent = []
    for someone, path, body in writes:
        key = new_key()
        first = someone.add(path, body, key)
        assert someone.add(path, body, key) == first
        sent.append((someone, path, body, key, first))
    facts = tess.facts()
    # Also when everything has moved on since.
    for someone, path, body, key, first in sent:
        assert someone.add(path, body, key) == first
    assert tess.facts() == facts
    someone, path, _, key, _ = sent[5]
    assert someone.refuse(path, approval(register.small, reason="Iets anders"), CONFLICT, key) == OF_ANOTHER
    # Who sent it can send it again with another key, and a colleague hears that it is there.
    assert tess.add("/aanvragen", wish(one, year)) == sent[0][4]
    assert tess.refuse("/aanvragen", wish(one, year, 99), CONFLICT) == "Deze aanvraag is al ingediend."
    assert bo.refuse("/aanvragen", wish(one, year), CONFLICT) == "Deze aanvraag is al ingediend."


def stops_at(monkeypatch: pytest.MonkeyPatch, someone: Someone, kind: str, error: Exception, after: bool) -> None:
    """RegelHet gives no answer once, before or after recording a fact of this kind."""
    regelhet = someone.app.state.regelhet
    record = regelhet.record
    done = False

    def once(person: Any, key: Any, fact: str, *rest: Any) -> str:
        nonlocal done
        if fact == kind and not done:
            done = True
            if after:
                record(person, key, fact, *rest)
            raise error
        identifier: str = record(person, key, fact, *rest)
        return identifier

    monkeypatch.setattr(regelhet, "record", once)


@pytest.mark.parametrize("after", [False, True], ids=["before", "after"])
@pytest.mark.parametrize("kind", [sending.THE_CLAIM, REQUEST])
@pytest.mark.parametrize("same_key", [True, False], ids=["same key", "other key"])
def test_sending_again_finishes_what_stopped_halfway(
    tess: Someone, year: int, monkeypatch: pytest.MonkeyPatch, kind: str, after: bool, same_key: bool
) -> None:
    draft, key = tess.draft(), new_key()
    stops_at(monkeypatch, tess, kind, UnavailableError(), after)
    status, answer = tess.send("/aanvragen", wish(draft, year), key)
    assert (status, answer["detail"].startswith("Grip kreeg geen antwoord. Misschien")) == (503, True)
    recorded = kind == REQUEST and after
    assert (tess.request(draft) is not None) == recorded
    # It is locked until its request is there, and nobody throws it away.
    assert (tess.drafts().get(draft) or {}).get("vastgezet") is (None if recorded else True)
    first = tess.add("/aanvragen", wish(draft, year), key if same_key else new_key())
    assert first == tess.facts()[-1]["id"]
    assert kinds(tess, draft) == ["CLAIM", "AANVRAAG"]
    assert (tess.existing(draft)["bedrag"], draft in tess.drafts()) == (100_00, False)


def test_a_colleague_finishes_what_stopped_halfway(
    bo: Someone, tess: Someone, register: Register, year: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft = tess.draft()
    stops_at(monkeypatch, tess, REQUEST, UnavailableError(), after=False)
    assert tess.send("/aanvragen", wish(draft, year))[0] == 503
    for other in (wish(draft, year + 1), wish(draft, year, 99), wish(draft, year, opdrachtnemer=str(PROGRAMME))):
        assert bo.refuse("/aanvragen", other, CONFLICT) == sending.OTHERWISE
    unknown = wish(draft, year, ten_gunste_van=new_key())
    assert bo.refuse("/aanvragen", unknown) == "Deze collega bestaat niet."
    assert bo.drafts()[draft]["vastgezet"]
    bo.add("/aanvragen", wish(draft, year, ten_gunste_van=str(MEES)))
    request = bo.existing(draft)
    # It stays of who asked first. Neither decides on it, but for a mandate that allows an own request.
    assert (request["aanvrager_naam"], request["ten_gunste_van_naam"]) == ("Tess Team", "Mees Meelezer")
    assert {one["persoon"] for one in request["bevoegden"]} == {str(BO), str(TOON)}


def test_a_colleague_finishes_what_stopped_before_anything_was_recorded(
    bo: Someone, tess: Someone, year: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft = tess.draft()
    stops_at(monkeypatch, tess, sending.THE_CLAIM, UnavailableError(), after=False)
    assert tess.send("/aanvragen", wish(draft, year))[0] == 503
    assert bo.drafts()[draft]["vastgezet"]
    # Nothing was recorded, so it can say something else, and it is of the colleague.
    bo.add("/aanvragen", wish(draft, year, 99))
    request = bo.existing(draft)
    assert (request["aanvrager_naam"], request["bedrag"], request["toelichting_tekst"]) == ("Bo Beheer", 99, WHY)
    assert kinds(bo, draft) == ["CLAIM", "AANVRAAG"]


def test_finishing_asks_for_the_expense_as_it_is_now(
    bo: Someone, tess: Someone, year: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft = tess.draft()
    stops_at(monkeypatch, tess, REQUEST, UnavailableError(), after=False)
    assert tess.send("/aanvragen", wish(draft, year))[0] == 503
    root = tess.facts()[-1]["id"]
    again = {"onderdeel": "claim", "verwijst_naar": root, **bo.claim_content(year, 120_00, aanvrager=tess.id)}
    bo.add(f"/claims/{draft}/wijzigingen", again)
    assert tess.refuse("/aanvragen", wish(draft, year), CONFLICT) == sending.OTHERWISE
    tess.add("/aanvragen", wish(draft, year, 120_00, opdrachtnemer=str(PROGRAMME)))
    assert tess.existing(draft)["bedrag"] == 120_00


# What can never become a request leaves nothing behind


def continued(someone: Someone, before: set[str], old: str) -> str:
    """The new draft that took the place of an old one."""
    drafts = someone.drafts()
    [new] = drafts.keys() - before
    assert old not in drafts
    assert (drafts[new]["omschrijving"], drafts[new]["vastgezet"]) == ("Treinreis", False)
    with Session(someone.app.state.engine) as database:
        document = database.scalar(select(Draft.document).where(Draft.id == uuid.UUID(new)))
        assert document is not None
        assert text_of(document) == WHY
    return new


def test_a_claim_that_was_withdrawn_halfway_gives_a_new_draft(
    bo: Someone, tess: Someone, year: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft = tess.draft()
    before = set(tess.drafts())
    stops_at(monkeypatch, tess, REQUEST, UnavailableError(), after=False)
    assert tess.send("/aanvragen", wish(draft, year))[0] == 503
    bo.add(f"/claims/{draft}/intrekkingen", {"verwijst_naar": tess.facts()[-1]["id"], "bron": bo.text("bron")})
    assert tess.refuse("/aanvragen", wish(draft, year), CONFLICT) == sending.STARTED_AGAIN
    new = continued(tess, before, draft)
    assert tess.send("/aanvragen", wish(draft, year))[0] == 400
    tess.add("/aanvragen", wish(new, year))
    assert budget(bo, year) == (100_00, 0)


def test_an_expense_that_an_administrator_took_over_halfway_stays(
    bo: Someone, tess: Someone, year: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft = tess.draft()
    before = set(tess.drafts())
    stops_at(monkeypatch, tess, REQUEST, UnavailableError(), after=False)
    assert tess.send("/aanvragen", wish(draft, year))[0] == 503
    root = tess.facts()[-1]["id"]
    bo.add(f"/claims/{draft}/grondslagen", {**LETTER, "bedrag": 90_00, "bron": bo.text("bron")})
    assert tess.refuse("/aanvragen", wish(draft, year), CONFLICT) == sending.STARTED_AGAIN
    assert tess.client.delete(f"/api/v1/concepten/{continued(tess, before, draft)}").status_code == 204
    # It is one of the budget now, and an administrator can withdraw it.
    assert budget(bo, year) == (0, 90_00)
    bo.add(f"/claims/{draft}/intrekkingen", {"verwijst_naar": root, "bron": bo.text("bron")})
    assert budget(bo, year) == (0, 0)


def test_a_request_that_is_refused_after_its_claim_takes_the_claim_back(
    bo: Someone, tess: Someone, year: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft = tess.draft()
    before = set(tess.drafts())
    stops_at(monkeypatch, tess, REQUEST, RefusedError("invented", "is_aan_te_vragen"), after=False)
    status, answer = tess.send("/aanvragen", wish(draft, year))
    assert (status, answer["detail"]) == (CONFLICT, sending.STARTED_AGAIN)
    assert kinds(tess, draft) == ["CLAIM", "INTREKKING"]
    assert budget(bo, year) == (0, 0)
    continued(tess, before, draft)


def test_taking_the_claim_back_can_stop_halfway_too(
    bo: Someone, tess: Someone, year: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft = tess.draft()
    before = set(tess.drafts())
    with monkeypatch.context() as patch:
        stops_at(patch, tess, REQUEST, RefusedError("invented", "is_aan_te_vragen"), after=False)
        stops_at(patch, tess, sending.WITHDRAWAL, UnavailableError(), after=True)
        assert tess.send("/aanvragen", wish(draft, year))[0] == 503
    assert tess.drafts()[draft]["vastgezet"]
    assert tess.refuse("/aanvragen", wish(draft, year), CONFLICT) == sending.STARTED_AGAIN
    continued(tess, before, draft)
    assert budget(bo, year) == (0, 0)


def test_an_identifier_that_already_has_another_text_gives_a_new_draft(bo: Someone, tess: Someone, year: int) -> None:
    draft = tess.draft()
    before = set(tess.drafts())
    bo.add("/teksten", {"soort": "bron", "inhoud": "Verzonnen"}, draft)
    assert tess.refuse("/aanvragen", wish(draft, year), CONFLICT) == sending.STARTED_AGAIN
    tess.add("/aanvragen", wish(continued(tess, before, draft), year))


def test_a_claim_that_is_refused_gives_the_draft_back(tess: Someone, year: int) -> None:
    why = f"Alleen hier: {uuid.uuid4()}"
    draft = tess.draft(why=why)

    def kept() -> set[str]:
        with Session(tess.app.state.engine) as database:
            of_draft = (TypedText.id == uuid.UUID(draft)) | (TypedText.content == why)
            return set(database.scalars(select(TypedText.kind).where(of_draft)))

    said = tess.refuse("/aanvragen", wish(draft, year, -1))
    assert said == f"De schatting is lager dan nul of te hoog, of er ontbreekt iets. {NOTHING}"
    assert tess.refuse("/aanvragen", wish(draft, year, betaald_uit=str(uuid.uuid4()))).startswith("Alleen een uitgave")
    assert not tess.drafts()[draft]["vastgezet"]
    # No fact names a text of it, so nothing is left when someone throws the draft away.
    assert kept() == set()
    tess.add("/aanvragen", wish(draft, year))
    assert kept() == {"claim", "toelichting"}


def test_a_key_of_another_request_gives_the_draft_back(tess: Someone, year: int) -> None:
    one, other, key = tess.draft(), tess.draft("Hotel"), new_key()
    tess.add("/aanvragen", wish(one, year), key)
    assert tess.refuse("/aanvragen", wish(other, year), CONFLICT, key) == OF_ANOTHER
    assert not tess.drafts()[other]["vastgezet"]


# What Grip checks before it fixes the text


@pytest.mark.parametrize(
    ("field", "said"),
    [
        ("opdrachtnemer", "Deze opdrachtnemer bestaat niet."),
        ("ten_gunste_van", "Deze collega bestaat niet."),
        ("begrotingsregel", "Deze begrotingsregel staat niet in de planning van dit jaar."),
    ],
)
def test_an_identifier_of_nothing_leaves_the_draft_open(tess: Someone, year: int, field: str, said: str) -> None:
    draft = tess.draft()
    assert tess.refuse("/aanvragen", {**wish(draft, year), field: str(uuid.uuid4())}) == said
    assert not tess.drafts()[draft]["vastgezet"]


def test_a_request_needs_a_draft_with_something_to_read(tess: Someone, year: int) -> None:
    assert tess.send("/aanvragen", wish(str(uuid.uuid4()), year))[0] == 400
    empty = tess.add("/concepten", {"omschrijving": "Leeg"})
    assert tess.refuse("/aanvragen", wish(empty, year)).startswith("Schrijf eerst een toelichting.")


@pytest.mark.parametrize("field", wish("", 0))
def test_what_nobody_knows_is_sent_as_unknown(tess: Someone, year: int, field: str) -> None:
    """RegelHet takes a field that is missing for nobody, and who benefits could then decide."""
    draft = tess.draft()
    body = wish(draft, year)
    del body[field]
    assert tess.refuse("/aanvragen", body) == f"Het verzoek klopt niet. Kijk naar: {field}."
    assert not tess.drafts()[draft]["vastgezet"]


def test_an_administrator_still_names_everyone_on_a_claim(bo: Someone, year: int) -> None:
    for field in ("opdrachtnemer", "budgethouder"):
        assert field in bo.refuse("/claims", bo.claim(year, 100, **{field: None}))


def test_two_people_who_send_the_same_draft_make_one_request(bo: Someone, tess: Someone, year: int) -> None:
    draft = tess.draft()
    with ThreadPoolExecutor() as threads:
        answers = list(threads.map(lambda one: one.send("/aanvragen", wish(draft, year)), (bo, tess)))
    assert sorted(status for status, _ in answers) in ([201, 409], [201, 503])
    assert {answer["detail"] for _, answer in answers if "detail" in answer} <= {BUSY, sending.SENT_ALREADY}
    assert kinds(tess, draft) == ["CLAIM", "AANVRAAG"]


# Who decides


def test_only_someone_with_a_mandate_gets_a_request(bo: Someone, tess: Someone, year: int) -> None:
    large = tess.ask(year, 500_01)
    path = f"/aanvragen/{large}/toewijzingen"
    for person in (MEES, ZITA, TESS):
        assert bo.refuse(path, {"beslisser": str(person)}) == NOT_AUTHORISED
    assert bo.refuse(path, {"beslisser": str(uuid.uuid4())}) == "Deze persoon bestaat niet."
    exactly = tess.ask(year, 500_00)
    bo.assign(exactly, MEES)
    assert mees_decides(bo, exactly)


def mees_decides(someone: Someone, claim: str) -> bool:
    return bool(someone.existing(claim)["beslisser"] == str(MEES))


def test_only_who_was_assigned_decides(
    everyone: Everyone, bo: Someone, tess: Someone, mees: Someone, register: Register, year: int
) -> None:
    claim = tess.ask(year)
    path = f"/aanvragen/{claim}/goedkeuringen"
    only = f"Alleen wie de aanvraag kreeg toegewezen, beslist erover. {NOTHING}"
    assert mees.refuse(path, approval(register.small)) == only
    bo.assign(claim, MEES)
    assert bo.refuse(path, approval(register.without_maximum)) == only
    # With the mandate of someone else.
    assert mees.refuse(path, approval(register.without_maximum)) == NOT_AUTHORISED
    assert mees.refuse(path, approval(str(uuid.uuid4()))) == NOT_AUTHORISED
    bo.assign(claim, BO)
    assert mees.refuse(path, approval(register.small)) == only
    bo.add(path, approval(register.without_maximum))


def test_an_own_request_takes_a_mandate_that_allows_it(bo: Someone, everyone: Everyone, year: int) -> None:
    toon = everyone[TOON]
    of_toon, of_bo = toon.ask(year), bo.ask(year)
    assert {one["persoon"] for one in bo.existing(of_toon)["bevoegden"]} == {str(BO), str(MEES)}
    assert bo.refuse(f"/aanvragen/{of_toon}/toewijzingen", {"beslisser": str(TOON)}) == NOT_AUTHORISED
    bo.assign(of_bo, BO)
    [mandate] = [one["mandaat"] for one in bo.existing(of_bo)["bevoegden"] if one["persoon"] == str(BO)]
    bo.add(f"/aanvragen/{of_bo}/goedkeuringen", approval(mandate))
    assert bo.existing(of_bo)["besluit"]["eigen_aanvraag"] is True


def test_who_benefits_never_decides(bo: Someone, tess: Someone, year: int) -> None:
    claim = tess.ask(year, ten_gunste_van=str(BO))
    assert {one["persoon"] for one in bo.existing(claim)["bevoegden"]} == {str(MEES), str(TOON)}
    assert bo.refuse(f"/aanvragen/{claim}/toewijzingen", {"beslisser": str(BO)}) == NOT_AUTHORISED


def test_an_amount_that_changed_in_between_is_not_approved(
    bo: Someone, tess: Someone, mees: Someone, register: Register, year: int
) -> None:
    claim = tess.ask(year)
    root = next(gram["id"] for gram in tess.facts() if gram["fields"].get("claim") == claim)
    bo.assign(claim, MEES)
    content = bo.claim_content(year, 110_00, aanvrager=tess.id)
    bo.add(f"/claims/{claim}/wijzigingen", {"onderdeel": "claim", "verwijst_naar": root, **content})
    path = f"/aanvragen/{claim}/goedkeuringen"
    assert mees.refuse(path, approval(register.small)).startswith("Het bedrag van de aanvraag is intussen veranderd.")
    mees.add(path, approval(register.small, 110_00))


@pytest.mark.parametrize("part", ["mandaten", "functievervullingen"])
def test_a_mandate_that_ended_after_the_assignment_decides_nothing(
    bo: Someone, tess: Someone, register: Register, year: int, part: str
) -> None:
    function = bo.text("functie", "Teamleider")
    held = {
        "mandaten": bo.held("/mandaten", bo.mandate(functie=function)),
        "functievervullingen": bo.held("/functievervullingen", bo.holding(functie=function, persoon=str(BO))),
    }
    mandate = held["mandaten"].split("/")[-1]
    claim = tess.ask(year)
    bo.assign(claim, BO)
    bo.add(f"{held[part]}/beeindigingen", {"laatste_dag": "2027-02-28", "bron": bo.text("bron")})
    for kind, body in (("goedkeuringen", approval(mandate)), ("afwijzingen", rejection(mandate))):
        assert bo.refuse(f"/aanvragen/{claim}/{kind}", body) == NOT_AUTHORISED
    bo.add(f"/aanvragen/{claim}/goedkeuringen", approval(register.without_maximum))


def test_an_approval_with_a_shortfall_needs_a_reason(
    bo: Someone, tess: Someone, mees: Someone, register: Register, year: int
) -> None:
    bo.recorded_claim(year, 950_00)
    claim = tess.ask(year)
    bo.assign(claim, MEES)
    path = f"/aanvragen/{claim}/goedkeuringen"
    said = mees.refuse(path, approval(register.small))
    assert said == f"Er is een tekort in dit jaar. Geef een reden bij de goedkeuring. {NOTHING}"
    for empty in ("", "  ", "\u200b"):
        assert mees.refuse(path, approval(register.small, reason=empty)).endswith("Kijk naar: reden_tekst.")
    mees.add(path, approval(register.small, reason="Het kan niet later"))
    given = bo.get(f"/begrotingen/{year}")
    [reason] = given["redenen"]
    assert (reason["claim"], reason["toelichting"], given["reden_ontbreekt"]) == (claim, "Het kan niet later", False)


def test_a_reason_stays_only_with_its_decision(
    tess: Someone, bo: Someone, mees: Someone, register: Register, year: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    reason, key = f"Alleen hier: {uuid.uuid4()}", new_key()
    claim = tess.ask(year)
    path = f"/aanvragen/{claim}/afwijzingen"

    def kept() -> int:
        with Session(tess.app.state.engine) as database:
            return len(database.scalars(select(TypedText.id).where(TypedText.content == reason)).all())

    # Nobody was assigned, so RegelHet refuses it.
    mees.refuse(path, rejection(register.small, reason), 400, key)
    assert kept() == 0
    bo.assign(claim, MEES)
    # It can have been recorded, so the text has to stay.
    with monkeypatch.context() as patch:
        stops_at(patch, mees, REJECTION, UnavailableError(), after=False)
        assert mees.send(path, rejection(register.small, reason), key)[0] == 503
    assert kept() == 1
    # Now RegelHet says that nothing was recorded.
    mees.refuse(path, rejection(new_key(), reason), 400, key)
    assert kept() == 0
    mees.add(path, rejection(register.small, reason), key)
    assert (kept(), mees.existing(claim)["besluit"]["reden_tekst"]) == (1, reason)
    # With the key of this decision for another one, its text stays.
    other = tess.ask(year)
    bo.assign(other, MEES)
    assert (
        mees.refuse(f"/aanvragen/{other}/afwijzingen", rejection(register.small, reason), CONFLICT, key) == OF_ANOTHER
    )
    assert (kept(), mees.existing(claim)["besluit"]["reden_tekst"]) == (1, reason)


def test_a_key_that_was_used_for_something_else_leaves_no_reason(
    tess: Someone, bo: Someone, register: Register, year: int
) -> None:
    reason, key = f"Alleen hier: {uuid.uuid4()}", new_key()
    claim = tess.ask(year)
    bo.add(f"/aanvragen/{claim}/toewijzingen", {"beslisser": str(BO)}, key)
    path = f"/aanvragen/{claim}/afwijzingen"
    assert bo.refuse(path, rejection(register.without_maximum, reason), CONFLICT, key) == OF_ANOTHER
    with Session(bo.app.state.engine) as database:
        assert database.scalar(select(TypedText.id).where(TypedText.content == reason)) is None


# Who sees the amount


def test_the_list_holds_no_connection_while_regelhet_works(
    everyone: Everyone, tess: Someone, year: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    tess.ask(year)
    regelhet, pool = tess.app.state.regelhet, tess.app.state.engine.pool
    held: dict[str, int] = {}

    def watch(name: str) -> None:
        answer = getattr(regelhet, name)

        def ask(*rest: Any) -> Any:
            held[name] = pool.checkedout()
            return answer(*rest)

        monkeypatch.setattr(regelhet, name, ask)

    for name in ("requests", "chronicle", "overview"):
        watch(name)
    # Toon does not read every class, so this asks for the whole year too.
    assert everyone[TOON].get("/aanvragen")
    assert held == {"requests": 0, "chronicle": 0, "overview": 0}


def test_who_may_not_read_the_amount_gets_no_request(
    everyone: Everyone, bo: Someone, tess: Someone, register: Register, year: int
) -> None:
    toon = everyone[TOON]
    claim, later = tess.ask(year), tess.ask(year)
    bo.assign(claim, TOON)
    # From now on every amount of the year shows what one function costs.
    line = bo.line(year, 200_00, functie=True)
    bo.add("/begrotingsregels", line)
    bo.recorded_claim(year, 50_00, begrotingsregel=line["begrotingsregel"])
    assert "bedrag" not in toon.existing(claim)
    refused = toon.refuse(f"/aanvragen/{claim}/afwijzingen", rejection(register.small))
    assert refused == "Je mag het bedrag van deze aanvraag niet zien, en dus niet beslissen."
    refused = bo.refuse(f"/aanvragen/{later}/toewijzingen", {"beslisser": str(TOON)})
    assert refused == "Deze persoon mag het bedrag van deze aanvraag niet zien, en kan dus niet beslissen."
    bo.assign(claim, MEES)


def test_who_benefits_is_for_who_judges_it(everyone: Everyone, bo: Someone, tess: Someone, year: int) -> None:
    claims = {tess.ask(year, ten_gunste_van=str(ZITA)): "Zita Meelezer", tess.ask(year): None}

    def readers(claim: str) -> set[uuid.UUID]:
        found = {person: one.existing(claim) for person, one in everyone.items()}
        assert all(request.keys() & WHO_BENEFITS in (set(), set(WHO_BENEFITS)) for request in found.values())
        return {person for person, request in found.items() if "ten_gunste_van" in request}

    for claim, name in claims.items():
        assert bo.existing(claim)["ten_gunste_van_naam"] == name
        assert readers(claim) == {BO, TESS, MEES}
        # Toon sees only totals.
        bo.assign(claim, TOON)
        assert everyone[TOON].existing(claim)["ten_gunste_van_naam"] == name
        assert readers(claim) == {BO, TESS, MEES, TOON}
        bo.assign(claim, BO)
        assert readers(claim) == {BO, TESS, MEES}


def test_nobody_learns_from_who_may_decide_who_benefits(
    everyone: Everyone, bo: Someone, tess: Someone, mees: Someone, register: Register, year: int
) -> None:
    """Every role and level of the example, for a request that Bo benefits from and one that nobody does."""
    of_bo, of_nobody = tess.ask(year, ten_gunste_van=str(BO)), tess.ask(year)

    def readers(claim: str) -> set[uuid.UUID]:
        return {person for person, one in everyone.items() if "bevoegden" in one.existing(claim)}

    def alike(*people: uuid.UUID) -> None:
        for person in people:
            rows = [everyone[person].existing(claim) for claim in (of_bo, of_nobody)]
            for row in rows:
                assert uuid.UUID(row.pop("claim")) != uuid.UUID(row.pop("toelichting"))
                assert (row.keys() & WHO_BENEFITS == set()) == (person in (TOON, ZITA))
                for name in WHO_BENEFITS:
                    row.pop(name, None)
            assert rows[0] == rows[1]

    assert [len(bo.existing(claim)["bevoegden"]) for claim in (of_bo, of_nobody)] == [2, 3]
    assert readers(of_bo) == readers(of_nobody) == {BO}
    alike(TESS, TOON, MEES, ZITA)
    for claim in (of_bo, of_nobody):
        bo.assign(claim, TOON)
    assert readers(of_bo) == readers(of_nobody) == {BO, TOON}
    alike(TESS, MEES, ZITA)
    for claim in (of_bo, of_nobody):
        bo.assign(claim, MEES)
    assert readers(of_bo) == readers(of_nobody) == {BO, MEES}
    alike(TESS, TOON, ZITA)
    for claim in (of_bo, of_nobody):
        mees.add(f"/aanvragen/{claim}/afwijzingen", rejection(register.small))
    assert readers(of_bo) == readers(of_nobody) == {BO, MEES}
    for one in (tess, everyone[TOON], everyone[ZITA]):
        assert [one.existing(claim)["stand"] for claim in (of_bo, of_nobody)] == ["afgewezen", "afgewezen"]


def test_an_amount_above_a_maximum_leaves_no_trace_for_others(everyone: Everyone, tess: Someone, year: int) -> None:
    function = everyone[BO].line(year, 200_00, functie=True)
    everyone[BO].add("/begrotingsregels", function)
    # Mees and Toon decide up to 500 euro.
    claims = [tess.ask(year, amount, begrotingsregel=function["begrotingsregel"]) for amount in (500_00, 500_01)]
    assert [len(everyone[BO].existing(claim)["bevoegden"]) for claim in claims] == [3, 1]
    for person in (TOON, ZITA):
        rows = [everyone[person].existing(claim) for claim in claims]
        assert not any(row.keys() & {"bedrag", "bevoegden"} for row in rows)
        assert rows[0].keys() == rows[1].keys()


def test_someone_without_a_role_gets_no_request(bo: Someone, tess: Someone, register: Register, year: int) -> None:
    former = uuid.uuid4()
    with Session(bo.app.state.engine) as database, database.begin():
        database.add(Person(id=former, name="Fenna Vertrokken"))
    held = bo.held("/functievervullingen", bo.holding(functie=register.director, persoon=str(former)))
    claim = tess.ask(year)
    assert str(former) in {one["persoon"] for one in bo.existing(claim)["bevoegden"]}
    assert bo.refuse(f"/aanvragen/{claim}/toewijzingen", {"beslisser": str(former)}).startswith("Deze persoon mag het")
    bo.add(f"{held}/intrekkingen", {"bron": bo.text("bron")})


@pytest.mark.parametrize("case", ["function", "other line", "no line", "rejected function", "moved from function"])
def test_a_request_shows_nobody_more_than_the_overview_does(
    everyone: Everyone, bo: Someone, tess: Someone, mees: Someone, register: Register, year: int, case: str
) -> None:
    function = bo.line(year, 200_00, functie=True, begrotingsregel=bo.text("begrotingsregel", "Beleidsmedewerker"))
    other = bo.line(year, 100_00)
    for line in (function, other):
        bo.add("/begrotingsregels", line)
    line = {"other line": other["begrotingsregel"], "no line": None}.get(case, function["begrotingsregel"])
    parts = {"begrotingsregel": line, "opdrachtnemer": str(PROGRAMME), "ten_gunste_van": str(ZITA)}
    claim = tess.ask(year, 77_01, "Inhuur", **parts)
    if case == "moved from function":
        root = next(gram["id"] for gram in tess.facts() if gram["fields"].get("claim") == claim)
        content = bo.claim_content(year, 77_01, aanvrager=tess.id)
        bo.add(f"/claims/{claim}/wijzigingen", {"onderdeel": "claim", "verwijst_naar": root, **content})
    bo.assign(claim, MEES)
    whole = bo.existing(claim)
    secret = {"omschrijving", "toelichting_tekst", "opdrachtnemer", "opdrachtnemer_naam", "begrotingsregel_naam"}
    secret |= {"begrotingsregel", *WHO_BENEFITS}
    overviews = {
        person: {row["claim"]: row for row in one.get(f"/begrotingen/{year}/claims")}
        for person, one in everyone.items()
    }
    if case == "rejected function":
        mees.add(f"/aanvragen/{claim}/afwijzingen", rejection(register.small, "Te duur voor deze functie"))
        whole = bo.existing(claim)
    seen = {person: one.existing(claim) for person, one in everyone.items()}
    for person, found in seen.items():
        both = {**whole, **found, "wacht_op_jou": whole["wacht_op_jou"]}
        if whole["besluit"] is not None:
            both["besluit"] = whole["besluit"] | found["besluit"]
        assert both == whole
        shown = overviews[person][claim]
        same = {"bedrag", "omschrijving", "opdrachtnemer", "opdrachtnemer_naam"}
        if case != "moved from function":
            same.add("begrotingsregel")
        assert {name for name in same if name in found} == {name for name in same if name in shown}
    hidden = {person: whole.keys() - found.keys() for person, found in seen.items()}
    # Mees decides, and nobody else but Bo reads who may.
    assert (hidden[TESS], hidden[MEES]) == ({"bevoegden"}, set())
    if case in ("function", "rejected function"):
        assert hidden[ZITA] == hidden[TOON] == secret | {"bedrag", "bevoegden"}
    elif case == "moved from function":
        assert hidden[ZITA] == hidden[TOON] == secret | {"bevoegden"}
    else:
        assert hidden[ZITA] == hidden[TOON] == {"bevoegden", *WHO_BENEFITS}
    if case == "rejected function":
        assert "reden_tekst" in seen[TESS]["besluit"]
        for person in (ZITA, TOON):
            assert "Te duur" not in str(seen[person])
        assert ("beschikbaar" in seen[ZITA]["besluit"], "beschikbaar" in seen[TOON]["besluit"]) == (True, False)


def test_the_answer_gives_every_field_its_own_data_class() -> None:
    others = NeverAboutAFunction(lines=frozenset({"R-1"}), claims=frozenset({"C-1"}), reasons=frozenset({"RE-1"}))
    part = requests_part(others)
    row = {"claim": "C-1", "begrotingsregel": "R-1", "betaald_uit": "C-1", "reden": "RE-1"}
    quiet = Situation(single_function_line=False, function_claims=frozenset(), function_amounts=frozenset())
    models = [(ExpenseRequest, part), (Authorised, part.fields["bevoegden"]), (Decision, part.fields["besluit"])]
    for model, its_part in models:
        assert isinstance(its_part, Part)
        assert model.model_fields.keys() == its_part.fields.keys()
        for name, given in its_part.fields.items():
            if isinstance(given, Part):
                given = DataClass.BASIC
            assert declared(model, name) == (given if isinstance(given, DataClass) else given(quiet, row)), name


@pytest.mark.parametrize("access", EVERY_ACCESS, ids=called)
def test_who_may_do_what_with_a_request(everyone: Everyone, access: Access) -> None:
    if access not in PERSON:
        pytest.skip("nobody of the example has this one")
    someone = everyone[uuid.UUID(PERSON[access])]
    nothing = new_key()
    writes = {
        "/aanvragen": Permission.REQUEST_EXPENSE,
        f"/aanvragen/{nothing}/intrekkingen": Permission.REQUEST_EXPENSE,
        f"/aanvragen/{nothing}/toewijzingen": Permission.RECORD_BUDGET,
        f"/aanvragen/{nothing}/goedkeuringen": Permission.DECIDE_REQUEST,
        f"/aanvragen/{nothing}/afwijzingen": Permission.DECIDE_REQUEST,
    }
    for path, permission in writes.items():
        status, _ = someone.send(path, {})
        allowed = {400, 404}
        assert status in (allowed if may_do([access], permission) else {403}), path
    assert all(Permission.DECIDE_REQUEST in permissions for permissions in ALLOWED.values())
    colleagues = someone.client.get("/api/v1/aanvragen/collegas")
    assert colleagues.status_code == (200 if may_do([access], Permission.REQUEST_EXPENSE) else 403)


# Taking it back


def test_who_asked_takes_a_request_back_until_it_is_decided(
    bo: Someone, tess: Someone, mees: Someone, register: Register, year: int
) -> None:
    claim, decided = tess.ask(year), tess.ask(year, 10_00)
    for one in (claim, decided):
        bo.assign(one, MEES)
    path = f"/aanvragen/{claim}"
    assert bo.refuse(f"{path}/intrekkingen", None) == "Alleen wie de uitgave aanvroeg, trekt de aanvraag in."
    tess.add(f"{path}/intrekkingen", None)
    assert tess.request(claim) is None
    assert claim not in tess.drafts()
    assert budget(bo, year) == (10_00, 0)
    assert tess.refuse(f"{path}/intrekkingen", None, CONFLICT) == GONE
    assert bo.refuse(f"{path}/toewijzingen", {"beslisser": str(BO)}, CONFLICT) == GONE
    assert mees.refuse(f"{path}/afwijzingen", rejection(register.small), CONFLICT) == GONE
    path = f"/aanvragen/{decided}"
    mees.add(f"{path}/goedkeuringen", approval(register.small, 10_00))
    assert tess.refuse(f"{path}/intrekkingen", None, CONFLICT) == DECIDED
    assert bo.refuse(f"{path}/toewijzingen", {"beslisser": str(BO)}, CONFLICT) == DECIDED


def test_taking_a_request_back_leaves_what_an_administrator_recorded(
    bo: Someone, tess: Someone, mees: Someone, register: Register, year: int
) -> None:
    claim, key = tess.ask(year), new_key()
    path = f"/claims/{claim}/grondslagen"
    letter_of = {**LETTER, "bedrag": 90_00, "bron": bo.text("bron")}
    assert bo.refuse(path, letter_of) == (
        "Over deze aanvraag is nog niet beslist. Beslis eerst, of trek de aanvraag in. Er is niets vastgelegd."
    )
    bo.assign(claim, MEES)
    approved = mees.add(f"/aanvragen/{claim}/goedkeuringen", approval(register.small))
    letter = bo.add(path, letter_of)
    bo.add(f"/claims/{claim}/intrekkingen", {"verwijst_naar": approved, "bron": bo.text("bron")})
    assert mees.refuse(f"/aanvragen/{claim}/afwijzingen", rejection(register.small)) == (
        "Deze uitgave is al toegezegd of opgedragen. Trek dat eerst in. Er is niets vastgelegd."
    )
    first = tess.add(f"/aanvragen/{claim}/intrekkingen", None, key)
    assert tess.request(claim) is None
    assert budget(bo, year) == (0, 90_00)
    bo.add(f"/claims/{claim}/intrekkingen", {"verwijst_naar": letter, "bron": bo.text("bron")})
    # Without the letter it would have been about the claim.
    assert tess.add(f"/aanvragen/{claim}/intrekkingen", None, key) == first
    assert claim not in tess.drafts()


def test_a_claim_that_nobody_asked_for_is_no_request(bo: Someone, year: int) -> None:
    claim = bo.recorded_claim(year, 100).split("/")[-1]
    for one in (claim, new_key()):
        for part, body in (("toewijzingen", {"beslisser": str(MEES)}), ("intrekkingen", None)):
            assert bo.refuse(f"/aanvragen/{one}/{part}", body, NOT_FOUND) == "Deze aanvraag bestaat niet."


# At the same moment


def at_once(*writes: tuple[Someone, str, object]) -> list[int]:
    """Send these together, and again until each has a definite answer, as a screen does."""

    def send(write: tuple[Someone, str, object]) -> int:
        someone, path, body = write
        key = new_key()
        while (status := someone.send(path, body, key)[0]) == 503:
            continue
        return status

    with ThreadPoolExecutor() as threads:
        return list(threads.map(send, writes))


def test_two_decisions_at_the_same_moment_make_one(
    bo: Someone, tess: Someone, mees: Someone, register: Register, year: int
) -> None:
    other = Someone(TestClient(mees.app, base_url="https://grip.example"), MEES)
    for _ in range(5):
        claim = tess.ask(year, 10_00)
        bo.assign(claim, MEES)
        path = f"/aanvragen/{claim}"
        answers = at_once(
            (mees, f"{path}/goedkeuringen", approval(register.small, 10_00)),
            (other, f"{path}/afwijzingen", rejection(register.small)),
        )
        assert sorted(answers) == [201, 409]
        [decision] = {"GOEDKEURING", "AFWIJZING"} & set(kinds(bo, claim))
        assert (decision == "GOEDKEURING") == (answers[0] == 201)


def test_a_request_is_not_taken_back_and_approved_at_the_same_moment(
    bo: Someone, tess: Someone, mees: Someone, register: Register, year: int
) -> None:
    for _ in range(5):
        claim = tess.ask(year, 10_00)
        bo.assign(claim, MEES)
        path = f"/aanvragen/{claim}"
        writes = (mees, f"{path}/goedkeuringen", approval(register.small, 10_00)), (tess, f"{path}/intrekkingen", None)
        assert sorted(at_once(*writes)) == [201, 409]
        assert len({"GOEDKEURING", "INTREKKING"} & set(kinds(bo, claim))) == 1


# A decision keeps its mandate


@pytest.fixture
def own_register(bo: Someone) -> dict[str, str]:
    """Bo in another function, with the paths to withdraw it by."""
    function = bo.text("functie", "Teamleider")
    return {
        "mandate": bo.held("/mandaten", bo.mandate(functie=function)),
        "holding": bo.held("/functievervullingen", bo.holding(functie=function, persoon=str(BO))),
        "other": bo.held("/functievervullingen", bo.holding(functie=function, persoon=str(ZITA))),
        "later": bo.held("/functievervullingen", bo.holding(functie=function, persoon=str(BO), vanaf="2027-03-02")),
    }


@pytest.mark.parametrize("kind", ["goedkeuringen", "afwijzingen"])
def test_what_a_decision_rests_on_is_ended_and_not_withdrawn(
    bo: Someone, tess: Someone, own_register: dict[str, str], year: int, kind: str
) -> None:
    claim, source = tess.ask(year), {"bron": bo.text("bron")}
    bo.assign(claim, BO)
    mandate = own_register["mandate"].split("/")[-1]
    body = approval(mandate) if kind == "goedkeuringen" else rejection(mandate)
    bo.add(f"/aanvragen/{claim}/{kind}", body)
    said = bo.refuse(f"{own_register['mandate']}/intrekkingen", source, CONFLICT)
    assert said == "Met dit mandaat is al beslist. Leg een laatste dag vast in plaats van intrekken."
    said = bo.refuse(f"{own_register['holding']}/intrekkingen", source, CONFLICT)
    assert said == ("Deze persoon heeft in deze functie al beslist. Leg een laatste dag vast in plaats van intrekken.")
    # Of someone else, or of a day after the decision.
    for free in ("other", "later"):
        bo.add(f"{own_register[free]}/intrekkingen", source)
    for held in ("mandate", "holding"):
        bo.add(f"{own_register[held]}/beeindigingen", {"laatste_dag": "2027-03-01", **source})
    if kind == "goedkeuringen":
        decided = next(gram["id"] for gram in reversed(bo.facts()) if kind_of(gram) == APPROVAL)
        bo.add(f"/claims/{claim}/intrekkingen", {"verwijst_naar": decided, **source})
        for held in ("mandate", "holding"):
            bo.add(f"{own_register[held]}/intrekkingen", source)
        assert bo.existing(claim)["stand"] == "wacht_op_besluit"


def test_a_mandate_is_not_withdrawn_from_under_a_decision_of_the_same_moment(
    bo: Someone, tess: Someone, year: int
) -> None:
    other = Someone(TestClient(bo.app, base_url="https://grip.example"), BO)
    function, source = bo.text("functie", "Teamleider"), {"bron": bo.text("bron")}
    bo.held("/functievervullingen", bo.holding(functie=function, persoon=str(BO)))
    for _ in range(5):
        held = bo.held("/mandaten", bo.mandate(functie=function))
        claim = tess.ask(year, 10_00)
        bo.assign(claim, BO)
        answers = at_once(
            (bo, f"/aanvragen/{claim}/goedkeuringen", approval(held.split("/")[-1], 10_00)),
            (other, f"{held}/intrekkingen", source),
        )
        # Whoever is second is refused.
        assert answers in ([201, 409], [400, 201])


# Names


def test_a_name_that_was_erased_is_null(
    bo: Someone, tess: Someone, mees: Someone, register: Register, year: int
) -> None:
    line = bo.line(year)
    bo.add("/begrotingsregels", line)
    claim = tess.ask(year, begrotingsregel=line["begrotingsregel"], ten_gunste_van=str(ZITA))
    bo.assign(claim, MEES)
    mees.add(f"/aanvragen/{claim}/afwijzingen", rejection(register.small))
    request = bo.existing(claim)
    people = {TESS: "Tess Team", MEES: "Mees Meelezer", ZITA: "Zita Meelezer"}
    texts = [claim, request["toelichting"], line["begrotingsregel"], request["besluit"]["reden"]]
    bo.change(
        update(TypedText).where(TypedText.id.in_(map(uuid.UUID, map(str, texts)))).values(content=None),
        update(Person).where(Person.id.in_(people)).values(name=None),
    )
    try:
        erased = bo.existing(claim)
        assert {one["id"]: one["naam"] for one in tess.get("/aanvragen/collegas")}[mees.id] is None
    finally:
        bo.change(*(update(Person).where(Person.id == person).values(name=name) for person, name in people.items()))
    names = {name for name in erased if name.endswith(("_naam", "_tekst"))} | {"omschrijving"}
    assert {name for name in names if erased[name] is None} == names
    assert erased["besluit"] == {**request["besluit"], "beslisser_naam": None, "reden_tekst": None}
    assert {**erased, **request} == request


def test_the_colleagues_are_the_people_with_a_role(bo: Someone, tess: Someone) -> None:
    gone, nobody = uuid.uuid4(), uuid.uuid4()
    with Session(bo.app.state.engine) as database, database.begin():
        for person in (gone, nobody):
            database.add(Person(id=person, name="Verzonnen"))
        database.flush()
        role = {"role": READS_ALL.role, "level": READS_ALL.level, "organisation_id": PROGRAMME}
        database.add(RoleGrant(person_id=gone, granted_until=date(2027, 1, 2), granted_from=date(2027, 1, 1), **role))
    assert tess.get("/aanvragen/collegas") == [
        {"id": str(person), "naam": name}
        for person, name in (
            (BO, "Bo Beheer"),
            (MEES, "Mees Meelezer"),
            (TESS, "Tess Team"),
            (TOON, "Toon Totaal"),
            (ZITA, "Zita Meelezer"),
        )
    ]


def test_everything_that_a_request_records_is_seen_as_withdrawn_with_it(
    bo: Someone, tess: Someone, mees: Someone, register: Register, year: int
) -> None:
    claim = tess.ask(year)
    bo.assign(claim, MEES)
    mees.add(f"/aanvragen/{claim}/afwijzingen", rejection(register.small))
    grams = bo.facts()[-4:]
    gone = withdrawn(bo.facts())
    assert [kind_of(gram) for gram in grams] == [sending.THE_CLAIM, REQUEST, ASSIGNMENT, REJECTION]
    assert {gram["id"] for gram in grams} <= gone


def test_a_decision_without_figures_is_still_a_decision(
    bo: Someone, tess: Someone, mees: Someone, register: Register, year: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    claim = tess.ask(year)
    bo.assign(claim, MEES)
    mees.add(f"/aanvragen/{claim}/afwijzingen", rejection(register.small))
    regelhet = bo.app.state.regelhet
    given = [{**one, "besluit": None} for one in regelhet.requests()]
    monkeypatch.setattr(regelhet, "requests", lambda: given)
    found = mees.existing(claim)
    assert (found["stand"], found["besluit"], found["wacht_op_jou"]) == ("afgewezen", None, False)


def test_someone_with_only_totals_asks_and_sees_the_own_request(everyone: Everyone, bo: Someone, year: int) -> None:
    toon = everyone[TOON]
    assert PERSON[TOTALS] == toon.id
    claim = toon.ask(year)
    assert (toon.existing(claim)["bedrag"], toon.existing(claim)["omschrijving"]) == (100_00, "Treinreis")
