"""A draft that people write together, and the text that it becomes"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"

KINDS_BEFORE = "soort IN ('activiteit', 'begrotingsregel', 'bron', 'claim', 'reden', 'toekenning')"
KINDS = "soort IN ('activiteit', 'begrotingsregel', 'bron', 'claim', 'reden', 'toekenning', 'toelichting')"


def upgrade() -> None:
    op.drop_constraint(op.f("ck_tekst_soort"), "tekst", type_="check")
    op.create_check_constraint(op.f("ck_tekst_soort"), "tekst", KINDS)
    op.create_table(
        "concept",
        sa.Column("id", sa.Uuid, nullable=False),
        sa.Column("omschrijving", sa.Text, nullable=False),
        sa.Column("aangemaakt_door", sa.Uuid, nullable=False),
        sa.Column("aangemaakt_op", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("document", sa.LargeBinary, nullable=False),
        sa.Column("vastgesteld_op", sa.DateTime(timezone=True)),
        sa.Column("toelichting_id", sa.Uuid),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_concept")),
        sa.ForeignKeyConstraint(["aangemaakt_door"], ["persoon.id"], name=op.f("fk_concept_aangemaakt_door")),
        sa.ForeignKeyConstraint(["toelichting_id"], ["tekst.id"], name=op.f("fk_concept_toelichting_id")),
        sa.CheckConstraint("btrim(omschrijving) <> ''", name=op.f("ck_concept_omschrijving")),
        sa.CheckConstraint("(vastgesteld_op IS NULL) = (toelichting_id IS NULL)", name=op.f("ck_concept_vastgesteld")),
    )


def downgrade() -> None:
    op.drop_table("concept")
    # An explanation that was sent breaks the check on purpose, because a fact names it.
    op.drop_constraint(op.f("ck_tekst_soort"), "tekst", type_="check")
    op.create_check_constraint(op.f("ck_tekst_soort"), "tekst", KINDS_BEFORE)
