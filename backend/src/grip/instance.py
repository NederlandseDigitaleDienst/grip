"""Whose administration this is, and who grants its budget (GDR 0034)."""

from sqlalchemy import Engine, inspect, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from grip.db.models import BudgetParty
from grip.settings import Settings


class OtherInstanceError(Exception):
    """It is not certain that the settings are those of the instance that this database is of."""


def keep_names(engine: Engine, settings: Settings) -> None:
    """Remember the identifiers the first time, and refuse to start with others after that. The names may change."""
    names = {
        "budgetontvanger": (settings.instance_id, settings.instance_name),
        "budgetverstrekker": (settings.granter_id, settings.granter_name),
    }
    configured = {role: identifier for role, (identifier, _) in names.items()}
    with Session(engine) as database:
        if not inspect(database.connection()).has_table(BudgetParty.__tablename__):
            raise OtherInstanceError("The tables are not up to date. Run the migrations before the server starts.")
        # One that is missing beside the other is not filled in, so any row at all means that this was set up before.
        first_time = database.scalar(select(BudgetParty.role).limit(1)) is None
    with Session(engine) as database, database.begin():
        if first_time:
            rows = [
                {"role": role, "identifier": identifier, "name": name} for role, (identifier, name) in names.items()
            ]
            database.execute(insert(BudgetParty).values(rows).on_conflict_do_nothing())
        parties = database.scalars(select(BudgetParty)).all()
        known = {party.role: party.identifier for party in parties}
        if known == configured:
            for party in parties:
                party.name = names[party.role][1]
    if known != configured:
        raise OtherInstanceError(
            f"This database was set up as {_text(known)}, but the settings say {_text(configured)}. These are "
            "chosen once, because every fact holds them. Correct GRIP_INSTANCE_ID and GRIP_GRANTER_ID, or use the "
            "database that belongs to them."
        )


def _text(identifiers: dict[str, str]) -> str:
    return " and ".join(f"{role} {identifier}" for role, identifier in sorted(identifiers.items()))
