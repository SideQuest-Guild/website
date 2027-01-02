// Soft reserves (SR): a raid leader makes a sheet for one of the three Forever raids, shares its link, and PUG
// players pick their reserves from that raid's loot table. Mirrors the shapes in the shared contract
// (local://softres-contract.md): the site serves /softres/ (list + create) and /softres/sheet/?id=<code>. Imported
// by those two page scripts only.
import { type CharClass, apiFetch } from "./api";
import { specRole } from "./softres-spec";

export type SoftresItem = {
  id: number;
  name: string;
  slot: string;
  quality: string;
  boss: string | null;
  /** Wowhead icon name. Missing on leader-added items. */
  icon?: string | null;
  /** When it joined the raid's list, if that was after the list was first made. */
  added?: string | null;
};

/** One boss's loot on a raid's reference table; bosses in kill order. Barrow Deeps' trash loot is a last
 * pseudo-boss named "Trash". */
export type SoftresBoss = { name: string; loot: SoftresItem[] };

/** `GET /api/softres/raids` (public): the three Forever raids and their full loot tables. */
export type SoftresRaid = { slug: string; name: string; size: number; bosses: SoftresBoss[]; source: string };

/** Soft reserves for someone who joins after the first kill. */
export function lateLimit(sheet: Pick<SoftresSheet, "reserves_per_player" | "boss_plan">): number {
  const full = sheet.reserves_per_player;
  const rule = sheet.boss_plan?.late_rule ?? "full";
  return { full, half: Math.ceil(full / 2), one: 1, none: 0 }[rule];
}

/** How many picks the viewer may have, including any bonus reserves for `character`/`wowClass`/`spec` (default:
 * the viewer's own saved entry, if any), capped at `SOFTRES_BONUS_PLAYER_MAX`. After the first kill they keep what they
 * had, or get the late allowance. */
export function pickLimit(
  sheet: SoftresSheet,
  character = sheet.mine?.character ?? "",
  wowClass: CharClass | null = sheet.mine?.class ?? null,
  spec = sheet.mine?.note ?? "",
): number {
  const bonus = bonusReserves(sheet.limits, character, wowClass, spec);
  if (!sheet.downed_bosses.length) return Math.min(sheet.reserves_per_player + bonus, SOFTRES_BONUS_PLAYER_MAX);
  return Math.max(Math.min(lateLimit(sheet) + bonus, SOFTRES_BONUS_PLAYER_MAX), sheet.mine?.items.length ?? 0);
}

/** What happens to an item nobody may reserve: hard reserved, for disenchant, or `null` when players may reserve it.
 * Types other than greens and blues are only known in game. */
export function itemFate(sheet: SoftresSheet, item: Pick<SoftresItem, "id" | "quality">): "hr" | "de" | null {
  if (sheet.hard_reserves.includes(item.id)) return itemLimitRow(sheet.limits, item.id)?.de ? "de" : "hr";
  return item.quality === "UNCOMMON" || item.quality === "RARE" ? (sheet.limits?.cheap ?? null) : null;
}

/** "Hard reserved: main tank first", with the item's own note, or else the leader's reason for its type or fate. */
export function fateText(sheet: SoftresSheet, id: number, fate: "hr" | "de"): string {
  const reasons = sheet.limits?.why;
  const byType = sheet.hard_reserves.includes(id) ? null : reasons?.kinds?.cheap;
  const why = itemLimitRow(sheet.limits, id)?.note ?? byType ?? reasons?.[fate];
  return (fate === "de" ? "For disenchant" : "Hard reserved") + (why ? `: ${why}` : "");
}

const inBrackets = (reason?: string | null) => (reason ? ` (${reason})` : "");

/** Whole types nobody may reserve, as sentences for players. */
export function typeLines(sheet: SoftresSheet): string[] {
  const { cheap, de_kinds: disenchant, why } = sheet.limits ?? {};
  const kinds = sheet.boss_plan?.hr_kinds ?? [];
  const line = (fate: "hr" | "de", label: string) => {
    const types: [SoftresWhyKind, string][] = kinds
      .filter((kind) => Boolean(disenchant?.includes(kind)) === (fate === "de"))
      .map((kind) => [kind, HARD_KINDS[kind]]);
    if (cheap === fate) types.push(["cheap", "Greens & blues"]);
    if (!types.length) return [];
    // One reason for all of them goes at the end. Once a type has its own, each is followed by its reason.
    const mixed = types.some(([kind]) => why?.kinds?.[kind]);
    const names = types.map(([kind, name]) => name + (mixed ? inBrackets(why?.kinds?.[kind] ?? why?.[fate]) : ""));
    return [`${label} by type: ${names.join(", ")}${mixed ? "" : inBrackets(why?.[fate])}.`];
  };
  return [...line("hr", "Hard reserved"), ...line("de", "For disenchant")];
}

