import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  api,
  chooseLine,
  claimsSent,
  field,
  fill,
  held,
  LINES,
  openPanel,
  page,
  prepare,
  press,
  type Reply,
  reply,
  screen,
  settle,
  sheet,
  submit,
  type,
  writes,
} from './claimSheetHarness';

prepare();

const choice = () => field('Waar hoort dit bij?').find('select').element as HTMLSelectElement;
const offered = () => Array.from(choice().options, (option) => option.text);

describe('the budget line of a claim', () => {
  it('offers the lines of the chosen year and no line, with nothing chosen yet', async () => {
    const all = api();
    history.replaceState(null, '', '?jaar=2028');
    await openPanel();

    expect(all.map((one) => one.path)).toContain('/begrotingen/2028/planning');
    expect(offered()).toEqual(['Kies een begrotingsregel', 'Geen begrotingsregel', 'Onderzoek', 'Ontwerper (functie)']);
    expect(choice().value).toBe('');
    expect(field('Waar hoort dit bij?').attributes('supporting-label')).toContain('functie');
  });

  it('has to be chosen', async () => {
    const all = api();
    await openPanel();
    await fill();
    await chooseLine('');
    await submit();

    expect(writes(all)).toEqual([]);
    expect(page().find('#fout-line').text()).toBe('Kies een begrotingsregel, of Geen begrotingsregel.');
  });

  it.each([
    ['ontwerper', 'ontwerper'],
    ['geen', null],
  ])('records the choice %s', async (chosen, sent) => {
    const all = api();
    await openPanel();
    await fill();
    await chooseLine(chosen);
    await submit();

    expect(claimsSent(all)[0]?.body.begrotingsregel).toBe(sent);
  });

  it('is locked while the outcome is unknown', async () => {
    api(({ path }) => (path === '/claims' ? [503, { detail: 'Geen antwoord.' }] : undefined));
    await openPanel();
    await fill();
    await submit();

    expect(field('Waar hoort dit bij?').find('nldd-dropdown').attributes('disabled')).toBeDefined();
  });

  it('can be asked again when the lines did not come, and offers no choice before that', async () => {
    let answer: Reply | undefined = [503, { detail: 'Geen antwoord.' }];
    api(({ path }) => (path.endsWith('/planning') ? answer : undefined));
    await openPanel();

    expect(offered()).toEqual(['Niet opgehaald']);
    expect(sheet().find('nldd-banner[variant="critical"]').attributes('text')).toBe('Geen antwoord.');
    answer = undefined;
    await press(sheet(), 'Probeer opnieuw');

    expect(offered()).toContain('Geen begrotingsregel');
    expect(sheet().find('nldd-banner').exists()).toBe(false);
  });

  it('keeps the form when the session ended before the lines came', async () => {
    api(({ path }) => (path.endsWith('/planning') ? [401, {}] : undefined));
    await openPanel();

    expect(sheet().attributes('open')).toBeDefined();
    expect(sheet().find('nldd-banner[variant="critical"]').attributes('text')).toContain('Log in');
  });

  it('is not asked before the panel opens', async () => {
    const all = api();
    await screen();

    expect(all.map((one) => one.path)).not.toContain('/begrotingen/2027/planning');
  });
});

describe('the focus while there are no lines', () => {
  const focused: Element[] = [];
  const scrolled: Element[] = [];

  beforeEach(() => {
    focused.length = 0;
    scrolled.length = 0;
    // eslint-disable-next-line @typescript-eslint/unbound-method
    const real = HTMLElement.prototype.focus;
    vi.spyOn(HTMLElement.prototype, 'focus').mockImplementation(function (this: HTMLElement) {
      focused.push(this);
      real.call(this);
    });
    // jsdom has no layout, and so no scrolling.
    HTMLElement.prototype.scrollIntoView = function (this: HTMLElement) {
      scrolled.push(this);
    };
  });
  afterEach(() => {
    Reflect.deleteProperty(HTMLElement.prototype, 'scrollIntoView');
    vi.restoreAllMocks();
  });

  const loading = () => sheet().find('nldd-inline-dialog[variant="loading"]');
  const retry = () => sheet().find('nldd-banner nldd-button').element;
  const dropdown = () => field('Waar hoort dit bij?').find('nldd-dropdown').element;

  /** Saves with everything before the line filled in, so the line is the first that is wrong. */
  async function saveWithoutLine(): Promise<void> {
    await type('Omschrijving', 'Onderzoek');
    await submit();
  }

  it('goes to the message while they are on their way, and to the choice when they are there', async () => {
    const lines = held();
    api(({ path }) => (path.endsWith('/planning') ? reply(lines.wait, 200, { regels: LINES }) : undefined));
    await openPanel();
    await saveWithoutLine();

    expect(document.activeElement).toBe(loading().element);
    expect(scrolled).toEqual([loading().element]);
    expect(page().find('#fout-line').text()).toContain('worden nog opgehaald');

    lines.release();
    await settle();

    expect(focused.at(-1)).toBe(dropdown());
    expect(loading().exists()).toBe(false);
    expect(page().find('#fout-line').text()).toBe('Kies een begrotingsregel, of Geen begrotingsregel.');
  });

  it('is not taken when the lines arrive while it is elsewhere', async () => {
    const lines = held();
    api(({ path }) => (path.endsWith('/planning') ? reply(lines.wait, 200, { regels: LINES }) : undefined));
    await openPanel();
    lines.release();
    await settle();

    expect(loading().exists()).toBe(false);
    expect(focused).not.toContain(dropdown());
  });

  it('goes to the button that asks again when they did not come', async () => {
    api(({ path }) => (path.endsWith('/planning') ? [503, { detail: 'Geen antwoord.' }] : undefined));
    await openPanel();
    await saveWithoutLine();

    expect(focused.at(-1)).toBe(retry());
    expect(scrolled).toEqual([retry()]);
    expect(page().find('#fout-line').text()).toContain('niet opgehaald');
  });

  it('follows what takes the place of the button that asked again', async () => {
    let answer: Reply | Promise<Reply> = [503, { detail: 'Geen antwoord.' }];
    api(({ path }) => (path.endsWith('/planning') ? answer : undefined));
    await openPanel();

    const again = held();
    answer = reply(again.wait, 503, { detail: 'Geen antwoord.' });
    await press(sheet(), 'Probeer opnieuw');
    expect(document.activeElement).toBe(loading().element);

    again.release();
    await settle();
    expect(focused.at(-1)).toBe(retry());

    const once = held();
    answer = reply(once.wait, 200, { regels: LINES });
    await press(sheet(), 'Probeer opnieuw');
    once.release();
    await settle();
    expect(focused.at(-1)).toBe(dropdown());
  });
});
