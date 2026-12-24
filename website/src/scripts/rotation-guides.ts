import type { CharClass, PlayerThroughput, PullDeath, PullSummary, TalentTree } from "./api";

/** One instruction. Only say what a recording can back up: no reminders for buffs cast before the pull, and no spells
 * that need a creature type, since logs hold neither. */
export type PriorityStep = {
  /** Talents (as Battle.net names them) this step needs a point in, for a spell or proc they give. A step with any
   * is left out when no build was recorded. */
  needs?: string[];
  text: string;
};

export type RotationGuide = {
  className: CharClass;
  role: PlayerThroughput["role"];
  tree: string;
  priority: PriorityStep[];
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

/** The named node across every tree, matched case-insensitively (Battle.net's own spelling). */
function findNode(trees: TalentTree[], name: string) {
  return trees.flatMap((tree) => tree.nodes).find((n) => n.name.toLowerCase() === name.toLowerCase());
}

/** Whether the recorded build has spent at least one point in the named talent node. `false` for a node this
 * tree set doesn't recognize (a different spec or a stray id), same as having no points in it. */
export function hasTalent(trees: TalentTree[], ranks: Map<number, number>, name: string): boolean {
  const node = findNode(trees, name);
  return !!node && (ranks.get(node.id) ?? 0) > 0;
}

export function talentAdvice(guide: RotationGuide, trees: TalentTree[], ranks: Map<number, number>): string[] {
  // A short or unknown tree could be a levelling character, a partial log or a different game build.
  if (Array.from(ranks.values()).reduce((total, rank) => total + rank, 0) !== 51) return [];
  return guide.talents.flatMap(({ name, why }) => {
    const node = findNode(trees, name);
    if (!node) return [];
    const rank = ranks.get(node.id) ?? 0;
    return rank < node.max_rank ? [`${name} (${rank}/${node.max_rank}): ${why}`] : [];
  });
}

/** The talents logged with a pull, or `null` when none were. */
export type LoggedTalents = { trees: TalentTree[]; ranks: Map<number, number> } | null;

function stepAllowed(step: PriorityStep, build: LoggedTalents): boolean {
  return !step.needs || (!!build && step.needs.every((name) => hasTalent(build.trees, build.ranks, name)));
}

/** The "Next pull" paragraph: the steps this player's talents allow, in guide order. */
export function priorityText(guide: RotationGuide, build: LoggedTalents): string {
  return guide.priority
    .filter((step) => stepAllowed(step, build))
    .map((step) => step.text)
    .join(" ");
}

/** Whether this player can cast `spell`: not when it is itself a talent they lack. */
export function spellAllowed(guide: RotationGuide, spell: string, build: LoggedTalents): boolean {
  const taught = guide.priority.some(({ needs }) => needs?.includes(spell));
  return !taught || (!!build && hasTalent(build.trees, build.ranks, spell));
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
