"""A text that is not a fact yet: people write it together, and it is fixed when a request is sent (GDR 0035)."""

import time
import unicodedata
import uuid
from collections.abc import Collection
from dataclasses import dataclass

from fastapi import FastAPI, HTTPException, Request
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from grip.db.models import Draft, TypedText
from grip.drafts.rooms import FIXED, GONE
from grip.history import CLAIM
from grip.recording import DIRECTIONS, REQUEST, kind_of, readable_text
from grip.regelhet.client import RegelHet

BUSY = "Grip is al bezig met deze aanvraag. Stuur hetzelfde verzoek straks nog eens."
NOTHING_TO_READ = "Schrijf eerst een toelichting. Er staat nu niets in dat iemand kan lezen."
# In seconds. After this RegelHet is asked again, also when nothing was recorded on this server.
ASK_AGAIN = 60
TURNED_AROUND = "Een onzichtbaar teken draait de tekst van de toelichting om."
# How Markdown reads a tab and the ends of a line. Nobody can see any other control character.
READS_AS = {"\t": "    ", "\r\n": "\n", "\r": "\n"}


@dataclass(frozen=True)
class FixedDraft:
    # Also the identifier of the claim that the request becomes.
    id: uuid.UUID
    description: str
    # The identifier of the text, of the kind "toelichting", for in the fact.
    explanation: uuid.UUID


def fix(request: Request, database: Session, draft_id: uuid.UUID) -> FixedDraft:
    """Take the text as it is now, and let nobody change it any more. It is so before this returns.

    Call it before the request is recorded, with the session of the request. Until that one ends nobody else sends this
    draft, on any server. A draft that was fixed before gives the same answer, so the same request can be sent again.
    """
    turn = select(func.pg_try_advisory_xact_lock(func.hashtext("grip-concept"), func.hashtext(str(draft_id))))
    if not database.scalar(turn):
        raise HTTPException(503, BUSY)
    with request.app.state.workers.one() as worker, Session(request.app.state.engine_beside) as own, own.begin():
        draft = own.get(Draft, draft_id, with_for_update=True)
        if draft is None:
            raise HTTPException(400, GONE)
        explanation = draft.explanation_id
        if explanation is None:
            text = _to_send(worker.ask("text", draft.document, about=f"draft {draft_id}")[0].decode())
            explanation = uuid.uuid4()
            own.add(TypedText(id=explanation, kind="toelichting", content=text))
            own.flush()
            draft.explanation_id, draft.fixed_at = explanation, func.now()
        fixed = FixedDraft(draft_id, draft.description, explanation)
    request.app.state.rooms.close(draft_id, HTTPException(409, FIXED))
    return fixed


def _to_send(typed: str) -> str:
    """The text as everyone sees it, without what came along when someone pasted it."""
    for control, meaning in READS_AS.items():
        typed = typed.replace(control, meaning)
    for place, character in enumerate(typed):
        if unicodedata.bidirectional(character) in ("LRO", "RLO"):
            before = " ".join(typed[:place].split())[-30:]
            where = f" na '{before}'" if before else " vooraan"
            raise HTTPException(400, f"{TURNED_AROUND} Haal het weg{where}, en stuur dan opnieuw.")
    kept = [
        character
        for character in typed
        if character == "\n"
        or (unicodedata.category(character) != "Cc" and unicodedata.bidirectional(character) not in DIRECTIONS)
    ]
    try:
        return readable_text("".join(kept).strip())
    except ValueError:
        raise HTTPException(400, NOTHING_TO_READ) from None


def sent(app: FastAPI, fixed: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """Which of these fixed drafts became a request. The others were being sent when something stopped halfway.

    The claim alone is not enough, because the fact that asks for it is recorded after it.
    """
    # What was recorded once stays recorded, so each draft is looked up in all facts only until it is found.
    known: set[str] = app.state.sent_drafts
    change, asked = app.state.regelhet.latest_change, app.state.sent_drafts_asked
    if not known.issuperset(map(str, fixed)) and (asked[0] != change or time.monotonic() - asked[1] > ASK_AGAIN):
        known |= _requested(app)
        app.state.sent_drafts_asked = (change, time.monotonic())
    return {one for one in fixed if str(one) in known}


def _requested(app: FastAPI) -> set[str]:
    regelhet: RegelHet = app.state.regelhet
    grams = regelhet.chronicle()
    claims = {gram["id"]: gram["fields"].get("claim") for gram in grams if gram["basis"] == CLAIM}
    return {claims[gram["refers_to"]] for gram in grams if kind_of(gram) == REQUEST}


def _claimed(app: FastAPI) -> set[str]:
    regelhet: RegelHet = app.state.regelhet
    fields = [gram["fields"] for gram in regelhet.chronicle() if gram["basis"] == CLAIM]
    return {each["claim"] for each in fields if "claim" in each}


def release(request: Request, draft_id: uuid.UUID) -> None:
    """Let people type in the draft again, because the request was refused.

    Call it in the same request, after fix. When anything of the request was recorded, or RegelHet cannot tell, the
    draft stays as it is. Otherwise no fact names the text that was taken, so that goes.
    """
    if str(draft_id) in _claimed(request.app):
        return
    with Session(request.app.state.engine_beside) as own, own.begin():
        draft = own.get_one(Draft, draft_id, with_for_update=True)
        taken, draft.explanation_id, draft.fixed_at = draft.explanation_id, None, None
        own.flush()
        # The claim would have had the description as its text, under the identifier of the draft.
        description = (TypedText.id == draft_id) & (TypedText.kind == "claim")
        own.execute(delete(TypedText).where((TypedText.id == taken) | description))


def start_again(request: Request, draft_id: uuid.UUID) -> None:
    """Go on with the text in a new draft, because this identifier can never become a request any more.

    Call it in the same request, after fix. Everything else of the draft stays as it was.
    """
    named = str(draft_id) in _claimed(request.app)
    with Session(request.app.state.engine_beside) as own, own.begin():
        draft = own.get_one(Draft, draft_id, with_for_update=True)
        taken, draft.id, draft.explanation_id, draft.fixed_at = draft.explanation_id, uuid.uuid4(), None, None
        own.flush()
        if not named:
            own.execute(delete(TypedText).where(TypedText.id == taken))
