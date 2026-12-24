import {
  ApiError,
  apiFetch,
  classLabel,
  escapeHtml as esc,
  MAX_TALENT_POINTS,
  type CharacterPage,
  type ClassTalents,
  type Item,
  type PlayerThroughput,
  type PullDetail,
  type PullUnit,
} from "./api";
import { itemLink } from "./items";
import { formatDuration, specClass } from "./pull-review-helpers";
import {
  castEvidence,
  matchRotation,
  priorityText,
  spellAllowed,
  talentAdvice,
  type Evidence,
  type RotationGuide,
} from "./rotation-guides";
import { casters } from "./rotation-casters";
import { physical } from "./rotation-physical";
import { encodeCode, totalSpent, treeRanksAreValid } from "./talents";

const guides = [...casters, ...physical];
const weapons = new Map([
  [16, "Main hand"],
  [17, "Off hand"],
  [18, "Ranged"],
]);
const numbers = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 });

type Comparison = {
  label: string;
  baseline: number;
  duration: number;
  iterations: number;
  alternatives: { label: string; dps: number; changes: string[]; noise: boolean }[];
  notes: string[];
};

function scenario(label: string, dps: number, change: string, changes: string[]) {
  return `<div class="rotation-scenario">
    <span>${esc(label)}</span><b>${numbers.format(dps)} DPS</b><span>${change}</span>
    ${changes.length ? `<details><summary>Changes</summary><p>${changes.map(esc).join(" · ")}</p></details>` : ""}</div>`;
}

function comparisons(result: Comparison): string {
  const rows = result.alternatives.toSorted((a, b) => b.dps - a.dps);
  const best = rows.find((row) => !row.noise && row.dps > result.baseline);
  return `<p>${best ? `Try <strong>${esc(best.label)}</strong> with this gear.` : "No clear DPS gain over the logged build in these runs."}</p>
    ${scenario(result.label, result.baseline, "Baseline", [])}
    ${rows
      .map((row) => {
        const delta = row.dps - result.baseline;
        return scenario(
          row.label,
          row.dps,
          row.noise ? "Within noise" : `${delta > 0 ? "+" : ""}${numbers.format(delta)} DPS`,
          row.changes,
        );
      })
      .join("")}
    <p class="rotation-note">WoWSims Forever · ${result.iterations.toLocaleString()} iterations · ${result.duration}s. Simulated rotations, not a replay of the player's casts. ${result.notes.map(esc).join(" ")}</p>`;
}

export type RecordedBuild = {
  ranks: Map<number, number>;
  trees: ClassTalents["trees"];
  points: { name: string; points: number }[];
  total: number;
  code: string;
};

function recordedBuild(unit: PullUnit, catalog: ClassTalents | null): RecordedBuild | null {
  if (!catalog || !unit.talents?.length) return null;
  const ranks = new Map(unit.talents.map(([id, , rank]) => [id, rank]));
  const trees = catalog.trees;
  const grid = trees.map((tree) => tree.nodes.map(({ id }) => ranks.get(id) ?? 0));
  const total = totalSpent(grid);
  if (
    total > MAX_TALENT_POINTS ||
    total !== totalSpent([Array.from(ranks.values())]) ||
    !trees.every((tree, i) => treeRanksAreValid(tree, grid[i]!))
  )
    return null;
  const points = trees.map((tree, i) => ({ name: tree.name, points: totalSpent([grid[i]!]) }));
  return { ranks, trees, points, total, code: encodeCode(grid) };
}

