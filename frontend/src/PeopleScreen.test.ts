import { DOMWrapper, flushPromises, type VueWrapper } from '@vue/test-utils';
import { describe, expect, it, vi } from 'vitest';

import { InventedStream, signal } from './signalHarness';
import { announced, cleanUp, held, type Reply, screen } from './yearHarness';

cleanUp();

const TEAM = { id: 'programma', naam: 'Programma Voorbeeld' };
const MINISTRY = { id: 'ministerie', naam: 'Ministerie van Voorbeelden' };
const BEHEER = { id: 'beheer', rol: 'beheerder', budgetinzage: 'alles', organisatie: TEAM };
const LID = { id: 'lid', rol: 'team', budgetinzage: 'alles', organisatie: TEAM };
const LEZER = { id: 'lezer', rol: 'meelezer', budgetinzage: 'zonder_functieregels', organisatie: MINISTRY };
const BO = { id: 'bo', naam: 'Bo Beheer', rollen: [BEHEER] };
const TESS = { id: 'tess', naam: 'Tess Team', rollen: [LID, LEZER] };
const NEW = { id: 'nieuw', naam: 'Noor Nieuw', rollen: [] };

interface Sent {
  method: string;
  path: string;
  body: unknown;
}

/** The API of the administrator. A test answers what it cares about, and the rest goes well. */
function api(answering: (sent: Sent) => Reply | Promise<Reply | undefined> | undefined = () => undefined): Sent[] {
  const all: Sent[] = [];
  const fallback = ({ method, path }: Sent): Reply => {
    if (path === '/ik') return [200, BO];
    if (path === '/personen') return [200, [BO, NEW, TESS]];
    if (path === '/organisaties') return [200, [MINISTRY, TEAM]];
    if (method !== 'GET') return [200, {}];
    return [200, []];
  };
  vi.stubGlobal('fetch', async (url: string, init?: { method?: string; body?: string }) => {
    const sent = {
      method: init?.method ?? 'GET',
      path: url.replace('/api/v1', ''),
      body: init?.body === undefined ? undefined : (JSON.parse(init.body) as unknown),
    };
    all.push(sent);
    const [status, body] = (await answering(sent)) ?? fallback(sent);
    return { ok: status < 300, status, json: () => Promise.resolve(body) };
  });
  return all;
}

const writes = (all: Sent[]) => all.filter((sent) => sent.method !== 'GET');
const asked = (all: Sent[], path: string) => all.filter((sent) => sent.path === path).length;

async function open(): Promise<VueWrapper> {
  const wrapper = await screen('?jaar=2027&deel=personen');
  await flushPromises();
  return wrapper;
}

// The panel is moved to the body, so it is looked up there.
const page = () => new DOMWrapper(document.body);
const sheet = () => page().find('nldd-sheet');
const isOpen = () => sheet().exists() && sheet().attributes('open') !== undefined;
const button = (within: VueWrapper | DOMWrapper<Element>, text: string) => within.find(`nldd-button[text="${text}"]`);
const saveButton = () => sheet().find('nldd-button[type="submit"]');
const rows = (wrapper: VueWrapper) => wrapper.findAll('nldd-list[accessible-label="Personen"] nldd-list-item');
const tabs = (wrapper: VueWrapper) => wrapper.findAll('nldd-tab-bar-item').map((tab) => tab.attributes('text'));
const group = (name: string) => sheet().find(`nldd-radio-button-group[name="${name}"]`);
const checked = (name: string) =>
  group(name)
    .findAll('nldd-radio-button-field')
    .find((field) => field.attributes('checked') !== undefined)
    ?.attributes('value');
const locked = () =>
  ['rol', 'budgetinzage'].every((name) => group(name).attributes('disabled') !== undefined) &&
  sheet().find('nldd-dropdown').attributes('disabled') !== undefined;
const heldRoles = () => sheet().findAll('nldd-list nldd-list-item');
const title = () => sheet().find('nldd-title[heading-level="1"]').attributes('text');

async function choose(wrapper: VueWrapper, index: number): Promise<void> {
  await rows(wrapper).at(index)?.trigger('click');
  await flushPromises();
}

async function pick(name: string, value: string): Promise<void> {
  group(name).element.dispatchEvent(new CustomEvent('change', { detail: { value } }));
  await flushPromises();
}

async function fill(role: string, organisation = 'programma'): Promise<void> {
  await pick('rol', role);
  await sheet().find('select').setValue(organisation);
}

/** The first step of ending a role: choose which one. */
async function startEnding(wrapper: VueWrapper, person: number, role = 0): Promise<void> {
  await choose(wrapper, person);
  await heldRoles().at(role)?.find('nldd-button').trigger('click');
  await flushPromises();
}

async function submit(): Promise<void> {
  await sheet().find('form').trigger('submit');
  await flushPromises();
}

async function close(): Promise<void> {
  sheet().element.dispatchEvent(new CustomEvent('close'));
  await flushPromises();
}

