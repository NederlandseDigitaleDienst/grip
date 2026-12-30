/**
 * The activities to choose from. The API names no activity (GDR 0031), so one is told apart by the names of its
 * budget lines.
 */

import type { BudgetLine } from './api';

export function activityChoices(lines: BudgetLine[]): { id: string; label: string }[] {
  const names = new Map<string, string[]>();
  for (const line of lines) {
    const name = `${line.omschrijving ?? 'Begrotingsregel'}${line.functie ? ' (functie)' : ''}`;
    names.set(line.activiteit, [...(names.get(line.activiteit) ?? []), name]);
  }
  return [...names].map(([id, of]) => ({ id, label: `Die van ${of.join(', ')}` }));
}
