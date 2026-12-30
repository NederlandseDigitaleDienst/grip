import { flushPromises } from '@vue/test-utils';
import { describe, expect, it, vi } from 'vitest';

import { euros } from './format';
import { announced, api, cleanUp, held, type Reply, screen, serve, shown } from './yearHarness';

cleanUp();

function line(id: string, extra: Record<string, unknown> = {}): Record<string, unknown> {
  return { begrotingsregel: id, omschrijving: `Regel ${id}`, activiteit: 'a', functie: false, reden: null, ...extra };
}

function planningOf2027(planning: Record<string, unknown>): string[] {
  return serve({
    // Read when there is no line, to say what comes first.
    '/begrotingen/2027/toekenningen': [],
    '/begrotingen/2027/planning': {
      regels: [],
      activiteiten: [],
      functieregels_totaal: [],
      functieregels_afgeschermd: false,
      ...planning,
    },
  });
}

const open = () => screen('?jaar=2027&deel=planning');

describe('the planning', () => {
  it('shows the amounts of the API, also when they do not add up', async () => {
    const asked = planningOf2027({
      ingediend: 1_01,
      gepland: 2_02,
      verschil_met_budget: -3_03,
      geclaimd_zonder_regel: 4_04,
      voorzien_zonder_regel: 0,
      activiteiten: [{ activiteit: 'a' }],
      regels: [line('A', { ingediend: 5_05, huidig: 6_06, verschil: 7_07, geclaimd: 8_08, voorzien: 0 })],
    });
    const wrapper = await open();

    const given = [1_01, 2_02, -3_03, 4_04, 5_05, 6_06, 7_07, 8_08, 0];
    expect(shown(wrapper)).toEqual(given.map(euros).sort());
    expect(asked).toEqual(['/begrotingen/2027/planning']);
    expect(wrapper.text()).toContain('Regel A');
    expect(wrapper.text()).not.toContain('Niet alle bedragen worden aan je getoond.');
  });

  it('puts submitted next to current', async () => {
    planningOf2027({ activiteiten: [{ activiteit: 'a' }], regels: [line('A', { ingediend: 1, huidig: 2 })] });
    const header = (await open()).find('nldd-table-row[slot="header"]');

    expect(header.findAll('nldd-text-cell').map((cell) => cell.attributes('text'))).toEqual([
      'Regel',
      'Ingediend',
      'Nu gepland',
    ]);
  });

  it('has no column or row for what was left out', async () => {
    planningOf2027({ activiteiten: [{ activiteit: 'a' }], regels: [line('A', { omschrijving: undefined })] });
    const wrapper = await open();

    expect(wrapper.findAll('nldd-table-row[slot="header"] nldd-text-cell')).toHaveLength(1);
    expect(wrapper.find('nldd-list').exists()).toBe(false);
    expect(wrapper.text()).toContain('Begrotingsregel');
    expect(shown(wrapper)).toEqual([]);
    expect(wrapper.text()).toContain('Niet alle bedragen worden aan je getoond.');
  });

  it('gives the added up function lines to who does not get them one by one', async () => {
    planningOf2027({
      activiteiten: [{ activiteit: 'a' }],
      regels: [line('A', { huidig: 1_00 })],
      functieregels_totaal: [{ activiteiten: ['a', 'b'], bedrag: 9_00 }],
    });
    const wrapper = await open();

    expect(wrapper.find('nldd-list[accessible-label="Functieregels, opgeteld"]').exists()).toBe(true);
    expect(shown(wrapper)).toContain(euros(9_00));
  });

  it('does not repeat the total for who reads the function lines', async () => {
    planningOf2027({
      activiteiten: [{ activiteit: 'a' }],
      regels: [line('A', { functie: true, huidig: 1_00 })],
      functieregels_totaal: [{ activiteiten: ['a'], bedrag: 9_00 }],
    });

    expect((await open()).html()).not.toContain('Functieregels, opgeteld');
  });

  it('says that nothing was planned in an empty year', async () => {
    planningOf2027({ gepland: 0, verschil_met_budget: 0 });
    const wrapper = await open();

    expect(wrapper.find('nldd-inline-dialog').attributes('text')).toBe('Voor 2027 is nog geen planning vastgelegd');
    expect(wrapper.find('nldd-table').exists()).toBe(false);
  });

  it('does not call a planning empty of which this person gets nothing', async () => {
    planningOf2027({ activiteiten: [{ activiteit: 'a' }], functieregels_afgeschermd: true });

    expect((await open()).find('nldd-inline-dialog').attributes('text')).toBe(
      'Van de planning van 2027 is voor jou niets te zien',
    );
  });

  it('keeps the part when the year changes', async () => {
    const asked = planningOf2027({});
    const wrapper = await open();
    await wrapper.find('nldd-menu-item[text="2028"]').trigger('select');
    await flushPromises();

    expect(location.search).toBe('?jaar=2028&deel=planning');
    expect(asked).toContain('/begrotingen/2028/planning');
  });

  it('links to the other parts of the same year', async () => {
    vi.setSystemTime(new Date('2026-06-01'));
    planningOf2027({});
    const tabs = (await open()).findAll('nldd-tab-bar-item');

    expect(tabs.map((tab) => [tab.attributes('href'), tab.attributes('current') !== undefined])).toEqual([
      ['?jaar=2027', false],
      ['?jaar=2027&deel=planning', true],
      ['?jaar=2027&deel=prognose', false],
    ]);
    vi.useRealTimers();
  });

  it.each([
    [403, 'nldd-inline-dialog', 'Je hebt nog geen rol. Vraag de beheerder om een rol.'],
    [503, 'nldd-banner', 'Nu niet.'],
  ])('says what is wrong on %i', async (status, tag, text) => {
    serve({}, status);
    const wrapper = await open();

    expect(wrapper.find(tag).attributes('text')).toBe(text);
    expect(shown(wrapper)).toEqual([]);
  });

  it('asks to sign in when the session ended', async () => {
    serve({ '/personen/voorbeeld': [] });
    const wrapper = await open();

    expect(wrapper.find('nldd-title[heading-level="1"]').attributes('text')).toBe('Inloggen');
  });

  it('does not read typed text as markup', async () => {
    planningOf2027({ activiteiten: [{ activiteit: 'a' }], regels: [line('A', { omschrijving: '**x**' })] });
    const wrapper = await open();

    expect(wrapper.find('nldd-text-cell[row-header] p').text()).toBe('**x**');
  });
});

