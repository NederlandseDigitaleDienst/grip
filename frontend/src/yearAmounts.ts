/** Amounts per year as they are filled in: one row for each year from the first one on. */

import { AMOUNT, type Errors } from './fields';
import { cents } from './format';
import { LAST } from './years';

export interface YearAmount {
  amount: string;
  indicative: boolean;
}

export const emptyYear = (): YearAmount => ({ amount: '', indicative: false });

/** The API takes at most twenty years. */
export const canAddYear = (first: number, rows: YearAmount[]) => rows.length < 20 && first + rows.length <= LAST;

export function missingAmounts(first: number, rows: YearAmount[]): Errors {
  const wrong: Errors = {};
  rows.forEach((row, index) => {
    if (cents(row.amount) === undefined) wrong[`amount-${String(first + index)}`] = AMOUNT;
  });
  return wrong;
}
