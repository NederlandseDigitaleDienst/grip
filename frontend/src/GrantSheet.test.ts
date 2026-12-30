import type { VueWrapper } from '@vue/test-utils';
import { describe, expect, it } from 'vitest';

import {
  api,
  type Answering,
  field,
  kinds,
  locked,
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
import { tabAddress } from './year';

prepare();

/** The API of a year in which nothing is recorded yet. */
function emptyYear(answering: Answering = () => undefined) {
  return api(async (sent) => {
    const answer = await answering(sent);
    if (answer) return answer;
    if (sent.method === 'GET' && (sent.path.endsWith('/claims') || sent.path.endsWith('/toekenningen'))) {
      return [200, []];
    }
    return undefined;
  });
}

const sheet = () => page().find('nldd-sheet[accessible-label="Toekenning voor 2027"]');
const isOpen = () => sheet().attributes('open') !== undefined;
async function close(): Promise<void> {
  sheet().element.dispatchEvent(new CustomEvent('close'));
  await settle();
}

async function choose(group: 'hoe-vaak' | 'toekenning-grondslag', value: string): Promise<void> {
  page()
    .find(`nldd-radio-button-group[name="${group}"]`)
    .element.dispatchEvent(new CustomEvent('change', { detail: { value } }));
  await settle();
}

async function open(answering?: Answering) {
  const all = emptyYear(answering);
  const wrapper = await screen();
  await press(wrapper, 'Toekenning vastleggen');
  return { all, wrapper };
}

async function fillGrant(): Promise<void> {
  await type('Naam', ' Programmabudget “Überhaupt” ');
  await choose('hoe-vaak', 'structureel');
  await type('Bedrag in 2027', '1.250.000,05');
  await choose('toekenning-grondslag', 'brief');
  await type('Bron', 'Verzonnen brief');
}

const banner = (wrapper: VueWrapper, variant: string) => wrapper.find(`nldd-banner[variant="${variant}"]`);

describe('recording a grant', () => {
  it('is the first step of an empty year, and the only primary action', async () => {
    emptyYear();
    const wrapper = await screen();
    const primary = wrapper.findAll('nldd-button[appearance="primary"]').map((one) => one.attributes('text'));

    expect(primary).toEqual(['Toekenning vastleggen']);
    expect(wrapper.find('nldd-inline-dialog').attributes('supporting-text')).toBe(
      'De eerste stap is de toekenning vastleggen. Daarna verdeel je het budget in de planning.',
    );
  });

  it('is not there for who may not record', async () => {
    emptyYear(({ path }) => (path === '/personen' ? [403, {}] : undefined));
    const wrapper = await screen();

    expect(wrapper.find('nldd-button[text="Toekenning vastleggen"]').exists()).toBe(false);
  });

  it('records a structural grant of every year that is filled in', async () => {
    const { all, wrapper } = await open();
    await fillGrant();
    await press(page(), 'Voeg 2028 toe');
    await type('Bedrag in 2028', '1.000');
    page().findAll('nldd-checkbox-field')[1]?.element.dispatchEvent(
      new CustomEvent('change', { detail: { checked: true } }),
    );
    await settle();
    await submit();

    const sent = writes(all);
    expect(sent.map((one) => one.path)).toEqual(['/teksten', '/teksten', '/toekenningen']);
    expect(sent[0]?.body).toEqual({ soort: 'toekenning', inhoud: 'Programmabudget “Überhaupt”' });
    expect(sent[2]?.body).toEqual({
      toekenning: sent[0]?.key,
      basis: 'brief',
      incidenteel: false,
      einddatum: null,
      jaren: [
        { jaar: 2027, bedrag: 125_000_005, indicatief: false },
        { jaar: 2028, bedrag: 1_000_00, indicatief: true },
      ],
      bron: sent[1]?.key,
    });
    expect(isOpen()).toBe(false);
    expect(banner(wrapper, 'success').attributes('text')).toBe('De toekenning is vastgelegd');
  });

  it('records a one-off grant with its end date', async () => {
    const { all } = await open();
    await fillGrant();
    await choose('hoe-vaak', 'eenmalig');
    await type('Einddatum', '2027-12-31');
    await submit();

    expect(writes(all)[2]?.body).toMatchObject({ incidenteel: true, einddatum: '2027-12-31' });
  });

  it('asks for what is missing and records nothing', async () => {
    const { all } = await open();
    await submit();
    expect(page().findAll('[invalid]').map((one) => one.attributes('data-field'))).toEqual([
      'name',
      'kind',
      'amount-2027',
      'basis',
      'source',
    ]);

    await choose('hoe-vaak', 'eenmalig');
    await submit();
    expect(page().find('#fout-end').text()).toBe('Vul de einddatum in, zoals 31-12-2027.');
    expect(writes(all)).toEqual([]);
  });

  it('sends the same again after an unknown outcome, also after the panel was closed', async () => {
    let answers = 0;
    const { all, wrapper } = await open(({ path, method }): Reply | undefined =>
      path === '/toekenningen' && method === 'POST' && answers++ === 0 ? [503, { detail: 'Grip is druk.' }] : undefined,
    );
    await fillGrant();
    await submit();
    expect(locked('Naam')).toBe(true);
    await close();
    expect(banner(wrapper, 'warning').attributes('text')).toBe('Het is niet zeker of de toekenning is vastgelegd.');

    await press(wrapper, 'Ga verder met de toekenning');
    await submit();

    const sent = writes(all);
    expect(kinds(sent)).toEqual(['teksten', 'teksten', 'toekenningen', 'toekenningen']);
    expect(sent[3]?.key).toBe(sent[2]?.key);
    expect(sent[3]?.body).toEqual(sent[2]?.body);
    expect(isOpen()).toBe(false);
  });

  it('closes when it is given up after an unknown outcome, and reads the year again', async () => {
    const { all, wrapper } = await open(({ path, method }): Reply | undefined =>
      path === '/toekenningen' && method === 'POST' ? [503, { detail: 'Grip is druk.' }] : undefined,
    );
    await fillGrant();
    await submit();
    const read = all.length;
    await press(page(), 'Begin opnieuw');

    expect(isOpen()).toBe(false);
    expect(banner(wrapper, 'warning').exists()).toBe(false);
    expect(all.slice(read).map((one) => one.path)).toContain('/begrotingen/2027/toekenningen');
    expect(writes(all.slice(read))).toEqual([]);
  });

  it('links to the planning of the year of the form, also when another year is shown', async () => {
    let answers = 0;
    const { wrapper } = await open(({ path, method }): Reply | undefined =>
      path === '/toekenningen' && method === 'POST' && answers++ === 0 ? [503, { detail: 'Grip is druk.' }] : undefined,
    );
    await fillGrant();
    await submit();
    await close();
    await wrapper
      .findAll('nldd-menu-item[type="radio"]')
      .find((item) => item.attributes('text') === '2028')
      ?.trigger('select');
    await settle();
    await press(wrapper, 'Ga verder met de toekenning');
    await submit();

    expect(wrapper.find('nldd-button[text="Naar de planning"]').attributes('href')).toBe(tabAddress('planning', 2027));
  });

  it('shows why Grip refused, and keeps the form until it is given up', async () => {
    await open(({ path, method }) =>
      path === '/toekenningen' && method === 'POST'
        ? [400, { detail: 'De einddatum ligt voor het eerste jaar van de toekenning.' }]
        : undefined,
    );
    await fillGrant();
    await submit();
    expect(page().find('nldd-banner[variant="critical"]').attributes('text')).toContain('De einddatum ligt');

    await press(page(), 'Begin opnieuw');
    expect(field('Naam').find('nldd-text-field').attributes('value')).toBe('');
  });
});
