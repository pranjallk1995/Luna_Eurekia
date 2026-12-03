/** Small helpers shared across the app. */

/** The server's reason for a failure, or a fallback when there is none. */
export const messageOf = (failure: unknown, fallback: string): string =>
  (failure instanceof Error && failure.message) || fallback;

/** A remembered choice; the app works the same when browser storage is unavailable. */
export function remembered<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  try {
    const value = localStorage.getItem(key) as T | null;
    return value && allowed.includes(value) ? value : fallback;
  } catch {
    return fallback;
  }
}

export function remember(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
    // A private window may refuse storage; the choice just lasts until reload.
  }
}

/**
 * The pages to show, with null for a gap: always seven slots once there are more than
 * seven pages, so the buttons do not shift as you move through them.
 */
export function pageSlots(page: number, count: number): (number | null)[] {
  const all = Array.from({ length: count }, (_, index) => index);
  if (count <= 7) return all;
  const last = count - 1;
  if (page <= 3) return [...all.slice(0, 5), null, last];
  if (page >= last - 3) return [0, null, ...all.slice(last - 4)];
  return [0, null, page - 1, page, page + 1, null, last];
}
