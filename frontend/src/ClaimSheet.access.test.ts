import { describe, expect, it } from 'vitest';

import {
  api,
  choose,
  field,
  held,
  openPanel,
  prepare,
  press,
  reply,
  screen,
  settle,
  sheet,
} from './claimSheetHarness';

prepare();

describe('who records', () => {
  it('is whoever the API gives the people', async () => {
    api();
    const wrapper = await screen();

    expect(wrapper.find('nldd-button[text="Opdracht of uitgave vastleggen"]').exists()).toBe(true);
  });

  it('is nobody to whom the API refuses them', async () => {
    api(({ path }) => (path === '/personen' ? [403, {}] : undefined));
    const wrapper = await screen();

    expect(wrapper.find('nldd-button[text="Opdracht of uitgave vastleggen"]').exists()).toBe(false);
    expect(sheet().exists()).toBe(false);
  });

  it('can choose every organisation that a person or a claim came with', async () => {
    api();
    await openPanel();

    expect(field('Opdrachtnemer').findAll('option').map((option) => option.text())).toEqual([
      'Kies een organisatie',
      'Ministerie van Voorbeelden',
      'Programma Voorbeeld',
    ]);
  });
});

describe('who may record, when the answer fails', () => {
  it('can be asked again, and is not taken as a no', async () => {
    let fail = true;
    api(({ path }) => (path === '/personen' && fail ? [503, { detail: 'Geen antwoord.' }] : undefined));
    const wrapper = await screen();
    expect(wrapper.find('nldd-banner[variant="warning"]').text()).toBeDefined();
    fail = false;
    await press(wrapper, 'Probeer opnieuw');

    expect(wrapper.find('nldd-button[text="Opdracht of uitgave vastleggen"]').exists()).toBe(true);
    expect(wrapper.find('nldd-banner[variant="warning"]').exists()).toBe(false);
  });
});

describe('the assignments to pay from', () => {
  it('are never those of the year that was left', async () => {
    const gate = held();
    api(({ path }) => (path === '/begrotingen/2028' ? reply(gate.wait, 200, { redenen: [] }) : undefined));
    const wrapper = await screen();
    await wrapper.find('nldd-menu-item[text="2028"]').trigger('select');
    await settle();
    await press(wrapper, 'Opdracht of uitgave vastleggen');
    await choose('soort', 'uitgave');

    expect(sheet().find('nldd-form-field[label="Betaald uit opdracht"]').exists()).toBe(false);
    gate.release();
    await settle();
    expect(field('Betaald uit opdracht').text()).toContain('Beheer');
  });
});
