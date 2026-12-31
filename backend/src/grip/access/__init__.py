"""Who may read what and who may do what. Nothing outside this package looks at a role (GDR 0006 and 0023)."""

from collections.abc import Collection
from dataclasses import dataclass
from enum import StrEnum


class Role(StrEnum):
    """How someone belongs to this instance. What someone sees of the budget is a separate choice."""

    ADMINISTRATOR = "beheerder"
    TEAM = "team"
    # Someone of an organisation outside the team.
    READER = "meelezer"


class BudgetLevel(StrEnum):
    """How much of the budget someone sees."""

    ALL = "alles"
    # Also what is available, and not the function lines and what is about one of them.
    WITHOUT_FUNCTIONS = "zonder_functieregels"
    # Never an amount that shows what one function costs, so also not what is available when that would.
    TOTALS = "alleen_totalen"


class DataClass(StrEnum):
    BASIC = "basis"
    FINANCIAL = "financieel"
    # A total from which someone could work out what one function costs, by taking the rest off.
    DERIVABLE = "herleidbaar"
    # Who works on it, and every amount that is about one function.
    STAFFING = "inzet"
    # The rate of a person. No field has it yet and nobody may read it.
    RATE = "tarief"


class Permission(StrEnum):
    # Also for someone who is not signed in.
    PUBLIC = "openbaar"
    # Only about the person who is signed in, so also without a role.
    OWN_SESSION = "eigen_sessie"
    MANAGE_PEOPLE = "personen_beheren"
    # What of the budget someone reads is up to the data classes, per field.
    READ_BUDGET = "begroting_lezen"
    # What was recorded and when. Next to the totals of today it shows what one claim changed (GDR 0019).
    READ_HISTORY = "geschiedenis_lezen"
    # Everything that ends up in a fact: grants, the planning, claims, and the texts that they refer to.
    RECORD_BUDGET = "begroting_vastleggen"
    # Writing a request together, and sending it. Who decides on it is up to the regulation.
    REQUEST_EXPENSE = "uitgave_aanvragen"
    # Reading and recording who may decide on which amount (GDR 0036).
    MANAGE_MANDATES = "mandaten_beheren"
    # For every role, because the regulation says who may decide on which request (GDR 0037).
    DECIDE_REQUEST = "aanvraag_beslissen"


@dataclass(frozen=True)
class Access:
    """What one role grant says: how someone belongs, and how much of the budget that person sees."""

    role: Role
    level: BudgetLevel


READABLE = {
    BudgetLevel.ALL: {DataClass.BASIC, DataClass.FINANCIAL, DataClass.DERIVABLE, DataClass.STAFFING},
    BudgetLevel.WITHOUT_FUNCTIONS: {DataClass.BASIC, DataClass.FINANCIAL, DataClass.DERIVABLE},
    BudgetLevel.TOTALS: {DataClass.BASIC, DataClass.FINANCIAL},
}

ALLOWED = {
    Role.ADMINISTRATOR: {
        Permission.MANAGE_PEOPLE,
        Permission.READ_BUDGET,
        Permission.RECORD_BUDGET,
        Permission.REQUEST_EXPENSE,
        Permission.MANAGE_MANDATES,
        Permission.DECIDE_REQUEST,
    },
    Role.TEAM: {Permission.READ_BUDGET, Permission.REQUEST_EXPENSE, Permission.DECIDE_REQUEST},
    Role.READER: {Permission.READ_BUDGET, Permission.DECIDE_REQUEST},
}

# What someone may do because of the level, whatever the role.
ALLOWED_AT = {
    BudgetLevel.ALL: {Permission.READ_HISTORY},
    BudgetLevel.WITHOUT_FUNCTIONS: {Permission.READ_HISTORY},
    BudgetLevel.TOTALS: set[Permission](),
}


def may_read(held: Collection[Access], data_class: DataClass) -> bool:
    """The one function that decides who reads what: the sum of what each grant gives, so the widest level counts."""
    return any(data_class in READABLE[one.level] for one in held)


def may_do(held: Collection[Access], permission: Permission) -> bool:
    return any(permission in ALLOWED[one.role] | ALLOWED_AT[one.level] for one in held)
