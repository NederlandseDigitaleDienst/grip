import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import App from './App.vue';
import { euros } from './format';

const PERSON = { id: 'p', naam: 'Tess Team', rollen: [] };

function claim(id: string, extra: Record<string, unknown>): Record<string, unknown> {
  return {
    claim: id,
    omschrijving: `Claim ${id}`,
    soort: 'opdracht',
    grondslag: 'opdrachtbrief',
    telt_mee: true,
    betaald_uit: null,
    opdracht_volgt_nog: false,
    vastgelegd_na_het_jaar: false,
    ...extra,
  };
}

/** The API, with an answer per path. */
function serve(answers: Record<string, unknown>): void {
  vi.stubGlobal('fetch', (url: string) => {
    const path = url.replace('/api/v1', '');
    const found = path in answers;
    return Promise.resolve({
      ok: found,
      status: found ? 200 : 401,
      json: () => Promise.resolve(found ? answers[path] : { detail: 'Je bent niet ingelogd.' }),
    });
  });
}

function budgetOf2027(budget: object, claims: object[], grants: object[] = []): void {
  serve({
    '/ik': PERSON,
    '/begrotingen/2027': { redenen: [], ...budget },
    '/begrotingen/2027/claims': claims,
    '/begrotingen/2027/toekenningen': grants,
  });
}

async function screen(): Promise<VueWrapper> {
  const wrapper = mount(App);
  await flushPromises();
  return wrapper;
}

/** Every amount that the screen shows, in an attribute or as text. */
function shown(wrapper: VueWrapper): string[] {
  return (wrapper.html().replaceAll('&nbsp;', '\u00a0').match(/-?€\s-?[\d.]+(,\d\d)?/g) ?? []).sort();
}

const titles = (wrapper: VueWrapper) =>
  wrapper.findAll('nldd-title[heading-level="2"]').map((title) => title.attributes('text'));

beforeEach(() => {
  history.replaceState(null, '', '?jaar=2027');
});

// A screen that stays mounted keeps listening to the address.
enableAutoUnmount(afterEach);
afterEach(() => {
  vi.unstubAllGlobals();
});

describe('euros', () => {
  it('moves the point without rounding', () => {
    expect([0, 5, 100, 123456, -5, 1_000_000_000_001].map(euros)).toEqual([
      '€\u00a00',
      '€\u00a00,05',
      '€\u00a01',
      '€\u00a01.234,56',
      '€\u00a0-0,05',
      '€\u00a010.000.000.000,01',
    ]);
  });
});

