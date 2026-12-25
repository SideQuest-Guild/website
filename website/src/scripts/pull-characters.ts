// The report's characters table: what everyone brought to this pull. Gear icons and talent trees are looked up only once
// the table is close to the screen.
import {
  apiFetch,
  classLabel,
  escapeHtml,
  qualityClass,
  requireElement,
  type ClassTalents,
  type PullDetail,
  type PullGearItem,
  type PullParses,
} from "./api";
import { loadGameArt } from "./art";
import { loadWowheadTooltips, refreshWowheadLinks } from "./items";
import { characterLink, fillPortraits, portrait } from "./pull-report";
import { characterSlug, consumables, rolesOf, type Role } from "./pull-report-totals";
import { playerOwner, playerTotals, specClass } from "./pull-review-helpers";
import { recordedBuild } from "./pull-rotation";

type GearIcon = { name: string; quality: string; icon: string | null };

const GROUPS: [Role | null, string][] = [
  ["tank", "Tanks"],
  ["healer", "Healers"],
  ["dps", "DPS"],
  [null, "Players"],
];
const COSMETIC = new Set([4, 19]); // shirt, tabard
const WOWHEAD_QUALITY = ["POOR", "COMMON", "UNCOMMON", "RARE", "EPIC", "LEGENDARY"];

/** Wowhead knows the Forever items Battle.net leaves out. */
async function wowheadIcon(id: number, signal: AbortSignal): Promise<GearIcon | null> {
  try {
    const response = await fetch(`https://nether.wowhead.com/forever/tooltip/item/${id}`, { signal });
    if (!response.ok) return null;
    const { name, quality, icon } = (await response.json()) as { name?: string; quality?: number; icon?: string };
    if (!name) return null;
    return {
      name,
      quality: WOWHEAD_QUALITY[quality ?? 1] ?? "COMMON",
      icon: icon
        ? `https://wow.zamimg.com/images/wow/icons/medium/${encodeURIComponent(icon.toLowerCase())}.jpg`
        : null,
    };
  } catch {
    return null;
  }
}

