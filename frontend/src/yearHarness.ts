import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, vi } from 'vitest';

import App from './App.vue';

const PERSON = { id: 'p', naam: 'Tess Team', rollen: [] };

/** Asked for the tabs, or for the line on the overview about what waits, and not for what a screen shows. */
const forTheTab = (path: string) =>
  path === '/aanvragen' ||
  path === '/mandaten' ||
  (path.endsWith('/geschiedenis') && !location.search.includes('deel=geschiedenis'));

/** The API with an answer per path, and every path that was asked. */
export function serve(answers: Record<string, unknown>, otherwise = 401): string[] {
  const asked: string[] = [];
  vi.stubGlobal('fetch', (url: string) => {
    const path = url.replace('/api/v1', '');
    const tab = forTheTab(path);
    if (path !== '/ik' && path !== '/personen' && !tab) asked.push(path);
    const found = path === '/ik' || path in answers;
    return Promise.resolve({
      ok: found,
      status: found ? 200 : tab ? 403 : otherwise,
      json: () => Promise.resolve(path === '/ik' ? PERSON : found ? answers[path] : { detail: 'Nu niet.' }),
    });
  });
  return asked;
}

export type Reply = [status: number, body?: unknown];

/** The API as a function of the path, with every path that was asked. A reply can be held back. */
export function api(reply: (path: string) => Reply | Promise<Reply>): string[] {
  const asked: string[] = [];
  vi.stubGlobal('fetch', async (url: string) => {
    const path = url.replace('/api/v1', '');
    const tab = forTheTab(path);
    if (path !== '/ik' && path !== '/personen' && !tab) asked.push(path);
    // Someone of the team, who does not get the people, the history or the mandates.
    const refused = path === '/personen' || tab;
    const [status, body] = path === '/ik' ? [200, PERSON] : refused ? [403, {}] : await reply(path);
    return { ok: status < 300, status, json: () => Promise.resolve(body) };
  });
  return asked;
}

export function held(): { answer: Promise<void>; release: () => void } {
  let release = () => {};
  const answer = new Promise<void>((resolve) => (release = resolve));
  return {
    answer,
    release: () => {
      release();
    },
  };
}

export const announced = (wrapper: VueWrapper) => wrapper.find('nldd-visually-hidden[role="status"]').text();

export async function screen(address: string): Promise<VueWrapper> {
  history.replaceState(null, '', address);
  const wrapper = mount(App);
  await flushPromises();
  return wrapper;
}

/** Every amount that the screen shows, in an attribute or as text. */
export function shown(wrapper: VueWrapper): string[] {
  return (wrapper.html().replaceAll('&nbsp;', '\u00a0').match(/-?€\s-?[\d.]+(,\d\d)?/g) ?? []).sort();
}

export function cleanUp(): void {
  // A screen that stays mounted keeps listening to the address.
  enableAutoUnmount(afterEach);
  afterEach(() => {
    vi.unstubAllGlobals();
  });
}
