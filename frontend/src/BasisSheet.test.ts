import { describe, expect, it } from 'vitest';

import {
  api,
  ASSIGNMENT,
  type Answering,
  choose,
  field,
  held,
  kinds,
  locked,
  page,
  prepare,
  press,
  reply,
  type Reply,
  screen,
  settle,
  submit,
  type,
  writes,
} from './claimSheetHarness';
import { euros } from './format';
import { signal } from './signalHarness';

prepare();

const EXPECTED = {
  ...ASSIGNMENT,
  claim: 'advies',
  omschrijving: 'Advies',
  grondslag: 'schatting',
  bedrag: 1_000_00,
  geclaimd: 0,
  voorzien: 1_000_00,
};
const PROMISED = {
  ...EXPECTED,
  grondslag: 'toezegging',
  opdracht_volgt_nog: true,
  geclaimd: 1_000_00,
  voorzien: 0,
};

/** The API with these claims. A test answers what else it cares about. */
function claims(listed: unknown[], answering: Answering = () => undefined) {
  return api((sent) => (sent.method === 'GET' && sent.path.endsWith('/claims') ? [200, listed] : answering(sent)));
}

// The panel of a new claim is there too, so this one is found by its title.
function sheet() {
  const found = page()
    .findAll('nldd-sheet')
    .find((one) => one.find('nldd-top-title-bar').attributes('text') === 'Toezegging, offerte of opdrachtbrief');
  if (!found) throw new Error('No panel for a basis');
  return found;
}
const isOpen = () => sheet().attributes('open') !== undefined;
const banner = () => sheet().find('nldd-banner[variant="critical"]');
async function close(): Promise<void> {
  sheet().element.dispatchEvent(new CustomEvent('close'));
  await settle();
}

const rows = (wrapper: Awaited<ReturnType<typeof screen>>) => wrapper.findAll('nldd-list-item[button]');

async function openBasis(wrapper: Awaited<ReturnType<typeof screen>>, name = 'Advies') {
  const row = rows(wrapper).find((one) => one.text().includes(name));
  if (!row) throw new Error(`No row to open for ${name}`);
  await row.trigger('click');
  await settle();
}

async function withClaim(claim: unknown = EXPECTED, answering?: Answering) {
  const all = claims([claim], answering);
  const wrapper = await screen();
  await openBasis(wrapper);
  return { all, wrapper };
}

async function promise(): Promise<void> {
  await choose('grondslag', 'toezegging');
  await type('Bedrag van de toezegging', '1.300');
  await type('Dag van toezegging', '2026-12-01');
  await type('Bron van de toezegging', 'Mail');
}

const choices = () => page().findAll('nldd-radio-button-field').map((one) => one.attributes('value'));
const submitButton = () => page().find('nldd-button[type="submit"]');

describe('a claim in the overview', () => {
  it('opens the panel for a basis, with what counts now', async () => {
    await withClaim();

    expect(isOpen()).toBe(true);
    // The panel is made when it opens, before its title bar has a text to take the name from.
    expect(sheet().attributes('accessible-label')).toBe('Toezegging, offerte of opdrachtbrief');
    expect(sheet().text()).toContain('Advies');
    expect(sheet().text().replaceAll(' ', ' ')).toContain(`Nu: schatting, ${euros(1_000_00)}`.replaceAll(' ', ' '));
  });

  it('does not open for who may not record', async () => {
    claims([EXPECTED], ({ path }) => (path === '/personen' ? [403, {}] : undefined));
    const wrapper = await screen();

    expect(rows(wrapper)).toHaveLength(0);
    expect(page().find('nldd-sheet').exists()).toBe(false);
  });

  it('does not open when nothing heavier than what counts can be recorded', async () => {
    claims([{ ...EXPECTED, grondslag: 'opdrachtbrief' }]);

    expect(rows(await screen())).toHaveLength(0);
  });

  it.each([
    ['schatting', ['toezegging', 'uitgebrachte_offerte', 'aanvaarde_offerte', 'opdrachtbrief']],
    ['offerte_uitgebracht', ['toezegging', 'aanvaarde_offerte', 'opdrachtbrief']],
    ['toezegging', ['aanvaarde_offerte', 'opdrachtbrief']],
    ['offerte_aanvaard', ['opdrachtbrief']],
  ])('offers what is heavier than %s', async (grondslag, offered) => {
    await withClaim({ ...EXPECTED, grondslag });

    expect(choices()).toEqual(offered);
  });
});

