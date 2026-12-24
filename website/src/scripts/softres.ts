// Soft reserves (SR): a raid leader makes a sheet for one of the three Forever raids, shares its link, and PUG
// players pick their reserves from that raid's loot table. Mirrors the shapes in the shared contract
// (local://softres-contract.md): the site serves /softres/ (list + create) and /softres/sheet/?id=<code>. Imported
// by those two page scripts only.
import { type CharClass, apiFetch } from "./api";

export type SoftresItem = {
  id: number;
  name: string;
  slot: string;
  quality: string;
  boss: string | null;
  /** Wowhead icon name. Missing on leader-added items. */
  icon?: string | null;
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

/** How many picks the viewer may have. After the first kill they keep what they had, or get the late allowance. */
export function pickLimit(sheet: SoftresSheet): number {
  return sheet.downed_bosses.length
    ? Math.max(lateLimit(sheet), sheet.mine?.items.length ?? 0)
    : sheet.reserves_per_player;
}

/** The leader's rules beyond the item list, as sentences for players. */
export function ruleLines(sheet: SoftresSheet): string[] {
  const { late_rule: late = "full", hr_kinds: kinds = [] } = sheet.boss_plan ?? {};
  const count = lateLimit(sheet);
  return [
    ...(kinds.length ? [`Hard reserved by type: ${kinds.map((kind) => HARD_KINDS[kind]).join(", ")}.`] : []),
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
  pull_id: string | null;
  loot: SoftresLoot[];
};

/** `GET /api/softres/{code}/recap`: bosses in the order they died, each with who got what. */
export type SoftresRecap = { started_at: string | null; ended_at: string | null; bosses: SoftresRecapBoss[] };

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
