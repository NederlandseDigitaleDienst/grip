import { describe, expect, it, vi } from 'vitest';

import { heavierBases } from './basis';
import { field, held, page, prepare, press, type Reply, settle, type, writes } from './claimSheetHarness';
import { euros } from './format';
import {
  announced,
  decided,
  dialog,
  DRAFT,
  expense,
  grip,
  has,
  heading,
  panel,
  send,
  TEAM,
  visit,
  world,
} from './requestHarness';
import { signal } from './signalHarness';

// The shared explanation has tests of its own.
prepare();

const LIST = '?jaar=2027&deel=aanvragen';
const DRAFT_PAGE = `${LIST}&concept=uitje`;
const PAGE = `${LIST}&aanvraag=reis`;
const titles = (wrapper: Awaited<ReturnType<typeof visit>>) =>
  wrapper.findAll('nldd-title[heading-level="2"]').map((title) => title.attributes('text'));

async function pick(label: string, value: string): Promise<void> {
  await field(label).find('select').setValue(value);
  await settle();
}

describe('the list of requests', () => {
  it('puts what waits for you on top, with one thing to do', async () => {
    grip(
      world({
        requests: [
          expense(),
          expense({ claim: 'a', stand: 'wacht_op_toewijzing', beslisser: null, omschrijving: 'Stoelen' }),
          expense({ claim: 'b', wacht_op_jou: false, beslisser_naam: 'Jan Teamlid' }),
          decided('afgewezen', { claim: 'c', besluit: { dag: '2027-03-01', beslisser: 'jan', mandaat: 'm', reden_tekst: 'Te duur' } }),
        ],
        drafts: [DRAFT],
      }),
    );
    const wrapper = await visit(LIST);

    expect(titles(wrapper)).toEqual(['Dit wacht op jou', 'Concepten', 'Loopt', 'Afgehandeld']);
    const buttons = wrapper.findAll('nldd-list[accessible-label="Dit wacht op jou"] nldd-button');
    expect(buttons.map((button) => [button.attributes('text'), button.attributes('href')])).toEqual([
      ['Beslis', '?jaar=2027&deel=aanvragen&aanvraag=reis'],
      ['Wijs toe', '?jaar=2027&deel=aanvragen&aanvraag=a'],
    ]);
    expect(wrapper.text()).toContain('Wacht op besluit van Jan Teamlid');
    expect(wrapper.text()).toContain('Afgewezen op 1 maart 2027');
    expect(wrapper.text()).toContain('Reden: Te duur');
    expect(wrapper.find('nldd-list[accessible-label="Concepten"] nldd-list-item').attributes('href')).toBe(
      '?jaar=2027&deel=aanvragen&concept=uitje',
    );
    expect(announced(wrapper)).toBe('De aanvragen zijn opgehaald');
  });

  it('shows who only reads neither drafts nor a way to ask', async () => {
    grip(world({ drafts: null, requests: [decided('goedgekeurd')] }));
    const wrapper = await visit(LIST);

    expect(titles(wrapper)).toEqual(['Afgehandeld']);
    expect(wrapper.text()).toContain('Goedgekeurd door Jan Teamlid op 1 maart 2027');
    expect(has(wrapper, 'Uitgave aanvragen')).toBe(false);
  });

  it('says in one sentence that there is nothing, with the way to start', async () => {
    grip(world({ who: TEAM }));
    const wrapper = await visit(LIST);

    expect(wrapper.find('nldd-inline-dialog').attributes('text')).toBe('Er zijn nog geen aanvragen');
    expect(wrapper.findAll('nldd-button[text="Uitgave aanvragen"]')).toHaveLength(1);
    expect(titles(wrapper)).toEqual([]);
  });

  it('says that someone without a role has none', async () => {
    grip(world(), ({ path }) => (path === '/aanvragen' ? [403, {}] : undefined));
    const wrapper = await visit(LIST);

    expect(wrapper.find('nldd-inline-dialog').attributes('text')).toContain('nog geen rol');
    expect(has(wrapper, 'Uitgave aanvragen')).toBe(false);
  });

  it('is read again when something was recorded', async () => {
    const of = world();
    grip(of);
    const wrapper = await visit(LIST);
    of.requests = [expense()];
    signal('iets');
    await settle();

    expect(titles(wrapper)).toEqual(['Dit wacht op jou']);
    expect(announced(wrapper)).toBe('De aanvragen zijn bijgewerkt');
  });
});

