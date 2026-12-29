/** How a role is called on the screens, and how much of the budget someone sees with it. */

import type { BudgetLevel, HeldRole, Role } from './api';

export const ROLES: Record<Role, string> = {
  beheerder: 'Beheerder',
  team: 'Teamlid',
  meelezer: 'Meelezer',
};

/** The one that shows the least comes first, and is what a new role starts from. */
export const LEVELS: Record<BudgetLevel, string> = {
  alleen_totalen: 'Alleen totalen',
  zonder_functieregels: 'Alles behalve functieregels',
  alles: 'Alles',
};
export const LEAST: BudgetLevel = 'alleen_totalen';

/** An administrator always sees everything, so nothing is said about that. */
export function described(role: Role, level: BudgetLevel, organisation?: string): string {
  const name = organisation ? `${ROLES[role]} namens ${organisation}` : ROLES[role];
  return role === 'beheerder' ? name : `${name}, ziet ${LEVELS[level].toLowerCase()}`;
}

export const describedRole = (role: HeldRole) => described(role.rol, role.budgetinzage, role.organisatie.naam);
