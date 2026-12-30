// Shared client-side helpers for the SideQuest member hub pages: typed fetch wrapper, API
// response shapes (mirrors packages/sidequest-common schemas), and small DOM/string utilities.
// Imported by the <script> tags on /events/, /events/detail/, /addons/, /account/ and /officers/.

export type Me = {
  id: number;
  discord_id: string;
  username: string;
  display_name: string;
  avatar_url: string | null;
  is_guild_member: boolean;
  is_officer: boolean;
  is_gm: boolean;
  battletag: string | null;
  roster_confirmed: boolean;
  terminal_name?: string | null;
};

export type EventKind =
  | "raid"
  | "dungeon"
  | "world_boss"
  | "leveling"
  | "pvp"
  | "social"
  | "transmog"
  | "other"
  | "recruitment";

export const EVENT_KINDS: EventKind[] = [
  "raid",
  "dungeon",
  "world_boss",
  "leveling",
  "pvp",
  "social",
  "transmog",
  "other",
  "recruitment",
];

export const EVENT_KIND_LABELS: Record<EventKind, string> = {
  raid: "Raid",
  dungeon: "Dungeon",
  world_boss: "World Boss",
  leveling: "Leveling",
  pvp: "PvP",
  social: "Social",
  transmog: "Transmog",
  other: "Other",
  recruitment: "Recruitment Drive",
};

/** Attendance EP per kind when an event has no override; mirrors `EVENT_KIND_EP` in sidequest_common. */
export const EVENT_KIND_EP: Record<EventKind, number> = {
  raid: 10,
  dungeon: 5,
  world_boss: 5,
  leveling: 3,
  pvp: 3,
  social: 2,
  transmog: 2,
  other: 2,
  recruitment: 0,
};

/** The highest attendance EP an officer can set on one event. */
export const MAX_EVENT_EP = 50;

/** Kinds whose sign-ups require character, class and role. */
export const ROLE_KINDS: EventKind[] = ["raid", "dungeon", "world_boss"];

/** Kinds with no sign-ups at all; the API rejects sign-ups to these and every UI hides sign-up controls. */
export const NO_SIGNUP_KINDS: EventKind[] = ["recruitment"];

export type Role = "tank" | "healer" | "dps";
export type SignupStatus = "signed" | "tentative" | "absent";
export type EventStatus = "scheduled" | "cancelled" | "completed";
export type CharClass = "warrior" | "paladin" | "hunter" | "rogue" | "priest" | "shaman" | "mage" | "warlock" | "druid";

/** A repeating event series' schedule rule, as read back on `EventSeriesSummary.rule`. */
export type SeriesRule = {
  weekdays: number[];
  interval_weeks: 1 | 2;
  /** "HH:MM", 24h, wall-clock in `timezone`. */
  start_time: string;
  timezone: string;
  duration_minutes: number | null;
  starts_on: string;
  until: string | null;
};

/** The lean series reference an occurrence carries on `EventSummary.series`. */
export type SeriesRef = {
  id: string;
  weekdays: number[];
  interval_weeks: 1 | 2;
  start_time: string;
  timezone: string;
};

/** `GET/POST/PATCH /api/event-series` response shape. */
export type EventSeriesSummary = {
  id: string;
  kind: EventKind;
  title: string;
  location: string;
  size: number | null;
  ep: number;
  ep_override: number | null;
  notes: string | null;
  rule: SeriesRule;
  active: boolean;
  next_starts_at: string | null;
};

export type EventCounts = {
  tank: number;
  healer: number;
  dps: number;
  signed: number;
  tentative: number;
  absent: number;
  /** People who clicked Interested on the event in Discord. */
  interested: number;
};

export type EventSummary = {
  id: string;
  kind: EventKind;
  title: string;
  /** `""` for events first created in Discord, or kinds that don't track a location. */
  location: string;
  starts_at: string;
  ends_at: string | null;
  /** `null` for events first created in Discord, or when no size was set. */
  size: number | null;
  /** Attendance EP: `ep_override` if an officer set one, else the kind's preset. */
  ep: number;
  ep_override: number | null;
  status: EventStatus;
  /** `null` for anonymous visitors (no session, no bot `X-API-Key`). */
  notes: string | null;
  /** `null` for anonymous visitors (no session, no bot `X-API-Key`). */
  counts: EventCounts | null;
  /** Null for one-off events, or occurrences detached from their series. */
  series: SeriesRef | null;
};

export type SignupMember = { display_name: string; avatar_url: string | null };

// ——— Raid readiness (RaidReadinessUI) ———
/** A signed-up character's gear readiness for a raid, from the matched roster character's Battle.net profile. */
export type SignupReadiness = {
  slug: string;
  level: number;
  /** `null` when the character has no published Battle.net profile yet. */
  item_level: number | null;
  spec: string | null;
  below_minimum: boolean;
};

export type Signup = {
  id: string;
  member: SignupMember;
  character: string | null;
  class: CharClass | null;
  role: Role | null;
  status: SignupStatus;
  comment: string | null;
  group: number | null;
  bench: boolean;
  updated_at: string;
  /** `null` when the sign-up's character name matches no single roster character. */
  readiness?: SignupReadiness | null;
};

/** `PUT /api/raid-readiness` request/response body. */
export type RaidReadiness = { min_item_level: number | null };

/** Discord "Interested" clicks: `members` lists only people who have signed in on the site. */
export type DiscordInterest = { count: number; members: SignupMember[] };

export type EventDetail = EventSummary & {
  /** Empty for anonymous visitors (no session, no bot `X-API-Key`). */
  signups: Signup[];
  my_signup: Signup | null;
  /** `null` for anonymous visitors (no session, no bot `X-API-Key`). */
  discord_interest: DiscordInterest | null;
  /** Members away (see `AwayRange`) on this event's start date, America/Chicago. `null` for anonymous visitors. */
  away: SignupMember[] | null;
  /** Raid gear floor officers set with `PUT /api/raid-readiness`. `null` when none is set. */
  min_item_level?: number | null;
};

// ——— Recruitment drives: GET /api/events/{id}/recruitment (guild member), GET/POST /api/recruitment/payouts[/paid]
// (officer). Mirrors `sidequest_common.schemas.recruitment` (local://recruitment-contract.md). A recruitment
// drive is an `EventSummary`/`EventDetail` with `kind: "recruitment"`; it has no sign-ups.

/** The rules line shown on a drive's page and the officers' events form. */
export const RECRUITMENT_RULES_LINE =
  "Invite new players to the guild. Whoever brings in the most recruits who stay 7 days and reach level 10 wins 10g, and ties each win 10g. Payouts go out a week after the drive ends.";

/** Default drive length offered in the officers' events form, mirroring `DRIVE_DEFAULT_DAYS` in sidequest_common. */
export const DRIVE_DEFAULT_DAYS = 14;

export type DriveRecruitStatus = "invited" | "counting" | "qualified" | "disqualified";

/** Only set when `status` is `"disqualified"`. */
export type DriveRecruitReason = "returning" | "own_alt" | "left" | "low_level" | "never_joined" | "officer";

/** One inviter's standing on a drive's leaderboard, highest `qualified` first. */
export type RecruitLeader = {
  inviter: string;
  member_name: string | null;
  discord_id: string | null;
  invited: number;
  joined: number;
  counting: number;
  qualified: number;
};

/** One recruit on a drive's full list. */
export type DriveRecruit = {
  recruit: string;
  inviter: string;
  invited_at: string;
  joined_at: string | null;
  qualifies_at: string | null;
  status: DriveRecruitStatus;
  reason: DriveRecruitReason | null;
  paid_at: string | null;
};

export type DriveTotals = {
  invited: number;
  joined: number;
  counting: number;
  qualified: number;
  disqualified: number;
  paid: number;
};

/** `GET /api/events/{event_id}/recruitment` (signed-in guild member). 404 when the event isn't a drive. */
export type RecruitmentDrive = {
  event_id: string;
  title: string;
  starts_at: string;
  ends_at: string;
  settles_at: string;
  reward_copper: number;
  min_level: number;
  stay_days: number;
  totals: DriveTotals;
  leaders: RecruitLeader[];
  recruits: DriveRecruit[];
};

/** One row of `GET /api/recruitment/payouts` (officer): one inviter's take on one drive. */
export type RecruitPayout = {
  event_id: string;
  title: string;
  settles_at: string;
  inviter: string;
  member_name: string | null;
  recruits: string[];
  copper: number;
  paid_at: string | null;
  paid_by: string | null;
  paid_via: "site" | "addon" | null;
};

/** `POST /api/recruitment/payouts/paid` (officer) body. */
export type RecruitPayoutMarkPaid = { event_id: string; inviter: string };

export type AddonOrigin = "guild" | "community";

export const ADDON_ORIGINS: AddonOrigin[] = ["guild", "community"];

/** Mirrors `ADDON_ORIGIN_LABELS` in sidequest_common. */
export const ADDON_ORIGIN_LABELS: Record<AddonOrigin, string> = {
  guild: "Made by SideQuest",
  community: "Community pick",
};

export type AddonCategory = "raid_required" | "raid" | "tank_heal" | "general" | "goldmaking" | "leveling" | "pvp";

/** Contract (display) order: matches `AddonCategory` in sidequest_common. */
export const ADDON_CATEGORIES: AddonCategory[] = [
  "raid_required",
  "raid",
  "tank_heal",
  "general",
  "goldmaking",
  "leveling",
  "pvp",
];

/** Mirrors `ADDON_CATEGORY_LABELS` in sidequest_common. */
export const ADDON_CATEGORY_LABELS: Record<AddonCategory, string> = {
  raid_required: "Required for raids",
  raid: "Suggested for raids",
  tank_heal: "Suggested for tanks and healers",
  general: "Suggested for everyone",
  goldmaking: "Suggested for gold making",
  leveling: "Suggested for leveling",
  pvp: "Suggested for PvP",
};

export type Addon = {
  id: string;
  slug: string;
  name: string;
  summary: string;
  version: string;
  download_url: string;
  homepage_url: string | null;
  origin: AddonOrigin;
  category: AddonCategory;
  updated_at: string;
};

/** A Discord role shown on a `GmMember`, highest position first; color `null` means Discord's default (no color). */
export type RoleTag = { id: string; name: string; color: string | null };

/** `GET /api/gm/members[/{id}]` row: everyone who has ever signed in, GM-eyes-only. */
export type GmMember = {
  id: number;
  discord_id: string;
  username: string;
  display_name: string;
  avatar_url: string | null;
  roles: RoleTag[];
  is_guild_member: boolean;
  is_officer: boolean;
  is_gm: boolean;
  roster_confirmed_at: string | null;
  battletag: string | null;
  battlenet_linked_at: string | null;
  first_seen_at: string;
  last_login_at: string | null;
  signup_count: number;
  case_count: number;
  level: number | null;
};

/** One of a member's event sign-ups, as listed on `GmMemberDetail`. */
export type GmSignup = {
  event_id: string;
  title: string;
  kind: EventKind;
  starts_at: string;
  event_status: EventStatus;
  status: SignupStatus;
  character: string | null;
  class: CharClass | null;
  role: Role | null;
  comment: string | null;
};

/** `GET /api/gm/cases[?user_id=]`, and the cases listed on `GmMemberDetail`/`GmIncidentDetail`. */
export type GmCase = {
  case_number: number;
  action: string;
  user_id: string | null;
  user_name: string | null;
  moderator_id: string | null;
  moderator_name: string | null;
  reason: string | null;
  duration_seconds: number | null;
  created_at: string;
  reporter_id: string | null;
  reporter_name: string | null;
  status: "open" | "closed" | null;
  resolution: string | null;
  report_number: number | null;
  thread_url: string | null;
  incident_number: number | null;
  has_transcript: boolean;
};

/** One attachment on a transcript message, `GET /api/gm/cases/{n}/transcript`. `kept` is whether the site has its own
 * copy; when false, `url` is Discord's own link, which expires after about 24 hours. */
export type GmTranscriptAttachment = {
  filename: string;
  content_type: string | null;
  size: number | null;
  url: string;
  kept: boolean;
};

/** An earlier version of an edited transcript message, oldest first. */
export type GmTranscriptEdit = { content: string; at: string };

