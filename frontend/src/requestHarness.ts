/** An API with requests and drafts, and what the tests of their screens do with it. */

import 'fake-indexeddb/auto';

import { DOMWrapper, type VueWrapper } from '@vue/test-utils';
import { IDBFactory } from 'fake-indexeddb';
import { vi } from 'vitest';

import { ADMINISTRATOR, type Answering, api, page, screen, type Sent, settle } from './claimSheetHarness';
import { DraftServer, InventedSocket } from './draftServer';
import type { Draft, ExpenseRequest } from './requests';
import type { Change } from './typedText';

/** What the editor of the design system does with the shared text, without drawing anything. */
class InventedEditor extends HTMLElement {
  value = '';

  applyChanges(changes: Change[]): void {
    for (const { from, to, insert } of changes.toReversed()) {
      this.value = this.value.slice(0, from) + insert + this.value.slice(to);
    }
  }
}
if (!customElements.get('nldd-rich-text-editor')) customElements.define('nldd-rich-text-editor', InventedEditor);

export const TEAM = {
  id: 'tess',
  naam: 'Tess Team',
  rollen: [{ ...ADMINISTRATOR.rollen[0], id: 'rol van tess', rol: 'team' }],
};

export const DRAFT: Draft = {
  id: 'uitje',
  omschrijving: 'Hotel voor de teamdagen',
  aangemaakt_door_naam: 'Tess Team',
  aangemaakt_op: '2027-02-01T10:00:00Z',
};

export function expense(changes: Partial<ExpenseRequest> = {}): ExpenseRequest {
  return {
    claim: 'reis',
    begrotingsjaar: 2027,
    bedrag: 1_250_50,
    omschrijving: 'Treinreis',
    toelichting_tekst: 'Naar de **conferentie**',
    aanvrager: 'tess',
    aanvrager_naam: 'Tess Team',
    ten_gunste_van: null,
    opdrachtnemer: null,
    dag_van_aanvraag: '2027-02-02',
    stand: 'wacht_op_besluit',
    beslisser: 'bo',
    beslisser_naam: 'Bo Beheer',
    bevoegden: [{ persoon: 'bo', mandaat: 'm1', persoon_naam: 'Bo Beheer' }],
    besluit: null,
    wacht_op_jou: true,
    ...changes,
  };
}

export const decided = (stand: 'goedgekeurd' | 'afgewezen', changes: Partial<ExpenseRequest> = {}) =>
  expense({
    stand,
    wacht_op_jou: false,
    bevoegden: [],
    besluit: { dag: '2027-03-01', beslisser: 'jan', beslisser_naam: 'Jan Teamlid', mandaat: 'm2', reden_tekst: null },
    ...changes,
  });

export interface World {
  who: typeof TEAM;
  requests: ExpenseRequest[];
  /** Null for who may not ask. */
  drafts: Draft[] | null;
  budget: Record<string, unknown>;
  /** Where the explanation of a draft is typed together. */
  text: DraftServer;
}

/** What Grip holds, which a test can change while a screen is open. */
export function world(changes: Partial<World> = {}): World {
  return {
    who: ADMINISTRATOR,
    requests: [],
    drafts: [],
    budget: { beschikbaar: 500_00, redenen: [] },
    text: new DraftServer(),
    ...changes,
  };
}

export function grip(of: World, answering: Answering = () => undefined): Sent[] {
  InventedSocket.server = of.text;
  vi.stubGlobal('WebSocket', InventedSocket);
  // What a browser keeps of a draft is not for the next test.
  vi.stubGlobal('indexedDB', new IDBFactory());
  return api(async (sent) => {
    const own = await answering(sent);
    if (own) return own;
    const { method, path } = sent;
    if (path === '/ik') return [200, of.who];
    if (path === '/personen') return of.who.rollen[0]?.rol === 'beheerder' ? [200, [of.who]] : [403, {}];
    if (method === 'DELETE') return [204];
    if (method === 'POST') return undefined;
    if (path === '/aanvragen') return [200, structuredClone(of.requests)];
    if (path === '/aanvragen/collegas') return [200, [{ id: 'jan', naam: 'Jan Teamlid' }]];
    if (path === '/concepten') return of.drafts ? [200, of.drafts] : [403, {}];
    if (path.startsWith('/concepten/')) {
      const found = of.drafts?.find((draft) => path === `/concepten/${draft.id}`);
      return found ? [200, found] : [404, { detail: 'Niet gevonden.' }];
    }
    if (path === '/organisaties') return [200, [{ id: 'leverancier', naam: 'Leverancier' }]];
    if (/^\/begrotingen\/\d+$/.test(path)) return [200, of.budget];
    return undefined;
  });
}

export async function visit(address: string): Promise<VueWrapper> {
  history.replaceState(null, '', address);
  const wrapper = await screen();
  await settle();
  return wrapper;
}

export const panel = (title: string) => page().find(`nldd-sheet[accessible-label="${title}"]`);
export const dialog = () => page().find('nldd-modal-dialog');
export const has = (within: VueWrapper | DOMWrapper<Element>, text: string) =>
  within.find(`nldd-button[text="${text}"]`).exists();
export const announced = (wrapper: VueWrapper) => wrapper.findAll('[role="status"]').at(-1)?.text();
export const heading = (wrapper: VueWrapper) => wrapper.find('h1').text();

export async function send(title: string): Promise<void> {
  await panel(title).find('form').trigger('submit');
  await settle();
}
