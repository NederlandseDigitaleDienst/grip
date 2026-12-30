/** The stream of signals in the tests, because jsdom has none. A test sends the signals itself. */

import { beforeEach } from 'vitest';

export class InventedStream {
  static readonly CLOSED = 2;
  static all: InventedStream[] = [];
  /** What a new screen hears. One that comes back hears what it knew already. */
  static stand = 'first';
  /** Whether the server says nothing when a stream opens. */
  static silent = false;

  readyState = 1;
  onmessage: ((message: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;

  constructor(readonly url: string) {
    InventedStream.all.push(this);
    if (InventedStream.silent) return;
    const stand = new URL(url, location.href).searchParams.get('stand') ?? InventedStream.stand;
    queueMicrotask(() => this.onmessage?.({ data: JSON.stringify({ stand }) }));
  }

  close(): void {
    this.readyState = InventedStream.CLOSED;
  }
}

/** The streams that are open now. */
export const streams = () => InventedStream.all.filter((stream) => stream.readyState !== InventedStream.CLOSED);

/** What the server sends to every open screen. */
export function signal(value: string): void {
  InventedStream.stand = value;
  for (const stream of streams()) stream.onmessage?.({ data: JSON.stringify({ stand: value }) });
}

/** The connection is lost. */
export function breakOff(): void {
  for (const stream of streams()) stream.onerror?.();
}

/** The server gives another answer than a stream, and the browser leaves it at that. */
export function refuse(): void {
  for (const stream of streams()) {
    stream.close();
    stream.onerror?.();
  }
}

export function look(at: boolean): void {
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => !at });
  document.dispatchEvent(new Event('visibilitychange'));
}

beforeEach(() => {
  InventedStream.all = [];
  InventedStream.stand = 'first';
  InventedStream.silent = false;
});

// Not with vi.stubGlobal, because the tests take those away after each test.
globalThis.EventSource = InventedStream as unknown as typeof EventSource;
