/** The mandate register as `GET /mandaten` gives it (GDR 0036), and how the screen groups it by function. */

import { day, euros } from './format';

interface Held {
  functie: string;
  functie_naam?: string | null;
  vanaf: string;
  laatste_dag: string | null;
  /** Whether it holds on the day of the server. */
  geldt: boolean;
}

export interface Mandate extends Held {
  mandaat: string;
  organisatie: string;
  organisatie_naam?: string | null;
  /** In cents, or null for no maximum. */
  maximum: number | null;
  zelf_beslissen: boolean;
}

export interface Holding extends Held {
  functievervulling: string;
  persoon: string;
  persoon_naam?: string | null;
}

export interface Register {
  mandaten: Mandate[];
  functievervullingen: Holding[];
}

export interface Fn {
  id: string;
  naam: string;
  mandates: Mandate[];
  holdings: Holding[];
}

export const named = (name: string | null | undefined) => name ?? 'Zonder naam';

export function functions(register: Register): Fn[] {
  const found = new Map<string, Fn>();
  function of(held: Held): Fn {
    let fn = found.get(held.functie);
    if (!fn) {
      fn = { id: held.functie, naam: named(held.functie_naam), mandates: [], holdings: [] };
      found.set(held.functie, fn);
    }
    return fn;
  }
  for (const mandate of register.mandaten) of(mandate).mandates.push(mandate);
  for (const holding of register.functievervullingen) of(holding).holdings.push(holding);
  return [...found.values()].sort((one, other) => one.naam.localeCompare(other.naam, 'nl'));
}

export const maximum = (mandate: Mandate) => (mandate.maximum === null ? 'Geen maximum' : `Tot ${euros(mandate.maximum)}`);

/** Today where the reader is, in the form of the API. */
function today(): string {
  const now = new Date();
  const two = (part: number) => String(part).padStart(2, '0');
  return `${String(now.getFullYear())}-${two(now.getMonth() + 1)}-${two(now.getDate())}`;
}

/** When something holds, held or will hold. */
export function period({ vanaf, laatste_dag: last, geldt }: Held): string {
  const until = last ? ` tot en met ${day(last)}` : '';
  if (geldt) return `Vanaf ${day(vanaf)}${until}`;
  if (vanaf > today()) return `Gaat in op ${day(vanaf)}${until && `, geldt${until}`}`;
  return `Gold vanaf ${day(vanaf)}${until}`;
}

interface OfRow {
  of: 'mandaten' | 'functievervullingen';
  id: string;
  vanaf: string;
  about: string;
}

/** A change that starts at a function, a mandate or a person in it. */
export type Change =
  | { kind: 'persoon'; fn: string; about: string }
  | (OfRow & { kind: 'beeindigen' | 'intrekken' })
  // `last` is the day that was shown, so that no other end is withdrawn.
  | (OfRow & { kind: 'eind_intrekken'; last: string });
