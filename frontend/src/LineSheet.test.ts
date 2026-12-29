import type { VueWrapper } from '@vue/test-utils';
import { describe, expect, it } from 'vitest';

import {
  api,
  type Answering,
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
import { signal } from './signalHarness';

prepare();

const line = (id: string, huidig: number) => ({
  begrotingsregel: id,
  omschrijving: `Regel ${id}`,
  activiteit: 'a',
  functie: false,
  reden: null,
  huidig,
});

const planning = (regels: unknown[]) => ({
  regels,
  activiteiten: [],
  functieregels_totaal: [],
  functieregels_afgeschermd: false,
});

/** A line that is in 2027 and 2028. A change once named 2029 too, where it is not any more. */
const HISTORY = [
  { id: '1', begrotingsregel: 'hosting', gegevens: { jaren: [{ jaar: 2027 }, { jaar: 2028 }] } },
  { id: '2', begrotingsregel: 'hosting', gegevens: { jaren: [{ jaar: 2029 }] } },
  { id: '3', begrotingsregel: 'other', gegevens: { jaren: [{ jaar: 2031 }] } },
  { id: '4', claim: 'c', gegevens: {} },
];

const YEARS: Record<string, unknown> = {
  '2027': planning([line('hosting', 1_250_50), line('other', 1)]),
  '2028': planning([line('hosting', 0)]),
  '2029': planning([line('other', 1)]),
};

/** The API with this planning. A test answers what else it cares about. */
function planned(answering: Answering = () => undefined) {
  return api(async (sent) => {
    const answer = await answering(sent);
    if (answer) return answer;
    const year = /^\/begrotingen\/(\d+)\/planning$/.exec(sent.path)?.[1];
    if (year) return [200, YEARS[year] ?? planning([])];
    if (sent.path === '/begrotingen/2027/geschiedenis') return [200, HISTORY];
    return undefined;
  });
}

async function open(): Promise<VueWrapper> {
  history.replaceState(null, '', '?jaar=2027&deel=planning');
  return screen();
}

function sheet() {
  const found = page().find('nldd-sheet');
  if (!found.exists()) throw new Error('No panel');
  return found;
}
const isOpen = () => sheet().attributes('open') !== undefined;
const banner = () => sheet().find('nldd-banner[variant="critical"]');
async function close(): Promise<void> {
  sheet().element.dispatchEvent(new CustomEvent('close'));
  await settle();
}

async function chooseLine(id: string): Promise<void> {
  await field('Begrotingsregel').find('select').setValue(id);
  await settle();
}

async function withLine(answering?: Answering) {
  const all = planned(answering);
  const wrapper = await open();
  await press(wrapper, 'Regel wijzigen');
  await chooseLine('hosting');
  return { all, wrapper };
}

const labels = () => page().findAll('nldd-form-field').map((one) => one.attributes('label'));
const amount = (year: number) => field(`Bedrag in ${String(year)}`).find('nldd-text-field').attributes('value');

async function fillChange(): Promise<void> {
  await type('Bedrag in 2027', '1.000');
  await type('Reden van de wijziging', ' Goedkoper uitgevallen ');
  await type('Bron', 'Verslag');
}

describe('changing a budget line', () => {
  it('is not there for who may not record', async () => {
    planned(({ path }) => (path === '/personen' ? [403, {}] : undefined));
    const wrapper = await open();

    expect(wrapper.find('nldd-button[text="Regel wijzigen"]').exists()).toBe(false);
    expect(page().find('nldd-sheet').exists()).toBe(false);
  });

  it('is not offered for a year without lines', async () => {
    planned(({ path }) => (path.endsWith('/planning') ? [200, planning([])] : undefined));

    expect((await open()).find('nldd-button[text="Regel wijzigen"]').exists()).toBe(false);
  });

  it('starts with the amount of every year that the line is in', async () => {
    const { all } = await withLine();

    expect(labels()).toEqual(['Begrotingsregel', 'Bedrag in 2027', 'Bedrag in 2028', 'Reden van de wijziging', 'Bron']);
    expect(amount(2027)).toBe('1.250,50');
    expect(amount(2028)).toBe('0');
    expect(all.filter((sent) => sent.path === '/begrotingen/2029/planning')).toHaveLength(1);
  });

  it('records a change with its reason, naming every year', async () => {
    const { all, wrapper } = await withLine();
    await fillChange();
    const read = all.length;
    await submit();

    const sent = writes(all);
    expect(sent.map((one) => one.path)).toEqual(['/teksten', '/teksten', '/begrotingsregels/hosting/wijzigingen']);
    expect(sent[0]?.body).toEqual({ soort: 'reden', inhoud: 'Goedkoper uitgevallen' });
    expect(sent[1]?.body).toEqual({ soort: 'bron', inhoud: 'Verslag' });
    expect(sent[2]?.body).toEqual({
      reden: sent[0]?.key,
      bron: sent[1]?.key,
      jaren: [
        { jaar: 2027, bedrag: 1_000_00 },
        { jaar: 2028, bedrag: 0 },
      ],
    });
    expect(new Set(sent.map((one) => one.key)).size).toBe(3);
    expect(isOpen()).toBe(false);
    expect(all.slice(read).map((one) => one.path)).toContain('/begrotingen/2027/planning');
    expect(wrapper.find('nldd-banner[variant="success"]').attributes('text')).toBe('De wijziging is vastgelegd');
    expect(wrapper.find('nldd-visually-hidden[role="status"]').text()).toContain('De wijziging is vastgelegd.');
  });

  it('asks for a line, a reason, a source and amounts that are amounts', async () => {
    const all = planned();
    const wrapper = await open();
    await press(wrapper, 'Regel wijzigen');
    await submit();
    expect(page().find('#fout-line').text()).toBe('Kies een begrotingsregel.');
    expect(page().find('#fout-reason').text()).toBe('Vul de reden in.');

    await chooseLine('hosting');
    await type('Bedrag in 2028', 'veel');
    await submit();

    expect(writes(all)).toEqual([]);
    expect(page().findAll('[invalid]').map((found) => found.attributes('data-field'))).toEqual([
      'amount-2028',
      'reason',
      'source',
    ]);
  });

  it('can be asked again when the amounts did not come', async () => {
    let failures = 0;
    const all = planned(({ path }): Reply | undefined =>
      path.endsWith('/geschiedenis') && failures-- > 0 ? [503, { detail: 'Grip is druk.' }] : undefined,
    );
    const wrapper = await open();
    // The tab of the history asked for it when the screen opened.
    failures = 1;
    await press(wrapper, 'Regel wijzigen');
    await chooseLine('hosting');
    expect(banner().attributes('text')).toBe('Grip is druk.');
    await submit();
    expect(page().find('#fout-line').text()).toBe('De bedragen zijn niet opgehaald.');
    expect(writes(all)).toEqual([]);

    await press(page(), 'Probeer opnieuw');
    expect(amount(2027)).toBe('1.250,50');
  });

  it('does not show the amounts of a line that another one was chosen after', async () => {
    const waiting = held();
    let first = false;
    planned(({ path }) => {
      if (!path.endsWith('/geschiedenis') || !first) return undefined;
      first = false;
      return reply(waiting.wait, 200, HISTORY);
    });
    const wrapper = await open();
    first = true;
    await press(wrapper, 'Regel wijzigen');
    await chooseLine('hosting');
    await chooseLine('other');
    waiting.release();
    await settle();

    expect(labels()).toContain('Bedrag in 2027');
    expect(labels()).not.toContain('Bedrag in 2028');
    expect(amount(2027)).toBe('0,01');
  });

  it('sends the same again after an unknown outcome, also after the panel was closed', async () => {
    let answers = 0;
    const { all, wrapper } = await withLine(({ path }): Reply | undefined =>
      path.endsWith('/wijzigingen') && answers++ === 0 ? [503, { detail: 'Grip is druk.' }] : undefined,
    );
    await fillChange();
    await submit();
    expect(banner().attributes('text')).toBe('Grip is druk.');
    expect(locked('Bedrag in 2027')).toBe(true);
    await close();
    expect(wrapper.find('nldd-banner[variant="warning"]').attributes('text')).toBe(
      'Het is niet zeker of de wijziging is vastgelegd.',
    );

    await press(wrapper, 'Ga verder met de wijziging');
    await submit();

    const sent = writes(all);
    expect(kinds(sent)).toEqual(['teksten', 'teksten', 'wijzigingen', 'wijzigingen']);
    expect(sent[3]?.key).toBe(sent[2]?.key);
    expect(sent[3]?.body).toEqual(sent[2]?.body);
    expect(isOpen()).toBe(false);
  });

  it('can be given up after a refusal, and then starts empty', async () => {
    const { wrapper } = await withLine(({ path }) =>
      path.endsWith('/wijzigingen') ? [409, { detail: 'Dit is al ingetrokken.' }] : undefined,
    );
    await fillChange();
    await submit();
    await press(page(), 'Begin opnieuw');

    expect(labels()).toEqual(['Begrotingsregel', 'Reden van de wijziging', 'Bron']);
    expect(wrapper.find('nldd-banner[variant="warning"]').exists()).toBe(false);
  });

  it('has the lines again when it is started again after the planning could not be read', async () => {
    let broken = false;
    const { wrapper } = await withLine(({ path }): Reply | undefined => {
      if (path.endsWith('/wijzigingen')) return [409, { detail: 'Dit is al ingetrokken.' }];
      return broken && path.endsWith('/planning') ? [503, { detail: 'Grip is druk.' }] : undefined;
    });
    await fillChange();
    await submit();
    broken = true;
    await close();
    await press(wrapper, 'Ga verder met de wijziging');
    broken = false;
    await press(page(), 'Begin opnieuw');

    expect(field('Begrotingsregel').findAll('option').map((one) => one.text())).toEqual([
      'Kies een begrotingsregel',
      'Regel hosting',
      'Regel other',
    ]);
  });

  it('keeps what is typed when a read from before the panel finds the session ended', async () => {
    const waiting = held();
    let ending = false;
    planned(({ path }) => (ending && path.endsWith('/planning') ? reply(waiting.wait, 401, {}) : undefined));
    const wrapper = await open();
    ending = true;
    signal('second');
    await settle();
    await press(wrapper, 'Regel wijzigen');
    await type('Reden van de wijziging', 'Goedkoper');
    waiting.release();
    await settle();

    expect(wrapper.find('nldd-title[heading-level="1"]').attributes('text')).toBe('Planning 2027');
    expect(isOpen()).toBe(true);
  });

  it('is not read behind the panel, and is read after it closed', async () => {
    const { all } = await withLine();
    const read = all.length;
    signal('second');
    await settle();
    expect(all).toHaveLength(read);

    await close();
    expect(all.length).toBeGreaterThan(read);
  });

  it('does not sign out while a change that was sent is kept', async () => {
    let ended = false;
    const { wrapper } = await withLine(({ path }): Reply | undefined => {
      ended ||= path.endsWith('/wijzigingen');
      return ended ? [401, { detail: 'Log opnieuw in.' }] : undefined;
    });
    await fillChange();
    await submit();
    // Closing reads the planning again, which finds the session ended.
    await close();

    expect(wrapper.find('nldd-title[heading-level="1"]').attributes('text')).toBe('Planning 2027');
    expect(wrapper.find('nldd-banner[variant="critical"]').attributes('text')).toContain('Je bent niet meer ingelogd.');
  });
});
