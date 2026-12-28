/** The years that the API accepts, and the one that the address asks for. */

export const FIRST = 2000;
export const LAST = 2100;

export function askedYear(): number | null {
  const asked = Number(new URLSearchParams(location.search).get('jaar'));
  return Number.isInteger(asked) && asked >= FIRST && asked <= LAST ? asked : null;
}
