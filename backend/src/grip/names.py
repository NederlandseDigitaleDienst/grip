"""The texts and names behind the identifiers in an overview or the history, for what the reader may read.

A removed text is left out, and so is an identifier that belongs to nothing that Grip knows. The mandate register and
the requests have a null there.
"""

import uuid
from collections.abc import Callable, Collection, Iterable, Mapping
from functools import partial

from sqlalchemy import select
from sqlalchemy.orm import Session

from grip.access import Access
from grip.access.overview import Row
from grip.access.texts import NeverAboutAFunction, leave_out_contractors, may_read_added
from grip.db.models import Organisation, Person, TypedText
from grip.history import MANDATE, Entry, Gram


def add_names(database: Session, held: Collection[Access], readable: Row, others: NeverAboutAFunction) -> None:
    """Add to the overview that a reader gets. An identifier that was withheld gets no name."""
    leave_out_contractors(held, readable, others)
    tables = {**readable, "regels": readable["planning"]["regels"]}
    for table, field, identifier, look_up in FIELDS:
        rows = [
            row
            for row in tables[table]
            if may_read_added(held, table, field, others, row) and row.get(identifier) is not None
        ]
        names = look_up(database, (row[identifier] for row in rows))
        for row in rows:
            if row[identifier] in names:
                row[field] = names[row[identifier]]


def add_reasons(
    database: Session, held: Collection[Access], entries: Iterable[Entry], others: NeverAboutAFunction
) -> None:
    """Add to the part of the history that a reader gets what was typed as a reason."""
    reasons = [
        (entry.gegevens, reason)
        for entry in entries
        if (reason := entry.gegevens.reden) is not None
        and may_read_added(held, "geschiedenis", "toelichting", others, {"reden": reason})
    ]
    texts = _texts("reden", database, (reason for _, reason in reasons))
    for details, reason in reasons:
        if reason in texts:
            details.toelichting = texts[reason]


def with_names(database: Session, register: Row) -> Row:
    """The mandate register with a name, or null, beside every identifier that has one.

    Give it to nobody without grip.access.overview.readable_register.
    """
    named = {table: [dict(row) for row in rows] for table, rows in register.items()}
    _name_every(database, named, OF_THE_REGISTER)
    return named


def with_request_names(database: Session, requests: Iterable[Row], grams: Iterable[Gram]) -> list[Row]:
    """The requests with a name, or null, beside every identifier that has one.

    Give them to nobody without grip.access.requests.readable_request.
    """
    named: list[Row] = [
        {
            **request,
            "bevoegden": [dict(one) for one in request["bevoegden"]],
            "besluit": request["besluit"] and dict(request["besluit"]),
        }
        for request in requests
    ]
    authorised = [one for request in named for one in request["bevoegden"]]
    # Who decides cannot read the register, so what a mandate is comes along.
    mandates = {gram["fields"]["mandaat"]: gram["fields"] for gram in grams if gram["basis"] == MANDATE}
    of_mandate = ("functie", "organisatie")
    for one in authorised:
        one.update({field: mandates[one["mandaat"]][field] for field in of_mandate})
    tables: dict[str, list[Row]] = {
        "aanvragen": named,
        "bevoegden": authorised,
        "besluiten": [request["besluit"] for request in named if request["besluit"]],
    }
    _name_every(database, tables, OF_A_REQUEST)
    for one in authorised:
        for field in of_mandate:
            del one[field]
    return named


def _name_every(database: Session, tables: Mapping[str, list[Row]], fields: Iterable[NamedField]) -> None:
    for table, field, identifier, look_up in fields:
        names = look_up(database, (row[identifier] for row in tables[table] if row[identifier] is not None))
        for row in tables[table]:
            row[field] = names.get(row[identifier])


def _identifiers(values: Iterable[str]) -> dict[uuid.UUID, str]:
    found: dict[uuid.UUID, str] = {}
    for value in values:
        try:
            identifier = uuid.UUID(value)
        except ValueError:
            continue
        # Another spelling is another identifier in the facts, so it gets no name here.
        if str(identifier) == value:
            found[identifier] = value
    return found


def _texts(kind: str, database: Session, values: Iterable[str]) -> dict[str, str]:
    wanted = _identifiers(values)
    query = select(TypedText.id, TypedText.content).where(TypedText.kind == kind, TypedText.id.in_(wanted))
    return {wanted[identifier]: content for identifier, content in database.execute(query) if content is not None}


def _organisations(database: Session, values: Iterable[str]) -> dict[str, str]:
    wanted = _identifiers(values)
    query = select(Organisation.id, Organisation.name).where(Organisation.id.in_(wanted))
    return {wanted[identifier]: name for identifier, name in database.execute(query)}


def _people(database: Session, values: Iterable[str]) -> dict[str, str]:
    wanted = _identifiers(values)
    query = select(Person.id, Person.name).where(Person.id.in_(wanted))
    return {wanted[identifier]: name for identifier, name in database.execute(query) if name is not None}


type LookUp = Callable[[Session, Iterable[str]], dict[str, str]]
# The table and the field that is added to it, the identifier that it belongs to, and where to look that up.
type NamedField = tuple[str, str, str, LookUp]

FIELDS: tuple[NamedField, ...] = (
    ("claims", "omschrijving", "claim", partial(_texts, "claim")),
    ("claims", "opdrachtnemer_naam", "opdrachtnemer", _organisations),
    ("redenen", "toelichting", "reden", partial(_texts, "reden")),
    ("regels", "omschrijving", "begrotingsregel", partial(_texts, "begrotingsregel")),
    ("toekenningen", "omschrijving", "toekenning", partial(_texts, "toekenning")),
)
OF_THE_REGISTER: tuple[NamedField, ...] = (
    ("mandaten", "functie_naam", "functie", partial(_texts, "functie")),
    ("mandaten", "organisatie_naam", "organisatie", _organisations),
    ("functievervullingen", "functie_naam", "functie", partial(_texts, "functie")),
    ("functievervullingen", "persoon_naam", "persoon", _people),
)
OF_A_REQUEST: tuple[NamedField, ...] = (
    ("aanvragen", "omschrijving", "claim", partial(_texts, "claim")),
    ("aanvragen", "toelichting_tekst", "toelichting", partial(_texts, "toelichting")),
    ("aanvragen", "aanvrager_naam", "aanvrager", _people),
    ("aanvragen", "ten_gunste_van_naam", "ten_gunste_van", _people),
    ("aanvragen", "opdrachtnemer_naam", "opdrachtnemer", _organisations),
    ("aanvragen", "begrotingsregel_naam", "begrotingsregel", partial(_texts, "begrotingsregel")),
    ("aanvragen", "betaald_uit_naam", "betaald_uit", partial(_texts, "claim")),
    ("aanvragen", "beslisser_naam", "beslisser", _people),
    ("bevoegden", "persoon_naam", "persoon", _people),
    ("bevoegden", "functie_naam", "functie", partial(_texts, "functie")),
    ("bevoegden", "organisatie_naam", "organisatie", _organisations),
    ("besluiten", "beslisser_naam", "beslisser", _people),
    ("besluiten", "reden_tekst", "reden", partial(_texts, "reden")),
)
