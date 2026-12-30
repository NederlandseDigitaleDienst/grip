/** How a role is called on the screens. */

import type { Person } from './api';

export type Role = NonNullable<Person['rol']>;

export const ROLES: Record<Role, string> = {
  beheerder: 'Beheerder',
  team: 'Teamlid',
  team_totalen: 'Teamlid, ziet alleen totalen',
  meelezer: 'Meelezer',
};
