import { describe, expect, it, vi } from 'vitest';

import { field, held, prepare, press, type Reply, type Sent, settle, type, writes } from './claimSheetHarness';
import { euros } from './format';
import { announced, decided, dialog, DRAFT, expense, grip, has, panel, send, TEAM, visit, world } from './requestHarness';
import { signal } from './signalHarness';

prepare();

const LIST = '?jaar=2027&deel=aanvragen';
const DRAFT_PAGE = `${LIST}&concept=uitje`;
const PAGE = `${LIST}&aanvraag=reis`;
type Screen = Awaited<ReturnType<typeof visit>>;

const rows = (wrapper: Screen) =>
  Object.fromEntries(
    wrapper
      .findAll('nldd-list[accessible-label="Gegevens van de aanvraag"] nldd-text-cell')
      .map((cell) => [cell.attributes('overline'), cell.attributes('text') ?? cell.text()]),
  );
const texts = (wrapper: Screen) => wrapper.findAll('nldd-banner').map((banner) => banner.attributes('text'));
const two = [
  { persoon: 'bo', mandaat: 'm1' },
  { persoon: 'bo', mandaat: 'm2' },
];

async function back(address: string): Promise<void> {
  history.replaceState(null, '', address);
  window.dispatchEvent(new PopStateEvent('popstate'));
  await settle();
}

async function close(title: string): Promise<void> {
  panel(title).element.dispatchEvent(new CustomEvent('close'));
  await settle();
}

async function choose(label: string, value: string): Promise<void> {
  await field(label).find('select').setValue(value);
  await settle();
}

async function approve(): Promise<Screen> {
  const wrapper = await visit(PAGE);
  await press(wrapper, 'Keur goed');
  return wrapper;
}

async function submitting(): Promise<Screen> {
  const wrapper = await visit(DRAFT_PAGE);
  await press(wrapper, 'Indienen');
  await type('Bedrag', '10');
  await choose('Waar hoort dit bij?', 'geen');
  return wrapper;
}

describe('sending an approval again', () => {
  it.each([
    ['is empty', []],
    ['changed', [{ persoon: 'bo', mandaat: 'm9' }]],
  ])('sends the same request, also when who may decide %s', async (_what, bevoegden) => {
    const of = world({ requests: [expense({ bevoegden: two })] });
    let failing = true;
    const all = grip(of, ({ method }) => {
      if (method !== 'POST') return undefined;
      return failing ? [503, { detail: 'Nu niet.' }] : [201, { id: 'x' }];
    });
    const wrapper = await approve();
    await choose('Op welk mandaat?', 'm2');
    await send('Goedkeuren');
    await close('Goedkeuren');
    of.requests = [expense({ bevoegden, bedrag: 2_00 })];
    signal('iets');
    await settle();
    await press(wrapper, 'Ga verder');

    expect(panel('Goedkeuren').find('nldd-banner[variant="warning"]').attributes('text')).toBe(
      `Verstuurd is ${euros(1_250_50)}. Het bedrag is nu ${euros(2_00)}.`,
    );
    failing = false;
    await send('Goedkeuren');
    expect(writes(all)[1]).toEqual(writes(all)[0]);
  });
});

describe('a decision by someone else', () => {
  it('leaves nothing to go on with, also when it was read before the refusal came in', async () => {
    const of = world({ requests: [expense()] });
    const read = held();
    let holding = false;
    grip(of, ({ method, path }) => {
      if (method === 'POST') return [409, { detail: 'Er is al besloten.' }];
      if (!holding || path !== '/aanvragen') return undefined;
      return read.wait.then((): Reply => [200, [decided('goedgekeurd')]]);
    });
    const wrapper = await visit(PAGE);
    holding = true;
    signal('iets');
    await settle();
    holding = false;
    of.requests = [decided('goedgekeurd')];
    await press(wrapper, 'Keur goed');
    await send('Goedkeuren');
    await close('Goedkeuren');
    read.release();
    await settle();

    expect(has(wrapper, 'Ga verder')).toBe(false);
  });
});

