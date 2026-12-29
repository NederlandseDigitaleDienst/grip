import { describe, expect, it, vi } from 'vitest';

import {
  api,
  banner,
  choose,
  chooseLine,
  claimsSent,
  close,
  field,
  fill,
  held,
  isOpen,
  kinds,
  locked,
  openPanel,
  page,
  prepare,
  press,
  previews,
  type Reply,
  reply,
  saveButton,
  screen,
  settle,
  sheet,
  submit,
  type,
  withPeriod,
  withPromise,
  writes,
} from './claimSheetHarness';

prepare();

describe('recording a claim', () => {
  it('records nothing while something is missing, and says what', async () => {
    const all = api();
    await openPanel();
    await choose('grondslag', 'opdrachtbrief');
    await type('Schatting', '12.50');
    await submit();

    expect(writes(all)).toEqual([]);
    expect(page().findAll('[invalid]').map((found) => found.attributes('data-field'))).toEqual([
      'description',
      'line',
      'estimate',
      'requester',
      'contractor',
      'holder',
      'source',
      'basisAmount',
      'recorded',
      'basisSource',
    ]);
    expect(page().find('#fout-estimate').text()).toBe('Vul een bedrag in, zoals 1.250,50.');
  });

  it('writes the texts, the claim, its basis and its periods, each with its own key', async () => {
    const all = api();
    const wrapper = await openPanel();
    await fill();
    await withPromise();
    await page().find('nldd-button[text="Voeg een periode toe"]').trigger('click');
    await type('Eerste dag van periode 1', '2027-01-01');
    await type('Laatste dag van periode 1', '2027-06-30');
    await type('Bedrag van periode 1', '1.300');
    await submit();

    const sent = writes(all);
    expect(sent.map((one) => one.path)).toEqual([
      '/teksten',
      '/teksten',
      '/claims',
      '/teksten',
      `/claims/${sent[0]?.key ?? ''}/grondslagen`,
      `/claims/${sent[0]?.key ?? ''}/betaalperioden`,
    ]);
    expect(new Set(sent.map((one) => one.key)).size).toBe(6);
    expect(sent[0]?.body).toEqual({ soort: 'claim', inhoud: 'Onderzoek naar "iets"' });
    expect(sent[2]?.body).toEqual({
      claim: sent[0]?.key,
      soort: 'opdracht',
      begrotingsjaar: 2027,
      schatting: 125050,
      aanvrager: 'bo',
      opdrachtnemer: 'ministerie',
      budgethouder: 'bo',
      begrotingsregel: null,
      betaald_uit: null,
      bron: sent[1]?.key,
    });
    expect(sent[4]?.body).toEqual({
      soort: 'toezegging',
      bedrag: 130000,
      bron: sent[3]?.key,
      dag_van_toezegging: '2026-12-01',
      dag_van_vastlegging: null,
    });
    expect(sent[5]?.body).toEqual({
      perioden: [{ begin: '2027-01-01', eind: '2027-06-30', bedrag: 130000 }],
      bron: sent[3]?.key,
    });
    expect(isOpen()).toBe(false);
    expect(wrapper.find('nldd-banner[variant="success"]').attributes('text')).toBe('De opdracht of uitgave is vastgelegd');
    expect(wrapper.find('nldd-visually-hidden[role="status"]').text()).toContain('De opdracht of uitgave is vastgelegd.');
  });

  it('names the assignment that an expense is paid from', async () => {
    const all = api();
    await openPanel();
    await fill();
    await choose('soort', 'uitgave');
    await field('Betaald uit opdracht').find('select').setValue('beheer');
    await submit();

    expect(writes(all).find((one) => one.path === '/claims')?.body).toMatchObject({
      soort: 'uitgave',
      betaald_uit: 'beheer',
    });
  });

  it('is sent once when it is submitted twice', async () => {
    let release = () => {};
    const held = new Promise<void>((resolve) => (release = resolve));
    // A failure, so a second save that waited its turn would send the claim again.
    const all = api(({ path }) => {
      if (path !== '/claims') return undefined;
      return held.then((): Reply => [503, { detail: 'Geen antwoord.' }]);
    });
    await openPanel();
    await fill();
    await page().find('form').trigger('submit');
    await page().find('form').trigger('submit');

    expect(saveButton().attributes('loading')).toBeDefined();
    release();
    await settle();
    expect(writes(all).filter((one) => one.path === '/claims')).toHaveLength(1);
  });

  it('keeps a recorded claim when its basis is refused, and sends only the rest again', async () => {
    let refuse = true;
    const all = api(({ path }) =>
      path.endsWith('/grondslagen') && refuse ? [400, { detail: 'Die dag kan niet.' }] : undefined,
    );
    await openPanel();
    await fill();
    await withPromise();
    await submit();

    expect(banner().attributes()).toMatchObject({
      text: 'Die dag kan niet.',
      'supporting-text': 'Deze melding gaat over de rest. De opdracht of uitgave zelf is al vastgelegd.',
    });
    expect(field('Schatting').find('nldd-text-field').attributes('readonly')).toBeDefined();
    expect(saveButton().attributes('text')).toBe('Leg de rest vast');

    const before = writes(all).length;
    refuse = false;
    await type('Dag van toezegging', '2026-11-01');
    await submit();

    const again = writes(all).slice(before);
    expect(again.map((one) => one.path.split('/').pop())).toEqual(['grondslagen']);
    // Other content, so another key.
    expect(again[0]?.key).not.toBe(writes(all)[before - 1]?.key);
  });

  it('does not let a recorded basis be changed when the periods are refused', async () => {
    let refuse = true;
    const all = api(({ path }) =>
      path.endsWith('/betaalperioden') && refuse ? [400, { detail: 'Die periode kan niet.' }] : undefined,
    );
    await openPanel();
    await fill();
    await withPromise();
    await page().find('nldd-button[text="Voeg een periode toe"]').trigger('click');
    await type('Eerste dag van periode 1', '2027-06-30');
    await type('Laatste dag van periode 1', '2027-01-01');
    await type('Bedrag van periode 1', '1');
    await submit();

    expect(field('Bedrag van de toezegging').find('nldd-text-field').attributes('readonly')).toBeDefined();
    const before = writes(all).length;
    refuse = false;
    await type('Laatste dag van periode 1', '2027-12-31');
    await submit();
    expect(writes(all).slice(before).map((one) => one.path.split('/').pop())).toEqual(['betaalperioden']);
  });

  it.each([0, 500, 503])('sends the same request with the same key after status %i', async (status) => {
    let fail = true;
    const all = api(({ path }) => {
      if (path !== '/claims' || !fail) return undefined;
      if (status === 0) return Promise.reject(new TypeError('offline'));
      return [status, { detail: 'Geen antwoord.' }];
    });
    const wrapper = await openPanel();
    await fill();
    await submit();

    expect(saveButton().attributes('text')).toBe('Probeer opnieuw');
    expect(banner().attributes('supporting-text')).toContain('dan komt er niets dubbel in');
    // Changing it now could record it a second time.
    expect(field('Omschrijving').find('nldd-text-field').attributes('readonly')).toBeDefined();
    expect(field('Aanvrager').find('nldd-dropdown').attributes('disabled')).toBeDefined();
    // The claim may be in the budget already, so a preview would count it twice.
    expect(sheet().find('nldd-rich-text').exists()).toBe(false);

    // Closing and opening again keeps it.
    await close();
    await wrapper.find('nldd-button[text="Opdracht of uitgave vastleggen"]').trigger('click');
    await settle();
    fail = false;
    await submit();

    const claims = writes(all).filter((one) => one.path === '/claims');
    expect(claims).toHaveLength(2);
    expect(claims[1]).toEqual(claims[0]);
    expect(writes(all).filter((one) => one.path === '/teksten')).toHaveLength(2);
    expect(isOpen()).toBe(false);
  });

  it('starts empty after it was closed', async () => {
    api();
    const wrapper = await openPanel();
    await fill();
    await close();
    await wrapper.find('nldd-button[text="Opdracht of uitgave vastleggen"]').trigger('click');
    await settle();

    expect(field('Schatting').find('nldd-text-field').attributes('value')).toBe('');
  });

  it('reads the budget again when it is closed with only a part recorded', async () => {
    const all = api(({ path }) => (path.endsWith('/grondslagen') ? [400, { detail: 'Nee.' }] : undefined));
    await openPanel();
    await fill();
    await withPromise();
    await submit();
    const before = all.filter((one) => one.path === '/begrotingen/2027').length;
    await close();

    expect(all.filter((one) => one.path === '/begrotingen/2027')).toHaveLength(before + 1);
  });
});

