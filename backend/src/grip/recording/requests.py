"""Asking for an expense, and what is decided about it (GDR 0037).

A request is two facts: a claim, and that someone asked for it. RegelHet records one at a time, so sending the same
request again finishes one that stopped halfway.
"""

import uuid
from collections.abc import Sequence
from contextlib import suppress
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AfterValidator, StringConstraints
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from grip.access import Permission
from grip.access.requests import may_read_amount, reads_every_class
from grip.access.routes import Requires
from grip.db import Database
from grip.db.models import Person, TypedText
from grip.drafts import FixedDraft, fix, release, start_again
from grip.history import CLAIM, Gram
from grip.recording import (
    APPROVAL,
    ASSIGNMENT,
    RECORDS,
    REJECTION,
    REQUEST,
    Cents,
    Entered,
    Key,
    Recorded,
    Recorder,
    Subject,
    Year,
    facts_about,
    has_room,
    kind_of,
    readable_text,
    take_turn,
    withdrawn,
)
from grip.recording.claims import UNKNOWN_CONTRACTOR, line_exists
from grip.recording.mandates import REGISTER
from grip.regelhet.errors import KeyReusedError, RefusedError
from grip.sessions import SignedIn, people_with_roles

router = APIRouter()

A_REQUEST = Subject(CLAIM, "claim", "Deze aanvraag bestaat niet.")
THE_CLAIM = f"{CLAIM}#CLAIM"
WITHDRAWAL = "claim_op_budget#8#INTREKKING"

ASKS = Depends(Requires(Permission.REQUEST_EXPENSE))
DECIDES = Depends(Requires(Permission.DECIDE_REQUEST))

SENT_ALREADY = "Deze aanvraag is al ingediend."
DECIDED = "Over deze aanvraag is al beslist."
STARTED_AGAIN = (
    "Dit is zo niet meer in te dienen, want de uitgave is intussen veranderd of ingetrokken. "
    "De toelichting staat nu in een nieuw concept."
)
OTHERWISE = (
    "Het indienen stopte eerder halverwege, en toen was er iets anders ingevuld. "
    "Vul hetzelfde in als toen, of vraag een beheerder om die uitgave in te trekken."
)
# What a claim says of a request.
ASKED = ("begrotingsjaar", "schatting", "opdrachtnemer", "begrotingsregel", "betaald_uit")


class Sending(Recorder):
    permission = Permission.REQUEST_EXPENSE

    def __init__(self, request: Request, key: Key, database: Database, writer: Annotated[SignedIn, ASKS]) -> None:
        super().__init__(request, key, database, writer)


class Deciding(Recorder):
    permission = Permission.DECIDE_REQUEST

    def __init__(self, request: Request, key: Key, database: Database, writer: Annotated[SignedIn, DECIDES]) -> None:
        super().__init__(request, key, database, writer)


type Sender = Annotated[Sending, Depends()]
type Decider = Annotated[Deciding, Depends()]
type Assigner = Annotated[Recorder, Depends()]

Reason = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000), AfterValidator(readable_text)
]


# What may be empty has to be sent, as null, because then nobody forgets that it is not known.
class NewRequest(Entered):
    # The draft with the explanation. Its identifier becomes that of the request.
    concept: uuid.UUID
    begrotingsjaar: Year
    schatting: Cents
    opdrachtnemer: uuid.UUID | None
    begrotingsregel: uuid.UUID | None
    betaald_uit: uuid.UUID | None
    ten_gunste_van: uuid.UUID | None

    def check(self, recorder: Recorder) -> None:
        if self.opdrachtnemer is not None:
            recorder.organisation_exists(self.opdrachtnemer, UNKNOWN_CONTRACTOR)
        line_exists(recorder, self.begrotingsregel, self.begrotingsjaar)


class NewAssignment(Entered):
    beslisser: uuid.UUID


class NewRejection(Entered):
    mandaat: uuid.UUID
    reden_tekst: Reason


class NewApproval(Entered):
    mandaat: uuid.UUID
    # What the person who decides saw. RegelHet refuses another amount than that of the request.
    bedrag: Cents
    reden_tekst: Reason | None


# Sending a request


def claim_of(grams: Sequence[Gram], identifier: uuid.UUID) -> Gram | None:
    return next(
        (gram for gram in grams if kind_of(gram) == THE_CLAIM and gram["fields"]["claim"] == str(identifier)), None
    )


def as_it_is_now(grams: Sequence[Gram], claim: Gram) -> dict[str, Any]:
    """The fields of a claim after every change and correction."""
    gone, fields = withdrawn(grams), dict(claim["fields"])
    _, facts = facts_about(grams, A_REQUEST, claim["fields"]["claim"])
    for fact in facts:
        if fact["basis"] == CLAIM and fact["id"] not in gone:
            fields |= fact["fields"]
    return fields


