import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';

import App from './App.vue';
import { euros } from './format';
import { signal } from './signalHarness';

const YEAR = new Date().getFullYear();
const GRANT = { toekenning: 'T', incidenteel: false, einddatum: null, telt_mee: true, bedrag: 1_00 };
const AMOUNTS = { budget: 1_00, geclaimd: 0, voorzien: 0, beschikbaar: 1_00 };
const PLANNING = { regels: [], activiteiten: [], functieregels_totaal: [], functieregels_afgeschermd: false };

/** A path that is held answers once it is released, a broken one refuses. */
interface Trouble {
  held?: Record<string, Promise<void>>;
  broken?: string[];
}

/** The API of an instance with these years. Every other year is empty. */
function serve(
  years: Record<number, { budget?: object; grants?: object[] }>,
  role = 'team',
  { held = {}, broken = [] }: Trouble = {},
): string[] {
  const asked: string[] = [];
  vi.stubGlobal('fetch', async (url: string) => {
    const path = url.replace('/api/v1', '');
    asked.push(path);
    await held[path];
    const [, , year, part] = path.split('/');
    const found = years[Number(year)];
    const person = { id: 'p', naam: 'Tess Team', rollen: [{ id: 'r', rol: role, budgetinzage: 'alles', organisatie: { id: 'o', naam: 'Programma Voorbeeld' } }] };
    let body: unknown = { redenen: [], ...found?.budget };
    if (part === 'claims') body = [];
    if (part === 'toekenningen') body = found?.grants ?? [];
    if (part === 'planning') body = PLANNING;
    if (path === '/ik') body = person;
    if (path === '/personen') body = [];
    let status = path === '/ik' || (path.startsWith('/begrotingen/') && part !== 'geschiedenis') ? 200 : 403;
    if (path === '/personen' && role === 'beheerder') status = 200;
    if (broken.includes(path)) status = 503;
    return { ok: status === 200, status, json: () => Promise.resolve(body) };
  });
  return asked;
}

function hold(): { answer: Promise<void>; release: () => void } {
  let release = () => {};
  const answer = new Promise<void>((resolve) => (release = resolve));
  return {
    answer,
    release: () => {
      release();
    },
  };
}

async function screen(address: string): Promise<VueWrapper> {
  history.replaceState(null, '', address);
  const wrapper = mount(App);
  await flushPromises();
  return wrapper;
}

const heading = (wrapper: VueWrapper) => wrapper.find('nldd-title[heading-level="1"]').attributes('text');
const offer = (wrapper: VueWrapper) => wrapper.find('nldd-inline-dialog nldd-button');
const NOTICE = 'Niet alle bedragen worden aan je getoond.';
const record = (wrapper: VueWrapper) => wrapper.find('nldd-button[text="Opdracht of uitgave vastleggen"]');
const nextYear = `/begrotingen/${String(YEAR + 1)}/claims`;

enableAutoUnmount(afterEach);
afterEach(() => {
  vi.unstubAllGlobals();
});

describe('the heading of the overview', () => {
  it('says what is still available, as the API gave it', async () => {
    serve({ 2027: { budget: { ...AMOUNTS, beschikbaar: 711_500_00 }, grants: [GRANT] } });
    const wrapper = await screen('?jaar=2027');

    expect(heading(wrapper)).toBe(`Nog ${euros(711_500_00)} beschikbaar in 2027`);
    expect(wrapper.text()).not.toContain(NOTICE);
  });

  it('says what the shortfall is', async () => {
    serve({ 2027: { budget: { ...AMOUNTS, beschikbaar: 0, tekort: 5_00 }, grants: [GRANT] } });

    expect(heading(await screen('?jaar=2027'))).toBe(`Tekort van ${euros(5_00)} in 2027`);
  });

  it('only names the year when there is no budget and nothing available', async () => {
    serve({ 2027: { budget: { ...AMOUNTS, budget: 0, beschikbaar: 0 }, grants: [{ ...GRANT, bedrag: 0 }] } });

    expect(heading(await screen('?jaar=2027'))).toBe('Budget 2027');
  });

  it('has no amount for who may not read what is available, and says that something is left out', async () => {
    serve({ 2027: { budget: { budget: 1_00 }, grants: [GRANT] } });
    const wrapper = await screen('?jaar=2027');

    expect(heading(wrapper)).toBe('Budget 2027');
    expect(wrapper.text()).toContain(NOTICE);
  });

  it('says that something is left out when only the amount of a grant is', async () => {
    serve({ 2027: { budget: AMOUNTS, grants: [{ ...GRANT, bedrag: undefined }] } });

    expect((await screen('?jaar=2027')).text()).toContain(NOTICE);
  });
});

