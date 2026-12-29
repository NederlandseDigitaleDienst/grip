/** How the planning is shown. A column or row is there only when the API gave something for it. */

import type { BudgetLine, Planning } from './api';
import type { Figure } from './AmountList.vue';
import { euros } from './format';

const AMOUNTS = [
  ['ingediend', 'Ingediend'],
  ['huidig', 'Nu gepland'],
  ['verschil', 'Verschil'],
  ['geclaimd', 'Geclaimd'],
  ['voorzien', 'Voorzien'],
] as const;

export function lineColumns(lines: BudgetLine[]) {
  return AMOUNTS.filter(([field]) => lines.some((line) => line[field] !== undefined)).map(([field, label]) => ({
    field,
    label,
  }));
}

export function planningFigures(planning: Planning): Figure[] {
  const rows = [
    { label: 'Ingediend', cents: planning.ingediend },
    { label: 'Nu gepland', cents: planning.gepland },
    { label: 'Budget min nu gepland', cents: planning.verschil_met_budget },
    // Nothing without a line is no news.
    { label: 'Geclaimd zonder begrotingsregel', cents: planning.geclaimd_zonder_regel || undefined },
    { label: 'Voorzien zonder begrotingsregel', cents: planning.voorzien_zonder_regel || undefined },
  ];
  return rows.flatMap(({ label, cents }) => (cents === undefined ? [] : [{ label, amount: euros(cents) }]));
}

/** A year without budget lines can still have claims without one, or a budget that nothing is planned of. */
export function leftOver(planning: Planning): boolean {
  return Boolean(planning.verschil_met_budget || planning.geclaimd_zonder_regel || planning.voorzien_zonder_regel);
}

const readsFunctionLines = (planning: Planning) => planning.regels.some((line) => line.functie);

/** Whether there is a function line that this person gets neither by itself nor in a total. */
export function linesLeftOut(planning: Planning): boolean {
  return planning.functieregels_afgeschermd && !readsFunctionLines(planning);
}

export interface FunctionTotal {
  title: string;
  amount: string;
}

/** The function lines added up per activity, for who does not get them one by one. */
export function functionTotals(planning: Planning): FunctionTotal[] {
  if (readsFunctionLines(planning)) return [];
  return planning.functieregels_totaal.flatMap(({ activiteiten, bedrag }) => {
    if (bedrag === undefined) return [];
    // RegelHet puts activities with fewer than two function lines together. They have no names yet.
    const of = activiteiten.length === 1 ? 'Eén activiteit' : `${String(activiteiten.length)} activiteiten samen`;
    return [{ title: `${of}, nog zonder naam`, amount: euros(bedrag) }];
  });
}
