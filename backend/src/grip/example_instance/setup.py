"""The tables and the invented people of an example instance."""

import uuid

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from grip.access import Access, BudgetLevel, Role
from grip.db import migrate
from grip.db.models import Organisation, Person, RoleGrant, SignInMethod
from grip.sessions import EXAMPLE

MINISTRY = uuid.UUID("00000000-0000-4000-8000-000000000001")
PROGRAMME = uuid.UUID("00000000-0000-4000-8000-000000000002")
ADMINISTRATOR = Access(Role.ADMINISTRATOR, BudgetLevel.ALL)
WITHOUT_FUNCTIONS = Access(Role.READER, BudgetLevel.WITHOUT_FUNCTIONS)
PEOPLE = [
    (uuid.UUID("00000000-0000-4000-8000-000000000011"), "Bo Beheer", ADMINISTRATOR, PROGRAMME),
    (uuid.UUID("00000000-0000-4000-8000-000000000012"), "Tess Team", Access(Role.TEAM, BudgetLevel.ALL), PROGRAMME),
    (
        uuid.UUID("00000000-0000-4000-8000-000000000013"),
        "Toon Totaal",
        Access(Role.TEAM, BudgetLevel.TOTALS),
        PROGRAMME,
    ),
    (
        uuid.UUID("00000000-0000-4000-8000-000000000014"),
        "Mees Meelezer",
        Access(Role.READER, BudgetLevel.ALL),
        MINISTRY,
    ),
    (uuid.UUID("00000000-0000-4000-8000-000000000015"), "Zita Meelezer", WITHOUT_FUNCTIONS, MINISTRY),
]


class NotAnExampleError(Exception):
    """This database holds something that the example did not make."""


def is_only_an_example(database: Session) -> bool:
    # A role is always of a person and on behalf of an organisation, so these two cover the roles.
    strangers = [
        select(Person.id).where(Person.id.not_in([identifier for identifier, *_ in PEOPLE])),
        select(Organisation.id).where(Organisation.id.not_in([MINISTRY, PROGRAMME])),
        select(SignInMethod.id).where(SignInMethod.issuer != EXAMPLE),
    ]
    return not any(database.scalar(query.limit(1)) for query in strangers)


def prepare(engine: Engine) -> None:
    """Make the tables and the invented people. What someone changed in them since stays."""
    with Session(engine) as database, database.begin():
        # Two servers that start at the same time take turns.
        database.execute(select(func.pg_advisory_xact_lock(func.hashtext("grip-example"))))
        migrate(database.connection())
        if not is_only_an_example(database):
            raise NotAnExampleError(
                "GRIP_EXAMPLE_INSTANCE is on, but this database holds other people or organisations. "
                "Anyone could become their administrator."
            )
        if database.get(Organisation, MINISTRY) is None:
            database.add(Organisation(id=MINISTRY, name="Ministerie van Voorbeelden"))
            database.flush()
            database.add(Organisation(id=PROGRAMME, name="Programma Voorbeeld", parent_id=MINISTRY))
        for identifier, name, access, organisation in PEOPLE:
            if database.get(Person, identifier) is None:
                database.add(Person(id=identifier, name=name))
                database.flush()
                database.add(SignInMethod(person_id=identifier, issuer=EXAMPLE, subject=str(identifier)))
                grant = {"role": access.role, "level": access.level, "organisation_id": organisation}
                database.add(RoleGrant(person_id=identifier, **grant))
