"""Recording the claims on the budget and what happens to them."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field

from grip.access import DataClass
from grip.access.overview import readable_preview
from grip.answers import Answer, Withheld
from grip.history import CLAIM, PARTS
from grip.recording import (
    RECORDS,
    About,
    Cents,
    Day,
    Entered,
    Recorded,
    Recorder,
    Subject,
    Withdrawal,
    WithSource,
    Writer,
    Year,
    has_room,
)

router = APIRouter()

type OneRecorder = Annotated[Recorder, Depends()]
type Kind = Literal["opdracht", "uitgave"]

A_CLAIM = Subject(CLAIM, "claim", "Deze opdracht of uitgave bestaat niet.")
# The article that a part of a claim rests on.
BASIS = {part: basis for basis, part in PARTS.items()}


UNKNOWN_CONTRACTOR = "Deze opdrachtnemer bestaat niet."


def line_exists(recorder: Recorder, line: uuid.UUID | None, year: int) -> None:
    if line is None:
        return
    # RegelHet knows which lines are in the year. No amount of this overview goes any further.
    lines = recorder.regelhet.overview(year)["planning"]["regels"]
    if str(line) not in {one["begrotingsregel"] for one in lines}:
        raise HTTPException(400, "Deze begrotingsregel staat niet in de planning van dit jaar.")


# What each part holds. A change and a correction name everything again, and what is left out would become empty. So a
# field that may be empty has to be sent, as null.
class ClaimContent[Party: uuid.UUID | None](WithSource):
    begrotingsjaar: Year
    schatting: Cents
    aanvrager: uuid.UUID
    # An organisation. The other two are people.
    opdrachtnemer: Party
    budgethouder: Party
    begrotingsregel: uuid.UUID | None
    betaald_uit: uuid.UUID | None

    def check(self, recorder: Recorder) -> None:
        super().check(recorder)
        recorder.person_exists(self.aanvrager, "Deze aanvrager bestaat niet.")
        if self.budgethouder is not None:
            recorder.person_exists(self.budgethouder, "Deze budgethouder bestaat niet.")
        if self.opdrachtnemer is not None:
            recorder.organisation_exists(self.opdrachtnemer, UNKNOWN_CONTRACTOR)
        line_exists(recorder, self.begrotingsregel, self.begrotingsjaar)


class PromiseContent(WithSource):
    bedrag: Cents
    dag_van_toezegging: Day
    dag_van_vastlegging: Day | None


class QuoteContent(WithSource):
    bedrag: Cents


class AgreementContent(WithSource):
    bedrag: Cents
    dag_van_vastlegging: Day


class AddendumContent(WithSource):
    # Up or down, so this can be below zero.
    verschil: Cents
    dag_van_vastlegging: Day


class ReasonContent(WithSource):
    reden: uuid.UUID

    def check(self, recorder: Recorder) -> None:
        super().check(recorder)
        recorder.text_exists("reden", self.reden)


class Part(Entered):
    begin: Day
    eind: Day
    bedrag: Cents


class PeriodsContent(WithSource):
    perioden: Annotated[list[Part], Field(min_length=1, max_length=100)]


class NewClaim(ClaimContent[uuid.UUID]):
    claim: uuid.UUID
    soort: Kind

    def check(self, recorder: Recorder) -> None:
        super().check(recorder)
        recorder.text_exists("claim", self.claim)


class NewPromise(PromiseContent):
    soort: Literal["toezegging"]


class NewQuote(QuoteContent):
    soort: Literal["uitgebrachte_offerte"]


class NewAcceptedQuote(AgreementContent):
    soort: Literal["aanvaarde_offerte"]


class NewLetter(AgreementContent):
    soort: Literal["opdrachtbrief"]


type NewBasis = Annotated[NewPromise | NewQuote | NewAcceptedQuote | NewLetter, Field(discriminator="soort")]


# Refers to the accepted quote or the letter that it changes.
class NewAddendum(AddendumContent, About):
    pass


class NewReason(ReasonContent):
    begrotingsjaar: Year


# Null for a contractor or budget holder that nobody knows yet, as with a request. The regulation refuses it for one
# that the claim has.
class ClaimAgain(ClaimContent[uuid.UUID | None], About):
    onderdeel: Literal["claim"]


class PromiseAgain(PromiseContent, About):
    onderdeel: Literal["toezegging"]


class QuoteAgain(QuoteContent, About):
    onderdeel: Literal["uitgebrachte_offerte"]


class AcceptedQuoteAgain(AgreementContent, About):
    onderdeel: Literal["aanvaarde_offerte"]


class LetterAgain(AgreementContent, About):
    onderdeel: Literal["opdrachtbrief"]


class AddendumAgain(AddendumContent, About):
    onderdeel: Literal["addendum"]


class ReasonAgain(ReasonContent, About):
    onderdeel: Literal["reden_tekort"]


class PeriodsAgain(PeriodsContent, About):
    onderdeel: Literal["betaalperioden"]


# An accepted quote and a letter change with an addendum. A reason and an addendum do not change.
type Change = Annotated[ClaimAgain | PromiseAgain | QuoteAgain | PeriodsAgain, Field(discriminator="onderdeel")]
type Correction = Annotated[
    ClaimAgain
    | PromiseAgain
    | QuoteAgain
    | AcceptedQuoteAgain
    | LetterAgain
    | AddendumAgain
    | ReasonAgain
    | PeriodsAgain,
    Field(discriminator="onderdeel"),
]


class PreviewQuestion(Entered):
    begrotingsjaar: Year
    soort: Kind
    schatting: Cents
    betaald_uit: uuid.UUID | None


class Preview(Answer):
    telt_mee: Annotated[bool, DataClass.BASIC]
    beschikbaar: Annotated[int | Withheld, DataClass.DERIVABLE] = None
    tekort: Annotated[int | Withheld, DataClass.DERIVABLE] = None
    reden_nodig: Annotated[bool | Withheld, DataClass.DERIVABLE] = None


def replace_part(recorder: Recorder, id: str, kind: str, new: Change | Correction) -> Recorded:
    fields = new.fields("onderdeel", "verwijst_naar")
    return recorder.record_about(A_CLAIM, id, f"{BASIS[new.onderdeel]}#{kind}", new, fields)


# Before the routes with an identifier in their path.
@router.post(
    "/claims/voorvertoning",
    summary="Bekijk wat een nieuwe claim met het budget doet, zonder iets vast te leggen",
    response_model_exclude_unset=True,
)
def preview_claim(question: PreviewQuestion, request: Request, writer: Writer) -> Preview:
    paid_from = None if question.betaald_uit is None else str(question.betaald_uit)
    regelhet = request.app.state.regelhet
    given = regelhet.preview_claim(question.begrotingsjaar, question.soort, question.schatting, paid_from)
    return Preview.model_validate(readable_preview(writer.access, given))


@router.post("/claims", status_code=201, summary="Leg een claim op het budget vast", dependencies=[RECORDS])
def record_claim(new: NewClaim, recorder: OneRecorder) -> Recorded:
    fact = f"{CLAIM}#CLAIM"
    with recorder.unless_sent_before():
        new.check(recorder)
        has_room(recorder.regelhet.chronicle(), fact)
    return recorder.record(fact, new.fields())


@router.post(
    "/claims/{id}/grondslagen",
    status_code=201,
    summary="Leg een toezegging, offerte of opdrachtbrief bij een claim vast",
    dependencies=[RECORDS],
)
def record_basis(id: str, new: NewBasis, recorder: OneRecorder) -> Recorded:
    return recorder.record_about(A_CLAIM, id, f"{BASIS[new.soort]}#GRONDSLAG", new, new.fields("soort"))


@router.post(
    "/claims/{id}/addenda",
    status_code=201,
    summary="Leg een addendum bij een offerte of opdrachtbrief vast",
    dependencies=[RECORDS],
)
def record_addendum(id: str, new: NewAddendum, recorder: OneRecorder) -> Recorded:
    # An addendum has no text. Its identifier is that of the request, so the same request again is the same addendum.
    fields = new.fields("verwijst_naar") | {"addendum": str(recorder.key)}
    return recorder.record_about(A_CLAIM, id, f"{BASIS['addendum']}#ADDENDUM", new, fields)


@router.post(
    "/claims/{id}/betaalperioden",
    status_code=201,
    summary="Leg vast wanneer een claim wordt betaald",
    dependencies=[RECORDS],
)
def record_periods(id: str, new: PeriodsContent, recorder: OneRecorder) -> Recorded:
    return recorder.record_about(A_CLAIM, id, f"{BASIS['betaalperioden']}#BETAALPERIODEN", new, new.fields())


@router.post(
    "/claims/{id}/redenen", status_code=201, summary="Leg de reden van een tekort vast", dependencies=[RECORDS]
)
def record_reason(id: str, new: NewReason, recorder: OneRecorder) -> Recorded:
    return recorder.record_about(A_CLAIM, id, f"{BASIS['reden_tekort']}#REDEN_TEKORT", new, new.fields())


@router.post(
    "/claims/{id}/wijzigingen",
    status_code=201,
    summary="Leg vast wat er aan een claim is veranderd",
    dependencies=[RECORDS],
)
def change_claim(id: str, new: Change, recorder: OneRecorder) -> Recorded:
    return replace_part(recorder, id, "WIJZIGING", new)


@router.post(
    "/claims/{id}/correcties",
    status_code=201,
    summary="Herstel een verschrijving bij een claim",
    dependencies=[RECORDS],
)
def correct_claim(id: str, new: Correction, recorder: OneRecorder) -> Recorded:
    return replace_part(recorder, id, "CORRECTIE", new)


@router.post(
    "/claims/{id}/intrekkingen",
    status_code=201,
    summary="Trek een claim in, of iets dat erbij is vastgelegd",
    dependencies=[RECORDS],
)
def withdraw_from_claim(id: str, new: Withdrawal, recorder: OneRecorder) -> Recorded:
    return recorder.record_about(A_CLAIM, id, "claim_op_budget#8#INTREKKING", new, new.fields("verwijst_naar"))
