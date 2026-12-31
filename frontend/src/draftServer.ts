/** The WebSocket of a draft in the tests, with a server behind it that keeps the text as the real one does. */

import { createDecoder, readVarUint, readVarUint8Array } from 'lib0/decoding';
import { createEncoder, type Encoder, length, toUint8Array, writeVarUint, writeVarUint8Array } from 'lib0/encoding';
import { applyAwarenessUpdate, Awareness, encodeAwarenessUpdate } from 'y-protocols/awareness';
import { readSyncMessage, writeSyncStep1, writeSyncStep2, writeUpdate } from 'y-protocols/sync';
import { Doc } from 'yjs';

const message = (kind: number, write: (encoder: Encoder) => void): ArrayBuffer => {
  const encoder = createEncoder();
  writeVarUint(encoder, kind);
  write(encoder);
  return toUint8Array(encoder).slice().buffer;
};

/** One tab of someone else, with the number that Yjs gives it. */
export function someoneElse(naam: string | null, persoon = naam ?? 'niemand') {
  const presence = new Awareness(new Doc());
  presence.setLocalState({ persoon, naam });
  return presence;
}

export class DraftServer {
  /** What is stored. */
  readonly doc = new Doc();
  readonly presence = new Awareness(new Doc());
  sockets: InventedSocket[] = [];
  /** Whether a new connection fails, or gets no answer. */
  unreachable = false;
  silent = false;
  /** The code with which the server ends a connection as soon as something is stored. */
  refusal = 0;

  constructor() {
    this.doc.on('update', (update: Uint8Array, by: unknown) => {
      for (const socket of this.open) {
        if (socket !== by) socket.hear(message(0, (encoder) => { writeUpdate(encoder, update); }));
      }
    });
  }

  get text(): string {
    return this.doc.getText('toelichting').toJSON();
  }

  /** The connections that are open now. */
  get open(): InventedSocket[] {
    return this.sockets.filter((socket) => socket.readyState === 1);
  }

  begin(socket: InventedSocket): void {
    if (this.silent) return;
    if (this.unreachable) {
      socket.end(1006);
      return;
    }
    socket.readyState = 1;
    this.ask(socket);
  }

  ask(socket: InventedSocket): void {
    socket.hear(message(0, (encoder) => { writeSyncStep1(encoder, this.doc); }));
  }

  take(socket: InventedSocket, data: Uint8Array): void {
    const decoder = createDecoder(data);
    if (readVarUint(decoder) === 1) {
      applyAwarenessUpdate(this.presence, readVarUint8Array(decoder), socket);
      return;
    }
    if (this.refusal && data[1] !== 0) {
      socket.end(this.refusal);
      return;
    }
    const encoder = createEncoder();
    writeVarUint(encoder, 0);
    readSyncMessage(decoder, encoder, this.doc, socket);
    if (length(encoder) > 1) socket.hear(toUint8Array(encoder).slice().buffer);
  }

  /** The request was sent and not recorded: whoever comes gets the text, and then the end. */
  fix(): void {
    this.begin = (socket) => {
      socket.readyState = 1;
      socket.hear(message(0, (encoder) => { writeSyncStep2(encoder, this.doc); }));
      queueMicrotask(() => { socket.end(4409); });
    };
  }

  /** Someone else types. */
  type(place: number, words: string, removed = 0): void {
    this.doc.transact(() => {
      const text = this.doc.getText('toelichting');
      text.delete(place, removed);
      text.insert(place, words);
    });
  }

  /** Someone else is looking, or is not any more. */
  show(who: Awareness): void {
    const update = encodeAwarenessUpdate(who, [who.clientID]);
    for (const socket of this.open) {
      socket.hear(message(1, (encoder) => { writeVarUint8Array(encoder, update); }));
    }
  }

  end(code: number): void {
    for (const socket of this.open) socket.end(code);
  }
}

export class InventedSocket {
  static readonly OPEN = 1;
  static server: DraftServer;
  readyState = 0;
  binaryType = '';
  onmessage: ((event: { data: ArrayBuffer }) => void) | null = null;
  onclose: ((event: { code: number }) => void) | null = null;
  private readonly server = InventedSocket.server;

  constructor(readonly url: string) {
    this.server.sockets.push(this);
    queueMicrotask(() => {
      if (this.readyState === 0) this.server.begin(this);
    });
  }

  hear(data: ArrayBuffer): void {
    queueMicrotask(() => this.onmessage?.({ data }));
  }

  send(data: Uint8Array): void {
    this.server.take(this, data.slice());
  }

  close(): void {
    this.readyState = 3;
  }

  end(code: number): void {
    this.readyState = 3;
    this.onclose?.({ code });
  }
}