def keep_description(recorder: Recorder, fixed: FixedDraft) -> bool:
    """The claim refers to its description by its own identifier. False when that one is of something else already."""
    with Session(recorder.request.app.state.engine_beside) as own, own.begin():
        row = {"id": fixed.id, "kind": "claim", "content": fixed.description}
        own.execute(insert(TypedText).values(row).on_conflict_do_nothing())
        text = own.get_one(TypedText, fixed.id)
        return text.kind == "claim" and text.content in (None, fixed.description)


def give_up(recorder: Recorder, fixed: FixedDraft, claim: Gram | None) -> HTTPException:
    """Leave nothing behind that nobody can get rid of, when this identifier can never become a request any more."""
    if claim is not None:
        grams = recorder.regelhet.chronicle()
        _, facts = facts_about(grams, A_REQUEST, str(fixed.id))
        # An expense that an administrator worked on since is one of the budget, and an administrator withdraws it.
        if len(facts) == 1:
            source = {"bron": claim["fields"]["bron"]}
            recorder.record(WITHDRAWAL, source, claim["id"], key=f"aanvraag-terug:{fixed.id}")
    start_again(recorder.request, fixed.id)
    return HTTPException(409, STARTED_AGAIN)


@router.post("/aanvragen", status_code=201, summary="Vraag een uitgave aan", dependencies=[ASKS])
def send_request(new: NewRequest, recorder: Sender) -> Recorded:
    grams = recorder.regelhet.chronicle()
    # Before the text is fixed, so a typing error does not stop anyone who is typing. The claim does not say who
    # benefits, so when that was recorded this one was never checked.
    if new.ten_gunste_van is not None:
        recorder.person_exists(new.ten_gunste_van, "Deze collega bestaat niet.")
    if claim_of(grams, new.concept) is None:
        new.check(recorder)
        has_room(grams, THE_CLAIM)
    fixed = fix(recorder.request, recorder.database, new.concept)
    # Until then a colleague could send it.
    grams = recorder.regelhet.chronicle()
    claim = claim_of(grams, new.concept)
    source = {"bron": str(fixed.explanation)}
    asked = new.fields("concept", "ten_gunste_van")
    request = {"toelichting": str(fixed.explanation), "ten_gunste_van": new.fields()["ten_gunste_van"], **source}
    if claim is not None:
        sent = next((gram for gram in grams if kind_of(gram) == REQUEST and gram["refers_to"] == claim["id"]), None)
        if sent is not None:
            same = (asked | request).items() <= (claim["fields"] | sent["fields"]).items()
            if same and sent["fields"]["vastgelegd_door"] == str(recorder.writer.person_id):
                return Recorded(id=sent["id"])
            raise HTTPException(409, SENT_ALREADY)
        if claim["id"] in withdrawn(grams):
            raise give_up(recorder, fixed, None)
        now = as_it_is_now(grams, claim)
        # Not what is different, because the one who sends it now may not be allowed to read that.
        if any(now[name] != asked[name] for name in ASKED):
            raise HTTPException(409, OTHERWISE)
        about = claim["id"]
    else:
        if not keep_description(recorder, fixed):
            raise give_up(recorder, fixed, None)
        who = {"aanvrager": str(recorder.writer.person_id), "budgethouder": None}
        try:
            fields = {"claim": str(fixed.id), "soort": "uitgave", **asked, **who, **source}
            about = recorder.record(THE_CLAIM, fields).id
        except RefusedError, KeyReusedError:
            release(recorder.request, fixed.id)
            raise
    try:
        return recorder.record(REQUEST, request, about, key=f"aanvraag:{fixed.id}")
    except RefusedError:
        claim = claim_of(recorder.regelhet.chronicle(), fixed.id)
        raise give_up(recorder, fixed, claim) from None


# Deciding on it


def request_to_decide(recorder: Recorder, id: str) -> tuple[Sequence[Gram], Gram, dict[str, str]]:
    """Every fact, the claim of a request, and the source for what is recorded about it."""
    take_turn(recorder.database, "grip-aanvraag", id)
    grams = recorder.regelhet.chronicle()
    claim, facts = facts_about(grams, A_REQUEST, id)
    request = next((gram for gram in reversed(facts) if kind_of(gram) == REQUEST), None)
    if request is None:
        raise HTTPException(404, A_REQUEST.unknown)
    return grams, claim, {"bron": request["fields"]["toelichting"]}


def is_open(grams: Sequence[Gram], claim: Gram) -> None:
    gone = withdrawn(grams)
    of_claim = {kind_of(gram): gram["id"] for gram in grams if gram.get("refers_to") == claim["id"]}
    if REJECTION in of_claim or (APPROVAL in of_claim and of_claim[APPROVAL] not in gone):
        raise HTTPException(409, DECIDED)
    if claim["id"] in gone or of_claim[REQUEST] in gone:
        raise HTTPException(409, "Deze aanvraag is ingetrokken.")