function recordedActions(
  { casts, counts, deaths, gap }: Evidence,
  detail: PullDetail,
  check?: PlayerThroughput,
): string {
  const parts: string[] = [];
  if (check?.need && check.verdict === "short") {
    const heal = check.role === "healer";
    const deficit = check.need.reasonable - (heal ? check.hps : check.dps);
    if (deficit > 0)
      parts.push(
        `<strong>${deficit.toLocaleString()} ${heal ? "HPS" : "DPS"} below the first target</strong> over ${numbers.format(check.active_s)}s active.`,
      );
    if (heal)
      parts.push(
        "This compares effective healing with the group average. Check assignments and incoming damage first.",
      );
  }
  if (check?.role === "healer") {
    const heals = detail.summary.totals.find((row) => row.unit === check.unit);
    if (heals?.healing_done)
      parts.push(
        `Overhealing: ${numbers.format((100 * heals.overhealing) / heals.healing_done)}% of this player's healing.`,
      );
  }
  if (deaths.length) parts.push(`Died at ${deaths.map((d) => formatDuration(d.t)).join(", ")}.`);
  if (!detail.summary.player_casts)
    parts.push(
      "This upload has no player cast history. Use an updated Companion with advanced combat logging for the next pull.",
    );
  else if (!casts.length) parts.push("No successful casts were recorded for this player.");
  if (detail.summary.player_casts_truncated)
    parts.push("Partial log: the cast limit was reached. Counts are minimums.");
  if (gap)
    parts.push(
      `<button type="button" data-rotation-jump="${gap.start}">Replay ${formatDuration(gap.start)}</button>: ${numbers.format(gap.ms / 1000)}s between casts. Check movement, channels and boss downtime before changing the rotation.`,
    );
  const opener = casts
    .slice(0, 6)
    .map(({ spell }) => esc(spell))
    .join(" → ");
  const breakdown = Array.from(counts)
    .toSorted((a, b) => b[1] - a[1])
    .map(([spell, n]) => `<span>${esc(spell)} <b>×${n}</b></span>`)
    .join("");
  return `${parts.length ? `<p>${parts.join(" ")}</p>` : ""}${
    opener
      ? `<p><b>First casts</b> ${opener}</p>
    <details class="rotation-history"><summary>${casts.length} recorded casts</summary><div class="rotation-counts">${breakdown}</div>
    <div class="rotation-sequence"><button class="btn-small" type="button">Show more casts</button></div></details>`
      : ""
  }`;
}

/** Battle.net's item data lacks many Forever items. Wowhead has them, and lets other sites read its tooltips. */
async function wowheadName(id: number): Promise<string | null> {
  try {
    const response = await fetch(`https://nether.wowhead.com/forever/tooltip/item/${id}`);
    return response.ok ? ((await response.json()) as { name?: string }).name || null : null;
  } catch {
    return null;
  }
}

export function advice(
  guide: RotationGuide,
  evidence: Evidence,
  build: RecordedBuild | null,
  truncated: boolean,
  equipment: Map<number, Item>,
): string {
  const counts = new Map(Array.from(evidence.counts, ([name, n]) => [name.toLowerCase(), n]));
  const relevant = guide.spells.map((spell) => ({ spell, count: counts.get(spell.toLowerCase()) ?? 0 }));
  const checkable = relevant.filter(({ spell }) => spellAllowed(guide, spell, build));
  const missing = !truncated && checkable.some(({ count }) => count) ? checkable.find(({ count }) => !count) : null;
  const talents = build ? talentAdvice(guide, build.trees, build.ranks) : [];
  const main = equipment.get(16);
  const off = equipment.get(17);
  let weapon = "";
  if (guide.role === "tank" && guide.className !== "druid" && off && off.inventory_type !== "SHIELD") {
    weapon = `${off.name} isn't a shield. Check your tank set before relying on block.`;
  } else if (
    guide.className === "rogue" &&
    main?.item_subclass &&
    !/dagger/i.test(main.item_subclass) &&
    guide.tree === "Assassination"
  ) {
    weapon = `${main.name} isn't a dagger. Check your weapons before trying the Mutilate build.`;
  } else if (guide.className === "warrior" && guide.tree === "Fury" && main?.inventory_type === "TWOHWEAPON") {
    weapon = `${main.name} is two-handed. Compare a two-hand build before following a dual-wield priority.`;
  }
  const sources = guide.sources.map(
    ({ name, url }) => `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(name)}</a>`,
  );
  if (guide.role === "dps")
    sources.push(
      '<a href="https://mythicsim.com/wow-forever/rotation-guide" target="_blank" rel="noopener noreferrer">MythicSim priorities</a>',
    );
  const priority = priorityText(guide, build) || "This pull has no talents logged, so there is no build to advise on.";
  return `<p><b>Next pull</b> ${esc(priority)}</p>
    ${missing ? `<p><b>${esc(missing.spell)}</b> didn’t appear in the successful casts. Check whether the fight and build called for it.</p>` : ""}
    ${
      evidence.casts.length
        ? `<div class="rotation-counts">${relevant
            .filter(({ count }) => count)
            .map(({ spell, count }) => `<span>${esc(spell)} <b>×${count}</b></span>`)
            .join("")}</div>`
        : ""
    }
    ${talents.length ? `<div><b>Talent changes to test</b>${talents.map((tip) => `<p>${esc(tip)}</p>`).join("")}</div>` : ""}
    <p><b>Gear check</b> ${weapon ? `<strong>${esc(weapon)}</strong> ` : ""}${esc(guide.gear)}</p>
    <p class="rotation-note">Forever guides: ${sources.join(" · ")}</p>`;
}

