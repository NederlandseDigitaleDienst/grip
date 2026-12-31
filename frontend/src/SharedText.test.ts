import 'fake-indexeddb/auto';

import { flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';

import { DraftServer, InventedSocket, someoneElse } from './draftServer';
import { SILENCE } from './live';
import { forgetLocalCopies, localCopy } from './localCopies';
import SharedText from './SharedText.vue';
import { CONFIRMING, LONGEST_TEXT, PATIENCE } from './sharedText';
import type { Change } from './typedText';

/** What the editor of the design system does with changes from outside, without drawing anything. */
class InventedEditor extends HTMLElement {
  value = '';
  applied: Change[][] = [];

  applyChanges(changes: Change[]): void {
    this.applied.push(changes);
    for (const { from, to, insert } of changes.toReversed()) {
      this.value = this.value.slice(0, from) + insert + this.value.slice(to);
    }
  }
}
customElements.define('nldd-rich-text-editor', InventedEditor);

let server: DraftServer;
let draft = '';
const open: VueWrapper[] = [];

beforeEach(() => {
  server = new DraftServer();
  InventedSocket.server = server;
  vi.stubGlobal('WebSocket', InventedSocket);
  vi.spyOn(Math, 'random').mockReturnValue(0);
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'Date'] });
  draft = crypto.randomUUID();
});
afterEach(() => {
  while (open.length) open.pop()?.unmount();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

/** The database of the browser works in turns of its own. */
async function settle(): Promise<void> {
  for (let turn = 0; turn < 20; turn += 1) {
    await new Promise<void>((resolve) => setImmediate(resolve));
    await flushPromises();
  }
}
async function later(milliseconds: number): Promise<void> {
  await vi.advanceTimersByTimeAsync(milliseconds);
  await settle();
}

const [TESS, BO] = ['11111111-1111-4111-8111-111111111111', '22222222-2222-4222-8222-222222222222'] as const;
async function show(person: string = TESS): Promise<VueWrapper> {
  const wrapper = mount(SharedText, { props: { draft, person } });
  open.push(wrapper);
  await settle();
  return wrapper;
}
const editor = (wrapper: VueWrapper) => wrapper.find<InventedEditor>('[name=toelichting]').element;
const notice = (wrapper: VueWrapper) => wrapper.find('nldd-banner').attributes('text');
const spoken = (wrapper: VueWrapper) => wrapper.find('[role=status]').text();
const locked = (wrapper: VueWrapper) => wrapper.find('nldd-rich-text-editor').attributes('readonly') !== undefined;
const settled = (wrapper: VueWrapper) => (wrapper.vm as unknown as { settled: () => Promise<boolean> }).settled();
async function type(wrapper: VueWrapper, value: string): Promise<void> {
  editor(wrapper).value = value;
  editor(wrapper).dispatchEvent(new CustomEvent('input', { detail: { value }, bubbles: true }));
  await settle();
}
const copies = async () => (await indexedDB.databases()).map(({ name }) => name);
const NOT_FETCHED = 'De toelichting is nu niet op te halen. Grip blijft het proberen.';
const NO_CONNECTION = 'Geen verbinding. Wat je typt, blijft bewaard en komt later mee.';

test('what is typed is stored, and what others type appears where they typed it', async () => {
  server.type(0, 'Een cursus');
  const wrapper = await show();
  expect(server.sockets[0]?.url).toBe(`ws://localhost:3000/api/v1/concepten/${draft}/document?persoon=${TESS}`);
  expect(editor(wrapper).value).toBe('Een cursus');
  expect(locked(wrapper)).toBe(false);
  await type(wrapper, 'Een cursus 🧭');
  expect(server.text).toBe('Een cursus 🧭');
  editor(wrapper).applied = [];
  server.type(4, 'dure opleiding', 6);
  await settle();
  expect(editor(wrapper).value).toBe('Een dure opleiding 🧭');
  expect(editor(wrapper).applied.flat()).toHaveLength(2);
  expect(wrapper.find('nldd-banner').exists()).toBe(false);
});

test('nobody types before the text is there', async () => {
  server.silent = true;
  const wrapper = await show();
  expect(locked(wrapper)).toBe(true);
  expect(wrapper.find('nldd-banner').exists()).toBe(false);
  // The server says nothing, so it is tried again.
  await later(1_000);
  expect(notice(wrapper)).toBe('De toelichting wordt opgehaald.');
  await later(PATIENCE);
  expect(notice(wrapper)).toBe(NOT_FETCHED);
  expect(locked(wrapper)).toBe(true);
  expect(await settled(wrapper)).toBe(false);
  server.type(0, 'Een cursus');
  server.silent = false;
  await later(30_000);
  expect(editor(wrapper).value).toBe('Een cursus');
  expect(locked(wrapper)).toBe(false);
  expect(wrapper.find('nldd-banner').exists()).toBe(false);
});

test('the place where a message is said is there before the message', async () => {
  const wrapper = await show();
  expect(spoken(wrapper)).toBe('');
  server.unreachable = true;
  server.end(1006);
  await settle();
  expect(spoken(wrapper)).toBe(NO_CONNECTION);
});

test('what is typed without a connection comes along later', async () => {
  const wrapper = await show();
  await type(wrapper, 'Een');
  server.unreachable = true;
  server.end(1006);
  await settle();
  expect(notice(wrapper)).toBe(NO_CONNECTION);
  expect(await settled(wrapper)).toBe(false);
  await type(wrapper, 'Een cursus');
  server.type(0, 'Bo: ');
  await later(3_000);
  expect(server.text).toBe('Bo: Een');
  server.unreachable = false;
  await later(30_000);
  expect(server.text).toBe('Bo: Een cursus');
  expect(editor(wrapper).value).toBe('Bo: Een cursus');
  expect(wrapper.find('nldd-banner').exists()).toBe(false);
  expect(await settled(wrapper)).toBe(true);
});

test('what was typed without a connection survives closing the page', async () => {
  const wrapper = await show();
  server.unreachable = true;
  server.end(1006);
  await type(wrapper, 'Nog niet verstuurd');
  open.pop()?.unmount();
  await settle();
  expect(server.text).toBe('');
  server.unreachable = false;
  const again = await show();
  expect(editor(again).value).toBe('Nog niet verstuurd');
  expect(server.text).toBe('Nog niet verstuurd');
});

test('waits longer each time, and not when the browser says that there is a connection', async () => {
  await show();
  server.unreachable = true;
  server.end(4503);
  await later(1_000);
  expect(server.sockets).toHaveLength(2);
  await later(1_900);
  expect(server.sockets).toHaveLength(2);
  await later(100);
  expect(server.sockets).toHaveLength(3);
  server.unreachable = false;
  window.dispatchEvent(new Event('online'));
  await settle();
  expect(server.open).toHaveLength(1);
});

test('a connection that says nothing is dead', async () => {
  const wrapper = await show();
  await later(SILENCE - 1);
  expect(server.sockets).toHaveLength(1);
  await later(1);
  expect(notice(wrapper)).toBe(NO_CONNECTION);
  await later(1_000);
  expect(server.sockets).toHaveLength(2);
  expect(wrapper.find('nldd-banner').exists()).toBe(false);
});

test('the server asks now and then what it misses, and gets an answer', async () => {
  const wrapper = await show();
  await later(SILENCE - 1);
  const [socket] = server.open;
  if (socket) server.ask(socket);
  await later(SILENCE - 1);
  expect(server.sockets).toHaveLength(1);
  expect(await settled(wrapper)).toBe(true);
});

test.each([
  [4409, 'fixed'],
  [4404, 'gone'],
])('after %i nothing is left in the browser when everything was stored', async (code, event) => {
  const wrapper = await show();
  await type(wrapper, 'Een cursus');
  await later(CONFIRMING);
  expect(await copies()).toContain(localCopy(TESS, draft));
  server.end(code);
  await settle();
  expect(wrapper.emitted()[event]).toEqual([[false]]);
  expect(wrapper.find('nldd-banner').exists()).toBe(false);
  expect(await copies()).not.toContain(localCopy(TESS, draft));
  expect(locked(wrapper)).toBe(true);
  expect(editor(wrapper).value).toBe('Een cursus');
  await later(60_000);
  expect(server.sockets).toHaveLength(1);
});

test.each([
  [
    4409,
    'fixed',
    'Deze toelichting ligt vast. Wat je het laatst typte, is misschien niet meegekomen. Kopieer wat je nog nodig hebt.',
    true,
  ],
  [4404, 'gone', 'Dit concept is weggegooid. Kopieer wat je nog nodig hebt.', false],
])('words that were not sent stay readable after %i', async (code, event, words, keeps) => {
  const wrapper = await show();
  server.unreachable = true;
  server.end(1006);
  await type(wrapper, 'Te laat');
  server.begin = (socket) => {
    socket.end(code);
  };
  await later(1_000);
  expect(wrapper.emitted()[event]).toEqual([[true]]);
  expect(notice(wrapper)).toBe(words);
  expect(editor(wrapper).value).toBe('Te laat');
  expect(locked(wrapper)).toBe(true);
  // The request can still be refused, and then people type on.
  expect((await copies()).includes(localCopy(TESS, draft))).toBe(keeps);
});

test.each([
  ['nothing', false],
  ['something', true],
])('who comes back to a fixed text hears whether %s is missing', async (what, missing) => {
  // This page stays open, so the copy stays too.
  const wrapper = await show();
  if (what === 'something') {
    server.unreachable = true;
    server.end(1006);
  }
  await type(wrapper, 'Een cursus');
  server.fix();
  const again = await show();
  expect(again.emitted().fixed).toEqual([[missing]]);
  expect(locked(again)).toBe(true);
  expect(editor(again).value).toBe('Een cursus');
});

test('words that were on their way when the text was fixed can be missing', async () => {
  const wrapper = await show();
  await type(wrapper, 'Een cursus');
  server.end(4409);
  await settle();
  expect(wrapper.emitted().fixed).toEqual([[true]]);
});

test.each([
  [4409, true],
  [4400, false],
  [4401, false],
  [4403, false],
  [4404, false],
  [4413, false],
  [4503, false],
  [1006, false],
])('whoever waits until everything is stored gets an answer after %i', async (code, answer) => {
  const wrapper = await show();
  server.silent = true;
  const take = vi.spyOn(server, 'take').mockReturnValue();
  const waiting = settled(wrapper);
  server.end(code);
  expect(await waiting).toBe(answer);
  // Also who asks after that.
  expect(await settled(wrapper)).toBe(answer);
  take.mockRestore();
});

test('a question without an answer is a lost connection', async () => {
  const wrapper = await show();
  const take = vi.spyOn(server, 'take').mockReturnValue();
  const waiting = settled(wrapper);
  await later(PATIENCE - 1);
  expect(wrapper.find('nldd-banner').exists()).toBe(false);
  await later(1);
  expect(await waiting).toBe(false);
  expect(notice(wrapper)).toBe(NO_CONNECTION);
  take.mockRestore();
  await later(1_000);
  expect(await settled(wrapper)).toBe(true);
});

test('what is typed on a dead connection says so within seconds', async () => {
  const wrapper = await show();
  vi.spyOn(server, 'take').mockReturnValue();
  await type(wrapper, 'Een cursus');
  await later(CONFIRMING + PATIENCE);
  expect(notice(wrapper)).toBe(NO_CONNECTION);
});

test('closing keeps a copy only of what was not stored', async () => {
  const wrapper = await show();
  await type(wrapper, 'Een cursus');
  await later(CONFIRMING);
  open.pop()?.unmount();
  await settle();
  expect(await copies()).not.toContain(localCopy(TESS, draft));
  await show();
  server.unreachable = true;
  server.end(1006);
  await type(open.at(-1) ?? wrapper, 'Een cursus in maart');
  open.pop()?.unmount();
  await settle();
  expect(await copies()).toContain(localCopy(TESS, draft));
});

test('what one person typed is never of another', async () => {
  const wrapper = await show(TESS);
  server.unreachable = true;
  server.end(1006);
  await type(wrapper, 'Van Tess');
  open.pop()?.unmount();
  await settle();
  server.unreachable = false;
  const other = await show(BO);
  expect(editor(other).value).toBe('');
  expect(server.text).toBe('');
  open.pop()?.unmount();
  await settle();
  expect(await copies()).toContain(localCopy(TESS, draft));
  // Bo signs in, and then Tess again.
  await forgetLocalCopies(TESS);
  await settle();
  expect(await copies()).toContain(localCopy(TESS, draft));
  await forgetLocalCopies(BO);
  await settle();
  expect(await copies()).not.toContain(localCopy(TESS, draft));
});

/** Two people change the same text without a connection. Once for each order in which Yjs puts them. */
async function apart(before: string, tess: string, ...bo: string[]): Promise<Set<string>> {
  const results = new Set<string>();
  for (let turn = 0; turn < 12; turn += 1) {
    server = new DraftServer();
    InventedSocket.server = server;
    draft = crypto.randomUUID();
    server.type(0, before);
    const [first, second] = [await show(TESS), await show(BO)];
    server.unreachable = true;
    server.end(1006);
    await type(first, tess);
    for (const value of bo) await type(second, value);
    server.unreachable = false;
    window.dispatchEvent(new Event('online'));
    await settle();
    expect(editor(first).value).toBe(server.text);
    expect(editor(second).value).toBe(server.text);
    results.add(server.text);
    while (open.length) open.pop()?.unmount();
    await settle();
  }
  return results;
}

test('bold and another word at the same moment give that word in bold', async () => {
  const found = await apart('Een cursus in maart', 'Een **cursus** in maart', 'Een opleiding in maart');
  expect([...found]).toEqual(['Een **opleiding** in maart']);
});

test('bold and typing over a word at the same moment lose and double no letter', async () => {
  const letters = ['o', 'op', 'opl', 'opleiding'].map((word) => `Een ${word} in maart`);
  const found = await apart('Een cursus in maart', 'Een **cursus** in maart', ...letters);
  // Where the last mark goes depends on the order.
  for (const text of found) expect(text).toMatch(/^Een \*\*o\*{0,2}pleiding\*{0,2} in maart$/);
});

test('bold and italic at the same moment lose and double no letter', async () => {
  const found = await apart('Een cursus in maart', 'Een **cursus** in maart', 'Een *cursus* in maart');
  for (const text of found) expect(text).toMatch(/^Een \*{3}cursus\*{3} in maart$/);
});

test('bullets and typing at the same moment lose and double no letter', async () => {
  const found = await apart('Een cursus\nEen boek', '- Een cursus\n- Een boek', 'Een dure cursus\nEen boek erbij');
  expect([...found]).toEqual(['- Een dure cursus\n- Een boek erbij']);
});

const lapses: Record<string, () => void> = {
  'a write that fails': () => {
    vi.spyOn(IDBDatabase.prototype, 'transaction').mockImplementation(() => {
      throw new DOMException('Closed.', 'InvalidStateError');
    });
  },
  'a write that fails in the end': () => {
    vi.spyOn(IDBObjectStore.prototype, 'add').mockImplementation(function (this: IDBObjectStore, value: unknown) {
      const request = this.put(value);
      request.addEventListener('success', () => {
        this.transaction.abort();
      });
      return request;
    });
  },
  'another tab that removes it': () => {
    indexedDB.deleteDatabase(localCopy(TESS, draft));
  },
};

test.each(Object.keys(lapses))('after %s typing goes on', async (how) => {
  vi.spyOn(console, 'error').mockReturnValue();
  const wrapper = await show();
  await type(wrapper, 'Een');
  lapses[how]?.();
  await settle();
  await type(wrapper, 'Een cursus');
  await type(wrapper, 'Een cursus in maart');
  expect(server.text).toBe('Een cursus in maart');
  server.unreachable = true;
  server.end(1006);
  await settle();
  expect(notice(wrapper)).toBe('Geen verbinding. Laat deze pagina open, dan komt wat je typt later mee.');
});

test('whose session ended keeps what was typed until signing out', async () => {
  const wrapper = await show();
  await type(wrapper, 'Een cursus');
  // Not known to be stored yet.
  server.end(4401);
  await settle();
  expect(wrapper.emitted()).toHaveProperty('signed-out');
  expect(await copies()).toContain(localCopy(TESS, draft));
  open.pop()?.unmount();
  indexedDB.open('van-iets-anders');
  await forgetLocalCopies();
  await settle();
  expect(await copies()).toEqual(['van-iets-anders']);
});

test.each([
  [4403, 'Je mag deze toelichting niet meer lezen of aanpassen.'],
  [4400, 'Grip kan niet bewaren wat je typt. Kopieer je tekst en laad de pagina opnieuw.'],
])('after %i it says what is wrong and does not try again', async (code, words) => {
  const wrapper = await show();
  server.end(code);
  await settle();
  expect(notice(wrapper)).toBe(words);
  expect(locked(wrapper)).toBe(true);
  expect(wrapper.emitted()).toEqual({});
  await later(60_000);
  expect(server.sockets).toHaveLength(1);
});

test('a text that became too long is stored once it is shorter', async () => {
  const wrapper = await show();
  server.refusal = 4413;
  await type(wrapper, 'Te lang');
  expect(notice(wrapper)).toBe('Deze toelichting is te lang om te bewaren. Maak de tekst korter.');
  await later(1_000);
  expect(notice(wrapper)).toBe('Deze toelichting is te lang om te bewaren. Maak de tekst korter.');
  server.refusal = 0;
  await type(wrapper, 'Kort');
  // At once, and not after the time that it waits after a lost connection.
  expect(server.text).toBe('Kort');
  expect(wrapper.find('nldd-banner').exists()).toBe(false);
});

test('what does not fit is not taken over', async () => {
  const wrapper = await show();
  await type(wrapper, 'x'.repeat(LONGEST_TEXT));
  await type(wrapper, 'x'.repeat(LONGEST_TEXT + 1));
  expect(notice(wrapper)).toBe('Er passen niet meer dan 50.000 tekens in een toelichting.');
  expect(editor(wrapper).value).toHaveLength(LONGEST_TEXT);
  await type(wrapper, 'a\u202eb\tc');
  expect(server.text).toBe('ab  c');
  expect(editor(wrapper).value).toBe('ab  c');
  expect(wrapper.find('nldd-banner').exists()).toBe(false);
});

test('a lost connection is also told when the text is full', async () => {
  const wrapper = await show();
  await type(wrapper, 'x'.repeat(LONGEST_TEXT));
  server.unreachable = true;
  server.end(1006);
  await type(wrapper, 'x'.repeat(LONGEST_TEXT + 1));
  expect(notice(wrapper)).toBe(`${NO_CONNECTION} Er passen niet meer dan 50.000 tekens in een toelichting.`);
});

test('a control of the toolbar is not the text', async () => {
  const wrapper = await show();
  await type(wrapper, 'Een cursus');
  const bold = wrapper.find('nldd-toggle-button').element;
  bold.dispatchEvent(new CustomEvent('change', { detail: { value: 'Vet' }, bubbles: true }));
  await settle();
  expect(server.text).toBe('Een cursus');
});

test('shows who else is looking, each person once and not yourself in another tab', async () => {
  const wrapper = await show();
  const names = () => wrapper.findAll('nldd-avatar').map((avatar) => avatar.attributes('name'));
  expect(wrapper.find('nldd-avatar-group').exists()).toBe(false);
  // The server knows this tab, and that is not shown here.
  expect(server.presence.getStates().size).toBe(2);
  const bo = someoneElse('Bo Beheer');
  const again = someoneElse('Tess Team', TESS);
  for (const who of [bo, someoneElse('Bo Beheer'), someoneElse(null), again]) server.show(who);
  await settle();
  expect(names()).toEqual(['Bo Beheer', 'Zonder naam']);
  // After a lost connection the same number counts again.
  server.end(1006);
  await settle();
  expect(names()).toEqual([]);
  await later(1_000);
  server.show(bo);
  await settle();
  expect(names()).toEqual(['Bo Beheer']);
  bo.setLocalState(null);
  server.show(bo);
  await settle();
  expect(names()).toEqual([]);
});

test('a browser that keeps nothing says so', async () => {
  vi.spyOn(indexedDB, 'databases').mockRejectedValue(new Error('Not here.'));
  vi.spyOn(console, 'error').mockReturnValue();
  const wrapper = await show();
  server.unreachable = true;
  server.end(1006);
  await settle();
  expect(notice(wrapper)).toBe('Geen verbinding. Laat deze pagina open, dan komt wat je typt later mee.');
  expect(locked(wrapper)).toBe(false);
});
