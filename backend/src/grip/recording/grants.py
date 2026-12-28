"""Recording what was granted. The granter has no instance of its own, so the administrator records it.

The client of RegelHet says in every grant on whose behalf (GDR 0034).
"""

import uuid
from typing import Annotated, Literal, Self

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, model_validator

from grip.recording import RECORDS, Cents, Day, Entered, Flag, Recorded, Recorder, WithSource, Year

router = APIRouter()


class GrantYear(Entered):
    jaar: Year
    bedrag: Cents
    indicatief: Flag


class NewGrant(WithSource):
    toekenning: uuid.UUID
    basis: Literal["toezegging", "brief"]
    incidenteel: Flag
    einddatum: Day | None
    jaren: Annotated[list[GrantYear], Field(min_length=1, max_length=20)]

    @model_validator(mode="after")
    def only_an_incidental_grant_ends(self) -> Self:
        if self.incidenteel is not (self.einddatum is not None):
            raise ValueError("An incidental grant has an end date and a structural one has none.")
        return self


@router.post("/toekenningen", status_code=201, summary="Leg een toekenning vast", dependencies=[RECORDS])
def record_grant(new: NewGrant, recorder: Annotated[Recorder, Depends()]) -> Recorded:
    with recorder.unless_sent_before():
        recorder.text_exists("toekenning", new.toekenning)
        recorder.text_exists("bron", new.bron)
        # A day and a year compare as text, because both start with four digits.
        if new.einddatum is not None and all(str(year.jaar) > new.einddatum[:4] for year in new.jaren):
            raise HTTPException(400, "De einddatum ligt voor het eerste jaar van de toekenning.")
    fact = "toekenning_budget#2#TOEKENNING" if new.incidenteel else "toekenning_budget#1#TOEKENNING"
    left_out = ("incidenteel",) if new.incidenteel else ("incidenteel", "einddatum")
    # The regulation adds up the grants to this recipient and to no other.
    recipient = recorder.request.app.state.settings.instance_id
    return recorder.record(fact, {**new.fields(*left_out), "ontvanger": recipient})
