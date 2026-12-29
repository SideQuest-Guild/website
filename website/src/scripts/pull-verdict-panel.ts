// "What went wrong" and "Before the pull" on /pulls/pull/: the wipe in one sentence, how it unfolded, and who came
// without a flask, food or a class buff. pull-verdict.ts and pull-readiness.ts work it out.
import { escapeHtml, requireElement, type PullDetail, type PullReportFight, type RaidGuideDataBoss } from "./api";
import { absentClasses, gapLines, gaps, readinessOf } from "./pull-readiness";
import { characterLink } from "./pull-report";
import { characterSlug, type Role } from "./pull-report-totals";
import { formatDuration, specClass } from "./pull-review-helpers";
import { comparePulls, discordText, verdictOf } from "./pull-verdict";

const numbers = new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 });
const MAX_KILLERS = 5;
const short = (name: string) => escapeHtml(name.replace(/^(Flask|Elixir) of (the )?| (food|Elixir)$/g, ""));

export function setupVerdict(
  detail: PullDetail,
  roles: Map<number, Role>,
  unitName: (index: number) => string,
  watch: (ms: number) => void,
  signal: AbortSignal,
): { guide: (boss: RaidGuideDataBoss) => void; night: (fights: PullReportFight[]) => void } {
  const { summary } = detail;
  const body = requireElement("pull-verdict-body");
  const status = requireElement("pull-verdict-status");
  const ready = readinessOf(summary, roles);
  const lines = ready ? gapLines(ready, unitName) : [];
  let boss: RaidGuideDataBoss | null = null;
  let fights: PullReportFight[] = [];
  let verdict = verdictOf(summary, roles, boss, unitName);

  const player = (unit: number) =>
    `<span class="cls-${specClass(summary.units[unit]?.spec_id) ?? "unrecorded"}">${characterLink(unitName(unit), characterSlug(detail, unit))}</span>`;
  const players = (units: number[]) => [...new Set(units)].map(player).join(", ");

  function facts(): string {
    const rows: string[] = [];
    if (verdict.down.length) rows.push(`Already dead when it started: ${players(verdict.down)}.`);
    if (verdict.killAt != null) {
      rows.push(`Before that, the raid was on pace for a kill at <strong>${formatDuration(verdict.killAt)}</strong>.`);
    }
    if (verdict.lost >= 1) {
      rows.push(`Deaths cost about <strong>${Math.round(verdict.lost)}%</strong> of the raid's damage.`);
    }
    if (verdict.unhealed.length) {
      rows.push(`Low for 4 seconds or more without a healthstone or healing potion: ${players(verdict.unhealed)}.`);
    }
    return rows.length ? `<ul class="pull-verdict-facts">${rows.map((row) => `<li>${row}</li>`).join("")}</ul>` : "";
  }

  function comparison(): string {
    const rows = comparePulls(fights, detail.id);
    if (!rows.length) return "";
    return `<h3 class="pull-compare-title" id="h-pull-compare">Beside the night's other tries</h3>
      <table class="pull-compare" aria-labelledby="h-pull-compare">
      <thead><tr><td></td><th scope="col">Boss</th><th scope="col">Length</th><th scope="col">Raid DPS</th><th scope="col">Deaths</th></tr></thead>
      <tbody>${rows
        .map(
          (row) =>
            `<tr><th scope="row">${row.id === detail.id ? row.label : `<a href="/pulls/pull/?id=${row.id}">${row.label}</a>`}</th>
            <td>${row.left}</td><td>${formatDuration(row.length)}</td><td>${numbers.format(row.dps)}</td><td>${row.deaths}</td></tr>`,
        )
        .join("")}</tbody></table>`;
  }

  function render(): void {
    const steps = verdict.steps
      .map(
        (
          step,
        ) => `<li><button type="button" class="pull-death-jump" data-watch="${step.t}" aria-label="Replay ${formatDuration(step.t)}">${formatDuration(step.t)}</button>
          <div><p><strong>${escapeHtml(step.cause)}</strong> killed ${players(step.units)}</p>
          ${step.notes.map((note) => `<p class="aside">${escapeHtml(note)}</p>`).join("")}</div></li>`,
      )
      .join("");
    const killers = verdict.killers
      .slice(0, MAX_KILLERS)
      .map(
        (row) =>
          `<li><strong>${row.units.length}</strong><div><p>${escapeHtml(row.cause)}</p><p class="aside">${players(row.units)}</p></div></li>`,
      )
      .join("");
    const focus = verdict.focus
      .map((row) => `<li><strong>${escapeHtml(row.title)}.</strong> ${escapeHtml(row.text)}</li>`)
      .join("");
    body.innerHTML = `<p class="pull-verdict-headline" data-result="${detail.success ? "kill" : "wipe"}">${escapeHtml(verdict.headline)}</p>
      <p class="pull-verdict-detail">${verdict.start == null ? "" : `It started at ${formatDuration(verdict.start)}. `}${escapeHtml(verdict.detail)}</p>
      ${steps ? `<ol class="pull-verdict-steps">${steps}</ol>` : ""}
      ${verdict.more ? `<p class="aside">${verdict.more} more ${verdict.more === 1 ? "death" : "deaths"} after that.</p>` : ""}
      ${facts()}
      <div class="pull-verdict-columns">
        ${killers ? `<div><h3>What killed people</h3><ol class="pull-killers">${killers}</ol></div>` : ""}
        ${focus ? `<div><h3>From the raid guide</h3><ul class="pull-coach-next">${focus}</ul></div>` : ""}
      </div>
      ${comparison()}`;
  }

  function renderReadiness(): void {
    const home = requireElement("pull-readiness-body");
    if (!ready) {
      home.innerHTML = `<p class="aside">This pull was uploaded without buffs. Companion 0.18 and newer send everyone's flask, elixirs, food and class buffs.</p>`;
      return;
    }
    const lacking = ready.filter((row) => gaps(row) > 0).length;
    const summaryLines = [
      ...lines.map(({ what, who }) => `<li><strong>${what}:</strong> ${who.map(escapeHtml).join(", ")}</li>`),
      ...absentClasses(summary).map(
        ([buff, klass]) => `<li><strong>Nobody could cast ${buff}:</strong> no ${klass} in the raid</li>`,
      ),
    ];
    const none = `<span class="pull-missing">None</span>`;
    home.innerHTML = `${
      summaryLines.length
        ? `<ul class="pull-verdict-facts">${summaryLines.join("")}</ul>`
        : `<p>Everyone had a flask, an elixir, food and every class buff.</p>`
    }
      <details class="pull-prep"><summary>Everyone's buffs <span class="aside">${lacking} of ${ready.length} missing something</span></summary>
      <table><thead><tr><th scope="col">Player</th><th scope="col">Flask</th><th scope="col">Elixirs</th><th scope="col">Food</th><th scope="col">Missing buffs</th></tr></thead>
      <tbody>${ready
        .map(
          (row) => `<tr><th scope="row">${player(row.unit)}</th>
          <td data-label="Flask">${row.flask ? short(row.flask) : none}</td>
          <td data-label="Elixirs">${[...row.elixirs, ...row.extras].map(short).join(", ") || none}</td>
          <td data-label="Food">${row.food ? short(row.food) : none}</td>
          <td data-label="Missing buffs">${row.missing.length ? `<span class="pull-missing">${row.missing.join(", ")}</span>` : "—"}</td></tr>`,
        )
        .join("")}</tbody></table></details>`;
  }

  body.addEventListener(
    "click",
    (event) => {
      const button = (event.target as Element).closest<HTMLButtonElement>("button[data-watch]");
      if (button) watch(Number(button.dataset.watch));
    },
    { signal },
  );
  requireElement("pull-verdict-copy").addEventListener(
    "click",
    () => {
      const url = new URL(`/pulls/pull/?id=${detail.id}`, location.origin).href;
      navigator.clipboard.writeText(discordText(verdict, detail, lines, unitName, url)).then(
        () => (status.textContent = "Copied. Paste it in Discord."),
        () => (status.textContent = "Couldn't copy. Allow clipboard access and try again."),
      );
    },
    { signal },
  );
  requireElement("pull-verdict-title").textContent = detail.success ? "How it went" : "What went wrong";
  render();
  renderReadiness();
  return {
    guide: (next) => {
      boss = next;
      verdict = verdictOf(summary, roles, boss, unitName);
      render();
    },
    night: (next) => {
      fights = next;
      render();
    },
  };
}