describe('a draft that was submitted already', () => {
  const submittedDraft = () =>
    expense({
      claim: 'uitje',
      omschrijving: DRAFT.omschrijving,
      wacht_op_jou: false,
    });

  it.each([
    ['refused', 409],
    ['not known', 503],
  ])('leads to the request, when sending it was %s', async (_what, status) => {
    const of = world({ who: TEAM, drafts: [DRAFT] });
    grip(of, ({ method }) => {
      if (method !== 'POST') return undefined;
      of.drafts = [];
      of.requests = [submittedDraft()];
      of.text.end(4409);
      return [status, { detail: 'Dit kan niet.' }];
    });
    const wrapper = await submitting();
    await send('Indienen');

    expect(location.search).toBe(`${LIST}&aanvraag=uitje`);
    expect(texts(wrapper)).toContain('Deze aanvraag is al ingediend');
  });
});

describe('going back with a form that was sent', () => {
  it('keeps the form, and offers it again on coming back', async () => {
    const of = world({ who: TEAM, drafts: [DRAFT] });
    let failing = true;
    const all = grip(of, ({ method }) => {
      if (method !== 'POST') return undefined;
      return failing ? [503, { detail: 'Nu niet.' }] : [201, { id: 'uitje' }];
    });
    const wrapper = await submitting();
    await send('Indienen');
    await close('Indienen');
    await back(LIST);
    expect(document.title).toBe('Aanvragen - Grip');
    await back(DRAFT_PAGE);
    await press(wrapper, 'Ga verder met indienen');
    failing = false;
    await send('Indienen');

    expect(writes(all)[1]).toEqual(writes(all)[0]);
  });

  it('says on the list that a form is not finished, and leads back to it', async () => {
    const of = world({ who: TEAM, drafts: [DRAFT] });
    grip(of, ({ method }) => (method === 'POST' ? [503, { detail: 'Nu niet.' }] : undefined));
    const wrapper = await submitting();
    await send('Indienen');
    await close('Indienen');
    await back(LIST);
    expect(texts(wrapper)).toContain('Bij een concept is nog niet alles bewaard of ingediend');
    await press(wrapper, 'Ga terug');

    expect(location.search).toBe(DRAFT_PAGE);
    expect(has(wrapper, 'Ga verder met indienen')).toBe(true);
  });

  it('does not sign out from another view', async () => {
    let out = false;
    const of = world({ who: TEAM, drafts: [DRAFT] });
    grip(of, ({ method }) => {
      if (method === 'POST') return [503, { detail: 'Nu niet.' }];
      return out ? [401, { detail: 'Je bent niet ingelogd.' }] : undefined;
    });
    const wrapper = await submitting();
    await send('Indienen');
    await close('Indienen');
    out = true;
    await back(LIST);
    signal('iets');
    await settle();

    expect(wrapper.find('nldd-tab-bar').exists()).toBe(true);
  });
});

describe('a session that ended while a form is kept', () => {
  function answers(of: ReturnType<typeof world>, lost: string): void {
    grip(of, ({ method, path }) => {
      if (path.endsWith(lost)) return [401, { detail: 'Je bent niet ingelogd.' }];
      return method === 'POST' ? [503, { detail: 'Nu niet.' }] : undefined;
    });
  }

  it('does not sign out from removing the draft', async () => {
    const of = world({ who: TEAM, drafts: [DRAFT] });
    grip(of, ({ method }) => {
      if (method === 'DELETE') return [401, {}];
      return method === 'POST' ? [503, { detail: 'Nu niet.' }] : undefined;
    });
    const wrapper = await submitting();
    await send('Indienen');
    await close('Indienen');
    await press(wrapper, 'Concept verwijderen');
    await press(dialog(), 'Verwijder');

    expect(has(wrapper, 'Ga verder met indienen')).toBe(true);
    expect(texts(wrapper).join()).toContain('niet meer ingelogd');
  });

  it('does not sign out from withdrawing', async () => {
    answers(world({ requests: [expense({ aanvrager: 'bo' })] }), '/intrekkingen');
    const wrapper = await approve();
    await send('Goedkeuren');
    await close('Goedkeuren');
    await press(wrapper, 'Trek in');
    await press(dialog(), 'Trek in');

    expect(has(wrapper, 'Ga verder')).toBe(true);
    expect(texts(wrapper).join()).toContain('niet meer ingelogd');
  });
});

