"""The names that the instance was set up with"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.create_table(
        "budgetpartij",
        sa.Column("rol", sa.Text, nullable=False),
        sa.Column("kenmerk", sa.Text, nullable=False),
        sa.Column("naam", sa.Text, nullable=False),
        sa.PrimaryKeyConstraint("rol", name=op.f("pk_budgetpartij")),
        sa.UniqueConstraint("kenmerk", name=op.f("uq_budgetpartij_kenmerk")),
        sa.CheckConstraint("rol IN ('budgetontvanger', 'budgetverstrekker')", name=op.f("ck_budgetpartij_rol")),
        sa.CheckConstraint("btrim(kenmerk) <> ''", name=op.f("ck_budgetpartij_kenmerk")),
        sa.CheckConstraint("btrim(naam) <> ''", name=op.f("ck_budgetpartij_naam")),
    )


def downgrade() -> None:
    # So no server fills it in between.
    op.execute("LOCK TABLE budgetpartij IN ACCESS EXCLUSIVE MODE")
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT FROM budgetpartij)")):
        raise RuntimeError(
            "This database remembers the identifiers of its instance, and its facts hold them. Without the table the "
            "server would accept others. Use an empty database to go back further."
        )
    op.drop_table("budgetpartij")