describe('adding a basis', () => {
  it('records nothing while something is missing, and says what', async () => {
    const { all } = await withClaim();
    await submit();
    expect(page().find('#fout-basisKind').text()).toBe('Kies wat er ligt.');

    await choose('grondslag', 'toezegging');
    await submit();

    expect(writes(all)).toEqual([]);
    expect(page().findAll('[invalid]').map((found) => found.attributes('data-field'))).toEqual([
      'basisAmount',
      'promised',
      'basisSource',
    ]);
  });

  it('records a promise with another amount, and reads the year again', async () => {
    const { all } = await withClaim();
    await promise();
    const read = all.length;
    await submit();

    const sent = writes(all);
    expect(sent.map((one) => one.path)).toEqual(['/teksten', '/claims/advies/grondslagen']);
    expect(sent[0]?.body).toEqual({ soort: 'bron', inhoud: 'Mail' });
    expect(sent[1]?.body).toEqual({
      soort: 'toezegging',
      bedrag: 1_300_00,
      bron: sent[0]?.key,
      dag_van_toezegging: '2026-12-01',
      dag_van_vastlegging: null,
    });
    expect(new Set(sent.map((one) => one.key)).size).toBe(2);
    expect(all.slice(read).map((one) => one.path)).toContain('/begrotingen/2027/claims');
    expect(isOpen()).toBe(false);
    expect(page().find('nldd-banner[variant="success"]').exists()).toBe(false);
  });

  it('records the letter after a promise', async () => {
    const { all, wrapper } = await withClaim(PROMISED);
    await choose('grondslag', 'opdrachtbrief');
    await type('Bedrag van de opdrachtbrief', '1.250,50');
    await type('Dag van vastlegging', '2026-12-02');
    await type('Bron van de opdrachtbrief', 'Brief');
    await submit();

    expect(writes(all).at(-1)?.body).toEqual({
      soort: 'opdrachtbrief',
      bedrag: 1_250_50,
      bron: writes(all)[0]?.key,
      dag_van_vastlegging: '2026-12-02',
    });
    expect(wrapper.find('nldd-banner[variant="success"]').attributes('text')).toBe('Toezegging, offerte of opdrachtbrief vastgelegd bij Advies');
    expect(wrapper.find('nldd-visually-hidden[role="status"]').text()).toContain('Toezegging, offerte of opdrachtbrief vastgelegd bij Advies.');
  });

  const short: Answering = ({ method, path }) =>
    method === 'GET' && path === '/begrotingen/2027' ? [200, { reden_ontbreekt: true, redenen: [] }] : undefined;

  it('asks the reason for a shortfall, and records it for the year', async () => {
    const { all } = await withClaim(EXPECTED, short);
    await promise();
    await submit();
    expect(isOpen()).toBe(true);
    expect(page().find('nldd-banner[variant="warning"]').exists()).toBe(true);
    expect(locked('Bedrag van de toezegging')).toBe(true);
    await submit();
    expect(page().find('#fout-reason').text()).toBe('Vul de reden in.');

    await type('Reden van het tekort', ' Kan niet wachten ');
    await submit();

    const sent = writes(all);
    // The source of the basis is that of the reason too, so its text is recorded once.
    expect(kinds(sent)).toEqual(['teksten', 'grondslagen', 'teksten', 'redenen']);
    expect(sent[2]?.body).toEqual({ soort: 'reden', inhoud: 'Kan niet wachten' });
    expect(sent[3]?.body).toEqual({ begrotingsjaar: 2027, reden: sent[2]?.key, bron: sent[0]?.key });
    expect(isOpen()).toBe(false);
  });

  it('is closed without a reason when asked, and reads the year again', async () => {
    const { all, wrapper } = await withClaim(EXPECTED, short);
    await promise();
    await submit();
    const read = all.length;
    await press(page(), 'Sluit zonder reden');

    expect(isOpen()).toBe(false);
    expect(all.slice(read).map((one) => one.path)).toContain('/begrotingen/2027/claims');
    expect(wrapper.find('nldd-banner[variant="success"]').attributes('text')).toBe('Toezegging, offerte of opdrachtbrief vastgelegd bij Advies');
    expect(kinds(writes(all))).toEqual(['teksten', 'grondslagen']);
  });

  it('is closed when it is given up after an unknown outcome, and reads the year again', async () => {
    const { all, wrapper } = await withClaim(EXPECTED, ({ path }): Reply | undefined =>
      path.endsWith('/grondslagen') ? [503, { detail: 'Grip is druk.' }] : undefined,
    );
    await promise();
    await submit();
    const read = all.length;
    await press(page(), 'Begin opnieuw');

    expect(isOpen()).toBe(false);
    expect(all.slice(read).map((one) => one.path)).toContain('/begrotingen/2027/claims');
    expect(wrapper.find('nldd-banner').exists()).toBe(false);
    await openBasis(wrapper);
    expect(choices()).toHaveLength(4);
    expect(sheet().find('nldd-banner').exists()).toBe(false);
  });

  it('asks no reason for a claim that does not count', async () => {
    await withClaim({ ...EXPECTED, telt_mee: false }, short);
    await promise();
    await submit();

    expect(isOpen()).toBe(false);
  });

  it('sends the same again after an unknown outcome, also after the panel was closed', async () => {
    let answers = 0;
    const { all, wrapper } = await withClaim(EXPECTED, ({ path }): Reply | undefined =>
      path.endsWith('/grondslagen') && answers++ === 0 ? [503, { detail: 'Grip is druk.' }] : undefined,
    );
    await promise();
    await submit();
    expect(banner().attributes('text')).toBe('Grip is druk.');
    expect(locked('Bedrag van de toezegging')).toBe(true);
    await close();
    expect(wrapper.find('nldd-banner[variant="warning"]').attributes('text')).toBe(
      'Het is niet zeker of de toezegging is vastgelegd.',
    );

    await press(wrapper, 'Ga verder met vastleggen');
    await submit();

    const sent = writes(all);
    expect(kinds(sent)).toEqual(['teksten', 'grondslagen', 'grondslagen']);
    expect(sent[2]?.key).toBe(sent[1]?.key);
    expect(sent[2]?.body).toEqual(sent[1]?.body);
    expect(isOpen()).toBe(false);
  });

  it('keeps a form that was sent for its own claim only, until it is given up', async () => {
    const other = { ...EXPECTED, claim: 'zaal', omschrijving: 'Zaal' };
    claims([EXPECTED, other], ({ path }) => (path.endsWith('/grondslagen') ? [400, { detail: 'Nee.' }] : undefined));
    const wrapper = await screen();
    await openBasis(wrapper);
    await promise();
    await submit();
    await close();

    expect(rows(wrapper).map((row) => row.text())).toEqual([expect.stringContaining('Advies')]);
    await openBasis(wrapper);
    await press(page(), 'Begin opnieuw');
    await close();
    expect(rows(wrapper)).toHaveLength(2);
    await openBasis(wrapper, 'Zaal');
    expect(sheet().text()).toContain('Zaal');
    expect(field('Wat er ligt').exists()).toBe(true);
    expect(choices()).toHaveLength(4);
  });

  it('stays about the year of its claim when it is started again on another year', async () => {
    let refused = false;
    const { all, wrapper } = await withClaim(EXPECTED, (sent): Reply | undefined => {
      if (sent.path.endsWith('/grondslagen') && !refused) {
        refused = true;
        return [400, { detail: 'Nee.' }];
      }
      return short(sent) as Reply | undefined;
    });
    await promise();
    await submit();
    await close();
    await wrapper.find('nldd-menu-item[text="2028"]').trigger('select');
    await settle();
    await press(wrapper, 'Ga verder met vastleggen');
    await press(page(), 'Begin opnieuw');
    await promise();
    await submit();
    await type('Reden van het tekort', 'Kan niet wachten');
    await submit();

    expect(writes(all).at(-1)?.body).toMatchObject({ begrotingsjaar: 2027 });
  });

  it('is not sent twice while it is busy', async () => {
    const waiting = held();
    const { all } = await withClaim(EXPECTED, ({ path }) =>
      path.endsWith('/grondslagen') ? reply(waiting.wait, 201, { id: 'feit' }) : undefined,
    );
    await promise();
    await submit();
    await submit();

    expect(submitButton().attributes('loading')).toBeDefined();
    waiting.release();
    await settle();
    expect(writes(all).filter((one) => one.path.endsWith('/grondslagen'))).toHaveLength(1);
  });

  it('is not read behind the panel, and is read after it closed', async () => {
    const { all } = await withClaim();
    const read = all.length;
    signal('second');
    await settle();
    expect(all).toHaveLength(read);

    await close();
    expect(all.length).toBeGreaterThan(read);
  });

  it('does not sign out while a form that was sent is kept', async () => {
    let ended = false;
    const { wrapper } = await withClaim(EXPECTED, ({ path }): Reply | undefined => {
      ended ||= path.endsWith('/grondslagen');
      return ended ? [401, { detail: 'Log opnieuw in.' }] : undefined;
    });
    await promise();
    await submit();
    expect(banner().attributes('supporting-text')).toContain('Log in in een ander tabblad');
    // Closing reads the year again, which finds the session ended.
    await close();

    expect(wrapper.find('nldd-title[heading-level="1"]').attributes('text')).toBe('Budget 2027');
    expect(wrapper.find('nldd-banner[variant="critical"]').attributes('text')).toContain('Je bent niet meer ingelogd.');
  });
});
