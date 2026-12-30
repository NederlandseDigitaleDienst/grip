import { DOMWrapper, enableAutoUnmount, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, vi } from 'vitest';
import { nextTick } from 'vue';

import App from './App.vue';

export const ADMINISTRATOR = {
  id: 'bo',
  naam: 'Bo Beheer',
  rollen: [
    {
      id: 'rol van bo',
      rol: 'beheerder',
      budgetinzage: 'alles',
      organisatie: { id: 'programma', naam: 'Programma Voorbeeld' },
    },
  ],
};
export const ASSIGNMENT = {
  claim: 'beheer',
  omschrijving: 'Beheer',
  soort: 'opdracht',
  grondslag: 'opdrachtbrief',
  telt_mee: true,
  betaald_uit: null,
  opdracht_volgt_nog: false,
  vastgelegd_na_het_jaar: false,
  opdrachtnemer: 'ministerie',
  opdrachtnemer_naam: 'Ministerie van Voorbeelden',
};

export const LINES = [
  { begrotingsregel: 'onderzoek', omschrijving: 'Onderzoek', activiteit: 'a', functie: false },
  { begrotingsregel: 'ontwerper', omschrijving: 'Ontwerper', activiteit: 'a', functie: true },
];

export interface Sent {
  method: string;
  path: string;
  body: Record<string, unknown>;
  key: string | undefined;
}

export type Reply = [status: number, body?: unknown];
export type Answering = (sent: Sent) => Reply | Promise<Reply | undefined> | undefined;

/** The API of an administrator. A test answers what it cares about, and the rest goes well. */
export function api(answering: Answering = () => undefined): Sent[] {
  const all: Sent[] = [];
  const fallback = ({ method, path, key }: Sent): Reply => {
    if (path === '/ik') return [200, ADMINISTRATOR];
    if (path === '/personen') return [200, [ADMINISTRATOR]];
    if (path === '/claims/voorvertoning') return [200, { telt_mee: true, beschikbaar: 1_00 }];
    if (method === 'POST') return [201, { id: path === '/teksten' ? key : `feit ${String(all.length)}` }];
    if (path.endsWith('/claims')) return [200, [ASSIGNMENT]];
    if (path.endsWith('/toekenningen')) return [200, []];
    if (path.endsWith('/geschiedenis')) return [403, {}];
    if (path.endsWith('/planning')) return [200, { regels: LINES }];
    return [200, { budget: 100, redenen: [] }];
  };
  vi.stubGlobal(
    'fetch',
    async (url: string, init?: { method?: string; body?: string; headers?: Record<string, string> }) => {
      const sent: Sent = {
        method: init?.method ?? 'GET',
        path: url.replace('/api/v1', ''),
        body: JSON.parse(init?.body ?? '{}') as Record<string, unknown>,
        key: init?.headers?.['Idempotency-Key'],
      };
      all.push(sent);
      const [status, body] = (await answering(sent)) ?? fallback(sent);
      return { ok: status < 300, status, json: () => Promise.resolve(body) };
    },
  );
  return all;
}

export const writes = (all: Sent[]) => all.filter((sent) => sent.method === 'POST' && sent.path !== '/claims/voorvertoning');
export const previews = (all: Sent[]) => all.filter((sent) => sent.path === '/claims/voorvertoning');

/** Past the pause before a preview is asked. */
export const settle = () => vi.advanceTimersByTimeAsync(600);

export async function screen(): Promise<VueWrapper> {
  const wrapper = mount(App);
  await settle();
  return wrapper;
}

/** The panel is moved to the body, so it is looked up there and not in the app. */
export const page = () => new DOMWrapper(document.body);

export async function openPanel(): Promise<VueWrapper> {
  const wrapper = await screen();
  await wrapper.find('nldd-button[text="Opdracht of uitgave vastleggen"]').trigger('click');
  await settle();
  return wrapper;
}

export const field = (label: string) => {
  const found = page().findAll('nldd-form-field').find((one) => one.attributes('label') === label);
  if (!found) throw new Error(`No field ${label}`);
  return found;
};

export async function type(label: string, value: string): Promise<void> {
  const input = field(label).find('nldd-text-field, nldd-multi-line-text-field, nldd-date-field');
  input.element.dispatchEvent(new CustomEvent('input', { detail: { value } }));
  await nextTick();
}

export async function choose(group: 'soort' | 'grondslag', value: string): Promise<void> {
  page()
    .find(`nldd-radio-button-group[name="${group}"]`)
    .element.dispatchEvent(new CustomEvent('change', { detail: { value } }));
  await nextTick();
}

export const chooseLine = (value: string) => field('Waar hoort dit bij?').find('select').setValue(value);

export async function fill(): Promise<void> {
  await type('Omschrijving', ' Onderzoek naar "iets" ');
  await chooseLine('geen');
  await type('Schatting', '1.250,50');
  await field('Aanvrager').find('select').setValue('bo');
  await field('Opdrachtnemer').find('select').setValue('ministerie');
  await field('Budgethouder').find('select').setValue('bo');
  await type('Bron', 'Notitie');
}

export async function withPromise(): Promise<void> {
  await choose('grondslag', 'toezegging');
  await type('Bedrag van de toezegging', '1.300');
  await type('Dag van toezegging', '2026-12-01');
  await type('Bron van de toezegging', 'Mail');
}

export async function submit(): Promise<void> {
  await page().find('form').trigger('submit');
  await settle();
}

export const sheet = () => page().find('nldd-sheet');
export const isOpen = () => sheet().attributes('open') !== undefined;
export async function close(): Promise<void> {
  sheet().element.dispatchEvent(new CustomEvent('close'));
  await settle();
}
export const saveButton = () => page().find('nldd-button[type="submit"]');
export const banner = () => sheet().find('nldd-banner[variant="critical"]');

/** A request that waits until the test lets it go. */
export function held(): { wait: Promise<void>; release: () => void } {
  let release = () => {};
  const wait = new Promise<void>((resolve) => (release = resolve));
  return {
    wait,
    release: () => {
      release();
    },
  };
}

export const reply = (wait: Promise<void>, ...answer: Reply) => wait.then((): Reply => answer);
export const claimsSent = (all: Sent[]) => writes(all).filter((one) => one.path === '/claims');
export const kinds = (sent: Sent[]) => sent.map((one) => one.path.split('/').pop());
export const locked = (label: string) =>
  field(label).find('nldd-text-field, nldd-multi-line-text-field, nldd-date-field').attributes('readonly') !== undefined;
export const press = async (wrapper: VueWrapper | DOMWrapper<Element>, text: string) => {
  await wrapper.find(`nldd-button[text="${text}"]`).trigger('click');
  await settle();
};

export async function withPeriod(begin = '2027-01-01'): Promise<void> {
  await page().find('nldd-button[text="Voeg een periode toe"]').trigger('click');
  await type('Eerste dag van periode 1', begin);
  await type('Laatste dag van periode 1', '2027-12-31');
  await type('Bedrag van periode 1', '1');
}

/** A clock the test moves, the year 2027, and nothing left over afterwards. */
export function prepare(): void {
  beforeEach(() => {
    vi.useFakeTimers();
    history.replaceState(null, '', '?jaar=2027');
  });
  enableAutoUnmount(afterEach);
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });
}
