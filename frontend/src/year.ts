/** The year that a screen is about, which is the one in the address. */

import { computed, onMounted, onUnmounted, ref, shallowRef, watch } from 'vue';

import { ApiError } from './api';
import { sameAnswer, useLiveRefresh } from './live';
import { inTurn } from './turn';
import { askedYear } from './years';

// 'aanvragen', 'personen' and 'mandaten' are not about a year. Their address keeps the year for the way back.
export type Part = 'overzicht' | 'aanvragen' | 'planning' | 'prognose' | 'geschiedenis' | 'personen' | 'mandaten';

export function yearInAddress(): number {
  return askedYear() ?? new Date().getFullYear();
}

export function partInAddress(): Part {
  const asked = new URLSearchParams(location.search).get('deel');
  const parts = ['aanvragen', 'planning', 'prognose', 'geschiedenis', 'personen', 'mandaten'] as const;
  return parts.find((part) => part === asked) ?? 'overzicht';
}

export function yearAddress(part: Part, year: number): string {
  return part === 'overzicht' ? `?jaar=${String(year)}` : `?jaar=${String(year)}&deel=${part}`;
}

/** Without the current year, so that a tab does not count as asking for it. */
export function tabAddress(part: Part, year: number): string {
  if (year !== new Date().getFullYear()) return yearAddress(part, year);
  return part === 'overzicht' ? location.pathname : `?deel=${part}`;
}

/** The year of the address, which follows the year menu and going back. */
export function useYear(part: Part) {
  const year = ref(yearInAddress());

  function show(other: number): void {
    history.pushState(null, '', yearAddress(part, other));
    year.value = other;
  }

  function followAddress(): void {
    year.value = yearInAddress();
  }

  onMounted(() => {
    window.addEventListener('popstate', followAddress);
  });
  onUnmounted(() => {
    window.removeEventListener('popstate', followAddress);
  });

  return { year: computed(() => year.value), show };
}

/**
 * What a screen that only reads shows of a year. `fetch` asks one thing after another and stops when `left` says
 * that another year was asked for.
 */
export function useYearData<Data>(
  part: Part,
  title: string,
  fetch: (year: number, left: () => boolean) => Promise<Data | undefined>,
  signedOut: () => void,
  // Nothing is read behind a panel in which something is filled in.
  paused: () => boolean = () => false,
) {
  const { year, show } = useYear(part);
  const data = shallowRef<{ year: number; data: Data } | null>(null);
  const failure = ref('');
  const withoutRole = ref(false);
  // Whether what is shown came in the place of something else, without being asked for.
  const updated = ref(false);
  let latest = 0;

  function load(): Promise<boolean> {
    latest += 1;
    data.value = null;
    failure.value = '';
    withoutRole.value = false;
    updated.value = false;
    document.title = `${title} ${String(year.value)} - Grip`;
    return read((message) => {
      failure.value = message;
    });
  }

  /** Tells whether what is shown is up to date now, also when a newer load takes care of that. */
  function read(failed: (message: string) => void, stop = () => false): Promise<boolean> {
    const asked = year.value;
    const turn = latest;
    const left = () => turn !== latest || stop();
    return inTurn(async () => {
      try {
        await started;
        if (left()) return turn !== latest;
        const answer = await fetch(asked, left);
        if (left()) return turn !== latest;
        if (answer === undefined) return true;
        failure.value = '';
        withoutRole.value = false;
        if (data.value && sameAnswer(data.value.data, answer)) return true;
        updated.value = data.value !== null;
        data.value = { year: asked, data: answer };
      } catch (error) {
        if (!(error instanceof ApiError)) throw error;
        if (left()) return turn !== latest;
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

  // What is shown stays when this fails. A read that waits its turn also stops when a panel opened since.
  const started = useLiveRefresh(() => read(() => undefined, paused), paused);
  watch(year, load);
  onMounted(load);
  onUnmounted(() => {
    latest += 1;
  });

  return { year, show, data, failure, withoutRole, updated, load };
}
