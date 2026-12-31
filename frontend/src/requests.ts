/** Requests for an expense and their drafts: what the API gives, their addresses and how they are said. */

import { onMounted, onUnmounted, ref, shallowRef } from 'vue';

import { ApiError, request } from './api';
import { day } from './format';
import { sameAnswer, useLiveRefresh } from './live';
import { inTurn } from './turn';
import { tabAddress, yearAddress } from './year';

export interface Draft {
  id: string;
  omschrijving: string;
  aangemaakt_door_naam?: string | null;
  aangemaakt_op: string;
  /** The text is fixed and no request was recorded, such as after a server that stopped halfway. */
  vastgezet?: boolean;
}

export interface Authorised {
  persoon: string;
  mandaat: string;
  persoon_naam?: string | null;
  functie_naam?: string | null;
  organisatie_naam?: string | null;
}

export interface Decision {
  dag: string;
  beslisser: string;
  beslisser_naam?: string | null;
  mandaat: string;
  reden_tekst?: string | null;
  eigen_aanvraag?: boolean;
}

export type Stand = 'wacht_op_toewijzing' | 'wacht_op_besluit' | 'goedgekeurd' | 'afgewezen';

/**
 * A field that the reader may not read is missing, and one that is not known is null. A name is also null when
 * it was erased.
 */
export interface ExpenseRequest {
  claim: string;
  begrotingsjaar: number;
  bedrag?: number;
  omschrijving?: string;
  toelichting_tekst?: string;
  aanvrager?: string;
  aanvrager_naam?: string | null;
  ten_gunste_van?: string | null;
  ten_gunste_van_naam?: string | null;
  opdrachtnemer?: string | null;
  opdrachtnemer_naam?: string | null;
  begrotingsregel?: string | null;
  begrotingsregel_naam?: string | null;
  betaald_uit?: string | null;
  betaald_uit_naam?: string | null;
  dag_van_aanvraag: string;
  stand: Stand;
  beslisser: string | null;
  beslisser_naam?: string | null;
  /** Only there for who may assign and for the assigned decider. */
  bevoegden?: Authorised[];
  besluit: Decision | null;
  wacht_op_jou: boolean;
}

/** What can be done with a request in a panel. */
export type Action = 'assign' | 'approve' | 'reject';

export const awaits = (one: ExpenseRequest) => one.stand.startsWith('wacht_op');
export const requestName = (one: ExpenseRequest) => one.omschrijving ?? 'Aanvraag';

/** A name as it is said: nothing when it may not be read, and `erased` when there is one without a name. */
export const said = (name: string | null | undefined, erased = 'Zonder naam') => (name === null ? erased : name);

/** The day of a moment, where the reader is. */
export const localDay = (moment: string) =>
  new Intl.DateTimeFormat('nl-NL', { day: 'numeric', month: 'long', year: 'numeric' }).format(new Date(moment));

/** Said on a request that someone came to by way of its draft. */
export const SUBMITTED_ALREADY = 'Deze aanvraag is al ingediend';

/** Where a request stands, with whom it waits for or who decided. */
export function standing(one: ExpenseRequest): string {
  if (one.stand === 'wacht_op_toewijzing') return 'Wacht op toewijzing';
  if (one.stand === 'wacht_op_besluit') return `Wacht op besluit van ${said(one.beslisser_naam) ?? 'een collega'}`;
  const decided = one.stand === 'goedgekeurd' ? 'Goedgekeurd' : 'Afgewezen';
  const name = said(one.besluit?.beslisser_naam);
  const by = name ? ` door ${name}` : '';
  return one.besluit ? `${decided}${by} op ${day(one.besluit.dag)}` : decided;
}

/** What is shown on the tab instead of the list. */
export type Shown = { kind: 'concept' | 'aanvraag'; id: string } | null;

export function shownInAddress(): Shown {
  const asked = new URLSearchParams(location.search);
  for (const kind of ['concept', 'aanvraag'] as const) {
    const id = asked.get(kind);
    if (id) return { kind, id };
  }
  return null;
}

export function requestAddress(year: number, shown: Shown): string {
  if (!shown) return tabAddress('aanvragen', year);
  return `${yearAddress('aanvragen', year)}&${shown.kind}=${encodeURIComponent(shown.id)}`;
}

/**
 * What a screen reads that is not about one year. It is read again when something was recorded, and what is shown
 * stays until the new answer is there.
 */
export function useRead<Data>(fetch: () => Promise<Data>, signedOut: () => void, paused: () => boolean = () => false) {
  const data = shallowRef<Data | null>(null);
  const failure = ref('');
  const withoutRole = ref(false);
  const updated = ref(false);
  let gone = false;
  // Asked through a function, so that it is looked at again after each wait.
  const left = () => gone;

  function read(failed: (message: string) => void, stop = () => false): Promise<boolean> {
    return inTurn(async () => {
      try {
        await started;
        if (left() || stop()) return left();
        const answer = await fetch();
        if (left()) return true;
        failure.value = '';
        withoutRole.value = false;
        if (data.value !== null && sameAnswer(data.value, answer)) return true;
        updated.value = data.value !== null;
        data.value = answer;
      } catch (error) {
        if (!(error instanceof ApiError)) throw error;
        if (left()) return true;
        if (error.status === 401) signedOut();
        else if (error.status === 403) {
          data.value = null;
          withoutRole.value = true;
        } else {
          failed(error.message);
          return false;
        }
      }
      return true;
    });
  }

  const show = (message: string) => {
    failure.value = message;
  };
  const load = () => {
    failure.value = '';
    return read(show);
  };
  const started = useLiveRefresh(() => read(() => undefined, paused), paused);
  onMounted(load);
  onUnmounted(() => {
    gone = true;
  });

  return { data, failure, withoutRole, updated, load };
}

/** A write without content. The same one again keeps its key, so it is done once. */
export function writeOnce(path: string, method: 'POST' | 'DELETE') {
  const key = crypto.randomUUID();
  return () => inTurn(() => request(path, { method, headers: { 'Idempotency-Key': key } }));
}
