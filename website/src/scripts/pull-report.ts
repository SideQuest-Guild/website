// The raid report on /pulls/pull/: the night's fights on the left, and damage, healing, damage taken and deaths for
// whichever of them are ticked. It opens on the pull in the address; `?fights=kills` or `?fights=all` opens the night.
import {
  apiFetch,
  classLabel,
  escapeHtml,
  requireElement,
  type GameClass,
  type PullDetail,
  type PullParses,
  type PullReportFight,
  type PullWclParse,
} from "./api";
import { classIconHtml, loadGameArt, specIconHtml } from "./art";
import { loadWowheadTooltips, refreshWowheadLinks } from "./items";
import { setupGraph } from "./pull-report-chart";
import { averageParse, characterSlug, combineFights, fightOf } from "./pull-report-totals";
import { formatDuration, formatPercent, wclBadge } from "./pull-review-helpers";

const TOP = 10;
const FIRST_DEATHS = 6;
const numbers = new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 });
const clock = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });

type Row = { label: string; css: string; amount: number; detail: string; parse?: number };

export function characterLink(name: string, slug: string | null | undefined): string {
  const label = escapeHtml(name);
  return slug
    ? `<a class="pull-character-link" href="/characters/detail/?slug=${encodeURIComponent(slug)}">${label}</a>`
    : `<span>${label}</span>`;
}

/** A spec or class icon in a square that already has its size, so rows don't move when the art arrives. */
export function portrait(classes: GameClass[], klass: string | null | undefined, size: number, spec?: string): string {
  const label = klass ? classLabel(klass) : "";
  const icon = specIconHtml(classes, klass, spec, size) || classIconHtml(classes, klass, size);
  return `<span class="pull-portrait" aria-hidden="true" data-class="${klass ?? ""}" data-spec="${escapeHtml(spec ?? "")}" data-size="${size}" title="${escapeHtml(spec ? `${spec} ${label}` : label)}">${icon || label.slice(0, 2)}</span>`;
}

/** Fills the squares already on the page. Rows aren't redrawn: that would close an open recap. */
export function fillPortraits(root: ParentNode, classes: GameClass[]): void {
  for (const slot of root.querySelectorAll<HTMLElement>(".pull-portrait")) {
    const { class: klass, spec, size } = slot.dataset;
    const icon = specIconHtml(classes, klass, spec, Number(size)) || classIconHtml(classes, klass, Number(size));
    if (icon) slot.innerHTML = icon;
  }
}

/** A spell name that Wowhead's script gives an icon and a tooltip. Melee and falling have no spell to show. */
function spellLabel(id: number, name: string): string {
  return id > 1
    ? `<a href="https://www.wowhead.com/forever/spell=${id}" data-wowhead="spell=${id}&domain=forever" target="_blank" rel="noopener noreferrer">${escapeHtml(name)}</a>`
    : `<span>${escapeHtml(name)}</span>`;
}

const same = (a: Set<string>, b: Set<string>) => a.size === b.size && [...a].every((id) => b.has(id));

/** A pull's Warcraft Logs percentiles, or none if they can't be had. Never from the browser's cache: a kill gets ranked
 * minutes after its first visitors came. */
export function fetchWclParses(id: string, signal: AbortSignal): Promise<PullWclParse[]> {
  return apiFetch<PullWclParse[]>(`/api/pulls/${id}/warcraftlogs`, { signal, cache: "no-store" }).catch(() => []);
}