describe('what a request shows', () => {
  it('offers four actions in groups of at most three', async () => {
    grip(world({ requests: [expense({ aanvrager: 'bo' })] }));
    const wrapper = await visit(PAGE);
    const groups = wrapper.findAll('nldd-button-group').map((group) => group.findAll('nldd-button').length);

    expect(groups).toEqual([3, 1]);
  });

  it('names the budget line and the assignment', async () => {
    grip(
      world({
        requests: [
          expense({
            begrotingsregel: 'o',
            begrotingsregel_naam: 'Onderzoek',
            betaald_uit: 'b',
            betaald_uit_naam: 'Beheer',
          }),
        ],
      }),
    );
    const shown = rows(await visit(PAGE));

    expect([shown['Begrotingsregel'], shown['Betaald uit']]).toEqual(['Onderzoek', 'Beheer']);
  });

  it('says that there is no budget line or assignment', async () => {
    const none = {
      begrotingsregel: null,
      begrotingsregel_naam: null,
      betaald_uit: null,
      betaald_uit_naam: null,
    };
    grip(world({ requests: [expense(none)] }));
    const shown = rows(await visit(PAGE));

    expect([shown['Begrotingsregel'], shown['Betaald uit']]).toEqual(['Geen begrotingsregel', 'Niet uit een opdracht']);
  });

  it('has no row for what this reader may not read', async () => {
    grip(
      world({
        requests: [expense({ aanvrager_naam: undefined, opdrachtnemer: undefined })],
      }),
    );
    const labels = Object.keys(rows(await visit(PAGE)));

    for (const label of ['Begrotingsregel', 'Betaald uit', 'Gevraagd door', 'Bij wie']) {
      expect(labels).not.toContain(label);
    }
  });

  it('has no empty row for no name, and says so of an erased one', async () => {
    grip(
      world({
        requests: [
          expense({
            aanvrager_naam: null,
            ten_gunste_van: null,
            ten_gunste_van_naam: null,
            opdrachtnemer: 'leverancier',
            opdrachtnemer_naam: null,
            beslisser_naam: null,
          }),
        ],
      }),
    );
    const shown = rows(await visit(PAGE));

    expect(shown['Gevraagd door']).toBe('Zonder naam');
    expect(shown['Bij wie']).toBe('Zonder naam');
    expect(shown['Stand']).toBe('Wacht op besluit van Zonder naam');
    expect(Object.keys(shown)).not.toContain('Voor');
  });

  it('offers no decision on an amount that is not shown, and says why', async () => {
    grip(world({ requests: [expense({ bedrag: undefined })] }));
    const wrapper = await visit(PAGE);

    expect(has(wrapper, 'Keur goed')).toBe(false);
    expect(has(wrapper, 'Wijs af')).toBe(false);
    expect(texts(wrapper)).toContain('Je kunt niet goedkeuren of afwijzen, want je mag het bedrag niet zien');
  });

  it('tells who was assigned and lost the mandate, before anything is typed', async () => {
    grip(
      world({
        requests: [expense({ bevoegden: [{ persoon: 'jan', mandaat: 'm' }] })],
      }),
    );
    const wrapper = await visit(PAGE);

    expect([has(wrapper, 'Keur goed'), has(wrapper, 'Wijs af')]).toEqual([false, false]);
    expect(texts(wrapper)).toContain('Je hebt geen mandaat meer voor dit bedrag');
  });

  it('keeps the capitals of a name', async () => {
    const of = world({ requests: [expense()] });
    grip(of, ({ method }) => {
      if (method !== 'POST') return undefined;
      of.requests = [decided('goedgekeurd')];
      return [409, { detail: 'Er is al besloten.' }];
    });
    await approve();
    await send('Goedkeuren');

    expect(panel('Goedkeuren').find('nldd-banner').attributes('text')).toBe(
      'Intussen is dit: goedgekeurd door Jan Teamlid op 1 maart 2027.',
    );
  });
});

describe('a draft of someone', () => {
  it('gives the day in the time zone of the reader', async () => {
    vi.stubEnv('TZ', 'Pacific/Auckland');
    grip(world({ drafts: [{ ...DRAFT, aangemaakt_op: '2027-02-01T20:00:00Z' }] }));
    const wrapper = await visit(LIST);
    vi.unstubAllEnvs();

    expect(wrapper.text()).toContain('op 2 februari 2027');
  });
});