describe('the overview', () => {
  it('shows one level one heading', async () => {
    budgetOf2027({ budget: 100 }, [claim('A', { geclaimd: 100, voorzien: 0 })]);
    const headings = (await screen()).findAll('nldd-title[heading-level="1"]');

    expect(headings.map((heading) => heading.attributes('text'))).toEqual(['Budget 2027']);
  });

  it('shows the amounts of the API, also when they do not add up', async () => {
    const budget = { budget: 1000_01, geclaimd: 7_02, voorzien: 3_03, beschikbaar: 999_999_04 };
    budgetOf2027(
      budget,
      [claim('A', { geclaimd: 40_06, voorzien: 0 }), claim('B', { geclaimd: 0, voorzien: 60_07 })],
      [{ toekenning: 'T', incidenteel: false, einddatum: null, telt_mee: true, bedrag: 2_08, indicatief_bedrag: 0 }],
    );

    const given = [1000_01, 7_02, 3_03, 999_999_04, 40_06, 60_07, 2_08];
    expect(shown(await screen())).toEqual(given.map(euros).sort());
  });

  it('puts each claim behind the total that it belongs to', async () => {
    budgetOf2027({ budget: 100, geclaimd: 40, voorzien: 60 }, [
      claim('A', { geclaimd: 40, voorzien: 0 }),
      claim('B', { geclaimd: 0, voorzien: 60, opdracht_volgt_nog: true }),
      claim('C', { geclaimd: 0, voorzien: 0, betaald_uit: 'A', soort: 'uitgave' }),
    ]);
    const wrapper = await screen();

    expect(titles(wrapper)).toEqual(['Geclaimd', 'Voorzien', 'Zonder eigen bedrag']);
    expect(wrapper.findAll('nldd-badge').map((badge) => badge.attributes('text'))).toEqual(['Opdracht volgt nog']);
    expect(wrapper.text()).toContain('betaald uit Claim A');
  });

  it('shows an indicative amount beside the one that counts', async () => {
    budgetOf2027({ budget: 2_00 }, [], [
      { toekenning: 'T', incidenteel: false, einddatum: null, telt_mee: true, bedrag: 2_00, indicatief_bedrag: 7_00 },
    ]);
    const cells = (await screen()).findAll('nldd-text-cell');

    expect(cells.map((cell) => cell.attributes('text'))).toContain(euros(2_00));
    expect(cells.map((cell) => cell.attributes('supporting-text'))).toContain(
      `Structureel, indicatief ${euros(7_00)}, telt niet mee`,
    );
  });

  it('has no box for what this person may not read', async () => {
    budgetOf2027({ budget: 100_00 }, [claim('A', { omschrijving: undefined })]);
    const wrapper = await screen();

    expect(titles(wrapper)).toEqual(['Opdrachten en uitgaven']);
    expect(shown(wrapper)).toEqual([euros(100_00)]);
    expect(wrapper.html()).not.toMatch(/Geclaimd|Voorzien|Beschikbaar|Tekort/);
  });

  it('reports a shortfall with its reason, and that one is missing', async () => {
    budgetOf2027(
      { budget: 0, tekort: 5_00, reden_ontbreekt: true, redenen: [{ claim: 'A', reden: 'R', toelichting: 'Kan niet wachten' }] },
      [claim('A', { geclaimd: 5_00, voorzien: 0 })],
    );
    const wrapper = await screen();
    const banner = wrapper.find('nldd-banner');

    expect(wrapper.find('nldd-title[heading-level="1"]').attributes('text')).toBe(`Tekort van ${euros(5_00)} in 2027`);
    expect(banner.attributes('text')).toBe('De reden van het tekort ontbreekt nog');
    expect(banner.text()).toContain('Claim A: Kan niet wachten');
  });

  it.each([
    [403, 'Je hebt nog geen rol. Vraag de beheerder om een rol.'],
    [503, 'Grip kan nu niet rekenen.'],
  ])('says what is wrong when the budget answers %i', async (status, text) => {
    vi.stubGlobal('fetch', (url: string) =>
      Promise.resolve({
        ok: url.endsWith('/ik'),
        status: url.endsWith('/ik') ? 200 : status,
        json: () => Promise.resolve(url.endsWith('/ik') ? PERSON : { detail: 'Grip kan nu niet rekenen.' }),
      }),
    );
    const wrapper = await screen();

    expect(wrapper.find(status === 403 ? 'nldd-inline-dialog' : 'nldd-banner').attributes('text')).toBe(text);
    expect(shown(wrapper)).toEqual([]);
  });

  it('asks to sign in without a session', async () => {
    serve({ '/personen/voorbeeld': [PERSON] });
    const wrapper = await screen();

    expect(wrapper.find('nldd-title[heading-level="1"]').attributes('text')).toBe('Inloggen');
  });

  it('tells the roles of who can sign in', async () => {
    const organisatie = { id: 'o', naam: 'Programma Voorbeeld' };
    const rollen = [
      { id: 'a', rol: 'beheerder', budgetinzage: 'alles', organisatie },
      { id: 'b', rol: 'meelezer', budgetinzage: 'alleen_totalen', organisatie },
    ];
    serve({ '/personen/voorbeeld': [{ ...PERSON, rollen }] });

    expect((await screen()).findAll('nldd-list-item p').map((line) => line.text())).toEqual([
      'Tess Team',
      'Beheerder namens Programma Voorbeeld',
      'Meelezer namens Programma Voorbeeld, ziet alleen totalen',
    ]);
  });
});

interface Call {
  method: string;
  path: string;
  body?: string;
}

type Reply = [status: number, body?: unknown];

/** The API as a function of the request, with every request that was made. A reply can be held back. */
function api(reply: (call: Call) => Reply | Promise<Reply>): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal('fetch', async (url: string, init?: { method?: string; body?: string }) => {
    const call = { method: init?.method ?? 'GET', path: url.replace('/api/v1', ''), body: init?.body };
    calls.push(call);
    const [status, body] = await reply(call);
    return { ok: status < 300, status, json: () => Promise.resolve(body) };
  });
  return calls;
}

