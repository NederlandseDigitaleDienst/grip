import { flushPromises, type VueWrapper } from '@vue/test-utils';
import { describe, expect, it, vi } from 'vitest';
import { nextTick } from 'vue';

import { api, type Answering, banner, field, page, prepare, type Reply, screen, settle, writes } from './claimSheetHarness';
import { signal } from './signalHarness';

prepare();

const DIRECTOR = {
  mandaat: 'm1',
  functie: 'f1',
  functie_naam: 'Directeur',
  organisatie: 'ministerie',
  organisatie_naam: 'Ministerie',
  maximum: 15_000_00,
  zelf_beslissen: false,
  vanaf: '2027-01-01',
  laatste_dag: null,
  geldt: true,
};
const HOLDING = {
  functievervulling: 'v1',
  functie: 'f1',
  functie_naam: 'Directeur',
  persoon: 'jan',
  persoon_naam: 'Jan Teamlid',
  vanaf: '2027-02-01',
  laatste_dag: null,
  geldt: true,
};
const REGISTER = { mandaten: [DIRECTOR], functievervullingen: [HOLDING] };
const EMPTY = { mandaten: [], functievervullingen: [] };
const ORGANISATIONS = [
  { id: 'ministerie', naam: 'Ministerie' },
  { id: 'programma', naam: 'Programma' },
];
const PEOPLE = [
  { id: 'bo', naam: 'Bo Beheer', rollen: [] },
  { id: 'jan', naam: 'Jan Teamlid', rollen: [] },
];

function register(answer: unknown = REGISTER, answering: Answering = () => undefined) {
  return api(async (sent) => {
    const given = await answering(sent);
    if (given) return given;
    if (sent.method !== 'GET') return undefined;
    if (sent.path === '/mandaten') return [200, answer];
    if (sent.path === '/organisaties') return [200, ORGANISATIONS];
    if (sent.path === '/personen') return [200, PEOPLE];
    return undefined;
  });
}

async function open(): Promise<VueWrapper> {
  history.replaceState(null, '', '?jaar=2027&deel=mandaten');
  return screen();
}

const sheet = (title: string) => page().find(`nldd-sheet[accessible-label="${title}"]`);
const lists = (wrapper: VueWrapper) => wrapper.findAll('nldd-list');
const texts = (wrapper: VueWrapper, list = 0) =>
  lists(wrapper)[list]?.findAll('nldd-list-item').map((row) => row.findAll('p').map((line) => line.text()));
const tabs = (wrapper: VueWrapper) => wrapper.findAll('nldd-tab-bar-item').map((tab) => tab.attributes('text'));
const announced = (wrapper: VueWrapper) => wrapper.find('nldd-visually-hidden[role="status"]').text();
const primary = (wrapper: VueWrapper) =>
  wrapper.findAll('nldd-button[appearance="primary"]').map((one) => one.attributes('text'));

async function press(wrapper: VueWrapper, text: string): Promise<void> {
  await wrapper.find(`nldd-button[text="${text}"]`).trigger('click');
  await settle();
}

async function menu(wrapper: VueWrapper, row: string, item: string): Promise<void> {
  const button = wrapper.find(`nldd-icon-button[accessible-label^="${row}"]`);
  button.find(`nldd-menu-item[text="${item}"]`).element.dispatchEvent(new CustomEvent('select'));
  await settle();
}

async function type(label: string, value: string): Promise<void> {
  const input = field(label).find('nldd-text-field, nldd-date-field');
  input.element.dispatchEvent(new CustomEvent('input', { detail: { value } }));
  await nextTick();
}

const select = (label: string, value: string) => field(label).find('select').setValue(value);

async function limit(value: 'bedrag' | 'geen'): Promise<void> {
  page()
    .find('nldd-radio-button-group[name="maximum"]')
    .element.dispatchEvent(new CustomEvent('change', { detail: { value } }));
  await nextTick();
}

async function submit(title: string): Promise<void> {
  await sheet(title).find('form').trigger('submit');
  await settle();
}

async function close(title: string): Promise<void> {
  sheet(title).element.dispatchEvent(new CustomEvent('close'));
  await settle();
}