describe('the lines of the planning', () => {
  it('tells two added up totals apart from their activities', async () => {
    planningOf2027({
      activiteiten: [{ activiteit: 'a' }],
      functieregels_totaal: [
        { activiteiten: ['a'], bedrag: 1_00 },
        { activiteiten: ['b', 'c'], bedrag: 2_00 },
      ],
    });
    const rows = (await open()).findAll('nldd-list[accessible-label="Functieregels, opgeteld"] nldd-list-item');

    expect(rows.map((row) => row.find('nldd-text-cell').attributes('text'))).toEqual([
      'Eén activiteit, nog zonder naam',
      '2 activiteiten samen, nog zonder naam',
    ]);
  });

  it('marks a function line and no other', async () => {
    planningOf2027({
      activiteiten: [{ activiteit: 'a' }],
      regels: [line('A', { functie: true }), line('B')],
    });
    const cells = (await open()).findAll('nldd-text-cell[row-header]');

    expect(cells.map((cell) => cell.attributes('supporting-text'))).toEqual(['Functie', undefined]);
  });

  it('never breaks an amount', async () => {
    planningOf2027({ activiteiten: [{ activiteit: 'a' }], gepland: 1, regels: [line('A', { huidig: 1 })] });
    const wrapper = await open();
    const table = wrapper.find('nldd-table');

    expect(table.attributes('columns')).toBe('minmax(12rem, 2fr) minmax(max-content, 1fr)');
    expect(table.attributes('sm-columns')).toBe('minmax(8rem, 2fr) minmax(max-content, 1fr)');
    const amounts = wrapper.findAll('nldd-text-cell[horizontal-alignment="right"]');
    expect(amounts.map((cell) => cell.attributes('min-width'))).toEqual(amounts.map(() => 'max-content'));
  });

  it.each([
    ['verschil_met_budget', 'Budget min nu gepland'],
    ['geclaimd_zonder_regel', 'Geclaimd zonder begrotingsregel'],
    ['voorzien_zonder_regel', 'Voorzien zonder begrotingsregel'],
  ])('shows %s in a year without lines', async (field, label) => {
    planningOf2027({ [field]: 3_00 });
    const wrapper = await open();

    expect(wrapper.find('nldd-inline-dialog').exists()).toBe(false);
    expect(wrapper.find(`nldd-text-cell[text="${label}"]`).exists()).toBe(true);
    expect(shown(wrapper)).toEqual([euros(3_00)]);
  });

  const NOT_ALL = 'Niet alle begrotingsregels worden getoond.';

  it('says that not all lines are shown when a function line is left out', async () => {
    planningOf2027({
      activiteiten: [{ activiteit: 'a' }],
      regels: [line('A', { huidig: 1_00 })],
      functieregels_afgeschermd: true,
    });

    expect((await open()).text()).toContain(NOT_ALL);
  });

  it.each([
    ['the function line is there', [line('A', { functie: true })], true],
    ['nothing is left out', [line('A')], false],
  ])('does not say that when %s', async (_case, regels, afgeschermd) => {
    planningOf2027({ activiteiten: [{ activiteit: 'a' }], regels, functieregels_afgeschermd: afgeschermd });

    expect((await open()).text()).not.toContain(NOT_ALL);
  });
});