/** One message of a report/response thread's saved transcript, `GET /api/gm/cases/{n}/transcript`, oldest first.
 * `content` is the latest text (the text when it was deleted, for a deleted message). */
export type GmTranscriptMessage = {
  message_id: string;
  author_id: string;
  author_name: string;
  content: string;
  posted_at: string;
  edited_at: string | null;
  deleted_at: string | null;
  edits: GmTranscriptEdit[];
  attachments: GmTranscriptAttachment[];
};

/** One row of `GET /api/gm/incidents`. */
export type GmIncidentSummary = {
  incident_number: number;
  title: string;
  status: "open" | "closed";
  notes: string | null;
  created_at: string;
  updated_at: string;
  case_count: number;
  people: string[];
};

/** `GET/POST/PATCH /api/gm/incidents[/{n}]`: an incident with every case in it, oldest first. */
export type GmIncidentDetail = {
  incident_number: number;
  title: string;
  status: "open" | "closed";
  notes: string | null;
  created_by: number | null;
  created_at: string;
  updated_at: string;
  cases: GmCase[];
};

/** `GET /api/gm/members/{id}` full profile. */
export type GmMemberDetail = {
  member: GmMember;
  signups: GmSignup[];
  cases: GmCase[];
  xp: number | null;
  message_count: number | null;
};

export type GmLogKind = "signup" | "sign_in" | "battlenet" | "officer" | "moderation";

/** One row of `GET /api/gm/log`. */
export type LogEntry = {
  id: string;
  at: string;
  kind: GmLogKind;
  actor: { display_name: string; avatar_url: string | null } | null;
  summary: string;
  detail: string | null;
  member_id: number | null;
  event_id: string | null;
  case_number: number | null;
};

export type LogPage = { entries: LogEntry[]; next_before: string | null };

export type AttendanceRange = "last_30" | "season" | "all_time";

/** One past event on the attendance tab's event picker. */
export type AttendanceEventSummary = {
  id: string;
  title: string;
  kind: EventKind;
  starts_at: string;
  status: EventStatus;
  attendance_taken_at: string | null;
  needs_attendance: boolean;
};

/** A guild member not currently signed up for the event, offered as a walk-in. */
export type WalkInCandidate = { member_id: number; display_name: string; avatar_url: string | null };

/** One sign-up on the attendance marking screen (`GET/PUT /api/events/{id}/attendance`). */
export type AttendanceSignup = {
  signup_id: string;
  member_id: number;
  display_name: string;
  avatar_url: string | null;
  character: string | null;
  class: CharClass | null;
  role: Role | null;
  status: SignupStatus;
  attended: boolean | null;
  is_walk_in: boolean;
  voice_minutes: number;
  suggested_attended: boolean;
};

export type AttendanceDetail = {
  event: AttendanceEventSummary;
  signups: AttendanceSignup[];
  walk_in_candidates: WalkInCandidate[];
};

export type AttendanceMarkEntry = { signup_id: string; attended: boolean };

export type WalkInCreate = {
  member_id: number;
  character?: string | null;
  class?: CharClass | null;
  role?: Role | null;
};

export type AttendanceMark = { entries: AttendanceMarkEntry[]; walk_ins: WalkInCreate[] };

/** One member's line on `GET /api/attendance/report`. */
export type MemberAttendanceRow = {
  member_id: number;
  display_name: string;
  avatar_url: string | null;
  signed_up: number;
  came: number;
  no_shows: number;
  walk_ins: number;
  attendance_rate: number;
  last_attended: string | null;
};

export type AttendanceReport = { range: AttendanceRange; raids_only: boolean; rows: MemberAttendanceRow[] };

/** One week's point on `GET /api/attendance/trends`. */
export type AttendanceTrendPoint = { week_start: string; attendees: number; signed_up: number; show_rate: number };

export type AttendanceTrends = { range: AttendanceRange; raids_only: boolean; points: AttendanceTrendPoint[] };

export type VoiceChannelCount = { name: string; count: number };

/** ``GET /api/discord/live``: empty counts (``online: null``, ``voice: []``) when the bot hasn't reported recently. */
export type DiscordLive = {
  online: number | null;
  members: number | null;
  voice: VoiceChannelCount[];
  reported_at: string | null;
};

export type DiscordOnlineStatus = "online" | "idle" | "dnd";

export type DiscordOnlineMember = {
  name: string;
  status: DiscordOnlineStatus;
  avatar_url: string | null;
  activity: string | null;
};

/** ``GET /api/discord/online`` (members only): the guild widget's live roster, or empty when Discord didn't answer. */
export type DiscordOnline = {
  presence_count: number | null;
  members: DiscordOnlineMember[];
  ok: boolean;
};

export type RecruitingPriority = "normal" | "high";

export type RecruitingRoleWant = { role: Role; priority: RecruitingPriority; note: string | null };

export type RecruitingClassWant = { class: CharClass; priority: RecruitingPriority; note: string | null };

/** ``GET /api/recruiting`` (public): what the guild is currently recruiting for, empty if nothing is wanted. */
export type Recruiting = {
  roles: RecruitingRoleWant[];
  classes: RecruitingClassWant[];
  updated_at: string | null;
};

/** `GET/POST /api/me/calendar`: the signed-in member's private calendar feed link. */
export type CalendarLink = { token: string; url: string };

/** One of the signed-in member's away ranges (`GET/POST /api/me/away`); `start_date`/`end_date` are inclusive. */
export type AwayRange = { id: string; start_date: string; end_date: string; note: string | null };

/** One competitive Hall of Heroes season; mirrors `sidequest_common.schemas.heroes.Season`. */
export type Season = { id: string; name: string; starts_at: string; ends_at: string | null };

/** `season-one` is the only entry today; append here (not computed) the day a second season ships. */
export const SEASONS: Season[] = [
  { id: "season-one", name: "Season One", starts_at: "2026-11-04T00:00:00+00:00", ends_at: null },
];

/** One member's stats for one season (or all time), on a leaderboard row or a profile. */
export type HeroSeasonStats = { ep: number; raids_attended: number; events_attended: number; attendance_rate: number };

/** One character linked to a hero; mirrors `sidequest_common.schemas.heroes.HeroCharacter`. */
export type HeroCharacter = {
  /** `First Surname`, or just the first name until Battle.net has matched it. */
  name: string;
  /** Battle.net address for `/characters/detail/?slug=`; `null` until matched. */
  slug: string | null;
  wow_class: CharClass | null;
  race: string | null;
  spec: string | null;
  level: number | null;
  item_level: number | null;
  is_main: boolean;
};

/** `60 Night Elf Druid`, dropping whatever Battle.net hasn't told us yet. */
export function heroCharacterSummary(character: HeroCharacter): string {
  const cls = character.wow_class ? capitalize(character.wow_class) : null;
  return [character.level !== null ? String(character.level) : null, character.race, cls]
    .filter((part): part is string => Boolean(part))
    .join(" ");
}

/** One `GET /api/heroes` leaderboard row. */
export type HeroRow = {
  /** Position by EP this season; `null` for members listed with no EP yet. */
  rank: number | null;
  member_id: number;
  discord_id: string;
  display_name: string;
  avatar_url: string | null;
  wow_class: CharClass | null;
  chat_level: number;
  ep: number;
  raids_attended: number;
  events_attended: number;
  badge_ids: string[];
  /** The member's main character; `null` when none is linked. */
  main: HeroCharacter | null;
};

/** `GET /api/heroes?season=<id|all|month>`. Members only: 401 signed out. */
export type HeroLeaderboard = { season_id: string; season_name: string; rows: HeroRow[] };

/** One recent event on a profile's recent-events list. */
export type HeroRecentEvent = { id: string; kind: EventKind; title: string; starts_at: string; ep: number };

/** One badge a member has earned, for the profile's badge case; mirrors `sidequest_common.schemas.badges.EarnedBadge`. */
export type EarnedBadge = { id: string; name: string; description: string; icon: string; earned_at: string };

/** `GET /api/heroes/{member_id}`. Members only: 401 signed out, 404 unknown member. */
export type HeroProfile = {
  member_id: number;
  discord_id: string;
  display_name: string;
  avatar_url: string | null;
  wow_class: CharClass | null;
  rank: number | null;
  chat_level: number;
  chat_xp: number;
  chat_xp_into_level: number;
  chat_xp_for_next_level: number;
  seasons: Record<string, HeroSeasonStats>;
  all_time: HeroSeasonStats;
  first_event_date: string | null;
  recent_events: HeroRecentEvent[];
  badges: EarnedBadge[];
  /** Every linked character, main first, then highest level. */
  characters: HeroCharacter[];
};

/** Badge id -> name, for the leaderboard's badge tooltips; mirrors `sidequest_common.schemas.badges.BADGES`
 * (id and name only — the website never needs the Discord role color or the earning thresholds. Icons are drawn
 * gold sigils in `Sprites.astro`, not sent by the API). */
export const BADGE_INFO: Record<string, { name: string }> = {
  first_steps: { name: "First Steps" },
  first_raid: { name: "First Raid" },
  raid_regular: { name: "Raid Regular" },
  raid_veteran: { name: "Raid Veteran" },
  perfect_month: { name: "Perfect Month" },
  founding_member: { name: "Founding Member" },
  chatterbox: { name: "Chatterbox" },
  top_helper: { name: "Top Helper" },
  party_animal: { name: "Party Animal" },
  party_leader: { name: "Party Leader" },
  open_road: { name: "Open Road" },
  crossroads_host: { name: "Crossroads Host" },
  caravan_master: { name: "Caravan Master" },
};

/** Badge id -> the `Sprites.astro` symbol id for its gold sigil (e.g. `raid_veteran` -> `i-badge-raid-veteran`). */
export function badgeIconId(id: string): string {
  return `i-badge-${id.replaceAll("_", "-")}`;
}

// ——— Group voice channels (#lfg): GET /api/groups/stats, /api/groups/sessions[/{id}], /api/groups/leaderboard.
// Mirrors sidequest_common.schemas.groups; snowflakes are strings on the wire.

/** The kinds the `#lfg` panel offers. Mirrors `GROUP_KINDS`/`GROUP_KIND_LABELS` in sidequest_common; `social` is
 * labeled "Hangout" here, unlike `EVENT_KIND_LABELS`' "Social". */
export type GroupKind = "dungeon" | "raid" | "world_boss" | "leveling" | "pvp" | "social";

export const GROUP_KINDS: GroupKind[] = ["dungeon", "raid", "world_boss", "leveling", "pvp", "social"];

export const GROUP_KIND_LABELS: Record<GroupKind, string> = {
  dungeon: "Dungeon",
  raid: "Raid",
  world_boss: "World Boss",
  leveling: "Leveling",
  pvp: "PvP",
  social: "Hangout",
};

/** Looks up a group's kind label, falling back to the event kind label for any kind groups never actually use. */
export function groupKindLabel(kind: EventKind): string {
  return (GROUP_KIND_LABELS as Record<string, string>)[kind] ?? EVENT_KIND_LABELS[kind];
}

export type GroupEndReason = "empty" | "unjoined" | "owner" | "lost";

/** Someone on a stats list. `member_id` is set when they have a site account (links to their profile). */
export type GroupPerson = { discord_id: string; display_name: string; member_id: number | null };

/** One person's line on a stats list: `value` is minutes, groups, or partners depending on the list. */
export type GroupPersonStat = { person: GroupPerson; value: number; sessions: number };

/** Two people who grouped together. */
export type GroupDuoStat = { a: GroupPerson; b: GroupPerson; minutes: number; sessions: number };

/** Counted sessions and member-minutes for one kind. */
export type GroupKindStat = { kind: EventKind; sessions: number; minutes: number };

/** How often a named group (an instance, usually) was run. */
export type GroupInstanceStat = { kind: EventKind; name: string; sessions: number };

/** Counted sessions that started in one weekday/hour slot, America/Chicago. `weekday` 0 is Monday. */
export type GroupHourStat = { weekday: number; hour: number; sessions: number };

/** `GET /api/groups/stats` (officer): who groups, with whom, and what, over the last `days` days. Only counted
 * sessions feed the lists; `sessions_total` includes the rest. Lists hold at most ten lines each. */