async function fillMandate(amount = '1.250,5'): Promise<void> {
  await select('Functie', 'nieuw');
  await type('Naam van de nieuwe functie', '  Hoofd “Über” **zaken**  ');
  await select('Namens', 'programma');
  await limit('bedrag');
  await type('Bedrag', amount);
  await type('Eerste dag', '2027-03-01');
  await type('Bron', ' Mandaatbesluit, bijlage 1, van 23 februari 2026 ');
}

describe('the mandates', () => {
  it('are listed per function with who fulfils it', async () => {
    register();
    const wrapper = await open();

    expect(wrapper.find('h2').text()).toBe('Directeur');
    expect(texts(wrapper)).toEqual([
      ['€\u00a015.000'].map((amount) => `Tot ${amount} namens Ministerie`).concat([
        'Vanaf 1 januari 2027',
        'Mag niet over de eigen aanvraag beslissen',
      ]),
      ['Vervuld door Jan Teamlid', 'Vanaf 1 februari 2027'],
    ]);
    expect(primary(wrapper).filter((text) => text === 'Mandaat toevoegen')).toHaveLength(1);
    expect(tabs(wrapper)).toContain('Mandaten');
    expect(wrapper.find('nldd-tab-bar-item[current]').attributes('text')).toBe('Mandaten');
    expect(announced(wrapper)).toBe('De mandaten zijn opgehaald');
  });

  it('show apart what no longer holds or does not hold yet', async () => {
    vi.setSystemTime(new Date('2027-06-01T12:00:00'));
    register({
      mandaten: [
        { ...DIRECTOR, maximum: null, zelf_beslissen: true },
        { ...DIRECTOR, mandaat: 'oud', vanaf: '2026-01-01', laatste_dag: '2026-12-31', geldt: false },
        { ...DIRECTOR, mandaat: 'straks', vanaf: '2028-01-01', geldt: false },
      ],
      functievervullingen: [],
    });
    const wrapper = await open();

    expect(texts(wrapper)).toEqual([
      ['Geen maximum, namens Ministerie', 'Vanaf 1 januari 2027', 'Mag over de eigen aanvraag beslissen'],
      ['Niemand vervult deze functie nu'],
    ]);
    expect(wrapper.find('h3').text()).toBe('Geldt nu niet');
    expect(texts(wrapper, 1)?.map((row) => row[1])).toEqual([
      'Gold vanaf 1 januari 2026 tot en met 31 december 2026',
      'Gaat in op 1 januari 2028',
    ]);
    // An end that is recorded cannot be recorded again.
    const old = lists(wrapper)[1]?.findAll('nldd-list-item')[0];
    expect(old?.findAll('nldd-menu-item').map((item) => item.attributes('text'))).toEqual([
      'Laatste dag intrekken',
      'Ingevoerd per vergissing',
    ]);
  });

  it('say in one sentence that there is none, beside the primary action', async () => {
    register(EMPTY);
    const wrapper = await open();

    expect(wrapper.find('nldd-inline-dialog').attributes('text')).toBe('Er is nog geen mandaat vastgelegd.');
    expect(lists(wrapper)).toHaveLength(0);
    expect(primary(wrapper)).toContain('Mandaat toevoegen');
  });

  it('are not shown to who may not manage them', async () => {
    register(REGISTER, ({ path }) => (path === '/mandaten' ? [403, {}] : undefined));
    const wrapper = await open();

    expect(wrapper.find('nldd-inline-dialog').attributes('text')).toBe('Alleen de beheerder ziet de mandaten.');
    expect(lists(wrapper)).toHaveLength(0);
    expect(wrapper.find('nldd-button[text="Mandaat toevoegen"]').exists()).toBe(false);
    expect(tabs(wrapper)).not.toContain('Mandaten');
  });

  it('are read again when something was recorded', async () => {
    let answer: unknown = EMPTY;
    register(EMPTY, ({ path }) => (path === '/mandaten' ? [200, answer] : undefined));
    const wrapper = await open();

    answer = REGISTER;
    signal('other');
    await flushPromises();
    await settle();

    expect(wrapper.find('h2').text()).toBe('Directeur');
    expect(announced(wrapper)).toBe('De mandaten zijn bijgewerkt');
  });
});

