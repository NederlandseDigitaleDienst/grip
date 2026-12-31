"""How a request becomes a fact (GDR 0027).

The regulation refuses a fact that is incomplete or impossible. What it cannot see is checked here first: whether an
identifier belongs to something that Grip knows, and whether RegelHet still has room.
"""

import re
import unicodedata
import uuid
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import Depends, Header, HTTPException, Request
from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from grip.access import DataClass, Permission
from grip.access.routes import Requires
from grip.answers import Answer
from grip.db import Database
from grip.db.models import Organisation, Person, RoleGrant, TypedText
from grip.history import Gram, threads
from grip.regelhet.client import RegelHet
from grip.regelhet.errors import KeyReusedError, OccupiedError
from grip.sessions import SignedIn

RECORDS = Depends(Requires(Permission.RECORD_BUDGET))
type Writer = Annotated[SignedIn, RECORDS]
type Key = Annotated[
    uuid.UUID,
    Header(
        alias="Idempotency-Key",
        description="Een UUID die je zelf kiest. Hetzelfde verzoek met dezelfde sleutel wordt één keer vastgelegd.",
    ),
]

type TextKind = Literal["activiteit", "begrotingsregel", "bron", "claim", "functie", "reden", "toekenning"]
UNKNOWN: dict[TextKind, str] = {
    "activiteit": "Deze activiteit bestaat niet.",
    "begrotingsregel": "Voor deze begrotingsregel is nog geen tekst vastgelegd.",
    "bron": "Deze bron bestaat niet.",
    "claim": "Voor deze opdracht of uitgave is nog geen tekst vastgelegd.",
    "functie": "Deze functie bestaat niet.",
    "reden": "Deze reden bestaat niet.",
    "toekenning": "Voor deze toekenning is nog geen tekst vastgelegd.",
}

WITHDRAWAL = "INTREKKING"
# A rejection takes the claim that was asked for away, like a withdrawal.
REJECTION = "claim_op_budget#27#AFWIJZING"
REQUEST = "claim_op_budget#24#AANVRAAG"
ASSIGNMENT = "claim_op_budget#25#TOEWIJZING"
APPROVAL = "claim_op_budget#26#GOEDKEURING"
# These refer to the claim, and count as long as the request does that they were recorded with.
ABOUT_A_REQUEST = {ASSIGNMENT, APPROVAL}
# What RegelHet keeps a row of. Withdrawing one takes its corrections and whatever hangs under it along. A change or a
# correction of a claim has no row: it changes one, so what hangs under it still counts when only it is withdrawn.
ROWS = {
    "claim_op_budget#1#CLAIM",
    "claim_op_budget#2#GRONDSLAG",
    "claim_op_budget#3#GRONDSLAG",
    "claim_op_budget#4#GRONDSLAG",
    "claim_op_budget#5#GRONDSLAG",
    "claim_op_budget#6#ADDENDUM",
    "claim_op_budget#7#REDEN_TEKORT",
    "claim_op_budget#21#BETAALPERIODEN",
    "mandaatregister#1#MANDAAT",
    "mandaatregister#2#FUNCTIEVERVULLING",
    "planning_budget#1#BEGROTINGSREGEL",
    "planning_budget#2#WIJZIGING",
}
# A withdrawal and a rejection are rows too, and never one that something hangs under.
LIMITED = ROWS | {
    REJECTION,
    f"claim_op_budget#8#{WITHDRAWAL}",
    f"mandaatregister#4#{WITHDRAWAL}",
    f"planning_budget#3#{WITHDRAWAL}",
}
# RegelHet goes through at most 1000 rows of a kind. All years count together, a row that was withdrawn stays, and
# no fact can be removed (GDR 0027).
ROOM = 900


def exact_in_json(amount: int) -> int:
    """Other readers of JSON round a longer number. How high an amount may be is up to the regulation."""
    if re.fullmatch("-?[0-9]{1,15}", str(amount)) is None:
        raise ValueError("An amount has at most fifteen digits.")
    return amount


def existing_day(day: str) -> str:
    # fromisoformat also takes 20270301 and 2027-W09-1, and RegelHet does not.
    if re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2}", day) is None:
        raise ValueError("A day is written as 2027-03-01.")
    date.fromisoformat(day)
    return day