export type GroupStats = {
  days: number;
  sessions_total: number;
  sessions_counted: number;
  grouped_minutes: number;
  by_kind: GroupKindStat[];
  top_instances: GroupInstanceStat[];
  most_grouped: GroupPersonStat[];
  most_social: GroupPersonStat[];
  best_duos: GroupDuoStat[];
  most_led: GroupPersonStat[];
  busy_hours: GroupHourStat[];
};

/** One message from a group channel's text chat. */
export type GroupTranscriptMessage = {
  author_discord_id: string;
  author_name: string;
  content: string;
  created_at: string;
  attachments: string[];
};

/** One line on `GET /api/groups/sessions` (officer). */
export type GroupSessionSummary = {
  id: string;
  kind: EventKind;
  name: string | null;
  channel_name: string;
  creator: GroupPerson;
  event_id: string | null;
  started_at: string;
  ended_at: string | null;
  end_reason: GroupEndReason | null;
  peak_size: number;
  grouped_minutes: number;
  counted: boolean;
  has_transcript: boolean;
};

/** `GET /api/groups/sessions/{id}` (officer): one session with who was in it and its chat, if still kept.
 * `transcript` is `null` once purged or past `transcript_expires_at`. */
export type GroupSessionDetail = GroupSessionSummary & {
  note: string | null;
  needs: Role[];
  members: GroupPersonStat[];
  transcript: GroupTranscriptMessage[] | null;
  transcript_expires_at: string | null;
};

/** One line on the public "most grouped" board. Only members with a site account appear. */
export type GroupLeaderboardRow = { member_id: number; display_name: string; groups: number; minutes: number };

/** `GET /api/groups/leaderboard` (public): members by counted groups joined, last 30 days and all time. */
export type GroupLeaderboard = { month: GroupLeaderboardRow[]; all_time: GroupLeaderboardRow[] };

export type StatsRange = "7d" | "30d" | "90d" | "all";

export const STATS_RANGES: StatsRange[] = ["7d", "30d", "90d", "all"];

export const STATS_RANGE_LABELS: Record<StatsRange, string> = {
  "7d": "Last 7 days",
  "30d": "Last 30 days",
  "90d": "Last 90 days",
  all: "All time",
};

/** Someone on a stats leaderboard or the "gone quiet" list; `member_id` is set when they have a site account. */
export type StatsPerson = {
  discord_id: string;
  display_name: string;
  avatar_url: string | null;
  member_id: number | null;
};

/** One line on a guild stats leaderboard: `value` is messages, voice minutes, events, groups or XP depending on the
 * list. */
export type StatsLeader = { person: StatsPerson; value: number };

/** `GET /api/stats` totals for one window, reused for both `totals` and the same-length `previous` window. */
export type StatsTotals = {
  active_members: number;
  messages: number;
  voice_minutes: number;
  events_attended: number;
  groups_joined: number;
  xp_gained: number;
};

/** One bucket on the guild stats trend chart, oldest first, zero-filled across the window. */
export type StatsTrendPoint = { start: string; messages: number; voice_minutes: number; active_members: number };

/** One non-zero cell of a weekday/hour activity heatmap, America/Chicago. `weekday` 0 is Monday. Shared by the
 * officers' guild-wide heatmap and a hero's own 90-day heatmap. */
export type StatsHourCell = { weekday: number; hour: number; messages: number; voice_minutes: number };

/** One member with no tracked message, voice or event activity in the last 30 days, on the officers' "Gone quiet"
 * list. */
export type StatsQuietMember = { person: StatsPerson; last_active_at: string | null; level: number };

/** `GET /api/stats?range=7d|30d|90d|all` (officer): guild-wide activity totals, trend, heatmap and leaderboards. */
export type GuildStats = {
  range: StatsRange;
  since: string | null;
  /** Earliest tracked `member_activity_hour` row in the guild; `null` if tracking hasn't started. */
  tracking_since: string | null;
  totals: StatsTotals;
  /** The same-length window right before `since`; `null` for `"all"`. */
  previous: StatsTotals | null;
  trend_bucket: "day" | "week";
  trend: StatsTrendPoint[];
  /** Non-zero cells only. */
  heatmap: StatsHourCell[];
  top_chatters: StatsLeader[];
  top_voice: StatsLeader[];
  top_events: StatsLeader[];
  top_groups: StatsLeader[];
  top_xp: StatsLeader[];
  gone_quiet: StatsQuietMember[];
};

/** XP earned by source on a hero's activity profile; `earlier` is XP earned before tracking started (or from
 * sources the breakdown doesn't cover), floored at zero. */
export type HeroXPSources = { chat: number; voice: number; events: number; groups: number; earlier: number };

/** The next level-role reward above a hero's current level, if the guild has one configured. */
export type HeroLevelReward = { level: number; role_name: string };

/** One day on a hero's last-30-days activity chart, oldest first, zero-filled. */
export type HeroDay = { day: string; messages: number; voice_minutes: number };

/** `GET /api/heroes/{member_id}/activity` (member, same gate as `GET /api/heroes/{id}`): the Hall of Heroes
 * profile's MEE6-style stats section — level, XP bar, guild-wide rank, streaks, sources and activity charts. */
export type HeroActivity = {
  member_id: number;
  level: number;
  xp: number;
  xp_into_level: number;
  xp_for_next_level: number;
  /** Guild-wide rank by total XP, like `/rank`; `null` if the member has no XP yet. */
  xp_rank: number | null;
  ranked_members: number;
  next_reward: HeroLevelReward | null;
  /** Lifetime message count. */
  message_count: number;
  /** All tracked voice minutes, lifetime. */
  voice_minutes: number;
  events_attended: number;
  groups_joined: number;
  messages_30d: number;
  voice_minutes_30d: number;
  /** Position among members by 30-day messages/voice; `null` if the member has none in the window. */
  chat_rank_30d: number | null;
  voice_rank_30d: number | null;
  current_streak_days: number;
  longest_streak_days: number;
  xp_sources: HeroXPSources;
  days: HeroDay[];
  /** Last 90 days, non-zero cells only. */
  heatmap: StatsHourCell[];
  tracking_since: string | null;
};

export const CLASSES: CharClass[] = [
  "warrior",
  "paladin",
  "hunter",
  "rogue",
  "priest",
  "shaman",
  "mage",
  "warlock",
  "druid",
];

export const ROLES: Role[] = ["tank", "healer", "dps"];

/** Lowercases a WoW class token as the addon reports it (e.g. `"WARRIOR"`) to match `CharClass` and the
 * `cls-*` color classes; `null`/empty stays `null` ("no class yet"). */
export function normalizeClass(cls: string | null | undefined): CharClass | null {
  return cls ? (cls.toLowerCase() as CharClass) : null;
}

/** Display label for a class token in any casing, e.g. the addon's `"WARRIOR"` or the site's own `"warrior"`;
 * used wherever a character's class may be unknown (`null`): the ledger, the officer console's character links. */
export function classLabel(cls: string | null | undefined): string {
  const normalized = normalizeClass(cls);
  return normalized ? capitalize(normalized) : "No class yet";
}

// ——— EPGP loot system: GET/POST /api/epgp/*, GET/POST/DELETE /api/me/characters. Mirrors the shapes in the
// addon ↔ site contract (local://addon-contract.md): the site owns the numbers, the addon only records facts.

/** The site's current loot rules, served on `GET /api/epgp/standings` and embedded in the `SQI1:` import string. */
export type EpgpRules = {
  ep: { boss_kill: number; progress: number; on_time: number; full_night: number };
  /** Keyed by `INVTYPE_*` (e.g. `"INVTYPE_HEAD"`). */
  gp: Record<string, number>;
  chase_multiplier: number;
  legendary_gp: number;
  os_percent: number;
  base_gp: number;
  min_gp: number;
  decay_percent: number;
  trial_days: number;
  /** Python `datetime.weekday()` value the weekly reset lands on (1 = Tuesday, Monday = 0); see
   * `epgp-calculator.ts`'s `nextResetAt` for converting to a JS day index. */
  weekly_reset_weekday: number;
  weekly_reset_hour_utc: number;
};

/** One row of `GET /api/epgp/standings`; `member_id: null` means an imported character nobody has linked yet. */
export type EpgpStandingRow = {
  member_id: number | null;
  name: string;
  /** The main character's key, for `GET /api/epgp/ledger?character=`. Show `main_name` instead. */
  main: string | null;
  /** The main character's name as the game shows it (`First Surname`). */
  main_name: string | null;
  /** As the addon reports it (e.g. `"WARRIOR"`); lowercase before using a `cls-*` color class. */
  class: string | null;
  characters: string[];
  ep: number;
  gp: number;
  pr: number;
  trial: boolean;
};

export type EpgpStandings = { generated_at: string; rules: EpgpRules; rows: EpgpStandingRow[] };

export type EpgpLedgerKind = "ep" | "gp";
export type EpgpLedgerReason = "boss_kill" | "progress" | "on_time" | "full_night" | "standby" | "loot" | "adjust";

/** One row of `GET /api/epgp/ledger`, newest first. `decayed` is `amount` after weekly decay is applied on read. */
export type EpgpLedgerEntry = {
  id: string;
  at: string;
  kind: EpgpLedgerKind;
  amount: number;
  decayed: number;
  reason: EpgpLedgerReason;
  note: string | null;
  character: string | null;
  member_id: number | null;
  member_name: string | null;
  officer: string | null;
  item_name: string | null;
  response: EpgpLootResponseKind | null;
  voided: boolean;
};

export type EpgpLedgerPage = { entries: EpgpLedgerEntry[] };

export type EpgpLootResponseKind = "ms" | "os" | "alt" | "council" | "de" | "bank";
export type EpgpCouncilKind = "chase" | "legendary" | "tier";

/** One row of `GET /api/epgp/loot`, newest first. */
export type EpgpLootItem = {
  id: string;
  at: string;
  item_id: number;
  item_name: string;
  /** 0-4, the game's item-quality scale (matches `--q-*` CSS vars from 1 up; 0 is poor and unused here). */
  quality: number;
  character: string | null;
  member_id: number | null;
  member_name: string | null;
  response: EpgpLootResponseKind;
  gp: number;
  instance_name: string | null;
  encounter_name: string | null;
  voided: boolean;
  council_reason: string | null;
  council_kind: EpgpCouncilKind | null;
};

/** Response for `GET /api/epgp/loot`: one page of a filtered set. `page`/`page_count`/`total` cover the whole
 * filtered set (not just `items`), so a client can page through or export everything matching without silently
 * truncating it. */
export type EpgpLootPage = { items: EpgpLootItem[]; page: number; page_count: number; total: number };

/** Query params `GET /api/epgp/loot` accepts, all optional on top of `limit`/`page`. */
export type EpgpLootFilters = {
  item_id?: number;
  member_id?: number;
  character_name?: string;
  response?: EpgpLootResponseKind;
  instance_name?: string;
  encounter_name?: string;
  q?: string;
  since?: string;
  before?: string;
  voided?: boolean;
};

/** One encounter's attempt history on `GET /api/epgp/progression`. */
export type EpgpProgressionEncounter = {
  encounter_id: number;
  name: string;
  first_kill_at: string | null;
  kills: number;
  wipes: number;
  last_attempt_at: string | null;
};

export type EpgpProgressionInstance = {
  instance_id: number;
  name: string;
  size: number;
  encounters: EpgpProgressionEncounter[];
};

export type EpgpProgression = { instances: EpgpProgressionInstance[] };

/** `POST /api/epgp/imports` response: what an `SQX1:` export string changed on the ledger. */
export type EpgpImportResult = {
  recorder: string;
  sessions: { new: number; updated: number };
  encounters: { new: number; updated: number };
  loot: { new: number; updated: number; voided: number };
  awards: { new: number; updated: number; voided: number };
  unlinked_characters: string[];
  attendance: { event_id: string | null; marked: number };
  /** Session ids skipped because they overlapped another recorder's session for the same instance. */
  conflicts: string[];
};

/** `GET /api/epgp/game-import`: the `SQI1:` string an officer pastes into `/sq import`. */
export type EpgpGameImport = { payload: string; generated_at: string };

export type EpgpAdjustmentCreate = { member_id: number; kind: EpgpLedgerKind; amount: number; reason: string };

