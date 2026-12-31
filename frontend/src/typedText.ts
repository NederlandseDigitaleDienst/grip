/** What is typed in a text that others type in too. */

import { diffArrays } from 'diff';
import type { Text } from 'yjs';

/** One change: the text from `from` to `to` becomes `insert`. */
export interface Change {
  from: number;
  to: number;
  insert: string;
}

// In milliseconds. Two long texts that have little in common take minutes to compare.
const LONGEST_COMPARISON = 50;

/** Without what Grip refuses in a text: control characters, half an emoji, and what lets a text read differently. */
export const readable = (text: string) =>
  text
    .replace(/\r\n?/g, '\n')
    .replace(/\t/g, '  ')
    .replace(/\p{Cs}|(?!\n)\p{Cc}|[\u202a-\u202e\u2066-\u2069]/gu, '');

/** Whole words, so two people who replace the same one never mix their letters. Marks around a word are apart. */
const pieces = (text: string) => text.match(/[\p{L}\p{M}\p{N}]+|[^]/gu) ?? [];

const startsPair = (text: string, place: number) => /^[\ud800-\udbff]$/.test(text.charAt(place));
const endsPair = (text: string, place: number) => /^[\udc00-\udfff]$/.test(text.charAt(place));

/** The one range that differs, without half an emoji. */
function range(before: string, after: string): Change {
  const shortest = Math.min(before.length, after.length);
  let from = 0;
  while (from < shortest && before[from] === after[from]) from += 1;
  if (from > 0 && startsPair(before, from - 1)) from -= 1;
  let same = 0;
  while (same < shortest - from && before.at(-1 - same) === after.at(-1 - same)) same += 1;
  if (same > 0 && endsPair(before, before.length - same)) same -= 1;
  return { from, to: before.length - same, insert: after.slice(from, after.length - same) };
}

/**
 * The changes between two texts, in order, as places in the first one. What stayed the same is left alone, because
 * someone else can be changing it. Every emoji stays whole: half of one breaks the text for everyone.
 */
export function difference(before: string, after: string): Change[] {
  if (before === after) return [];
  const whole = range(before, after);
  if (whole.from === whole.to || !whole.insert) return [whole];
  const parts = diffArrays(pieces(before.slice(whole.from, whole.to)), pieces(whole.insert), {
    timeout: LONGEST_COMPARISON,
  });
  if (!parts) return [whole];
  const changes: Change[] = [];
  let place = whole.from;
  let change: Change | undefined;
  for (const { added, removed, value } of parts) {
    const words = value.join('');
    if (!added && !removed) {
      place += words.length;
      change = undefined;
      continue;
    }
    if (!change) changes.push((change = { from: place, to: place, insert: '' }));
    if (added) change.insert += words;
    else change.to = place += words.length;
  }
  return changes;
}

/** Make the changes in the text that others see, which is `before` until then. */
export function apply(text: Text, before: string, changes: Change[]): void {
  for (const { from, to, insert } of changes.toReversed()) {
    const first = startsPair(before, from) ? 2 : 1;
    if (insert && to - from > first) {
      // Between what goes, so it stays between the marks that someone else puts around that at the same moment.
      text.insert(from + first, insert);
      text.delete(from + first + insert.length, to - from - first);
      text.delete(from, first);
    } else {
      text.delete(from, to - from);
      text.insert(from, insert);
    }
  }
}