const ROLE_NAMES: Record<string, string> = { tank: "Tanks", healer: "Healers", dps: "Damage" };

/** "Healers", "Paladins" or the player's name. */
export function bonusName({ who, name }: SoftresBonusReserve): string {
  if (who === "player") return name;
  return who === "role" ? ROLE_NAMES[name] : `${name[0]}${name.slice(1).toLowerCase()}s`;
}

/** The leader's other rules, as sentences for players. */
export function limitLines(sheet: SoftresSheet): string[] {
  const { late_rule: late = "full" } = sheet.boss_plan ?? {};
  const { cap, copies, usable, bonus } = sheet.limits ?? {};
  const count = lateLimit(sheet);
  const extra = (bonus ?? []).filter((row) => row.who !== "player");
  return [
    ...(cap ? [`Up to ${cap} player${cap === 1 ? "" : "s"} per item.`] : []),
    ...(copies && sheet.allow_double ? [`Up to ${copies} of your reserves on the same item.`] : []),
    ...(usable ? ["Reserve only what your class can use."] : []),
    ...(extra.length ? [`Extra reserves: ${extra.map((row) => `${bonusName(row)} +${row.n}`).join(", ")}.`] : []),
    ...(sheet.require_sign_in ? ["Sign in to reserve, one character each."] : []),
    ...(late === "full"
      ? []
      : [
          count
            ? `Join after the first kill and you get ${count} soft reserve${count === 1 ? "" : "s"}.`
            : "Join after the first kill and you get no reserves. Roll MS > OS on items nobody reserved.",
        ]),
  ];
}

/** One player's reservations on a sheet. `discord_name` is only filled for viewers who can manage the sheet. */
export type SoftresEntry = {
  id: string;
  character: string;
  class: CharClass | null;
  items: number[];
  note: string;
  discord: boolean;
  battlenet: boolean;
  discord_name: string | null;
  created_at: string;
  updated_at: string;
};

export type SoftresDiscordStatus = "requested" | "ready" | "failed" | "ended";

/** A sheet's one-click PUG Discord group, from `POST /api/softres/{code}/discord` or the sheet itself. `null`
 * until the manager starts one. */
export type SoftresDiscord = {
  status: SoftresDiscordStatus;
  invite_url: string | null; // only when ready
  channel_url: string | null; // https://discord.com/channels/<guild>/<channel>, only when ready
  requested_at: string;
  error: string | null; // only when failed
};

/** A run's boss order and the leader's loot rules. `late_rule` is for players who join after the first kill. `hr_kinds`
 * hard-reserves loot by type, for drops the raid tables don't list; the addon matches them in game. */
export type SoftresBossPlan = {
  order: string[];
  skipped: string[];
  extra_rule: "ms_os" | "one_sr";
  late_rule: "full" | "half" | "one" | "none";
  hr_kinds: SoftresHardKind[];
};
export const HARD_KINDS = {
  patterns: "Patterns & recipes",
  crystals: "Crystals & crafting mats",
  mounts: "Mounts & pets",
  boe: "BoE epics",
} as const;
export type SoftresHardKind = keyof typeof HARD_KINDS;

/** Someone who entered a sheet's helper code. They run it with the leader, except deleting it or managing helpers. */
export type SoftresHelper = { id: string; name: string; joined_at: string; is_me: boolean };

/** One item's own rules within `SoftresLimits.items`: replaces the sheet's cap, may restrict who may reserve it,
 * say why it's hard-reserved/for disenchant, or note who it's for. */
export type SoftresLimitItem = {
  id: number;
  cap?: number | null;
  classes?: string[] | null;
  note?: string | null;
  de?: boolean | null;
  /** Nobody can reserve it: everyone rolls when it drops. */
  open?: boolean | null;
};

/** Extra soft reserves for a player, class or role, added on top of their own limit. */
export type SoftresBonusReserve = { who: "player" | "class" | "role"; name: string; n: number };

/** A whole type of loot that can have its own reason. `cheap` is every green and blue. */
export type SoftresWhyKind = SoftresHardKind | "cheap";

