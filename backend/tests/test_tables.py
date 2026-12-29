import uuid
from collections.abc import Iterator

import pytest
from alembic import command
from scratch_database import scratch_database
from sqlalchemy import Connection, Engine, create_engine, delete, func, insert, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from grip.db import alembic_config, migrate
from grip.db.models import (
    Base,
    BudgetParty,
    Organisation,
    OrganisationIdentifier,
    Person,
    RoleGrant,
    SignInMethod,
    TypedText,
)

TOOI = "https://identifier.overheid.nl/tooi/id/ministerie/mnre9999"


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    with scratch_database() as url:
        engine = create_engine(url)
        with engine.begin() as connection:
            migrate(connection)
        yield engine
        engine.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    with Session(engine) as session:
        yield session
        session.rollback()


@pytest.fixture
def person(session: Session) -> Person:
    return add(session, Person(name="Bo Voorbeeld"))


@pytest.fixture
def organisation(session: Session) -> Organisation:
    return add(session, Organisation(name="Dienst Voorbeeld"))


def add[Row: Base](session: Session, row: Row) -> Row:
    session.add(row)
    session.flush()
    return row


def refuses(session: Session, row: Base, constraint: str) -> None:
    with pytest.raises(IntegrityError, match=f'"{constraint}"'):
        add(session, row)
    session.rollback()


def tables(connection: Connection) -> set[str]:
    return set(inspect(connection).get_table_names())


def test_the_migrations_make_exactly_the_tables_of_the_code(engine: Engine) -> None:
    with engine.connect() as connection:
        command.check(alembic_config(connection))


def test_the_migrations_go_down_and_up_again() -> None:
    with scratch_database() as url:
        engine = create_engine(url)
        with engine.begin() as connection:
            migrate(connection)
            made = tables(connection)
            assert set(Base.metadata.tables) < made
            command.downgrade(alembic_config(connection), "base")
            assert tables(connection) == {"alembic_version"}
            migrate(connection)
            assert tables(connection) == made
        engine.dispose()


def test_the_identifiers_of_the_instance_are_not_thrown_away() -> None:
    with scratch_database() as url:
        engine = create_engine(url)
        with engine.begin() as connection:
            migrate(connection)
            connection.execute(insert(BudgetParty).values(role="budgetontvanger", identifier="proef", name="Proef"))
        with pytest.raises(RuntimeError, match="empty database"), engine.begin() as connection:
            command.downgrade(alembic_config(connection), "0002")
        with engine.connect() as connection:
            assert connection.scalar(select(BudgetParty.identifier)) == "proef"
            command.check(alembic_config(connection))
        engine.dispose()


def test_no_column_can_hold_an_amount_or_a_status(engine: Engine) -> None:
    query = text(
        "SELECT table_name, column_name, data_type FROM information_schema.columns "
        "WHERE table_schema NOT IN ('information_schema', 'pg_catalog')"
    )
    with engine.connect() as connection:
        columns = [(row.table_name, row.column_name, row.data_type) for row in connection.execute(query)]
    assert {table for table, _, _ in columns} == {*Base.metadata.tables, "alembic_version"}
    ours = [column for column in columns if column[0] != "alembic_version"]
    # The types that are allowed, so any other one, such as a number or JSON, is refused.
    allowed = {"uuid", "text", "timestamp with time zone"}
    assert [column for column in ours if column[2] not in allowed] == []
    forbidden = ("bedrag", "bsn", "burgerservicenummer", "saldo", "schaal", "stand", "status", "tarief", "totaal")
    assert [column for column in ours if any(word in column[1] for word in forbidden)] == []


def test_a_name_and_a_text_can_be_removed(session: Session, person: Person) -> None:
    reason = add(session, TypedText(kind="reden", content="Verzonnen reden"))
    person.name = None
    reason.content = None
    session.flush()
    session.expire_all()
    assert (person.name, reason.content) == (None, None)


def test_a_person_with_a_role_cannot_disappear(session: Session, person: Person, organisation: Organisation) -> None:
    add(session, RoleGrant(person_id=person.id, role="team", organisation_id=organisation.id))
    with pytest.raises(IntegrityError, match="fk_roltoekenning_persoon_id"):
        session.execute(delete(Person).where(Person.id == person.id))


def test_one_person_can_have_several_sign_in_methods(session: Session, person: Person) -> None:
    add(session, SignInMethod(person_id=person.id, issuer="voorbeeld", subject="bo"))
    add(session, SignInMethod(person_id=person.id, issuer="https://inloggen.example.nl/realms/grip", subject="bo"))
    other = add(session, Person(name="Tess Voorbeeld"))
    refuses(
        session,
        SignInMethod(person_id=other.id, issuer="voorbeeld", subject="bo"),
        "uq_inlogmiddel_uitgever_kenmerk",
    )


