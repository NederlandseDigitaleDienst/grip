"""Who may read what and who may do what. Nothing outside this package looks at a role (GDR 0006 and 0023)."""

from enum import StrEnum


class Role(StrEnum):
    ADMINISTRATOR = "beheerder"
    TEAM = "team"
    # Someone of the team who sees function lines only as a total.
    TEAM_TOTALS = "team_totalen"
    # Someone of an organisation outside the team.
    READER = "meelezer"


class DataClass(StrEnum):
    BASIC = "basis"
    FINANCIAL = "financieel"
    # Who works on it, and every amount that shows what one function costs.
    STAFFING = "inzet"
    # The rate of a person. No field has it yet and nobody may read it.
    RATE = "tarief"


class Permission(StrEnum):
    # Also for someone who is not signed in.
    PUBLIC = "openbaar"
    # Only about the person who is signed in, so also without a role.
    OWN_SESSION = "eigen_sessie"
    MANAGE_PEOPLE = "personen_beheren"
    # What of the budget a role reads is up to the data classes, per field.
    READ_BUDGET = "begroting_lezen"
    # What was recorded and when. Next to the totals of today it shows what one claim changed (GDR 0019).
    READ_HISTORY = "geschiedenis_lezen"
    # Everything that ends up in a fact: grants, the planning, claims, and the texts that they refer to.
    RECORD_BUDGET = "begroting_vastleggen"


READABLE = {
    Role.ADMINISTRATOR: {DataClass.BASIC, DataClass.FINANCIAL, DataClass.STAFFING},
    Role.TEAM: {DataClass.BASIC, DataClass.FINANCIAL, DataClass.STAFFING},
    Role.TEAM_TOTALS: {DataClass.BASIC, DataClass.FINANCIAL},
    Role.READER: {DataClass.BASIC, DataClass.FINANCIAL, DataClass.STAFFING},
}

ALLOWED = {
    Role.ADMINISTRATOR: {
        Permission.MANAGE_PEOPLE,
        Permission.READ_BUDGET,
        Permission.READ_HISTORY,
        Permission.RECORD_BUDGET,
    },
    Role.TEAM: {Permission.READ_BUDGET, Permission.READ_HISTORY},
    Role.TEAM_TOTALS: {Permission.READ_BUDGET},
    Role.READER: {Permission.READ_BUDGET, Permission.READ_HISTORY},
}


def may_read(role: Role | None, data_class: DataClass) -> bool:
    """The one function that decides who reads what."""
    return role is not None and data_class in READABLE[role]


def may_do(role: Role | None, permission: Permission) -> bool:
    return role is not None and permission in ALLOWED[role]
