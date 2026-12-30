// The Trends tab of a character page: how they did in every pull of each boss, night by night, wipes included.
import { escapeHtml, requireElement, type BossTrend, type TrendNight } from "./api";
import { memberTab } from "./member-tab";
import { formatPercent } from "./pull-review-helpers";
import { perSecond, summarizeBoss, type BossSummary, type NightTotals } from "./trend-totals";

/** More bars than this are too thin to read on a phone. */
const MAX_BARS = 40;
const numbers = new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 });
const day = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" });
const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? "" : "s"}`;
const percent = (value: number) => `${Math.round(value)}%`;
const dayOf = (night: TrendNight) => day.format(new Date(night.pulls[0]!.started_at));

function result({ kills, best }: NightTotals): string {
  if (kills) return `<span class="char-kill">${kills === 1 ? "Killed" : plural(kills, "kill")}</span>`;
  return best == null ? "Wiped" : `Best ${formatPercent(best)}`;
}

/** One bar a pull, in order, with a gap between nights. */
function bars(boss: BossTrend, metric: BossSummary["metric"]): string {
  const pulls = boss.nights
    .flatMap((night) => night.pulls.map((pull, i) => ({ pull, first: i === 0 })))
    .slice(-MAX_BARS)
    .map(({ pull, first }) => ({
      first,
      kill: pull.success,
      value: perSecond(metric === "hps" ? pull.healing : pull.damage, pull.fight_ms),
    }));
  const top = Math.max(1, ...pulls.map((pull) => pull.value));
  return `<span class="trend-bars" aria-hidden="true">${pulls
    .map(
      ({ first, kill, value }) =>
        `<i class="${first ? "first" : ""} ${kill ? "kill" : ""}" style="height:${((100 * value) / top).toFixed(1)}%"></i>`,
    )
    .join("")}</span>`;
}

function nightRows(night: TrendNight, totals: NightTotals, metric: BossSummary["metric"]): string {
  const report = `/pulls/pull/?id=${encodeURIComponent(night.pulls[0]!.id)}&amp;fights=all`;
  return `<tbody>
    <tr class="trend-night"><th scope="rowgroup"><a href="${report}">${dayOf(night)}</a>${night.pug ? " <small>My PUG</small>" : ""}</th>
      <td>${result(totals)}</td><td>${numbers.format(totals[metric])}</td><td>${percent(totals.alive)}</td><td>${percent(totals.raidAlive)}</td></tr>
    ${night.pulls
      .map((pull, i) => {
        const share = (ms: number) => percent(pull.fight_ms ? (100 * ms) / pull.fight_ms : 0);
        const left = pull.boss_hp_pct_end;
        return `<tr><th scope="row"><a href="/pulls/pull/?id=${encodeURIComponent(pull.id)}">Pull ${i + 1}</a></th>
          <td>${pull.success ? `<span class="char-kill">Kill</span>` : left == null ? "Wipe" : `Wipe ${formatPercent(left)}`}</td>
          <td>${numbers.format(perSecond(metric === "hps" ? pull.healing : pull.damage, pull.fight_ms))}</td>
          <td>${share(pull.alive_ms)}</td><td>${share(pull.raid_alive_ms)}</td></tr>`;
      })
      .join("")}
  </tbody>`;
}

function bossRow(boss: BossTrend, open: boolean): string {
  const { metric, nights, change } = summarizeBoss(boss);
  const last = nights.at(-1)!;
  const unit = metric.toUpperCase();
  const pulls = nights.reduce((count, night) => count + night.pulls, 0);
  const trend =
    change == null
      ? ""
      : `<small class="${change > 0 ? "trend-up" : change < 0 ? "trend-down" : ""}">${
          change ? `${change > 0 ? "Up" : "Down"} ${Math.abs(change)}%` : "Same"
        } since ${dayOf(boss.nights.at(-2)!)}</small>`;
  return `<details class="trend-boss" ${open ? "open" : ""}>
    <summary>
      <span class="trend-name">${escapeHtml(boss.name)}<small>${plural(nights.length, "night")} · ${plural(pulls, "pull")} · ${result(last)}</small></span>
      ${bars(boss, metric)}
      <span class="trend-stat"><strong>${numbers.format(last[metric])}</strong> ${unit}${trend}</span>
      <span class="trend-stat"><strong>${percent(last.alive)}</strong> alive<small>Raid ${percent(last.raidAlive)}</small></span>
    </summary>
    <table class="char-parses"><thead><tr><th scope="col">Night</th><th scope="col">Result</th><th scope="col">${unit}</th><th scope="col">Alive</th><th scope="col">Raid</th></tr></thead>
    ${boss.nights
      .map((night, i) => nightRows(night, nights[i]!, metric))
      .toReversed()
      .join("")}</table>
  </details>`;
}

/** Returns the loader for the first time the tab opens. */
export function setupCharacterTrends(slug: string, signal: AbortSignal): () => void {
  const status = requireElement("char-trends-status");
  const list = requireElement("char-trends-list");
  return memberTab<BossTrend[]>({
    key: "trends",
    url: `/api/characters/${encodeURIComponent(slug)}/trends`,
    visitors: "Trends are for guild members.",
    outsiders: "Only SideQuest guild members can see trends.",
    failed: "Couldn't load this character's trends.",
    signal,
    render(bosses) {
      status.textContent = bosses.length
        ? "Every logged pull, wipes included. Each bar is a pull; the numbers are for the last night. Alive is how much of the fight they were on their feet."
        : "No logged pulls for this character yet.";
      const zones = Map.groupBy(bosses, (boss) => boss.zone);
      list.innerHTML = [...zones]
        .map(
          ([zone, rows]) =>
            `<section><h2 class="sub-title">${escapeHtml(zone)}</h2>${rows.map((boss) => bossRow(boss, boss === bosses[0])).join("")}</section>`,
        )
        .join("");
    },
  });
}
