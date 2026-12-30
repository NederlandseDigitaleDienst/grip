/** Writing to Grip from one filled-in form. */

import { ApiError, request, UNREADABLE } from './api';

/** Whether a form can be thrown away. One that was sent and did not end well is kept. */
export type FormState = { kind: 'clean' } | { kind: 'busy' } | { kind: 'unfinished'; notice: string };

export type Write = (path: string, body: object) => Promise<string>;

/**
 * Every write has a key that goes with its content (GDR 0027). The same content again gets the same key, so
 * nothing is recorded twice, and what already succeeded is not sent again. Other content gets a new key.
 */
export function writer(): Write {
  const sent = new Map<string, { key: string; id?: string }>();
  return async (path, body) => {
    const content = JSON.stringify(body);
    const signature = `${path} ${content}`;
    const entry = sent.get(signature) ?? { key: crypto.randomUUID() };
    sent.set(signature, entry);
    if (entry.id === undefined) {
      const recorded = await request<{ id?: unknown } | null>(path, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Idempotency-Key': entry.key },
        body: content,
      });
      if (typeof recorded?.id !== 'string') throw new ApiError(0, UNREADABLE);
      entry.id = recorded.id;
    }
    return entry.id;
  };
}
