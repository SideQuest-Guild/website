import type { SoftresItem } from "./softres";

/** GET /api/softres/raids/{slug}/suggestions. Gains are spec-weighted points, not percentages. */
export type RaidSuggestions = {
  specs: { key: string; label: string }[];
  spec: string;
  character: string | null;
  items: { id: number; score: number; gain: number | null; replaces: string | null; becomes: string | null }[];
  usable: number[];
};

function reasonFor(entry: RaidSuggestions["items"][number]): string {
  const token = entry.becomes ? `Trades for ${entry.becomes}.` : "";
  if (entry.gain !== null && entry.gain > 0 && entry.replaces) {
    return `${token} Possible upgrade over ${entry.replaces}.`.trim();
  }
  return token || (entry.replaces ? `Compare with ${entry.replaces}.` : "");
}

/** Keep server rank within each group. Known downgrades still appear under All loot. */
export function recommendLoot(items: SoftresItem[], data: RaidSuggestions): { item: SoftresItem; reason: string }[] {
  const itemById = new Map(items.map((item) => [item.id, item]));
  const usable = new Set(data.usable);

  const candidates = data.items
    .filter((entry) => (entry.gain ?? 0) >= 0 && usable.has(entry.id) && itemById.has(entry.id))
    .map((entry) => ({ entry, item: itemById.get(entry.id)! }));

  const upgrades = candidates.filter(({ entry }) => entry.gain !== null && entry.gain > 0);
  const rest = candidates.filter(({ entry }) => !(entry.gain !== null && entry.gain > 0));

  return [...upgrades, ...rest].slice(0, 8).map(({ entry, item }) => ({ item, reason: reasonFor(entry) }));
}
