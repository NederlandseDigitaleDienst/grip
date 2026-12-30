import { describe, expect, it, vi } from 'vitest';

import {
  api,
  banner,
  claimsSent,
  close,
  fill,
  isOpen,
  locked,
  openPanel,
  prepare,
  press,
  type Reply,
  saveButton,
  screen,
  type Sent,
  settle,
  sheet,
  submit,
  type,
} from './claimSheetHarness';

prepare();

/** Answers like the server, but the body of these paths cannot be read while `broken` says so. */
function unreadable(broken: (path: string) => boolean): Sent[] {
  const all = api();
  const good = globalThis.fetch;
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    const response = await good(url, init);
    if (!broken(url.replace('/api/v1', ''))) return response;
    return { ok: true, status: 200, json: () => Promise.reject(new SyntaxError('not JSON')) };
  });
  return all;
}

describe('an answer that cannot be read', () => {
  it('is said where the budget was asked for', async () => {
    unreadable((path) => path === '/begrotingen/2027');
    const wrapper = await screen();

    expect(wrapper.find('nldd-banner[variant="critical"]').attributes('text')).toContain('niet te lezen');
  });

  it('counts as no answer when it lacks what was recorded', async () => {
    api(({ path }) => (path === '/claims' ? [201, {}] : undefined));
    await openPanel();
    await fill();
    await submit();

    expect(saveButton().attributes('text')).toBe('Probeer opnieuw');
  });

  it('leaves the outcome unknown, so the claim is not recorded twice', async () => {
    let broken = true;
    const all = unreadable((path) => broken && path === '/claims');
    await openPanel();
    await fill();
    await submit();

    expect(saveButton().attributes('text')).toBe('Probeer opnieuw');
    expect(locked('Omschrijving')).toBe(true);
    broken = false;
    await submit();
    expect(claimsSent(all)[1]).toEqual(claimsSent(all)[0]);
  });

  it('locks the form for any other unexpected error too', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {});
    api(({ path }) => (path === '/claims' ? Promise.reject(new TypeError('x')) : undefined));
    const random = vi.spyOn(crypto, 'randomUUID').mockImplementation(() => {
      throw new RangeError('no randomness');
    });
    await openPanel();
    await fill();
    await submit();

    expect(saveButton().attributes('text')).toBe('Probeer opnieuw');
    expect(locked('Omschrijving')).toBe(true);
    random.mockRestore();
  });

  it('is said in the preview', async () => {
    unreadable((path) => path === '/claims/voorvertoning');
    await openPanel();
    await type('Schatting', '1');
    await settle();

    expect(sheet().find('nldd-rich-text').text()).toContain('niet te lezen');
  });

  it('does not leave the form hanging when the budget is asked for the reason', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {});
    let broken = false;
    unreadable((path) => {
      if (path === '/claims') broken = true;
      return broken && path === '/begrotingen/2027';
    });
    await openPanel();
    await fill();
    await submit();

    expect(isOpen()).toBe(false);
  });
});

describe('a session that ended', () => {
  it.each([401, 403])('keeps the form and its keys when a retry gets %i', async (status) => {
    let answer: Reply | undefined = [503, { detail: 'Geen antwoord.' }];
    const all = api(({ path }) => {
      if (path === '/claims') return answer;
      return path === '/begrotingen/2027' && answer?.[0] === 401 ? [401, {}] : undefined;
    });
    const wrapper = await openPanel();
    await fill();
    await submit();
    answer = [status, { detail: 'Dit mag nu niet.' }];
    await submit();

    expect(banner().attributes('supporting-text')).toContain('Log in');
    expect(saveButton().attributes('text')).toBe('Probeer opnieuw');
    // Closing reads the budget again, which finds the ended session too.
    await close();
    expect(wrapper.find('nldd-title[heading-level="1"]').attributes('text')).toBe('Budget 2027');

    answer = undefined;
    await press(wrapper, 'Opdracht of uitgave vastleggen');
    await submit();
    expect(claimsSent(all)).toHaveLength(3);
    expect(claimsSent(all)[2]).toEqual(claimsSent(all)[0]);
  });
});

describe('what the server says about the outcome', () => {
  it('is not contradicted when it says that nothing was recorded', async () => {
    const detail = 'Grip kan het budget nu niet bereiken. Er is niets vastgelegd. Probeer het straks opnieuw.';
    api(({ path }) => (path === '/claims' ? [503, { detail }] : undefined));
    await openPanel();
    await fill();
    await submit();

    expect(banner().attributes('supporting-text')).not.toContain('Misschien');
  });

  it('offers no second attempt when it says not to record it again', async () => {
    const detail = 'Dit is vastgelegd, maar het is niet goed gecontroleerd. Leg het niet nog eens vast en meld het.';
    const all = api(({ path }) => (path === '/claims' ? [502, { detail }] : undefined));
    await openPanel();
    await fill();
    await submit();

    expect(saveButton().exists()).toBe(false);
    expect(banner().attributes('supporting-text')).toBe('Kijk in het overzicht wat er staat.');
    await submit();
    expect(claimsSent(all)).toHaveLength(1);
  });
});
