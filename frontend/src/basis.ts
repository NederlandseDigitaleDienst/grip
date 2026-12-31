/** A basis of a claim as it is filled in: a promise, a quote or a letter. */

import type { Errors } from './fields';
import { AMOUNT } from './fields';
import { cents } from './format';

export const BASES = [
  { value: 'toezegging', label: 'Toezegging' },
  { value: 'uitgebrachte_offerte', label: 'Offerte uitgebracht' },
  { value: 'aanvaarde_offerte', label: 'Offerte aanvaard' },
  { value: 'opdrachtbrief', label: 'Opdrachtbrief' },
];

/** What there is of this kind, in a sentence. */
export function basisName(kind: string): string {
  if (kind.endsWith('offerte')) return 'offerte';
  return kind === 'toezegging' || kind === 'opdrachtbrief' ? kind : 'toezegging, offerte of opdrachtbrief';
}

export interface Basis {
  kind: string;
  amount: string;
  promised: string;
  recorded: string;
  source: string;
}

export const emptyBasis = (): Basis => ({ kind: '', amount: '', promised: '', recorded: '', source: '' });

const AGREED = ['aanvaarde_offerte', 'opdrachtbrief'];

/** What is missing of a basis of which the kind was chosen. */
export function missingOfBasis(basis: Basis): Errors {
  const wrong: Errors = {};
  if (cents(basis.amount) === undefined) wrong.basisAmount = AMOUNT;
  if (!basis.source.trim()) wrong.basisSource = `Vul in waar de ${basisName(basis.kind)} uit blijkt.`;
  if (basis.kind === 'toezegging' && !basis.promised) {
    wrong.promised = 'Vul de dag van de toezegging in, zoals 01-03-2027.';
  }
  if (AGREED.includes(basis.kind) && !basis.recorded) {
    wrong.recorded = 'Vul de dag van vastlegging in, zoals 01-03-2027.';
  }
  return wrong;
}

/** What the API takes, with the identifier of the text of the source. */
export function basisContent(basis: Basis, source: string): Record<string, unknown> {
  const content: Record<string, unknown> = { soort: basis.kind, bedrag: cents(basis.amount), bron: source };
  if (basis.kind === 'toezegging') {
    content.dag_van_toezegging = basis.promised;
    content.dag_van_vastlegging = basis.recorded || null;
  } else if (AGREED.includes(basis.kind)) content.dag_van_vastlegging = basis.recorded;
  return content;
}

// How heavy each basis is, by the name a claim gives it. The amount of the heaviest one counts.
const WEIGHT = ['schatting', 'offerte_uitgebracht', 'goedkeuring', 'toezegging', 'offerte_aanvaard', 'opdrachtbrief'];
// The names of a claim for what is recorded as one of the choices.
const AS_CLAIMED: Record<string, string> = {
  uitgebrachte_offerte: 'offerte_uitgebracht',
  toezegging: 'toezegging',
  aanvaarde_offerte: 'offerte_aanvaard',
  opdrachtbrief: 'opdrachtbrief',
};

/** The choices that would change what counts for a claim with this basis. */
export function heavierBases(grondslag: string): typeof BASES {
  const now = WEIGHT.indexOf(grondslag);
  return BASES.filter((basis) => WEIGHT.indexOf(AS_CLAIMED[basis.value] ?? '') > now);
}