describe('a claim that was approved', () => {
  it('can still get what is heavier than an approval', () => {
    expect(heavierBases('goedkeuring').map((basis) => basis.value)).toEqual([
      'toezegging',
      'aanvaarde_offerte',
      'opdrachtbrief',
    ]);
  });
});

describe('a new draft', () => {
  async function ask(wrapper: Awaited<ReturnType<typeof visit>>, value: string): Promise<void> {
    await press(wrapper, 'Uitgave aanvragen');
    await type('Waar is het voor?', value);
    await send('Uitgave aanvragen');
  }

  it('asks only what it is for, and opens the draft', async () => {
    const of = world({ who: TEAM });
    const all = grip(of, ({ method, path, body }) => {
      if (method !== 'POST' || path !== '/concepten') return undefined;
      of.drafts = [{ ...DRAFT, omschrijving: body.omschrijving as string }];
      return [201, { id: 'uitje' }];
    });
    const wrapper = await visit(LIST);
    await ask(wrapper, '  Café "De Hoek" <b>**één**</b>  ');

    expect(writes(all).map((sent) => sent.body)).toEqual([{ omschrijving: 'Café "De Hoek" <b>**één**</b>' }]);
    expect(location.search).toBe(DRAFT_PAGE);
    // As text, so nothing in it is read as markup.
    expect(heading(wrapper)).toBe('Café "De Hoek" <b>**één**</b>');
    expect(wrapper.find('h1 b').exists()).toBe(false);
    expect(document.title).toBe('Café "De Hoek" <b>**één**</b> - Grip');
  });

  it('asks for a description', async () => {
    const all = grip(world());
    const wrapper = await visit(LIST);
    await ask(wrapper, '   ');

    expect(panel('Uitgave aanvragen').text()).toContain('Vul in waar het voor is.');
    expect(writes(all)).toEqual([]);
  });

  it('is sent again with the same key after an unknown outcome', async () => {
    let failing = true;
    const all = grip(world(), ({ method }) => {
      if (method !== 'POST') return undefined;
      return failing ? [503, { detail: 'Grip is nu niet bereikbaar.' }] : [201, { id: 'uitje' }];
    });
    const wrapper = await visit(LIST);
    await ask(wrapper, 'Hotel');
    expect(has(panel('Uitgave aanvragen'), 'Probeer opnieuw')).toBe(true);
    failing = false;
    await send('Uitgave aanvragen');

    expect(writes(all)[1]).toEqual(writes(all)[0]);
    expect(location.search).toBe(DRAFT_PAGE);
  });
});

describe('a draft', () => {
  const draft = () => world({ who: TEAM, drafts: [DRAFT] });

  it('can be removed after a question', async () => {
    const of = draft();
    const all = grip(of, ({ method }) => {
      if (method !== 'DELETE') return undefined;
      of.drafts = [];
      return [204];
    });
    const wrapper = await visit(DRAFT_PAGE);
    await press(wrapper, 'Concept verwijderen');
    expect(dialog().attributes('open')).toBeDefined();

    await press(dialog(), 'Bewaar het concept');
    expect(all.filter((sent) => sent.method === 'DELETE')).toEqual([]);

    await press(wrapper, 'Concept verwijderen');
    await press(dialog(), 'Verwijder');
    expect(all.filter((sent) => sent.method === 'DELETE').map((sent) => sent.path)).toEqual(['/concepten/uitje']);
    expect(location.search).toBe(LIST);
    expect(announced(wrapper)).toContain('Het concept is verwijderd');
  });

  it('counts as removed when it was gone after an unknown outcome', async () => {
    let tries = 0;
    const all = grip(draft(), ({ method }) => {
      if (method !== 'DELETE') return undefined;
      return ++tries === 1 ? [503, { detail: 'Nu niet.' }] : [404, {}];
    });
    const wrapper = await visit(DRAFT_PAGE);
    await press(wrapper, 'Concept verwijderen');
    await press(dialog(), 'Verwijder');
    expect(wrapper.find('nldd-banner[variant="critical"]').attributes('text')).toBe('Nu niet.');

    await press(wrapper, 'Concept verwijderen');
    await press(dialog(), 'Verwijder');
    const sent = all.filter((one) => one.method === 'DELETE');
    expect(sent[1]?.key).toBe(sent[0]?.key);
    expect(wrapper.find('h1').exists()).toBe(false);
  });

  it('shows the request when a colleague submitted it', async () => {
    const of = draft();
    grip(of);
    const wrapper = await visit(DRAFT_PAGE);
    of.drafts = [];
    of.requests = [expense({ claim: 'uitje', omschrijving: DRAFT.omschrijving, wacht_op_jou: false })];
    of.text.end(4409);
    await settle();

    expect(location.search).toBe(`${LIST}&aanvraag=uitje`);
    expect(announced(wrapper)).toContain('Deze aanvraag is al ingediend');
  });

  it('says that it is gone', async () => {
    grip(world({ who: TEAM }));
    const wrapper = await visit(DRAFT_PAGE);

    expect(wrapper.find('nldd-inline-dialog').attributes('text')).toBe('Dit concept is er niet meer');
    expect(has(wrapper, 'Indienen')).toBe(false);
  });

  it('is not for who may not ask', async () => {
    grip(world(), ({ path }) => (path.startsWith('/concepten') ? [403, {}] : undefined));
    const wrapper = await visit(DRAFT_PAGE);

    expect(wrapper.find('nldd-inline-dialog').attributes('text')).toBe('Dit concept is voor jou niet te zien.');
    expect(has(wrapper, 'Indienen')).toBe(false);
  });
});

