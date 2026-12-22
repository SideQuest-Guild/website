import type { CharClass, PlayerThroughput, PullDeath, PullSummary, TalentTree } from "./api";

export type RotationGuide = {
  className: CharClass;
  role: PlayerThroughput["role"];
  tree: string;
  priority: string;
  spells: string[];
  talents: { name: string; why: string }[];
  gear: string;
  sources: { name: string; url: string }[];
};

export type PlayerCast = NonNullable<PullSummary["player_casts"]>[number];

// Battle.net labels several trees differently from the guides. Class IDs by themselves do not identify a build.
function treeKey(name: string): string {
  return name.toLowerCase().replace(/ (combat|magic)$/, "");
}

export function matchRotation(
  candidates: RotationGuide[],
  points: { name: string; points: number }[],
  casts: PlayerCast[],
): RotationGuide | undefined {
  if (candidates.length === 1) return candidates[0];
  // Don't pick a tree from incidental shared spells. Ties need a choice from the player.
  const max = Math.max(0, ...points.map((tree) => tree.points));
  const dominant = points.filter((tree) => max > 0 && tree.points === max);
  const byTree = candidates.filter((guide) => dominant.some((tree) => treeKey(tree.name) === treeKey(guide.tree)));
  if (byTree.length === 1) return byTree[0];
  const options = byTree.length ? byTree : candidates;
  const observed = new Set(casts.map((cast) => cast.spell.toLowerCase()));
  const matches = options.filter((guide) =>
    guide.spells.some(
      (spell) =>
        observed.has(spell.toLowerCase()) && !options.some((other) => other !== guide && other.spells.includes(spell)),
    ),
  );
  return matches.length === 1 ? matches[0] : undefined;
}

export function talentAdvice(guide: RotationGuide, trees: TalentTree[], ranks: Map<number, number>): string[] {
  // A short or unknown tree could be a levelling character, a partial log or a different game build.
  if (Array.from(ranks.values()).reduce((total, rank) => total + rank, 0) !== 51) return [];
  const nodes = trees.flatMap((tree) => tree.nodes);
  return guide.talents.flatMap(({ name, why }) => {
    const node = nodes.find((n) => n.name.toLowerCase() === name.toLowerCase());
    if (!node) return [];
    const rank = ranks.get(node.id) ?? 0;
    return rank < node.max_rank ? [`${name} (${rank}/${node.max_rank}): ${why}`] : [];
  });
}

export type Evidence = {
  casts: PlayerCast[];
  counts: Map<string, number>;
  deaths: PullDeath[];
  gap?: { start: number; ms: number };
};

export function castEvidence(summary: PullSummary, index: number): Evidence {
  const casts = summary.player_casts?.filter((cast) => cast.unit === index) ?? [];
  const counts = new Map<string, number>();
  const deaths = summary.deaths.filter((death) => death.unit === index);
  let gap: { start: number; ms: number } | undefined;
  for (const [i, cast] of casts.entries()) {
    counts.set(cast.spell, (counts.get(cast.spell) ?? 0) + 1);
    const previous = casts[i - 1];
    if (!previous) continue;
    const ms = cast.t - previous.t;
    if (ms >= 5000 && ms > (gap?.ms ?? 0) && !deaths.some((d) => d.t >= previous.t && d.t <= cast.t)) {
      gap = { start: previous.t, ms };
    }
  }
  return { casts, counts, gap, deaths };
}
