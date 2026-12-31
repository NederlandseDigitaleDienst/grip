import { flushPromises, type VueWrapper } from '@vue/test-utils';
import { describe, expect, it, vi } from 'vitest';

import { euros } from './format';
import { announced, api, cleanUp, type Reply, screen, serve } from './yearHarness';

cleanUp();

const ADDRESS = '?jaar=2027&deel=geschiedenis';
const HISTORY = '/begrotingen/2027/geschiedenis';

function entry(volgnummer: number, onderdeel: string, gegevens: object, extra: object = {}) {
  const origin = { vastgelegd_door: 'bo', rol: 'beheerder', namens: 'programma', bron: 'bron-id' };
  const about = { id: `feit-${String(volgnummer)}`, volgnummer, dag: '2027-03-01', handeling: 'vastlegging' };
  return { ...about, onderdeel, ...origin, ...extra, gegevens };
}

const CLAIMED = entry(
  1,
  'claim',
  { soort: 'opdracht', begrotingsjaar: 2027, schatting: 10_000_00, aanvrager: 'bo', opdrachtnemer: 'ministerie' },
  { claim: 'onderzoek' },
);
const CHANGED = entry(
  2,
  'bedragen',
  { reden: 'reden-id', toelichting: 'Minder **servers** nodig', jaren: [{ jaar: 2027, bedrag: 8_000_00 }] },
  { begrotingsregel: 'hosting', handeling: 'wijziging', dag: '2027-04-02' },
);
const SHORT = entry(
  3,
  'reden_tekort',
  { begrotingsjaar: 2027, reden: 'tekst-id', toelichting: 'Extra **onderzoek** nodig' },
  { claim: 'onderzoek' },
);

const ANSWERS: Record<string, unknown> = {
  [HISTORY]: [CLAIMED, CHANGED, SHORT],
  '/begrotingen/2027/claims': [{ claim: 'onderzoek', omschrijving: 'Onderzoek' }],
  '/begrotingen/2027/planning': { regels: [{ begrotingsregel: 'hosting', omschrijving: 'Hosting en beheer' }] },
  '/organisaties': [
    { id: 'programma', naam: 'Programma Voorbeeld' },
    { id: 'ministerie', naam: 'Ministerie van Voorbeelden' },
  ],
  '/personen': [{ id: 'bo', naam: 'Bo Beheer', rollen: [] }],
};

const rows = (wrapper: VueWrapper) =>
  wrapper.findAll('nldd-list-item').map((row) => row.findAll('p').map((line) => line.text().replaceAll('\u00a0', ' ')));

const money = (cents: number) => euros(cents).replaceAll('\u00a0', ' ');