# These let a text read differently from what it holds.
DIRECTIONS = {"LRE", "RLE", "LRO", "RLO", "PDF", "LRI", "RLI", "FSI", "PDI"}
# Letters and a symbol by category, and yet blank.
BLANK = "\u115f\u1160\u2800\u3164\uffa0"


def readable_text(text: str) -> str:
    # PostgreSQL cannot store some of these, and nobody can see any of them.
    if any(unicodedata.category(character) in ("Cc", "Cs") and character != "\n" for character in text):
        raise ValueError("A text holds no control characters.")
    if any(unicodedata.bidirectional(character) in DIRECTIONS for character in text):
        raise ValueError("A text does not change its own direction.")
    if not any(unicodedata.category(character)[0] in "LNPS" and character not in BLANK for character in text):
        raise ValueError("A text holds something to read.")
    return text


# Strict, because without it "100", 100.0 and true are amounts too.
Cents = Annotated[int, Field(strict=True), AfterValidator(exact_in_json)]
Year = Annotated[int, Field(strict=True, ge=2000, le=2100)]
Flag = Annotated[bool, Field(strict=True)]
Day = Annotated[str, AfterValidator(existing_day), Field(json_schema_extra={"format": "date"})]


class Entered(BaseModel):
    """What someone sends. A field that Grip does not know is an error, so a typing error never gets lost."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    def fields(self, *left_out: str) -> dict[str, Any]:
        return self.model_dump(mode="json", exclude=set(left_out))


class WithSource(Entered):
    # The identifier of a text, such as "Brief van 3 maart".
    bron: uuid.UUID

    def check(self, recorder: Recorder) -> None:
        """Refuse an identifier of something that Grip does not know. Every model checks its own fields."""
        recorder.text_exists("bron", self.bron)


class About(Entered):
    # The identifier in the history of what this changes, corrects, withdraws or adds to.
    verwijst_naar: str


class Withdrawal(WithSource, About):
    pass


@dataclass(frozen=True)
class Subject:
    """What facts are about, such as a claim or a budget line."""

    basis: str
    name: str
    unknown: str


class Recorded(Answer):
    # The same identifier as in the history, to refer to in a change, a correction or a withdrawal.
    id: Annotated[str, DataClass.BASIC]


class Recorder:
    """Records one fact, in the name of the person who sent the request.

    What takes another permission gets a subclass, which asks for it in its writer too.
    """

    permission = Permission.RECORD_BUDGET

    def __init__(self, request: Request, key: Key, database: Database, writer: Writer) -> None:
        self.request, self.key, self.database, self.writer = request, key, database, writer
        self.regelhet: RegelHet = request.app.state.regelhet

    def record(
        self, fact: str, fields: Mapping[str, Any], about: str | None = None, key: str | None = None
    ) -> Recorded:
        """Record it with the key of the request, or with one that Grip makes itself for a second fact."""
        acting = self.writer.acts_as(self.permission)

        def send(role: str, organisation: uuid.UUID) -> Recorded:
            origin = {"rol": role, "namens": str(organisation)}
            sent = {**fields, **origin}
            return Recorded(id=self.regelhet.record(self.writer.person_id, key or self.key, fact, sent, about))

        now = (acting.access.role.value, acting.organisation_id)
        # From here on an error can come after RegelHet recorded it, and the answer has to say so.
        self.request.state.recording = True
        try:
            return send(*now)
        except KeyReusedError:
            # The fact names the role that this person acted in, and that one can have ended since the first time. The
            # key is taken, so this records nothing: it finds the first answer, or the key is of another request.
            for role in self._roles_ever().difference({now}):
                with suppress(KeyReusedError):
                    return send(*role)
            raise

    def _roles_ever(self) -> set[tuple[str, uuid.UUID]]:
        """Every role that this person ever had, with its organisation."""
        rows = self.database.execute(
            select(RoleGrant.role, RoleGrant.organisation_id).where(RoleGrant.person_id == self.writer.person_id)
        )
        return {(role, organisation) for role, organisation in rows}

    def record_about(
        self,
        subject: Subject,
        identifier: str,
        fact: str,
        new: WithSource,
        fields: Mapping[str, Any],
        fits: Callable[[Sequence[Gram], Sequence[Gram]], None] = lambda _all, _own: None,
    ) -> Recorded:
        """Record something about a subject, such as a claim, or about a fact that was recorded with it.

        What fits gets every fact, and those about this subject, and refuses what does not fit them.
        """
        grams = self.regelhet.chronicle()
        root, facts = facts_about(grams, subject, identifier)
        target = root
        if isinstance(new, About):
            found = next((gram for gram in facts if gram["id"] == new.verwijst_naar), None)
            if found is None:
                raise HTTPException(400, "Dit verwijst naar iets dat hier niet bij hoort.")
            target = found
        with self.unless_sent_before():
            # RegelHet would record a withdrawal that changes nothing, and that takes up room.
            if target["id"] in withdrawn(grams):
                raise HTTPException(409, "Dit is al ingetrokken.")
            new.check(self)
            fits(grams, facts)
            has_room(grams, fact)
        return self.record(fact, fields, target["id"])

    @contextmanager
    def unless_sent_before(self) -> Generator[None]:
        """Around the checks, which look at how things are now.

        When a request is sent again, something may have changed since the first time. It still gets its first answer,
        and not a refusal that says nothing was recorded. RegelHet knows whether the key was used, and refuses it
        when the request was another one.
        """
        try:
            yield
        # A check that could not be made is like a refusal here.
        except HTTPException, OccupiedError:
            if not self.regelhet.used_before(self.writer.person_id, self.key):
                raise

    def text_exists(self, kind: TextKind, identifier: uuid.UUID) -> None:
        text = self.database.get(TypedText, identifier)
        if text is None or text.kind != kind:
            raise HTTPException(400, UNKNOWN[kind])

    def person_exists(self, identifier: uuid.UUID, unknown: str) -> None:
        if self.database.get(Person, identifier) is None:
            raise HTTPException(400, unknown)

    def organisation_exists(self, identifier: uuid.UUID, unknown: str) -> None:
        if self.database.get(Organisation, identifier) is None:
            raise HTTPException(400, unknown)


def take_turn(database: Session, what: str, which: str = "", shared: bool = False) -> None:
    """Keep others from recording the same, on any server, until the request ends.

    RegelHet records one fact at a time, but what a route reads first can change before that. Several shared turns go
    together, and none goes with one that is not.
    """
    lock = func.pg_try_advisory_xact_lock_shared if shared else func.pg_try_advisory_xact_lock
    if not database.scalar(select(lock(func.hashtext(what), func.hashtext(which)))):
        raise HTTPException(503, "Iemand anders legt nu iets vast dat hiermee botst. Stuur hetzelfde verzoek nog eens.")


def kind_of(gram: Gram) -> str:
    return f"{gram['basis']}#{gram['fact']}"


def has_room(grams: Sequence[Gram], fact: str) -> None:
    """Stop well before RegelHet does. The grants cannot be counted, because RegelHet gives them to nobody."""
    if fact in LIMITED and len([gram for gram in grams if kind_of(gram) == fact]) >= ROOM:
        raise HTTPException(409, "Grip kan hier niets meer van vastleggen. Meld dit bij wie Grip beheert.")


def withdrawn(grams: Sequence[Gram]) -> set[str]:
    """What does not count any more: what was withdrawn or rejected, and what hangs under a row that was."""
    gone: set[str] = {gram["refers_to"] for gram in grams if gram["fact"] == WITHDRAWAL or kind_of(gram) == REJECTION}
    rows = {gram["id"] for gram in grams if kind_of(gram) in ROWS}
    under: set[str] = set()
    requests: dict[str, str] = {}
    for gram in grams:
        above = gram.get("refers_to")
        if kind_of(gram) == REQUEST:
            requests[gram["refers_to"]] = gram["id"]
        its_request = requests.get(gram["refers_to"]) if kind_of(gram) in ABOUT_A_REQUEST else None
        if above in under or (above in gone and above in rows) or its_request in gone:
            under.add(gram["id"])
    return gone | under


def facts_about(grams: Sequence[Gram], subject: Subject, identifier: str) -> tuple[Gram, list[Gram]]:
    """The first fact of a subject with every fact about it, also when it was withdrawn."""
    for root, facts in threads(grams):
        if root["basis"] == subject.basis and root["fields"][subject.name] == identifier:
            return root, facts
    raise HTTPException(404, subject.unknown)
