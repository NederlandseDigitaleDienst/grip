"""The changes of a role that are decided and do not count"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.create_table(
        "rolwijziging",
        sa.Column("id", sa.Uuid, nullable=False),
        sa.Column("persoon_id", sa.Uuid, nullable=False),
        sa.Column("rol", sa.Text, nullable=False),
        sa.Column("organisatie_id", sa.Uuid, nullable=False),
        sa.Column("toegekend_op", sa.DateTime(timezone=True), nullable=False),
        sa.Column("toegekend_door", sa.Uuid, nullable=False),
        sa.Column("in_rol", sa.Text, nullable=False),
        sa.Column("namens_id", sa.Uuid, nullable=False),
        sa.Column("gestopt_op", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rolwijziging")),
        sa.CheckConstraint(
            "rol IN ('beheerder', 'team', 'team_totalen', 'meelezer')", name=op.f("ck_rolwijziging_rol")
        ),
        sa.ForeignKeyConstraint(["persoon_id"], ["persoon.id"], name=op.f("fk_rolwijziging_persoon_id")),
        sa.ForeignKeyConstraint(["organisatie_id"], ["organisatie.id"], name=op.f("fk_rolwijziging_organisatie_id")),
        sa.ForeignKeyConstraint(["toegekend_door"], ["persoon.id"], name=op.f("fk_rolwijziging_toegekend_door")),
        sa.ForeignKeyConstraint(["namens_id"], ["organisatie.id"], name=op.f("fk_rolwijziging_namens_id")),
    )


def downgrade() -> None:
    op.drop_table("rolwijziging")