describe('a panel that is closed during a save', () => {
  it('keeps the form when the save is refused, and says so', async () => {
    const gate = held();
    api(({ path }) => (path.endsWith('/grondslagen') ? reply(gate.wait, 400, { detail: 'Nee.' }) : undefined));
    const wrapper = await openPanel();
    await fill();
    await withPromise();
    await submit();
    await close();
    gate.release();
    await settle();

    const notice = wrapper.find('nldd-banner[variant="warning"]');
    expect(notice.attributes('text')).toBe('De opdracht of uitgave is vastgelegd, maar nog niet alles erbij.');
    expect(wrapper.find('nldd-visually-hidden[role="status"]').text()).toBe(notice.attributes('text'));
    await press(wrapper, 'Ga verder met de opdracht of uitgave');
    expect(banner().attributes('text')).toBe('Nee.');
    expect(saveButton().attributes('text')).toBe('Leg de rest vast');
  });

  it('keeps the form that is opened again while the save still runs', async () => {
    const gate = held();
    api(({ path }) => (path === '/claims' ? reply(gate.wait, 503, { detail: 'Geen antwoord.' }) : undefined));
    const wrapper = await openPanel();
    await fill();
    await submit();
    await close();
    await press(wrapper, 'Opdracht of uitgave vastleggen');

    expect(saveButton().attributes('loading')).toBeDefined();
    gate.release();
    await settle();
    expect(banner().attributes('text')).toBe('Geen antwoord.');
  });

  it('can be given up', async () => {
    api(({ path }) => (path === '/claims' ? [400, { detail: 'Nee.' }] : undefined));
    const wrapper = await openPanel();
    await fill();
    await submit();
    await press(sheet(), 'Begin opnieuw');

    expect(field('Schatting').find('nldd-text-field').attributes('value')).toBe('');
    await close();
    expect(wrapper.find('nldd-banner[variant="warning"]').exists()).toBe(false);
  });

  it('warns before the page is left only while something is at risk', async () => {
    let fail = true;
    api(({ path }) => (path === '/claims' && fail ? [503, { detail: 'Geen antwoord.' }] : undefined));
    const leaving = () => !window.dispatchEvent(new Event('beforeunload', { cancelable: true }));
    await openPanel();
    await fill();
    expect(leaving()).toBe(false);
    await submit();
    expect(leaving()).toBe(true);
    fail = false;
    await submit();
    expect(leaving()).toBe(false);
  });
});