describe('the history of a year', () => {
  it('shows what was recorded, the newest first, with names where the API gives them', async () => {
    serve(ANSWERS);
    const wrapper = await screen(ADDRESS);

    const by = 'door Bo Beheer, namens Programma Voorbeeld';
    expect(rows(wrapper)).toEqual([
      [
        'Onderzoek',
        'Reden van het tekort vastgelegd',
        'Reden: Extra **onderzoek** nodig',
        `1 maart 2027, ${by}`,
      ],
      [
        'Hosting en beheer',
        'Bedragen gewijzigd',
        'Reden: Minder **servers** nodig',
        `2027: ${money(8_000_00)}`,
        `2 april 2027, ${by}`,
      ],
      [
        'Onderzoek',
        'Opdracht of uitgave vastgelegd',
        `Schatting ${money(10_000_00)}`,
        'Aanvrager: Bo Beheer',
        'Opdrachtnemer: Ministerie van Voorbeelden',
        `1 maart 2027, ${by}`,
      ],
    ]);
    expect(announced(wrapper)).toBe('Geschiedenis 2027 is opgehaald');
  });

  it('names a rejected expense after its request, also where something was paid from it', async () => {
    const rejected = entry(1, 'afwijzing', {}, { claim: 'congres' });
    const paid = entry(2, 'claim', { soort: 'uitgave', betaald_uit: 'congres' }, { claim: 'onderzoek' });
    const requests = [{ claim: 'congres', omschrijving: 'Congreskaartjes', stand: 'afgewezen' }];
    serve({ ...ANSWERS, [HISTORY]: [rejected, paid], '/aanvragen': requests });
    const wrapper = await screen(ADDRESS);

    const [ofPaid, ofRejected] = rows(wrapper);
    expect(ofPaid).toContain('Betaald uit Congreskaartjes');
    expect(ofRejected?.slice(0, 2)).toEqual(['Congreskaartjes', 'Afwijzing vastgelegd']);
  });

  it('shows no identifier, also not for what no answer names', async () => {
    const gone = entry(4, 'bedragen', { activiteit: 'activiteit-id', reden: 'reden-id' }, { begrotingsregel: 'regel-id' });
    const withdrawn = entry(5, 'claim', { soort: 'uitgave', betaald_uit: 'andere-id' }, { claim: 'claim-id' });
    const later = entry(6, 'toezegging', {}, { claim: 'claim-id', handeling: 'intrekking' });
    const unnamed = entry(7, 'claim', {}, { claim: 'naamloos-id' });
    serve({ ...ANSWERS, [HISTORY]: [gone, withdrawn, later, unnamed], '/personen': [], '/organisaties': [] });
    const wrapper = await screen(ADDRESS);

    expect(rows(wrapper).map(([subject, what]) => [subject, what])).toEqual([
      ['Opdracht of uitgave', 'Opdracht of uitgave vastgelegd'],
      ['Uitgave', 'Toezegging ingetrokken'],
      ['Uitgave', 'Opdracht of uitgave vastgelegd'],
      ['Begrotingsregel', 'Bedragen vastgelegd'],
    ]);
    expect(wrapper.find('nldd-list').text()).not.toMatch(/-id|\bbo\b|programma|Reden:/);
  });

  it('shows the days, the periods and the year of a budget that differs', async () => {
    const promise = entry(
      1,
      'toezegging',
      { begrotingsjaar: 2028, bedrag: 100, dag_van_toezegging: '2027-01-05', dag_van_vastlegging: '2027-01-07' },
      { claim: 'onderzoek' },
    );
    const periods = entry(
      2,
      'betaalperioden',
      { perioden: [{ begin: '2027-01-01', eind: '2027-06-30', bedrag: 200 }, { begin: '2027-07-01', eind: '2027-12-31' }] },
      { claim: 'onderzoek' },
    );
    serve({ ...ANSWERS, [HISTORY]: [promise, periods] });
    const wrapper = await screen(ADDRESS);

    const [ofPeriods, ofPromise] = rows(wrapper);
    expect(ofPeriods?.slice(2, -1)).toEqual([`1 januari 2027 tot en met 30 juni 2027: ${money(200)}`]);
    expect(ofPromise?.slice(2, -1)).toEqual([
      `Bedrag ${money(100)}`,
      'Budget van 2028',
      'Toegezegd op 5 januari 2027',
      'Op schrift op 7 januari 2027',
    ]);
  });

  it('shows no amount that the API leaves out', async () => {
    const withheld = entry(1, 'bedragen', { jaren: [{ jaar: 2027 }] }, { begrotingsregel: 'hosting' });
    serve({ ...ANSWERS, [HISTORY]: [withheld] });
    const wrapper = await screen(ADDRESS);

    expect(rows(wrapper)[0]).toHaveLength(3);
    expect(wrapper.find('nldd-list').text()).not.toContain('€');
  });

  it('asks only what it needs to name what is there', async () => {
    const asked = serve({ ...ANSWERS, [HISTORY]: [CHANGED] });
    await screen(ADDRESS);

    expect(asked).toEqual([HISTORY, '/begrotingen/2027/planning', '/organisaties']);
  });

  it('names nobody for who does not get the people', async () => {
    const asked: Record<string, unknown> = { ...ANSWERS };
    api((path): Reply => [200, asked[path]]);
    const wrapper = await screen(ADDRESS);

    expect(rows(wrapper)[2]).toEqual([
      'Onderzoek',
      'Opdracht of uitgave vastgelegd',
      `Schatting ${money(10_000_00)}`,
      'Opdrachtnemer: Ministerie van Voorbeelden',
      '1 maart 2027, namens Programma Voorbeeld',
    ]);
  });

  it('says so when there is nothing', async () => {
    const asked = serve({ ...ANSWERS, [HISTORY]: [] });
    const wrapper = await screen(ADDRESS);

    const nothing = 'Voor 2027 staat er niets in de geschiedenis';
    expect(wrapper.find('nldd-inline-dialog').attributes('text')).toBe(nothing);
    expect(announced(wrapper)).toBe(nothing);
    expect(asked).toEqual([HISTORY]);
  });

  it('says so to who may not read it', async () => {
    api((): Reply => [403, {}]);
    const wrapper = await screen(ADDRESS);

    expect(wrapper.find('nldd-inline-dialog').attributes('text')).toBe('De geschiedenis is voor jou niet te zien.');
    expect(announced(wrapper)).toBe('De geschiedenis is voor jou niet te zien.');
    expect(wrapper.find('nldd-list').exists()).toBe(false);
  });

  it('shows nothing half when a name cannot be fetched, and asks again', async () => {
    let failing = true;
    api((path): Reply =>
      failing && path === '/organisaties' ? [503, { detail: 'Grip is druk.' }] : [200, ANSWERS[path]],
    );
    const wrapper = await screen(ADDRESS);
    expect(wrapper.find('nldd-banner').attributes('text')).toBe('Grip is druk.');
    expect(wrapper.find('nldd-list').exists()).toBe(false);

    failing = false;
    await wrapper.find('nldd-button[text="Probeer opnieuw"]').trigger('click');
    await flushPromises();
    expect(rows(wrapper)).toHaveLength(3);
  });

  it('follows the year', async () => {
    const asked = serve({ ...ANSWERS, '/begrotingen/2028/geschiedenis': [] });
    const wrapper = await screen(ADDRESS);
    await wrapper.find('nldd-menu-item[text="2028"]').trigger('select');
    await flushPromises();

    expect(asked.at(-1)).toBe('/begrotingen/2028/geschiedenis');
    expect(wrapper.find('nldd-inline-dialog').attributes('text')).toBe('Voor 2028 staat er niets in de geschiedenis');
  });
});

