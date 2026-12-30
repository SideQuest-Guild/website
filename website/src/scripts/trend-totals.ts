// What a night of pulls adds up to for one character. Pure, so it's unit-tested directly (trend-totals.test.ts).
import type { BossTrend, TrendPull } from "./api";

export type NightTotals = {
  pulls: number;
  kills: number;
  /** The least health the boss had left on a wipe, or null when no pull recorded it. */
  best: number | null;
  /** Percent of the time spent fighting that they, and everyone on average, were on their feet. */
  alive: number;
  raidAlive: number;
  dps: number;
  hps: number;
};

export const perSecond = (amount: number, ms: number): number => (ms > 0 ? (amount * 1000) / ms : 0);

/** Added up over the night, so a ten-second reset weighs next to nothing. */
export function nightTotals(pulls: TrendPull[]): NightTotals {
  let [damage, healing, fight, alive, raidAlive, kills] = [0, 0, 0, 0, 0, 0];
  let best: number | null = null;
  for (const pull of pulls) {
    damage += pull.damage;
    healing += pull.healing;
    fight += pull.fight_ms;
    alive += pull.alive_ms;
    raidAlive += pull.raid_alive_ms;
    kills += Number(pull.success);
    const left = pull.success ? null : pull.boss_hp_pct_end;
    if (left != null && (best == null || left < best)) best = left;
  }
  return {
    pulls: pulls.length,
    kills,
    best,
    alive: fight ? (100 * alive) / fight : 0,
    raidAlive: fight ? (100 * raidAlive) / fight : 0,
    dps: perSecond(damage, fight),
    hps: perSecond(healing, fight),
  };
}

export type BossSummary = {
  /** What they did most on the last night: heal or deal damage. */
  metric: "dps" | "hps";
  nights: NightTotals[];
  /** Percent more or less than the night before; null for a first night, or one spent in the other role. */
  change: number | null;
};

const role = (night: NightTotals) => (night.hps > night.dps ? "hps" : "dps");

export function summarizeBoss(boss: BossTrend): BossSummary {
  const nights = boss.nights.map((night) => nightTotals(night.pulls));
  const last = nights.at(-1)!;
  const before = nights.at(-2);
  const metric = role(last);
  const comparable = before && before[metric] > 0 && role(before) === metric;
  return {
    metric,
    nights,
    change: comparable ? Math.round((100 * last[metric]) / before[metric] - 100) : null,
  };
}
