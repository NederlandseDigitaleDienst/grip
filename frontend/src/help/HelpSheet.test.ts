import { DOMWrapper, flushPromises } from '@vue/test-utils';
import { describe, expect, it } from 'vitest';

import { cleanUp, screen, serve } from '../yearHarness';

cleanUp();

/** What each screen asks, so it stays and is not left for the sign-in screen. */
const SCREENS: [string, string, Record<string, unknown>][] = [
  [
    'Budget 2027',
    '',
    { '/begrotingen/2027': { redenen: [] }, '/begrotingen/2027/claims': [], '/begrotingen/2027/toekenningen': [] },
  ],
  [
    'Planning 2027',
    '&deel=planning',
    {
      '/begrotingen/2027/planning': {
        regels: [],
        activiteiten: [],
        functieregels_totaal: [],
        functieregels_afgeschermd: false,
      },
      '/begrotingen/2027/toekenningen': [],
    },
  ],
  [
    'Prognose 2027',
    '&deel=prognose',
    {
      '/begrotingen/2027/prognose': { claims_met_periode: [], claims_zonder_periode: [], claims_op_ander_budget: [] },
    },
  ],
  ['Geschiedenis 2027', '&deel=geschiedenis', { '/begrotingen/2027/geschiedenis': [] }],
  ['Personen', '&deel=personen', { '/personen': [], '/organisaties': [], '/rolverschillen': [] }],
];

const sheet = () => new DOMWrapper(document.body).find('nldd-sheet[accessible-label="Hulp"]');

async function helpAt(address: string) {
  const wrapper = await screen(address);
  await wrapper.find('nldd-menu-bar-item[text="Hulp"]').trigger('click');
  await flushPromises();
  return wrapper;
}

describe('the help', () => {
  it.each(SCREENS)('opens from the screen %s', async (heading, part, answers) => {
    serve(answers);
    const wrapper = await helpAt(`?jaar=2027${part}`);

    expect(wrapper.find('nldd-title[heading-level="1"]').attributes('text')).toBe(heading);
    expect(sheet().attributes('open')).toBeDefined();
  });

  it('is there for someone who is not signed in', async () => {
    serve({ '/personen/voorbeeld': [] });
    const wrapper = await helpAt('?jaar=2027');

    expect(wrapper.find('nldd-title[heading-level="1"]').attributes('text')).toBe('Inloggen');
    expect(sheet().attributes('open')).toBeDefined();
  });

  it('closes again', async () => {
    serve({});
    await helpAt('?jaar=2027');
    await sheet().trigger('close');

    expect(sheet().attributes('open')).toBeUndefined();
  });

  it('explains the words of the screens, in words that a user sees', async () => {
    serve({});
    await helpAt('?jaar=2027');
    const text = sheet().text();

    for (const word of ['Budget', 'Geclaimd', 'Voorzien', 'Beschikbaar', 'Tekort', 'Opdracht volgt nog', 'goedkeuring']) {
      expect(text).toContain(word);
    }
    for (const role of ['Beheerder', 'Teamlid', 'Meelezer', 'Alleen totalen']) expect(text).toContain(role);
    expect(text).toContain('Geen begrotingsregel');
    expect(text).not.toMatch(/\b(feit|feiten|kroniek|cel|cellen|regelwerk|RegelHet|RegelRecht|API)\b/i);
  });
});