describe('adding a mandate', () => {
  it('records the texts and then the mandate, without calculating', async () => {
    const all = register();
    const wrapper = await open();
    await press(wrapper, 'Mandaat toevoegen');
    await fillMandate();
    await submit('Mandaat toevoegen');

    const sent = writes(all);
    expect(sent.map((one) => one.path)).toEqual(['/teksten', '/teksten', '/mandaten']);
    expect(sent[0]?.body).toEqual({ soort: 'functie', inhoud: 'Hoofd “Über” **zaken**' });
    expect(sent[1]?.body).toEqual({ soort: 'bron', inhoud: 'Mandaatbesluit, bijlage 1, van 23 februari 2026' });
    expect(sent[2]?.body).toEqual({
      functie: sent[0]?.key,
      organisatie: 'programma',
      maximum: 125050,
      zelf_beslissen: false,
      vanaf: '2027-03-01',
      bron: sent[1]?.key,
    });
    expect(wrapper.find('nldd-banner[variant="success"]').attributes('text')).toBe('Het mandaat is vastgelegd');
    expect(sheet('Mandaat toevoegen').attributes('open')).toBeUndefined();
  });

  it('takes an existing function, no maximum and an own request', async () => {
    const all = register();
    const wrapper = await open();
    await press(wrapper, 'Mandaat toevoegen');
    await select('Functie', 'f1');
    await select('Namens', 'ministerie');
    await limit('geen');
    await type('Eerste dag', '2027-03-01');
    page()
      .find('nldd-checkbox-field')
      .element.dispatchEvent(new CustomEvent('change', { detail: { checked: true } }));
    await type('Bron', 'Verzonnen besluit');
    await submit('Mandaat toevoegen');

    expect(writes(all).at(-1)?.body).toMatchObject({ functie: 'f1', maximum: null, zelf_beslissen: true });
    expect(writes(all)).toHaveLength(2);
  });

  it('asks for what is missing and does not take a function twice', async () => {
    const all = register();
    const wrapper = await open();
    await press(wrapper, 'Mandaat toevoegen');
    await submit('Mandaat toevoegen');
    const errors = () =>
      page()
        .findAll('nldd-validation-item')
        .map((item) => item.text())
        .filter(Boolean);
    expect(errors()).toEqual([
      'Kies een functie.',
      'Kies een organisatie.',
      'Kies een bedrag of geen maximum.',
      'Vul de eerste dag in.',
      'Vul in waar het mandaat uit blijkt.',
    ]);

    await fillMandate('veel');
    await type('Naam van de nieuwe functie', ' directeur ');
    await submit('Mandaat toevoegen');
    expect(errors()).toEqual(['Deze functie bestaat al. Kies haar in de lijst.', 'Vul een bedrag in, zoals 1.250,50.']);
    expect(writes(all)).toEqual([]);
  });

  it('shows a refusal and keeps what was filled in', async () => {
    const all = register(REGISTER, ({ path }) =>
      path === '/mandaten' && writes(all).length > 2 ? [400, { detail: 'Dit mandaat kan niet.' }] : undefined,
    );
    const wrapper = await open();
    await press(wrapper, 'Mandaat toevoegen');
    await fillMandate();
    await submit('Mandaat toevoegen');

    expect(banner().attributes('text')).toBe('Dit mandaat kan niet.');
    expect(field('Bedrag').find('nldd-text-field').attributes('value')).toBe('1.250,5');
    expect(field('Bedrag').find('nldd-text-field').attributes('readonly')).toBeUndefined();
  });

  it('sends the same again after an unknown outcome, also after the panel was closed', async () => {
    let failing = true;
    let answer: unknown = REGISTER;
    const all = register(REGISTER, ({ method, path }): Reply | undefined => {
      if (path !== '/mandaten') return undefined;
      if (method === 'GET') return [200, answer];
      return failing ? [503, { detail: 'Geen antwoord.' }] : undefined;
    });
    const wrapper = await open();
    await press(wrapper, 'Mandaat toevoegen');
    await fillMandate();
    await submit('Mandaat toevoegen');
    expect(page().find('nldd-button[type="submit"]').attributes('text')).toBe('Probeer opnieuw');
    expect(field('Bedrag').find('nldd-text-field').attributes('readonly')).toBeDefined();

    // It was recorded after all, and the register now holds the new function.
    answer = {
      mandaten: [DIRECTOR, { ...DIRECTOR, mandaat: 'm2', functie: 'f2', functie_naam: 'Hoofd “Über” **zaken**' }],
      functievervullingen: [],
    };
    await close('Mandaat toevoegen');
    expect(announced(wrapper)).toBe('Het is niet zeker of het mandaat is vastgelegd.');
    await press(wrapper, 'Mandaat toevoegen');

    failing = false;
    await submit('Mandaat toevoegen');
    const posted = writes(all);
    expect(posted.map((one) => one.path)).toEqual(['/teksten', '/teksten', '/mandaten', '/mandaten']);
    expect(posted[3]?.key).toBe(posted[2]?.key);
    expect(posted[3]?.body).toEqual(posted[2]?.body);
  });

  const kept = (wrapper: VueWrapper) => wrapper.find('nldd-banner[variant="warning"]');

  it('shows a kept form on the screen, also with an empty list and a list that fails', async () => {
    let listed: Reply = [200, EMPTY];
    register(EMPTY, ({ method, path }): Reply | undefined => {
      if (path !== '/mandaten') return undefined;
      return method === 'GET' ? listed : [503, {}];
    });
    const wrapper = await open();
    await press(wrapper, 'Mandaat toevoegen');
    await type('Functie', 'Directeur');
    await select('Namens', 'ministerie');
    await limit('geen');
    await type('Eerste dag', '2027-03-01');
    await type('Bron', 'Mail');
    await submit('Mandaat toevoegen');
    expect(kept(wrapper).exists()).toBe(false);
    await close('Mandaat toevoegen');

    expect(kept(wrapper).attributes('text')).toBe('Het is niet zeker of het mandaat is vastgelegd.');
    expect(wrapper.find('nldd-inline-dialog').attributes('text')).toBe('Er is nog geen mandaat vastgelegd.');

    listed = [500, { detail: 'Nu niet.' }];
    signal('other');
    await flushPromises();
    await press(wrapper, 'Ga verder met het mandaat');
    expect(sheet('Mandaat toevoegen').attributes('open')).toBeDefined();
    await close('Mandaat toevoegen');
    expect(wrapper.find('nldd-banner[variant="critical"]').attributes('text')).toBe('Nu niet.');
    expect(kept(wrapper).exists()).toBe(true);
  });

  it('does not take a function that is gone from the register', async () => {
    let answer: unknown = REGISTER;
    const all = register(REGISTER, ({ method, path }): Reply | undefined => {
      if (path !== '/mandaten') return undefined;
      return method === 'GET' ? [200, answer] : [400, { detail: 'Dit kan niet.' }];
    });
    const wrapper = await open();
    await press(wrapper, 'Mandaat toevoegen');
    await select('Functie', 'f1');
    await select('Namens', 'ministerie');
    await limit('geen');
    await type('Eerste dag', '2027-03-01');
    await type('Bron', 'Mail');
    await submit('Mandaat toevoegen');
    answer = { mandaten: [{ ...DIRECTOR, functie: 'f9', functie_naam: 'Ander' }], functievervullingen: [] };
    await close('Mandaat toevoegen');
    await press(wrapper, 'Ga verder met het mandaat');
    const before = writes(all).length;
    await submit('Mandaat toevoegen');

    expect(field('Functie').find('nldd-validation-item').text()).toBe('Kies een functie.');
    expect(writes(all)).toHaveLength(before);
  });

  it('keeps a typed function name in sight when another function appears', async () => {
    let answer: unknown = EMPTY;
    register(EMPTY, ({ method, path }): Reply | undefined => {
      if (path !== '/mandaten') return undefined;
      return method === 'GET' ? [200, answer] : [400, { detail: 'Dit kan niet.' }];
    });
    const wrapper = await open();
    await press(wrapper, 'Mandaat toevoegen');
    await type('Functie', 'Secretaris');
    await select('Namens', 'ministerie');
    await limit('geen');
    await type('Eerste dag', '2027-03-01');
    await type('Bron', 'Mail');
    await submit('Mandaat toevoegen');
    answer = REGISTER;
    await close('Mandaat toevoegen');
    await press(wrapper, 'Ga verder met het mandaat');

    expect(field('Naam van de nieuwe functie').find('nldd-text-field').attributes('value')).toBe('Secretaris');
  });

  it('closes and reads again when an unknown outcome is given up', async () => {
    const all = register(REGISTER, ({ method, path }) => (method === 'POST' && path === '/mandaten' ? [503, {}] : undefined));
    const wrapper = await open();
    await press(wrapper, 'Mandaat toevoegen');
    await fillMandate();
    await submit('Mandaat toevoegen');
    const before = all.filter((one) => one.method === 'GET' && one.path === '/mandaten').length;
    await press(page() as unknown as VueWrapper, 'Begin opnieuw');

    expect(sheet('Mandaat toevoegen').attributes('open')).toBeUndefined();
    expect(all.filter((one) => one.method === 'GET' && one.path === '/mandaten').length).toBeGreaterThan(before);
  });
});