def sees_the_amount(recorder: Recorder, grams: Sequence[Gram], claim: Gram, person: SignedIn) -> bool:
    if reads_every_class(person.access):
        return True
    now = as_it_is_now(grams, claim)
    return may_read_amount(person.access, now, recorder.regelhet.overview(now["begrotingsjaar"]))


def decide(recorder: Recorder, id: str, fact: str, new: NewApproval | NewRejection) -> Recorded:
    # A mandate is not withdrawn while someone decides with it, see grip.recording.mandates.
    take_turn(recorder.database, REGISTER, shared=True)
    grams, claim, source = request_to_decide(recorder, id)
    with recorder.unless_sent_before():
        is_open(grams, claim)
        if not sees_the_amount(recorder, grams, claim, recorder.writer):
            raise HTTPException(400, "Je mag het bedrag van deze aanvraag niet zien, en dus niet beslissen.")
        has_room(grams, fact)
    fields = new.fields("reden_tekst") | {"reden": None, **source}
    if new.reden_tekst is None:
        return recorder.record(fact, fields, claim["id"])
    reason, is_new = keep_reason(recorder, new.reden_tekst)
    try:
        return recorder.record(fact, fields | {"reden": str(reason)}, claim["id"])
    except (RefusedError, KeyReusedError) as error:
        # RegelHet looks at the key first. So after a refusal nothing was ever recorded with it, and no fact names this
        # text. Of a key that was used before, only a text that this request made is in no fact.
        if is_new or isinstance(error, RefusedError):
            with Session(recorder.request.app.state.engine_beside) as own, own.begin():
                own.execute(delete(TypedText).where(TypedText.id == reason))
        raise


def keep_reason(recorder: Recorder, content: str) -> tuple[uuid.UUID, bool]:
    """The text for the reason, and whether it is new. The same request again finds the one that it made."""
    identifier = uuid.uuid5(recorder.key, f"reden van {recorder.writer.person_id}")
    with Session(recorder.request.app.state.engine_beside) as own, own.begin():
        row = {"id": identifier, "kind": "reden", "content": content}
        made = own.scalar(insert(TypedText).values(row).on_conflict_do_nothing().returning(TypedText.id))
        if own.get_one(TypedText, identifier).content not in (None, content):
            raise KeyReusedError("the key is of a decision with another reason")
    return identifier, made is not None


@router.post("/aanvragen/{id}/toewijzingen", status_code=201, summary="Kies wie beslist", dependencies=[RECORDS])
def assign_request(id: str, new: NewAssignment, recorder: Assigner) -> Recorded:
    grams, claim, source = request_to_decide(recorder, id)
    with recorder.unless_sent_before():
        is_open(grams, claim)
        recorder.person_exists(new.beslisser, "Deze persoon bestaat niet.")
        [person] = people_with_roles(recorder.database, Person.id == new.beslisser)
        if not sees_the_amount(recorder, grams, claim, person):
            raise HTTPException(
                400, "Deze persoon mag het bedrag van deze aanvraag niet zien, en kan dus niet beslissen."
            )
    return recorder.record(ASSIGNMENT, new.fields() | source, claim["id"])


@router.post("/aanvragen/{id}/goedkeuringen", status_code=201, summary="Keur een aanvraag goed", dependencies=[DECIDES])
def approve_request(id: str, new: NewApproval, recorder: Decider) -> Recorded:
    return decide(recorder, id, APPROVAL, new)


@router.post("/aanvragen/{id}/afwijzingen", status_code=201, summary="Wijs een aanvraag af", dependencies=[DECIDES])
def reject_request(id: str, new: NewRejection, recorder: Decider) -> Recorded:
    return decide(recorder, id, REJECTION, new)


@router.post("/aanvragen/{id}/intrekkingen", status_code=201, summary="Trek je aanvraag in", dependencies=[ASKS])
def withdraw_request(id: str, recorder: Sender) -> Recorded:
    grams, claim, source = request_to_decide(recorder, id)
    with recorder.unless_sent_before():
        if as_it_is_now(grams, claim)["aanvrager"] != str(recorder.writer.person_id):
            raise HTTPException(400, "Alleen wie de uitgave aanvroeg, trekt de aanvraag in.")
        is_open(grams, claim)
        has_room(grams, WITHDRAWAL)
    # The claim goes too, or it would stay as an expense that nobody asks for. Not when an administrator recorded a
    # promise, a quote or a letter with it: then it is one of the budget.
    gone = withdrawn(grams)
    _, facts = facts_about(grams, A_REQUEST, id)
    based = any(gram["fact"] == "GRONDSLAG" and gram["id"] not in gone for gram in facts)
    asked = next(gram["id"] for gram in reversed(facts) if kind_of(gram) == REQUEST)
    # When this was sent before, it can have been about the other one. The key is taken then, so that records nothing.
    for about in (asked, claim["id"]) if based else (claim["id"], asked):
        with suppress(KeyReusedError):
            return recorder.record(WITHDRAWAL, source, about)
    raise KeyReusedError("the key is not of a withdrawal of this request")
