/** The nearest year that has something, for someone who opens Grip in an empty one. */

import { ApiError, type Claim, type Grant, request } from './api';
import { FIRST, LAST } from './years';

export const holdsNothing = (claims: Claim[], grants: Grant[]) =>
  claims.length === 0 && !grants.some((grant) => grant.telt_mee);

// Each year is a computation of its own, so only a few are looked at. A later year goes first.
const STEPS = [1, -1, 2, -2];

async function hasSomething(year: number, left: () => boolean): Promise<boolean> {
  const path = `/begrotingen/${String(year)}`;
  if ((await request<Claim[]>(`${path}/claims`)).length) return true;
  if (left()) return false;
  return (await request<Grant[]>(`${path}/toekenningen`)).some((grant) => grant.telt_mee);
}

export async function nearestYear(from: number, left: () => boolean): Promise<number | null> {
  for (const year of STEPS.map((step) => from + step)) {
    if (year < FIRST || year > LAST) continue;
    if (left()) return null;
    try {
      if (await hasSomething(year, left)) return year;
    } catch (error) {
      // A year that cannot be read is passed over, so the others still count.
      if (!(error instanceof ApiError)) throw error;
    }
  }
  return null;
}
