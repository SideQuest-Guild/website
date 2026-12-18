import type { PullHit, PullSummary } from "./api";

export type Moment = {
  t: number;
  kind: "cast" | "hit" | "heal" | "interrupt" | "dispel" | "death";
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
  for (const kind of ["interrupt", "dispel"] as const) {
    for (const row of kind === "interrupt" ? summary.interrupts : summary.dispels) {
      events.push({
        t: row.t,
        kind,
        unit: row.source,
        title: `${name(row.source)} ${kind === "interrupt" ? "interrupts" : "dispels"} ${row.extra_spell}`,
        detail: `${row.spell} · ${name(row.target)}`,
        amount: 0,
      });
    }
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
