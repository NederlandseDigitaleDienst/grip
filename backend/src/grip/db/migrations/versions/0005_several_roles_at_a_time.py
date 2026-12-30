"""A person can have several roles at a time, each with how much of the budget it shows"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"

TABLES = ("roltoekenning", "rolwijziging")
ROLES_BEFORE = "rol IN ('beheerder', 'team', 'team_totalen', 'meelezer')"
ROLES = "rol IN ('beheerder', 'team', 'meelezer')"
LEVELS = "budgetinzage = 'alles' OR (budgetinzage IN ('zonder_functieregels', 'alleen_totalen') AND rol <> 'beheerder')"
STILL_HOLDS = sa.text("tot IS NULL")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column("budgetinzage", sa.Text, nullable=False, server_default="alles"))
        op.alter_column(table, "budgetinzage", server_default=None)
        op.drop_constraint(op.f(f"ck_{table}_rol"), table, type_="check")
        rows = sa.table(table, sa.column("rol"), sa.column("budgetinzage"))
        op.execute(rows.update().where(rows.c.rol == "team_totalen").values(rol="team", budgetinzage="alleen_totalen"))
        op.create_check_constraint(op.f(f"ck_{table}_rol"), table, ROLES)
        op.create_check_constraint(op.f(f"ck_{table}_budgetinzage"), table, LEVELS)

    op.drop_index("uq_roltoekenning_geldig", "roltoekenning")
    op.create_index(
        "uq_roltoekenning_geldig",
        "roltoekenning",
        ["persoon_id", "rol", "organisatie_id"],
        unique=True,
        postgresql_where=STILL_HOLDS,
    )

    op.add_column("roltoekenning", sa.Column("beeindigd_door", sa.Uuid, nullable=True))
    op.create_foreign_key(
        op.f("fk_roltoekenning_beeindigd_door"), "roltoekenning", "persoon", ["beeindigd_door"], ["id"]
    )
    # A role ended when the next one came in its place, so whoever gave the next one ended it.
    op.execute(
        "UPDATE roltoekenning AS vorige SET beeindigd_door = volgende.toegekend_door FROM roltoekenning AS volgende "
        "WHERE volgende.persoon_id = vorige.persoon_id AND volgende.vanaf = vorige.tot AND volgende.id <> vorige.id"
    )

    op.alter_column("rolwijziging", "toegekend_op", new_column_name="besloten_op")
    op.alter_column("rolwijziging", "toegekend_door", new_column_name="besloten_door")
    op.execute(
        "ALTER TABLE rolwijziging RENAME CONSTRAINT fk_rolwijziging_toegekend_door TO fk_rolwijziging_besloten_door"
    )
    op.add_column("rolwijziging", sa.Column("beeindigt_id", sa.Uuid, nullable=True))
    op.create_foreign_key(
        op.f("fk_rolwijziging_beeindigt_id"), "rolwijziging", "roltoekenning", ["beeindigt_id"], ["id"]
    )
    # Decided when a new role took the previous one away. Finishing it now would leave the person with both.
    op.execute("UPDATE rolwijziging SET gestopt_op = now() WHERE gestopt_op IS NULL")


def downgrade() -> None:
    # A level that the tables before could not say breaks their check on purpose, and so do several roles at a time.
    # Without that, going down would quietly show someone more or less, or say so of a role that ended.
    for table in TABLES:
        op.drop_constraint(op.f(f"ck_{table}_budgetinzage"), table, type_="check")
        op.drop_constraint(op.f(f"ck_{table}_rol"), table, type_="check")
        rows = sa.table(table, sa.column("rol"), sa.column("budgetinzage"))
        totals = sa.and_(rows.c.rol == "team", rows.c.budgetinzage == "alleen_totalen")
        op.execute(rows.update().where(totals).values(rol="team_totalen", budgetinzage="alles"))
        op.execute(rows.update().where(rows.c.budgetinzage != "alles").values(rol=rows.c.budgetinzage))
        op.create_check_constraint(op.f(f"ck_{table}_rol"), table, ROLES_BEFORE)
        op.drop_column(table, "budgetinzage")
    op.drop_index("uq_roltoekenning_geldig", "roltoekenning")
    op.create_index(
        "uq_roltoekenning_geldig", "roltoekenning", ["persoon_id"], unique=True, postgresql_where=STILL_HOLDS
    )
    op.execute("DELETE FROM rolwijziging WHERE beeindigt_id IS NOT NULL")
    # Decided when a new role stood beside the others. Finishing it then would take the role of the person away.
    op.execute("UPDATE rolwijziging SET gestopt_op = now() WHERE gestopt_op IS NULL")
    op.drop_column("rolwijziging", "beeindigt_id")
    op.execute(
        "ALTER TABLE rolwijziging RENAME CONSTRAINT fk_rolwijziging_besloten_door TO fk_rolwijziging_toegekend_door"
    )
    op.alter_column("rolwijziging", "besloten_door", new_column_name="toegekend_door")
    op.alter_column("rolwijziging", "besloten_op", new_column_name="toegekend_op")
    op.drop_column("roltoekenning", "beeindigd_door")
