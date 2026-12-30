/** Writing to Grip from one filled-in form. */

import { ref } from 'vue';

import { ApiError, request, UNREADABLE } from './api';
import { inTurn } from './turn';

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

/** What saving a form did, and what that means for what the form may still do. */
export function useSending(state: (next: FormState) => void) {
  const busy = ref(false);
  // The outcome of the last write is not known, so only the same request may go out again.
  const unsure = ref(false);
  // Set when Grip says that it recorded something and that it is not to be sent again.
  const stopped = ref(false);
  const signedOut = ref(false);
  const failure = ref('');

  /** Runs the writes in their turn. Gives what they gave, or nothing when one did not go well. */
  async function send<Outcome>(work: () => Promise<Outcome>): Promise<{ outcome: Outcome } | undefined> {
    busy.value = true;
    failure.value = '';
    state({ kind: 'busy' });
    try {
      const outcome = await inTurn(work);
      unsure.value = false;
      return { outcome };
    } catch (error) {
      const status = error instanceof ApiError ? error.status : 0;
      if (!(error instanceof ApiError)) console.error(error);
      failure.value = error instanceof ApiError ? error.message : UNREADABLE;
      signedOut.value = status === 401 || status === 403;
      // Signing in or a role says nothing about what an earlier attempt did.
      if (status !== 401 && status !== 403) unsure.value = status === 0 || status >= 500;
      // Grip says so itself, and then there is nothing to send again (see problems.py).
      stopped.value = status === 502 && failure.value.startsWith('Dit is vastgelegd');
      return undefined;
    } finally {
      busy.value = false;
    }
  }

  return { busy, unsure, stopped, signedOut, failure, send };
}