/** Why things are hard reserved or for disenchant. A type in `kinds` has its own reason in place of the general one. */
export type SoftresLimitsWhy = {
  hr?: string | null;
  de?: string | null;
  kinds?: Partial<Record<SoftresWhyKind, string>> | null;
};

/** A sheet's reserve limits (the `limits` contract), shared with the addon's `SQS1:`/`SQR1:` payloads. Keys are
 * omitted when unset; `v` is always 1. */
export type SoftresLimits = {
  v: 1;
  cap?: number | null;
  copies?: number | null;
  usable?: boolean | null;
  cheap?: "hr" | "de" | null;
  de_kinds?: SoftresHardKind[] | null;
  why?: SoftresLimitsWhy | null;
  items?: SoftresLimitItem[] | null;
  bonus?: SoftresBonusReserve[] | null;
};

export const SOFTRES_LIMITS_CAP_MAX = 40;
export const SOFTRES_LIMITS_COPIES_MAX = 12;
export const SOFTRES_BONUS_MAX_N = 8;
export const SOFTRES_BONUS_PLAYER_MAX = 12;
export const SOFTRES_SHORT_TEXT_MAX_LENGTH = 40;

/** The casefolded, whitespace-collapsed key a sheet's entries are keyed by (one entry per name); mirrors the API's
 * `character_key`. */
export function characterKey(value: string): string {
  return value.trim().split(/\s+/).join(" ").toLowerCase();
}

/** One item's own limit row, if it has one. */
export function itemLimitRow(limits: SoftresLimits | null | undefined, itemId: number): SoftresLimitItem | undefined {
  return limits?.items?.find((row) => row.id === itemId);
}

/** The cap on how many players may reserve `itemId`: its own, else the sheet's, else `null` (no limit). */
export function itemCap(limits: SoftresLimits | null | undefined, itemId: number): number | null {
  const row = itemLimitRow(limits, itemId);
  if (row?.cap != null) return row.cap;
  return limits?.cap ?? null;
}

/** Classes allowed to reserve `itemId`, or `null` when any class may. */
export function itemClasses(limits: SoftresLimits | null | undefined, itemId: number): string[] | null {
  return itemLimitRow(limits, itemId)?.classes ?? null;
}

/** Added-up bonus reserves (player + class + role) for one soft reserve, from `SoftresLimits.bonus`. */
export function bonusReserves(
  limits: SoftresLimits | null | undefined,
  character: string,
  wowClass: CharClass | null,
  spec: string,
): number {
  if (!limits?.bonus?.length) {
    return 0;
  }
  const key = characterKey(character);
  const role = specRole(wowClass, spec);
  let total = 0;
  for (const entry of limits.bonus) {
    if (entry.who === "player" && characterKey(entry.name) === key) total += entry.n;
    else if (entry.who === "class" && wowClass && entry.name === wowClass.toUpperCase()) total += entry.n;
    else if (entry.who === "role" && role && entry.name === role) total += entry.n;
  }
  return total;
}

/** `GET/POST/PATCH /api/softres/{code}` body, with the viewer's own entry (`mine`) and the sheet's full entry list
 * (`entries`, withheld as `[]` with `hidden: true` when `hide_reserves` is on and the sheet isn't locked yet). */
export type SoftresSheet = {
  code: string;
  title: string;
  raid: string;
  raid_name: string;
  raid_size: number;
  starts_at: string | null;
  locks_at: string | null;
  reserves_per_player: number;
  allow_double: boolean;
  hide_reserves: boolean;
  locked: boolean;
  locked_at: string | null;
  note: string;
  hard_reserves: number[];
  downed_bosses: string[];
  boss_plan: SoftresBossPlan | null;
  extra_items: SoftresItem[];
  /** The sheet's reserve limits; `undefined`/`null` until set. */
  limits?: SoftresLimits | null;
  /** Whether a viewer needs a Discord or Battle.net identity to save their own entry. */
  require_sign_in: boolean;
  leader_name: string;
  can_manage: boolean;
  /** Creator or officer: may also delete the sheet and manage helpers. */
  is_owner?: boolean;
  /** What a helper types to run this sheet. Owners only. */
  helper_code?: string | null;
  helpers?: SoftresHelper[];
  entry_count: number;
  hidden: boolean;
  entries: SoftresEntry[];
  mine: SoftresEntry | null;
  discord: SoftresDiscord | null;
  created_at: string;
  updated_at: string;
  ended_at: string | null;
};

