import { flushPromises } from '@vue/test-utils';
import { describe, expect, it } from 'vitest';

import { euros } from './format';
import { announced, api, cleanUp, held, type Reply, screen, serve, shown } from './yearHarness';

cleanUp();

const EMPTY = { claims_met_periode: [], claims_zonder_periode: [], claims_op_ander_budget: [] };

function claim(id: string): Record<string, unknown> {
  return { claim: id, omschrijving: `Claim ${id}`, soort: 'opdracht' };
}

function forecastOf2027(forecast: Record<string, unknown>, more: Record<string, unknown> = {}): string[] {
  return serve({
    '/begrotingen/2027/prognose': { ...EMPTY, ...forecast },
    '/begrotingen/2027/claims': [claim('A'), claim('B')],
    ...more,
  });
}

const open = () => screen('?jaar=2027&deel=prognose');
const period = { begin: '2027-01-01', eind: '2027-03-31' };
const titles = (wrapper: Awaited<ReturnType<typeof open>>) =>
  wrapper.findAll('nldd-title[heading-level="2"]').map((title) => title.attributes('text'));

describe('the forecast', () => {
  it('shows the amounts of the API, also when they do not add up', async () => {
    forecastOf2027({
      betaald_in_het_jaar: 1_01,
      blijft_over: -2_02,
      betaald_in_een_ander_jaar: 3_03,
      niet_ingedeeld: 4_04,
      te_veel_ingedeeld: 0,
      bedrag_zonder_periode: 5_05,
      claims_met_periode: [
        { claim: 'A', bedrag: 6_06, in_het_jaar: 7_07, niet_ingedeeld: 8_08, perioden: [{ ...period, bedrag: 9_09 }] },
      ],
      claims_zonder_periode: [{ claim: 'B', bedrag: 10_10 }],
    });
    const wrapper = await open();

    const given = [1_01, -2_02, 3_03, 4_04, 5_05, 6_06, 7_07, 8_08, 9_09, 10_10];
    expect(shown(wrapper)).toEqual(given.map(euros).sort());
    expect(wrapper.text()).not.toContain('Niet alle bedragen worden aan je getoond.');
    expect(titles(wrapper)).toEqual(['Met betaalperiode', 'Zonder betaalperiode']);
    expect(wrapper.text()).toContain('Claim A');
    expect(wrapper.text()).toContain('1 januari 2027 tot en met 31 maart 2027');
  });

  it('names a claim on the budget of another year from that year', async () => {
    const asked = forecastOf2027(
      { claims_op_ander_budget: [{ claim: 'C', begrotingsjaar: 2026, perioden: [period] }] },
      { '/begrotingen/2026/claims': [claim('C')] },
    );
    const wrapper = await open();

    expect(asked).toEqual(['/begrotingen/2027/prognose', '/begrotingen/2026/claims']);
    expect(titles(wrapper)).toEqual(['Op het budget van een ander jaar']);
    expect(wrapper.text()).toContain('Claim C');
    expect(wrapper.text()).toContain('Budget 2026');
  });

  it('has no amount for what was left out', async () => {
    forecastOf2027({ claims_met_periode: [{ claim: 'A', perioden: [period] }], claims_zonder_periode: [{ claim: 'B' }] });
    const wrapper = await open();

    expect(shown(wrapper)).toEqual([]);
    expect(wrapper.find('nldd-list[accessible-label="Totalen"] nldd-list-item').exists()).toBe(false);
    expect(wrapper.text()).toContain('Claim B');
    expect(wrapper.text()).toContain('Niet alle bedragen worden aan je getoond.');
  });

  it('asks no claims and says so when there is nothing to pay', async () => {
    const asked = forecastOf2027({ betaald_in_het_jaar: 0, blijft_over: 1_00 });
    const wrapper = await open();

    expect(asked).toEqual(['/begrotingen/2027/prognose']);
    expect(wrapper.find('nldd-inline-dialog').attributes('text')).toBe('Voor 2027 is nog niets te betalen vastgelegd');
  });
});

describe('what a forecast reports besides the periods', () => {
  it('gives what is divided too much, in the totals and at the claim', async () => {
    forecastOf2027({
      te_veel_ingedeeld: 3_00,
      claims_met_periode: [{ claim: 'A', te_veel_ingedeeld: 4_00, perioden: [period] }],
    });
    const wrapper = await open();

    expect(wrapper.find('nldd-text-cell[text="Te veel over perioden verdeeld"]').exists()).toBe(true);
    expect(wrapper.text()).toContain(`Te veel verdeeld: ${euros(4_00)}`);
    expect(shown(wrapper)).toEqual([euros(3_00), euros(4_00)].sort());
  });

  it('gives what is paid on the budget of another year, in total and per claim', async () => {
    forecastOf2027(
      {
        bedrag_op_ander_budget: 5_00,
        claims_op_ander_budget: [{ claim: 'C', begrotingsjaar: 2026, in_het_jaar: 6_00, perioden: [] }],
      },
      { '/begrotingen/2026/claims': [claim('C')] },
    );
    const wrapper = await open();

    expect(wrapper.find('nldd-text-cell[text="Op het budget van een ander jaar, in 2027"]').exists()).toBe(true);
    expect(wrapper.find(`nldd-list-item nldd-text-cell[text="${euros(6_00)}"]`).exists()).toBe(true);
    expect(shown(wrapper)).toEqual([euros(5_00), euros(6_00)].sort());
  });
});

const PAID = { ...EMPTY, claims_zonder_periode: [{ claim: 'A', bedrag: 1_00 }] };
const answering = (path: string): Reply => [200, path.endsWith('/claims') ? [claim('A')] : PAID];

describe('the year of a forecast', () => {
  it('stops between its requests when the year is left', async () => {
    const first = held();
    const asked = api(async (path) => {
      if (path === '/begrotingen/2027/prognose') await first.answer;
      return answering(path);
    });
    const wrapper = await open();
    await wrapper.find('nldd-menu-item[text="2028"]').trigger('select');
    first.release();
    await flushPromises();

    expect(asked).toEqual([
      '/begrotingen/2027/prognose',
      '/begrotingen/2028/prognose',
      '/begrotingen/2028/claims',
    ]);
  });

  it('asks again after it failed', async () => {
    let attempts = 0;
    api((path) => (++attempts === 1 ? [503, { detail: 'Nu niet.' }] : answering(path)));
    const wrapper = await open();
    await wrapper.find('nldd-button[text="Probeer opnieuw"]').trigger('click');
    await flushPromises();

    expect(wrapper.find('nldd-banner').exists()).toBe(false);
    expect(wrapper.text()).toContain('Claim A');
  });

  it('tells a screen reader that the year is there, or that there is nothing', async () => {
    api(answering);
    expect(announced(await open())).toBe('Prognose 2027 is opgehaald');

    forecastOf2027({});
    expect(announced(await open())).toBe('Voor 2027 is nog niets te betalen vastgelegd');
  });

  it('says that there is no role yet', async () => {
    api(() => [403, {}]);
    const wrapper = await open();

    const text = 'Je hebt nog geen rol. Vraag de beheerder om een rol.';
    expect(wrapper.find('nldd-inline-dialog').attributes('text')).toBe(text);
    expect(announced(wrapper)).toBe(text);
  });

  it('asks to sign in when the session ended', async () => {
    api((path) => (path === '/personen/voorbeeld' ? [200, []] : [401, {}]));
    const wrapper = await open();

    expect(wrapper.find('nldd-title[heading-level="1"]').attributes('text')).toBe('Inloggen');
  });
});
