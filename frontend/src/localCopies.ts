/** What someone typed in a draft, kept in this browser until it has a connection again (GDR 0035). */

const PREFIX = 'grip-concept-';

/** Of one person, because what someone typed is never stored in the name of someone else. */
export const localCopy = (person: string, draft: string) => `${PREFIX}${person}-${draft}`;

/** Leave nothing of a draft on this device, except what this person typed. After signing out that is nobody. */
export async function forgetLocalCopies(except?: string): Promise<void> {
  try {
    for (const { name } of await indexedDB.databases()) {
      if (!name?.startsWith(PREFIX) || (except && name.startsWith(localCopy(except, '')))) continue;
      indexedDB.deleteDatabase(name);
    }
  } catch (error) {
    // A browser that keeps nothing has nothing to forget.
    console.error(error);
  }
}

/** Says that this tab uses a copy. What it gives ends that, and tells whether no other tab uses it. */
export function useLocalCopy(name: string): () => Promise<boolean> {
  // Only there over https, and on localhost.
  const locks = (navigator as { locks?: LockManager }).locks;
  if (!locks) return () => Promise.resolve(true);
  let end: () => void;
  const ended = new Promise<void>((resolve) => {
    end = resolve;
  });
  const using = locks.request(name, { mode: 'shared' }, () => ended);
  return async () => {
    end();
    await using;
    return locks.request(name, { ifAvailable: true }, (lock) => lock !== null);
  };
}
