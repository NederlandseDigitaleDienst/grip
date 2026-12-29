import { flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ref } from 'vue';

import * as claims from './claimSheetHarness';
import { euros } from './format';
import { FIRST_REOPENING, FIRST_WAIT, LONGEST_WAIT, PATIENCE_AT_FIRST, SILENCE, useLiveRefresh } from './live';
import { breakOff, InventedStream, look, refuse, signal, streams } from './signalHarness';
import { announced, api, cleanUp, held, type Reply, screen, shown } from './yearHarness';

cleanUp();
beforeEach(() => {
  vi.useFakeTimers();
  // Every wait is the shortest one.
  vi.spyOn(Math, 'random').mockReturnValue(0);
});
afterEach(() => {
  look(true);
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const later = async (milliseconds: number) => {
  await vi.advanceTimersByTimeAsync(milliseconds);
  await flushPromises();
};

/** What is recorded, and what goes wrong. A test changes it, and then the server sends a signal. */
let amount = 0;
let failing = 0;
const TESS = { id: 'tess', naam: 'Tess Team', rollen: [] };

const YEARS: [string, string, (path: string) => unknown][] = [
  [
    'Budget',
    '?jaar=2027',
    (path) => {
      if (path.endsWith('/claims')) return [];
      if (!path.endsWith('/toekenningen')) return { budget: amount, redenen: [] };
      return [{ toekenning: 'T', incidenteel: false, einddatum: null, telt_mee: true }];
    },
  ],
  [
    'Planning',
    '?jaar=2027&deel=planning',
    () => ({
      gepland: amount,
      regels: [],
      activiteiten: [{ activiteit: 'a' }],
      functieregels_totaal: [],
      functieregels_afgeschermd: false,
    }),
  ],
  [
    'Prognose',
    '?jaar=2027&deel=prognose',
    (path) => {
      if (path.endsWith('/claims')) return [];
      const paid = { claims_met_periode: [], claims_zonder_periode: [{ claim: 'A' }], claims_op_ander_budget: [] };
      return { betaald_in_het_jaar: amount, ...paid };
    },
  ],
  [
    'Geschiedenis',
    '?jaar=2027&deel=geschiedenis',
    (path) => {
      if (path.endsWith('/claims') || path === '/organisaties') return [];
      if (path.endsWith('/planning')) return { regels: [] };
      const about = { id: 'a', volgnummer: 1, dag: '2027-03-01', handeling: 'vastlegging', onderdeel: 'claim' };
      return [{ ...about, claim: 'c', vastgelegd_door: 'p', namens: 'o', gegevens: { schatting: amount } }];
    },
  ],
];

const failed = { 401: [401, {}], 403: [403, {}], 503: [503, { detail: 'Grip is druk.' }] } as Record<number, Reply>;

/** A year that was read, with a stream that gave its first signal. */
async function open(address: string, answer: (path: string) => unknown): Promise<[VueWrapper, string[]]> {
  amount = 1_00;
  failing = 0;
  const asked = api((path): Reply => {
    if (path === '/personen/voorbeeld') return [200, [TESS]];
    return failed[failing] ?? [200, answer(path)];
  });
  return [await screen(address), asked];
}

/** Where a refusal says something else than that there is no role. */
const REFUSED: Record<string, string> = { Geschiedenis: 'De geschiedenis is voor jou niet te zien.' };

const [BUDGET] = YEARS as [(typeof YEARS)[0]];
const openBudget = () => open(BUDGET[1], BUDGET[2]);

describe.each(YEARS)('the %s of a year', (title, address, answer) => {
  it('is read again after a signal, and stays on the screen until then', async () => {
    const [wrapper, asked] = await open(address, answer);
    const once = asked.length;
    expect(shown(wrapper)).toEqual([euros(1_00)]);

    amount = 2_00;
    signal('second');
    await wrapper.vm.$nextTick();
    expect(shown(wrapper)).toEqual([euros(1_00)]);
    await flushPromises();
    expect(shown(wrapper)).toEqual([euros(2_00)]);
    expect(asked).toHaveLength(2 * once);
    expect(announced(wrapper)).toBe(`${title} 2027 is bijgewerkt`);
  });

  it('is not read again for the first signal, or for the same one', async () => {
    const [wrapper, asked] = await open(address, answer);
    const once = asked.length;
    signal('first');
    await later(LONGEST_WAIT);

    expect(asked).toHaveLength(once);
    expect(announced(wrapper)).toBe(`${title} 2027 is opgehaald`);
  });

  it('does not move when nothing changed in it', async () => {
    const [wrapper] = await open(address, answer);
    const before = wrapper.html();
    signal('second');
    await flushPromises();

    expect(wrapper.html()).toBe(before);
  });

  it('stays when it cannot be read, and is read later', async () => {
    const [wrapper] = await open(address, answer);
    amount = 2_00;
    failing = 503;
    signal('second');
    await flushPromises();
    expect(shown(wrapper)).toEqual([euros(1_00)]);
    expect(wrapper.find('nldd-banner').exists()).toBe(false);

    failing = 0;
    await later(FIRST_WAIT);
    expect(shown(wrapper)).toEqual([euros(2_00)]);
  });

  it('comes back by itself after it could not be read at first', async () => {
    const [wrapper] = await open(address, answer);
    failing = 503;
    await wrapper.find('nldd-menu-item[text="2028"]').trigger('select');
    await flushPromises();
    expect(wrapper.find('nldd-banner').attributes('text')).toBe('Grip is druk.');

    failing = 0;
    signal('second');
    await flushPromises();
    expect(wrapper.find('nldd-banner').exists()).toBe(false);
    expect(shown(wrapper)).toEqual([euros(1_00)]);
  });

  it('waits for the first signal, so nothing can be recorded in between', async () => {
    InventedStream.silent = true;
    const asked = api((path): Reply => [200, answer(path)]);
    await screen(address);
    expect(asked).toEqual([]);
    signal('first');
    await flushPromises();
    const once = asked.length;
    expect(once).toBeGreaterThan(0);
    await later(PATIENCE_AT_FIRST);
    signal('first');
    await flushPromises();
    expect(asked).toHaveLength(once);
  });

  it('goes away when this person may no longer see it', async () => {
    const [wrapper] = await open(address, answer);
    failing = 403;
    signal('second');
    await flushPromises();

    expect(shown(wrapper)).toEqual([]);
    expect(wrapper.find('nldd-list').exists()).toBe(false);
    expect(announced(wrapper)).toBe(REFUSED[title] ?? 'Je hebt nog geen rol. Vraag de beheerder om een rol.');
  });

  it('makes place for signing in when the session ended, and closes the stream', async () => {
    const [wrapper] = await open(address, answer);
    failing = 401;
    signal('second');
    await flushPromises();

    expect(shown(wrapper)).toEqual([]);
    expect(wrapper.find('nldd-title[heading-level="1"]').attributes('text')).toBe('Inloggen');
    expect(streams()).toEqual([]);
  });
});

describe('the stream', () => {
  it('is asked for once', async () => {
    await openBudget();

    expect(InventedStream.all.map((stream) => stream.url)).toEqual(['/api/v1/gebeurtenissen']);
  });

  it('leads to one more reading when signals come while the screen is read', async () => {
    let busy = held();
    const asked = api(async (path): Promise<Reply> => {
      if (path === '/begrotingen/2027') await busy.answer;
      return [200, BUDGET[2](path)];
    });
    busy.release();
    await screen(BUDGET[1]);
    busy = held();
    signal('second');
    await flushPromises();
    signal('third');
    signal('fourth');
    await flushPromises();
    busy.release();
    await flushPromises();

    expect(asked.filter((path) => path === '/begrotingen/2027')).toHaveLength(3);
  });

  it('waits longer each time that reading fails, up to a limit', async () => {
    const [, asked] = await openBudget();
    failing = 503;
    asked.length = 0;
    signal('second');
    await flushPromises();
    expect(asked).toHaveLength(1);
    // The same signal comes along regularly, and is no reason to try again.
    signal('second');
    await flushPromises();
    expect(asked).toHaveLength(1);
    for (let [wait, times] = [FIRST_WAIT, 1]; times < 10; wait = Math.min(2 * wait, LONGEST_WAIT), times += 1) {
      await later(wait - 1);
      expect(asked).toHaveLength(times);
      await later(1);
      expect(asked).toHaveLength(times + 1);
    }
  });

  it('gives a signal again after it broke off, and only another one is a reason to read', async () => {
    const [, asked] = await openBudget();
    asked.length = 0;
    breakOff();
    expect(streams()).toEqual([]);
    await later(FIRST_REOPENING);
    expect(streams().map((stream) => stream.url)).toEqual(['/api/v1/gebeurtenissen?stand=first']);
    expect(asked).toEqual([]);

    signal('of a server that started again');
    await flushPromises();
    expect(asked).toHaveLength(3);
  });

  it('is opened again after it was refused, later each time', async () => {
    const [, asked] = await openBudget();
    // As when the server does not answer yet.
    InventedStream.silent = true;
    refuse();
    expect(streams()).toEqual([]);
    await later(FIRST_REOPENING);
    expect(streams()).toHaveLength(1);
    refuse();
    await later(FIRST_REOPENING);
    expect(streams()).toEqual([]);
    await later(FIRST_REOPENING);
    expect(streams()).toHaveLength(1);

    asked.length = 0;
    signal('second');
    await flushPromises();
    expect(asked).toHaveLength(3);
    // It worked, so the next time it does not wait long.
    breakOff();
    await later(FIRST_REOPENING);
    expect(streams()).toHaveLength(1);
  });

  it('is opened again when nothing comes any more, also without an error', async () => {
    const [wrapper, asked] = await openBudget();
    asked.length = 0;
    const [dead] = streams();
    // The server repeats itself, so there is nothing wrong.
    for (let times = 0; times < 5; times += 1) {
      await later(SILENCE - 1);
      signal('first');
    }
    expect(streams()).toEqual([dead]);

    await later(SILENCE);
    expect(dead?.readyState).toBe(InventedStream.CLOSED);
    expect(streams().map((stream) => stream.url)).toEqual(['/api/v1/gebeurtenissen?stand=first']);
    expect(asked).toEqual([]);
    amount = 2_00;
    signal('second');
    await flushPromises();
    expect(shown(wrapper)).toEqual([euros(2_00)]);
  });

  it.each([
    [401, 'Inloggen'],
    [403, 'Budget 2027'],
  ])('makes the amounts go away when it is refused with %i', async (status, title) => {
    const [wrapper] = await openBudget();
    failing = status;
    refuse();
    await flushPromises();

    expect(shown(wrapper)).toEqual([]);
    expect(wrapper.find('nldd-title[heading-level="1"]').attributes('text')).toBe(title);
  });

  it('makes the screen read once when it is refused, also when that fails', async () => {
    const [wrapper, asked] = await openBudget();
    asked.length = 0;
    refuse();
    await later(FIRST_REOPENING - 1);
    expect(asked).toHaveLength(3);

    asked.length = 0;
    failing = 503;
    await later(1);
    refuse();
    await later(FIRST_REOPENING);
    expect(asked).toHaveLength(1);
    await later(LONGEST_WAIT);
    expect(asked).toHaveLength(1);
    expect(shown(wrapper)).toEqual([euros(1_00)]);
  });

  it('makes the screen read again when it came too late', async () => {
    InventedStream.silent = true;
    const asked = api((path): Reply => [200, BUDGET[2](path)]);
    await screen(BUDGET[1]);
    await later(PATIENCE_AT_FIRST);
    expect(asked).toHaveLength(3);
    signal('first');
    await flushPromises();

    expect(asked).toHaveLength(6);
  });

  it('makes the screen read when it opens after all, when it was refused at first', async () => {
    InventedStream.silent = true;
    const asked = api((path): Reply => [200, BUDGET[2](path)]);
    await screen(BUDGET[1]);
    refuse();
    await flushPromises();
    expect(asked).toHaveLength(3);
    await later(FIRST_REOPENING);
    signal('first');
    await flushPromises();

    expect(asked).toHaveLength(6);
  });

  it('is only open while the screen is looked at', async () => {
    const [wrapper, asked] = await openBudget();
    asked.length = 0;
    look(false);
    expect(streams()).toEqual([]);
    await later(LONGEST_WAIT);
    look(true);
    // Someone looks at it now, so it does not wait for its turn.
    expect(streams().map((stream) => stream.url)).toEqual(['/api/v1/gebeurtenissen']);
    await flushPromises();
    expect(asked).toEqual([]);

    look(false);
    amount = 2_00;
    look(true);
    signal('second');
    await flushPromises();
    expect(shown(wrapper)).toEqual([euros(2_00)]);
  });

  it('makes a screen that was opened in the background read when it is looked at', async () => {
    look(false);
    const asked = api((path): Reply => [200, BUDGET[2](path)]);
    await screen(BUDGET[1]);
    expect(asked).toHaveLength(3);
    look(true);
    await flushPromises();

    expect(asked).toHaveLength(6);
  });

  it('makes a screen read what could not be read before it was left', async () => {
    const [wrapper, asked] = await openBudget();
    amount = 2_00;
    failing = 503;
    signal('second');
    await flushPromises();
    look(false);
    asked.length = 0;
    failing = 0;
    await later(LONGEST_WAIT);
    expect(asked).toEqual([]);
    look(true);
    await flushPromises();

    expect(shown(wrapper)).toEqual([euros(2_00)]);
  });

  it('is not asked for anything after the screen closed while it was read', async () => {
    let busy = held();
    busy.release();
    const asked = api(async (path): Promise<Reply> => {
      await busy.answer;
      return path.endsWith('/claims') ? [503, {}] : [200, BUDGET[2](path)];
    });
    const wrapper = await screen(BUDGET[1]);
    asked.length = 0;
    busy = held();
    signal('second');
    await flushPromises();
    signal('third');
    wrapper.unmount();
    busy.release();
    await later(LONGEST_WAIT);

    expect(asked).toHaveLength(1);
  });

  it('holds up no other screen when this one closes before the first signal', async () => {
    InventedStream.silent = true;
    const asked = api((path): Reply => [200, BUDGET[2](path)]);
    (await screen(BUDGET[1])).unmount();
    expect(asked).toEqual([]);
    InventedStream.silent = false;
    await screen(BUDGET[1]);

    expect(asked).toHaveLength(3);
  });

  it('closes with the screen', async () => {
    const [wrapper, asked] = await openBudget();
    asked.length = 0;
    failing = 503;
    signal('second');
    await flushPromises();
    wrapper.unmount();
    await later(LONGEST_WAIT);
    look(true);

    expect(streams()).toEqual([]);
    expect(asked).toHaveLength(1);
  });
});

it('asks for nothing while something is paused, and catches up after it', async () => {
  const paused = ref(true);
  const read = vi.fn(() => Promise.resolve(true));
  mount({
    setup: () => {
      void useLiveRefresh(read, () => paused.value);
      return () => null;
    },
  });
  await flushPromises();
  signal('second');
  await later(LONGEST_WAIT);
  expect(read).not.toHaveBeenCalled();

  paused.value = false;
  await flushPromises();
  expect(read).toHaveBeenCalledTimes(1);
});

describe('a claim that is being filled in', () => {
  beforeEach(() => {
    history.replaceState(null, '', '?jaar=2027');
  });

  const overviews = (all: claims.Sent[]) => all.filter((sent) => sent.path === '/begrotingen/2027');
  const typed = () => claims.field('Schatting').find('nldd-text-field').attributes('value');

  it('stays as it is when something is recorded, also when the session ended', async () => {
    let ended = false;
    const all = claims.api(() => (ended ? [401, {}] : undefined));
    await claims.openPanel();
    await claims.fill();
    // The form asks for a preview of its own.
    await claims.settle();
    ended = true;
    signal('second');
    await claims.settle();

    expect(overviews(all)).toHaveLength(1);
    expect(claims.isOpen()).toBe(true);
    expect(typed()).toBe('1.250,50');
    expect(claims.field('Aanvrager').find('select').element.value).toBe('bo');
  });

  it('stays when the panel opens while the screen is read again', async () => {
    let busy = held();
    let ended = false;
    busy.release();
    const all = claims.api(async ({ path }) => {
      if (path === '/begrotingen/2027') await busy.answer;
      return ended ? [401, {}] : undefined;
    });
    const wrapper = await claims.screen();
    busy = held();
    signal('second');
    await claims.settle();
    expect(overviews(all)).toHaveLength(2);
    await claims.press(wrapper, 'Opdracht of uitgave vastleggen');
    ended = true;
    busy.release();
    await claims.settle();

    expect(claims.isOpen()).toBe(true);
    expect(claims.field('Schatting').exists()).toBe(true);
  });

  it('is followed by reading again when the panel closes', async () => {
    const all = claims.api();
    await claims.openPanel();
    signal('second');
    await claims.settle();
    expect(overviews(all)).toHaveLength(1);
    await claims.close();

    expect(overviews(all)).toHaveLength(2);
  });

  it('stays when it was sent and is not finished, also when the session ended', async () => {
    let ended = false;
    claims.api(({ path }) => {
      if (path === '/claims') return [503, { detail: 'Misschien vastgelegd.' }];
      return ended ? [401, {}] : undefined;
    });
    const wrapper = await claims.openPanel();
    await claims.fill();
    await claims.submit();
    await claims.close();
    ended = true;
    signal('second');
    await claims.settle();
    expect(wrapper.find('nldd-banner[variant="critical"]').attributes('text')).toContain('Je bent niet meer ingelogd');
    await claims.press(wrapper, 'Ga verder met de opdracht of uitgave');

    expect(typed()).toBe('1.250,50');
  });
});