describe('an empty year', () => {
  it('offers the nearest year that has something, when no year was asked for', async () => {
    serve({ [YEAR + 1]: { budget: AMOUNTS, grants: [GRANT] }, [YEAR - 1]: { budget: AMOUNTS, grants: [GRANT] } });
    const wrapper = await screen('/');

    expect(offer(wrapper).attributes('text')).toBe(`Bekijk ${String(YEAR + 1)}`);
    await offer(wrapper).trigger('click');
    await flushPromises();
    expect(location.search).toBe(`?jaar=${String(YEAR + 1)}`);
    expect(heading(wrapper)).toContain(`beschikbaar in ${String(YEAR + 1)}`);
  });

  it('looks further when the years beside it are empty', async () => {
    serve({ [YEAR - 2]: { budget: AMOUNTS, grants: [GRANT] } });

    expect(offer(await screen('/')).attributes('text')).toBe(`Bekijk ${String(YEAR - 2)}`);
  });

  it('asks no other year when one was asked for', async () => {
    const asked = serve({ 2028: { budget: AMOUNTS, grants: [GRANT] } });
    const wrapper = await screen('?jaar=2027');

    expect(offer(wrapper).exists()).toBe(false);
    expect(asked.filter((path) => path.startsWith('/begrotingen/2028'))).toEqual([]);
  });

  it('is shown while another year has not answered yet', async () => {
    const asked = serve({}, 'beheerder', { held: { [nextYear]: hold().answer } });
    const wrapper = await screen('/');

    expect(wrapper.find('nldd-inline-dialog').attributes('text')).toBe(`Voor ${String(YEAR)} is nog niets vastgelegd`);
    expect(offer(wrapper).exists()).toBe(false);
    expect(asked).toContain(nextYear);
    expect(record(wrapper).exists()).toBe(true);
  });

  it('gets no offer from a search of a year that was left', async () => {
    const late = hold();
    serve({ [YEAR + 1]: { budget: AMOUNTS, grants: [GRANT] } }, 'team', { held: { [nextYear]: late.answer } });
    const wrapper = await screen('/');

    await wrapper.find(`nldd-menu-item[text="${String(YEAR - 1)}"]`).trigger('select');
    late.release();
    await flushPromises();

    expect(wrapper.find('nldd-inline-dialog').attributes('text')).toBe(`Voor ${String(YEAR - 1)} is nog niets vastgelegd`);
    expect(offer(wrapper).exists()).toBe(false);
  });

  it('looks past a year that cannot be read', async () => {
    serve({ [YEAR - 1]: { budget: AMOUNTS, grants: [GRANT] } }, 'team', { broken: [nextYear] });

    expect(offer(await screen('/')).attributes('text')).toBe(`Bekijk ${String(YEAR - 1)}`);
  });

  it('does not search again when a signal reads the year again', async () => {
    const asked = serve({});
    await screen('/');
    const count = (path: string) => asked.filter((one) => one === path).length;

    signal('second');
    await flushPromises();

    expect(count(`/begrotingen/${String(YEAR)}`)).toBe(2);
    expect(count(nextYear)).toBe(1);
  });

  it('does not make recording look like the first step', async () => {
    serve({}, 'beheerder');

    expect(record(await screen('/')).attributes('appearance')).toBe('secondary');
  });

  it('is still offered a year after the tabs were used', async () => {
    serve({});
    const tab = (wrapper: VueWrapper, text: string) =>
      wrapper.find(`nldd-tab-bar-item[text="${text}"]`).attributes('href');

    expect(tab(await screen('/'), 'Planning')).toBe('?deel=planning');
    expect(tab(await screen('/?deel=planning'), 'Overzicht')).toBe('/');
  });

  it.each([
    [
      'beheerder',
      `De eerste stap is de toekenning en de begrotingsregels van ${String(YEAR)} vastleggen. Daar is nog geen scherm voor.`,
    ],
    ['team', undefined],
  ])('tells a %s what comes first, or only that there is nothing', async (role, step) => {
    serve({}, role);
    const dialog = (await screen('/')).find('nldd-inline-dialog');

    expect(dialog.attributes('text')).toBe(`Voor ${String(YEAR)} is nog niets vastgelegd`);
    expect(dialog.attributes('supporting-text')).toBe(step);
    expect(dialog.find('nldd-button').exists()).toBe(false);
  });
});