/** Any year, with a grant of which the amount is the year. */
function anyYear({ path }: Call): Reply {
  if (path === '/ik') return [200, PERSON];
  // Someone of the team, who may not record.
  if (path === '/personen' || path.endsWith('/geschiedenis')) return [403, { detail: 'Dit mag je niet zien of doen.' }];
  const year = Number(path.split('/')[2]);
  if (path.endsWith('/claims')) return [200, []];
  if (path.endsWith('/toekenningen')) return [200, [grant({ bedrag: year })]];
  return [200, { budget: year, redenen: [] }];
}

function grant(extra: Record<string, unknown>): Record<string, unknown> {
  return { toekenning: 'T', incidenteel: false, einddatum: null, telt_mee: true, ...extra };
}

const heading = (wrapper: VueWrapper) => wrapper.find('nldd-title[heading-level="1"]').attributes('text');
const button = (wrapper: VueWrapper, text: string) => wrapper.find(`nldd-button[text="${text}"]`);
const yearItem = (wrapper: VueWrapper, text: string) => wrapper.find(`nldd-menu-item[text="${text}"]`);
const announced = (wrapper: VueWrapper) => wrapper.find('nldd-visually-hidden[role="status"]').text();
/** Without what every screen asks for its tabs, and the overview for its line about what waits. */
const asked = (calls: Call[]) =>
  calls
    .map((call) => call.path)
    .filter((path) => !['/ik', '/personen', '/mandaten', '/aanvragen'].includes(path) && !path.endsWith('/geschiedenis'));

function held(): { answer: Promise<void>; release: () => void } {
  let release = () => {};
  const answer = new Promise<void>((resolve) => (release = resolve));
  return {
    answer,
    release: () => {
      release();
    },
  };
}

describe('the requests for a year', () => {
  it('go one after another', async () => {
    const first = held();
    const calls = api(async (call) => {
      if (call.path === '/begrotingen/2027') await first.answer;
      return anyYear(call);
    });
    await screen();
    expect(asked(calls)).toEqual(['/begrotingen/2027']);

    first.release();
    await flushPromises();
    expect(asked(calls)).toEqual([
      '/begrotingen/2027',
      '/begrotingen/2027/claims',
      '/begrotingen/2027/toekenningen',
    ]);
  });

  it('stop for a year that was left, and its slow answer is not shown', async () => {
    const slow = held();
    const calls = api(async (call) => {
      if (call.path === '/begrotingen/2027') await slow.answer;
      return anyYear(call);
    });
    const wrapper = await screen();
    await yearItem(wrapper, '2028').trigger('select');
    await flushPromises();
    // The next year waits for the request that runs.
    expect(asked(calls)).toEqual(['/begrotingen/2027']);

    slow.release();
    await flushPromises();
    expect(asked(calls).slice(1)).toEqual([
      '/begrotingen/2028',
      '/begrotingen/2028/claims',
      '/begrotingen/2028/toekenningen',
    ]);
    expect(shown(wrapper)).toContain(euros(2028));
    expect(shown(wrapper)).not.toContain(euros(2027));
  });
});

it('does not show a year whose last answer arrives after it was left', async () => {
  const last = held();
  const next = held();
  api(async (call) => {
    if (call.path === '/begrotingen/2027/toekenningen') await last.answer;
    if (call.path === '/begrotingen/2028') await next.answer;
    return anyYear(call);
  });
  const wrapper = await screen();
  await yearItem(wrapper, '2028').trigger('select');
  last.release();
  await flushPromises();

  expect(heading(wrapper)).toBe('Budget 2028');
  expect(shown(wrapper)).toEqual([]);
  next.release();
});