describe('changing a function', () => {
  it('adds a person', async () => {
    const all = register();
    const wrapper = await open();
    await press(wrapper, 'Persoon toevoegen');
    await select('Persoon', 'bo');
    await type('Eerste dag', '2027-03-01');
    await type('Bron', 'Verzonnen besluit');
    await submit('Persoon toevoegen');

    const sent = writes(all);
    expect(sent.map((one) => one.path)).toEqual(['/teksten', '/functievervullingen']);
    expect(sent[1]?.body).toEqual({ functie: 'f1', persoon: 'bo', vanaf: '2027-03-01', bron: sent[0]?.key });
    expect(wrapper.find('nldd-banner[variant="success"]').attributes('text')).toBe('De persoon is toegevoegd');
  });

  it('keeps a change that did not end well, and offers no other one meanwhile', async () => {
    let failing = true;
    const all = register(REGISTER, ({ path }): Reply | undefined =>
      failing && path === '/mandaten/m1/beeindigingen' ? [503, {}] : undefined,
    );
    const wrapper = await open();
    await menu(wrapper, 'Acties voor het mandaat', 'Beëindigen');
    await type('Laatste dag', '2027-12-31');
    await type('Bron', 'Mail');
    await submit('Beëindigen');
    await close('Beëindigen');

    expect(wrapper.find('nldd-banner[variant="warning"]').attributes('text')).toBe(
      'Het is niet zeker of de wijziging is vastgelegd.',
    );
    expect(wrapper.findAll('nldd-list nldd-menu-item').map((item) => item.attributes('text'))).toEqual(['Beëindigen']);
    expect(wrapper.find('nldd-button[text="Persoon toevoegen"]').exists()).toBe(false);

    await press(wrapper, 'Ga verder met de wijziging');
    failing = false;
    await submit('Beëindigen');
    const posted = writes(all).filter((one) => one.path === '/mandaten/m1/beeindigingen');
    expect(posted[1]?.key).toBe(posted[0]?.key);
    expect(wrapper.findAll('nldd-list nldd-menu-item').length).toBeGreaterThan(1);
  });

  it.each([
    ['Acties voor het mandaat', '/mandaten/m1', 'Het hele mandaat vervalt'],
    ['Acties voor Jan Teamlid', '/functievervullingen/v1', 'Deze persoon in de functie vervalt'],
  ])('withdraws only the last day with %s', async (row, path, whole) => {
    const ended = { laatste_dag: '2027-12-31' };
    const all = register({ mandaten: [{ ...DIRECTOR, ...ended }], functievervullingen: [{ ...HOLDING, ...ended }] });
    const wrapper = await open();

    await menu(wrapper, row, 'Ingevoerd per vergissing');
    expect(sheet('Ingevoerd per vergissing').text()).toContain(whole);
    await close('Ingevoerd per vergissing');

    await menu(wrapper, row, 'Laatste dag intrekken');
    expect(sheet('Laatste dag intrekken').text()).toContain('tot en met 31 december 2027');
    await type('Bron', 'Mail');
    await submit('Laatste dag intrekken');

    expect(writes(all).at(-1)).toMatchObject({
      path: `${path}/beeindigingen/intrekkingen`,
      body: { laatste_dag: '2027-12-31', bron: writes(all).at(-2)?.key },
    });
  });

  const endedOn = (last: string) => ({ mandaten: [{ ...DIRECTOR, laatste_dag: last }], functievervullingen: [] });
  const ends = (all: ReturnType<typeof register>) =>
    writes(all).filter((one) => one.path === '/mandaten/m1/beeindigingen/intrekkingen');

  it('sends the day that was shown again, also when the register has another one by then', async () => {
    let answer = endedOn('2027-12-31');
    let failing = true;
    const all = register(answer, ({ method, path }): Reply | undefined => {
      if (method === 'GET') return path === '/mandaten' ? [200, answer] : undefined;
      return failing && path.endsWith('/beeindigingen/intrekkingen') ? [503, {}] : undefined;
    });
    const wrapper = await open();
    await menu(wrapper, 'Acties voor het mandaat', 'Laatste dag intrekken');
    await type('Bron', 'Mail');
    await submit('Laatste dag intrekken');
    answer = endedOn('2028-06-30');
    await close('Laatste dag intrekken');
    await press(wrapper, 'Ga verder met de wijziging');
    failing = false;
    await submit('Laatste dag intrekken');

    expect(ends(all).map((one) => one.body.laatste_dag)).toEqual(['2027-12-31', '2027-12-31']);
    expect(ends(all)[1]?.key).toBe(ends(all)[0]?.key);
  });

  it('reads again after another end counts, and offers the outdated day no more', async () => {
    let answer = endedOn('2027-12-31');
    const all = register(answer, ({ method, path }): Reply | undefined => {
      if (method === 'GET') return path === '/mandaten' ? [200, answer] : undefined;
      if (!path.endsWith('/beeindigingen/intrekkingen')) return undefined;
      answer = endedOn('2028-06-30');
      return [409, { detail: 'De laatste dag is intussen een andere.' }];
    });
    const wrapper = await open();
    await menu(wrapper, 'Acties voor het mandaat', 'Laatste dag intrekken');
    await type('Bron', 'Mail');
    await submit('Laatste dag intrekken');

    expect(sheet('Laatste dag intrekken').find('nldd-banner[variant="critical"]').attributes('text')).toBe(
      'De laatste dag is intussen een andere.',
    );
    expect(sheet('Laatste dag intrekken').find('nldd-button[type="submit"]').exists()).toBe(false);
    expect(texts(wrapper)?.[0]?.[1]).toContain('30 juni 2028');
    await submit('Laatste dag intrekken');
    expect(ends(all)).toHaveLength(1);

    await press(page() as unknown as VueWrapper, 'Begin opnieuw');
    expect(wrapper.find('nldd-banner[variant="warning"]').exists()).toBe(false);
    await menu(wrapper, 'Acties voor het mandaat', 'Laatste dag intrekken');
    expect(sheet('Laatste dag intrekken').text()).toContain('30 juni 2028');
    expect(sheet('Laatste dag intrekken').text()).not.toContain('31 december 2027');
  });

  it('names two equal rows apart', async () => {
    register({ mandaten: [DIRECTOR, { ...DIRECTOR, mandaat: 'm2', vanaf: '2027-02-01' }], functievervullingen: [] });
    const wrapper = await open();

    const labels = wrapper.findAll('nldd-icon-button').map((button) => button.attributes('accessible-label'));
    expect(new Set(labels).size).toBe(2);
  });

  it.each([
    ['Acties voor het mandaat', '/mandaten/m1'],
    ['Acties voor Jan Teamlid', '/functievervullingen/v1'],
  ])('ends and withdraws with %s', async (row, path) => {
    const all = register();
    const wrapper = await open();

    await menu(wrapper, row, 'Beëindigen');
    await type('Laatste dag', '2026-01-01');
    await type('Bron', 'Verzonnen besluit');
    await submit('Beëindigen');
    expect(writes(all)).toEqual([]);
    expect(sheet('Beëindigen').text()).toContain('De laatste dag kan niet voor de eerste dag liggen');

    await type('Laatste dag', '2027-12-31');
    await submit('Beëindigen');
    expect(writes(all).at(-1)).toMatchObject({ path: `${path}/beeindigingen`, body: { laatste_dag: '2027-12-31' } });

    await menu(wrapper, row, 'Ingevoerd per vergissing');
    await type('Bron', 'Mail');
    await submit('Ingevoerd per vergissing');
    expect(writes(all).at(-1)).toMatchObject({ path: `${path}/intrekkingen`, body: { bron: writes(all).at(-2)?.key } });
  });
});