export type EpgpCharacterSource = "claim" | "officer" | "signup" | "import" | "battlenet";

/** A character linked (or not yet linked) to a member; same shape on `GET /api/epgp/characters` and
 * `GET/POST /api/me/characters`. */
export type EpgpCharacter = {
  id: string;
  name: string;
  surname: string | null;
  class: string | null;
  member_id: number | null;
  member_name: string | null;
  is_main: boolean;
  source: EpgpCharacterSource;
  last_seen_at: string | null;
};

export type EpgpCharacters = { characters: EpgpCharacter[] };

export type EpgpRosterStatus = "trial" | "raider" | null;

/** One row of `GET /api/epgp/roster`: every guild member, with their raid status for bid order and GP charges. */
export type EpgpRosterMember = {
  member_id: number;
  name: string;
  raid_status: EpgpRosterStatus;
  trial_started_at: string | null;
};

export type EpgpRoster = { members: EpgpRosterMember[] };

/** `GET /api/epgp/sync-tokens` row; the token itself is only ever sent once, on creation. */
export type EpgpSyncToken = { id: string; name: string; created_at: string; last_used_at: string | null };

export type EpgpSyncTokens = { tokens: EpgpSyncToken[] };

export type EpgpSyncTokenCreated = { id: string; name: string; token: string };

/** `GET /api/me/mcp-tokens` row; the token itself is only ever sent once, on creation. */
export type McpToken = { id: string; name: string; created_at: string; last_used_at: string | null };

export type McpTokens = { tokens: McpToken[] };

export type McpTokenCreated = { id: string; name: string; token: string };

/** `POST /api/epgp/device-authorizations` response: poll `.../token` with `device_code`. */
export type EpgpDeviceAuthorizationCreated = {
  device_code: string;
  user_code: string;
  verification_uri: string;
  verification_uri_complete: string;
  expires_in: number;
  interval: number;
};

export type DeviceAuthorizationPollStatus = "pending" | "slow_down" | "denied" | "expired" | "approved";

/** `POST /api/epgp/device-authorizations/token` response: always 200, never an oracle for a bad code. */
export type EpgpDeviceAuthorizationPollResult = {
  status: DeviceAuthorizationPollStatus;
  token: string | null;
  name: string | null;
};

export type DeviceAuthorizationStatus = "pending" | "approved" | "denied" | "expired";

/** `GET /api/epgp/device-authorizations/{user_code}` response (officer). */
export type EpgpDeviceAuthorizationStatus = {
  user_code: string;
  device_name: string;
  created_at: string;
  expires_at: string;
  status: DeviceAuthorizationStatus;
};
// ——— Guild app v2: the addon as the guild's all-round app (local://addon-contract-v2.md). ———

/** One linked character on a `GuildRosterMember` row. */
export type GuildRosterCharacter = {
  name: string;
  class: string | null;
  level: number | null;
  zone: string | null;
  last_seen_at: string | null;
  is_main: boolean;
};

/** One member row of `GET /api/guild/roster`. */
export type GuildRosterMember = {
  member_id: number;
  name: string;
  rank: string | null;
  raid_status: EpgpRosterStatus;
  main: string | null;
  characters: GuildRosterCharacter[];
};

/** A character seen in the guild roster snapshot with no linked member. */
export type GuildRosterUnlinked = {
  name: string;
  class: string | null;
  level: number | null;
  rank: string | null;
  last_seen_at: string | null;
};

/** `GET /api/guild/roster` (member). `taken_at` is null until the addon has synced a roster. */
export type GuildRoster = {
  taken_at: string | null;
  members: GuildRosterMember[];
  unlinked: GuildRosterUnlinked[];
};

/** One crafter on a `GET /api/guild/crafters` recipe result, or the `crafters` count on a profession summary. */
export type GuildCrafter = {
  character: string;
  member_id: number | null;
  member_name: string | null;
  profession: string;
  skill: number;
};

/** One recipe match of `GET /api/guild/crafters`. */
export type GuildCrafterResult = {
  recipe_id: number;
  recipe_name: string;
  item_id: number | null;
  /** The matching Battle.net recipe id, if Battle.net was reachable; links to `/recipes/detail/?id=`. */
  battlenet_recipe_id: number | null;
  crafters: GuildCrafter[];
};

/** One profession summary of `GET /api/guild/crafters`. */
export type GuildCrafterProfession = { profession: string; crafters: number };

/** `GET /api/guild/crafters?q=&profession=` (member). */
export type GuildCrafters = { results: GuildCrafterResult[]; professions: GuildCrafterProfession[] };

/** One profession on a `GET /api/guild/directory` character row. */
export type GuildDirectoryProfession = { name: string; skill: number; max_skill: number };

/** One tracked reputation on a `GET /api/guild/directory` character row. */
export type GuildDirectoryReputation = { faction_id: number; standing: number; value: number };

/** One craft cooldown on a `GET /api/guild/directory` character row; `ready_at` in the past means ready now. */
export type GuildDirectoryCooldown = { key: string; ready_at: string };

/** When each directory section was last updated for a character; `null` means never shared. */
export type GuildDirectoryFreshness = {
  prof: string | null;
  char: string | null;
  cd: string | null;
  market: string | null;
  stock: string | null;
};

/** One character row of `GET /api/guild/directory` (member). */
export type GuildDirectoryCharacter = {
  character: string;
  member_id: number | null;
  member_name: string | null;
  professions: GuildDirectoryProfession[];
  level: number | null;
  class: string | null;
  race: string | null;
  spec: string | null;
  item_level: number | null;
  attunements: string[];
  reputations: GuildDirectoryReputation[];
  cooldowns: GuildDirectoryCooldown[];
  freshness: GuildDirectoryFreshness;
};

/** `GET /api/guild/directory` (member). */
export type GuildDirectory = { characters: GuildDirectoryCharacter[] };

/** One `sell` row of `GET /api/guild/market` (member). */
export type GuildMarketSellRow = {
  character: string;
  member_name: string | null;
  item_id: number;
  item_name: string | null;
  price: number | null;
  qty: number;
  crafted: boolean;
};

/** One `buy` row of `GET /api/guild/market` (member). */
export type GuildMarketBuyRow = {
  character: string;
  member_name: string | null;
  item_id: number;
  item_name: string | null;
  price: number | null;
};

/** One `requests` row of `GET /api/guild/market` (member). */
export type GuildMarketRequestRow = {
  id: string;
  character: string;
  member_name: string | null;
  item_id: number;
  item_name: string | null;
  qty: number;
  price: number | null;
  note: string | null;
  at: string;
};

/** `GET /api/guild/market` (member): everyone's sell/buy listings and open material requests. */
export type GuildMarket = {
  sell: GuildMarketSellRow[];
  buy: GuildMarketBuyRow[];
  requests: GuildMarketRequestRow[];
};

/** One character's holdings on `GET /api/guild/stock?item_id=` (member). */
export type GuildStockRow = {
  character: string;
  member_name: string | null;
  bags: number;
  bank: number;
  bank_at: string | null;
};

/** `GET /api/guild/stock?item_id=` (member): who holds the item, in bags or bank. */
export type GuildStock = { item_id: number; item_name: string | null; rows: GuildStockRow[] };

/** One row of `GET /api/guild/officers` (public), sorted by rank then name. */
export type GuildOfficer = {
  character: string;
  name: string;
  rank: string;
  rank_index: number;
  class: CharClass | null;
  level: number;
  online: boolean;
  last_seen_at: string | null;
};

/** `GET /api/guild/officers` (public): current members on an officer rank. */
export type GuildOfficers = { officers: GuildOfficer[] };

// ——— Item catalog: GET /api/items[?q=&page=&quality=&slot=], GET /api/items/{id}. Battle.net-backed, so a 503
// means Battle.net itself is down/unconfigured; mirrors `sidequest_common.schemas.items` (once it exists there).

/** Battle.net's quality constant, as `ItemSchema.quality` and the `quality` query filter use it. */
export type ItemQuality = "POOR" | "COMMON" | "UNCOMMON" | "RARE" | "EPIC" | "LEGENDARY";

export const ITEM_QUALITIES: ItemQuality[] = ["POOR", "COMMON", "UNCOMMON", "RARE", "EPIC", "LEGENDARY"];

/** Lowercases a Battle.net quality constant to match the `q-*` color classes (`citadel.css`). */
export function qualityClass(quality: string): string {
  return quality.toLowerCase();
}

/** The inventory-type constants `GET /api/items` accepts as `slot`, with plain-word labels for the search form's
 * slot picker. Covers the slots gear actually fills; omits the rarer ones (ammo, tabard, bag) nobody searches for. */
export const ITEM_SLOTS: { key: string; label: string }[] = [
  { key: "HEAD", label: "Head" },
  { key: "NECK", label: "Neck" },
  { key: "SHOULDER", label: "Shoulder" },
  { key: "CHEST", label: "Chest" },
  { key: "ROBE", label: "Chest (robe)" },
  { key: "WAIST", label: "Waist" },
  { key: "LEGS", label: "Legs" },
  { key: "FEET", label: "Feet" },
  { key: "WRIST", label: "Wrist" },
  { key: "HAND", label: "Hands" },
  { key: "FINGER", label: "Ring" },
  { key: "TRINKET", label: "Trinket" },
  { key: "CLOAK", label: "Cloak" },
  { key: "HOLDABLE", label: "Off-hand" },
  { key: "SHIELD", label: "Shield" },
  { key: "WEAPON", label: "One-hand weapon" },
  { key: "WEAPONMAINHAND", label: "Main-hand weapon" },
  { key: "WEAPONOFFHAND", label: "Off-hand weapon" },
  { key: "TWOHWEAPON", label: "Two-hand weapon" },
  { key: "RANGED", label: "Ranged" },
  { key: "THROWN", label: "Thrown" },
  { key: "RELIC", label: "Relic" },
];

/** One `GET /api/items` search result row. */
export type ItemSummary = {
  item_id: number;
  name: string;
  quality: ItemQuality;
  quality_name: string;
  inventory_type: string;
  inventory_type_name: string;
  item_level: number;
  required_level: number;
};

/** `GET /api/items?q=&page=&quality=&slot=` (public): `q` min 3 chars. 50 results per page, 20 pages max. */
export type ItemSearch = { page: number; page_count: number; results: ItemSummary[] };

/** What SQL charges for an item before an officer's choices; `null` when the loot rules don't price its slot. */
export type ItemLootPrice = { main_spec: number; off_spec: number; chase: number };

/** `GET /api/items/{item_id}` (public): the full item sheet, tooltip lines in game order. 404 unknown item. */
export type Item = ItemSummary & {
  item_class: string;
  item_subclass: string;
  sell_price: number;
  is_equippable: boolean;
  icon_url: string | null;
  tooltip: string[];
  loot_price: ItemLootPrice | null;
};

// ——— Professions, recipes, and class/spec art: GET /api/professions[/{id}], GET /api/recipes/{id},
// GET /api/game/classes. Battle.net-backed reference data; mirrors `sidequest_common.schemas.recipes`. A 503
// means Battle.net itself is down or unconfigured.

/** One `GET /api/professions` row. */
export type Profession = {
  id: number;
  name: string;
  type: "PRIMARY" | "SECONDARY";
  icon_url: string | null;
  skill_tier_id: number;
};

/** A recipe reference in a skill tier category: just enough to list and link it. */
export type RecipeRef = { id: number; name: string };

/** A group of recipes in a profession's skill tier, such as Weapon Stones. */
export type RecipeCategory = { name: string; recipes: RecipeRef[] };

/** `GET /api/professions/{id}` (public): one profession's skill tier, its categories and recipes. 404 unknown. */
export type ProfessionSkillTier = { profession_id: number; profession_name: string; categories: RecipeCategory[] };

/** The item a recipe makes. */
export type RecipeCraftedItem = { item_id: number; name: string; quality: string | null };

/** One reagent a recipe uses, and how many. */
export type RecipeReagent = { item_id: number; name: string; quantity: number; quality: string | null };

/** A guild character that knows a recipe, matched from the addon's profession data by profession and name. */
export type RecipeCrafter = { character: string; member_id: number | null; member_name: string | null; skill: number };