/** One drop in a raid recap. `character` is null for an item disenchanted or not handed out. */
export type SoftresLoot = {
  item_id: number;
  name: string;
  slot: string;
  quality: string;
  icon: string | null;
  kind: "award" | "de" | "looted" | "traded" | "dropped";
  character: string | null;
  wow_class: CharClass | null;
  from_character: string | null;
  detail: string | null;
  reserved: boolean;
  at: string;
};

export type SoftresRecapBoss = {
  name: string;
  encounter: boolean;
  down: boolean;
  killed_at: string | null;
  fight_ms: number | null;
  pulls: number;
  best_pct: number | null;
  /** The kill, or else the closest attempt. */
  pull_id: string | null;
  loot: SoftresLoot[];
};

/** `GET /api/softres/{code}/recap`: bosses in the order they died, each with who got what. */
export type SoftresRecap = {
  started_at: string | null;
  ended_at: string | null;
  bosses: SoftresRecapBoss[];
  /** A pull to open the night's raid report from. */
  report_id: string | null;
};

export type SoftresSheetSummary = Pick<
  SoftresSheet,
  | "code"
  | "title"
  | "raid"
  | "raid_name"
  | "starts_at"
  | "locked"
  | "entry_count"
  | "leader_name"
  | "created_at"
  | "ended_at"
>;

/** `GET /api/softres/runs`: one past raid on soft reserves. Its recap has the bosses and loot. */
export type SoftresRun = {
  code: string;
  title: string;
  raid: string;
  raid_name: string;
  leader_name: string;
  at: string;
  ended: boolean;
  reserves_per_player: number;
  entry_count: number;
  bosses_down: number;
  boss_count: number;
  awarded: number;
  disenchanted: number;
  can_manage: boolean;
};
export type SoftresRunPage = {
  items: SoftresRun[];
  /** How many the viewer could show again. */
  hidden: number;
  page: number;
  page_count: number;
  total: number;
};
/** `GET /api/softres/runs/loot`: one drop from any past raid. */
export type SoftresRunLoot = SoftresLoot & { boss: string; code: string; raid_name: string };

/** `GET /api/softres/deleted`: a sheet its creator or an officer can bring back until `erased_at`. */
export type SoftresDeletedSheet = SoftresSheetSummary & { deleted_at: string; deleted_by: string; erased_at: string };

/** One character the viewer may pick as their identity: a Battle.net account character or a known guild
 * character, merged by name (Battle.net wins). */
export type SoftresCharacter = {
  name: string;
  surname: string;
  class: CharClass | null;
  level: number | null;
  source: "battlenet" | "guild";
};

/** `GET /api/softres/me` (anyone): what the viewer can identify as, before they've typed or picked anything. */
export type SoftresIdentity = {
  discord: { name: string; is_guild_member: boolean } | null;
  battlenet: { battletag: string; guild_linked: boolean } | null;
  characters: SoftresCharacter[];
};

export type SoftresChangeAction =
  | "reserved"
  | "changed"
  | "removed"
  | "claimed"
  | "leader_added"
  | "leader_changed"
  | "leader_removed"
  | "created"
  | "settings"
  | "locked"
  | "unlocked"
  | "ended"
  | "reopened"
  | "deleted"
  | "restored"
  | "discord_requested"
  | "discord_ready"
  | "discord_failed"
  | "helper_code"
  | "helper_joined"
  | "helper_left"
  | "helper_removed"
  | "loot";

/** One row of `GET /api/softres/{code}/history` (manager only), newest first. */
export type SoftresChange = {
  at: string;
  action: SoftresChangeAction;
  character: string | null;
  items_before: number[];
  items_after: number[];
  /** What a sheet-level change did, in words. Null on older rows. */
  detail: string | null;
  actor: string;
};

/** `POST /api/softres` body (raid required); `PATCH` takes any subset, `raid` not allowed. */
export type SoftresSettingsBody = {
  raid?: string;
  title?: string;
  starts_at?: string | null;
  locks_at?: string | null;
  reserves_per_player?: number;
  allow_double?: boolean;
  hide_reserves?: boolean;
  note?: string;
  hard_reserves?: number[];
  boss_status?: { name: string; down: boolean };
  boss_plan?: NonNullable<SoftresSheet["boss_plan"]>;
  extra_items?: number[];
  /** Present replaces the whole object; `{ v: 1 }` clears it. */
  limits?: SoftresLimits | null;
  require_sign_in?: boolean;
  /** PATCH only: keeps a test or private raid out of the guild's past raids. */
  unlisted?: boolean;
  /** PATCH only: `true` sets `locked_at` now, `false` clears `locked_at` AND `locks_at`. */
  locked?: boolean;
  /** PATCH only: `true` ends the raid and locks the sheet, `false` reopens it. */
  ended?: boolean;
  /** POST only: create then request a one-click PUG Discord group in the same call. */
  discord_group?: boolean;
};

