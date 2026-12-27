"""Sessions of people who signed in"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.create_table(
        "sessie",
        sa.Column("vingerafdruk", sa.Text, nullable=False),
        sa.Column("inlogmiddel_id", sa.Uuid, nullable=False),
        sa.Column("verloopt_op", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("vingerafdruk", name=op.f("pk_sessie")),
        sa.ForeignKeyConstraint(["inlogmiddel_id"], ["inlogmiddel.id"], name=op.f("fk_sessie_inlogmiddel_id")),
    )


def downgrade() -> None:
    op.drop_table("sessie")