describe('submitting', () => {
  const draft = () => world({ who: TEAM, drafts: [DRAFT] });

  async function open(): Promise<Awaited<ReturnType<typeof visit>>> {
    const wrapper = await visit(DRAFT_PAGE);
    await press(wrapper, 'Indienen');
    return wrapper;
  }

  it('asks an amount and a budget line, and says that the text is fixed then', async () => {
    const all = grip(draft());
    await open();
    await send('Indienen');

    expect(panel('Indienen').text()).toContain('Na het indienen kun je de tekst niet meer aanpassen.');
    expect(panel('Indienen').text()).toContain('Vul een bedrag in');
    expect(panel('Indienen').text()).toContain('Kies een begrotingsregel');
    expect(writes(all)).toEqual([]);
  });

  it('sends what is not known as nothing', async () => {
    const all = grip(draft(), ({ method }) => (method === 'POST' ? [201, { id: 'uitje' }] : undefined));
    await open();
    await type('Bedrag', ' € 1.250,50 ');
    await pick('Waar hoort dit bij?', 'geen');
    await send('Indienen');

    expect(writes(all).map((sent) => [sent.path, sent.body])).toEqual([
      [
        '/aanvragen',
        {
          concept: 'uitje',
          begrotingsjaar: 2027,
          schatting: 125050,
          opdrachtnemer: null,
          begrotingsregel: null,
          betaald_uit: null,
          ten_gunste_van: null,
        },
      ],
    ]);
    expect(location.search).toBe(`${LIST}&aanvraag=uitje`);
  });

  it('sends what was chosen, and asks the lines of the chosen year', async () => {
    const all = grip(draft(), ({ method }) => (method === 'POST' ? [201, { id: 'uitje' }] : undefined));
    await open();
    await pick('Waar hoort dit bij?', 'onderzoek');
    await pick('Begrotingsjaar', '2028');
    expect(all.map((sent) => sent.path)).toContain('/begrotingen/2028/planning');
    expect((field('Waar hoort dit bij?').find('select').element as HTMLSelectElement).value).toBe('');

    await type('Bedrag', '10');
    await pick('Bij wie?', 'leverancier');
    await pick('Waar hoort dit bij?', 'ontwerper');
    await pick('Betaald uit een opdracht', 'beheer');
    await pick('Is dit voor één collega, zoals een reis?', 'jan');
    await send('Indienen');

    expect(writes(all)[0]?.body).toEqual({
      concept: 'uitje',
      begrotingsjaar: 2028,
      schatting: 1000,
      opdrachtnemer: 'leverancier',
      begrotingsregel: 'ontwerper',
      betaald_uit: 'beheer',
      ten_gunste_van: 'jan',
    });
  });

  it('keeps what was filled in after a refusal and when the panel closes', async () => {
    grip(draft(), ({ method }) => (method === 'POST' ? [400, { detail: 'Dit kan niet.' }] : undefined));
    const wrapper = await open();
    await type('Bedrag', '10');
    await pick('Waar hoort dit bij?', 'geen');
    await send('Indienen');
    expect(panel('Indienen').find('nldd-banner').attributes('text')).toBe('Dit kan niet.');

    panel('Indienen').element.dispatchEvent(new CustomEvent('close'));
    await settle();
    expect(wrapper.find('nldd-banner[variant="warning"]').attributes('text')).toBe('De aanvraag is nog niet ingediend.');
    expect(field('Bedrag').find('nldd-text-field').attributes('value')).toBe('10');
  });

  it('sends the same again after an unknown outcome', async () => {
    let failing = true;
    const all = grip(draft(), ({ method }) => {
      if (method !== 'POST') return undefined;
      return failing ? [503, { detail: 'Nu niet.' }] : [201, { id: 'uitje' }];
    });
    await open();
    await type('Bedrag', '10');
    await pick('Waar hoort dit bij?', 'geen');
    await send('Indienen');
    expect(field('Bedrag').find('nldd-text-field').attributes('readonly')).toBeDefined();

    failing = false;
    await send('Indienen');
    expect(writes(all)[1]).toEqual(writes(all)[0]);
  });
});