describe('the tab of the people', () => {
  it.each([
    ['overview', '?jaar=2027'],
    ['planning', '?jaar=2027&deel=planning'],
    ['forecast', '?jaar=2027&deel=prognose'],
    ['people', '?jaar=2027&deel=personen'],
  ])('is on the %s for who gets the people', async (_screen, address) => {
    vi.setSystemTime(new Date('2026-06-01'));
    api(({ path }) => (path.startsWith('/begrotingen') ? [503, {}] : undefined));
    const wrapper = await screen(address);
    await flushPromises();

    expect(tabs(wrapper)).toContain('Personen');
    expect(wrapper.find('nldd-tab-bar-item[text="Personen"]').attributes('href')).toBe('?jaar=2027&deel=personen');
    vi.useRealTimers();
  });

  it('is not there for who does not get them', async () => {
    api(({ path }) => {
      if (path === '/personen' || path === '/mandaten') return [403, {}];
      return path.startsWith('/begrotingen') ? [503, {}] : undefined;
    });
    const wrapper = await screen('?jaar=2027&deel=planning');
    await flushPromises();

    expect(tabs(wrapper)).toEqual(['Overzicht', 'Aanvragen', 'Planning', 'Prognose']);
  });

  it('is asked for after what the screen shows', async () => {
    const year = held();
    const all = api(({ path }) => (path.endsWith('/planning') ? year.answer.then((): Reply => [503, {}]) : undefined));
    await screen('?jaar=2027&deel=planning');
    expect(asked(all, '/personen')).toBe(0);

    year.release();
    await flushPromises();
    // Once for the tabs, and once for the button of the screen.
    expect(asked(all, '/personen')).toBe(2);
  });
});

describe('the people', () => {
  it('are listed with every role, on whose behalf and what it shows', async () => {
    api();
    const wrapper = await open();

    expect(rows(wrapper).map((row) => row.findAll('p').map((line) => line.text()))).toEqual([
      ['Bo Beheer', 'Beheerder namens Programma Voorbeeld'],
      ['Noor Nieuw', 'Geen rol'],
      [
        'Tess Team',
        'Teamlid namens Programma Voorbeeld, ziet alles',
        'Meelezer namens Ministerie van Voorbeelden, ziet alles behalve functieregels',
      ],
    ]);
    expect(announced(wrapper)).toBe('De personen zijn opgehaald');
  });

  it('do not have their name read as markup', async () => {
    api(({ path }) => (path === '/personen' ? [200, [{ ...TESS, naam: '**Tess**' }]] : undefined));
    const wrapper = await open();

    expect(wrapper.find('nldd-list nldd-text-cell p').text()).toBe('**Tess**');
  });

  it('are not shown to who may not manage them', async () => {
    api(({ path }) => (path === '/personen' ? [403, {}] : undefined));
    const wrapper = await open();

    expect(wrapper.find('nldd-inline-dialog').attributes('text')).toBe('Alleen de beheerder ziet de personen.');
    expect(wrapper.find('nldd-list').exists()).toBe(false);
    expect(wrapper.findAll('nldd-button')).toEqual([]);
    expect(tabs(wrapper)).not.toContain('Personen');
  });

  it('are asked for again after a failure', async () => {
    let failing = true;
    api(({ path }) => (failing && path === '/organisaties' ? [503, { detail: 'Nu niet.' }] : undefined));
    const wrapper = await open();
    expect(wrapper.find('nldd-banner').attributes('text')).toBe('Nu niet.');
    expect(rows(wrapper)).toEqual([]);

    failing = false;
    await button(wrapper, 'Probeer opnieuw').trigger('click');
    await flushPromises();
    expect(rows(wrapper)).toHaveLength(3);
  });

  it('sign out when the session ended', async () => {
    api(({ path }) => {
      if (path === '/personen/voorbeeld') return [200, []];
      return path === '/ik' ? undefined : [401, {}];
    });
    const wrapper = await open();

    expect(wrapper.find('nldd-title[heading-level="1"]').attributes('text')).toBe('Inloggen');
  });
});