describe('submitting without seeing every budget line', () => {
  const member = (budgetinzage: string) => ({
    ...TEAM,
    rollen: TEAM.rollen.map((role) => ({ ...role, budgetinzage })),
  });
  const WARNING = 'Gaat deze uitgave over een functie';

  it.each([
    ['zonder_functieregels', true],
    ['alleen_totalen', true],
    ['alles', false],
  ])('with %s says so: %s', async (level, said) => {
    grip(world({ who: member(level), drafts: [DRAFT] }));
    await submitting();

    expect(panel('Indienen').html().includes(WARNING)).toBe(said);
  });
});

describe('the shared explanation and sending', () => {
  const posts = (all: Sent[]) => writes(all).filter((one) => one.path === '/aanvragen');
  const stuck = { ...DRAFT, vastgezet: true };
  const readonly = (wrapper: Screen) => wrapper.find('nldd-rich-text-editor').attributes('readonly') !== undefined;
  const failure = () => panel('Indienen').find('nldd-banner[variant="critical"]').attributes('text');

  it('does not send while what was typed is not stored, and keeps the form', async () => {
    const of = world({ who: TEAM, drafts: [DRAFT] });
    of.text.unreachable = true;
    const all = grip(of, ({ method }) => (method === 'POST' ? [201, { id: 'uitje' }] : undefined));
    const wrapper = await submitting();
    await send('Indienen');

    expect(posts(all)).toEqual([]);
    expect(failure()).toBe(
      'De toelichting is nog niet bewaard. Controleer je verbinding en probeer het dan opnieuw.',
    );
    await close('Indienen');
    expect(has(wrapper, 'Ga verder met indienen')).toBe(true);
  });

  it('keeps a form with an unknown outcome when the text was fixed and nothing is recorded', async () => {
    const of = world({ who: TEAM, drafts: [DRAFT] });
    let failing = true;
    const all = grip(of, ({ method }) => {
      if (method !== 'POST') return undefined;
      if (!failing) return [201, { id: 'uitje' }];
      of.text.end(4409);
      of.drafts = [stuck];
      return [503, { detail: 'Nu niet.' }];
    });
    await submitting();
    await send('Indienen');

    expect(location.search).toBe(`${LIST}&concept=uitje`);
    expect(panel('Indienen').element.hasAttribute('open')).toBe(true);
    failing = false;
    await send('Indienen');
    expect(posts(all)[1]).toEqual(posts(all)[0]);
  });

  it('is not led anywhere when the text is fixed before the answer comes', async () => {
    const of = world({ who: TEAM, drafts: [DRAFT] });
    const answer = held();
    grip(of, ({ method }) => {
      if (method !== 'POST') return undefined;
      return answer.wait.then((): Reply => [201, { id: 'uitje' }]);
    });
    const wrapper = await submitting();
    await send('Indienen');
    of.text.end(4409);
    await settle();
    expect(location.search).toBe(`${LIST}&concept=uitje`);
    of.drafts = [];
    of.requests = [expense({ claim: 'uitje', wacht_op_jou: false })];
    answer.release();
    await settle();

    expect(announced(wrapper)).toContain('De aanvraag is ingediend');
    expect(texts(wrapper)).not.toContain('Deze aanvraag is al ingediend');
  });

  it('can be typed in again when the server gives the text back after a refusal', async () => {
    const of = world({ who: TEAM, drafts: [{ ...DRAFT, vastgezet: false }] });
    grip(of, ({ method }) => {
      if (method !== 'POST') return undefined;
      of.text.end(4409);
      return [409, { detail: 'Dit kan niet.' }];
    });
    const wrapper = await submitting();
    await send('Indienen');

    expect(of.text.sockets).toHaveLength(2);
    expect(readonly(wrapper)).toBe(false);
    expect(has(wrapper, 'Concept verwijderen')).toBe(true);
  });

  it('says of a fixed draft without a request that it was not finished, and submits it again', async () => {
    const of = world({ who: TEAM, drafts: [stuck] });
    of.text.silent = true;
    const all = grip(of, ({ method }) => (method === 'POST' ? [201, { id: 'uitje' }] : undefined));
    const wrapper = await visit(DRAFT_PAGE);
    of.text.sockets[0]?.end(4409);
    await settle();

    expect(texts(wrapper)).toContain('Het indienen is niet afgerond');
    expect(readonly(wrapper)).toBe(true);
    expect(has(wrapper, 'Concept verwijderen')).toBe(false);
    await press(wrapper, 'Dien opnieuw in');
    await type('Bedrag', '10');
    await choose('Waar hoort dit bij?', 'geen');
    await send('Indienen');
    expect(posts(all)).toHaveLength(1);
  });

  it('stops waiting for a text that does not answer any more', async () => {
    const of = world({ who: TEAM, drafts: [DRAFT] });
    const all = grip(of, ({ method }) => (method === 'POST' ? [201, { id: 'uitje' }] : undefined));
    await submitting();
    of.text.end(4403);
    await send('Indienen');
    await vi.advanceTimersByTimeAsync(10_000);
    await settle();

    expect(posts(all)).toEqual([]);
    expect(failure()).toContain('nog niet bewaard');
  });
});