describe('one request', () => {
  it('shows the explanation as markdown that cannot be changed', async () => {
    grip(world({ requests: [expense({ toelichting_tekst: '[klik](javascript:alert(1)) <img src=x>' })] }));
    const wrapper = await visit(PAGE);
    const editor = wrapper.find('nldd-rich-text-editor');

    expect(editor.attributes('readonly')).toBeDefined();
    expect((editor.element as unknown as { value: string }).value).toBe('[klik](javascript:alert(1)) <img src=x>');
    expect(wrapper.find('img').exists()).toBe(false);
  });

  it('shows who decides the amount, what is left and two actions', async () => {
    grip(world({ requests: [expense()] }));
    const wrapper = await visit(PAGE);
    const cells = wrapper.findAll('nldd-text-cell').map((cell) => [cell.attributes('overline'), cell.text() || cell.attributes('text')]);

    expect(cells).toContainEqual(['Bedrag', euros(1_250_50)]);
    expect(cells).toContainEqual(['Bij wie', 'Nog niet bekend']);
    expect(cells).toContainEqual(['Beschikbaar in 2027, met deze aanvraag meegeteld', euros(500_00)]);
    expect([has(wrapper, 'Keur goed'), has(wrapper, 'Wijs af'), has(wrapper, 'Trek in')]).toEqual([true, true, false]);
  });

  it('gives who asked only the way to withdraw', async () => {
    const of = world({ who: TEAM, requests: [expense({ wacht_op_jou: false })] });
    const all = grip(of, ({ method }) => {
      if (method !== 'POST') return undefined;
      of.requests = [];
      return [201, { id: 'x' }];
    });
    const wrapper = await visit(PAGE);
    expect([has(wrapper, 'Keur goed'), has(wrapper, 'Wijs anders toe'), has(wrapper, 'Trek in')]).toEqual([false, false, true]);

    await press(wrapper, 'Trek in');
    await press(dialog(), 'Trek in');
    expect(writes(all).map((sent) => sent.path)).toEqual(['/aanvragen/reis/intrekkingen']);
    expect(announced(wrapper)).toContain('De aanvraag is ingetrokken');
  });

  it('gives nothing to do after the decision', async () => {
    grip(world({ who: TEAM, requests: [decided('goedgekeurd')] }));
    const wrapper = await visit(PAGE);

    expect(wrapper.find('nldd-button-group').exists()).toBe(false);
  });

  it('is assigned by the administrator', async () => {
    const waiting = expense({ stand: 'wacht_op_toewijzing', beslisser: null });
    const of = world({ requests: [waiting] });
    const all = grip(of, ({ method }) => {
      if (method !== 'POST') return undefined;
      of.requests = [expense()];
      return [201, { id: 'x' }];
    });
    const wrapper = await visit(PAGE);
    await press(wrapper, 'Wijs toe');
    await send('Toewijzen');
    expect(panel('Toewijzen').text()).toContain('Kies wie beslist.');

    await pick('Wie beslist?', 'bo');
    const focus = vi.spyOn(HTMLElement.prototype, 'focus');
    await send('Toewijzen');
    expect(writes(all).map((sent) => [sent.path, sent.body])).toEqual([['/aanvragen/reis/toewijzingen', { beslisser: 'bo' }]]);
    expect(announced(wrapper)).toBe('De aanvraag is toegewezen. Wacht op besluit van Bo Beheer');
    expect(focus.mock.contexts.at(-1)).toBe(wrapper.find('nldd-title').element);
  });

  it('says plainly that nobody has a mandate, with the way to the mandates', async () => {
    grip(world({ requests: [expense({ stand: 'wacht_op_toewijzing', beslisser: null, bevoegden: [] })] }));
    const wrapper = await visit(PAGE);

    const banner = wrapper.find('nldd-banner[variant="warning"]');
    expect(banner.attributes('text')).toBe('Niemand heeft een mandaat voor dit bedrag');
    expect(banner.find('nldd-button').attributes('href')).toBe('?jaar=2027&deel=mandaten');
    expect(has(wrapper, 'Wijs toe')).toBe(false);
  });
});