describe('giving a role', () => {
  it('starts empty beside the roles that hold, with what shows the least', async () => {
    api();
    const wrapper = await open();
    await choose(wrapper, 2);

    expect(isOpen()).toBe(true);
    expect(title()).toBe('Rollen');
    expect(heldRoles().map((row) => row.find('p').text())).toEqual([
      'Teamlid namens Programma Voorbeeld, ziet alles',
      'Meelezer namens Ministerie van Voorbeelden, ziet alles behalve functieregels',
    ]);
    expect([checked('rol'), checked('budgetinzage')]).toEqual([undefined, 'alleen_totalen']);
    expect(sheet().find('select').element.value).toBe('');
  });

  it('has no list of roles for someone who has none', async () => {
    api();
    const wrapper = await open();
    await choose(wrapper, 1);

    expect(sheet().find('nldd-list').exists()).toBe(false);
  });

  it('has no choice of what an administrator sees, because that is everything', async () => {
    const all = api();
    const wrapper = await open();
    await choose(wrapper, 1);
    await fill('beheerder');
    expect(group('budgetinzage').exists()).toBe(false);
    await submit();

    expect(writes(all)[0]?.body).toEqual({ rol: 'beheerder', budgetinzage: 'alles', organisatie: 'programma' });
    // The choice for another role is not widened by that.
    await choose(wrapper, 1);
    await fill('beheerder');
    await pick('rol', 'team');
    expect(checked('budgetinzage')).toBe('alleen_totalen');
  });

  it('sends nothing without a role and an organisation', async () => {
    const all = api();
    const wrapper = await open();
    await choose(wrapper, 1);
    expect(saveButton().attributes('text')).toBe('Geef rol');
    await submit();

    expect(writes(all)).toEqual([]);
    expect(sheet().findAll('nldd-validation-item').map((item) => item.text())).toEqual([
      'Kies een rol.',
      'Kies een organisatie.',
    ]);
  });

  it('writes the role, closes the panel and reads the people again', async () => {
    const all = api();
    const wrapper = await open();
    await choose(wrapper, 1);
    await fill('meelezer', 'ministerie');
    await pick('budgetinzage', 'zonder_functieregels');
    await submit();

    const body = { rol: 'meelezer', budgetinzage: 'zonder_functieregels', organisatie: 'ministerie' };
    expect(writes(all)).toEqual([{ method: 'POST', path: '/personen/nieuw/rollen', body }]);
    expect(isOpen()).toBe(false);
    expect(wrapper.find('nldd-banner[variant="success"]').attributes('text')).toBe('De rol is gegeven');
    expect(wrapper.find('nldd-banner[variant="success"]').text()).toBe('Noor Nieuw');
    expect(asked(all, '/personen')).toBeGreaterThan(1);
    expect(asked(all, '/rolverschillen')).toBe(2);
  });

  it('shows a refusal and keeps the choice open to change', async () => {
    const all = api(({ method }) => (method !== 'GET' ? [409, { detail: 'Er moet een beheerder zijn.' }] : undefined));
    const wrapper = await open();
    await choose(wrapper, 2);
    await fill('meelezer');
    await submit();

    expect(isOpen()).toBe(true);
    expect(sheet().find('nldd-banner[variant="critical"]').attributes('text')).toBe('Er moet een beheerder zijn.');
    expect(locked()).toBe(false);
    expect(wrapper.find('nldd-banner[variant="success"]').exists()).toBe(false);
    // Something else can have been finished first.
    expect(asked(all, '/rolverschillen')).toBe(2);
  });

  it.each([
    ['no answer', 503],
    ['a failure of the server', 500],
  ])('lets only the same choice go out again after %s', async (_case, status) => {
    let failing = true;
    const all = api(({ method }) => (method !== 'GET' && failing ? [status, { detail: 'Onbekend.' }] : undefined));
    const wrapper = await open();
    await choose(wrapper, 2);
    await fill('meelezer');
    await submit();

    expect(locked()).toBe(true);
    expect(saveButton().attributes('text')).toBe('Probeer opnieuw');

    failing = false;
    await submit();
    expect(writes(all).map((sent) => sent.body)).toEqual([
      { rol: 'meelezer', budgetinzage: 'alleen_totalen', organisatie: 'programma' },
      { rol: 'meelezer', budgetinzage: 'alleen_totalen', organisatie: 'programma' },
    ]);
    expect(isOpen()).toBe(false);
  });

  it('can be started over after an outcome that is unknown', async () => {
    api(({ method }) => (method !== 'GET' ? [503, { detail: 'Onbekend.' }] : undefined));
    const wrapper = await open();
    await choose(wrapper, 2);
    await fill('meelezer');
    await submit();
    await button(sheet(), 'Begin opnieuw').trigger('click');

    expect(locked()).toBe(false);
    expect(checked('rol')).toBeUndefined();
    expect(sheet().find('nldd-banner').exists()).toBe(false);
  });

  it('says on the screen what went wrong after the panel was closed', async () => {
    const write = held();
    api(({ method }) =>
      method !== 'GET' ? write.answer.then((): Reply => [503, { detail: 'Onbekend.' }]) : undefined,
    );
    const wrapper = await open();
    await choose(wrapper, 2);
    await fill('meelezer');
    await submit();
    await close();
    // The change is still on its way, so the panel stays about the same person.
    await choose(wrapper, 0);
    expect(sheet().find('nldd-rich-text').text()).toBe('Tess Team');
    expect(saveButton().attributes('loading')).toBeDefined();
    await close();

    write.release();
    await flushPromises();
    const banner = wrapper.find('nldd-banner[variant="critical"]');
    expect(banner.attributes('text')).toBe('Onbekend.');
    expect(banner.text()).toBe('Dit gaat over de rol van Tess Team.');
  });

  it('signs out when the session ended', async () => {
    api(({ method, path }) => {
      if (path === '/personen/voorbeeld') return [200, []];
      return method !== 'GET' ? [401, {}] : undefined;
    });
    const wrapper = await open();
    await choose(wrapper, 2);
    await fill('meelezer');
    await submit();

    expect(wrapper.find('nldd-title[heading-level="1"]').attributes('text')).toBe('Inloggen');
  });
});