/** `GET /api/recipes/{id}` (public): a single recipe, with its reagents and the guild characters who know it. */
export type RecipeDetailInfo = {
  recipe_id: number;
  name: string;
  description: string | null;
  rank: number | null;
  profession: string | null;
  icon_url: string | null;
  crafted_item: RecipeCraftedItem | null;
  crafted_quantity: string | null;
  reagents: RecipeReagent[];
  crafters: RecipeCrafter[];
};

/** One specialization on a `GameClass`, for the site's small class/spec icons. */
export type GameSpec = { id: number; name: string; icon_url: string | null };

/** `GET /api/game/classes` (public): one playable class, its specs and small art. */
export type GameClass = { class: CharClass; name: string; icon_url: string | null; specs: GameSpec[] };

// ——— Tameable beasts: GET /api/beasts[?q=&family_id=&limit=], GET /api/beasts/{id}, GET /api/beasts/families.
// Read-only Battle.net game data for the Tameable beasts page; mirrors `sidequest_common.schemas.beasts`.

/** One tameable beast, from `GET /api/beasts[?...]` or `GET /api/beasts/{id}`. */
export type Beast = {
  id: number;
  name: string;
  family_id: number | null;
  family: string | null;
  image_url: string | null;
  display_id: number | null;
};

/** One beast family and how many tameable beasts belong to it, from `GET /api/beasts/families`. */
export type BeastFamily = { id: number; name: string; count: number };

// ——— Characters: GET /api/characters/[?q=], GET /api/characters/{slug}, GET /api/characters/boards. A
// Battle.net-backed roster + public character sheet; mirrors `sidequest_common.schemas.characters` (once it
// exists there). A 503 means Battle.net itself is down and the character was never stored; a 404 means Battle.net
// has never heard of that name and surname.

/** One `GET /api/characters/[?q=]` row, and the roster/summary half of `CharacterPage`. */
export type CharacterSummary = {
  slug: string;
  name: string;
  surname: string;
  level: number;
  class: CharClass | null;
  race: string | null;
  faction: string | null;
  guild_name: string | null;
  guild_slug: string | null;
  in_roster: boolean;
  guild_rank: number | null;
  rank_name: string | null;
  item_level: number | null;
  spec: string | null;
  achievement_points: number | null;
  honorable_kills: number | null;
  pvp_rank: number | null;
  last_login_at: string | null;
  profile_found: boolean;
  fetched_at: string | null;
};

/** One piece of gear on a `CharacterSheet`; `quality` colors it with the same `q-*` classes as `ItemQuality`. */
export type CharacterGearSlot = {
  slot: string;
  slot_name: string;
  item_id: number;
  name: string;
  quality: ItemQuality;
  item_level: number | null;
  enchantments: string[];
};

export type CharacterStat = { label: string; value: string };
export type CharacterTalent = { name: string; points: number };
export type CharacterProfession = { name: string; skill: number; max_skill: number; recipes: number };
export type CharacterReputation = { faction: string; standing: string; value: number; max: number };
export type CharacterAchievement = { id: number | null; name: string; completed_at: string };
/** One tamed pet on a hunter's `CharacterSheet`; empty for non-hunters. */
export type CharacterHunterPet = {
  name: string;
  level: number;
  creature: string;
  creature_id: number;
  active: boolean;
};

/** The Battle.net-fetched half of `CharacterPage`; `null` when `profile_found` is false. */
export type CharacterSheet = {
  gear: CharacterGearSlot[];
  stats: CharacterStat[];
  talents: CharacterTalent[];
  professions: CharacterProfession[];
  reputations: CharacterReputation[];
  recent_achievements: CharacterAchievement[];
  hunter_pets: CharacterHunterPet[];
  mounts: number;
  pets: number;
  toys: number;
  quests_completed: number | null;
};

/** `GET /api/characters/{slug}` (public): the roster summary plus the full sheet, or `sheet: null` when
 * Battle.net hasn't published this character's profile yet. */
export type CharacterPage = CharacterSummary & { sheet: CharacterSheet | null };

/** Member-specific, unlike the public CharacterPage. */
export type CharacterRun = {
  kind: "guild" | "pug" | "raid" | "event" | "pvp";
  started_at: string;
  title: string;
  event_id: string | null;
  match_id: string | null;
  standby: boolean;
  pulls: { id: string; started_at: string; encounter: string; success: boolean }[];
};

/** How a character did in one pull. Damage and healing include their summons'. */
export type TrendPull = {
  id: string;
  started_at: string;
  success: boolean;
  boss_hp_pct_end: number | null;
  fight_ms: number;
  damage: number;
  healing: number;
  alive_ms: number;
  /** The same for everyone in the pull, on average. */
  raid_alive_ms: number;
};
export type TrendNight = { pug: boolean; pulls: TrendPull[] };
/** `GET /api/characters/{slug}/trends` (members): the boss pulled last first, its nights and pulls oldest first. */
export type BossTrend = { name: string; zone: string; nights: TrendNight[] };

/** `GET /api/characters/{slug}/model` (public): what Wowhead's model viewer needs to draw the character. `model_id`
 * is the race and body; `items` pairs the viewer's slot with each worn item's display id. */
export type CharacterModel = {
  model_id: number;
  customizations: { option_id: number; choice_id: number }[];
  items: { slot: number; display_id: number }[];
};

/** One name on a `HeroBoards` top-10 list. */
export type HeroBoardEntry = { slug: string; name: string; surname: string; class: CharClass | null; value: number };

/** `GET /api/characters/boards` (public): the guild's top 10 roster characters by item level, honorable kills,
 * PvP rank, achievement points, and collections (mounts/pets/toys). Any list may be empty. */
export type HeroBoards = {
  item_level: HeroBoardEntry[];
  honorable_kills: HeroBoardEntry[];
  pvp_rank: HeroBoardEntry[];
  achievement_points: HeroBoardEntry[];
  mounts: HeroBoardEntry[];
  pets: HeroBoardEntry[];
  toys: HeroBoardEntry[];
};

/** One row of `GET /api/characters/milestones` (public): a roster character that reached level 40 or 60. */
export type CharacterMilestone = {
  id: string;
  slug: string;
  name: string;
  surname: string;
  class: CharClass | null;
  level: 40 | 60;
  reached_at: string;
  posted_at: string | null;
};

/** A roster character's rank for display: the addon-reported rank name when known, else "Guild Master" for rank 0
 * or "Rank N". Empty string for a character not currently in the roster (`guild_rank` is `null` then). */
export function rankLabel(guildRank: number | null, rankName: string | null): string {
  if (guildRank === null) {
    return "";
  }
  if (rankName) {
    return rankName;
  }
  return guildRank === 0 ? "Guild Master" : `Rank ${guildRank}`;
}

/** Plain-language relative time ("just now", "5 minutes ago", "3 days ago", "2 months ago"), for a character's
 * last login and similar timestamps the site shows informally rather than as an exact date. */
export function relativeTime(iso: string): string {
  const ms = Date.now() - new Date(iso).getTime();
  const minute = 60_000;
  const hour = 3_600_000;
  const day = 86_400_000;
  if (ms < minute) {
    return "just now";
  }
  if (ms < hour) {
    const n = Math.max(1, Math.round(ms / minute));
    return `${n} minute${n === 1 ? "" : "s"} ago`;
  }
  if (ms < day) {
    const n = Math.round(ms / hour);
    return `${n} hour${n === 1 ? "" : "s"} ago`;
  }
  const days = Math.round(ms / day);
  if (days < 30) {
    return `${days} day${days === 1 ? "" : "s"} ago`;
  }
  if (days < 365) {
    const months = Math.round(days / 30);
    return `${months} month${months === 1 ? "" : "s"} ago`;
  }
  const years = Math.round(days / 365);
  return `${years} year${years === 1 ? "" : "s"} ago`;
}

// ——— Quests: GET /api/quests/areas[/{id}], GET /api/quests/search, GET /api/quests/{id}. Public, Battle.net-backed
// reference data; mirrors `sidequest_common.schemas.reference`. A 503 means Battle.net itself is down/unconfigured;
// a 404 means Battle.net has no such zone or quest.
export type QuestAreaSummary = { id: number; name: string };

export type QuestSummary = { id: number; title: string };

/** `GET /api/quests/areas/{id}` (public): a quest zone and the quests that take place there. 404 unknown zone. */
export type QuestArea = { id: number; name: string; quests: QuestSummary[] };

/** One match from `GET /api/quests/search`, best matches first. */
export type QuestSearchResult = { id: number; title: string; area: string | null };

export type QuestRewardItem = { item_id: number; name: string };

export type QuestReputationReward = { faction: string; value: number };

/** What completing a quest gives; `money` is copper. */
export type QuestRewards = {
  experience: number | null;
  money: number | null;
  items: QuestRewardItem[];
  reputations: QuestReputationReward[];
};

/** A quest's id and title, as referenced from another quest's chain, exclusions or follow-ups. */
export type QuestRef = { id: number; title: string };

/** A quest required to start another. Items sharing a non-`null` `group` are alternatives: completing any one of
 * them satisfies that group. Items with `group` `null` must each be completed. */
export type QuestRequirementRef = QuestRef & { group: number | null };

/** `GET /api/quests/{id}` (public): a single quest. Description placeholders like `{class}` appear as Battle.net
 * sends them. 404 unknown quest. */
export type Quest = {
  id: number;
  title: string;
  description: string | null;
  area: string | null;
  category: string | null;
  type: string | null;
  min_level: number | null;
  max_level: number | null;
  is_repeatable: boolean;
  is_daily: boolean;
  is_weekly: boolean;
  rewards: QuestRewards;
  requires: QuestRequirementRef[];
  excludes: QuestRef[];
  chain: QuestRef[];
  leads_to: QuestRef[];
};

// ——— Achievements: GET /api/achievements/categories[/{id}], GET /api/achievements/{id}. Public, Battle.net-backed
// reference data; mirrors `sidequest_common.schemas.reference`.

export type AchievementCategorySummary = { id: number; name: string };

/** One root category of `GET /api/achievements/categories` (public), with its subcategories. */
export type AchievementCategoryTree = { id: number; name: string; children: AchievementCategorySummary[] };

export type AchievementSummary = { id: number; name: string; points: number; icon_url: string | null };

/** `GET /api/achievements/categories/{id}` (public): a category and the achievements in it. 404 unknown category. */
export type AchievementCategory = { id: number; name: string; achievements: AchievementSummary[] };

/** One condition (or branch of conditions) that completes an achievement. */
export type AchievementCriterion = { description: string | null; amount: number; children: AchievementCriterion[] };

/** `GET /api/achievements/{id}` (public): a single achievement. 404 unknown achievement. */
export type Achievement = {
  id: number;
  name: string;
  description: string;
  points: number;
  icon_url: string | null;
  category: string | null;
  reward_description: string | null;
  criteria: AchievementCriterion;
};

// ——— Item wishlist: GET/PUT/DELETE /api/me/wishlist[/{item_id}], GET /api/items/{item_id}/wishers (officer). A
// wish never changes the loot rules or the SQL addon; it only lets officers see who wants an item next.

/** One row of `GET/PUT /api/me/wishlist[/{item_id}]`, newest first: the signed-in member's own wishlist. */
export type ItemWish = {
  item_id: number;
  name: string;
  quality: ItemQuality;
  inventory_type_name: string;
  note: string | null;
  added_at: string;
};

/** `PUT /api/me/wishlist/{item_id}` body: adds the item, or changes the note if it's already on the list. */
export type ItemWishUpdate = { note?: string | null };

/** One row of `GET /api/items/{item_id}/wishers` (officer only), highest priority first. `ep`/`gp` are after
 * decay; `pr` is `ep / gp`. */
export type ItemWisher = {
  member_id: number;
  member_name: string;
  note: string | null;
  added_at: string;
  ep: number;
  gp: number;
  pr: number;
  trial: boolean;
};

// ——— Auction house prices: GET /api/auctions/prices/{item_id}[?ids=] (public), GET/POST/DELETE
// /api/me/auction-watches (member). Mirrors sidequest_common.schemas.auctions. Money is copper; format it with
// copperToGold, parse user input with parseGoldInput.

export const MAX_AUCTION_WATCHES = 25;
export const MAX_PRICE_IDS = 200;
export const AUCTION_TREND_DAYS = 14;

