"""The rows of Grip that can be changed. Facts and amounts live in RegelHet (GDR 0012 and 0021)."""

import uuid
from datetime import datetime
from typing import ClassVar

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, MetaData, Text, UniqueConstraint, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
        }
    )
    type_annotation_map: ClassVar = {str: Text, datetime: DateTime(timezone=True)}


class Person(Base):
    __tablename__ = "persoon"
    __table_args__ = (CheckConstraint("btrim(naam) <> ''", "naam"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Empty after the name was removed. The row stays, because facts refer to it.
    name: Mapped[str | None] = mapped_column("naam")


class SignInMethod(Base):
    __tablename__ = "inlogmiddel"
    __table_args__ = (
        UniqueConstraint("uitgever", "kenmerk"),
        CheckConstraint("uitgever = 'voorbeeld' OR uitgever ~ '^https://[^/]'", "uitgever"),
        CheckConstraint("btrim(kenmerk) <> ''", "kenmerk"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    person_id: Mapped[uuid.UUID] = mapped_column("persoon_id", ForeignKey("persoon.id"))
    # Who vouches for the person: "voorbeeld" for a fictional one, later the address of an OpenID Connect provider.
    issuer: Mapped[str] = mapped_column("uitgever")
    subject: Mapped[str] = mapped_column("kenmerk")


class SignInSession(Base):
    __tablename__ = "sessie"

    # The SHA-256 of what is in the cookie, so a copy of the database signs nobody in.
    fingerprint: Mapped[str] = mapped_column("vingerafdruk", primary_key=True)
    sign_in_method_id: Mapped[uuid.UUID] = mapped_column("inlogmiddel_id", ForeignKey("inlogmiddel.id"))
    expires_at: Mapped[datetime] = mapped_column("verloopt_op")


class Organisation(Base):
    __tablename__ = "organisatie"
    __table_args__ = (
        CheckConstraint("btrim(naam) <> ''", "naam"),
        CheckConstraint("onder_id <> id", "onder"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column("naam")
    # A programme or a team without a number of its own falls under an organisation that has one.
    parent_id: Mapped[uuid.UUID | None] = mapped_column("onder_id", ForeignKey("organisatie.id"))


class OrganisationIdentifier(Base):
    __tablename__ = "organisatie_kenmerk"
    __table_args__ = (
        CheckConstraint(
            "CASE soort"
            " WHEN 'tooi' THEN waarde ~ '^https://identifier\\.overheid\\.nl/tooi/id/[^/[:space:]]+/[^/[:space:]]+$'"
            " WHEN 'kvk' THEN waarde ~ '^[0-9]{8}$'"
            " WHEN 'oin' THEN waarde ~ '^[0-9]{8}[0-9A-Z]{12}$'"
            " ELSE false END",
            "waarde",
        ),
    )

    # The kind and the value are the key, so one identifier never belongs to two organisations.
    kind: Mapped[str] = mapped_column("soort", primary_key=True)
    value: Mapped[str] = mapped_column("waarde", primary_key=True)
    organisation_id: Mapped[uuid.UUID] = mapped_column("organisatie_id", ForeignKey("organisatie.id"))


class BudgetParty(Base):
    """The two that this instance is about. The identifiers never change, the names may (GDR 0034)."""

    __tablename__ = "budgetpartij"
    __table_args__ = (
        CheckConstraint("rol IN ('budgetontvanger', 'budgetverstrekker')", "rol"),
        CheckConstraint("btrim(kenmerk) <> ''", "kenmerk"),
        CheckConstraint("btrim(naam) <> ''", "naam"),
        UniqueConstraint("kenmerk"),
    )

    # The categories that the regulations name, so there is one of each.
    role: Mapped[str] = mapped_column("rol", primary_key=True)
    # The cell in RegelHet.
    identifier: Mapped[str] = mapped_column("kenmerk")
    name: Mapped[str] = mapped_column("naam")


A_ROLE = "rol IN ('beheerder', 'team', 'meelezer')"
# An administrator records the budget, so that one sees all of it.
A_LEVEL = (
    "budgetinzage = 'alles' OR (budgetinzage IN ('zonder_functieregels', 'alleen_totalen') AND rol <> 'beheerder')"
)


class RoleGrant(Base):
    __tablename__ = "roltoekenning"
    __table_args__ = (
        CheckConstraint(A_ROLE, "rol"),
        CheckConstraint(A_LEVEL, "budgetinzage"),
        CheckConstraint("tot >= vanaf", "tot"),
        # Once per role and organisation. Two levels at the same time would only make the lowest one mean nothing.
        Index(
            "uq_roltoekenning_geldig",
            "persoon_id",
            "rol",
            "organisatie_id",
            unique=True,
            postgresql_where=text("tot IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    person_id: Mapped[uuid.UUID] = mapped_column("persoon_id", ForeignKey("persoon.id"))
    role: Mapped[str] = mapped_column("rol")
    # How much of the budget the person sees with this role.
    level: Mapped[str] = mapped_column("budgetinzage")
    # On whose behalf the person acts in this role.
    organisation_id: Mapped[uuid.UUID] = mapped_column("organisatie_id", ForeignKey("organisatie.id"))
    granted_from: Mapped[datetime] = mapped_column("vanaf", server_default=func.now())
    # Empty as long as the person has the role.
    granted_until: Mapped[datetime | None] = mapped_column("tot")
    # Empty when Grip set the role up itself, such as that of the first administrator.
    granted_by: Mapped[uuid.UUID | None] = mapped_column("toegekend_door", ForeignKey("persoon.id"))
    # Empty as long as the person has the role, and when it ended by hand in the database.
    ended_by: Mapped[uuid.UUID | None] = mapped_column("beeindigd_door", ForeignKey("persoon.id"))


class RoleChange(Base):
    """A role that someone gave or ended, and that is decided and does not count.

    At most one waits for RegelHet to record it. The others were stopped, and stay until a person says what is right.
    """

    __tablename__ = "rolwijziging"
    __table_args__ = (CheckConstraint(A_ROLE, "rol"), CheckConstraint(A_LEVEL, "budgetinzage"))

    # The identifier that the role grant gets, when this gives a role.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    person_id: Mapped[uuid.UUID] = mapped_column("persoon_id", ForeignKey("persoon.id"))
    role: Mapped[str] = mapped_column("rol")
    # How much of the budget the person sees with this role.
    level: Mapped[str] = mapped_column("budgetinzage")
    organisation_id: Mapped[uuid.UUID] = mapped_column("organisatie_id", ForeignKey("organisatie.id"))
    # Empty when this gives a role.
    ends: Mapped[uuid.UUID | None] = mapped_column("beeindigt_id", ForeignKey("roltoekenning.id"))
    decided_at: Mapped[datetime] = mapped_column("besloten_op")
    decided_by: Mapped[uuid.UUID] = mapped_column("besloten_door", ForeignKey("persoon.id"))
    # The role and the organisation of who decided it, at that moment. The same fact again has to say the same.
    acting_role: Mapped[str] = mapped_column("in_rol")
    on_behalf_of: Mapped[uuid.UUID] = mapped_column("namens_id", ForeignKey("organisatie.id"))
    # Filled when RegelHet refused it, or when who decided it lost the role before it counted. Grip leaves it then.
    stopped_at: Mapped[datetime | None] = mapped_column("gestopt_op")


class TypedText(Base):
    __tablename__ = "tekst"
    __table_args__ = (
        CheckConstraint(
            "soort IN ('activiteit', 'begrotingsregel', 'bron', 'claim', 'functie', 'reden', 'toekenning', "
            "'toelichting')",
            "soort",
        ),
        CheckConstraint("btrim(inhoud) <> ''", "inhoud"),
    )

    # The identifier that a fact holds instead of the text.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column("soort")
    # Empty after the text was removed.
    content: Mapped[str | None] = mapped_column("inhoud")


class Draft(Base):
    """A request that people still write together (GDR 0035). It is no fact until it is sent."""

    __tablename__ = "concept"
    __table_args__ = (
        CheckConstraint("btrim(omschrijving) <> ''", "omschrijving"),
        CheckConstraint("(vastgesteld_op IS NULL) = (toelichting_id IS NULL)", "vastgesteld"),
    )

    # Also the identifier of the claim that the request becomes.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    description: Mapped[str] = mapped_column("omschrijving")
    made_by: Mapped[uuid.UUID] = mapped_column("aangemaakt_door", ForeignKey("persoon.id"))
    made_at: Mapped[datetime] = mapped_column("aangemaakt_op", server_default=func.now())
    # The typed text with where everyone typed, as Yjs writes it. Only grip.drafts.document reads or changes it.
    document: Mapped[bytes]
    # Filled when the request was sent. From then on the text is in that row, and this one does not change.
    fixed_at: Mapped[datetime | None] = mapped_column("vastgesteld_op")
    explanation_id: Mapped[uuid.UUID | None] = mapped_column("toelichting_id", ForeignKey("tekst.id"))
