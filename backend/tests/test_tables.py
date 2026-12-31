import uuid
from collections.abc import Iterator
from typing import Any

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
    Draft,
    Organisation,
    OrganisationIdentifier,
    Person,
    RoleChange,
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
def database_url() -> Iterator[str]:
    with scratch_database() as url:
        yield url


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


PERSON, OTHER, ORGANISATION = (uuid.UUID(int=number) for number in (1, 2, 3))
# Someone went from one role to the next, as Grip kept that before a person could have several roles.
OF_BEFORE = """
    INSERT INTO persoon (id) VALUES ('00000000-0000-0000-0000-000000000001'), ('00000000-0000-0000-0000-000000000002');
    INSERT INTO organisatie (id, naam) VALUES ('00000000-0000-0000-0000-000000000003', 'Dienst Voorbeeld');
    INSERT INTO roltoekenning (id, persoon_id, rol, organisatie_id, vanaf, tot, toegekend_door) VALUES
        ('00000000-0000-0000-0000-00000000000b', '00000000-0000-0000-0000-000000000001', 'team',
            '00000000-0000-0000-0000-000000000003', '2026-01-01', '2026-02-01', NULL),
        ('00000000-0000-0000-0000-00000000000c', '00000000-0000-0000-0000-000000000001', 'meelezer',
            '00000000-0000-0000-0000-000000000003', '2026-02-01', '2026-03-01', '00000000-0000-0000-0000-000000000002'),
        ('00000000-0000-0000-0000-00000000000d', '00000000-0000-0000-0000-000000000001', 'team_totalen',
            '00000000-0000-0000-0000-000000000003', '2026-03-01', NULL, '00000000-0000-0000-0000-000000000001'),
        ('00000000-0000-0000-0000-00000000000e', '00000000-0000-0000-0000-000000000002', 'beheerder',
            '00000000-0000-0000-0000-000000000003', '2026-01-01', NULL, NULL);
    INSERT INTO rolwijziging
        (id, persoon_id, rol, organisatie_id, toegekend_op, toegekend_door, in_rol, namens_id, gestopt_op) VALUES
        ('00000000-0000-0000-0000-000000000004', '00000000-0000-0000-0000-000000000001', 'team_totalen',
            '00000000-0000-0000-0000-000000000003', '2026-04-01', '00000000-0000-0000-0000-000000000002', 'beheerder',
            '00000000-0000-0000-0000-000000000003', NULL);
"""


def test_roles_of_before_become_a_role_with_a_level(database_url: str) -> None:
    engine = create_engine(database_url)
    with engine.begin() as connection:
        config = alembic_config(connection)
        command.upgrade(config, "0004")
        connection.execute(text(OF_BEFORE))
        before = connection.execute(text("SELECT * FROM roltoekenning ORDER BY id")).all()
        command.upgrade(config, "head")
        shown = "SELECT rol, budgetinzage, tot IS NULL, beeindigd_door FROM roltoekenning ORDER BY id"
        assert connection.execute(text(shown)).all() == [
            ("team", "alles", False, OTHER),
            ("meelezer", "alles", False, PERSON),
            ("team", "alleen_totalen", True, None),
            ("beheerder", "alles", True, None),
        ]
        # It was to take the role before it away. Now that would stay, so a person looks at it first.
        waiting = "SELECT rol, budgetinzage, besloten_door, beeindigt_id, gestopt_op IS NOT NULL FROM rolwijziging"
        assert connection.execute(text(waiting)).all() == [("team", "alleen_totalen", OTHER, None, True)]
        command.downgrade(config, "0004")
        assert connection.execute(text("SELECT * FROM roltoekenning ORDER BY id")).all() == before
        assert connection.execute(text("SELECT rol, toegekend_door FROM rolwijziging")).all() == [
            ("team_totalen", OTHER)
        ]
    engine.dispose()


def test_going_back_stops_a_role_that_still_waited(database_url: str) -> None:
    engine = create_engine(database_url)
    given, ending = uuid.UUID(int=4), uuid.UUID(int=5)
    with engine.begin() as connection:
        migrate(connection)
    with Session(engine) as database, database.begin():
        database.add_all([Person(id=PERSON), Organisation(id=ORGANISATION, name="Dienst Voorbeeld")])
        database.flush()
        held = {"person_id": PERSON, "organisation_id": ORGANISATION, "level": "alles"}
        reader = add(database, RoleGrant(role="meelezer", **held))
        decided = {"decided_at": func.now(), "decided_by": PERSON, "acting_role": "beheerder"}
        change = {**held, **decided, "on_behalf_of": ORGANISATION}
        database.add_all(
            [
                RoleChange(id=given, role="team", **change),
                RoleChange(id=ending, role="meelezer", ends=reader.id, **change),
            ]
        )
    with engine.begin() as connection:
        command.downgrade(alembic_config(connection), "0004")
        # Before the levels a new role took the place of the one before it, and nobody decided that here.
        waiting = connection.execute(text("SELECT id, rol, gestopt_op IS NOT NULL FROM rolwijziging")).all()
        assert waiting == [(given, "team", True)]
        assert connection.scalars(text("SELECT rol FROM roltoekenning WHERE tot IS NULL")).all() == ["meelezer"]
    engine.dispose()