export function setupCharacters(
  detail: PullDetail,
  unitName: (index: number) => string,
  signal: AbortSignal,
): (parses: PullParses | null) => void {
  const { summary } = detail;
  const table = requireElement<HTMLTableElement>("report-characters");
  const used = consumables(summary);
  const output = new Map(playerTotals(summary).map((row) => [row.unit, row.damage_done + row.healing_done]));
  const players = summary.units.flatMap((unit, index) =>
    unit.kind === "player" && playerOwner(summary.units, index) === index ? [{ unit, index }] : [],
  );
  const hasGear = players.some(({ unit }) => unit.gear?.length);
  const hasTalents = players.some(({ unit }) => unit.talents?.length);
  const items = new Map<number, GearIcon>();
  const catalogs = new Map<string, ClassTalents>();
  let parses: PullParses | null = null;
  const specOf = (index: number) => parses?.players.find((player) => player.unit === index)?.spec ?? undefined;
  requireElement("pull-characters").hidden = requireElement("report-group-panel").hidden = players.length === 0;
  requireElement("report-characters-count").textContent =
    `${players.length} ${players.length === 1 ? "player" : "players"}`;
  requireElement("report-characters-note").hidden = hasGear && hasTalents && !!used;

  function gearHtml(gear: NonNullable<PullDetail["summary"]["units"][number]["gear"]>): string {
    return gear
      .filter(([slot]) => !COSMETIC.has(slot))
      .toSorted(([a], [b]) => a - b)
      .map(([, id]) => {
        const item = items.get(id);
        const name = escapeHtml(item?.name ?? `Item ${id}`);
        return `<a class="report-gear${item ? ` q-${qualityClass(item.quality)}` : ""}" href="/items/detail/?id=${id}" data-wowhead="item=${id}&domain=forever" data-wh-icon-added="true" aria-label="${name}" title="${name}">${item?.icon ? `<img src="${escapeHtml(item.icon)}" alt="" width="28" height="28" loading="lazy" />` : ""}</a>`;
      })
      .join("");
  }

  function render(): void {
    const roles = rolesOf(detail);
    const inRole = (role: Role | null) =>
      players
        .filter(({ index }) => (roles.get(index) ?? null) === role)
        .toSorted((a, b) => (output.get(b.index) ?? 0) - (output.get(a.index) ?? 0));
    const levels = players.flatMap(({ unit }) => unit.ilvl ?? []);
    requireElement("report-ilvl").textContent = levels.length
      ? `Average item level ${(levels.reduce((sum, level) => sum + level, 0) / levels.length).toFixed(1)}`
      : "";
    requireElement("report-group").innerHTML = GROUPS.map(([role, title]) => {
      const rows = inRole(role);
      if (!rows.length) return "";
      return `<div><dt>${title} <span>${rows.length}</span></dt><dd>${rows
        .map(({ unit, index }) => {
          const klass = specClass(unit.spec_id);
          return `<span class="report-member cls-${klass ?? "unrecorded"}">${portrait([], klass, 22, specOf(index))}${characterLink(unitName(index), characterSlug(detail, index))}</span>`;
        })
        .join("")}</dd></div>`;
    }).join("");
    table.innerHTML = GROUPS.map(([role, title]) => {
      const rows = inRole(role);
      if (!rows.length) return "";
      return `<tbody><tr class="report-group"><th scope="col">${title}</th>${hasGear ? `<th scope="col">Gear</th>` : ""}${
        hasTalents ? `<th scope="col">Talents</th>` : ""
      }${used ? `<th scope="col">Potions</th><th scope="col">Healthstones</th>` : ""}</tr>${rows
        .map(({ unit, index }) => {
          const klass = specClass(unit.spec_id);
          const spec = specOf(index);
          const catalog = klass ? catalogs.get(klass) : undefined;
          const build = recordedBuild(unit, catalog ?? null);
          const points = build?.points.map((tree) => tree.points).join(" / ");
          const kind = klass ? `${classLabel(klass)}${spec ? ` · ${escapeHtml(spec)}` : ""}` : "Class not recorded";
          const drunk = used?.get(index);
          return `<tr><th scope="row"><span class="report-who cls-${klass ?? "unrecorded"}">${portrait([], klass, 36, spec)}
            <span>${characterLink(unitName(index), characterSlug(detail, index))}<small>${kind}</small>${unit.ilvl ? `<small class="report-ilvl">Item level ${Math.round(unit.ilvl)}</small>` : ""}</span></span></th>${
              hasGear
                ? `<td data-label="Gear"><span class="report-gears">${unit.gear?.length ? gearHtml(unit.gear) : `<span class="aside">Not logged</span>`}</span></td>`
                : ""
            }${
              hasTalents
                ? `<td data-label="Talents" class="report-talents">${build ? `<a href="/talents/?class=${klass}&amp;build=${build.code}">${points}</a>` : `<span class="aside">—</span>`}</td>`
                : ""
            }${
              used
                ? `<td data-label="Potions" class="report-used">${drunk?.potions ?? 0}</td><td data-label="Healthstones" class="report-used">${drunk?.healthstones ?? 0}</td>`
                : ""
            }</tr>`;
        })
        .join("")}</tbody>`;
    }).join("");
    void loadGameArt().then((art) => {
      if (signal.aborted) return;
      fillPortraits(table, art);
      fillPortraits(requireElement("report-group"), art);
    });
    refreshWowheadLinks();
  }

  async function lookUp(): Promise<void> {
    const classes = new Set(
      players.flatMap(({ unit }) => (unit.talents?.length ? (specClass(unit.spec_id) ?? []) : [])),
    );
    const trees = Promise.all(
      [...classes].map(async (klass) => {
        try {
          catalogs.set(klass, await apiFetch<ClassTalents>(`/api/talents/${klass}`, { signal }));
        } catch {
          // Battle.net has no trees for this class right now: its talents stay a dash.
        }
      }),
    ).then(() => {
      if (classes.size && !signal.aborted) render();
    });
    if (hasGear) {
      const worn = new Set(
        players.flatMap(({ unit }) => (unit.gear ?? []).filter(([slot]) => !COSMETIC.has(slot)).map(([, id]) => id)),
      );
      try {
        for (const item of await apiFetch<PullGearItem[]>(`/api/pulls/${detail.id}/gear`, { signal })) {
          items.set(item.item_id, { name: item.name, quality: item.quality, icon: item.icon_url });
        }
      } catch {
        // Wowhead may still know them.
      }
      if (signal.aborted) return;
      render();
      const missing = [...worn].filter((id) => !items.get(id)?.icon);
      // A few at a time: this is somebody else's server.
      const next = async (): Promise<void> => {
        const id = missing.pop();
        if (id === undefined || signal.aborted) return;
        const item = await wowheadIcon(id, signal);
        if (item) items.set(id, item);
        return next();
      };
      await Promise.all([next(), next(), next(), next()]);
      if (!signal.aborted) render();
    }
    await trees;
    void loadWowheadTooltips().then(refreshWowheadLinks);
  }

  render();
  if (hasGear || hasTalents) {
    const near = new IntersectionObserver(
      (entries) => {
        if (!entries.some((entry) => entry.isIntersecting)) return;
        near.disconnect();
        void lookUp();
      },
      { rootMargin: "800px" },
    );
    near.observe(table);
    signal.addEventListener("abort", () => near.disconnect());
  }
  return (next) => {
    if (next) parses = next;
    render();
  };
}