describe('ending a role', () => {
  it('asks first, and then ends only that role', async () => {
    const all = api();
    const wrapper = await open();
    await startEnding(wrapper, 2, 1);
    expect(title()).toBe('Rol beëindigen');
    expect(sheet().find('nldd-rich-text').text()).toContain(
      'Meelezer namens Ministerie van Voorbeelden, ziet alles behalve functieregels',
    );
    expect(sheet().find('nldd-radio-button-group').exists()).toBe(false);
    expect(writes(all)).toEqual([]);
    expect(saveButton().attributes('text')).toBe('Beëindig rol');
    await submit();

    expect(writes(all)).toEqual([{ method: 'DELETE', path: '/personen/tess/rollen/lezer', body: undefined }]);
    expect(isOpen()).toBe(false);
    expect(wrapper.find('nldd-banner[variant="success"]').attributes('text')).toBe('De rol is beëindigd');
    expect(asked(all, '/rolverschillen')).toBe(2);
  });

  it('can be left without ending anything', async () => {
    const all = api();
    const wrapper = await open();
    await startEnding(wrapper, 2);
    expect(sheet().find('nldd-top-title-bar').attributes('back-text')).toBe('Rollen');
    sheet().find('nldd-top-title-bar').element.dispatchEvent(new CustomEvent('back'));
    await flushPromises();

    expect(title()).toBe('Rollen');
    expect(heldRoles()).toHaveLength(2);
    expect(writes(all)).toEqual([]);
  });

  it('starts at the list again when the panel is opened again', async () => {
    api();
    const wrapper = await open();
    await startEnding(wrapper, 2);
    await close();
    await choose(wrapper, 0);

    expect(title()).toBe('Rollen');
  });

  it('shows a refusal', async () => {
    api(({ method }) => (method !== 'GET' ? [409, { detail: 'Er moet een beheerder zijn.' }] : undefined));
    const wrapper = await open();
    await startEnding(wrapper, 0);
    await submit();

    expect(sheet().find('nldd-banner[variant="critical"]').attributes('text')).toBe('Er moet een beheerder zijn.');
    expect(saveButton().attributes('text')).toBe('Beëindig rol');
  });

  it('sends the same again after an unknown outcome, also when the role is gone from the list', async () => {
    let failing = true;
    const all = api(({ method, path }) => {
      if (path === '/personen' && !failing) return [200, [BO, NEW, { ...TESS, rollen: [LEZER] }]];
      if (method === 'GET' || !failing) return undefined;
      failing = false;
      return [503, { detail: 'Onbekend.' }];
    });
    const wrapper = await open();
    await startEnding(wrapper, 2);
    await submit();
    expect(saveButton().attributes('text')).toBe('Probeer opnieuw');
    await submit();

    expect(writes(all).map((sent) => sent.path)).toEqual(Array(2).fill('/personen/tess/rollen/lid'));
    expect(isOpen()).toBe(false);
  });

  it.each([
    ['gives up the own right to give roles', [BEHEER], 0, true],
    ['keeps that right with another role', [BEHEER, { ...BEHEER, id: 'ook', organisatie: MINISTRY }], 0, false],
    ['gives up another role', [BEHEER, LID], 1, false],
  ])('warns only when who is signed in %s', async (_case, rollen, role, warns) => {
    api(({ path }) => (path === '/personen' ? [200, [{ ...BO, rollen }, NEW, TESS]] : undefined));
    const wrapper = await open();
    await startEnding(wrapper, 0, role);

    expect(sheet().find('nldd-banner[variant="warning"]').exists()).toBe(warns);
  });

  it('does not warn about the role of someone else', async () => {
    api(({ path }) => (path === '/personen' ? [200, [{ ...TESS, rollen: [BEHEER] }]] : undefined));
    const wrapper = await open();
    await startEnding(wrapper, 0);

    expect(sheet().find('nldd-banner[variant="warning"]').exists()).toBe(false);
  });
});

