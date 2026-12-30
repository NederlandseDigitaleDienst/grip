let queue: Promise<unknown> = Promise.resolve();

/**
 * One piece of work at a time, over the whole app: a request about the budget makes RegelHet compute a whole year,
 * and a few at once can use up its memory.
 */
export function inTurn<T>(work: () => Promise<T>): Promise<T> {
  const done = queue.then(work, work);
  queue = done.catch(() => undefined);
  return done;
}
