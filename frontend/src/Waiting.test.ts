import { describe, expect, it } from 'vitest';

import { prepare } from './claimSheetHarness';
import { decided, expense, grip, visit, world } from './requestHarness';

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
