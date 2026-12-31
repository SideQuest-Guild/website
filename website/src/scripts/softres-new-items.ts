/** What joined a sheet's loot since this browser last looked at it. */
import type { SoftresItem } from "./softres";

const seenKey = (code: string) => `softres-items:${code}`;

/** `seen` is null on a browser's first visit. Then only a player who already saved reserves has been here before, and
 * what counts is anything added to the raid after `savedAt`. */
export function newItems(
  items: Iterable<SoftresItem>,
  seen: ReadonlySet<number> | null,
  savedAt: string | null | undefined,
): SoftresItem[] {
  if (seen) return [...items].filter((item) => !seen.has(item.id));
  if (!savedAt) return [];
  const saved = Date.parse(savedAt);
  return [...items].filter((item) => item.added != null && Date.parse(item.added) > saved);
}

export function loadSeenItems(code: string): Set<number> | null {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(seenKey(code)) ?? "null");
    return Array.isArray(saved) ? new Set(saved) : null;
  } catch {
    return null;
  }
}

export function saveSeenItems(code: string, seen: ReadonlySet<number>): void {
  try {
    localStorage.setItem(seenKey(code), JSON.stringify([...seen]));
  } catch {
    // Storage blocked: the notice still closes until the page is loaded again.
  }
}
