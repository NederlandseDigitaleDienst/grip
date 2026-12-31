/** The text of a draft that several people type in at the same time, over the WebSocket of the API (GDR 0035). */

import { clone, createDecoder, type Decoder, readVarUint, readVarUint8Array } from 'lib0/decoding';
import { createEncoder, type Encoder, toUint8Array, writeVarUint, writeVarUint8Array } from 'lib0/encoding';
import { computed, ref, shallowRef } from 'vue';
import { IndexeddbPersistence } from 'y-indexeddb';
import { applyAwarenessUpdate, Awareness, encodeAwarenessUpdate, removeAwarenessStates } from 'y-protocols/awareness';
import {
  messageYjsSyncStep1,
  messageYjsSyncStep2,
  readSyncMessage,
  writeSyncStep1,
  writeUpdate,
} from 'y-protocols/sync';
import { applyUpdate, Doc, type YTextEvent } from 'yjs';

import { patience, SILENCE } from './live';
import { localCopy, useLocalCopy } from './localCopies';
import { apply, type Change, difference, readable } from './typedText';

/** In characters. The server refuses a longer text. */
export const LONGEST_TEXT = 50_000;
// In milliseconds, before a lost connection is opened again. Longer each time.
const FIRST_REOPENING = 1_000;
const LONGEST_REOPENING = 30_000;
/** How long a new connection and an answer may take. After that the connection counts as lost. */
export const PATIENCE = 10_000;
/** How long after a change the server is asked whether it stored that. */
export const CONFIRMING = 1_000;
// How long the end of a text waits for what this browser kept. Without that nobody knows whether words are missing.
const LOADING = 1_000;

const SYNC = 0;
const AWARENESS = 1;

/** Why nobody types here any more. */
export type Ending = 'fixed' | 'gone' | 'signed-out' | 'forbidden' | 'broken';

// The server closes with 4000 and the status of the API. After any other code it is worth trying again.
const ENDINGS: Partial<Record<number, Ending>> = {
  4400: 'broken',
  4401: 'signed-out',
  4403: 'forbidden',
  4404: 'gone',
  4409: 'fixed',
};
// The second one comes from the server under Grip, for a message that it does not even take in.
const TOO_LONG = [4413, 1009];

/** Someone else who has this text open. A name can have been removed. */
export interface Reader {
  persoon: string;
  naam: string | null;
}

interface Opening {
  draft: string;
  /** Who types here. */
  person: string;
  /** Hears what others typed. */
  changed: (changes: Change[]) => void;
  /** Hears that nobody can type any more. */
  ended: (why: Ending) => void;
}