describe('words that were not stored', () => {
  const editor = (wrapper: Screen) => wrapper.find('nldd-rich-text-editor');

  async function typing(of: ReturnType<typeof world>): Promise<Screen> {
    grip(of);
    const wrapper = await visit(DRAFT_PAGE);
    // The server stores nothing from here on.
    of.text.take = () => undefined;
    const element = editor(wrapper).element as HTMLElement & { value: string };
    element.value = 'Nog niet bewaard';
    element.dispatchEvent(new CustomEvent('input', { detail: { value: element.value } }));
    await settle();
    return wrapper;
  }

  it('stay on the screen when a colleague submitted the draft, with the way to the request', async () => {
    const of = world({ who: TEAM, drafts: [DRAFT] });
    const wrapper = await typing(of);
    of.drafts = [];
    of.requests = [expense({ claim: 'uitje', wacht_op_jou: false })];
    of.text.end(4409);
    await settle();

    expect(location.search).toBe(`${LIST}&concept=uitje`);
    expect((editor(wrapper).element as HTMLElement & { value: string }).value).toBe('Nog niet bewaard');
    await press(wrapper, 'Naar de aanvraag');
    expect(location.search).toBe(`${LIST}&aanvraag=uitje`);
  });

  it('stay on the screen when the draft is thrown away', async () => {
    const of = world({ who: TEAM, drafts: [DRAFT] });
    const wrapper = await typing(of);
    of.drafts = [];
    of.text.end(4404);
    await settle();
    signal('iets');
    await settle();

    expect(texts(wrapper)).toContain('Dit concept is er niet meer');
    expect(editor(wrapper).exists()).toBe(true);
  });

  it('do not hold a text that had stored everything', async () => {
    const of = world({ who: TEAM, drafts: [DRAFT] });
    grip(of);
    const wrapper = await visit(DRAFT_PAGE);
    of.drafts = [];
    of.text.end(4404);
    await settle();

    expect(editor(wrapper).exists()).toBe(false);
  });
});

describe('what Grip decides about a decision', () => {
  const reason = () => panel('Goedkeuren').find('nldd-multi-line-text-field');

  it.each([
    ['there is room', { beschikbaar: 500_00, redenen: [] }],
    ['there is a shortfall', { tekort: 3_00, redenen: [] }],
  ])('lets a reason be added after a refusal when %s', async (_what, budget) => {
    let needed = true;
    const all = grip(world({ requests: [expense()], budget }), ({ method }) => {
      if (method !== 'POST') return undefined;
      return needed ? [400, { detail: 'Vul de reden van het tekort in.' }] : [201, { id: 'x' }];
    });
    await approve();
    await send('Goedkeuren');
    reason().element.dispatchEvent(new CustomEvent('input', { detail: { value: 'Kan niet wachten' } }));
    needed = false;
    await send('Goedkeuren');

    expect(writes(all).map((one) => one.body.reden_tekst)).toEqual([null, 'Kan niet wachten']);
  });

  it('shows why a rejection is refused', async () => {
    grip(world({ requests: [expense()] }), ({ method }) =>
      method === 'POST' ? [400, { detail: 'De uitgave is intussen gegund.' }] : undefined,
    );
    const wrapper = await visit(PAGE);
    await press(wrapper, 'Wijs af');
    panel('Afwijzen')
      .find('nldd-multi-line-text-field')
      .element.dispatchEvent(new CustomEvent('input', { detail: { value: 'Te duur' } }));
    await send('Afwijzen');

    expect(panel('Afwijzen').find('nldd-banner[variant="critical"]').attributes('text')).toBe(
      'De uitgave is intussen gegund.',
    );
  });
});
