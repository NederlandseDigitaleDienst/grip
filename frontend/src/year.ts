/** The year that a screen is about, which is the one in the address. */

import { computed, onMounted, onUnmounted, ref, shallowRef, watch } from 'vue';

import { ApiError } from './api';
import { inTurn } from './turn';
import { askedYear } from './years';

// 'personen' is not about a year. Its address keeps the year for the way back.
export type Part = 'overzicht' | 'planning' | 'prognose' | 'personen';

export function yearInAddress(): number {
  return askedYear() ?? new Date().getFullYear();
}

export function partInAddress(): Part {
  const asked = new URLSearchParams(location.search).get('deel');
  return asked === 'planning' || asked === 'prognose' || asked === 'personen' ? asked : 'overzicht';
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
) {
  const { year, show } = useYear(part);
  const data = shallowRef<{ year: number; data: Data } | null>(null);
  const failure = ref('');
  const withoutRole = ref(false);
  let latest = 0;

  function load(): Promise<void> {
    const asked = year.value;
    const turn = ++latest;
    const left = () => turn !== latest;
    data.value = null;
    failure.value = '';
    withoutRole.value = false;
    document.title = `${title} ${String(asked)} - Grip`;
    return inTurn(async () => {
      try {
        if (left()) return;
        const answer = await fetch(asked, left);
        if (answer !== undefined && !left()) data.value = { year: asked, data: answer };
      } catch (error) {
        if (!(error instanceof ApiError)) throw error;
        if (left()) return;
        if (error.status === 401) signedOut();
        else if (error.status === 403) withoutRole.value = true;
        else failure.value = error.message;
      }
    });
  }

  watch(year, load);
  onMounted(load);
  onUnmounted(() => {
    latest += 1;
  });

  return { year, show, data, failure, withoutRole, load };
}
