"""The mandate register: who may decide on which amount (GDR 0036).

A mandate belongs to a function, and a person holds a function. RegelHet works out what holds today.
"""

import uuid
from collections.abc import Sequence
from contextlib import suppress
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field

from grip.access import DataClass, Permission
from grip.access.overview import readable_register
from grip.access.routes import Requires
from grip.answers import Answer
from grip.db import Database
from grip.history import MANDATE, Gram
from grip.names import with_names
from grip.recording import (
    APPROVAL,
    REJECTION,
    Cents,
    Day,
    Flag,
    Key,
    Recorded,
    Recorder,
    Subject,
    WithSource,
    facts_about,
    has_room,
    kind_of,
    take_turn,
    withdrawn,
)
from grip.regelhet.errors import KeyReusedError
from grip.sessions import SignedIn

BASIC, FINANCIAL = DataClass.BASIC, DataClass.FINANCIAL

router = APIRouter()

MANAGES = Depends(Requires(Permission.MANAGE_MANDATES))
type Manager = Annotated[SignedIn, MANAGES]

A_MANDATE = Subject(MANDATE, "mandaat", "Dit mandaat bestaat niet.")
A_HOLDING = Subject("mandaatregister#2", "functievervulling", "Dit staat niet in het mandaatregister.")
END = "mandaatregister#3#BEEINDIGING"
WITHDRAWAL = "mandaatregister#4#INTREKKING"
# What someone who decides and someone who withdraws from the register take turns on.
REGISTER = "grip-mandaatregister"


class RegisterRecorder(Recorder):
    permission = Permission.MANAGE_MANDATES

    def __init__(self, request: Request, key: Key, database: Database, writer: Manager) -> None:
        super().__init__(request, key, database, writer)


type OneRecorder = Annotated[RegisterRecorder, Depends()]


class OfFunction(WithSource):
    functie: uuid.UUID
    vanaf: Day

    def check(self, recorder: Recorder) -> None:
        super().check(recorder)
        recorder.text_exists("functie", self.functie)


class NewMandate(OfFunction):
    organisatie: uuid.UUID
    # Null for no maximum, so it has to be sent.
    maximum: Cents | None
    zelf_beslissen: Flag

    def check(self, recorder: Recorder) -> None:
        super().check(recorder)
        recorder.organisation_exists(self.organisatie, "Deze organisatie bestaat niet.")


class NewHolding(OfFunction):
    persoon: uuid.UUID

    def check(self, recorder: Recorder) -> None:
        super().check(recorder)
        recorder.person_exists(self.persoon, "Deze persoon bestaat niet.")


class NewEnd(WithSource):
    laatste_dag: Day


class Held(Answer):
    functie: Annotated[str, BASIC]
    # Null after the name was removed.
    functie_naam: Annotated[str | None, BASIC]
    vanaf: Annotated[str, BASIC, Field(json_schema_extra={"format": "date"})]
    laatste_dag: Annotated[str | None, BASIC, Field(json_schema_extra={"format": "date"})]
    # Whether it holds today.
    geldt: Annotated[bool, BASIC]


class Mandate(Held):
    mandaat: Annotated[str, BASIC]
    organisatie: Annotated[str, BASIC]
    organisatie_naam: Annotated[str | None, BASIC]
    # Null for no maximum.
    maximum: Annotated[int | None, FINANCIAL] = None
    zelf_beslissen: Annotated[bool, BASIC]


class Holding(Held):
    functievervulling: Annotated[str, BASIC]
    persoon: Annotated[str, BASIC]
    persoon_naam: Annotated[str | None, BASIC]


class Register(Answer):
    mandaten: Annotated[list[Mandate], BASIC]
    functievervullingen: Annotated[list[Holding], BASIC]


def decisions(grams: Sequence[Gram]) -> list[Gram]:
    """The approvals and rejections that count. A rejection ends its claim, and always counts."""
    gone = withdrawn(grams)
    return [
        gram for gram in grams if kind_of(gram) == REJECTION or (kind_of(gram) == APPROVAL and gram["id"] not in gone)
    ]


def no_decision_with_it(grams: Sequence[Gram], facts: Sequence[Gram]) -> None:
    mandate = facts[0]["fields"]["mandaat"]
    if any(gram["fields"]["mandaat"] == mandate for gram in decisions(grams)):
        raise HTTPException(409, "Met dit mandaat is al beslist. Leg een laatste dag vast in plaats van intrekken.")


def no_decision_in_it(grams: Sequence[Gram], facts: Sequence[Gram]) -> None:
    held = facts[0]["fields"]
    functions = {gram["fields"]["mandaat"]: gram["fields"]["functie"] for gram in grams if gram["basis"] == MANDATE}
    if any(
        (gram["fields"]["vastgelegd_door"], functions[gram["fields"]["mandaat"]]) == (held["persoon"], held["functie"])
        and held["vanaf"] <= gram["recorded_on"]
        for gram in decisions(grams)
    ):
        raise HTTPException(
            409, "Deze persoon heeft in deze functie al beslist. Leg een laatste dag vast in plaats van intrekken."
        )


