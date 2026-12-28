// The Ledger: every raid the guild ran on soft reserves, one at a time, and everything won in them by player.
import { apiFetch, escapeHtml, fetchMe, qualityClass, requireElement as el, statusMessage, type Me } from "./api";
import { itemLink, loadWowheadTooltips, refreshWowheadLinks } from "./items";
import type { SoftresRecap, SoftresRecapBoss, SoftresRun, SoftresRunLoot, SoftresRunPage } from "./softres";
import { characterHtml, recapBossHtml } from "./softres-recap";
import { setupTablist } from "./tablist";

const icon = (name: string) => `https://wow.zamimg.com/images/wow/icons/large/${encodeURIComponent(name)}.jpg`;
const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

function day(iso: string, long = false): string {
  const at = new Date(iso);
  const thisYear = at.getFullYear() === new Date().getFullYear();
  return at.toLocaleDateString(undefined, {
    weekday: long ? "long" : "short",
    month: long ? "long" : "short",
    day: "numeric",
    ...(thisYear ? {} : { year: "numeric" }),
  });
}

/** Runs `change` as a morph where the browser can, so what both states share moves instead of blinking. It may run a
 * frame later: anything that reads the new page belongs inside it. */
function morph(change: () => void): void {
  if (!document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) return change();
  const { classList } = document.documentElement;
  classList.add("log-morph");
  classList.toggle("log-strip", el("run-body").getBoundingClientRect().top >= 0 && el("run-body").scrollTop < 8);
  const transition = document.startViewTransition(change);
  // A second click while one is running skips it, which rejects `ready`.
  transition.ready.catch(() => {});
  void transition.finished.finally(() => classList.remove("log-morph", "log-strip"));
}

function runRow(run: SoftresRun, current: boolean): string {
  return `
    <li>
      <button type="button" class="log-row" data-code="${escapeHtml(run.code)}" aria-current="${current}">
        <span><strong>${escapeHtml(run.raid_name)}</strong><small>${escapeHtml(day(run.at))} · ${escapeHtml(run.title)}</small></span>
        <span class="log-count" title="Bosses down">${run.bosses_down}/${run.boss_count}</span>
      </button>
    </li>`;
}

/** A boss in the strip: its name over what it dropped. Its transition name keeps its place between raids. */
function stripBoss(boss: SoftresRecapBoss): string {
  const drops = boss.loot.filter((drop) => drop.kind !== "dropped");
  const icons = drops
    .map(
      (drop) =>
        `<span class="strip-drop q-${qualityClass(drop.quality)}" data-player="${escapeHtml(drop.character ?? "")}" data-kind="${drop.kind}">${drop.icon ? `<img src="${icon(drop.icon)}" alt="" width="32" height="32" loading="lazy" />` : ""}</span>`,
    )
    .join("");
  const name = escapeHtml(boss.name);
  const label = `${name}, ${boss.down || !boss.encounter ? count(drops.length, "drop") : "not killed"}`;
  return `
    <li style="--morph: boss-${CSS.escape(boss.name.toLowerCase().replace(/[^a-z]+/g, "-"))}" data-down="${boss.down || !boss.encounter}">
      <button type="button" class="strip-boss" data-boss="${name}" aria-pressed="false" aria-label="${label}">
        <span>${name}</span>
        <span class="strip-drops">${icons}</span>
      </button>
    </li>`;
}

function recapHtml(recap: SoftresRecap): string {
  const winners = new Map<string, { wins: number; cls: string }>();
  for (const drop of recap.bosses.flatMap((boss) => boss.loot)) {
    if (!drop.character || drop.kind === "de") continue;
    const winner = winners.get(drop.character) ?? { wins: 0, cls: "" };
    winners.set(drop.character, { wins: winner.wins + 1, cls: drop.wow_class ?? winner.cls });
  }
  const time = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });
  const players = [...winners]
    .toSorted(([a, x], [b, y]) => y.wins - x.wins || a.localeCompare(b))
    .map(
      ([name, { wins, cls }]) =>
        `<li><button type="button" class="winner${cls ? ` cls-${cls}` : ""}" data-winner="${escapeHtml(name)}" aria-pressed="false">${escapeHtml(name)}${wins > 1 ? ` <small>${wins}</small>` : ""}</button></li>`,
    )
    .join("");
  return `
    <ol class="strip" aria-label="Bosses, in kill order">${recap.bosses.map(stripBoss).join("")}</ol>
    ${players ? `<ul class="winners" aria-label="Winners">${players}</ul>` : ""}
    <ol class="recap">${recap.bosses.map((boss) => recapBossHtml(boss, time)).join("")}</ol>`;
}

