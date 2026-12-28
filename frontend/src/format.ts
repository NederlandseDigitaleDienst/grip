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