export function rotationButton(index: number, name: string, short: boolean) {
  return `<button type="button" class="rotation-trigger${short ? " rotation-short" : ""}" data-rotation="${index}" aria-expanded="false" aria-label="Rotation helper for ${esc(name)}">Rotation helper</button>`;
}

/** Fetch reference data only for an opened row. Share reads and completed runs across both charts on this page. */
export function setupRotationHelper(
  root: HTMLElement,
  current: () => PullDetail | null,
  jump: (ms: number) => void,
  signal: AbortSignal,
) {
  const reads = new Map<string, Promise<unknown>>();
  const sims = new Map<number, Promise<Comparison>>();
  function lookup<T>(url: string): Promise<T | null> {
    if (!reads.has(url))
      reads.set(
        url,
        apiFetch<T>(url, { signal }).catch(() => {
          reads.delete(url);
          return null;
        }),
      );
    return reads.get(url) as Promise<T | null>;
  }

  async function show(panel: HTMLElement, detail: PullDetail, index: number, unit: PullUnit) {
    const check = detail.review?.analysis?.players.find((p) => p.unit === index && p.name === unit.name);
    const evidence = castEvidence(detail.summary, index);
    panel.innerHTML = `<div class="rotation-log">${recordedActions(evidence, detail, check)}</div><div class="rotation-build" role="status">Looking up the build…</div>`;
    const body = panel.querySelector<HTMLElement>(".rotation-build")!;
    const history = panel.querySelector<HTMLDetailsElement>(".rotation-history");
    if (history) {
      const more = history.querySelector<HTMLButtonElement>(".rotation-sequence button")!;
      let offset = 0;
      const next = () => {
        const batch = evidence.casts.slice(offset, offset + 25);
        more.insertAdjacentHTML(
          "beforebegin",
          batch
            .map(
              ({ t, spell }) =>
                `<button type="button" data-rotation-jump="${t}"><time>${formatDuration(t)}</time>${esc(spell)}</button>`,
            )
            .join(""),
        );
        offset += batch.length;
        more.hidden = offset === evidence.casts.length;
      };
      history.addEventListener("toggle", next, { once: true });
      more.addEventListener("click", next);
    }
    const slug = unit.name.trim().toLowerCase().replace(/\s+/g, "-");
    const loggedClass = specClass(unit.spec_id);
    const profile =
      !unit.talents?.length && /^[\p{L}]+-[\p{L}]+$/u.test(slug)
        ? await lookup<CharacterPage>(`/api/characters/${encodeURIComponent(slug)}`)
        : null;
    const sheet = profile?.slug === slug && (!loggedClass || loggedClass === profile.class) ? profile.sheet : null;
    const cls = loggedClass ?? (sheet && profile?.class);
    const equipped = unit.gear?.filter(([slot]) => weapons.has(slot)) ?? [];
    const [catalog, items] = await Promise.all([
      cls && unit.talents?.length ? lookup<ClassTalents>(`/api/talents/${cls}`) : null,
      Promise.all(equipped.map(([, id]) => lookup<Item>(`/api/items/${id}`))),
    ]);
    if (signal.aborted || !body.isConnected) return;
    const build = recordedBuild(unit, catalog);
    const points = build?.points ?? sheet?.talents ?? [];
    const choices = cls ? guides.filter((g) => g.className === cls) : guides;
    const eligible = check ? choices.filter((g) => g.role === check.role) : choices;
    const match = cls ? matchRotation(eligible, points, evidence.casts) : undefined;
    const equipment = new Map<number, Item>();
    const names = await Promise.all(equipped.map(([, id], i) => items[i]?.name ?? wowheadName(id)));
    if (signal.aborted || !body.isConnected) return;
    const gear = equipped.map(([slot, id], i) => {
      const item = items[i];
      if (item) equipment.set(slot, item);
      return `${weapons.get(slot)}: ${itemLink(id, names[i] ?? `Item ${id}`)}`;
    });
    if (!unit.gear && sheet) {
      for (const piece of sheet.gear.filter((g) => ["MAIN_HAND", "OFF_HAND", "RANGED"].includes(g.slot)))
        gear.push(`${esc(piece.slot_name)}: ${itemLink(piece.item_id, piece.name)}`);
    }
    const talentText = points.map((tree) => `${esc(tree.name)} ${tree.points}`).join(" / ");
    let talents = "No talent ranks recorded. Choose a guide to compare.";
    if (build) talents = `<a href="/talents/?class=${cls}&amp;build=${build.code}">${talentText}</a>`;
    else if (sheet) talents = `Latest Battle.net profile, not this pull: ${talentText || "no talent split"}.`;
    else if (unit.talents?.length)
      talents = "The logged talents couldn’t be matched to the current trees. Choose a guide below.";
    const options = choices
      .map(
        (g, i) =>
          `<option value="${i}" ${g === match ? "selected" : ""}>${classLabel(g.className)} · ${esc(g.tree)} ${g.role === "dps" ? "DPS" : g.role}</option>`,
      )
      .join("");
    const canSim = check?.role === "dps" && unit.gear?.length && build?.total === MAX_TALENT_POINTS;
    const log = panel.querySelector<HTMLElement>(".rotation-log")!;
    log.insertAdjacentHTML(
      "beforeend",
      `<div class="rotation-loadout"><p>${talents}</p>
      <p>${unit.ilvl ? `Pull ilvl ${numbers.format(unit.ilvl)} · ` : ""}${gear.join(" · ") || "No weapon data"}</p></div>
      ${canSim ? `<div class="rotation-sim"><button type="button" class="btn-small">Sim DPS alternatives</button><div role="status">Uses logged gear and talents, not the selected guide.</div></div>` : check?.role === "dps" ? '<p class="rotation-note">A DPS comparison needs logged equipment and a full 51-point build.</p>' : ""}`,
    );
    body.innerHTML = `<label>Compare with <select><option value="">Choose a guide</option>${options}</select></label>
      <div class="rotation-advice"></div>`;
    const select = body.querySelector("select")!;
    const tips = body.querySelector<HTMLElement>(".rotation-advice")!;
    const render = () => {
      const guide = select.value ? choices[Number(select.value)] : null;
      tips.innerHTML = guide
        ? advice(
            guide,
            evidence,
            guide.className === cls ? build : null,
            !!detail.summary.player_casts_truncated,
            equipment,
          )
        : "";
    };
    select.addEventListener("change", render);
    render();
    const button = log.querySelector<HTMLButtonElement>(".rotation-sim button");
    if (!button) return;
    const output = button.nextElementSibling as HTMLElement;
    const simulate = async () => {
      button.disabled = true;
      output.textContent = "Running WoWSims with the same gear for each build…";
      let run = sims.get(index);
      if (!run) {
        run = apiFetch<Comparison>(`/api/pulls/${encodeURIComponent(detail.id)}/rotation/${index}`, {
          method: "POST",
          signal,
        });
        sims.set(index, run);
      }
      try {
        const result = await run;
        output.innerHTML = comparisons(result);
        button.hidden = true;
      } catch (error) {
        if (sims.get(index) === run) sims.delete(index);
        if (signal.aborted) return;
        if (error instanceof ApiError && error.status === 401) {
          output.innerHTML = `<a href="/auth/discord/login?next=${encodeURIComponent(location.pathname + location.search)}">Sign in with Discord</a> as a guild member to simulate builds.`;
        } else {
          output.textContent =
            error instanceof ApiError && error.status ? error.detail : "Simulation unavailable. Try again later.";
        }
        button.disabled = false;
      }
    };
    button.addEventListener("click", simulate);
    if (sims.has(index)) await simulate();
  }

  root.addEventListener(
    "click",
    (event) => {
      const button = (event.target as Element).closest<HTMLButtonElement>(
        "button[data-rotation],button[data-rotation-jump]",
      );
      if (!button) return;
      if (button.dataset.rotationJump !== undefined) {
        jump(Number(button.dataset.rotationJump));
        return;
      }
      const index = Number(button.dataset.rotation);
      const detail = current();
      const unit = detail?.summary.units[index];
      const row = button.closest("li");
      if (!row || !detail || unit?.kind !== "player") return;
      const previous = row.querySelector<HTMLElement>(".pull-rotation");
      if (previous) {
        previous.hidden = !previous.hidden;
        button.setAttribute("aria-expanded", String(!previous.hidden));
        return;
      }
      const panel = document.createElement("div");
      panel.className = "pull-rotation";
      panel.id = `rotation-${row.parentElement!.id}-${index}`;
      button.setAttribute("aria-controls", panel.id);
      button.setAttribute("aria-expanded", "true");
      row.append(panel);
      void show(panel, detail, index, unit);
    },
    { signal },
  );

  // The totals chart is already interactive while the coach is computing checks.
  return function refreshRotationChecks(detail: PullDetail) {
    for (const button of root.querySelectorAll<HTMLButtonElement>("#pull-totals [data-rotation]")) {
      const index = Number(button.dataset.rotation);
      const player = detail.review?.analysis?.players.find((p) => p.unit === index);
      button.classList.toggle("rotation-short", player?.verdict === "short");
      const panel = button.closest("li")?.querySelector<HTMLElement>(".pull-rotation");
      const unit = detail.summary.units[index];
      if (panel && unit) void show(panel, detail, index, unit);
    }
  };
}