/** One house's current price for an item, on `ItemAuctionPrice.houses`. */
export type AuctionHousePrice = {
  house_id: number;
  house_name: string;
  unit_price: number;
  quantity: number;
  listings: number;
  updated_at: string;
};

/** One day's lowest price on `ItemAuctionPrice.trend`, oldest first, last `AUCTION_TREND_DAYS` days. */
export type AuctionTrendPoint = { day: string; unit_price: number };

/** `GET /api/auctions/prices/{item_id}` (public): the lowest price across the guild's faction houses, every
 * house's own price, and the recent trend. `unit_price` is null when nobody lists it (still a 200). */
export type ItemAuctionPrice = {
  item_id: number;
  unit_price: number | null;
  quantity_total: number;
  houses: AuctionHousePrice[];
  trend: AuctionTrendPoint[];
  updated_at: string | null;
};

/** One entry of `GET /api/auctions/prices?ids=`, in request order. */
export type ItemPriceSummary = {
  item_id: number;
  unit_price: number | null;
  quantity_total: number;
  updated_at: string | null;
};

export type AuctionPriceMap = { prices: ItemPriceSummary[] };

/** One row of `GET /api/me/auction-watches`: a "tell me when it drops below" alert on an item. */
export type AuctionWatch = {
  id: string;
  item_id: number;
  item_name: string | null;
  icon_url: string | null;
  max_unit_price: number;
  current_unit_price: number | null;
  created_at: string;
  last_alerted_at: string | null;
};

/** `POST /api/me/auction-watches` body: upserts by `item_id`. */
export type AuctionWatchCreate = { item_id: number; max_unit_price: number };

/** `GET /api/auctions/prices?ids=1,2,3` for up to `MAX_PRICE_IDS` item ids at once, deduped; returns an empty map
 * without a request for an empty list. Used by the wishlist, recipe crafting cost and guild market panels. */
export async function fetchAuctionPrices(
  itemIds: number[],
  init?: RequestInit,
): Promise<Map<number, ItemPriceSummary>> {
  const ids = [...new Set(itemIds)].slice(0, MAX_PRICE_IDS);
  if (ids.length === 0) {
    return new Map();
  }
  const { prices } = await apiFetch<AuctionPriceMap>(`/api/auctions/prices?ids=${ids.join(",")}`, init);
  return new Map(prices.map((price) => [price.item_id, price]));
}

/** Parses a "1g 20s 5c" style price (any subset, with or without spaces, e.g. "1g20s" or "500c") into copper, the
 * reverse of `copperToGold`. Returns null for empty, malformed, zero or out-of-range (silver/bronze over 99) input. */
export function parseGoldInput(input: string): number | null {
  const trimmed = input.trim().toLowerCase();
  if (!trimmed) {
    return null;
  }
  const match = /^(?:(\d+)\s*g)?\s*(?:(\d+)\s*s)?\s*(?:(\d+)\s*c)?$/.exec(trimmed);
  if (!match || (!match[1] && !match[2] && !match[3])) {
    return null;
  }
  const gold = Number(match[1] ?? 0);
  const silver = Number(match[2] ?? 0);
  const bronze = Number(match[3] ?? 0);
  if (silver > 99 || bronze > 99) {
    return null;
  }
  const copper = gold * 10000 + silver * 100 + bronze;
  return copper > 0 ? copper : null;
}

// ——— Guild market report: GET /api/market/report?kind=daily|weekly (member). Mirrors
// sidequest_common.schemas.market (local://market-contract.md): what to gather and what to craft for gold on the
// guild's one tracked auction house. Money is copper; format it with copperToGold.

export type MarketReportKind = "daily" | "weekly";

/** An item named in the report. */
export type MarketItemRef = { item_id: number; name: string; quality: string | null };

/** One day of an item's price, for a small chart, oldest first. */
export type MarketPoint = { day: string; price: number };

/** A zone where a gathering pick can be gathered. */
export type MarketZone = { name: string; min_level: number; max_level: number };

/** A material worth gathering: what it sells for, how fast it sells, and where to get it. */
export type MarketGatherPick = {
  item: MarketItemRef;
  price: number;
  stack_size: number;
  stack_price: number;
  sold_per_day: number;
  change_pct: number | null;
  skill: number;
  min_level: number;
  max_level: number;
  zones: MarketZone[];
  trend: MarketPoint[];
};

/** The best materials for one gathering profession, best first. */
export type MarketGatherSection = { profession: string; picks: MarketGatherPick[] };

/** One reagent of a craft, with its cost. */
export type MarketReagentLine = {
  item: MarketItemRef;
  quantity: number;
  unit_price: number;
  from_vendor: boolean;
};

/** A craft worth making: what it sells for, what its materials cost, and how fast it sells. */
export type MarketCraftPick = {
  recipe_id: number;
  recipe_name: string;
  item: MarketItemRef;
  makes: number;
  price: number;
  mats_cost: number;
  profit: number;
  margin_pct: number;
  sold_per_day: number;
  cooldown_hours: number | null;
  change_pct: number | null;
  reagents: MarketReagentLine[];
  trend: MarketPoint[];
};

/** The best crafts for one crafting profession, best first. */
export type MarketCraftSection = { profession: string; picks: MarketCraftPick[] };

/** A material or craft whose price moved a lot, on the risers/fallers strip. */
export type MarketMover = { item: MarketItemRef; price: number; change_pct: number; profession: string };

/** Hours a market feed can age before the site calls it stale; mirrors `MARKET_STALE_HOURS` in sidequest_common. */
export const MARKET_STALE_HOURS = 36;

/** `GET /api/market/report?kind=daily|weekly` (member). 404 before the first feed; 403 signed in but not a member. */
export type MarketReport = {
  kind: MarketReportKind;
  house_id: number;
  house_name: string;
  data_at: string;
  stale: boolean;
  period_start: string;
  period_end: string;
  gathering: MarketGatherSection[];
  crafting: MarketCraftSection[];
  risers: MarketMover[];
  fallers: MarketMover[];
};

// ——— Talent calculator: GET /api/talents/{class}, GET/POST/DELETE /api/me/talent-builds[/{id}], GET
// /api/talent-builds?class=, PUT /api/talent-builds/{id}/pin (officer). A build's `code` holds one digit per
// talent node (its spent rank), node order sorted by (row, col) within each tree, the three trees joined by `-`.

export const MAX_TALENT_POINTS = 51;
export const FIRST_TALENT_LEVEL = 10;

export type TalentRank = { spell_id: number; description: string };

/** One node in a talent tree, positioned on its (row, col) grid. `requires` is a prerequisite node id, or null. */
export type TalentNode = {
  id: number;
  row: number;
  col: number;
  max_rank: number;
  talent_id: number;
  name: string;
  icon_url: string | null;
  ranks: TalentRank[];
  requires: number | null;
};

export type TalentTree = { spec_id: number; name: string; icon_url: string | null; nodes: TalentNode[] };

/** `GET /api/talents/{class}`: a class's three specialization trees, in spec order. */
export type ClassTalents = { class: CharClass; trees: TalentTree[]; max_points: number; first_level: number };

/** Body for `POST /api/me/talent-builds`. */
export type TalentBuildCreate = { class: CharClass; name: string; code: string; note?: string | null };

/** One saved talent build, from `GET /api/me/talent-builds` or `GET /api/talent-builds?class=`. */
export type TalentBuild = {
  id: string;
  class: CharClass;
  name: string;
  code: string;
  note: string | null;
  pinned: boolean;
  member_id: number;
  member_name: string;
  created_at: string;
};

export type GuildNewsKind = "boss_kill" | "first_kill" | "loot" | "level" | "joined" | "announcement" | "badge";

/** One row of `GET /api/guild/news`, newest first; mirrors the import string's `news` shape. */
export type GuildNewsItem = {
  id: string;
  at: string;
  kind: GuildNewsKind;
  text: string;
  character: string | null;
  item_id: number | null;
  quality: number | null;
};

export type GuildNews = { items: GuildNewsItem[] };

export type GuildBankKind = "deposit" | "withdraw" | "move" | "repair" | "buy_tab" | "deposit_money" | "withdraw_money";

/** One row of `GET /api/guild/bank`, newest first. */
export type GuildBankRow = {
  id: string;
  at: string;
  character: string;
  member_name: string | null;
  kind: GuildBankKind;
  item_id: number | null;
  item_name: string | null;
  count: number | null;
  money: number;
  tab: number | null;
};

export type GuildBank = { rows: GuildBankRow[]; totals: { deposits_30d: number; withdrawals_30d: number } };

/** One item a player has put into or taken out of the guild bank. */
export type GuildBankContributorItem = { item_id: number; item_name: string | null; given: number; taken: number };

/** One player in `GET /api/guild/bank/contributors`: a member's characters together, or one unclaimed character. */
export type GuildBankContributor = {
  member_name: string | null;
  characters: string[];
  gold_in: number;
  gold_out: number;
  repairs: number;
  items_in: number;
  items_out: number;
  item_value: number;
  last_at: string;
  items: GuildBankContributorItem[];
};

/** `GET /api/guild/bank/contributors` (member): biggest giver first. */
export type GuildBankContributors = { since: string | null; rows: GuildBankContributor[] };

/** One row of `GET /api/guild/announcements`, newest first (last 20). */
export type GuildAnnouncement = {
  id: string;
  text: string;
  author: string;
  at: string;
  source: "game" | "site";
  posted_at: string | null;
};

export type GuildAnnouncements = { items: GuildAnnouncement[] };

export type GuildAnnouncementCreate = { text: string; discord: boolean };

export type EpgpRecruitStatus = "applicant" | "trial" | "accepted" | "declined";

/** An officer's talked/gear_check/first_raid/vouched checklist on a recruit. */
export type EpgpRecruitChecklist = { talked: boolean; gear_check: boolean; first_raid: boolean; vouched: boolean };

export type EpgpRecruitVoteValue = "yes" | "no" | "wait";

export type EpgpRecruitVote = { officer: string; vote: EpgpRecruitVoteValue; at: string };

/** One row of `GET /api/epgp/recruits` (officer-only). */
export type EpgpRecruit = {
  id: string;
  character: string;
  class: string | null;
  status: EpgpRecruitStatus;
  note: string | null;
  member_id: number | null;
  checklist: EpgpRecruitChecklist;
  votes: EpgpRecruitVote[];
  at: string;
  slug: string | null;
  battlenet: CharacterSummary | null;
};

export type EpgpRecruits = { recruits: EpgpRecruit[] };

export type EpgpRecruitUpdate = {
  status?: EpgpRecruitStatus;
  note?: string;
  checklist?: EpgpRecruitChecklist;
  slug?: string | null;
};

export type EpgpRecruitVoteCreate = { vote: EpgpRecruitVoteValue };

/** One row of `GET /api/epgp/member-notes?member_id=` (officer-only). */
export type EpgpMemberNote = {
  id: string;
  character: string;
  note: string;
  officer: string;
  at: string;
  voided: boolean;
};

export type EpgpMemberNotes = { notes: EpgpMemberNote[] };

// ——— PvP: GET /api/pvp/matches[?page=], GET /api/pvp/matches/{id}, GET /api/pvp/boards. Members only. Mirrors
// `sidequest_common.schemas.pvp`; built from the addon's recorded battleground scoreboards.

export type BattlegroundFaction = "alliance" | "horde";
export type BattlegroundWinner = "alliance" | "horde" | "draw";

/** One scoreboard row on a match's full detail. `guild_member` is true for a SideQuest character; `character_slug`
 * links to its character page when known. */
export type PvpPlayerRow = {
  name: string;
  faction: BattlegroundFaction;
  race: string | null;
  class: CharClass | null;
  killing_blows: number;
  honorable_kills: number;
  deaths: number;
  honor_gained: number;
  damage_done: number;
  healing_done: number;
  guild_member: boolean;
  character_slug: string | null;
};

/** One battleground in the match history. `won` is null when the winner is unknown or a draw. */
export type PvpMatchSummary = {
  id: string;
  map: string;
  ended_at: string;
  duration: number;
  winner: BattlegroundWinner | null;
  guild_faction: BattlegroundFaction;
  won: boolean | null;
  guild_players: string[];
  recorded_by: string;
};