function dropRow(drop: SoftresRunLoot): string {
  const how = drop.kind === "de" ? "Disenchanted" : drop.kind === "looted" ? "Looted" : (drop.detail ?? "Awarded");
  return `
    <li class="recap-loot">
      <span class="recap-icon q-${qualityClass(drop.quality)}">${drop.icon ? `<img src="${icon(drop.icon)}" alt="" width="40" height="40" loading="lazy" />` : ""}</span>
      <span class="recap-item softres-item-tile">${itemLink(drop.item_id, drop.name, qualityClass(drop.quality))}<small>${escapeHtml(drop.boss)}</small></span>
      <span class="recap-winner">${drop.character ? characterHtml(drop.character, drop.wow_class) : "<strong>Nobody</strong>"}<small>${escapeHtml(how)}</small></span>
      <button type="button" class="drop-raid" data-code="${escapeHtml(drop.code)}" aria-label="Open ${escapeHtml(drop.raid_name)}, ${escapeHtml(day(drop.at))}">${escapeHtml(day(drop.at))}<small>${escapeHtml(drop.raid_name)}</small></button>
    </li>`;
}

export function raidLog(signal: AbortSignal): void {
  const status = el("ledger-status");
  const tabs = el("ledger-tabs");
  const searchForm = el<HTMLFormElement>("ledger-search-form");
  const search = el<HTMLInputElement>("ledger-search");
  const raid = el<HTMLSelectElement>("ledger-raid");
  const list = el("run-list");
  const more = el<HTMLButtonElement>("runs-more");
  const hiddenBtn = el<HTMLButtonElement>("runs-hidden");
  const detail = el("run");
  const body = el("run-body");
  const hideBtn = el<HTMLButtonElement>("run-hide");
  const playerList = el("player-list");
  const dropList = el("drop-list");
  const on = { signal };

  const params = new URLSearchParams(location.search);
  let view: "raids" | "loot" = params.get("view") === "loot" ? "loot" : "raids";
  let runs: SoftresRun[] = [];
  let page = 1;
  let hidden = false;
  let selected: SoftresRun | null = null;
  // The raid someone asked for, by link or by click. Only that goes in the address: opening the page picks the latest.
  let chosen = params.get("raid") ?? "";
  let player = params.get("player") ?? "";
  let drops: SoftresRunLoot[] | null = null;
  let listRequest = 0;
  const recaps = new Map<string, Promise<SoftresRecap>>();

  function remember(): void {
    const url = new URL(location.href);
    url.search = "";
    if (view === "loot") {
      url.searchParams.set("view", "loot");
      if (player) url.searchParams.set("player", player);
    } else if (chosen) url.searchParams.set("raid", chosen);
    history.replaceState(history.state, "", url);
  }

  function fetchRecap(code: string): Promise<SoftresRecap> {
    let recap = recaps.get(code);
    if (!recap) {
      recap = apiFetch<SoftresRecap>(`/api/softres/${encodeURIComponent(code)}/recap`, { signal });
      recaps.set(code, recap);
      recap.catch(() => recaps.delete(code)); // so choosing it again tries again
    }
    return recap;
  }

  // ——— One raid ———

  /** Lights up one boss or one player in the strip and lists only their loot. The same button again lets go. */
  function focus(kind: "boss" | "player", value: string, button: HTMLElement): void {
    const off = button.getAttribute("aria-pressed") === "true";
    for (const other of body.querySelectorAll("[aria-pressed]")) other.setAttribute("aria-pressed", "false");
    for (const lit of body.querySelectorAll("[data-lit]")) lit.removeAttribute("data-lit");
    if (off) return body.removeAttribute("data-focus");
    button.setAttribute("aria-pressed", "true");
    body.dataset.focus = kind;
    for (const match of body.querySelectorAll<HTMLElement>(`[data-${kind}]`)) {
      if (match.dataset[kind] === value) match.dataset.lit = "";
    }
  }
  body.addEventListener(
    "click",
    (event) => {
      const button = (event.target as Element).closest<HTMLElement>(".strip-boss, .winner");
      if (!button) return;
      const { boss, winner } = button.dataset;
      morph(() => (boss ? focus("boss", boss, button) : focus("player", winner!, button)));
    },
    on,
  );

  async function select(run: SoftresRun | null): Promise<void> {
    selected = run;
    for (const row of list.querySelectorAll<HTMLElement>(".log-row")) {
      row.setAttribute("aria-current", String(row.dataset.code === run?.code));
    }
    detail.hidden = !run;
    if (!run) return;
    let html: string;
    let report = "";
    try {
      const recap = await fetchRecap(run.code);
      html = recapHtml(recap);
      if (recap.report_id) {
        const fights = recap.bosses.some((boss) => boss.killed_at) ? "kills" : "all";
        report = `/pulls/pull/?id=${encodeURIComponent(recap.report_id)}&fights=${fights}`;
      }
    } catch (err) {
      if (signal.aborted) return;
      html = `<p class="status" data-tone="error">${escapeHtml(statusMessage(err))}</p>`;
    }
    if (selected !== run || signal.aborted) return;
    morph(() => {
      el("run-title").textContent = run.raid_name;
      el("run-meta").textContent = [
        day(run.at, true),
        run.title,
        `led by ${run.leader_name}`,
        `${run.bosses_down} of ${run.boss_count} bosses`,
        count(run.awarded, "drop"),
      ].join(" · ");
      el<HTMLAnchorElement>("run-sheet").href = `/softres/sheet/?id=${encodeURIComponent(run.code)}`;
      const reportLink = el<HTMLAnchorElement>("run-report");
      reportLink.hidden = !report;
      reportLink.href = report;
      hideBtn.hidden = !run.can_manage;
      hideBtn.textContent = hidden ? "Show again" : "Hide";
      body.removeAttribute("data-focus");
      body.scrollTop = 0;
      body.innerHTML = html;
      refreshWowheadLinks();
    });
  }

  function renderRuns(): void {
    list.innerHTML = runs.map((run) => runRow(run, run === selected)).join("");
  }

  async function loadRuns(): Promise<void> {
    const request = ++listRequest;
    const query = new URLSearchParams({ page: String(page) });
    if (raid.value) query.set("raid", raid.value);
    if (search.value.trim()) query.set("q", search.value.trim());
    if (hidden) query.set("hidden", "true");
    try {
      const found = await apiFetch<SoftresRunPage>(`/api/softres/runs?${query}`, { signal });
      if (request !== listRequest) return;
      runs = page === 1 ? found.items : [...runs, ...found.items];
      more.hidden = found.page >= found.page_count;
      hiddenBtn.hidden = found.hidden === 0 && !hidden;
      hiddenBtn.textContent = hidden ? "Back to all raids" : `Hidden (${found.hidden})`;
      hiddenBtn.setAttribute("aria-pressed", String(hidden));
      const filtered = raid.value !== "" || search.value.trim() !== "";
      status.textContent = runs.length
        ? ""
        : filtered
          ? "No raid matches."
          : hidden
            ? "Nothing is hidden."
            : "No raids yet. One appears here once its leader's addon sends the loot or marks a boss down.";
      const keep = runs.find((run) => run.code === (selected?.code ?? chosen));
      renderRuns();
      if (page > 1 && selected) return;
      const next = keep ?? runs[0] ?? null;
      if (chosen && next?.code !== chosen) {
        chosen = "";
        remember();
      }
      if (next?.code !== selected?.code || !next) await select(next);
      else select(next).catch(() => {});
    } catch (err) {
      if (signal.aborted || request !== listRequest) return;
      status.textContent = statusMessage(err);
    }
  }

  list.addEventListener(
    "click",
    (event) => {
      const code = (event.target as Element).closest<HTMLElement>(".log-row")?.dataset.code;
      const run = runs.find((candidate) => candidate.code === code);
      if (!run || run === selected) return;
      chosen = run.code;
      remember();
      void select(run);
    },
    on,
  );
  // Have the next raid ready before it's clicked.
  list.addEventListener(
    "pointerover",
    (event) => {
      const code = (event.target as Element).closest<HTMLElement>(".log-row")?.dataset.code;
      if (code) fetchRecap(code).catch(() => {});
    },
    on,
  );
  more.addEventListener(
    "click",
    () => {
      page += 1;
      void loadRuns();
    },
    on,
  );
  hiddenBtn.addEventListener(
    "click",
    () => {
      hidden = !hidden;
      page = 1;
      selected = null;
      void loadRuns();
    },
    on,
  );
  hideBtn.addEventListener(
    "click",
    async () => {
      const run = selected;
      if (!run) return;
      hideBtn.disabled = true;
      try {
        await apiFetch(`/api/softres/${encodeURIComponent(run.code)}`, {
          method: "PATCH",
          body: JSON.stringify({ unlisted: !hidden }),
          signal,
        });
        drops = null; // its loot comes and goes with it
        const index = runs.indexOf(run);
        selected = runs[index + 1] ?? runs[index - 1] ?? null;
        page = 1;
        await loadRuns();
        if (runs.length) {
          status.textContent = hidden ? `${run.title} is back in the ledger.` : `${run.title} is hidden from everyone.`;
        }
      } catch (err) {
        if (!signal.aborted) status.textContent = statusMessage(err);
      } finally {
        hideBtn.disabled = false;
      }
    },
    on,
  );

  // ——— Loot by player ———

  function renderLoot(): void {
    if (!drops) return;
    const needle = search.value.trim().toLowerCase();
    const name = raid.selectedOptions[0]?.value ? raid.selectedOptions[0].text : "";
    const matches = drops.filter(
      (drop) =>
        (!name || drop.raid_name === name) &&
        (!needle || drop.name.toLowerCase().includes(needle) || (drop.character ?? "").toLowerCase().includes(needle)),
    );
    const players = new Map<string, { wins: number; cls: string }>();
    for (const drop of matches) {
      if (!drop.character || drop.kind === "de") continue;
      const winner = players.get(drop.character) ?? { wins: 0, cls: "" };
      players.set(drop.character, { wins: winner.wins + 1, cls: winner.cls || (drop.wow_class ?? "") });
    }
    if (player && !players.has(player)) player = "";
    const row = (value: string, label: string, wins: number, cls = "") => `
      <li><button type="button" class="log-row" data-player="${escapeHtml(value)}" aria-current="${value === player}">
        <strong${cls ? ` class="cls-${cls}"` : ""}>${escapeHtml(label)}</strong><span class="log-count">${wins}</span>
      </button></li>`;
    playerList.innerHTML =
      row("", "Everyone", matches.length) +
      [...players]
        .toSorted(([a, x], [b, y]) => y.wins - x.wins || a.localeCompare(b))
        .map(([who, { wins, cls }]) => row(who, who, wins, cls))
        .join("");
    const shown = player ? matches.filter((drop) => drop.character === player && drop.kind !== "de") : matches;
    el("h-drops").textContent = player ? `${player}'s loot` : "Everyone's loot";
    el("drops-status").textContent = shown.length
      ? ""
      : drops.length
        ? "Nothing matches."
        : "No loot yet. It arrives when a raid leader's addon syncs.";
    dropList.innerHTML = shown.map(dropRow).join("");
    dropList.scrollTop = 0;
    refreshWowheadLinks();
  }

  async function openLoot(): Promise<void> {
    if (!drops) {
      el("drops-status").textContent = "Loading…";
      try {
        drops = await apiFetch<SoftresRunLoot[]>("/api/softres/runs/loot", { signal });
      } catch (err) {
        if (!signal.aborted) el("drops-status").textContent = statusMessage(err);
        return;
      }
    }
    renderLoot();
  }
  playerList.addEventListener(
    "click",
    (event) => {
      const button = (event.target as Element).closest<HTMLElement>(".log-row");
      if (!button) return;
      const next = button.dataset.player ?? "";
      const scroll = playerList.scrollTop;
      player = next;
      remember();
      morph(() => {
        renderLoot();
        playerList.scrollTop = scroll;
        playerList.querySelector<HTMLElement>('[aria-current="true"]')?.focus({ preventScroll: true });
      });
    },
    on,
  );
  dropList.addEventListener(
    "click",
    (event) => {
      const code = (event.target as Element).closest<HTMLElement>(".drop-raid")?.dataset.code;
      if (!code) return;
      chosen = code;
      selected = null;
      hidden = false;
      page = 1;
      search.value = raid.value = "";
      tablist.select(el<HTMLButtonElement>("tab-raids"), { focus: true });
      void loadRuns();
    },
    on,
  );

  // ——— Views and filters ———

  const tablist = setupTablist(tabs, (tab) => {
    view = tab.id === "tab-loot" ? "loot" : "raids";
    el("raids-view").hidden = view !== "raids";
    el("loot-view").hidden = view !== "loot";
    status.hidden = view === "loot";
    if (view === "loot") void openLoot();
    remember();
  });
  function filter(): void {
    if (view === "loot") return renderLoot();
    page = 1;
    void loadRuns();
  }
  let typing = 0;
  search.addEventListener(
    "input",
    () => {
      clearTimeout(typing);
      typing = window.setTimeout(filter, view === "loot" ? 0 : 200);
    },
    on,
  );
  raid.addEventListener("change", filter, on);
  searchForm.addEventListener("submit", (event) => event.preventDefault(), on);

  async function start(): Promise<void> {
    let me: Me | null = null;
    try {
      me = await fetchMe();
    } catch {
      // Signed out.
    }
    if (signal.aborted) return;
    if (!me?.is_guild_member) {
      status.textContent = "";
      el("ledger-gate").hidden = false;
      el("ledger-gate-text").textContent = me
        ? "Past raids and their loot are for guild members. Say hello in the Discord to join."
        : "Past raids and their loot are for guild members.";
      if (!me) {
        const link = el<HTMLAnchorElement>("ledger-gate-link");
        link.href = "/auth/discord/login?next=/ledger/";
        link.textContent = "Sign in with Discord";
      }
      return;
    }
    tabs.hidden = searchForm.hidden = false;
    void loadWowheadTooltips();
    tablist.select(el<HTMLButtonElement>(view === "loot" ? "tab-loot" : "tab-raids"));
    await loadRuns();
  }
  void start();
}