export type SoftresEntryBody = { character: string; wow_class?: CharClass | null; items: number[]; note?: string };

export const DEFAULT_RESERVES_PER_PLAYER = 2;
export const MIN_RESERVES_PER_PLAYER = 1;
export const MAX_RESERVES_PER_PLAYER = 4;

/** `localStorage` key for a sheet's edit token (an unverified, typed-name entry's only proof of ownership). */
function softresTokenKey(code: string): string {
  return `softres:${code}`;
}

export function getSoftresToken(code: string): string | null {
  try {
    return localStorage.getItem(softresTokenKey(code));
  } catch {
    return null;
  }
}

export function setSoftresToken(code: string, token: string): void {
  try {
    localStorage.setItem(softresTokenKey(code), token);
  } catch {
    // Storage blocked: the viewer just re-identifies by typed name next visit, same as a brand-new PUG.
  }
}

export function clearSoftresToken(code: string): void {
  try {
    localStorage.removeItem(softresTokenKey(code));
  } catch {
    // Nothing to clean up if storage was never reachable.
  }
}

function tokenHeaders(code: string): HeadersInit | undefined {
  const token = getSoftresToken(code);
  return token ? { "X-Softres-Token": token } : undefined;
}

/** `GET /api/softres/{code}` (anyone): sends the viewer's stored token, if any, so an unverified entry still
 * resolves to `mine`. 404 unknown code. */
export function fetchSoftresSheet(code: string, init?: RequestInit): Promise<SoftresSheet> {
  return apiFetch<SoftresSheet>(`/api/softres/${code}`, {
    ...init,
    headers: { ...tokenHeaders(code), ...init?.headers },
  });
}

/** `POST /api/softres/{code}/discord` (manager): starts a one-click PUG Discord group for this sheet. 409
 * `discord_busy` when one is already requested or ready. */
export function startSoftresDiscord(code: string, init?: RequestInit): Promise<SoftresSheet> {
  return apiFetch<SoftresSheet>(`/api/softres/${code}/discord`, { ...init, method: "POST" });
}

/** `POST /api/softres/{code}/addon` (manager) response: whether a manually-pasted `SQR1:` export changed the
 * sheet. */
export type SoftresAddonApplyResult = { status: "applied" | "unchanged"; message: string };

/** `POST /api/softres/{code}/addon` (manager): manually applies a copied `SQR1:` addon export string to this
 * sheet — the same update Companion otherwise pushes on its own on `/reload` or logout once this sheet has addon
 * sync turned on. Replaces reserves, hard reserves and the boss plan; boss kills only merge in, never undone by an
 * older export. 409 (no overwrite) on a stale or mismatched payload. */
export function applySoftresAddonPayload(
  code: string,
  payload: string,
  init?: RequestInit,
): Promise<SoftresAddonApplyResult> {
  return apiFetch<SoftresAddonApplyResult>(`/api/softres/${code}/addon`, {
    ...init,
    method: "POST",
    body: JSON.stringify({ payload }),
  });
}

/** `PUT /api/softres/{code}/entry` (anyone): create/replace the viewer's own entry. Stores the returned token (set
 * only on create) under `softres:<code>` so later visits still resolve to this entry. */
export async function saveMySoftresEntry(
  code: string,
  body: SoftresEntryBody,
  init?: RequestInit,
): Promise<SoftresEntry> {
  const result = await apiFetch<{ entry: SoftresEntry; token: string | null }>(`/api/softres/${code}/entry`, {
    ...init,
    method: "PUT",
    headers: { ...tokenHeaders(code), ...init?.headers },
    body: JSON.stringify(body),
  });
  if (result.token) {
    setSoftresToken(code, result.token);
  }
  return result.entry;
}

/** `DELETE /api/softres/{code}/entry` (anyone, own entry). */
export function removeMySoftresEntry(code: string, init?: RequestInit): Promise<void> {
  return apiFetch<void>(`/api/softres/${code}/entry`, {
    ...init,
    method: "DELETE",
    headers: { ...tokenHeaders(code), ...init?.headers },
  });
}