describe('the tab of the history', () => {
  const tab = (wrapper: VueWrapper) => wrapper.find('nldd-tab-bar-item[text="Geschiedenis"]');

  // The screen that the tabs are on here. Without its answer the harness ends the session.
  const planning = ANSWERS['/begrotingen/2027/planning'];
  const PLANNING = { '/begrotingen/2027/planning': { ...(planning as object), activiteiten: [], functieregels_totaal: [] } };

  it('is there for who gets the history', async () => {
    vi.setSystemTime(new Date('2026-06-01'));
    serve({ ...PLANNING, [HISTORY]: [] });
    const wrapper = await screen('?jaar=2027&deel=planning');

    expect(tab(wrapper).attributes('href')).toBe(ADDRESS);
    expect(tab(wrapper).attributes('current')).toBeUndefined();
    vi.useRealTimers();
  });

  it('is not there for who does not get it', async () => {
    // The harness refuses what is asked for the tab, when the test does not answer it.
    serve(PLANNING);
    const wrapper = await screen('?jaar=2027&deel=planning');

    expect(wrapper.find('nldd-tab-bar-item[text="Planning"]').exists()).toBe(true);
    expect(tab(wrapper).exists()).toBe(false);
  });

  it('is the current one on its screen', async () => {
    serve({ [HISTORY]: [] });
    const wrapper = await screen(ADDRESS);

    expect(tab(wrapper).attributes('current')).toBeDefined();
  });
});