/** Open the text. Close it when the screen goes away. */
export function openSharedText({ draft, person, changed, ended }: Opening) {
  const doc = new Doc();
  const text = doc.getText('toelichting');
  const awareness = new Awareness(doc);
  const retry = patience(FIRST_REOPENING, LONGEST_REOPENING);

  const connection = ref<'opening' | 'open' | 'lost' | 'too-long'>('opening');
  const ending = ref<Ending>();
  const others = shallowRef<Reader[]>([]);
  // Whether the text came from the server, and whether this browser had something of an earlier visit.
  const fetched = ref(false);
  const found = ref(false);
  // Whether this browser keeps what is typed.
  const kept = ref(true);
  // Whether someone tried to make the text longer than it can be.
  const full = ref(false);
  const writable = computed(
    () => ending.value === undefined && (fetched.value || (found.value && connection.value !== 'opening')),
  );
  // How many changes were made here, and how many of those the server surely has.
  const typed = ref(0);
  const stored = ref(0);
  const unsent = computed(() => typed.value > stored.value);

  const name = localCopy(person, draft);
  let copy: IndexeddbPersistence | undefined;
  let leaveCopy: (() => Promise<boolean>) | undefined;
  let closed = false;
  let socket: WebSocket | undefined;
  let silence: ReturnType<typeof setTimeout> | undefined;
  let confirming: ReturnType<typeof setTimeout> | undefined;
  // Whether the server got what it misses. From then on it gets every change.
  let answered = false;
  // Who waits for an answer. The server answers in order, after it stored what came before the question.
  let asked: ((stored: boolean) => void)[] = [];

  function send(kind: number, write: (encoder: Encoder) => void): void {
    if (socket?.readyState !== WebSocket.OPEN) return;
    const encoder = createEncoder();
    writeVarUint(encoder, kind);
    write(encoder);
    socket.send(toUint8Array(encoder));
  }

  function ask(answer?: (stored: boolean) => void): void {
    const count = answered ? typed.value : 0;
    const late = setTimeout(lose, PATIENCE);
    asked.push((done) => {
      clearTimeout(late);
      if (done) stored.value = Math.max(stored.value, count);
      answer?.(done);
    });
    send(SYNC, (encoder) => {
      writeSyncStep1(encoder, doc);
    });
  }

  function confirm(): void {
    confirming ??= setTimeout(() => {
      confirming = undefined;
      if (answered) ask();
    }, CONFIRMING);
  }

  function opened(): void {
    connection.value = 'open';
    retry.succeeded();
    // Also gives the presence a higher number, without which others take it for an old one.
    awareness.setLocalState({});
  }

  /** The server gives a fixed text without a question, and ends the connection after it. */
  async function compare(decoder: Decoder): Promise<void> {
    readVarUint(decoder);
    const theirs = new Doc();
    applyUpdate(theirs, readVarUint8Array(decoder));
    await loaded;
    if (theirs.getText('toelichting').toJSON() === text.toJSON()) stored.value = typed.value;
  }

  function hear(data: ArrayBuffer): void {
    const decoder = createDecoder(new Uint8Array(data));
    if (readVarUint(decoder) === AWARENESS) {
      applyAwarenessUpdate(awareness, readVarUint8Array(decoder), socket);
      return;
    }
    const encoder = createEncoder();
    writeVarUint(encoder, SYNC);
    const content = clone(decoder);
    const step = readSyncMessage(decoder, encoder, doc, socket);
    if (step === messageYjsSyncStep2) {
      fetched.value = true;
      const answer = asked.shift();
      if (answer) answer(true);
      else void compare(content);
    }
    if (step !== messageYjsSyncStep1) return;
    // First what the server has, so the whole text is here when it refuses ours because together it is too long.
    if (!answered) ask();
    socket?.send(toUint8Array(encoder));
    if (answered) return;
    answered = true;
    ask((done) => {
      if (done) opened();
    });
  }

  function listenFor(milliseconds: number): void {
    clearTimeout(silence);
    silence = setTimeout(lose, milliseconds);
  }

  function open(): void {
    drop();
    // When someone else signed in meanwhile, the server refuses this instead of storing it in their name.
    const path = `/api/v1/concepten/${encodeURIComponent(draft)}/document?persoon=${encodeURIComponent(person)}`;
    socket = new WebSocket(`${location.origin.replace(/^http/, 'ws')}${path}`);
    socket.binaryType = 'arraybuffer';
    listenFor(PATIENCE);
    socket.onmessage = ({ data }: MessageEvent<ArrayBuffer>) => {
      listenFor(SILENCE);
      hear(data);
    };
    socket.onclose = ({ code }) => {
      const why = ENDINGS[code];
      if (why) {
        void loaded.then(() => {
          if (!closed) end(why);
        });
      } else lose(TOO_LONG.includes(code) ? 'too-long' : 'lost');
    };
  }

  function drop(): void {
    clearTimeout(silence);
    clearTimeout(confirming);
    confirming = undefined;
    if (socket) {
      // A connection that died can take minutes to close.
      socket.onmessage = socket.onclose = null;
      socket.close();
      socket = undefined;
    }
    answered = false;
    const waiting = asked;
    asked = [];
    for (const answer of waiting) answer(false);
    const gone = [...awareness.getStates().keys()].filter((tab) => tab !== doc.clientID);
    removeAwarenessStates(awareness, gone, 'drop');
    // Who is still there comes back with the same number, which would count as old.
    for (const tab of gone) awareness.meta.delete(tab);
  }

  function lose(how: 'lost' | 'too-long' = 'lost'): void {
    drop();
    connection.value = how;
    retry.later(open);
  }

  const offline = () => {
    if (ending.value === undefined) lose();
  };
  const online = () => {
    if (ending.value === undefined && connection.value !== 'open') open();
  };

  function stop(): void {
    closed = true;
    window.removeEventListener('offline', offline);
    window.removeEventListener('online', online);
    retry.stop();
    drop();
    awareness.destroy();
  }

  function end(why: Ending): void {
    ending.value = why;
    stop();
    // After signing in again, or when the request is refused, what was not stored yet comes along.
    void letGo(!unsent.value || !['signed-out', 'fixed'].includes(why));
    ended(why);
  }

  /** Keep what is typed in this browser as well. */
  async function keep(): Promise<void> {
    try {
      // The library does not say when a browser keeps nothing.
      await indexedDB.databases();
      if (closed) return;
      leaveCopy = useLocalCopy(name);
      const made = new IndexeddbPersistence(name, doc);
      copy = made;
      const database = await made._db;
      // The library lets a write that fails break off the typing, so that goes through here.
      doc.off('update', made._storeUpdate);
      const lapse = () => {
        if (made._destroyed) return;
        kept.value = false;
        made.destroy().catch(console.error);
      };
      doc.on('update', (update: Uint8Array, origin: unknown) => {
        if (made._destroyed) return;
        try {
          made._storeUpdate(update, origin);
        } catch (error) {
          console.error(error);
          lapse();
        }
      });
      // Another tab removes the copy, or the device is full.
      for (const event of ['versionchange', 'close', 'abort', 'error']) database.addEventListener(event, lapse);
      await made.whenSynced;
      found.value = doc.store.clients.size > 0;
    } catch (error) {
      console.error(error);
      kept.value = false;
    }
  }

  /** Close the copy, and remove it when there is nothing in it that has to come along later. */
  async function letGo(remove: boolean): Promise<void> {
    try {
      await copy?.destroy();
      const alone = (await leaveCopy?.()) ?? true;
      // Without a connection another tab of this person can still need it.
      if (remove && (alone || ending.value !== undefined)) indexedDB.deleteDatabase(name);
    } catch (error) {
      console.error(error);
    }
  }

  doc.on('update', (update: Uint8Array, origin: unknown) => {
    if (origin === socket) return;
    typed.value += 1;
    if (!answered) return;
    send(SYNC, (encoder) => {
      writeUpdate(encoder, update);
    });
    confirm();
  });
  text.observe((event: YTextEvent, { origin }) => {
    if (origin !== text) changed(changesOf(event));
  });
  awareness.on('update', (_tabs: unknown, origin: unknown) => {
    const states = [...awareness.getStates()].filter(([tab]) => tab !== doc.clientID).map(([, state]) => state);
    const readers = (states as Reader[]).filter((reader) => reader.persoon !== person);
    others.value = [...new Map(readers.map((reader) => [reader.persoon, reader])).values()];
    if (origin !== 'local' || connection.value !== 'open') return;
    send(AWARENESS, (encoder) => {
      writeVarUint8Array(encoder, encodeAwarenessUpdate(awareness, [doc.clientID]));
    });
  });
  const loaded = Promise.race([keep(), new Promise((resolve) => setTimeout(resolve, LOADING))]);
  window.addEventListener('offline', offline);
  window.addEventListener('online', online);
  open();

  return {
    connection,
    ending,
    others,
    kept,
    full,
    writable,
    unsent,
    content: () => text.toJSON(),

    /** Take over what is in the editor now. The text can differ from that, when something in it does not fit. */
    type(value: string): void {
      if (!writable.value) return;
      const before = text.toJSON();
      const changes = difference(before, readable(value));
      if (!changes.length) return;
      const grows = changes.reduce((sum, { from, to, insert }) => sum + insert.length - (to - from), 0);
      const fits = before.length + grows <= LONGEST_TEXT;
      full.value = grows > 0 && !fits;
      if (full.value) return;
      doc.transact(() => {
        apply(text, before, changes);
      }, text);
      if (connection.value === 'too-long' && !socket && grows < 0 && fits) open();
    },

    /** Whether everything that was typed here is stored. False without a connection. A fixed text has all it gets. */
    settled: () =>
      new Promise<boolean>((resolve) => {
        const answer = (done: boolean) => {
          resolve(done || ending.value === 'fixed');
        };
        if (connection.value === 'open' && ending.value === undefined) ask(answer);
        else answer(false);
      }),

    close(): void {
      if (ending.value === undefined) {
        const everythingStored = !unsent.value;
        stop();
        void letGo(everythingStored);
      }
      doc.destroy();
    },
  };
}

/** What Yjs says about a change, as places in the text before it. */
function changesOf(event: YTextEvent): Change[] {
  const changes: Change[] = [];
  let place = 0;
  for (const part of event.delta) {
    if (typeof part.insert === 'string') changes.push({ from: place, to: place, insert: part.insert });
    const passed = (part.retain ?? 0) + (part.delete ?? 0);
    if (part.delete) changes.push({ from: place, to: place + passed, insert: '' });
    place += passed;
  }
  return changes;
}