describe('the year', () => {
  it('changes with the year menu, and the address with it', async () => {
    api(anyYear);
    const wrapper = await screen();
    const pushed = vi.spyOn(history, 'pushState');
    await yearItem(wrapper, '2028').trigger('select');
    await flushPromises();

    expect(pushed).toHaveBeenCalledWith(null, '', '?jaar=2028');
    expect(heading(wrapper)).toBe('Budget 2028');
    expect(shown(wrapper)).toContain(euros(2028));
    await yearItem(wrapper, '2027').trigger('select');
    await flushPromises();
    expect(location.search).toBe('?jaar=2027');
    pushed.mockRestore();
  });

  it('follows the address when someone goes back', async () => {
    api(anyYear);
    const wrapper = await screen();
    history.replaceState(null, '', '?jaar=2026');
    window.dispatchEvent(new PopStateEvent('popstate'));
    await flushPromises();

    expect(heading(wrapper)).toBe('Budget 2026');
    expect(shown(wrapper)).toContain(euros(2026));
  });

  it.each(['1999', '2101', '2027.5', 'x', ''])('is this year when the address says "%s"', async (jaar) => {
    history.replaceState(null, '', `?jaar=${jaar}`);
    api(anyYear);

    expect(heading(await screen())).toBe(`Budget ${String(new Date().getFullYear())}`);
  });

  it.each([
    [2000, [2000, 2001, 2002]],
    [2100, [2098, 2099, 2100]],
  ])('offers no year outside the range at %i', async (jaar, near) => {
    history.replaceState(null, '', `?jaar=${String(jaar)}`);
    api(anyYear);
    const offered = (await screen()).findAll('nldd-menu-item[type="radio"]').map((found) => found.attributes('text'));

    expect(offered).toEqual([...new Set([...near, new Date().getFullYear()])].sort().map(String));
  });
});

describe('signing in and out', () => {
  it('signs in as the person who is chosen', async () => {
    let signedIn = false;
    const calls = api((call) => {
      if (call.path === '/personen/voorbeeld') return [200, [PERSON]];
      if (call.path === '/sessie') {
        signedIn = true;
        return [201, PERSON];
      }
      return signedIn ? anyYear(call) : [401, {}];
    });
    const wrapper = await screen();
    await wrapper.find('nldd-list-item').trigger('click');
    await flushPromises();

    expect(calls).toContainEqual({ method: 'POST', path: '/sessie', body: '{"persoon":"p"}' });
    expect(heading(wrapper)).toBe('Budget 2027');
  });

  it('signs out', async () => {
    const calls = api((call) => {
      if (call.method === 'DELETE') return [204];
      return call.path === '/personen/voorbeeld' ? [200, [PERSON]] : anyYear(call);
    });
    const deleteDatabase = vi.fn();
    const names = ['grip-concept-p-a', 'grip-concept-q-a', 'iets-anders'];
    const databases = () => Promise.resolve(names.map((name) => ({ name })));
    vi.stubGlobal('indexedDB', { databases, deleteDatabase });
    const wrapper = await screen();
    // What someone else typed goes as soon as this person is signed in.
    expect(deleteDatabase.mock.calls).toEqual([['grip-concept-q-a']]);
    deleteDatabase.mockClear();
    await wrapper.find('nldd-menu-item[text="Log uit"]').trigger('click');
    await flushPromises();

    expect(calls.filter((call) => call.method === 'DELETE').map((call) => call.path)).toEqual(['/sessie']);
    expect(deleteDatabase.mock.calls).toEqual([['grip-concept-p-a'], ['grip-concept-q-a']]);
    expect(heading(wrapper)).toBe('Inloggen');
  });

  it('tries to sign out again after it failed', async () => {
    let attempts = 0;
    api((call) => {
      if (call.method === 'DELETE') return ++attempts === 1 ? [503, { detail: 'Nu niet.' }] : [204];
      return call.path === '/personen/voorbeeld' ? [200, [PERSON]] : anyYear(call);
    });
    const wrapper = await screen();
    await wrapper.find('nldd-menu-item[text="Log uit"]').trigger('click');
    await flushPromises();
    expect(wrapper.find('nldd-banner').attributes()).toMatchObject({ variant: 'critical', text: 'Nu niet.' });

    await button(wrapper, 'Probeer opnieuw').trigger('click');
    await flushPromises();
    expect(attempts).toBe(2);
    expect(heading(wrapper)).toBe('Inloggen');
  });

  it('shows the sign-in screen when the session ended', async () => {
    api((call) => {
      if (call.path === '/ik') return [200, PERSON];
      return call.path === '/personen/voorbeeld' ? [200, [PERSON]] : [401, {}];
    });

    expect(heading(await screen())).toBe('Inloggen');
  });

  it('says nothing about invented people where there is no list of them', async () => {
    api((call) => (call.path === '/ik' ? [401, {}] : [404, {}]));
    const wrapper = await screen();

    expect(wrapper.find('nldd-banner').attributes('text')).toBe('Inloggen kan hier nog niet.');
    expect(wrapper.find('nldd-title').attributes('supporting-text')).toBeUndefined();
  });
});

