import { describe, expect, it } from 'vitest';

import { cents, euros } from './format';
import {
  api,
  field,
  fill,
  isOpen,
  kinds,
  locked,
  openPanel,
  page,
  prepare,
  previews,
  saveButton,
  settle,
  sheet,
  submit,
  type,
  withPromise,
  writes,
} from './claimSheetHarness';

prepare();

describe('an amount that is typed', () => {
  it.each([
    ['1250', 125000],
    ['1.250,50', 125050],
    [' € 1.250,5 ', 125050],
    ['0', 0],
    ['0,07', 7],
    ['0500', 50000],
    ['1.000.000', 100000000],
  ])('%s is read as %i cents', (typed, expected) => {
    expect(cents(typed)).toBe(expected);
  });

  it.each(['', 'x', '-5', '1250.50', '1,250.50', '12.50', '1,234', '1e5', '99999999999999', '0.500', '00.500,00'])(
    '"%s" is not an amount',
    (typed) => {
      expect(cents(typed)).toBeUndefined();
    },
  );
});

describe('what a claim would do', () => {
  const outcome = () => sheet().find('nldd-rich-text[role="status"]').text();

  it('is asked once for what was typed, and shown as the API gave it', async () => {
    const all = api(({ path }) =>
      path === '/claims/voorvertoning' ? [200, { telt_mee: true, beschikbaar: 7_03 }] : undefined,
    );
    await openPanel();
    await type('Schatting', '1');
    await type('Schatting', '12,5');
    await settle();

    expect(previews(all).map((one) => one.body)).toEqual([
      { begrotingsjaar: 2027, soort: 'opdracht', schatting: 1250, betaald_uit: null },
    ]);
    expect(outcome()).toBe(`Daarna is ${euros(7_03)} beschikbaar.`);
  });

  it('gives the shortfall and asks for its reason only when the API asks', async () => {
    api(({ path }) =>
      path === '/claims/voorvertoning'
        ? [200, { telt_mee: true, beschikbaar: -5_00, tekort: 5_00, reden_nodig: true }]
        : undefined,
    );
    await openPanel();
    expect(sheet().html()).not.toContain('Reden van het tekort');
    await type('Schatting', '10');
    await settle();

    expect(outcome()).toBe(`Daarna is er een tekort van ${euros(5_00)}.`);
    expect(field('Reden van het tekort').attributes('optional')).toBeDefined();
  });

  it('says that it is about the estimate when there is a basis', async () => {
    api();
    await openPanel();
    await fill();
    await withPromise();
    await settle();

    expect(outcome()).toContain('niet met het bedrag van de');
  });

  it('is asked one at a time, and an answer for what was changed is not shown', async () => {
    let release = () => {};
    const held = new Promise<void>((resolve) => (release = resolve));
    const all = api(async ({ path, body }) => {
      if (path !== '/claims/voorvertoning') return undefined;
      if (body.schatting === 100) await held;
      return [200, { telt_mee: true, beschikbaar: body.schatting }];
    });
    await openPanel();
    await type('Schatting', '1');
    await settle();
    await type('Schatting', '2');
    await settle();
    expect(previews(all)).toHaveLength(1);

    release();
    await settle();
    expect(previews(all)).toHaveLength(2);
    expect(outcome()).toBe(`Daarna is ${euros(200)} beschikbaar.`);
  });

  it('records the reason with the claim', async () => {
    const all = api(({ path }) => {
      if (path === '/begrotingen/2027') return [200, { budget: 100, redenen: [], reden_ontbreekt: true }];
      return path === '/claims/voorvertoning' ? [200, { telt_mee: true, tekort: 5_00, reden_nodig: true }] : undefined;
    });
    await openPanel();
    await fill();
    await settle();
    await type('Reden van het tekort', 'Kan niet wachten');
    await submit();

    const last = writes(all).at(-1);
    expect(last?.path).toBe(`/claims/${writes(all)[0]?.key ?? ''}/redenen`);
    expect(last?.body).toMatchObject({ begrotingsjaar: 2027 });
    expect(isOpen()).toBe(false);
  });

  it('asks for the reason afterwards when the budget says it is missing', async () => {
    let recorded = false;
    const all = api(({ path }) => {
      if (path.endsWith('/redenen')) recorded = true;
      if (path !== '/begrotingen/2027') return undefined;
      const missing = writes(all).some((one) => one.path === '/claims') && !recorded;
      return [200, { budget: 100, redenen: [], reden_ontbreekt: missing }];
    });
    await openPanel();
    await fill();
    await withPromise();
    await submit();

    expect(isOpen()).toBe(true);
    expect(saveButton().attributes('text')).toBe('Leg reden vast');
    expect(field('Reden van het tekort').attributes('optional')).toBeUndefined();
    const before = writes(all).length;
    await submit();
    expect(writes(all)).toHaveLength(before);

    await type('Reden van het tekort', 'Kan niet wachten');
    await submit();
    expect(writes(all).slice(before).map((one) => one.path.split('/').pop())).toEqual(['teksten', 'redenen']);
    expect(isOpen()).toBe(false);
  });
});

describe('a day that does not exist', () => {
  it('is not recorded as no day', async () => {
    const all = api();
    await openPanel();
    await fill();
    await withPromise();
    // What the field of the design system does with 31-02-2026: no value, and badInput.
    const day = field('Dag van vastlegging').find('nldd-date-field').element;
    Object.defineProperty(day, 'validity', { value: { badInput: true }, configurable: true });
    await submit();

    expect(writes(all)).toEqual([]);
    expect(page().find('#fout-recorded').text()).toContain('bestaat niet');
  });
});

describe('a reason that turns out not to be needed', () => {
  it('is left out, and the form ends', async () => {
    const all = api(({ path }) =>
      path === '/claims/voorvertoning' ? [200, { telt_mee: true, tekort: 5_00, reden_nodig: true }] : undefined,
    );
    const wrapper = await openPanel();
    await fill();
    await settle();
    await type('Reden van het tekort', 'Kan niet wachten');
    await submit();

    expect(kinds(writes(all))).toEqual(['teksten', 'teksten', 'claims']);
    expect(isOpen()).toBe(false);
    expect(wrapper.find('nldd-banner[variant="success"]').attributes('supporting-text')).toContain('niet bewaard');
  });

  it('is sent again after no answer, whatever the budget says by then', async () => {
    let answered = false;
    const all = api(({ path }) => {
      if (path === '/claims/voorvertoning') return [200, { telt_mee: true, tekort: 5_00, reden_nodig: true }];
      // Once the reason arrived, the budget does not miss it any more.
      if (path === '/begrotingen/2027') {
        const sent = writes(all).some((one) => one.path.endsWith('/redenen'));
        return [200, { budget: 100, redenen: [], reden_ontbreekt: !sent }];
      }
      if (path.endsWith('/redenen') && !answered) return [503, { detail: 'Geen antwoord.' }];
      return undefined;
    });
    await openPanel();
    await fill();
    await settle();
    await type('Reden van het tekort', 'Kan niet wachten');
    await submit();
    expect(locked('Reden van het tekort')).toBe(true);
    answered = true;
    await submit();

    expect(writes(all).filter((one) => one.path.endsWith('/redenen'))).toHaveLength(2);
    expect(isOpen()).toBe(false);
  });
});