describe('where the roles differ from what was recorded', () => {
  const difference = (soort: string, beeindiging = false) => ({
    roltoekenning: `toekenning ${soort}`,
    persoon: 'tess',
    rol: 'meelezer',
    budgetinzage: 'alleen_totalen',
    organisatie: 'ministerie',
    soort,
    beeindiging,
  });
  const differing = (soort: string, beeindiging = false) => {
    let repaired = false;
    return api(({ method, path }) => {
      if (method === 'POST') repaired = true;
      if (path === '/rolverschillen/herstel') return [200, []];
      return path === '/rolverschillen' && !repaired ? [200, [difference(soort, beeindiging)]] : undefined;
    });
  };
  const notice = (wrapper: VueWrapper) => wrapper.find('nldd-banner[variant="warning"]');

  it('has no box when there is no difference', async () => {
    api();

    expect((await open()).find('nldd-banner').exists()).toBe(false);
  });

  it.each([
    [
      'staat_klaar',
      false,
      'Het geven van deze rol is nog niet afgemaakt. De rol geldt nog niet',
      'Maak af',
      'De wijziging is afgemaakt',
    ],
    [
      'staat_klaar',
      true,
      'Het beëindigen van deze rol is nog niet afgemaakt. De rol geldt nog',
      'Maak af',
      'De wijziging is afgemaakt',
    ],
    [
      'gestopt',
      false,
      'Het geven van deze rol is gestopt. De rol geldt niet',
      'Laat vervallen',
      'De wijziging is vervallen',
    ],
    [
      'gestopt',
      true,
      'Het beëindigen van deze rol is gestopt. De rol geldt nog',
      'Laat vervallen',
      'De wijziging is vervallen',
    ],
    ['niet_vastgelegd', false, 'Deze rol geldt, maar is nog niet vastgelegd', 'Leg vast', 'De rol is vastgelegd'],
    [
      'telt_niet',
      false,
      'Deze rol geldt niet, maar het einde is nog niet vastgelegd',
      'Leg het einde vast',
      'Het einde van de rol is vastgelegd',
    ],
  ])('repairs %s, about an end: %s', async (soort, beeindiging, text, label, said) => {
    const all = differing(soort, beeindiging);
    const wrapper = await open();
    expect(notice(wrapper).attributes('text')).toBe(text);
    expect(notice(wrapper).find('p').text()).toBe(
      'Tess Team: Meelezer namens Ministerie van Voorbeelden, ziet alleen totalen',
    );

    await button(notice(wrapper), label).trigger('click');
    await flushPromises();

    const roltoekenningen = soort === 'staat_klaar' ? [] : [`toekenning ${soort}`];
    expect(writes(all)).toEqual([{ method: 'POST', path: '/rolverschillen/herstel', body: { roltoekenningen } }]);
    expect(asked(all, '/rolverschillen')).toBe(2);
    expect(wrapper.find('nldd-banner[variant="success"]').attributes('text')).toBe(said);
  });

  it('opens the panel for a role that was recorded in another way, because a person has to choose', async () => {
    const all = differing('wijkt_af');
    const wrapper = await open();
    await button(notice(wrapper), 'Bekijk de rollen').trigger('click');
    await flushPromises();

    expect(isOpen()).toBe(true);
    expect(sheet().find('nldd-rich-text').text()).toBe('Tess Team');
    expect(writes(all)).toEqual([]);
  });

  it('shows why a repair failed', async () => {
    api(({ method, path }) => {
      if (method === 'POST') return [400, { detail: 'Dit kan Grip niet herstellen.' }];
      return path === '/rolverschillen' ? [200, [difference('niet_vastgelegd')]] : undefined;
    });
    const wrapper = await open();
    await button(notice(wrapper), 'Leg vast').trigger('click');
    await flushPromises();

    expect(wrapper.find('nldd-banner[variant="critical"]').attributes('text')).toBe('Dit kan Grip niet herstellen.');
    expect(wrapper.find('nldd-banner[variant="success"]').exists()).toBe(false);
  });

  it('shows the people also when they cannot be compared', async () => {
    let failing = true;
    api(({ path }) =>
      failing && path === '/rolverschillen' ? [503, { detail: 'Grip kan nu niet nagaan.' }] : undefined,
    );
    const wrapper = await open();
    expect(rows(wrapper)).toHaveLength(3);
    expect(notice(wrapper).attributes('text')).toBe('Grip kan nu niet nagaan.');

    failing = false;
    await button(notice(wrapper), 'Probeer opnieuw').trigger('click');
    await flushPromises();
    expect(wrapper.find('nldd-banner').exists()).toBe(false);
  });
});

