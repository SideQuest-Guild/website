/** Drawing a raid recap: each boss with who got what from it. Used by a soft-reserve sheet and by the ledger. */
import { escapeHtml, qualityClass, type CharClass } from "./api";
import { itemLink } from "./items";
import { parseCharacterSlug, type SoftresLoot, type SoftresRecapBoss } from "./softres";

/** A character's name in its class color, linked to its page when the name has a surname to look it up by. */
export function characterHtml(name: string, wowClass: CharClass | null | undefined): string {
  const cls = `softres-character${wowClass ? ` cls-${wowClass}` : ""}`;
  const slug = parseCharacterSlug(name);
  return slug
    ? `<a class="${cls}" href="/characters/detail/?slug=${encodeURIComponent(slug)}">${escapeHtml(name)}</a>`
    : `<span class="${cls}">${escapeHtml(name)}</span>`;
}

function recapLootHtml(loot: SoftresLoot, time: Intl.DateTimeFormat): string {
  const quality = qualityClass(loot.quality);
  const icon = loot.icon
    ? `<img src="https://wow.zamimg.com/images/wow/icons/large/${encodeURIComponent(loot.icon)}.jpg" alt="" width="40" height="40" loading="lazy" />`
    : "";
  const winner = loot.character
    ? characterHtml(loot.character, loot.wow_class)
    : `<strong>${loot.kind === "dropped" ? "Unclaimed" : "Disenchant"}</strong>`;
  const how =
    loot.kind === "traded"
      ? `Traded by ${loot.from_character ?? "the raid"}`
      : loot.kind === "looted"
        ? "Looted, no roll recorded"
        : loot.kind === "de"
          ? (loot.detail ?? "Set aside")
          : loot.kind === "dropped"
            ? "Not handed out"
            : (loot.detail ?? "Awarded");
  return `
    <li class="recap-loot" data-player="${escapeHtml(loot.character ?? "")}">
      <span class="recap-icon q-${quality}">${icon}</span>
      <span class="recap-item softres-item-tile">${itemLink(loot.item_id, loot.name, quality)}<small>${escapeHtml(loot.slot)}</small></span>
      <span class="recap-winner">${winner}<small>${escapeHtml(how)}</small></span>
      <time datetime="${loot.at}">${time.format(new Date(loot.at))}</time>
    </li>`;
}

export function recapBossHtml(boss: SoftresRecapBoss, time: Intl.DateTimeFormat): string {
  const facts: string[] = [];
  if (boss.killed_at) {
    facts.push(
      boss.pulls === 1 ? "First pull" : `Pull ${boss.pulls}`,
      `${Math.floor((boss.fight_ms ?? 0) / 60000)}:${String(Math.floor((boss.fight_ms ?? 0) / 1000) % 60).padStart(2, "0")} fight`,
    );
  } else if (boss.pulls > 0) {
    const best = boss.best_pct === null ? "" : ` · best ${Math.round(boss.best_pct)}%`;
    facts.push(`${boss.pulls} ${boss.pulls === 1 ? "pull" : "pulls"}${best}`);
  }
  if (boss.pull_id) {
    facts.push(
      `<a href="/pulls/pull/?id=${encodeURIComponent(boss.pull_id)}">${boss.killed_at ? "Pull review" : "Best pull"}</a>`,
    );
  }
  const when = boss.killed_at
    ? `<time datetime="${boss.killed_at}">${time.format(new Date(boss.killed_at))}</time>`
    : boss.encounter && !boss.down
      ? "<span>Not killed</span>"
      : "";
  const loot =
    boss.loot.length > 0
      ? `<ul>${boss.loot.map((row) => recapLootHtml(row, time)).join("")}</ul>`
      : boss.down
        ? '<p class="aside">No loot recorded.</p>'
        : "";
  return `
    <li class="recap-boss" data-boss="${escapeHtml(boss.name)}" data-down="${boss.down || !boss.encounter}">
      <header><h3>${escapeHtml(boss.name)}</h3>${when}<p>${facts.join(" · ")}</p></header>
      ${loot}
    </li>`;
}