/** Downloads `GET /api/softres/{code}/csv` (manager) as a file, since it isn't JSON and `apiFetch` can't parse it. */
export async function downloadSoftresCsv(code: string, signal?: AbortSignal): Promise<void> {
  const response = await fetch(`/api/softres/${code}/csv`, { credentials: "same-origin", signal });
  if (!response.ok) {
    throw new Error(`Couldn't download the CSV (status ${response.status})`);
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `softres-${code}.csv`;
  link.click();
  URL.revokeObjectURL(url);
}

/** Keep the case-sensitive raid ID, never a token or fragment from the clipboard. */
export function parseSoftresItLink(value: string): string | null {
  const match = /^(?:https:\/\/)?(?:www\.)?softres\.it\/raid\/([a-z0-9]{8})\/?(?:[?#].*)?$/i.exec(value.trim());
  return match ? `https://softres.it/raid/${match[1]}` : null;
}

/** Pulls an item id out of a pasted Wowhead URL (`.../item=278202` or `?item=278202...`), or a bare numeric id. */
export function parseItemIdInput(value: string): number | null {
  const trimmed = value.trim();
  if (/^\d+$/.test(trimmed)) {
    return Number(trimmed);
  }
  const match = /item=(\d+)/.exec(trimmed);
  return match ? Number(match[1]) : null;
}

/** "Nox Zul" or "nox-zul" -> "nox-zul", the character lookup slug; null if neither shape matches. Mirrors the same
 * parse the officer sync console uses for character lookups. */
export function parseCharacterSlug(value: string): string | null {
  const trimmed = value.trim();
  const twoWords = /^(\S+)\s+(\S+)$/.exec(trimmed);
  if (twoWords) {
    return `${twoWords[1]}-${twoWords[2]}`.toLowerCase();
  }
  return /^[^\s/?#-]+-[^\s/?#-]+$/.test(trimmed) ? trimmed.toLowerCase() : null;
}

/** "Paladins and warriors only", "2 of 3 players" and the leader's note: what a player should know before picking. */
export function itemRules(sheet: SoftresSheet, id: number, reservers: number): string[] {
  const [cap, classes] = [itemCap(sheet.limits, id), itemClasses(sheet.limits, id)];
  const note = sheet.hard_reserves.includes(id) ? null : itemLimitRow(sheet.limits, id)?.note;
  if (itemOpen(sheet, id)) return [OPEN_ROLL, ...(note ? [note] : [])];
  const names = (classes ?? []).map((name) => bonusName({ who: "class", name, n: 1 }));
  return [
    ...(names.length ? [`${new Intl.ListFormat("en").format(names)} only`] : []),
    ...(cap ? [`${sheet.hidden ? "Up to" : `${reservers} of`} ${cap} player${cap === 1 ? "" : "s"}`] : []),
    ...(note ? [note] : []),
  ];
}

const OPEN_ROLL = "No reserves, everyone rolls";

/** Whether nobody can reserve `id` because everyone rolls for it. A hard reserve comes first. */
export function itemOpen(sheet: SoftresSheet, id: number): boolean {
  return !sheet.hard_reserves.includes(id) && Boolean(itemLimitRow(sheet.limits, id)?.open);
}

/** Why the viewer can't pick `id`, or "" when they can. `usable` is what their class can use, once that's known. */
export function pickBlocked(
  sheet: SoftresSheet,
  id: number,
  others: number,
  { wowClass, usable }: { wowClass: CharClass | null; usable: Set<number> | null },
): string {
  const [cap, classes] = [itemCap(sheet.limits, id), itemClasses(sheet.limits, id)];
  if (itemOpen(sheet, id) && !sheet.mine?.items.includes(id)) return OPEN_ROLL;
  if (cap && !sheet.hidden && others >= cap && !sheet.mine?.items.includes(id)) return "Full";
  if (classes && wowClass && !classes.includes(wowClass.toUpperCase())) return "Not for your class";
  if (sheet.limits?.usable && usable && !usable.has(id)) return "Your class can't use it";
  return "";
}

/** Every item named on a raid's loot table (every boss, including a trash pseudo-boss), keyed by id. */
export function raidItemMap(raid: SoftresRaid, extraItems: SoftresItem[]): Map<number, SoftresItem> {
  const map = new Map<number, SoftresItem>();
  for (const boss of raid.bosses) {
    for (const item of boss.loot) {
      map.set(item.id, item);
    }
  }
  for (const item of extraItems) {
    map.set(item.id, item);
  }
  return map;
}