@pytest.mark.parametrize(
    ("role", "level", "ended"),
    [
        ("beheerder", "alles", False),
        ("team", "zonder_functieregels", False),
        ("meelezer", "alleen_totalen", False),
        # The tables before would say that this person saw everything.
        ("team", "zonder_functieregels", True),
        ("meelezer", "alleen_totalen", True),
    ],
)
def test_going_back_never_changes_quietly_what_someone_sees(
    database_url: str, role: str, level: str, ended: bool
) -> None:
    engine = create_engine(database_url)
    person = {"person_id": PERSON, "organisation_id": ORGANISATION}
    with engine.begin() as connection:
        migrate(connection)
    with Session(engine) as database, database.begin():
        database.add_all([Person(id=PERSON), Organisation(id=ORGANISATION, name="Dienst Voorbeeld")])
        database.flush()
        database.add(RoleGrant(role=role, level=level, granted_until=func.now() if ended else None, **person))
        if role == "beheerder":
            database.add(RoleGrant(role="team", level="alles", **person))
    with pytest.raises(IntegrityError), engine.begin() as connection:
        command.downgrade(alembic_config(connection), "0004")
    engine.dispose()


def test_going_back_never_throws_away_an_explanation_that_was_sent(database_url: str) -> None:
    engine = create_engine(database_url)
    with engine.begin() as connection:
        migrate(connection)
        connection.execute(insert(TypedText).values(kind="toelichting", content="Verzonnen"))
    with pytest.raises(IntegrityError, match="ck_tekst_soort"), engine.begin() as connection:
        command.downgrade(alembic_config(connection), "0005")
    with engine.connect() as connection:
        assert "concept" in tables(connection)
    engine.dispose()


def test_going_back_never_throws_away_the_name_of_a_function(database_url: str) -> None:
    engine = create_engine(database_url)
    with engine.begin() as connection:
        migrate(connection)
        connection.execute(insert(TypedText).values(kind="functie", content="Directeur"))
    with pytest.raises(IntegrityError, match="ck_tekst_soort"), engine.begin() as connection:
        command.downgrade(alembic_config(connection), "0006")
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
    # Typed text as Yjs writes it, so that is the only column with bytes (GDR 0035).
    assert [column for column in ours if column[2] not in allowed] == [("concept", "document", "bytea")]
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
    add(session, RoleGrant(person_id=person.id, role="team", level="alles", organisation_id=organisation.id))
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


def test_a_person_has_the_same_role_for_the_same_organisation_once(
    session: Session, person: Person, organisation: Organisation
) -> None:
    other = add(session, Organisation(name="Team Voorbeeld", parent_id=organisation.id))

    def grant(role: str, level: str = "alles", on_behalf_of: Organisation = organisation) -> RoleGrant:
        return RoleGrant(person_id=person.id, role=role, level=level, organisation_id=on_behalf_of.id)

    first = add(session, grant("team"))
    first.granted_until = session.scalar(select(func.now()))
    session.flush()
    for row in (grant("team"), grant("beheerder"), grant("team", "alleen_totalen", other)):
        add(session, row)
    refuses(session, grant("team", "alleen_totalen"), "uq_roltoekenning_geldig")


@pytest.mark.parametrize(
    ("role", "level", "constraint"),
    [
        ("directeur", "alles", "rol"),
        ("team_totalen", "alles", "rol"),
        ("team", "niets", "budgetinzage"),
        ("beheerder", "alleen_totalen", "budgetinzage"),
    ],
)
def test_an_unknown_role_or_level_is_refused(
    session: Session, person: Person, organisation: Organisation, role: str, level: str, constraint: str
) -> None:
    grant = {"person_id": person.id, "role": role, "level": level, "organisation_id": organisation.id}
    refuses(session, RoleGrant(**grant), f"ck_roltoekenning_{constraint}")
    decided = {"decided_at": func.now(), "decided_by": person.id, "acting_role": "beheerder"}
    session.add_all([person, organisation])
    session.flush()
    change = RoleChange(**grant, **decided, on_behalf_of=organisation.id)
    refuses(session, change, f"ck_rolwijziging_{constraint}")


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
    ("columns", "constraint"),
    [
        ({"description": " "}, "ck_concept_omschrijving"),
        # The moment and the text come together, or not at all.
        ({"fixed_at": func.now()}, "ck_concept_vastgesteld"),
    ],
)
def test_a_draft_says_what_it_is_about_and_is_fixed_with_its_text(
    session: Session, person: Person, columns: dict[str, Any], constraint: str
) -> None:
    row = {"description": "Verzonnen", "document": b"", "made_by": person.id, **columns}
    refuses(session, Draft(**row), constraint)


def test_a_draft_cannot_name_a_text_without_the_moment(session: Session, person: Person) -> None:
    explanation = add(session, TypedText(kind="toelichting", content="Verzonnen"))
    row = Draft(description="Verzonnen", document=b"", made_by=person.id, explanation_id=explanation.id)
    refuses(session, row, "ck_concept_vastgesteld")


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
