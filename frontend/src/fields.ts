/** What the fields of every form that records have in common. */

export const AMOUNT = 'Vul een bedrag in, zoals 1.250,50.';
export const AMOUNT_HELP = "In euro's, zoals 1.250,50";
// Signing out here would throw away what is being typed.
export const SIGNED_OUT = 'Je bent niet meer ingelogd. Log in in een ander tabblad en probeer het hier opnieuw.';

/** What is wrong, by the name of the field. */
export type Errors = Record<string, string>;

/** A field of the design system gives its value in the detail of the event. */
export function value(event: Event): string {
  const detail = (event as CustomEvent<{ value?: string } | null>).detail;
  return detail?.value ?? (event.target as HTMLInputElement).value;
}

/** What a field needs to show what is wrong with it. */
export function marked(errors: Errors, field: string): Record<string, unknown> {
  const wrong = field in errors;
  return { 'data-field': field, invalid: wrong || undefined, unmet: wrong ? `fout-${field}` : undefined };
}

/** The field gives no value for a day that does not exist, which would pass for no day at all. */
export function badDays(form: HTMLElement | null, fields: string[]): Errors {
  const wrong: Errors = {};
  for (const field of fields) {
    const input = form?.querySelector<HTMLElement & { validity?: ValidityState }>(`[data-field="${field}"]`);
    if (input?.validity?.badInput) wrong[field] = 'Deze dag bestaat niet. Vul een dag in zoals 01-03-2027.';
  }
  return wrong;
}