const PLANNING = { regels: [], activiteiten: [], functieregels_totaal: [], functieregels_afgeschermd: false };

describe('the year of a screen that only reads', () => {
  it.each<[string, Reply]>([
    ['answer', [200, { ...PLANNING, gepland: 7_00, verschil_met_budget: 7_00 }]],
    ['error', [503, { detail: 'Te laat.' }]],
  ])('does not show the %s of a year that was left', async (_case, late) => {
    const first = held();
    const next = held();
    api(async (path) => {
      if (path.endsWith('/toekenningen')) return [200, []];
      if (path.includes('/2027/')) {
        await first.answer;
        return late;
      }
      await next.answer;
      return [200, PLANNING];
    });
    const wrapper = await open();
    await wrapper.find('nldd-menu-item[text="2028"]').trigger('select');
    first.release();
    await flushPromises();

    expect(wrapper.find('nldd-banner').exists()).toBe(false);
    expect(shown(wrapper)).toEqual([]);
    expect(wrapper.find('nldd-inline-dialog').attributes('variant')).toBe('loading');
    next.release();
  });

  it('asks again after it failed', async () => {
    let attempts = 0;
    api((path) => {
      if (path.endsWith('/toekenningen')) return [200, []];
      return ++attempts === 1 ? [503, { detail: 'Nu niet.' }] : [200, PLANNING];
    });
    const wrapper = await open();
    await wrapper.find('nldd-button[text="Probeer opnieuw"]').trigger('click');
    await flushPromises();

    expect(attempts).toBe(2);
    expect(wrapper.find('nldd-banner').exists()).toBe(false);
    expect(wrapper.find('nldd-inline-dialog').attributes('text')).toBe('Voor 2027 is nog geen planning vastgelegd');
  });

  it.each([
    ['that the year is there', [200, { ...PLANNING, gepland: 1, activiteiten: [{}] }], 'Planning 2027 is opgehaald'],
    ['that there is nothing', [200, PLANNING], 'Voor 2027 is nog geen planning vastgelegd'],
    ['that there is no role', [403, {}], 'Je hebt nog geen rol. Vraag de beheerder om een rol.'],
  ] as [string, Reply, string][])('tells a screen reader %s', async (_case, reply, said) => {
    api((path) => (path.endsWith('/toekenningen') ? [200, []] : reply));

    expect(announced(await open())).toBe(said);
  });
});
