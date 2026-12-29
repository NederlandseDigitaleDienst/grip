"""The texts behind the identifiers in a fact. A fact is never erased, and a text can be (GDR 0005 and 0021)."""

from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import AfterValidator, StringConstraints
from sqlalchemy.dialects.postgresql import insert

from grip.db import Database
from grip.db.models import TypedText
from grip.recording import RECORDS, Entered, Key, Recorded, TextKind, readable_text

router = APIRouter()


class NewText(Entered):
    soort: TextKind
    inhoud: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000), AfterValidator(readable_text)
    ]


@router.post("/teksten", status_code=201, summary="Leg een tekst vast om naar te verwijzen", dependencies=[RECORDS])
def add_text(new: NewText, key: Key, database: Database) -> Recorded:
    # The key becomes the identifier, so the same request again finds the text that it made.
    row = {"id": key, "kind": new.soort, "content": new.inhoud}
    database.execute(insert(TypedText).values(row).on_conflict_do_nothing())
    text = database.get_one(TypedText, key)
    if (text.kind, text.content) != (new.soort, new.inhoud):
        raise HTTPException(409, "Deze sleutel hoort bij iets anders. Er is nu niets vastgelegd.")
    return Recorded(id=str(key))
