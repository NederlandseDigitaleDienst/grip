"""The invented people of an example instance, and what each of them may see."""

from grip.access import Access, BudgetLevel, Role
from grip.example_instance.setup import ADMINISTRATOR, PEOPLE

BO, TESS, TOON, MEES, ZITA = [identifier for identifier, *_ in PEOPLE]

TEAM = Access(Role.TEAM, BudgetLevel.ALL)
TOTALS = Access(Role.TEAM, BudgetLevel.TOTALS)
READER = Access(Role.READER, BudgetLevel.ALL)
WITHOUT_FUNCTIONS = Access(Role.READER, BudgetLevel.WITHOUT_FUNCTIONS)
# Who sees the whole budget.
FULL = [ADMINISTRATOR, TEAM, READER]
# Everything that one role grant can say.
EVERY_ACCESS = [
    ADMINISTRATOR,
    *(Access(role, level) for role in (Role.TEAM, Role.READER) for level in BudgetLevel),
]

PERSON = {access: str(identifier) for identifier, _, access, _ in PEOPLE}


def called(access: Access) -> str:
    return f"{access.role} {access.level}"
