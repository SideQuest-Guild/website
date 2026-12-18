import type { PullHit, PullSummary } from "./api";
import { POOL_MARKER_MS, type Effect } from "./pull-effects";
import { normalizeGuideName, projectPosition, sampleTrackAt } from "./pull-review-helpers";

export type Moment = {
  t: number;
  kind: "cast" | "hit" | "heal" | "interrupt" | "debuff" | "dispel" | "death";
  effect?: Effect;
  caster?: number;
  unit: number | null;
  title: string;
  detail: string;
  amount: number;
};

export function timestamp(ms: number): string {
  const t = Math.floor(ms);
  return `${Math.floor(t / 60000)}:${String(Math.floor(t / 1000) % 60).padStart(2, "0")}.${String(t % 1000).padStart(3, "0")}`;
}

/** First event strictly after time; tied events stay individually addressable in log order. */
export function after(events: Moment[], time: number): number {
  let lo = 0,
    hi = events.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (events[mid]!.t <= time) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

export function combatEvents(summary: PullSummary, name: (unit: number) => string): Moment[] {
  const events: Moment[] = [];
  const addHit = ({ t, unit, source, spell, amount }: PullHit, heal = false) => {
    if (amount <= 0 || t < 0) return;
    const from = source == null || (source === unit && !heal) ? "" : ` · ${name(source)}`;
    events.push({ t, unit, kind: heal ? "heal" : "hit", title: name(unit), detail: `${spell}${from}`, amount });
  };
  for (const c of summary.enemy_casts) {
    const target = c.target == null ? "" : ` on ${name(c.target)}`;
    events.push({
      t: c.t,
      kind: "cast",
      caster: c.source,
      unit: c.target,
      title: c.spell,
      detail: `${name(c.source)} ${c.event === "start" ? "starts casting" : "casts"}${target}`,
      amount: 0,
    });
  }
  for (const row of summary.interrupts) {
    events.push({
      t: row.t,
      kind: "interrupt",
      unit: row.source,
      title: `${name(row.source)} interrupts ${row.extra_spell}`,
      detail: `${row.spell} · ${name(row.target)}`,
      amount: 0,
    });
  }
  for (const { unit, spell, t, end } of summary.debuff_windows ?? []) {
    const label = `${name(unit)} · ${spell}`;
    events.push({
      t,
      kind: "debuff",
      unit,
      title: label,
      amount: 0,
      detail: end == null ? "Active at fight end" : `Applied for ${((end - t) / 1000).toFixed(2)} s`,
      effect: { unit, label, end: end ?? summary.encounter.fight_ms + 1 },
    });
  }
  const decay = normalizeGuideName(summary.encounter.name) === "ancient of decay";
  for (const { t, source, target, spell, extra_spell } of summary.dispels) {
    const event: Moment = {
      t,
      kind: "dispel",
      unit: target,
      caster: source,
      amount: 0,
      title: `${name(target)} · ${extra_spell}`,
      detail: `${name(source)} dispels with ${spell}`,
    };
    if (decay && normalizeGuideName(extra_spell) === "mycosis") {
      // Sample once at the cleanse, never at the playhead or at the dispeller's feet.
      const { sample } = sampleTrackAt(summary.tracks.units[target] ?? [], 0, t);
      if (sample) {
        event.effect = {
          unit: target,
          label: `${name(target)} · Mycosis pool`,
          end: t + POOL_MARKER_MS,
          pool: projectPosition(sample.x, sample.y),
        };
        event.detail += " · Estimated pool";
      } else {
        event.detail += " · Position unknown";
      }
    }
    events.push(event);
  }
  // Never turn encounter totals or the last known blow (which has no timestamp) into timed hits.
  for (const hit of summary.damage_hits?.hits ?? []) addHit(hit);
  for (const death of summary.deaths) {
    for (const r of death.recap) {
      if (r.kind === "heal" || !summary.damage_hits) addHit({ ...r, unit: death.unit }, r.kind === "heal");
    }
    events.push({
      t: death.t,
      kind: "death",
      unit: death.unit,
      title: `${name(death.unit)} died`,
      detail: death.killing_blow?.spell ?? "Unknown cause",
      amount: 0,
    });
  }
  return events.toSorted((a, b) => a.t - b.t);
}
