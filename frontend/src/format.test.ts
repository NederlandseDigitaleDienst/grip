import { describe, expect, it } from 'vitest';

import { cents, typed } from './format';

describe('an amount that starts a field', () => {
  it.each([
    [0, '0'],
    [1, '0,01'],
    [50, '0,50'],
    [1_250_50, '1.250,50'],
    [180_000_00, '180.000'],
    [999_999_999_999_999, '9.999.999.999.999,99'],
  ])('reads back as the same cents: %i', (amount, text) => {
    expect(typed(amount)).toBe(text);
    expect(cents(typed(amount))).toBe(amount);
  });
});
