const EURO = new Intl.NumberFormat('nl-NL', {
  style: 'currency',
  currency: 'EUR',
  trailingZeroDisplay: 'stripIfInteger',
});
const DAY = new Intl.DateTimeFormat('nl-NL', { dateStyle: 'long', timeZone: 'UTC' });

/** Whole cents as euros. The point is moved in the text, so nothing is calculated or rounded. */
export function euros(cents: number): string {
  const [, sign = '', digits = ''] = /^(-?)(\d+)$/.exec(String(cents)) ?? [];
  const padded = digits.padStart(3, '0');
  return EURO.format(`${sign}${padded.slice(0, -2)}.${padded.slice(-2)}` as `${number}`);
}

export function day(date: string): string {
  return DAY.format(new Date(date));
}

/**
 * Euros as typed, such as "1.250,50", as whole cents, or nothing when it is not an amount. The digits are put
 * behind each other, so nothing is calculated or rounded.
 */
export function cents(typed: string): number | undefined {
  const found = /^(?:€\s*)?([1-9]\d{0,2}(?:\.\d{3})+|\d+)(?:,(\d{1,2}))?$/.exec(typed.trim());
  if (!found) return undefined;
  const [, whole = '', part = ''] = found;
  const digits = `${whole.replaceAll('.', '')}${part.padEnd(2, '0')}`.replace(/^0+(?=\d)/, '');
  // The API takes at most fifteen digits.
  return digits.length > 15 ? undefined : Number(digits);
}
