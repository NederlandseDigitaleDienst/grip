import { describe, expect, it } from 'vitest';

import { prepare, settle } from './claimSheetHarness';
import { decided, expense, grip, has, panel, visit, world } from './requestHarness';

prepare();

describe('the line on the overview', () => {
  it.each([
    [1, 'Er wacht 1 aanvraag op je'],
    [2, 'Er wachten 2 aanvragen op je'],
  ])('says that %i wait', async (count, text) => {
    const requests = Array.from({ length: count }, (_, number) => expense({ claim: String(number) }));
    const all = grip(world({ requests: [...requests, expense({ claim: 'x', wacht_op_jou: false })] }));
    const wrapper = await visit('?jaar=2027');

    const banner = wrapper.find('nldd-banner[variant="accent"]');
    expect(banner.attributes('text')).toBe(text);
    expect(banner.find('nldd-button').attributes('href')).toBe('?jaar=2027&deel=aanvragen');
    const paths = all.map((sent) => sent.path);
    expect(paths.indexOf('/aanvragen')).toBeGreaterThan(paths.indexOf('/begrotingen/2027/toekenningen'));
  });

  it('is not there when nothing waits', async () => {
    grip(world({ requests: [decided('goedgekeurd')] }));
    const wrapper = await visit('?jaar=2027');

    expect(wrapper.find('nldd-banner[variant="accent"]').exists()).toBe(false);
  });

  it('calls a claim that was approved Goedgekeurd', async () => {
    grip(world(), ({ path }) =>
      path.endsWith('/claims')
        ? [200, [{ claim: 'x', soort: 'uitgave', grondslag: 'goedkeuring', telt_mee: true, opdrachtnemer: null }]]
        : undefined,
    );
    const wrapper = await visit('?jaar=2027');

    expect(wrapper.findAll('nldd-list-item p').map((line) => line.text())).toContain('Goedgekeurd');
  });
});

describe('a claim whose request waits', () => {
  const CLAIM = {
    claim: 'reis',
    omschrijving: 'Treinreis',
    soort: 'uitgave',
    grondslag: 'schatting',
    telt_mee: true,
    opdrachtnemer: null,
  };
  const TITLE = 'Toezegging, offerte of opdrachtbrief';

  async function open(requests: ReturnType<typeof expense>[]) {
    grip(world({ requests }), ({ path }) => (path.endsWith('/claims') ? [200, [CLAIM]] : undefined));
    const wrapper = await visit('?jaar=2027');
    await wrapper.find('nldd-list-item[button]').trigger('click');
    await settle();
    return panel(TITLE);
  }
  const offered = (sheet: ReturnType<typeof panel>) =>
    sheet.findAll('nldd-radio-button-field').map((one) => one.attributes('value'));

  it('is offered only a quote that was issued, with a link to the request', async () => {
    const sheet = await open([expense()]);

    expect(offered(sheet)).toEqual(['uitgebrachte_offerte']);
    expect(has(sheet, 'Bekijk de aanvraag')).toBe(true);
    expect(sheet.find('nldd-button[text="Bekijk de aanvraag"]').attributes('href')).toBe(
      '?jaar=2027&deel=aanvragen&aanvraag=reis',
    );
  });

  it('is offered everything once it is decided', async () => {
    const sheet = await open([decided('goedgekeurd')]);

    expect(offered(sheet)).toHaveLength(4);
    expect(has(sheet, 'Bekijk de aanvraag')).toBe(false);
  });
});