def record_new(recorder: Recorder, subject: Subject, fact: str, new: OfFunction) -> Recorded:
    with recorder.unless_sent_before():
        new.check(recorder)
        has_room(recorder.regelhet.chronicle(), fact)
    # It has no text. Its identifier is that of the request, so the same request again is the same one.
    return recorder.record(fact, new.fields() | {subject.name: str(recorder.key)})


def withdraw_end(recorder: Recorder, subject: Subject, identifier: str, new: NewEnd) -> Recorded:
    """Withdraw the end that counts, when its day is the one that the user saw."""
    grams = recorder.regelhet.chronicle()
    root, facts = facts_about(grams, subject, identifier)
    ends = [gram for gram in facts if kind_of(gram) == END]
    of_that_day = [gram["id"] for gram in ends if gram["fields"]["laatste_dag"] == new.laatste_dag]
    with recorder.unless_sent_before():
        gone = withdrawn(grams)
        if root["id"] in gone:
            raise HTTPException(409, "Dit is al ingetrokken.")
        counting = {gram["id"] for gram in ends}.difference(gone)
        if not counting:
            raise HTTPException(409, "Er is geen laatste dag om in te trekken.")
        if counting.isdisjoint(of_that_day):
            raise HTTPException(409, "De laatste dag is intussen veranderd. Kijk eerst wat er nu staat.")
        new.check(recorder)
        has_room(grams, WITHDRAWAL)
    # Only the last one can count. When this was sent before, it can have been about an earlier one. The key is taken
    # then, so looking for the first answer records nothing.
    fields = {name: value for name, value in new.fields().items() if name != "laatste_dag"}
    for end in reversed(of_that_day):
        with suppress(KeyReusedError):
            return recorder.record(WITHDRAWAL, fields, end)
    raise KeyReusedError("the key is not of a withdrawal of one of these ends")


@router.get(
    "/mandaten",
    summary="Wie met welk mandaat mag beslissen",
    response_model_exclude_unset=True,
)
def read_register(request: Request, reader: Manager, database: Database) -> Register:
    register = with_names(database, request.app.state.regelhet.mandates())
    return Register.model_validate(readable_register(reader.access, register))


@router.post("/mandaten", status_code=201, summary="Leg het mandaat van een functie vast", dependencies=[MANAGES])
def record_mandate(new: NewMandate, recorder: OneRecorder) -> Recorded:
    return record_new(recorder, A_MANDATE, f"{A_MANDATE.basis}#MANDAAT", new)


@router.post(
    "/functievervullingen", status_code=201, summary="Leg vast wie een functie vervult", dependencies=[MANAGES]
)
def record_holding(new: NewHolding, recorder: OneRecorder) -> Recorded:
    return record_new(recorder, A_HOLDING, f"{A_HOLDING.basis}#FUNCTIEVERVULLING", new)


@router.post(
    "/mandaten/{id}/beeindigingen",
    status_code=201,
    summary="Leg de laatste dag van een mandaat vast",
    dependencies=[MANAGES],
)
def end_mandate(id: str, new: NewEnd, recorder: OneRecorder) -> Recorded:
    return recorder.record_about(A_MANDATE, id, END, new, new.fields())


@router.post(
    "/functievervullingen/{id}/beeindigingen",
    status_code=201,
    summary="Leg de laatste dag van iemand in een functie vast",
    dependencies=[MANAGES],
)
def end_holding(id: str, new: NewEnd, recorder: OneRecorder) -> Recorded:
    return recorder.record_about(A_HOLDING, id, END, new, new.fields())


@router.post(
    "/mandaten/{id}/beeindigingen/intrekkingen",
    status_code=201,
    summary="Trek de laatste dag van een mandaat in",
    dependencies=[MANAGES],
)
def withdraw_end_of_mandate(id: str, new: NewEnd, recorder: OneRecorder) -> Recorded:
    return withdraw_end(recorder, A_MANDATE, id, new)


@router.post(
    "/functievervullingen/{id}/beeindigingen/intrekkingen",
    status_code=201,
    summary="Trek de laatste dag van iemand in een functie in",
    dependencies=[MANAGES],
)
def withdraw_end_of_holding(id: str, new: NewEnd, recorder: OneRecorder) -> Recorded:
    return withdraw_end(recorder, A_HOLDING, id, new)


@router.post(
    "/mandaten/{id}/intrekkingen",
    status_code=201,
    summary="Trek een mandaat in dat ten onrechte is vastgelegd",
    dependencies=[MANAGES],
)
def withdraw_mandate(id: str, new: WithSource, recorder: OneRecorder) -> Recorded:
    take_turn(recorder.database, REGISTER)
    return recorder.record_about(A_MANDATE, id, WITHDRAWAL, new, new.fields(), no_decision_with_it)


@router.post(
    "/functievervullingen/{id}/intrekkingen",
    status_code=201,
    summary="Trek in dat iemand een functie vervult",
    dependencies=[MANAGES],
)
def withdraw_holding(id: str, new: WithSource, recorder: OneRecorder) -> Recorded:
    take_turn(recorder.database, REGISTER)
    return recorder.record_about(A_HOLDING, id, WITHDRAWAL, new, new.fields(), no_decision_in_it)