export function setupReport(
  detail: PullDetail,
  unitName: (index: number) => string,
  jump: (ms: number) => void,
  onNight: (fights: PullReportFight[]) => void,
  logs: Promise<PullWclParse[]>,
  signal: AbortSignal,
): (parses: PullParses) => void {
  const list = requireElement("report-fights");
  const presets = requireElement("report-presets");
  const scope = requireElement("report-scope");
  const count = requireElement("report-count");
  const losses = requireElement("pull-deaths");
  const totalLosses = requireElement("report-deaths");
  const moreDeaths = requireElement("pull-more-deaths");
  const current = fightOf(detail, unitName);
  let fights = [current];
  let picked = new Set([current.id]);
  let classes: GameClass[] = [];
  const open = new Set<string>();
  const specs = new Map<string | null, string>();
  /** Percentiles by fight, looked up once a fight is picked. */
  const ranked = new Map<string, PullWclParse[]>();
  const asked = new Set<string>();
  const drawGraph = setupGraph(signal);

  const wanted = new URLSearchParams(location.search).get("fights");

  function preset(name: string): Set<string> {
    if (name === "kills") return new Set(fights.filter((fight) => fight.success).map(({ id }) => id));
    if (name === "all") return new Set(fights.map(({ id }) => id));
    return new Set([current.id]);
  }

  function renderFights(): void {
    const bosses = new Map<string, number>();
    for (const fight of fights) bosses.set(fight.encounter_name, (bosses.get(fight.encounter_name) ?? 0) + 1);
    list.innerHTML = fights
      .map((fight) => {
        const name = escapeHtml(fight.encounter_name);
        const attempt = bosses.get(fight.encounter_name)! > 1 ? ` <small>#${fight.attempt}</small>` : "";
        const left = fight.success || fight.boss_hp_pct_end == null ? "" : ` · ${formatPercent(fight.boss_hp_pct_end)}`;
        const result = fight.success ? "Kill" : "Wipe";
        return `<li data-result="${result.toLowerCase()}">
          <label><input type="checkbox" value="${fight.id}" ${picked.has(fight.id) ? "checked" : ""} aria-label="Add ${name} ${fight.attempt} to the totals" /></label>
          <a href="/pulls/pull/?id=${fight.id}" ${fight.id === current.id ? 'aria-current="page"' : ""}>${name}${attempt}</a>
          <span class="report-length" title="${result}${left}">${formatDuration(fight.fight_ms)}${left}</span>
          <time datetime="${fight.started_at}">${clock.format(new Date(fight.started_at))}</time>
        </li>`;
      })
      .join("");
  }

  function board(id: string, rows: Row[], ms: number, noun: [one: string, many: string], empty: string): void {
    const body = requireElement(`report-${id}`);
    const more = requireElement(`report-${id}-more`);
    const max = rows[0]?.amount ?? 1;
    const all = open.has(id);
    const ranks = rows.some((row) => row.parse != null);
    body.closest(".report-panel")!.classList.toggle("report-ranked", ranks);
    requireElement(`report-${id}-count`).textContent = rows.length
      ? `${numbers.format(rows.reduce((sum, row) => sum + row.amount, 0))} total · ${rows.length} ${noun[rows.length === 1 ? 0 : 1]}`
      : "";
    body.innerHTML =
      rows
        .slice(0, all ? rows.length : TOP)
        .map(
          (row) => `<li class="report-row ${row.css}">
            <span class="report-name" title="${escapeHtml(row.detail)}">${row.label}</span>
            <span class="report-bar"><span style="width:${(100 * row.amount) / max}%"></span></span>
            <span class="report-amount">${numbers.format(row.amount)}</span>
            <strong>${ms > 0 ? numbers.format((row.amount * 1000) / ms) : "—"}</strong>
            ${ranks ? `<span class="report-parse">${row.parse == null ? "" : wclBadge(row.parse)}</span>` : ""}
          </li>`,
        )
        .join("") || `<li class="aside">${empty}</li>`;
    more.hidden = rows.length <= TOP;
    more.setAttribute("aria-expanded", String(all));
    more.textContent = all ? "Show fewer" : `Show all ${rows.length}`;
  }

  function renderDeaths(totals: ReturnType<typeof combineFights>, alone: boolean): void {
    const deaths = detail.summary.deaths;
    const total = totals.deaths.reduce((sum, row) => sum + row.count, 0);
    requireElement("pull-death-count").textContent = total ? `${total} ${total === 1 ? "death" : "deaths"}` : "";
    losses.hidden = !alone;
    totalLosses.hidden = alone;
    const size = alone ? deaths.length : totals.deaths.length;
    const all = open.has("deaths");
    const shown = all ? size : FIRST_DEATHS;
    moreDeaths.hidden = size <= FIRST_DEATHS;
    moreDeaths.setAttribute("aria-expanded", String(all));
    moreDeaths.textContent = all ? "Show fewer" : `Show all ${size}`;
    const none = `<li class="aside">Nobody died.</li>`;
    if (!alone) {
      totalLosses.innerHTML =
        totals.deaths
          .slice(0, shown)
          .map(
            (row) => `<li class="report-loss cls-${row.character_class ?? "unrecorded"}">
              <span class="report-name">${portrait(classes, row.character_class, 22, specs.get(row.name))}${characterLink(row.name, row.character_slug)}</span>
              <span class="aside">${row.spells.map(escapeHtml).join(", ")}</span><strong>${row.count}</strong></li>`,
          )
          .join("") || none;
      return;
    }
    losses.innerHTML =
      deaths
        .slice(0, shown)
        .map((death, i) => {
          const { character_class: klass, name, character_slug } = current.deaths[i]!;
          const time = formatDuration(death.t);
          const recap = death.recap
            .map(
              (row) => `<li><time>${formatDuration(row.t)}</time>
              <span>${escapeHtml(row.spell)}<small>${characterLink(unitName(row.source), characterSlug(detail, row.source))}</small></span>
              <span class="${row.kind === "heal" ? "pull-healing" : "role-dps"}">${row.kind === "heal" ? "+" : "−"}${numbers.format(row.amount)}</span>
              <span>${formatPercent(row.hp_pct)} HP</span></li>`,
            )
            .join("");
          const info = `<span class="report-name cls-${klass ?? "unrecorded"}">${portrait(classes, klass, 22, specs.get(name))}${characterLink(name, character_slug)}</span>
            <span class="pull-death-blow">${escapeHtml(death.killing_blow?.spell ?? "Unknown")}</span>`;
          return `<li class="pull-death"><button type="button" class="pull-death-jump" data-jump="${death.t}" aria-label="Replay ${escapeHtml(name)} at ${time}">${time}</button>
          ${recap ? `<details><summary title="Last 10 seconds">${info}</summary><div class="pull-death-recap">Last 10 seconds<ul>${recap}</ul></div></details>` : `<div class="pull-fatal">${info}</div>`}</li>`;
        })
        .join("") || none;
  }

  function rank(id: string, rows: Promise<PullWclParse[]>): void {
    asked.add(id);
    void rows.then((found) => {
      if (signal.aborted) return;
      ranked.set(id, found);
      if (picked.has(id) && found.some((row) => row.this_kill != null)) render();
    });
  }

  function render(): void {
    const chosen = fights.filter(({ id }) => picked.has(id));
    const totals = combineFights(chosen);
    const alone = chosen.length === 1 && chosen[0]!.id === current.id;
    const kills = chosen.filter((fight) => fight.success).length;
    count.textContent = fights.length > 1 ? `${chosen.length} of ${fights.length}` : "";
    scope.textContent =
      chosen.length === 1
        ? `${chosen[0]!.encounter_name} · ${formatDuration(totals.ms)}`
        : `${chosen.length} fights · ${kills} ${kills === 1 ? "kill" : "kills"} · ${formatDuration(totals.ms)}${kills > 1 && chosen.some(({ id }) => ranked.get(id)?.length) ? " · parses are the average of the kills" : ""}`;
    presets.hidden = fights.length < 2;
    for (const button of presets.querySelectorAll("button")) {
      button.setAttribute("aria-pressed", String(same(picked, preset(button.dataset.preset!))));
    }
    const players = (stat: "damage" | "healing"): Row[] =>
      totals.players
        .filter((player) => player[stat] > 0)
        .toSorted((a, b) => b[stat] - a[stat])
        .map((player) => ({
          label: `${portrait(classes, player.character_class, 22, specs.get(player.name))}${characterLink(player.name ?? "Unowned summons", player.character_slug)}`,
          css: `cls-${player.character_class ?? "unrecorded"}`,
          amount: player[stat],
          parse: averageParse(chosen, ranked, player.character_slug, stat === "damage" ? "dps" : "hps"),
          detail: `${player.name ?? "Summons with no recorded owner"}${player.character_class ? ` · ${classLabel(player.character_class)}` : ""}`,
        }));
    board("damage", players("damage"), totals.ms, ["player", "players"], "No damage recorded.");
    board("healing", players("healing"), totals.ms, ["player", "players"], "No healing recorded.");
    board(
      "taken",
      totals.taken.map((row) => ({
        label: spellLabel(row.spell_id, row.spell),
        css: "report-taken",
        amount: row.amount,
        detail: `${row.spell} · ${numbers.format(row.hits)} hits`,
      })),
      totals.ms,
      ["ability", "abilities"],
      "No damage taken recorded.",
    );
    renderDeaths(totals, alone);
    refreshWowheadLinks();
  }

  function renderAll(): void {
    const chosen = fights.filter(({ id }) => picked.has(id));
    for (const { id, success } of chosen) if (success && !asked.has(id)) rank(id, fetchWclParses(id, signal));
    render();
    drawGraph(chosen);
  }

  function pick(next: Set<string>): void {
    picked = next.size ? next : new Set([current.id]);
    const url = new URL(location.href);
    const name = ["kills", "all"].find((key) => fights.length > 1 && same(picked, preset(key)));
    // A one-boss night has the same fights in every preset. Leave its address alone.
    if (name && !same(picked, preset("this"))) url.searchParams.set("fights", name);
    else url.searchParams.delete("fights");
    history.replaceState(history.state, "", url);
    for (const box of list.querySelectorAll("input")) box.checked = picked.has(box.value);
    renderAll();
  }

  list.addEventListener(
    "change",
    () => pick(new Set([...list.querySelectorAll<HTMLInputElement>("input:checked")].map((box) => box.value))),
    { signal },
  );
  presets.addEventListener(
    "click",
    (event) => {
      const button = (event.target as Element).closest<HTMLButtonElement>("button[data-preset]");
      if (button) pick(preset(button.dataset.preset!));
    },
    { signal },
  );
  requireElement("pull-report").addEventListener(
    "click",
    (event) => {
      const button = (event.target as Element).closest<HTMLButtonElement>("button[data-more], button[data-jump]");
      if (!button) return;
      if (button.dataset.jump !== undefined) return jump(Number(button.dataset.jump));
      const id = button.dataset.more!;
      const shut = open.delete(id);
      if (!shut) open.add(id);
      render();
      if (shut) button.closest(".report-panel")!.scrollIntoView({ block: "nearest" });
    },
    { signal },
  );

  renderFights();
  render();
  rank(current.id, logs);
  void loadWowheadTooltips().then(refreshWowheadLinks);
  void loadGameArt().then((art) => {
    if (signal.aborted || !art.length) return;
    classes = art;
    fillPortraits(document, art);
  });
  void apiFetch<PullReportFight[]>(`/api/pulls/${detail.id}/night`, { signal })
    .then((night) => {
      if (signal.aborted) return;
      fights = night.map((fight) => (fight.id === current.id ? { ...current, timeline: fight.timeline } : fight));
      renderFights();
      onNight(fights);
      if (wanted === "kills" || wanted === "all") pick(preset(wanted));
      else renderAll();
      // Only the list scrolls: the page may already be somewhere else.
      const row = list.querySelector<HTMLElement>("[aria-current]")!.closest("li")!;
      list.scrollTop = row.offsetTop - (list.clientHeight - row.offsetHeight) / 2;
    })
    .catch(() => {
      if (signal.aborted) return;
      requireElement("report-status").textContent = "Couldn't load the night's other fights.";
      drawGraph([]);
    });
  return (parses) => {
    for (const player of parses.players) if (player.spec) specs.set(unitName(player.unit), player.spec);
    for (const slot of document.querySelectorAll<HTMLElement>("#pull-report .pull-portrait")) {
      slot.dataset.spec = specs.get(slot.nextElementSibling?.textContent ?? "") ?? "";
    }
    fillPortraits(requireElement("pull-report"), classes);
  };
}
