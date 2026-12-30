import { describe, expect, it } from 'vitest';

import {
  api,
  type Answering,
  field,
  kinds,
  page,
  prepare,
  press,
  type Reply,
  screen,
  settle,
  submit,
  type,
  writes,
} from './claimSheetHarness';

prepare();

const line = (id: string, activiteit: string) => ({
  begrotingsregel: id,
  omschrijving: `Regel ${id}`,
  activiteit,
  functie: false,
  reden: null,
  huidig: 1_00,
});

const planning = (regels: unknown[], extra: Record<string, unknown> = {}) => ({
  regels,
  activiteiten: regels.length ? [{ activiteit: 'a' }] : [],
  functieregels_totaal: [],
  functieregels_afgeschermd: false,
  ...extra,
});

const GRANT = { toekenning: 'T', incidenteel: false, einddatum: null, telt_mee: true };

function planned(answer: unknown, answering: Answering = () => undefined, grants: unknown[] = []) {
  return api(async (sent) => {
    const given = await answering(sent);
    if (given) return given;
    if (sent.path.endsWith('/toekenningen')) return [200, grants];
    return sent.path.endsWith('/planning') ? [200, answer] : undefined;
  });
}

async function open() {
  history.replaceState(null, '', '?jaar=2027&deel=planning');
  return screen();
}

const sheet = () => page().find('nldd-sheet[accessible-label="Regel toevoegen in 2027"]');
const isOpen = () => sheet().attributes('open') !== undefined;
async function close(): Promise<void> {
  sheet().element.dispatchEvent(new CustomEvent('close'));
  await settle();
}
const primary = (wrapper: Awaited<ReturnType<typeof open>>) =>
  wrapper.findAll('nldd-button[appearance="primary"]').map((one) => one.attributes('text'));

async function isFunction(value: 'ja' | 'nee'): Promise<void> {
  sheet()
    .find('nldd-radio-button-group[name="functie"]')
    .element.dispatchEvent(new CustomEvent('change', { detail: { value } }));
  await settle();
}

async function fillLine(): Promise<void> {
  await type('Naam', ' Hosting “Überhaupt” ');
  await isFunction('nee');
  await type('Bedrag in 2027', '1.250,05');
  await type('Bron', 'Verzonnen voorstel');
}