describe('what a repair says', () => {
  const waiting = {
    roltoekenning: 'w',
    persoon: 'tess',
    rol: 'meelezer',
    budgetinzage: 'alles',
    organisatie: 'ministerie',
    soort: 'staat_klaar',
    beeindiging: false,
  };
  const unrecorded = { ...waiting, roltoekenning: 'u', persoon: 'bo', soort: 'niet_vastgelegd' };

  const critical = (wrapper: VueWrapper) => wrapper.find('nldd-banner[variant="critical"]');
  const success = (wrapper: VueWrapper) => wrapper.find('nldd-banner[variant="success"]');

  async function press(wrapper: VueWrapper, text: string): Promise<void> {
    await button(wrapper, text).trigger('click');
    await flushPromises();
  }

  it.each([
    ['Maak af', waiting, { ...waiting, soort: 'gestopt' }, 'De wijziging is niet afgemaakt'],
    ['Leg vast', unrecorded, unrecorded, 'De rol is niet vastgelegd'],
    [
      'Leg het einde vast',
      { ...unrecorded, soort: 'telt_niet' },
      { ...unrecorded, soort: 'telt_niet' },
      'Het einde van de rol is niet vastgelegd',
    ],
  ])('is not that %s worked when the answer still holds the difference', async (label, before, after, said) => {
    api(({ method, path }) => {
      if (method === 'POST') return [200, [after]];
      return path === '/rolverschillen' ? [200, [before]] : undefined;
    });
    const wrapper = await open();
    await press(wrapper, label);

    expect(success(wrapper).exists()).toBe(false);
    expect(critical(wrapper).attributes('text')).toBe(said);
  });

  it('forgets a failed repair when a person is chosen', async () => {
    api(({ method, path }) => {
      if (method === 'POST') return [400, { detail: 'Mislukt.' }];
      return path === '/rolverschillen' ? [200, [unrecorded]] : undefined;
    });
    const wrapper = await open();
    await press(wrapper, 'Leg vast');
    expect(critical(wrapper).exists()).toBe(true);
    await choose(wrapper, 2);

    expect(critical(wrapper).exists()).toBe(false);
  });

  it('is sent once when pressed twice', async () => {
    const write = held();
    const all = api(({ method, path }) => {
      if (method === 'POST') return write.answer.then((): Reply => [200, []]);
      return path === '/rolverschillen' ? [200, [unrecorded]] : undefined;
    });
    const wrapper = await open();
    await press(wrapper, 'Leg vast');
    await press(wrapper, 'Leg vast');
    write.release();
    await flushPromises();

    expect(writes(all)).toHaveLength(1);
  });

  it.each([
    [401, 'nldd-title[heading-level="1"]', 'Inloggen'],
    [403, 'nldd-inline-dialog', 'Alleen de beheerder ziet de personen.'],
  ])('leaves the screen on %i', async (status, tag, text) => {
    const all = api(({ method, path }) => {
      if (path === '/personen/voorbeeld') return [200, []];
      if (method === 'POST') return [status, { detail: 'Nee.' }];
      return path === '/rolverschillen' ? [200, [unrecorded]] : undefined;
    });
    const wrapper = await open();
    const before = asked(all, '/organisaties');
    await press(wrapper, 'Leg vast');

    expect(wrapper.find(tag).attributes('text')).toBe(text);
    expect(critical(wrapper).exists()).toBe(false);
    expect(asked(all, '/organisaties')).toBe(before);
  });
});

describe('after an answer that was lost', () => {
  const given = { ...LEZER, id: 'nieuw', budgetinzage: 'alleen_totalen', organisatie: TEAM };
  const changedTess = { ...TESS, rollen: [LID, LEZER, given] };
  const lost = () => {
    throw new TypeError('lost');
  };

  /** The write succeeds and its answer is lost. `after` answers the reading of the people from then on. */
  function losing(after: () => Reply | Promise<Reply> = () => [200, [BO, NEW, changedTess]]): Sent[] {
    let written = false;
    return api(({ method, path }) => {
      if (method !== 'GET') {
        const first = !written;
        written = true;
        return first ? lost() : [200, {}];
      }
      return path === '/personen' && written ? after() : undefined;
    });
  }

  async function save(): Promise<VueWrapper> {
    const wrapper = await open();
    await choose(wrapper, 2);
    await fill('meelezer');
    await submit();
    return wrapper;
  }

  const startOver = async () => {
    await button(sheet(), 'Begin opnieuw').trigger('click');
    await flushPromises();
  };

  it('is unknown what happened', async () => {
    losing();
    await save();

    expect(locked()).toBe(true);
    expect(saveButton().attributes('text')).toBe('Probeer opnieuw');
  });

  it('starts over beside the roles that the person has now', async () => {
    losing();
    await save();
    await startOver();

    expect([locked(), checked('rol'), checked('budgetinzage')]).toEqual([false, undefined, 'alleen_totalen']);
    expect(heldRoles()).toHaveLength(3);
  });

  it('ends no role from an old list while the people are read', async () => {
    const reading = held();
    losing(() => reading.answer.then((): Reply => [200, [BO, NEW, changedTess]]));
    await save();
    await startOver();
    const disabled = () => heldRoles().map((row) => row.find('nldd-button').attributes('disabled') !== undefined);
    expect(disabled()).toEqual([true, true]);

    reading.release();
    await flushPromises();
    expect(disabled()).toEqual([false, false, false]);
  });

  it('keeps the organisations when reading fails too', async () => {
    losing(() => [503, { detail: 'Nu niet.' }]);
    await save();
    await startOver();

    expect(sheet().findAll('option')).toHaveLength(3);
  });
});

