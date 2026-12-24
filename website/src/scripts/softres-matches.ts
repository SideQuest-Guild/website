// Typo-tolerant character suggestions for the soft reserve sheet's identity picker. Merges the viewer's linked
// characters and the sheet's visible entries with `GET /api/softres/characters?q=` (typo-tolerant server-side,
// closest first, max 5). Owned by src/pages/softres/sheet/index.astro, which debounces calls and does the exact
// `/api/characters/{slug}` lookup once a name is picked.
//
// No runtime import of api.ts, so `node --test` can resolve this module directly.
import type { CharClass } from "./api";
import type { SoftresIdentity, SoftresSheet } from "./softres";

export type CharacterMatch = { name: string; wowClass: CharClass | null };

type SoftresCharacterSearchResult = { name: string; surname: string; class: CharClass | null; level: number };

const MAX_RESULTS = 5;

/** Restricted (OSA) Damerau-Levenshtein distance: insert/delete/substitute cost 1, an adjacent transposition
 * costs 1 too. */
export function damerauLevenshtein(a: string, b: string): number {
  const al = a.length;
  const bl = b.length;
  if (al === 0) return bl;
  if (bl === 0) return al;

  const d = Array.from({ length: al + 1 }, () => new Uint16Array(bl + 1));
  for (let i = 0; i <= al; i++) d[i][0] = i;
  for (let j = 0; j <= bl; j++) d[0][j] = j;

  for (let i = 1; i <= al; i++) {
    for (let j = 1; j <= bl; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost);
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) {
        d[i][j] = Math.min(d[i][j], d[i - 2][j - 2] + cost);
      }
    }
  }
  return d[al][bl];
}

/** One typo per ~3 letters, capped at 3. */
function allowedDistance(queryLength: number): number {
  return Math.min(3, Math.max(1, Math.round(queryLength / 3)));
}

/** Ranks and caps a candidate pool against a typed query: case-insensitive, prefix matches on the full name or
 * first name score best, everything else by Damerau-Levenshtein distance against either; candidates past
 * `allowedDistance` are dropped. Dedupes by name (first occurrence wins). */
export function rankCandidates(
  query: string,
  candidates: readonly CharacterMatch[],
  limit: number = MAX_RESULTS,
): CharacterMatch[] {
  const q = query.trim().toLowerCase();
  if (q.length < 2) return [];
  const allowed = allowedDistance(q.length);

  const seen = new Set<string>();
  const scored: { candidate: CharacterMatch; score: number }[] = [];
  for (const candidate of candidates) {
    const key = candidate.name.trim().toLowerCase();
    if (key.length === 0 || seen.has(key)) continue;
    seen.add(key);

    const first = key.split(" ")[0] ?? key;
    let score = damerauLevenshtein(q, key);
    if (first !== key) score = Math.min(score, damerauLevenshtein(q, first));
    if (key.startsWith(q) || first.startsWith(q)) score = Math.min(score, 0);

    if (score <= allowed) scored.push({ candidate, score });
  }

  scored.sort((a, b) => a.score - b.score || a.candidate.name.localeCompare(b.candidate.name));
  return scored.slice(0, limit).map((s) => s.candidate);
}

/**
 * Suggests up to {@link MAX_RESULTS} characters close to `query`, merging the viewer's linked characters, the
 * sheet's visible entries (already server-withheld when hidden), and the typo-tolerant
 * `GET /api/softres/characters?q=` search. Returns `[]` under 2 letters without any network call. Never rejects:
 * an aborted or failed search just falls back to the linked/visible candidates.
 */
export async function characterMatches(
  query: string,
  identity: SoftresIdentity,
  sheet: SoftresSheet,
  signal: AbortSignal,
): Promise<CharacterMatch[]> {
  const q = query.trim();
  if (q.length < 2) return [];

  const candidates: CharacterMatch[] = [
    ...identity.characters.map((c) => ({ name: `${c.name} ${c.surname}`.trim(), wowClass: c.class })),
    ...sheet.entries
      .filter((e) => e.character.trim().length > 0)
      .map((e) => ({ name: e.character, wowClass: e.class })),
  ];

  if (q.length < 3) return rankCandidates(q, candidates);
  try {
    const response = await fetch(`/api/softres/characters?q=${encodeURIComponent(q)}`, {
      credentials: "same-origin",
      signal,
    });
    if (response.ok) {
      const rows = (await response.json()) as SoftresCharacterSearchResult[];
      candidates.push(...rows.map((r) => ({ name: `${r.name} ${r.surname}`.trim(), wowClass: r.class })));
    }
  } catch {
    // Network failure or aborted signal: fall back to the linked/visible candidates already gathered.
  }

  return rankCandidates(q, candidates, MAX_RESULTS);
}
