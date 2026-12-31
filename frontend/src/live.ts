/** Reading again when something was recorded, by anyone (GDR 0032). */

import { onMounted, onUnmounted, watch } from 'vue';

// In milliseconds, before reading or opening the stream is tried again. Longer each time, because reading can be what
// RegelHet cannot handle.
export const FIRST_WAIT = 15_000;
export const FIRST_REOPENING = 5_000;
export const LONGEST_WAIT = 5 * 60_000;
// The server says something every 30 seconds. After this long the connection is dead, also when nobody noticed.
export const SILENCE = 70_000;
// How long a screen waits for the stream before it is read anyway.
export const PATIENCE_AT_FIRST = 1_000;

/** Tries again later, and not at the same moment as other screens. */
export function patience(first: number, longest = LONGEST_WAIT) {
  let wait = first;
  let timer: ReturnType<typeof setTimeout> | undefined;
  return {
    later(work: () => unknown): void {
      clearTimeout(timer);
      timer = setTimeout(work, wait * (1 + Math.random()));
      wait = Math.min(wait * 2, longest);
    },
    stop(): void {
      clearTimeout(timer);
    },
    succeeded(): void {
      clearTimeout(timer);
      wait = first;
    },
  };
}

/** Whether the API gave the same as before, so nothing on the screen has to move. */
export const sameAnswer = (one: unknown, other: unknown) => JSON.stringify(one) === JSON.stringify(other);

/**
 * A signal does not say what was recorded, so `read` asks the API what this person may see now. It tells whether the
 * screen is up to date, and is called again later when it is not. While something is `paused` nothing is read.
 *
 * Wait for the promise that this returns before anything is asked. What is recorded from then on gives a signal.
 */
export function useLiveRefresh(read: () => Promise<boolean>, paused: () => boolean = () => false): Promise<void> {
  const reading = patience(FIRST_WAIT);
  const opening = patience(FIRST_REOPENING);
  let source: EventSource | undefined;
  let silence: ReturnType<typeof setTimeout> | undefined;
  // Whether the screen is looked at.
  let active = false;
  // The last signal, and the one after which the screen was read. Empty when signals can have been missed.
  let latest: string | null = null;
  let seen: string | null = null;
  // Whether the stream was refused since the last reading. Only the API can tell what that means for the screen.
  let refused = false;
  let busy = false;
  let start: () => void;
  const started = new Promise<void>((resolve) => {
    start = resolve;
  });

  async function follow(): Promise<void> {
    if (busy || !active || paused()) return;
    const asked = latest;
    if ((asked === null || asked === seen) && !refused) return;
    refused = false;
    busy = true;
    let upToDate = false;
    try {
      upToDate = await read();
    } finally {
      busy = false;
    }
    if (upToDate) {
      seen = asked ?? seen;
      reading.succeeded();
      // Something can have been recorded meanwhile.
      void follow();
    } else reading.later(follow);
  }

  function begin(): void {
    seen ??= '';
    start();
  }

  function listen(again = false): void {
    stop();
    active = true;
    // With the last signal the server gives this screen its turn, because after a restart every screen comes back.
    const address = again && latest ? `?stand=${encodeURIComponent(latest)}` : '';
    const opened = new EventSource(`/api/v1/gebeurtenissen${address}`);
    source = opened;
    const heard = () => {
      clearTimeout(silence);
      silence = setTimeout(reopen, SILENCE);
    };
    heard();
    opened.onmessage = ({ data }: MessageEvent<string>) => {
      heard();
      opening.succeeded();
      const { stand } = JSON.parse(data) as { stand: string };
      if (stand === latest) return;
      latest = stand;
      seen ??= stand;
      start();
      void follow();
    };
    opened.onerror = () => {
      // The browser would open a stream that broke off again by itself, but with the address of the first time.
      const closed = opened.readyState === EventSource.CLOSED;
      stop();
      // The first reading of the screen comes after this.
      if (closed && seen !== null) {
        refused = true;
        void follow();
      }
      begin();
      opening.later(reopen);
    };
  }

  function reopen(): void {
    listen(true);
  }

  function stop(): void {
    clearTimeout(silence);
    source?.close();
    source = undefined;
    opening.stop();
  }

  /** Only a screen that is looked at has a stream: over HTTP/1.1 a browser opens six connections to one server. */
  function look(): void {
    if (!document.hidden) {
      listen();
      void follow();
      return;
    }
    active = false;
    stop();
    begin();
  }

  let hurry: ReturnType<typeof setTimeout> | undefined;
  onMounted(() => {
    document.addEventListener('visibilitychange', look);
    hurry = setTimeout(begin, PATIENCE_AT_FIRST);
    look();
  });
  onUnmounted(() => {
    document.removeEventListener('visibilitychange', look);
    active = false;
    clearTimeout(hurry);
    stop();
    reading.stop();
    // Whoever waits for this holds up what asks after it.
    start();
  });
  watch(paused, () => void follow());
  return started;
}