describe('what is locked and what waits', () => {
  it('locks the basis and the periods while the outcome is unknown', async () => {
    api(({ path }) => (path === '/claims' ? [503, { detail: 'Geen antwoord.' }] : undefined));
    await openPanel();
    await fill();
    await withPromise();
    await withPeriod();
    await submit();

    expect(locked('Bedrag van de toezegging')).toBe(true);
    expect(locked('Bedrag van periode 1')).toBe(true);
  });

  it('does not send recorded periods again', async () => {
    let refuse = true;
    const all = api(({ path }) => {
      if (path === '/claims/voorvertoning') return [200, { telt_mee: true, reden_nodig: true }];
      if (path === '/begrotingen/2027') return [200, { budget: 100, redenen: [], reden_ontbreekt: true }];
      return path.endsWith('/redenen') && refuse ? [400, { detail: 'Nee.' }] : undefined;
    });
    await openPanel();
    await fill();
    await withPeriod();
    await settle();
    await type('Reden van het tekort', 'Kan niet wachten');
    await submit();
    expect(locked('Bedrag van periode 1')).toBe(true);
    const before = writes(all).length;
    refuse = false;
    await submit();

    expect(kinds(writes(all).slice(before))).toEqual(['redenen']);
  });

  it('saves after the preview that runs', async () => {
    const gate = held();
    const all = api(({ path }) =>
      path === '/claims/voorvertoning' ? reply(gate.wait, 200, { telt_mee: true }) : undefined,
    );
    await openPanel();
    await fill();
    await settle();
    await submit();
    expect(writes(all)).toEqual([]);
    gate.release();
    await settle();
    expect(claimsSent(all)).toHaveLength(1);
  });

  it('asks for the people after the budget', async () => {
    const gate = held();
    const all = api(({ path }) => (path === '/begrotingen/2027' ? reply(gate.wait, 200, { redenen: [] }) : undefined));
    await screen();
    expect(all.map((one) => one.path)).not.toContain('/personen');
    gate.release();
    await settle();
    expect(all.map((one) => one.path)).toContain('/personen');
  });

  it.each([
    ['unknown', [503, { detail: 'Geen antwoord.' }] as Reply],
    ['recorded', [201, { id: 'x' }] as Reply],
  ])('asks no preview that waited for a save with an outcome that is %s', async (_outcome, answer) => {
    const first = held();
    const all = api(({ path, body }) => {
      if (path === '/claims') return answer;
      if (path.endsWith('/grondslagen')) return [400, { detail: 'Nee.' }];
      return path === '/claims/voorvertoning' && body.schatting === 125050
        ? reply(first.wait, 200, { telt_mee: true })
        : undefined;
    });
    await openPanel();
    await fill();
    await withPromise();
    await settle();
    // Saved while a preview runs, and changed right after, so the next preview waits behind the save.
    await page().find('form').trigger('submit');
    await type('Schatting', '2');
    await settle();
    first.release();
    await settle();

    expect(claimsSent(all)).toHaveLength(1);
    expect(previews(all)).toHaveLength(1);
  });

  it('reads the budget again after recording', async () => {
    const all = api();
    await openPanel();
    await fill();
    await submit();
    const paths = all.map((one) => one.path);

    expect(paths.slice(paths.lastIndexOf('/claims') + 1)).toContain('/begrotingen/2027/claims');
  });

  it('puts the focus on the first field that is wrong', async () => {
    api();
    await openPanel();
    await type('Omschrijving', 'Iets');
    await chooseLine('geen');
    const focus = vi.spyOn(field('Schatting').find('nldd-text-field').element as HTMLElement, 'focus');
    await submit();

    expect(focus).toHaveBeenCalledOnce();
  });

  it('pays only an expense from an assignment', async () => {
    const all = api();
    await openPanel();
    await fill();
    await choose('soort', 'uitgave');
    await field('Betaald uit opdracht').find('select').setValue('beheer');
    await choose('soort', 'opdracht');
    await submit();

    expect(claimsSent(all)[0]?.body.betaald_uit).toBeNull();
  });
});