@pytest.mark.parametrize("issuer", ["", "Voorbeeld", "http://inloggen.example.nl", "https://", "bsn"])
def test_an_unknown_issuer_is_refused(session: Session, person: Person, issuer: str) -> None:
    refuses(session, SignInMethod(person_id=person.id, issuer=issuer, subject="bo"), "ck_inlogmiddel_uitgever")


def test_a_person_has_one_role_at_a_time(session: Session, person: Person, organisation: Organisation) -> None:
    def grant(role: str) -> RoleGrant:
        return RoleGrant(person_id=person.id, role=role, organisation_id=organisation.id)

    first = add(session, grant("team"))
    first.granted_until = session.scalar(select(func.now()))
    session.flush()
    add(session, grant("beheerder"))
    refuses(session, grant("meelezer"), "uq_roltoekenning_geldig")


def test_an_unknown_role_is_refused(session: Session, person: Person, organisation: Organisation) -> None:
    grant = RoleGrant(person_id=person.id, role="directeur", organisation_id=organisation.id)
    refuses(session, grant, "ck_roltoekenning_rol")


@pytest.mark.parametrize(("kind", "value"), [("tooi", TOOI), ("kvk", "00000001"), ("oin", "0" * 20)])
def test_an_identifier_belongs_to_one_organisation(
    session: Session, organisation: Organisation, kind: str, value: str
) -> None:
    add(session, OrganisationIdentifier(organisation_id=organisation.id, kind=kind, value=value))
    other = add(session, Organisation(name="Team Voorbeeld", parent_id=organisation.id))
    session.expunge_all()
    row = OrganisationIdentifier(organisation_id=other.id, kind=kind, value=value)
    refuses(session, row, "pk_organisatie_kenmerk")


def test_an_organisation_keeps_every_identifier(session: Session, organisation: Organisation) -> None:
    for kind, value in [("tooi", TOOI), ("kvk", "00000001"), ("kvk", "00000002"), ("oin", "0" * 10 + "AB" + "0" * 8)]:
        add(session, OrganisationIdentifier(organisation_id=organisation.id, kind=kind, value=value))


@pytest.mark.parametrize(
    ("kind", "value"),
    [
        ("kvk", "123456789"),
        ("kvk", " 00000001"),
        ("kvk", "00000001\n"),
        ("oin", "0" * 19),
        ("tooi", "mnre9999"),
        ("tooi", TOOI + " "),
        ("bsn", "123456789"),
    ],
)
def test_an_identifier_of_another_shape_is_refused(
    session: Session, organisation: Organisation, kind: str, value: str
) -> None:
    row = OrganisationIdentifier(organisation_id=organisation.id, kind=kind, value=value)
    refuses(session, row, "ck_organisatie_kenmerk_waarde")


def test_an_organisation_does_not_fall_under_itself(session: Session) -> None:
    identifier = uuid.uuid4()
    refuses(session, Organisation(id=identifier, name="Team", parent_id=identifier), "ck_organisatie_onder")


@pytest.mark.parametrize(
    ("table", "columns", "constraint"),
    [
        (Person, {"name": "  "}, "ck_persoon_naam"),
        (Organisation, {"name": ""}, "ck_organisatie_naam"),
        (TypedText, {"kind": "reden", "content": " "}, "ck_tekst_inhoud"),
        (TypedText, {"kind": "opmerking", "content": "Verzonnen"}, "ck_tekst_soort"),
    ],
)
def test_an_empty_text_or_an_unknown_kind_is_refused(
    session: Session, table: type[Base], columns: dict[str, str], constraint: str
) -> None:
    refuses(session, table(**columns), constraint)


@pytest.mark.parametrize(
    ("role", "identifier", "name", "constraint"),
    [
        ("subsidieverlener", "ander", "Ander", "ck_budgetpartij_rol"),
        ("budgetverstrekker", " ", "Ander", "ck_budgetpartij_kenmerk"),
        ("budgetverstrekker", "ander", " ", "ck_budgetpartij_naam"),
        ("budgetontvanger", "ander", "Ander", "pk_budgetpartij"),
        ("budgetverstrekker", "proef", "Ander", "uq_budgetpartij_kenmerk"),
    ],
)
def test_an_instance_has_two_parties_with_an_identifier_of_their_own(
    session: Session, role: str, identifier: str, name: str, constraint: str
) -> None:
    add(session, BudgetParty(role="budgetontvanger", identifier="proef", name="Proef"))
    session.expunge_all()
    refuses(session, BudgetParty(role=role, identifier=identifier, name=name), constraint)