describe('what may not go wrong on the way', () => {
  it('sends no organisation that the list does not show any more', async () => {
    let refused = false;
    const all = api(({ method, path }) => {
      if (method !== 'GET') {
        refused = true;
        return [409, { detail: 'Nee.' }];
      }
      return refused && path === '/organisaties' ? [200, [TEAM]] : undefined;
    });
    const wrapper = await open();
    await choose(wrapper, 1);
    await fill('team', 'ministerie');
    // After this the lists are read again behind the panel.
    await submit();
    await submit();

    expect(writes(all)).toHaveLength(1);
  });

  it('is sent once when saved twice', async () => {
    const write = held();
    const all = api(({ method }) => (method !== 'GET' ? write.answer.then((): Reply => [200, {}]) : undefined));
    const wrapper = await open();
    await choose(wrapper, 2);
    await fill('meelezer');
    await submit();
    await submit();
    write.release();
    await flushPromises();

    expect(writes(all)).toHaveLength(1);
  });

  it('waits for its turn behind what is being computed', async () => {
    const comparing = held();
    const all = api(({ path }) =>
      path === '/rolverschillen' ? comparing.answer.then((): Reply => [200, []]) : undefined,
    );
    const wrapper = await open();
    await choose(wrapper, 2);
    await fill('meelezer');
    await submit();
    expect(writes(all)).toEqual([]);

    comparing.release();
    await flushPromises();
    expect(writes(all)).toHaveLength(1);
  });

  it('keeps the form when the panel is opened again during a write', async () => {
    const write = held();
    api(({ method }) => (method !== 'GET' ? write.answer.then((): Reply => [200, {}]) : undefined));
    const wrapper = await open();
    await choose(wrapper, 2);
    await fill('meelezer');
    await submit();
    await close();
    await choose(wrapper, 2);

    expect(checked('rol')).toBe('meelezer');
    write.release();
    await flushPromises();
  });

  it('takes the tab away from who gave the own role away', async () => {
    let gone = false;
    api(({ method, path }) => {
      if (method !== 'GET') gone = true;
      return gone && method === 'GET' && path === '/personen' ? [403, {}] : undefined;
    });
    const wrapper = await open();
    expect(tabs(wrapper)).toContain('Personen');
    await startEnding(wrapper, 0);
    await submit();

    expect(tabs(wrapper)).not.toContain('Personen');
  });

  it.each([
    ['role', '', 'programma'],
    ['organisation', 'team', ''],
  ])('puts the focus on the %s when that is missing', async (field, role, organisation) => {
    api();
    const wrapper = await open();
    await choose(wrapper, 1);
    await fill(role, organisation);
    const focused: (string | null)[] = [];
    const spy = vi.spyOn(HTMLElement.prototype, 'focus').mockImplementation(function (this: HTMLElement) {
      focused.push(this.getAttribute('data-field'));
    });
    await submit();
    spy.mockRestore();

    expect(focused).toEqual([field]);
  });

  it('forgets the messages when another person is chosen', async () => {
    const write = held();
    let refuse = false;
    api(({ method }) => {
      if (method === 'GET' || !refuse) return undefined;
      return write.answer.then((): Reply => [409, { detail: 'Nee.' }]);
    });
    const wrapper = await open();
    await choose(wrapper, 2);
    await fill('meelezer');
    await submit();
    expect(wrapper.find('nldd-banner[variant="success"]').exists()).toBe(true);
    await choose(wrapper, 0);
    expect(wrapper.find('nldd-banner[variant="success"]').exists()).toBe(false);

    refuse = true;
    await fill('meelezer');
    await submit();
    await close();
    write.release();
    await flushPromises();
    expect(wrapper.find('nldd-banner[variant="critical"]').exists()).toBe(true);
    await choose(wrapper, 2);
    expect(wrapper.find('nldd-banner[variant="critical"]').exists()).toBe(false);
  });

  it('does not repeat on the screen what the open panel says', async () => {
    api(({ method }) => (method !== 'GET' ? [409, { detail: 'Nee.' }] : undefined));
    const wrapper = await open();
    await choose(wrapper, 2);
    await fill('meelezer');
    await submit();

    expect(wrapper.find('nldd-banner[variant="critical"]').exists()).toBe(false);
    expect(sheet().find('nldd-banner[variant="critical"]').exists()).toBe(true);
  });
});