describe('adding a budget line', () => {
  it('is the second step when there is a grant and no line yet', async () => {
    planned(planning([], { verschil_met_budget: 5_00 }), undefined, [GRANT]);
    const wrapper = await open();

    expect(primary(wrapper)).toEqual(['Regel toevoegen']);
    expect(wrapper.find('nldd-inline-dialog').attributes('supporting-text')).toBe(
      'De tweede stap is het budget verdelen over begrotingsregels.',
    );
  });

  it.each([
    ['an indicative grant', 'Voor 2027 is nog geen planning vastgelegd', {}],
    ['a grant of zero', 'Voor 2027 is nog geen planning vastgelegd', { bedrag: 0 }],
  ])('is the second step with %s, which leaves no difference with the budget', async (_case, text, amounts) => {
    planned(planning([], { verschil_met_budget: 0 }), undefined, [{ ...GRANT, ...amounts }]);
    const wrapper = await open();

    expect(primary(wrapper)).toEqual(['Regel toevoegen']);
    expect(wrapper.find('nldd-inline-dialog').attributes('text')).toBe(text);
    expect(wrapper.find('nldd-button[text="Naar het overzicht"]').exists()).toBe(false);
  });

  it('sends to the grant first in a year without one that counts', async () => {
    planned(planning([]), undefined, [{ ...GRANT, telt_mee: false }]);
    const wrapper = await open();

    expect(primary(wrapper)).toEqual(['Naar het overzicht']);
    expect(wrapper.findAll('nldd-button[text="Regel toevoegen"]')).toHaveLength(1);
  });

  it('still sends to the grant first when something was claimed without one', async () => {
    planned(planning([], { geclaimd_zonder_regel: 5_00 }));
    const wrapper = await open();

    expect(primary(wrapper)).toEqual(['Naar het overzicht']);
    expect(wrapper.find('nldd-inline-dialog').attributes('text')).toBe('Nog geen toekenning');
    expect(wrapper.findAll('nldd-button[text="Regel toevoegen"]')).toHaveLength(1);
  });

  it('keeps changing a line as the one primary action when there are lines', async () => {
    planned(planning([line('A', 'a')]));
    const wrapper = await open();

    expect(primary(wrapper)).toEqual(['Regel wijzigen']);
    expect(wrapper.find('nldd-button[text="Regel toevoegen"]').attributes('appearance')).toBe('secondary');
  });

  it('is not there for who may not record', async () => {
    planned(planning([], { verschil_met_budget: 5_00 }), ({ path }) => (path === '/personen' ? [403, {}] : undefined));
    const wrapper = await open();

    expect(wrapper.find('nldd-button[text="Regel toevoegen"]').exists()).toBe(false);
    expect(wrapper.find('nldd-inline-dialog').exists()).toBe(false);
  });

  it('records a line with a new activity', async () => {
    const all = planned(planning([], { verschil_met_budget: 5_00 }));
    const wrapper = await open();
    await press(wrapper, 'Regel toevoegen');
    await fillLine();
    await type('Activiteit', ' Beheer ');
    await submit();

    const sent = writes(all);
    expect(sent.map((one) => one.path)).toEqual(['/teksten', '/teksten', '/teksten', '/begrotingsregels']);
    expect(sent[0]?.body).toEqual({ soort: 'begrotingsregel', inhoud: 'Hosting “Überhaupt”' });
    expect(sent[1]?.body).toEqual({ soort: 'activiteit', inhoud: 'Beheer' });
    expect(sent[3]?.body).toEqual({
      begrotingsregel: sent[0]?.key,
      activiteit: sent[1]?.key,
      functie: false,
      jaren: [{ jaar: 2027, bedrag: 1_250_05 }],
      bron: sent[2]?.key,
    });
    expect(isOpen()).toBe(false);
    expect(wrapper.find('nldd-banner[variant="success"]').attributes('text')).toBe('De begrotingsregel is vastgelegd');
  });

  it('records a function on an activity that exists, told apart by its lines', async () => {
    const all = planned(planning([line('A', 'a'), { ...line('B', 'a'), functie: true }, line('C', 'c')]));
    const wrapper = await open();
    await press(wrapper, 'Regel toevoegen');
    expect(field('Activiteit').findAll('option').map((one) => one.text())).toEqual([
      'Kies een activiteit',
      'Een nieuwe activiteit',
      'Die van Regel A, Regel B (functie)',
      'Die van Regel C',
    ]);

    await fillLine();
    await isFunction('ja');
    await field('Activiteit').find('select').setValue('c');
    await submit();

    const sent = writes(all);
    expect(kinds(sent)).toEqual(['teksten', 'teksten', 'begrotingsregels']);
    expect(sent[2]?.body).toMatchObject({ activiteit: 'c', functie: true });
  });

  it('asks for what is missing and records nothing', async () => {
    const all = planned(planning([line('A', 'a')]));
    const wrapper = await open();
    await press(wrapper, 'Regel toevoegen');
    await submit();

    expect(sheet().findAll('[invalid]').map((one) => one.attributes('data-field'))).toEqual([
      'name',
      'activity',
      'function',
      'amount-2027',
      'source',
    ]);
    expect(writes(all)).toEqual([]);
  });

  it('shows why Grip refused, and takes an amount of zero after it', async () => {
    const refusal = 'De planning van dit jaar is al gewijzigd.';
    let first = true;
    const all = planned(planning([line('A', 'a')]), ({ path, method }): Reply | undefined => {
      if (path !== '/begrotingsregels' || method !== 'POST' || !first) return undefined;
      first = false;
      return [409, { detail: refusal }];
    });
    const wrapper = await open();
    await press(wrapper, 'Regel toevoegen');
    await fillLine();
    await field('Activiteit').find('select').setValue('a');
    await submit();
    expect(sheet().find('nldd-banner[variant="critical"]').attributes('text')).toBe(refusal);

    await type('Bedrag in 2027', '0');
    await submit();

    const sent = writes(all);
    expect(sent.at(-1)?.body).toMatchObject({ jaren: [{ jaar: 2027, bedrag: 0 }] });
    expect(sent.at(-1)?.key).not.toBe(sent.at(-3)?.key);
    expect(isOpen()).toBe(false);
  });

  it('sends the same again after an unknown outcome, also when the planning then has the line', async () => {
    let answers = 0;
    let regels: unknown[] = [];
    const all = api((sent) => {
      if (sent.path.endsWith('/toekenningen')) return [200, [GRANT]];
      if (sent.path.endsWith('/planning')) return [200, planning(regels)];
      if (sent.path === '/begrotingsregels' && answers++ === 0) {
        // It was recorded, and the answer got lost.
        regels = [line('A', 'nieuw-kenmerk')];
        return [503, { detail: 'Grip is druk.' }];
      }
      return undefined;
    });
    const wrapper = await open();
    await press(wrapper, 'Regel toevoegen');
    await fillLine();
    await type('Activiteit', 'Beheer');
    await submit();
    await close();
    expect(wrapper.find('nldd-table').exists()).toBe(true);

    await press(wrapper, 'Ga verder met de nieuwe regel');
    expect(sheet().find('select').exists()).toBe(false);
    await submit();

    const sent = writes(all);
    expect(kinds(sent)).toEqual(['teksten', 'teksten', 'teksten', 'begrotingsregels', 'begrotingsregels']);
    expect(sent[4]?.key).toBe(sent[3]?.key);
    expect(sent[4]?.body).toEqual(sent[3]?.body);
    expect(isOpen()).toBe(false);
  });

  it('closes when it is given up after an unknown outcome, and reads the planning again', async () => {
    const all = planned(planning([line('A', 'a')]), ({ path }): Reply | undefined =>
      path === '/begrotingsregels' ? [503, { detail: 'Grip is druk.' }] : undefined,
    );
    const wrapper = await open();
    await press(wrapper, 'Regel toevoegen');
    await fillLine();
    await field('Activiteit').find('select').setValue('a');
    await submit();
    const read = all.length;
    await press(page(), 'Begin opnieuw');

    expect(isOpen()).toBe(false);
    expect(wrapper.find('nldd-banner[variant="warning"]').exists()).toBe(false);
    expect(all.slice(read).map((one) => one.path)).toContain('/begrotingen/2027/planning');
    expect(writes(all.slice(read))).toEqual([]);
  });
});