/** `GET /api/pvp/matches/{id}` (member). 404 unknown match. Players are sorted highest honorable kills first. */
export type PvpMatchDetail = PvpMatchSummary & { players: PvpPlayerRow[] };

/** `GET /api/pvp/matches?page=` (member): newest first, 25 matches a page. */
export type PvpMatchPage = { page: number; page_count: number; matches: PvpMatchSummary[] };

/** One name on a `PvpBoards` top-10 list. */
export type PvpBoardEntry = { name: string; class: CharClass | null; character_slug: string | null; value: number };

/** `GET /api/pvp/boards` (member): totals over every recorded battleground for SideQuest characters, ten to a
 * board. Any list may be empty. */
export type PvpBoards = {
  matches: number;
  /** Recorder-side results. Draws and unknown results count only in matches. */
  guild_wins: number;
  guild_losses: number;
  wins: PvpBoardEntry[];
  honorable_kills: PvpBoardEntry[];
  killing_blows: PvpBoardEntry[];
  honor_gained: PvpBoardEntry[];
  damage_done: PvpBoardEntry[];
  healing_done: PvpBoardEntry[];
};

// ——— Pull reviews: GET /api/pulls[?limit=&before=], GET /api/pulls/{id}, POST /api/pulls. Mirrors the shared
// contract (local://pull-review-contract.md): the Companion app uploads a PullSummary the moment a boss pull ends,
// the bot adds AI coaching notes, and /pulls/ and /pulls/pull/ show the result. `summary` is the raw log-derived
// data; `review` is the AI's, added later.

export type PullUnitKind = "player" | "pet" | "boss" | "npc";

/** One combatant in a pull, indexed by position in `PullSummary.units`; every other array refers to units by that
 * index, never by GUID. */
export type PullUnit = {
  guid: string;
  name: string;
  kind: PullUnitKind;
  /** Set on players only; the 4-digit COMBATANT_INFO spec id (see pull-review-helpers.ts's `SPEC_CLASS`). */
  spec_id?: number;
  /** Set on players only. */
  ilvl?: number;
  /** Pull-time COMBATANT_INFO. A missing snapshot is not an empty build. */
  talents?: [node: number, entry: number, rank: number][] | null;
  gear?: [slot: number, item: number, enchant: number][] | null;
  /** Spell ids of the buffs up as the fight started, since Companion 0.18. */
  buffs?: number[] | null;
  max_hp: number;
  /** Set on pets: the index of the owning player/group member. */
  owner?: number;
  /** Set on bosses and npcs. */
  npc_id?: number;
};

/** One unit's position/HP samples, `[t, posX, posY, hp_pct]` or, since Companion 0.10, `[t, posX, posY, hp_pct,
 * uiMapID]` (the combat log's map/floor id for that sample), at most one per `step_ms`; the page interpolates
 * between them. */
export type PullTrack = [number, number, number, number, number?];

export type PullTracks = { step_ms: number; units: Record<string, PullTrack[]> };

export type PullRecapKind = "damage" | "heal";

export type PullDeathRecapRow = {
  t: number;
  kind: PullRecapKind;
  source: number;
  spell_id: number;
  spell: string;
  amount: number;
  hp_pct: number;
};

export type PullKillingBlow = { source: number; spell_id: number; spell: string; amount: number; overkill: number };

export type PullDeath = {
  unit: number;
  t: number;
  x: number;
  y: number;
  killing_blow: PullKillingBlow;
  /** Up to the last 10 s before death, max 15 rows. */
  recap: PullDeathRecapRow[];
};

/** Individual incoming damage, not a per-ability total. Source may be absent for environmental hits. */
export type PullHit = {
  t: number;
  unit: number;
  source: number | null;
  spell_id: number;
  spell: string;
  amount: number;
};

/** One (unit, ability) row of damage a group member took from outside the group over the whole pull. */
export type PullDamageTaken = {
  unit: number;
  spell_id: number;
  spell: string;
  source_npc_id: number;
  hits: number;
  amount: number;
};

export type PullDebuff = { unit: number; spell_id: number; spell: string; count: number; uptime_ms: number };
export type PullDebuffWindow = { unit: number; spell_id: number; spell: string; t: number; end: number | null };

export type PullEnemyCastEvent = "start" | "success";

export type PullEnemyCast = {
  t: number;
  source: number;
  event: PullEnemyCastEvent;
  spell_id: number;
  spell: string;
  target: number | null;
};

export type PullInterrupt = {
  t: number;
  source: number;
  target: number;
  spell_id: number;
  spell: string;
  extra_spell_id: number;
  extra_spell: string;
};

export type PullDispel = PullInterrupt;

/** Measured tank mitigation on landed hits, and incoming melee hits as a pressure count — never a threat score.
 * Omitted/`null` on older uploads before the companion started recording it. */
export type PullMitigation = { blocked: number; resisted: number; absorbed: number; melee_hits: number };

export type PullTotal = {
  unit: number;
  damage_done: number;
  healing_done: number;
  overhealing: number;
  damage_taken: number;
  mitigation?: PullMitigation | null;
};

/** `[t, hp_pct]` for the primary boss, at most one sample a second. */
export type PullBossHpPoint = [number, number];

/** PullSummary v1, the Companion's upload body and the payload a review embeds. */
export type PullSummary = {
  v: 1;
  source: { companion_version: string; log_file: string; build: string; logger: { guid: string; name: string } };
  encounter: {
    id: number;
    name: string;
    difficulty: number;
    group_size: number;
    instance_id: number;
    zone: string;
    success: boolean;
    fight_ms: number;
  };
  started_at: string;
  ended_at: string;
  boss_hp_pct_end: number | null;
  /** Marks a pull uploaded outside a guild raid (a pick-up group); set by Companion at upload time, carried
   * through for display and for scoping percentiles/leaderboards. Missing on older uploads (not a PUG). */
  pug?: boolean;
  units: PullUnit[];
  tracks: PullTracks;
  deaths: PullDeath[];
  /** Older uploads only have timed damage in death recaps. Long fights keep the hardest hits. */
  damage_hits?: { total: number; hits: PullHit[] } | null;
  damage_taken: PullDamageTaken[];
  debuffs: PullDebuff[];
  /** Older uploads only have totals. A null end means the aura was still up at encounter close. */
  debuff_windows?: PullDebuffWindow[] | null;
  enemy_casts: PullEnemyCast[];
  player_casts?: { t: number; unit: number; spell_id: number; spell: string }[] | null;
  player_casts_truncated?: boolean;
  interrupts: PullInterrupt[];
  dispels: PullDispel[];
  totals: PullTotal[];
  boss_hp: PullBossHpPoint[];
  events_parsed: number;
};

export type ReviewStatus = "pending" | "done" | "failed" | "skipped";

export type ReviewNotes = { raid: string[]; tank: string[]; healer: string[]; dps: string[] };

export type ReviewPlayerNote = { name: string; note: string };

/** One tier's kill-time target, from the raid guide or derived from the boss's health; mirrors
 * `sidequest_common.schemas.pulls.KillTargets`. */
export type KillTargets = {
  source: "guide" | "derived";
  seconds: TierValues;
  raid_dps: TierValues;
};

/** `PullAnalysis.players[]`: one player's output against the kill-time tiers; mirrors
 * `sidequest_common.schemas.pulls.PlayerThroughput`. Tanks have no `need`/`verdict`. */
export type PlayerThroughput = {
  unit: number;
  name: string;
  role: Role;
  active_s: number;
  dps: number;
  hps: number;
  need: TierValues | null;
  verdict: "optimal" | "stretch" | "reasonable" | "short" | null;
};

/** `PullAnalysis.callouts[]`: one plain-English line about one player, ready to post in raid chat; mirrors
 * `sidequest_common.schemas.pulls.Callout`. */
export type Callout = {
  kind: "avoidable" | "death" | "low_dps" | "low_hps";
  unit: number;
  name: string;
  text: string;
};

/** `Review.analysis`: the bot's deterministic DPS/HPS and avoidable-damage numbers for a pull, computed even when
 * the AI coach is off; mirrors `sidequest_common.schemas.pulls.PullAnalysis` (shared contract,
 * local://pull-analysis-contract.md). `null` when the boss's max HP couldn't be read from the log. */
export type PullAnalysis = {
  boss_max_hp: number | null;
  targets: KillTargets | null;
  tanks: number[];
  healers: number[];
  dps: number[];
  players: PlayerThroughput[];
  callouts: Callout[];
};

/** The bot's AI coaching notes for a pull, once `review_status` is `"done"`. */
export type Review = {
  status: "done" | "failed" | "skipped";
  headline: string;
  notes: ReviewNotes;
  players: ReviewPlayerNote[];
  /** Up to 3 concrete changes for the next attempt. */
  next_pull: string[];
  model: string;
  analysis: PullAnalysis | null;
};

/** `GET /api/pulls/{id}` (public, unguessable id): one pull's full detail. */
export type PullDetail = {
  id: string;
  url: string;
  zone: string;
  encounter_name: string;
  success: boolean;
  boss_hp_pct_end: number | null;
  fight_ms: number;
  started_at: string;
  /** 1-based count of pulls of the same encounter in the same night, up to this one. */
  attempt: number;
  night_id: string;
  uploaded_by: string;
  prev_id: string | null;
  next_id: string | null;
  softres_sheet_id: string | null;
  /** Mirrors `summary.pug`, flattened like the rest of these fields. */
  pug: boolean;
  character_slugs?: Record<string, string>;
  summary: PullSummary;
  review: Review | null;
  review_status: ReviewStatus;
};

/** One row of `GET /api/pulls/{id}/night` (public): a pull of the same raid night with its totals, oldest first. */
/** One player of `GET /api/pulls/{id}/warcraftlogs`, against everyone of their spec there. */
export type PullWclParse = {
  unit: number;
  /** Unit indices change between pulls. This doesn't. */
  slug: string;
  metric: "dps" | "hps";
  url: string;
  /** Percentile of this very kill; null on a wipe, or when nobody uploaded it to Warcraft Logs. */
  this_kill: number | null;
  best: number | null;
  kills: number;
};

/** `GET /api/characters/{slug}/warcraftlogs`. */
export type CharacterParses = {
  url: string | null;
  raids: {
    name: string;
    metric: "dps" | "hps";
    average: number | null;
    bosses: {
      encounter_id: number;
      name: string;
      best: number;
      median: number | null;
      kills: number;
      amount: number;
      spec: string | null;
    }[];
  }[];
};

export type PullReportFight = Pick<
  PullDetail,
  "id" | "encounter_name" | "success" | "boss_hp_pct_end" | "fight_ms" | "started_at" | "attempt"
> & {
  /** Summons are counted under their owner; `name` is null for those with none recorded. */
  players: {
    name: string | null;
    character_slug?: string | null;
    character_class: CharClass | null;
    damage: number;
    healing: number;
  }[];
  taken: { spell_id: number; spell: string; hits: number; amount: number }[];
  deaths: {
    name: string;
    character_slug?: string | null;
    character_class: CharClass | null;
    t: number;
    spell: string | null;
  }[];
  /** Amounts in each `step_ms` of the fight. `estimated`: an older log, where damage is the boss's lost health. */
  timeline: {
    step_ms: number;
    damage: number[];
    healing: number[] | null;
    taken: number[] | null;
    estimated: boolean;
  } | null;
};

/** `PUT /api/pulls/{id}/run` (member): the night's pulls went to the other list. `owners` are whose PUGs they are. */
export type PullMoved = { moved: number; owners: string[] };

/** One row of `GET /api/pulls/{id}/gear` (public): an item somebody wore. */
export type PullGearItem = {
  item_id: number;
  name: string;
  quality: ItemQuality;
  icon_url: string | null;
};

/** `GET /api/pulls?limit=&before=` (member session): the guild's recent pulls, newest first, no `summary`. */
export type PullListItem = {
  id: string;
  url: string;
  zone: string;
  encounter_name: string;
  success: boolean;
  boss_hp_pct_end: number | null;
  fight_ms: number;
  started_at: string;
  attempt: number;
  night_id: string;
  death_count: number;
  review_status: ReviewStatus;
  pug: boolean;
  /** Officers, and whoever uploaded it, can move the night between guild raids and PUGs. */
  can_move?: boolean;
};