describe('a load that was overtaken', () => {
  const renamed = (naam: string): Reply => [200, [{ ...TESS, naam }]];

  async function saveOnce(wrapper: VueWrapper): Promise<void> {
    await choose(wrapper, 0);
    await fill('team');
    await submit();
  }

  it.each<[string, Reply]>([
    ['people', renamed('Oud')],
    ['failure', [503, { detail: 'Oud.' }]],
  ])('does not show its late %s', async (_case, late) => {
    const slow = held();
    let reads = 0;
    api(({ method, path }) => {
      if (method !== 'GET' || path !== '/personen') return undefined;
      // The first is of the screen and the second of its tabs.
      reads += 1;
      if (reads <= 2) return renamed('Eerst');
      return reads === 3 ? slow.answer.then(() => late) : renamed('Nieuw');
    });
    const wrapper = await open();
    await saveOnce(wrapper);
    await saveOnce(wrapper);
    slow.release();
    await flushPromises();

    expect(rows(wrapper)[0]?.find('p').text()).toBe('Nieuw');
    expect(wrapper.find('nldd-banner[variant="critical"]').exists()).toBe(false);
  });

  it('does not ask for the differences', async () => {
    const slow = held();
    const write = held();
    let reads = 0;
    let writing = 0;
    const all = api(({ method, path }) => {
      if (method !== 'GET') return ++writing === 2 ? write.answer.then((): Reply => [200, {}]) : undefined;
      if (path !== '/personen') return undefined;
      reads += 1;
      return reads === 3 ? slow.answer.then(() => renamed('Oud')) : renamed('Tess');
    });
    const wrapper = await open();
    await saveOnce(wrapper);
    await saveOnce(wrapper);
    // Its differences now wait behind the second write.
    slow.release();
    await flushPromises();
    write.release();
    await flushPromises();

    expect(asked(all, '/rolverschillen')).toBe(2);
  });
});

describe('the people after a signal', () => {
  const list = (wrapper: VueWrapper) => rows(wrapper).map((row) => row.findAll('p').map((line) => line.text()).join(': '));
  const DIFFERENCE = { roltoekenning: 'r', persoon: 'tess', rol: 'team', budgetinzage: 'alles', organisatie: 'programma', soort: 'niet_vastgelegd' };

  it('are read again, with what differs, and what went well before stays said', async () => {
    let [people, differing] = [[BO, NEW, TESS], [] as unknown[]];
    api(({ method, path }) => {
      if (method === 'GET' && path === '/personen') return [200, people];
      return path === '/rolverschillen' ? [200, differing] : undefined;
    });
    const wrapper = await open();
    await choose(wrapper, 2);
    await fill('meelezer');
    await submit();
    const before = wrapper.html();
    signal('second');
    await flushPromises();
    expect(wrapper.html()).toBe(before);

    [people, differing] = [[BO, { ...NEW, rollen: [LID] }, TESS], [DIFFERENCE]];
    signal('third');
    await flushPromises();
    expect(list(wrapper)[1]).toBe('Noor Nieuw: Teamlid namens Programma Voorbeeld, ziet alles');
    expect(wrapper.findAll('nldd-banner').map((banner) => banner.attributes('text'))).toEqual([
      'De rol is gegeven',
      'Deze rol geldt, maar is nog niet vastgelegd',
    ]);
    expect(announced(wrapper)).toBe('De personen zijn bijgewerkt');
  });

  it('are first asked for after the first signal, so nothing can be recorded in between', async () => {
    InventedStream.silent = true;
    const all = api();
    await open();
    expect(asked(all, '/organisaties')).toBe(0);
    signal('first');
    await flushPromises();

    expect(asked(all, '/organisaties')).toBe(1);
  });

  it('wait for the panel to close', async () => {
    const all = api();
    const wrapper = await open();
    await choose(wrapper, 2);
    await fill('meelezer');
    signal('second');
    await flushPromises();
    expect(asked(all, '/rolverschillen')).toBe(1);
    expect(checked('rol')).toBe('meelezer');

    await close();
    expect(asked(all, '/rolverschillen')).toBe(2);
  });

  it('do not change under a panel that opens meanwhile', async () => {
    const differing = held();
    let [people, slow] = [[BO, NEW, TESS], false];
    api(({ path }) => {
      if (path === '/personen') return [200, people];
      return path === '/rolverschillen' && slow ? differing.answer.then((): Reply => [200, []]) : undefined;
    });
    const wrapper = await open();
    [people, slow] = [[TESS], true];
    signal('second');
    await flushPromises();
    await choose(wrapper, 1);
    differing.release();
    await flushPromises();
    expect(rows(wrapper)).toHaveLength(3);

    await close();
    expect(rows(wrapper)).toHaveLength(1);
  });

  it('stay when they cannot be read', async () => {
    let failing = false;
    api(() => (failing ? [503, { detail: 'Nu niet.' }] : undefined));
    const wrapper = await open();
    failing = true;
    signal('second');
    await flushPromises();

    expect(rows(wrapper)).toHaveLength(3);
    expect(wrapper.find('nldd-banner').exists()).toBe(false);
  });

  it('go away when this person may no longer see them', async () => {
    let allowed = true;
    api(({ path }) => (allowed || path === '/ik' ? undefined : [403, {}]));
    const wrapper = await open();
    allowed = false;
    signal('second');
    await flushPromises();

    expect(rows(wrapper)).toEqual([]);
    expect(announced(wrapper)).toBe('Alleen de beheerder ziet de personen.');
  });
});
