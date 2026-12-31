"""The name of a function is a text"""

from alembic import op

revision = "0007"
down_revision = "0006"

KINDS_BEFORE = "soort IN ('activiteit', 'begrotingsregel', 'bron', 'claim', 'reden', 'toekenning', 'toelichting')"
KINDS = "soort IN ('activiteit', 'begrotingsregel', 'bron', 'claim', 'functie', 'reden', 'toekenning', 'toelichting')"


def upgrade() -> None:
    op.drop_constraint(op.f("ck_tekst_soort"), "tekst", type_="check")
    op.create_check_constraint(op.f("ck_tekst_soort"), "tekst", KINDS)


def downgrade() -> None:
    # The name of a function breaks the check on purpose, because a fact names it.
    op.drop_constraint(op.f("ck_tekst_soort"), "tekst", type_="check")
    op.create_check_constraint(op.f("ck_tekst_soort"), "tekst", KINDS_BEFORE)