// ——— Parses: GET /api/pulls/{public_id}/parses (public), GET /api/pulls/{public_id}/leaderboard (member). A
// "parse" is this pull's players measured against every other pull of the same encounter in the same scope (guild
// runs only compare to guild runs, PUG runs only to other PUGs). No percentile until 5 distinct players have a
// recorded parse for that class/spec; `kills` only counts matching successful pulls in scope, metrics are `null`
// on a wipe.

/** One point of a `Metric.history`, oldest first. */
export type ParseHistoryPoint = { started_at: string; value: number };

/** DPS or HPS measured against the same class/spec/scope's other parses. `percentile` is `null` until 5 distinct
 * players have a parse; `best`/`previous_best`/`record` track this player's own personal best in scope,
 * independent of the percentile. */
export type ParseMetric = {
  percentile: number | null;
  samples: number;
  best: number;
  previous_best: number | null;
  record: boolean;
  history: ParseHistoryPoint[];
};

/** One player's parse, on `PullParses.players` (indexed by `unit`, this pull only) or `PullLeaderboard.players`
 * (`unit` is meaningless there — one row per player/spec across every kill in scope). */
export type ParsePlayer = {
  unit: number;
  name: string;
  character_class: CharClass | null;
  spec: string | null;
  dps: number;
  hps: number;
  damage: ParseMetric | null;
  healing: ParseMetric | null;
};

/** `GET /api/pulls/{public_id}/parses` (public): this pull's players against the encounter's history through this
 * pull, inclusive. `kills` counts this pull's encounter/scope's successful pulls up to and including it. */
export type PullParses = { pug: boolean; kills: number; players: ParsePlayer[] };

/** `GET /api/pulls/{public_id}/leaderboard` (member, uploader-only on a PUG pull): the encounter's best parse per
 * player/spec across every kill in scope, best first. `history` on each metric runs oldest to newest. */
export type PullLeaderboard = { pug: boolean; kills: number; players: ParsePlayer[] };

// ——— Raid guide data for non-Astro consumers: static `/raid-guides/data.json`, built from the same guides the
// /raid-guides/ pages render (src/pages/raid-guides/data.json.ts). Lets the pull review page match an encounter
// name to a boss and its abilities without importing Astro content modules.

/** Who deals with a guide ability: a role, an interrupt, crowd control, a dispel, or the whole group. Mirrors
 * `data/dungeons`'s `Answer`, redeclared here since this module never imports Astro content modules. */
export type GuideAnswer = Role | "kick" | "cc" | "dispel" | "everyone";

/** A frontal cone/cleave the tank is meant to stand in; hits on the tank are expected, hits on anyone else are
 * avoidable regardless of `answer`. */
export type RaidGuideDataAbility = {
  name: string;
  spell_id: number | null;
  what: string;
  answer: GuideAnswer;
  front: boolean;
};

/** One tier's seconds or raid DPS, or a player's DPS/HPS need; mirrors `sidequest_common.schemas.pulls.TierValues`. */
export type TierValues = { reasonable: number; stretch: number; optimal: number };

/** `RaidGuideDataBoss.kill_targets`: how fast a kill should go, from the raid guide (`null` for bosses without
 * one; the review derives a target from the boss's health instead). */
export type RaidGuideDataBoss = {
  name: string;
  aliases: string[];
  npc_id: number | null;
  model_id?: number;
  anchor: string;
  url: string;
  kill_targets: TierValues | null;
  abilities: RaidGuideDataAbility[];
  tank: string;
  healer: string;
  dps: string;
  kicks_cc: string;
};

export type RaidGuideDataRaid = {
  slug: string;
  name: string;
  bosses: RaidGuideDataBoss[];
  /** This raid's calibrated floor maps for the pull review replay (empty until a floor has both `ui_map_id` and
   * `world_bounds`; see "Raid maps" in local://pull-review-contract.md). */
  floors: RaidGuideDataFloor[];
};

export type RaidGuideDataFloor = {
  /** Index into the raid guide's own `floors` array (`Floor` in data/dungeons), for a guide-page deep link. */
  floor: number;
  /** The combat log's map id this floor covers. */
  ui_map_id: number;
  world_bounds: { x0: number; x1: number; y0: number; y1: number };
  width: number;
  height: number;
  webp: string;
  avif: string;
};

export type GuideArena = {
  title: string;
  src: string;
  credit?: { name: string; url: string };
  mapId?: number;
  bosses: { names: string[]; npc: number | null; x: number; y: number }[];
};

export type RaidGuideData = { raids: RaidGuideDataRaid[]; arenas: GuideArena[] };

// ——— Private apps: GET /api/private-apps, GET /api/private-apps/{slug}/release[/assets/{name}] (member). Mirrors
// sidequest_common.schemas.private_apps. Generic "private apps" feature; this file names no specific app.

/** One row of `GET /api/private-apps`: an app the signed-in member can access. */
export type PrivateApp = { slug: string; name: string; summary: string };

/** One asset of a private app's latest release, from `GET /api/private-apps/{slug}/release`. */
export type PrivateAppReleaseAsset = { name: string; size: number; sha256: string };

/** `GET /api/private-apps/{slug}/release` (member w/ access): the app's latest GitHub release. */
export type PrivateAppRelease = {
  tag: string;
  version: string;
  published_at: string;
  notes: string;
  assets: PrivateAppReleaseAsset[];
};

const PRIVATE_APP_OS_LABELS: Record<string, string> = { macos: "macOS", windows: "Windows", linux: "Linux" };

/** Picks each OS's preferred build asset from a release's assets, by the `<product>-<version>-<os>-<arch><suffix>`
 * naming every private app's release follows. A Windows `-setup.exe` installer is preferred over a bare `.zip`. */
export function pickPrivateAppBuilds(
  assets: PrivateAppReleaseAsset[],
): { os: string; label: string; asset: PrivateAppReleaseAsset }[] {
  const byOs: Record<string, PrivateAppReleaseAsset> = {};
  for (const asset of assets) {
    const match = /-(macos|windows|linux)-(universal|x86_64|aarch64)/.exec(asset.name);
    if (!match) {
      continue;
    }
    const os = match[1];
    const existing = byOs[os];
    const preferred = os === "windows" && asset.name.endsWith("-setup.exe");
    if (!existing || preferred) {
      byOs[os] = asset;
    }
  }
  return Object.entries(byOs).map(([os, asset]) => ({ os, label: PRIVATE_APP_OS_LABELS[os] ?? os, asset }));
}

/** Raised for any non-2xx/204 response; `status` 0 means the request never reached the network. */
export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

/** Reads a JSON `detail` field out of an unknown parsed error body, if present. */
function readDetail(data: unknown, fallback: string): string {
  if (data && typeof data === "object" && "detail" in data) {
    const { detail } = data;
    if (typeof detail === "string" && detail.length > 0) {
      return detail;
    }
  }
  return fallback;
}

/**
 * Same-origin JSON fetch with credentials. Throws `ApiError` on network failure or a non-ok
 * status; returns `undefined` for 204 No Content responses.
 */
export async function apiFetch<T = unknown>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      credentials: "same-origin",
      headers: init?.body ? { "content-type": "application/json", ...init.headers } : init?.headers,
    });
  } catch {
    throw new ApiError(0, "network");
  }
  if (response.status === 204) {
    return undefined as T;
  }
  const text = await response.text();
  let data: unknown = null;
  if (text.length > 0) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }
  if (!response.ok) {
    throw new ApiError(response.status, readDetail(data, response.statusText));
  }
  return data as T;
}

let sharedMe: Promise<Me> | null = null;

/**
 * ``GET /api/me``, asked once per page load: the nav's Officers link and the page's own script share the answer
 * (and the head's preload of it). Pass ``fresh`` after something changed the account.
 */
export function fetchMe({ fresh = false }: { fresh?: boolean } = {}): Promise<Me> {
  if (fresh || sharedMe === null) {
    sharedMe = apiFetch<Me>("/api/me");
  }
  return sharedMe;
}

// Page scripts register what they show; the router swapping the page away drops them all (scripts/page.ts).
const freshListeners = new Map<string, Set<() => void>>();
let listeningForFresh = false;

function listenForFresh(): void {
  listeningForFresh = true;
  document.addEventListener("astro:before-swap", () => freshListeners.clear());
  navigator.serviceWorker.addEventListener("message", (event: MessageEvent<{ type?: string; url?: string }>) => {
    if (event.data?.type !== "sq-fresh" || !event.data.url) {
      return;
    }
    if (event.data.url === "*") {
      sharedMe = null;
    }
    const targets = event.data.url === "*" ? [...freshListeners.values()] : [freshListeners.get(event.data.url)];
    for (const reloads of targets) {
      reloads?.forEach((run) => run());
    }
  });
}

/**
 * Re-runs ``reload`` when the service worker has a newer copy of ``path`` than the one it just answered from the
 * device (or ``"*"``: everything changed, e.g. a sign-out). Only pages listed in ``STALE_FIRST`` in
 * ``service-worker/sw.js`` get device-first answers, and each of them must register here for what it shows.
 */
export function onFreshData(path: string, reload: () => void): void {
  if (!("serviceWorker" in navigator)) {
    return;
  }
  if (!listeningForFresh) {
    listenForFresh();
  }
  let reloads = freshListeners.get(path);
  if (!reloads) {
    reloads = new Set();
    freshListeners.set(path, reloads);
  }
  reloads.add(reload);
}

/** Plain-language copy for the error states the member hub can hit. */
export function statusMessage(err: unknown): string {
  if (err instanceof ApiError) {
    switch (err.status) {
      case 0:
        return "Couldn't reach the guild hall. Check your connection and try again.";
      case 401:
        return "Sign in with Discord on the account page to see this.";
      case 403:
        return "This is for guild members only.";
      case 404:
        return "That isn't here.";
      case 409:
        return err.detail || "That event isn't open for changes right now.";
      case 503:
        return "Discord login isn't set up yet.";
      default:
        return err.detail || "Something went wrong. Try again in a moment.";
    }
  }
  return "Something went wrong. Try again in a moment.";
}

const HTML_ESCAPES: Record<string, string> = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
};

/** Escapes text interpolated into `innerHTML` templates built from API data. */
export function escapeHtml(input: string): string {
  return input.replace(/[&<>"']/g, (char) => HTML_ESCAPES[char] ?? char);
}

/** Uppercases the first letter only, for enum values like `"tank"` -> `"Tank"`. */
export function capitalize(input: string): string {
  return input.length > 0 ? input.charAt(0).toUpperCase() + input.slice(1) : input;
}

/** Formats copper into `"Ng Ns Nc"`, used by the guild bank/market and item sell prices. */
export function copperToGold(copper: number): string {
  const sign = copper < 0 ? "-" : "";
  const abs = Math.abs(copper);
  const gold = Math.floor(abs / 10000);
  const silver = Math.floor((abs % 10000) / 100);
  const bronze = abs % 100;
  return `${sign}${gold}g ${silver}s ${bronze}c`;
}

/** Formats copper the same way as `copperToGold` but leaves out zero silver/copper parts (e.g. "1g" instead of
 * "1g 0s 0c", or "1g 50s" when silver is non-zero), for amounts that are usually round gold, like recruitment
 * drive payouts. */
export function copperToGoldCompact(copper: number): string {
  const sign = copper < 0 ? "-" : "";
  const abs = Math.abs(copper);
  const gold = Math.floor(abs / 10000);
  const silver = Math.floor((abs % 10000) / 100);
  const bronze = abs % 100;
  const parts: string[] = [];
  if (gold > 0 || (silver === 0 && bronze === 0)) {
    parts.push(`${gold}g`);
  }
  if (silver > 0) {
    parts.push(`${silver}s`);
  }
  if (bronze > 0) {
    parts.push(`${bronze}c`);
  }
  return `${sign}${parts.join(" ")}`;
}

/** Looks up a required element by id, throwing early with a clear message if the markup drifts. */
export function requireElement<T extends HTMLElement = HTMLElement>(id: string): T {
  const node = document.getElementById(id);
  if (!node) {
    throw new Error(`Missing #${id} in page markup`);
  }
  return node as T;
}