describe('what a screen reader hears', () => {
  it('is that the year is there', async () => {
    api(anyYear);

    expect(announced(await screen())).toBe('Budget 2027 is opgehaald');
  });

  it('is that nothing was recorded in an empty year', async () => {
    budgetOf2027({ budget: 0 }, []);
    const wrapper = await screen();

    expect(wrapper.find('nldd-inline-dialog').attributes('text')).toBe('Voor 2027 is nog niets vastgelegd');
    expect(announced(wrapper)).toBe('Voor 2027 is nog niets vastgelegd');
    expect(wrapper.find('nldd-list').exists()).toBe(false);
  });

  it('is that there is no role yet, until there is one', async () => {
    let role = false;
    api((call) => (call.path === '/ik' || role ? anyYear(call) : [403, {}]));
    const wrapper = await screen();
    expect(announced(wrapper)).toBe('Je hebt nog geen rol. Vraag de beheerder om een rol.');

    role = true;
    await yearItem(wrapper, '2028').trigger('select');
    await flushPromises();
    expect(wrapper.html()).not.toContain('Je hebt nog geen rol');
    expect(shown(wrapper)).toContain(euros(2028));
  });
});

describe('what stands behind the totals', () => {
  it('leaves out a grant that does not count in the year', async () => {
    budgetOf2027({ budget: 1_00 }, [], [
      grant({ toekenning: 'A', omschrijving: 'Telt', bedrag: 1_00 }),
      grant({ toekenning: 'B', omschrijving: 'Verlopen', bedrag: 9_00, telt_mee: false }),
    ]);
    const wrapper = await screen();

    expect(wrapper.text()).toContain('Telt');
    expect(wrapper.text()).not.toContain('Verlopen');
  });

  it('gives the end of a grant and what lapses after the year', async () => {
    budgetOf2027({ budget: 3_00, vervalt_na_dit_jaar: 3_00 }, [], [
      grant({ incidenteel: true, einddatum: '2027-12-31', bedrag: 3_00 }),
    ]);
    const wrapper = await screen();

    expect(wrapper.html()).toContain('Eenmalig, tot en met 31 december 2027');
    expect(wrapper.findAll('nldd-rich-text p').at(-1)?.text()).toBe(`Na 2027 vervalt ${euros(3_00)}.`);
  });

  it('says what is special about a claim', async () => {
    budgetOf2027({ budget: 100 }, [
      claim('A', { geclaimd: 40, voorzien: 0, vastgelegd_na_het_jaar: true, uitgaven_boven_opdracht: 2_00 }),
      claim('B', { geclaimd: 0, voorzien: 0, telt_mee: false }),
    ]);
    const wrapper = await screen();

    expect(wrapper.find('nldd-badge').attributes('text')).toBe('Vastgelegd na het jaar');
    expect(wrapper.text()).toContain(`${euros(2_00)} meer uitgegeven dan de opdracht`);
    expect(wrapper.text()).toContain('telt niet mee');
  });

  it('links the claimed total to the claimed claims', async () => {
    budgetOf2027({ budget: 100, geclaimd: 40 }, [claim('A', { geclaimd: 40, voorzien: 0 })]);
    const wrapper = await screen();
    const links = wrapper.findAll('nldd-list-item[href]').map((row) => row.attributes('href'));

    expect(links).toEqual(['#geclaimd']);
    expect(wrapper.find('nldd-title#geclaimd').attributes('text')).toBe('Geclaimd');
  });

  it('does not read typed text as markup', async () => {
    budgetOf2027(
      { budget: 100 },
      [claim('A', { omschrijving: '**claim**', geclaimd: 40, voorzien: 0 })],
      [grant({ omschrijving: '**toekenning**', bedrag: 100 })],
    );
    const wrapper = await screen();

    expect(wrapper.findAll('nldd-text-cell > p:not([slot])').map((text) => text.text())).toEqual([
      '**claim**',
      '**toekenning**',
    ]);
    expect(wrapper.findAll('nldd-text-cell[text*="claim"], nldd-text-cell[text*="toekenning"]')).toEqual([]);
  });
});
