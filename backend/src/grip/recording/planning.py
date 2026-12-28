"""Recording the budget lines and what changes in them."""

import uuid
from collections.abc import Sequence
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field

from grip.history import LINE, LINE_AMOUNTS, Gram
from grip.recording import (
    RECORDS,
    About,
    Cents,
    Entered,
    Flag,
    Recorded,
    Recorder,
    Subject,
    Withdrawal,
    WithSource,
    Year,
    has_room,
    kind_of,
    withdrawn,
)

router = APIRouter()

type OneRecorder = Annotated[Recorder, Depends()]

A_LINE = Subject(LINE, "begrotingsregel", "Deze begrotingsregel bestaat niet.")


class LineYear(Entered):
    jaar: Year
    bedrag: Cents


type LineYears = Annotated[list[LineYear], Field(min_length=1, max_length=20)]


class LineContent(WithSource):
    activiteit: uuid.UUID
    functie: Flag
    jaren: LineYears

    def check(self, recorder: Recorder) -> None:
        super().check(recorder)
        recorder.text_exists("activiteit", self.activiteit)


class NewLine(LineContent):
    begrotingsregel: uuid.UUID

    def check(self, recorder: Recorder) -> None:
        super().check(recorder)
        recorder.text_exists("begrotingsregel", self.begrotingsregel)


class NewAmounts(WithSource):
    reden: uuid.UUID
    jaren: LineYears

    def check(self, recorder: Recorder) -> None:
        super().check(recorder)
        recorder.text_exists("reden", self.reden)


class LineAgain(LineContent, About):
    onderdeel: Literal["begrotingsregel"]


class AmountsAgain(NewAmounts, About):
    onderdeel: Literal["bedragen"]


type LineCorrection = Annotated[LineAgain | AmountsAgain, Field(discriminator="onderdeel")]


SUBMITTED = (
    "De planning van dit jaar is al gewijzigd. Begin met een bedrag van nul, en leg het bedrag daarna vast als "
    "wijziging met een reden."
)
HAS_A_CLAIM = (
    "Op deze begrotingsregel staat een opdracht of uitgave in een jaar dat je weglaat. Noem dat jaar ook, desnoods "
    "met een bedrag van nul."
)


def years_of(gram: Gram) -> set[int]:
    return {row["jaar"] for row in gram["fields"]["jaren"]}


def starts_at_zero(grams: Sequence[Gram], own: Sequence[Gram], jaren: Sequence[LineYear]) -> None:
    """Refuse a submitted amount in a year of which the plan was submitted, unless the line was in that plan.

    Nothing records that a plan was submitted. A change does say so: it changes what was submitted.
    """
    gone = withdrawn(grams)
    changes = [gram for gram in grams if kind_of(gram) == f"{LINE_AMOUNTS}#WIJZIGING" and gram["id"] not in gone]
    for year in jaren:
        first = next((gram for gram in changes if year.jaar in years_of(gram)), None)
        if year.bedrag == 0 or first is None:
            continue
        submitted: set[int] = set()
        for gram in own:
            if gram["basis"] == LINE and gram["id"] not in gone and gram["sequence"] < first["sequence"]:
                submitted = years_of(gram)
        if year.jaar not in submitted:
            raise HTTPException(409, SUBMITTED)


def years_in_the_plan(own: Sequence[Gram]) -> set[int]:
    """The years a line is in: those that were submitted last, and those of the change that counts."""
    gone = withdrawn(own)
    submitted: set[int] = set()
    current: set[int] = set()
    change: set[str] = set()
    for gram in own:
        stands = gram["id"] not in gone
        if gram["basis"] == LINE and stands:
            submitted = years_of(gram)
        elif gram["basis"] == LINE_AMOUNTS and gram["fact"] == "WIJZIGING" and stands:
            change, current = {gram["id"]}, years_of(gram)
        elif gram["basis"] == LINE_AMOUNTS and gram["refers_to"] in change:
            change.add(gram["id"])
            current = years_of(gram) if stands else current
    return submitted | current


def record_years(recorder: Recorder, id: str, basis: str, kind: str, new: NewAmounts | LineAgain) -> Recorded:
    def fits(grams: Sequence[Gram], own: Sequence[Gram]) -> None:
        if basis == LINE:
            starts_at_zero(grams, own, new.jaren)
        fact = {"id": "", "basis": basis, "fact": kind, "refers_to": getattr(new, "verwijst_naar", own[0]["id"])}
        after = [*own, fact | {"fields": {"jaren": [year.model_dump() for year in new.jaren]}}]
        for year in sorted(years_in_the_plan(own).difference(years_in_the_plan(after))):
            # RegelHet knows on which line a claim is now. No amount of this overview goes any further.
            if any(claim["begrotingsregel"] == id for claim in recorder.regelhet.overview(year)["claims"]):
                raise HTTPException(409, HAS_A_CLAIM)

    fields = new.fields("onderdeel", "verwijst_naar")
    return recorder.record_about(A_LINE, id, f"{basis}#{kind}", new, fields, fits)


@router.post("/begrotingsregels", status_code=201, summary="Leg een begrotingsregel vast", dependencies=[RECORDS])
def record_line(new: NewLine, recorder: OneRecorder) -> Recorded:
    fact = f"{LINE}#BEGROTINGSREGEL"
    with recorder.unless_sent_before():
        new.check(recorder)
        grams = recorder.regelhet.chronicle()
        has_room(grams, fact)
        starts_at_zero(grams, [], new.jaren)
    return recorder.record(fact, new.fields())


@router.post(
    "/begrotingsregels/{id}/wijzigingen",
    status_code=201,
    summary="Wijzig de bedragen van een begrotingsregel",
    dependencies=[RECORDS],
)
def change_line(id: str, new: NewAmounts, recorder: OneRecorder) -> Recorded:
    return record_years(recorder, id, LINE_AMOUNTS, "WIJZIGING", new)


@router.post(
    "/begrotingsregels/{id}/correcties",
    status_code=201,
    summary="Herstel een verschrijving in een begrotingsregel",
    dependencies=[RECORDS],
)
def correct_line(id: str, new: LineCorrection, recorder: OneRecorder) -> Recorded:
    basis = LINE if isinstance(new, LineAgain) else LINE_AMOUNTS
    return record_years(recorder, id, basis, "CORRECTIE", new)


@router.post(
    "/begrotingsregels/{id}/intrekkingen",
    status_code=201,
    summary="Trek een begrotingsregel in, of een wijziging daarvan",
    dependencies=[RECORDS],
)
def withdraw_line(id: str, new: Withdrawal, recorder: OneRecorder) -> Recorded:
    return recorder.record_about(A_LINE, id, "planning_budget#3#INTREKKING", new, new.fields("verwijst_naar"))
