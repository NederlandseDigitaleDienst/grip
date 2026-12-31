import { expect, test } from 'vitest';

import { difference, readable } from './typedText';

test.each([
  ['', 'a'],
  ['aaa', 'aaaa'],
  ['een twee', 'een drie twee'],
  ['een twee', ''],
  ['a🧭b', 'ab'],
  ['a🧭b', 'a🧮b'],
  ['🧭🧭', '🧭'],
  ['Een 🧭 cursus 🧭', 'Een **🧮 cursus** 🧭'],
  // The same second half, and another first one.
  ['a\u{1f9ed}b', 'a\u{1f5ed}b'],
  ['🧭', '🧮🧭'],
  ['e\u0301', 'e'],
])('the difference between %j and %j leaves every emoji whole', (before, after) => {
  let now = before;
  for (const { from, to, insert } of difference(before, after).toReversed()) {
    now = now.slice(0, from) + insert + now.slice(to);
    for (const part of [before.slice(0, from), before.slice(from, to), before.slice(to), insert]) {
      expect(part).not.toMatch(/\p{Cs}/u);
    }
  }
  expect(now).toBe(after);
});

test('the same text has no difference', () => {
  expect(difference('🧭', '🧭')).toEqual([]);
});

test('marks around words leave the words alone', () => {
  expect(difference('Een cursus nu', 'Een **cursus** nu')).toEqual([
    { from: 4, to: 4, insert: '**' },
    { from: 10, to: 10, insert: '**' },
  ]);
  expect(difference('- een\n- twee', 'een\ntwee')).toEqual([
    { from: 0, to: 2, insert: '' },
    { from: 6, to: 8, insert: '' },
  ]);
});

test('a word is replaced as a whole', () => {
  expect(difference('Een cursus, nu', 'De opleiding, straks')).toEqual([
    { from: 0, to: 3, insert: 'De' },
    { from: 4, to: 10, insert: 'opleiding' },
    { from: 12, to: 14, insert: 'straks' },
  ]);
});

test('two long texts without anything in common take no time', () => {
  const [before, after] = [0x2200, 0x2600].map((first) =>
    Array.from({ length: 50_000 }, (_, place) => String.fromCodePoint(first + ((place * 7919) % 20))).join(''),
  ) as [string, string];
  const start = performance.now();
  expect(difference(before, after)).toEqual([{ from: 0, to: 50_000, insert: after }]);
  expect(performance.now() - start).toBeLessThan(1_000);
});

test('what Grip refuses in a text does not get in', () => {
  expect(readable('a\u0000b\u202ec\u2066d\r\ne\tf\ud83dg\u007f')).toBe('abcd\ne  fg');
  const kept = 'é e\u0301 🧭 👩‍💻 \u05d0\u200f\n- «punt»';
  expect(readable(kept)).toBe(kept);
});
