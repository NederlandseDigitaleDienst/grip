"""People, organisations and texts"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.create_table(
        "persoon",
        sa.Column("id", sa.Uuid, nullable=False),
        sa.Column("naam", sa.Text),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_persoon")),
        sa.CheckConstraint("btrim(naam) <> ''", name=op.f("ck_persoon_naam")),
    )
    op.create_table(
        "inlogmiddel",
        sa.Column("id", sa.Uuid, nullable=False),
        sa.Column("persoon_id", sa.Uuid, nullable=False),
        sa.Column("uitgever", sa.Text, nullable=False),
        sa.Column("kenmerk", sa.Text, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inlogmiddel")),
        sa.ForeignKeyConstraint(["persoon_id"], ["persoon.id"], name=op.f("fk_inlogmiddel_persoon_id")),
        sa.UniqueConstraint("uitgever", "kenmerk", name=op.f("uq_inlogmiddel_uitgever_kenmerk")),
        sa.CheckConstraint(
            "uitgever = 'voorbeeld' OR uitgever ~ '^https://[^/]'", name=op.f("ck_inlogmiddel_uitgever")
        ),
        sa.CheckConstraint("btrim(kenmerk) <> ''", name=op.f("ck_inlogmiddel_kenmerk")),
    )
    op.create_table(
        "organisatie",
        sa.Column("id", sa.Uuid, nullable=False),
        sa.Column("naam", sa.Text, nullable=False),
        sa.Column("onder_id", sa.Uuid),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_organisatie")),
        sa.ForeignKeyConstraint(["onder_id"], ["organisatie.id"], name=op.f("fk_organisatie_onder_id")),
        sa.CheckConstraint("btrim(naam) <> ''", name=op.f("ck_organisatie_naam")),
        sa.CheckConstraint("onder_id <> id", name=op.f("ck_organisatie_onder")),
    )
    op.create_table(
        "organisatie_kenmerk",
        sa.Column("soort", sa.Text, nullable=False),
        sa.Column("waarde", sa.Text, nullable=False),
        sa.Column("organisatie_id", sa.Uuid, nullable=False),
        sa.PrimaryKeyConstraint("soort", "waarde", name=op.f("pk_organisatie_kenmerk")),
        sa.ForeignKeyConstraint(
            ["organisatie_id"], ["organisatie.id"], name=op.f("fk_organisatie_kenmerk_organisatie_id")
        ),
        sa.CheckConstraint(
            "CASE soort"
            " WHEN 'tooi' THEN waarde ~ '^https://identifier\\.overheid\\.nl/tooi/id/[^/[:space:]]+/[^/[:space:]]+$'"
            " WHEN 'kvk' THEN waarde ~ '^[0-9]{8}$'"
            " WHEN 'oin' THEN waarde ~ '^[0-9]{8}[0-9A-Z]{12}$'"
            " ELSE false END",
            name=op.f("ck_organisatie_kenmerk_waarde"),
        ),
    )
    op.create_table(
        "roltoekenning",
        sa.Column("id", sa.Uuid, nullable=False),
        sa.Column("persoon_id", sa.Uuid, nullable=False),
        sa.Column("rol", sa.Text, nullable=False),
        sa.Column("organisatie_id", sa.Uuid, nullable=False),
        sa.Column("vanaf", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("tot", sa.DateTime(timezone=True)),
        sa.Column("toegekend_door", sa.Uuid),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_roltoekenning")),
        sa.ForeignKeyConstraint(["persoon_id"], ["persoon.id"], name=op.f("fk_roltoekenning_persoon_id")),
        sa.ForeignKeyConstraint(["organisatie_id"], ["organisatie.id"], name=op.f("fk_roltoekenning_organisatie_id")),
        sa.ForeignKeyConstraint(["toegekend_door"], ["persoon.id"], name=op.f("fk_roltoekenning_toegekend_door")),
        sa.CheckConstraint(
            "rol IN ('beheerder', 'team', 'team_totalen', 'meelezer')", name=op.f("ck_roltoekenning_rol")
        ),
        sa.CheckConstraint("tot >= vanaf", name=op.f("ck_roltoekenning_tot")),
    )
    op.create_index(
        "uq_roltoekenning_geldig",
        "roltoekenning",
        ["persoon_id"],
        unique=True,
        postgresql_where=sa.text("tot IS NULL"),
    )
    op.create_table(
        "tekst",
        sa.Column("id", sa.Uuid, nullable=False),
        sa.Column("soort", sa.Text, nullable=False),
        sa.Column("inhoud", sa.Text),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tekst")),
        sa.CheckConstraint(
            "soort IN ('activiteit', 'begrotingsregel', 'bron', 'claim', 'reden', 'toekenning')",
            name=op.f("ck_tekst_soort"),
        ),
        sa.CheckConstraint("btrim(inhoud) <> ''", name=op.f("ck_tekst_inhoud")),
    )


def downgrade() -> None:
    for table in ("tekst", "roltoekenning", "organisatie_kenmerk", "organisatie", "inlogmiddel", "persoon"):
        op.drop_table(table)
