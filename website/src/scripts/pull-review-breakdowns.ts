import { classLabel, escapeHtml, requireElement, type GameClass, type PullDetail } from "./api";
import { classIconHtml, loadGameArt } from "./art";
import { formatDuration, formatPercent, playerTotals, specClass } from "./pull-review-helpers";
import { rotationButton } from "./pull-rotation";
import { setupTablist } from "./tablist";

const TOP = 8;
const FIRST_DEATHS = 5;
const numbers = new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 });

function disclosure(button: HTMLElement, expanded: boolean, count: number, limit: number, noun: string): void {
  button.hidden = count <= limit;
  button.setAttribute("aria-expanded", String(expanded));
  button.textContent = expanded ? "Show fewer" : `Show all ${count} ${noun}`;
}

function meter(amount: number, max: number): string {
  return `<span class="pull-meter"><span style="width:${(amount / max) * 100}%"></span></span>`;
}

export function setupBreakdowns(
  detail: PullDetail,
  unitName: (index: number) => string,
  jump: (ms: number) => void,
  signal: AbortSignal,
): void {
  const { summary, fight_ms: duration } = detail;
  const ranking = requireElement("pull-ranking");
  const list = requireElement("pull-totals");
  const columns = requireElement("pull-columns");
  const aggregate = requireElement("pull-aggregate");
  const more = requireElement("pull-more-totals");
  const losses = requireElement("pull-deaths");
  const moreDeaths = requireElement("pull-more-deaths");
  const totals = playerTotals(summary);
  const damage = totals.filter((p) => p.damage_done > 0);
  const healing = totals.filter((p) => p.healing_done > 0).toSorted((a, b) => b.healing_done - a.healing_done);
  const damageSum = damage.reduce((sum, p) => sum + p.damage_done, 0);
  const healSum = healing.reduce((sum, p) => sum + p.healing_done, 0);
  const maxDmg = damage[0]?.damage_done ?? 1;
  const maxHeal = healing[0]?.healing_done ?? 1;
  const rate = (amount: number) => (duration > 0 ? numbers.format((amount * 1000) / duration) : "—");
  let classes: GameClass[] = [];
  let expanded = false;
  let expandedDeaths = false;

  function player(index: number | null, summons = 0, withRotation = false): string {
    const klass = index == null ? null : specClass(summary.units[index]?.spec_id);
    const name = index == null ? "Unattributed summons" : unitName(index);
    const label = klass ? classLabel(klass) : "";
    const icon = classIconHtml(classes, klass, 26);
    const extra = summons && index != null ? ` · ${summons} summon${summons === 1 ? "" : "s"}` : "";
    return `<span class="pull-player cls-${klass ?? "unrecorded"}">
      <span class="pull-portrait" data-class="${klass ?? ""}" title="${label}">${icon || label.slice(0, 2)}</span>
      <span>${escapeHtml(name)}<small>${label}${extra}</small>${
        withRotation && index != null
          ? rotationButton(
              index,
              name,
              detail.review?.analysis?.players.some((p) => p.unit === index && p.verdict === "short") ?? false,
            )
          : ""
      }</span></span>`;
  }

  function renderRanking(): void {
    const mode = ranking.getAttribute("aria-labelledby");
    const all = mode === "metric-All";
    const heals = mode === "metric-Heals";
    const entries = all ? totals : heals ? healing : damage;
    const sum = heals ? healSum : damageSum;
    const stat = heals ? "HPS" : "DPS";
    ranking.classList.toggle("pull-both", all);
    aggregate.textContent = all
      ? `${numbers.format(damageSum)} damage · ${numbers.format(healSum)} healing`
      : `Group ${stat} · ${rate(sum)}`;
    columns.innerHTML = `<span>#</span><span>Player</span>${all ? "<span>Damage</span><span>Healing</span>" : `<span>Share</span><span>${heals ? "Healing" : "Damage"}</span><span>${stat}</span>`}`;
    columns.hidden = entries.length === 0;
    list.innerHTML =
      entries
        .slice(0, expanded ? entries.length : TOP)
        .map((p, i) => {
          const amount = heals ? p.healing_done : p.damage_done;
          const klass = p.unit == null ? null : specClass(summary.units[p.unit]?.spec_id);
          const values = all
            ? `
        <span class="pull-pair">${meter(p.damage_done, maxDmg)}${numbers.format(p.damage_done)}</span>
        <span class="pull-pair pull-healing">${meter(p.healing_done, maxHeal)}${numbers.format(p.healing_done)}</span>`
            : `
        <span class="pull-share">${meter(amount, heals ? maxHeal : maxDmg)}<span>${((100 * amount) / sum).toFixed(1)}%</span></span>
        <span class="pull-amount">${numbers.format(amount)}</span><strong>${rate(amount)}</strong>`;
          return `<li class="pull-board-line cls-${klass ?? "unrecorded"}"><span class="pull-rank">${i + 1}</span>${player(p.unit, p.summons, true)}${values}</li>`;
        })
        .join("") || `<li class="aside">No ${all ? "totals" : heals ? "healing" : "damage"} recorded.</li>`;
    disclosure(more, expanded, entries.length, TOP, "entries");
  }

  function renderDeaths(): void {
    const { deaths } = summary;
    requireElement("pull-death-count").textContent =
      deaths.length === 0
        ? "No deaths this pull."
        : `${deaths.length} ${deaths.length === 1 ? "death" : "deaths"} · Select a time to replay the lead-up.`;
    losses.innerHTML = deaths
      .slice(0, expandedDeaths ? deaths.length : FIRST_DEATHS)
      .map((death) => {
        const time = formatDuration(death.t);
        const blow = escapeHtml(death.killing_blow.spell);
        const events = death.recap
          .map(
            (row) => `<li><time>${formatDuration(row.t)}</time>
        <span>${escapeHtml(row.spell)}<small>${escapeHtml(unitName(row.source))}</small></span>
        <span class="${row.kind === "heal" ? "pull-healing" : "role-dps"}">${row.kind === "heal" ? "+" : "−"}${numbers.format(row.amount)}</span>
        <span>${formatPercent(row.hp_pct)} HP</span></li>`,
          )
          .join("");
        const info = `${player(death.unit)}<span class="pull-death-blow">${blow}</span>`;
        return `<li class="pull-death"><button type="button" class="pull-death-jump" data-jump="${death.t}" aria-label="Replay ${escapeHtml(unitName(death.unit))} at ${time}">${time}</button>
        ${events ? `<details><summary title="Last 10 seconds">${info}</summary><div class="pull-death-recap">Last 10 seconds<ul>${events}</ul></div></details>` : `<div class="pull-fatal">${info}</div>`}</li>`;
      })
      .join("");
    disclosure(moreDeaths, expandedDeaths, deaths.length, FIRST_DEATHS, "deaths");
  }

  setupTablist(requireElement("pull-metrics"), (tab) => {
    ranking.setAttribute("aria-labelledby", tab.id);
    expanded = false;
    renderRanking();
  });
  more.addEventListener(
    "click",
    () => {
      expanded = !expanded;
      renderRanking();
      if (!expanded) ranking.scrollIntoView({ block: "nearest" });
    },
    { signal },
  );
  moreDeaths.addEventListener(
    "click",
    () => {
      expandedDeaths = !expandedDeaths;
      renderDeaths();
      if (!expandedDeaths) losses.scrollIntoView({ block: "nearest" });
    },
    { signal },
  );
  losses.addEventListener(
    "click",
    (event) => {
      const button = (event.target as Element).closest<HTMLButtonElement>("[data-jump]");
      if (button) jump(Number(button.dataset.jump));
    },
    { signal },
  );
  renderRanking();
  renderDeaths();
  // Art is optional. Populate just the reserved slots so a slow catalog doesn't close an open recap.
  void loadGameArt().then((art) => {
    if (signal.aborted || !art.length) return;
    classes = art;
    for (const slot of document.querySelectorAll<HTMLElement>(".pull-portrait")) {
      const icon = classIconHtml(art, slot.dataset.class, 26);
      if (icon) slot.innerHTML = icon;
    }
  });
}