describe('deciding', () => {
  async function open(action: 'Keur goed' | 'Wijs af') {
    const wrapper = await visit(PAGE);
    await press(wrapper, action);
    return wrapper;
  }
  const reasonField = () => field('Reden van het tekort').find('nldd-multi-line-text-field');

  it('approves the amount on the screen', async () => {
    const of = world({ requests: [expense()] });
    const all = grip(of, ({ method }) => {
      if (method !== 'POST') return undefined;
      of.requests = [decided('goedgekeurd')];
      return [201, { id: 'x' }];
    });
    const wrapper = await open('Keur goed');
    expect(page().text()).not.toContain('Reden van het tekort');
    await send('Goedkeuren');

    expect(writes(all).map((sent) => [sent.path, sent.body])).toEqual([
      ['/aanvragen/reis/goedkeuringen', { mandaat: 'm1', bedrag: 125050, reden_tekst: null }],
    ]);
    expect(announced(wrapper)).toBe('De aanvraag is goedgekeurd. Goedgekeurd door Jan Teamlid op 1 maart 2027');
  });

  it('asks a reason with a shortfall', async () => {
    const all = grip(world({ requests: [expense()], budget: { tekort: 3_00, redenen: [] } }), ({ method }) =>
      method === 'POST' ? [201, { id: 'x' }] : undefined,
    );
    await open('Keur goed');
    expect(panel('Goedkeuren').text()).toContain(`een tekort van ${euros(3_00)}`);
    // Whether one is needed is for Grip to say, so it is also sent without one.
    reasonField().element.dispatchEvent(new CustomEvent('input', { detail: { value: ' Kan niet wachten ' } }));
    await send('Goedkeuren');
    expect(writes(all)[0]?.body.reden_tekst).toBe('Kan niet wachten');
  });

  it('shows at the reason that one is missing, and sends again', async () => {
    const sentence = 'Er is een tekort in dit jaar. Geef een reden bij de goedkeuring. Er is niets vastgelegd.';
    const all = grip(world({ requests: [expense()], budget: { tekort: 3_00, redenen: [] } }), ({ method, body }) => {
      if (method !== 'POST') return undefined;
      return body.reden_tekst ? [201, { id: 'x' }] : [400, { detail: sentence }];
    });
    await open('Keur goed');
    // jsdom gives an element of the design system no focus.
    const focus = vi.spyOn(reasonField().element as HTMLElement, 'focus');
    await send('Goedkeuren');

    expect(field('Reden van het tekort').find('nldd-validation-item').text()).toBe(sentence);
    expect(reasonField().attributes('invalid')).toBeDefined();
    expect(focus).toHaveBeenCalled();
    expect(panel('Goedkeuren').find('nldd-banner[variant="critical"]').exists()).toBe(false);

    reasonField().element.dispatchEvent(new CustomEvent('input', { detail: { value: 'Kan niet wachten' } }));
    await send('Goedkeuren');
    expect(writes(all).map((sent) => sent.body.reden_tekst)).toEqual([null, 'Kan niet wachten']);
  });

  it('shows no list of who may decide as nothing about who may', async () => {
    const hidden = { bevoegden: undefined };
    grip(world({ requests: [expense({ ...hidden, stand: 'wacht_op_toewijzing', beslisser: null })] }));
    const wrapper = await visit(PAGE);

    expect(wrapper.find('h1').text()).toBe('Treinreis');
    expect(wrapper.find('nldd-banner[variant="warning"]').exists()).toBe(false);
    expect(has(wrapper, 'Wijs toe')).toBe(false);
  });

  it('says so in an open assign panel when the list is no longer given', async () => {
    const of = world({ requests: [expense({ stand: 'wacht_op_toewijzing', beslisser: null })] });
    const all = grip(of, ({ method }) => {
      if (method !== 'POST') return undefined;
      of.requests = [expense({ stand: 'wacht_op_toewijzing', beslisser: null, bevoegden: undefined })];
      return [403, { detail: 'Dit mag je niet.' }];
    });
    const wrapper = await visit(PAGE);
    await press(wrapper, 'Wijs toe');
    await pick('Wie beslist?', 'bo');
    await send('Toewijzen');

    expect(panel('Toewijzen').find('nldd-banner[variant="warning"]').attributes('text')).toBe(
      'Je kunt dit niet meer toewijzen.',
    );
    expect(writes(all)).toHaveLength(1);
  });

  it('asks on which mandate when there is a choice', async () => {
    const bevoegden = [
      { persoon: 'bo', mandaat: 'm1', functie_naam: 'Programmamanager' },
      { persoon: 'bo', mandaat: 'm2' },
    ];
    const all = grip(world({ requests: [expense({ bevoegden })] }), ({ method }) =>
      method === 'POST' ? [201, { id: 'x' }] : undefined,
    );
    await open('Keur goed');
    expect(field('Op welk mandaat?').findAll('option').map((option) => option.text())).toEqual([
      'Kies een mandaat',
      'Programmamanager',
      'Mandaat 2',
    ]);
    await send('Goedkeuren');
    expect(writes(all)).toEqual([]);
    await pick('Op welk mandaat?', 'm2');
    await send('Goedkeuren');
    expect(writes(all)[0]?.body.mandaat).toBe('m2');
  });

  it('rejects with a reason', async () => {
    const all = grip(world({ requests: [expense()] }), ({ method }) => (method === 'POST' ? [201, { id: 'x' }] : undefined));
    await open('Wijs af');
    await send('Afwijzen');
    expect(panel('Afwijzen').text()).toContain('Vul de reden in.');

    await type('Waarom wijs je het af?', 'Te duur');
    await send('Afwijzen');
    expect(writes(all).map((sent) => [sent.path, sent.body])).toEqual([
      ['/aanvragen/reis/afwijzingen', { mandaat: 'm1', reden_tekst: 'Te duur' }],
    ]);
  });

  it.each([400, 409])('reads again when the amount changed, answered with %i', async (status) => {
    const of = world({ requests: [expense()] });
    let tries = 0;
    const all = grip(of, ({ method }) => {
      if (method !== 'POST') return undefined;
      if (++tries > 1) return [201, { id: 'x' }];
      of.requests = [expense({ bedrag: 2_000_00 })];
      return [status, { detail: 'Dit kan niet.' }];
    });
    await open('Keur goed');
    await send('Goedkeuren');

    expect(panel('Goedkeuren').text()).toContain(`Bedrag: ${euros(2_000_00)}`);
    const warnings = panel('Goedkeuren').findAll('nldd-banner[variant="warning"]');
    expect(warnings.map((banner) => banner.attributes('text'))).toEqual([
      `Verstuurd is ${euros(1_250_50)}. Het bedrag is nu ${euros(2_000_00)}.`,
    ]);
    await send('Goedkeuren');
    expect(writes(all)[1]?.body.bedrag).toBe(200000);
    expect(writes(all)[1]?.key).not.toBe(writes(all)[0]?.key);
  });

  it.each([400, 409])('says so when another decided first, answered with %i', async (status) => {
    const of = world({ requests: [expense()] });
    grip(of, ({ method }) => {
      if (method !== 'POST') return undefined;
      of.requests = [decided('goedgekeurd')];
      return [status, { detail: 'Er is al besloten.' }];
    });
    const wrapper = await open('Wijs af');
    await type('Waarom wijs je het af?', 'Te duur');
    await send('Afwijzen');

    const banner = panel('Afwijzen').find('nldd-banner');
    expect(banner.attributes('text')).toBe('Intussen is dit: goedgekeurd door Jan Teamlid op 1 maart 2027.');
    expect(panel('Afwijzen').find('form').exists()).toBe(false);
    expect(panel('Afwijzen').text()).toContain('Je schreef: Te duur');
    expect(has(wrapper, 'Keur goed')).toBe(false);
  });

  it('stops offering to go on when the decision came in while the panel was closed', async () => {
    const of = world({ requests: [expense()] });
    grip(of, ({ method }) => (method === 'POST' ? [400, { detail: 'Dit kan niet.' }] : undefined));
    const wrapper = await open('Keur goed');
    await send('Goedkeuren');
    panel('Goedkeuren').element.dispatchEvent(new CustomEvent('close'));
    await settle();
    expect(has(wrapper, 'Ga verder')).toBe(true);
    of.requests = [decided('goedgekeurd')];
    signal('iets');
    await settle();

    expect(has(wrapper, 'Ga verder')).toBe(false);
  });

  it('shows why someone without permission is refused', async () => {
    grip(world({ requests: [expense()] }), ({ method }) =>
      method === 'POST' ? [403, { detail: 'Dit mag je niet zien of doen.' }] : undefined,
    );
    await open('Keur goed');
    await send('Goedkeuren');

    expect(panel('Goedkeuren').find('nldd-banner[variant="critical"]').attributes('text')).toBe(
      'Dit mag je niet zien of doen.',
    );
  });

  it('sends the same amount again after an unknown outcome, also when it changed since', async () => {
    const of = world({ requests: [expense()] });
    let failing = true;
    const all = grip(of, ({ method }) => {
      if (method !== 'POST') return undefined;
      return failing ? [503, { detail: 'Nu niet.' }] : [201, { id: 'x' }];
    });
    const wrapper = await open('Keur goed');
    await send('Goedkeuren');
    expect(has(panel('Goedkeuren'), 'Probeer opnieuw')).toBe(true);

    panel('Goedkeuren').element.dispatchEvent(new CustomEvent('close'));
    of.requests = [expense({ bedrag: 1 })];
    signal('iets');
    await settle();
    await press(wrapper, 'Ga verder');
    failing = false;
    await send('Goedkeuren');

    expect(writes(all)[1]).toEqual(writes(all)[0]);
  });

  it('keeps a reason that is being typed while something else is recorded', async () => {
    const of = world({ requests: [expense()] });
    const all = grip(of);
    await open('Wijs af');
    await type('Waarom wijs je het af?', 'Te du');
    const read = all.length;
    signal('iets');
    await settle();

    // Nothing is read behind the panel.
    expect(all.length).toBe(read);
    expect(field('Waarom wijs je het af?').find('nldd-multi-line-text-field').attributes('value')).toBe('Te du');
  });

  it('cannot be sent twice while it is on its way', async () => {
    const answer = held();
    const all = grip(world({ requests: [expense()] }), ({ method }) =>
      method === 'POST' ? answer.wait.then((): Reply => [201, { id: 'x' }]) : undefined,
    );
    await open('Keur goed');
    await send('Goedkeuren');
    await send('Goedkeuren');
    answer.release();
    await settle();

    expect(writes(all)).toHaveLength(1);
  });
});

describe('the whole way', () => {
  it('goes from a draft to an approval', async () => {
    const of = world({ who: TEAM, drafts: [DRAFT] });
    const all = grip(of, ({ method, path, body }) => {
      if (method !== 'POST') return undefined;
      if (path === '/aanvragen') {
        of.drafts = [];
        of.requests = [
          expense({ claim: 'uitje', omschrijving: DRAFT.omschrijving, bedrag: body.schatting as number, stand: 'wacht_op_toewijzing', beslisser: null, wacht_op_jou: false }),
        ];
      }
      return [201, { id: 'uitje' }];
    });
    const wrapper = await visit(DRAFT_PAGE);
    await press(wrapper, 'Indienen');
    await type('Bedrag', '100');
    await pick('Waar hoort dit bij?', 'geen');
    await send('Indienen');

    expect(announced(wrapper)).toBe('De aanvraag is ingediend');
    expect(wrapper.text()).toContain('Wacht op toewijzing');
    expect(has(wrapper, 'Trek in')).toBe(true);
    expect(writes(all)).toHaveLength(1);
  });
});
