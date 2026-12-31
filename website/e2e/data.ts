// Fixture data for the mocked API, typed against the site's own response shapes (src/scripts/api.ts) so a schema
// change that the pages depend on breaks the build here too. Times are relative to now so "upcoming" stays upcoming.
import type {
  DiscordServers,
  RaidAnswer,
  RaidRole,
  RaidSignup,
  ServerRaids,
  SignupPerson,
} from "../src/scripts/raid-signups";
import type {
  Achievement,
  AchievementCategory,
  AchievementCategoryTree,
  Addon,
  AttendanceDetail,
  AttendanceEventSummary,
  AttendanceReport,
  AttendanceSignup,
  AttendanceTrends,
  AuctionWatch,
  Beast,
  BeastFamily,
  CharClass,
  CharacterMilestone,
  CharacterModel,
  CharacterPage,
  CharacterSummary,
  ClassTalents,
  DiscordLive,
  DiscordOnline,
  EarnedBadge,
  EpgpCharacter,
  EpgpDeviceAuthorizationStatus,
  EpgpImportResult,
  EpgpLedgerEntry,
  EpgpLootItem,
  EpgpMemberNote,
  EpgpProgressionInstance,
  EpgpRecruit,
  EpgpRosterMember,
  EpgpRules,
  EpgpStandingRow,
  EpgpSyncToken,
  EventDetail,
  EventSummary,
  GameClass,
  GmTranscriptMessage,
  GmCase,
  GmIncidentDetail,
  GmIncidentSummary,
  GmMember,
  GmMemberDetail,
  GroupLeaderboard,
  GroupSessionDetail,
  GroupSessionSummary,
  GroupStats,
  GuildAnnouncement,
  GuildBankContributors,
  GuildBankRow,
  GuildCrafterProfession,
  GuildCrafterResult,
  GuildDirectory,
  GuildMarket,
  GuildNewsItem,
  GuildOfficer,
  GuildRoster,
  GuildStats,
  HeroActivity,
  HeroBoards,
  HeroCharacter,
  HeroDay,
  HeroLeaderboard,
  HeroProfile,
  HeroRow,
  Item,
  ItemAuctionPrice,
  ItemPriceSummary,
  ItemSearch,
  ItemWisher,
  MarketCraftSection,
  MarketGatherSection,
  MarketMover,
  MarketReport,
  MarketReportKind,
  McpToken,
  Me,
  Profession,
  ProfessionSkillTier,
  PullDetail,
  PullReportFight,
  PullListItem,
  PullSummary,
  PvpBoards,
  PvpMatchDetail,
  PvpMatchPage,
  Quest,
  QuestArea,
  QuestSearchResult,
  RecipeDetailInfo,
  Recruiting,
  RecruitLeader,
  DriveRecruit,
  RecruitmentDrive,
  RecruitPayout,
  Signup,
  StatsPerson,
  TalentBuild,
} from "../src/scripts/api";
import type {
  SoftresChange,
  SoftresDiscord,
  SoftresEntry,
  SoftresIdentity,
  SoftresRaid,
  SoftresRecap,
  SoftresRun,
  SoftresRunLoot,
  SoftresSheet,
  SoftresSheetSummary,
} from "../src/scripts/softres";

const inDays = (days: number, hour = 20): string => {
  const date = new Date();
  date.setDate(date.getDate() + days);
  date.setHours(hour, 0, 0, 0);
  return date.toISOString();
};

export const MEMBER: Me = {
  id: 7,
  discord_id: "700000000000000007",
  username: "wanderer",
  display_name: "Wanderer",
  avatar_url: null,
  is_guild_member: true,
  is_officer: false,
  is_gm: false,
  battletag: "Wanderer#1234",
  roster_confirmed: true,
};

export const OFFICER: Me = { ...MEMBER, id: 4, username: "guide", display_name: "Quest Guide", is_officer: true };
export const GM: Me = { ...OFFICER, id: 1, username: "master", display_name: "Quest Master", is_gm: true };

const counts = { tank: 2, healer: 3, dps: 9, signed: 14, tentative: 1, absent: 0, interested: 4 };

// The longest title the site has to fit on a phone; the event page uses it.
export const LONG_TITLE = "Molten Core: Ragnaros, Majordomo Executus and the whole Firelord's court";

export const EVENTS: EventSummary[] = [
  {
    id: "11111111-1111-4111-8111-111111111111",
    kind: "raid",
    title: LONG_TITLE,
    location: "Molten Core",
    starts_at: inDays(2),
    ends_at: inDays(2, 23),
    size: 40,
    ep: 10,
    ep_override: null,
    status: "scheduled",
    notes:
      "Bring fire resistance. Invites at 7:45, pull at 8. https://example.com/a/very/long/link/to/a/raid/guide/that/must/wrap",
    counts,
    series: null,
  },
  {
    id: "22222222-2222-4222-8222-222222222222",
    kind: "dungeon",
    title: "Deadmines Run",
    location: "The Deadmines",
    starts_at: inDays(1, 19),
    ends_at: null,
    size: 5,
    ep: 5,
    ep_override: null,
    status: "scheduled",
    notes: null,
    counts: { ...counts, tank: 1, healer: 1, dps: 2, signed: 4, interested: 0 },
    series: null,
  },
  {
    id: "33333333-3333-4333-8333-333333333333",
    kind: "social",
    title: "Movie Night",
    location: "",
    starts_at: inDays(-3),
    ends_at: null,
    size: null,
    ep: 2,
    ep_override: null,
    status: "completed",
    notes: null,
    counts: { ...counts, signed: 6, tank: 0, healer: 0, dps: 0 },
    series: null,
  },
  {
    id: "44444444-4444-4444-8444-444444444444",
    kind: "recruitment",
    title: "Autumn Recruitment Drive",
    location: "",
    starts_at: inDays(2),
    ends_at: inDays(16),
    size: null,
    ep: 0,
    ep_override: null,
    status: "scheduled",
    notes: null,
    counts: null,
    series: null,
  },
];

const signup = (id: string, name: string, overrides: Partial<Signup>): Signup => ({
  id,
  member: { display_name: name, avatar_url: null },
  character: name,
  class: "warrior",
  role: "dps",
  status: "signed",
  comment: null,
  group: null,
  bench: false,
  updated_at: inDays(-1),
  ...overrides,
});

export const SIGNUPS: Signup[] = [
  signup("s1", "Brannoc", {
    class: "warrior",
    role: "tank",
    group: 1,
    readiness: { slug: "brannoc-anvilheart", level: 60, item_level: 54, spec: "Protection", below_minimum: true },
  }),
  signup("s2", "Elowen", {
    class: "priest",
    role: "healer",
    group: 1,
    readiness: { slug: "elowen-dawnsworn", level: 60, item_level: 60, spec: "Holy", below_minimum: false },
  }),
  signup("s3", "Thistlewhit", {
    class: "mage",
    role: "dps",
    group: 2,
    readiness: { slug: "thistlewhit-sparkwhistle", level: 58, item_level: null, spec: null, below_minimum: false },
  }),
  signup("s4", "Kaelthasmaybe", { class: "shaman", role: "healer", status: "tentative" }),
  signup("s5", "Grimbold", { class: "hunter", role: "dps", bench: true }),
];

/** The raid chart's officer-set gear floor (PUT /api/raid-readiness); matches SIGNUPS' `below_minimum` values. */
export const MIN_ITEM_LEVEL = 58;

export function eventDetail(event: EventSummary, minItemLevel: number | null = MIN_ITEM_LEVEL): EventDetail {
  return {
    ...event,
    signups: SIGNUPS,
    my_signup: null,
    discord_interest: { count: 4, members: [] },
    away: [{ display_name: "Kaelthasmaybe", avatar_url: null }],
    min_item_level: minItemLevel,
  };
}

const DRIVE_EVENT = EVENTS[3]!;

export const RECRUITMENT_LEADERS: RecruitLeader[] = [
  {
    inviter: "Brannoc",
    member_name: "Brannoc",
    discord_id: "700000000000000007",
    invited: 4,
    joined: 3,
    counting: 1,
    qualified: 2,
  },
  { inviter: "Fenwick", member_name: null, discord_id: null, invited: 2, joined: 1, counting: 0, qualified: 1 },
];

export const RECRUITMENT_RECRUITS: DriveRecruit[] = [
  {
    recruit: "Newblood",
    inviter: "Brannoc",
    invited_at: inDays(3),
    joined_at: inDays(3),
    qualifies_at: inDays(10),
    status: "qualified",
    reason: null,
    paid_at: null,
  },
  {
    recruit: "Freshface",
    inviter: "Brannoc",
    invited_at: inDays(4),
    joined_at: inDays(4),
    qualifies_at: inDays(11),
    status: "counting",
    reason: null,
    paid_at: null,
  },
  {
    recruit: "Oldtimer",
    inviter: "Brannoc",
    invited_at: inDays(5),
    joined_at: null,
    qualifies_at: null,
    status: "disqualified",
    reason: "returning",
    paid_at: null,
  },
  {
    recruit: "Altington",
    inviter: "Fenwick",
    invited_at: inDays(6),
    joined_at: inDays(6),
    qualifies_at: inDays(13),
    status: "qualified",
    reason: null,
    paid_at: inDays(13),
  },
];

export const RECRUITMENT_DRIVE: RecruitmentDrive = {
  event_id: DRIVE_EVENT.id,
  title: DRIVE_EVENT.title,
  starts_at: DRIVE_EVENT.starts_at,
  ends_at: DRIVE_EVENT.ends_at!,
  settles_at: inDays(23),
  reward_copper: 10_000,
  min_level: 10,
  stay_days: 7,
  totals: { invited: 4, joined: 3, counting: 1, qualified: 2, disqualified: 1, paid: 1 },
  leaders: RECRUITMENT_LEADERS,
  recruits: RECRUITMENT_RECRUITS,
};

export const RECRUITMENT_PAYOUTS: RecruitPayout[] = [
  {
    event_id: DRIVE_EVENT.id,
    title: DRIVE_EVENT.title,
    settles_at: inDays(23),
    inviter: "Brannoc",
    member_name: "Brannoc",
    recruits: ["Newblood"],
    copper: 10_000,
    paid_at: null,
    paid_by: null,
    paid_via: null,
  },
  {
    event_id: DRIVE_EVENT.id,
    title: DRIVE_EVENT.title,
    settles_at: inDays(23),
    inviter: "Fenwick",
    member_name: null,
    recruits: ["Altington"],
    copper: 10_000,
    paid_at: inDays(13),
    paid_by: "Quest Guide",
    paid_via: "site",
  },
];

export const ADDONS: Addon[] = [
  {
    id: "a1",
    slug: "questie",
    name: "Questie",
    summary: "Quest helper.",
    version: "9.0",
    download_url: "https://example.com/questie.zip",
    homepage_url: "https://example.com/questie",
    origin: "community",
    category: "leveling",
    updated_at: inDays(-10),
  },
  {
    id: "a2",
    slug: "sidequest-raid-helper",
    name: "SideQuest Raid Helper",
    summary: "Raid frames that know the plan.",
    version: "1.0.0",
    download_url: "https://example.com/sq.zip",
    homepage_url: null,
    origin: "guild",
    category: "raid_required",
    updated_at: inDays(-2),
  },
];

export const LIVE: DiscordLive = {
  online: 6,
  members: 41,
  voice: [
    { name: "Lobby", count: 3 },
    { name: "raid-1", count: 12 },
  ],
  reported_at: new Date().toISOString(),
};

export const ONLINE: DiscordOnline = {
  presence_count: 6,
  ok: true,
  members: [
    { name: "Wanderer", status: "online", avatar_url: null, activity: "World of Warcraft: Forever" },
    { name: "Quest Guide", status: "online", avatar_url: null, activity: null },
    { name: "Quest Master", status: "idle", avatar_url: null, activity: null },
    { name: "Lantern", status: "dnd", avatar_url: null, activity: "Raiding" },
    // Long single-word names side by side used to spill into each other; the last is Discord's 32-character max.
    { name: "Neonmancy", status: "online", avatar_url: null, activity: null },
    { name: "Norris", status: "online", avatar_url: null, activity: null },
    { name: "Thunderfuryblessedbladeofthewind", status: "online", avatar_url: null, activity: null },
  ],
};

export const RECRUITING: Recruiting = { roles: [], classes: [], updated_at: null };

export const GM_MEMBERS: GmMember[] = [MEMBER, OFFICER, GM].map((me) => ({
  id: me.id,
  discord_id: me.discord_id,
  username: me.username,
  display_name: me.display_name,
  avatar_url: null,
  roles: [{ id: "r1", name: me.is_gm ? "Quest Master" : "New Arrival", color: "#d8ab5c" }],
  is_guild_member: true,
  is_officer: me.is_officer,
  is_gm: me.is_gm,
  roster_confirmed_at: inDays(-5),
  battletag: me.battletag,
  battlenet_linked_at: inDays(-5),
  first_seen_at: inDays(-6),
  last_login_at: inDays(0, 9),
  signup_count: 3,
  case_count: 0,
  level: 5,
}));

export function gmMemberDetail(member: GmMember): GmMemberDetail {
  return {
    member,
    signups: [],
    cases: GM_CASES.filter((c) => c.user_id === member.discord_id || c.reporter_id === member.discord_id),
    xp: 1200,
    message_count: 340,
  };
}

/** The case book: an open report (with a reason spanning two lines and a link), a response thread asking the
 * reported member's side, a warning taken from an earlier report, and that report closed, grouped into one closed
 * incident. */
export const GM_CASES: GmCase[] = [
  {
    case_number: 3,
    action: "report",
    user_id: "9001",
    user_name: "Lantern",
    moderator_id: null,
    moderator_name: null,
    reason:
      "Kept posting gold-selling links in guild chat after I asked them to stop.\nSee https://example.com/evidence?ref=1&name=screenshot for proof.",
    duration_seconds: null,
    created_at: inDays(0, 9),
    reporter_id: MEMBER.discord_id,
    reporter_name: MEMBER.display_name,
    status: "open",
    resolution: null,
    report_number: null,
    thread_url: "https://discord.com/channels/1/3003",
    incident_number: null,
    has_transcript: false,
  },
  {
    case_number: 4,
    action: "response",
    user_id: MEMBER.discord_id,
    user_name: MEMBER.display_name,
    moderator_id: GM.discord_id,
    moderator_name: GM.display_name,
    reason: null,
    duration_seconds: null,
    created_at: inDays(0, 10),
    reporter_id: null,
    reporter_name: null,
    status: "open",
    resolution: null,
    report_number: 3,
    thread_url: "https://discord.com/channels/1/3004",
    incident_number: null,
    has_transcript: true,
  },
  {
    case_number: 2,
    action: "warn",
    user_id: "9002",
    user_name: "Norris",
    moderator_id: GM.discord_id,
    moderator_name: GM.display_name,
    reason: "Keep raid chat civil.",
    duration_seconds: null,
    created_at: inDays(-1, 20),
    reporter_id: null,
    reporter_name: null,
    status: null,
    resolution: null,
    report_number: 1,
    thread_url: null,
    incident_number: 1,
    has_transcript: false,
  },
  {
    case_number: 1,
    action: "report",
    user_id: "9002",
    user_name: "Norris",
    moderator_id: GM.discord_id,
    moderator_name: GM.display_name,
    reason: "Insulted a healer for the whole Molten Core run.",
    duration_seconds: null,
    created_at: inDays(-1, 19),
    reporter_id: OFFICER.discord_id,
    reporter_name: OFFICER.display_name,
    status: "closed",
    resolution: "We spoke to Norris and gave a warning. Thanks for telling us.",
    report_number: null,
    thread_url: "https://discord.com/channels/1/3001",
    incident_number: 1,
    has_transcript: true,
  },
];

/** One closed incident grouping the Norris report and the warning it led to. */
export const GM_INCIDENTS: GmIncidentSummary[] = [
  {
    incident_number: 1,
    title: "Norris reported for Molten Core chat",
    status: "closed",
    notes: "Warned and the thread was civil after.",
    created_at: inDays(-1, 19),
    updated_at: inDays(-1, 20),
    case_count: 2,
    people: [OFFICER.display_name, "Norris", GM.display_name],
  },
];

export function gmIncidentDetail(incident: GmIncidentSummary): GmIncidentDetail {
  return {
    incident_number: incident.incident_number,
    title: incident.title,
    status: incident.status,
    notes: incident.notes,
    created_by: Number(GM.discord_id),
    created_at: incident.created_at,
    updated_at: incident.updated_at,
    cases: GM_CASES.filter((c) => c.incident_number === incident.incident_number).toSorted(
      (a, b) => a.case_number - b.case_number,
    ),
  };
}

/** The saved transcript used for any case with `has_transcript: true`: a plain message with a kept image, a kept
 * non-image file and a not-kept (legacy) attachment; an edited message with one earlier version; and a deleted
 * message. */
export const CASE_TRANSCRIPT: GmTranscriptMessage[] = [
  {
    message_id: "1",
    author_id: OFFICER.discord_id,
    author_name: OFFICER.display_name,
    content: "Norris kept insulting the healer the whole Molten Core run.",
    posted_at: inDays(-1, 19),
    edited_at: null,
    deleted_at: null,
    edits: [],
    attachments: [
      {
        filename: "screenshot.png",
        content_type: "image/png",
        size: 204_800,
        url: "/api/gm/case-attachments/11111111-1111-4111-8111-111111111111",
        kept: true,
      },
      {
        filename: "combat-log.txt",
        content_type: "text/plain",
        size: 51_200,
        url: "/api/gm/case-attachments/22222222-2222-4222-8222-222222222222",
        kept: true,
      },
      {
        filename: "old-screenshot.png",
        content_type: null,
        size: null,
        url: "https://cdn.discordapp.com/attachments/1/2/old-screenshot.png",
        kept: false,
      },
    ],
  },
  {
    message_id: "2",
    author_id: GM.discord_id,
    author_name: GM.display_name,
    content: "Thanks for the report, we'll look into it right away.",
    posted_at: inDays(-1, 19),
    edited_at: inDays(-1, 20),
    deleted_at: null,
    edits: [{ content: "Thanks for the report, we'll follow up.", at: inDays(-1, 19) }],
    attachments: [],
  },
  {
    message_id: "3",
    author_id: "9002",
    author_name: "Norris",
    content: "[removed]",
    posted_at: inDays(-1, 20),
    edited_at: null,
    deleted_at: inDays(-1, 21),
    edits: [],
    attachments: [],
  },
];

export const ATTENDANCE_EVENTS: AttendanceEventSummary[] = [
  {
    id: EVENTS[2].id,
    title: EVENTS[2].title,
    kind: EVENTS[2].kind,
    starts_at: EVENTS[2].starts_at,
    status: EVENTS[2].status,
    attendance_taken_at: null,
    needs_attendance: true,
  },
];

const attendanceSignup = (name: string, overrides: Partial<AttendanceSignup> = {}): AttendanceSignup => ({
  signup_id: `att-${name}`,
  member_id: 7,
  display_name: name,
  avatar_url: null,
  character: null,
  class: null,
  role: null,
  status: "signed",
  attended: null,
  is_walk_in: false,
  voice_minutes: 0,
  suggested_attended: true,
  ...overrides,
});

export function attendanceDetail(event: AttendanceEventSummary): AttendanceDetail {
  return {
    event,
    signups: [attendanceSignup("Wanderer", { member_id: MEMBER.id, voice_minutes: 42 })],
    walk_in_candidates: [{ member_id: OFFICER.id, display_name: OFFICER.display_name, avatar_url: null }],
  };
}

export const ATTENDANCE_REPORT: AttendanceReport = {
  range: "last_30",
  raids_only: false,
  rows: [
    {
      member_id: MEMBER.id,
      display_name: MEMBER.display_name,
      avatar_url: null,
      signed_up: 4,
      came: 3,
      no_shows: 1,
      walk_ins: 0,
      attendance_rate: 0.75,
      last_attended: inDays(-3),
    },
  ],
};

export const ATTENDANCE_TRENDS: AttendanceTrends = {
  range: "season",
  raids_only: false,
  points: [{ week_start: new Date().toISOString().slice(0, 10), attendees: 3, signed_up: 4, show_rate: 0.75 }],
};

const heroChar = (
  name: string,
  wowClass: HeroCharacter["wow_class"],
  level: number | null,
  extra: Partial<HeroCharacter> = {},
): HeroCharacter => ({
  name,
  slug: level !== null ? name.toLowerCase().replace(/\s+/g, "-") : null,
  wow_class: wowClass,
  race: level !== null ? "Human" : null,
  spec: null,
  level,
  item_level: null,
  is_main: false,
  ...extra,
});

export const HEROES: HeroRow[] = [
  {
    rank: 1,
    member_id: GM.id,
    discord_id: GM.discord_id,
    display_name: GM.display_name,
    avatar_url: null,
    wow_class: "paladin",
    chat_level: 14,
    ep: 240,
    raids_attended: 18,
    events_attended: 22,
    badge_ids: ["first_steps", "first_raid", "raid_veteran", "founding_member"],
    main: heroChar("Aldrevanthius Brightwardenshield", "paladin", 60, {
      is_main: true,
      spec: "Protection",
      item_level: 71,
    }),
  },
  {
    rank: 2,
    member_id: OFFICER.id,
    discord_id: OFFICER.discord_id,
    display_name: OFFICER.display_name,
    avatar_url: null,
    wow_class: "priest",
    chat_level: 11,
    ep: 180,
    raids_attended: 12,
    events_attended: 15,
    badge_ids: ["first_steps", "first_raid", "raid_regular"],
    main: heroChar("Mirelle Dawnsong", "priest", 58, { is_main: true, race: "Dwarf" }),
  },
  {
    rank: 3,
    member_id: MEMBER.id,
    discord_id: MEMBER.discord_id,
    display_name: MEMBER.display_name,
    avatar_url: null,
    wow_class: "warrior",
    chat_level: 6,
    ep: 60,
    raids_attended: 4,
    events_attended: 6,
    badge_ids: ["first_steps"],
    main: null,
  },
];

export function heroLeaderboard(season: string): HeroLeaderboard {
  return {
    season_id: season === "season-one" ? "season-one" : season,
    season_name: season === "season-one" ? "Season One" : season === "month" ? "This month" : "All time",
    rows: HEROES,
  };
}

const badge = (id: string, name: string, description: string, icon: string, daysAgo: number): EarnedBadge => ({
  id,
  name,
  description,
  icon,
  earned_at: inDays(-daysAgo),
});

export function heroProfile(row: HeroRow): HeroProfile {
  const stats = {
    ep: row.ep,
    raids_attended: row.raids_attended,
    events_attended: row.events_attended,
    attendance_rate: 0.8,
  };
  return {
    member_id: row.member_id,
    discord_id: row.discord_id,
    display_name: row.display_name,
    avatar_url: row.avatar_url,
    wow_class: row.wow_class,
    rank: row.rank,
    chat_level: row.chat_level,
    chat_xp: row.chat_level * 1000 + 250,
    chat_xp_into_level: 250,
    chat_xp_for_next_level: 1000,
    seasons: { "season-one": stats },
    all_time: stats,
    first_event_date: inDays(-90).slice(0, 10),
    recent_events: [
      { id: EVENTS[0]!.id, kind: EVENTS[0]!.kind, title: EVENTS[0]!.title, starts_at: EVENTS[0]!.starts_at, ep: 10 },
      { id: EVENTS[1]!.id, kind: EVENTS[1]!.kind, title: EVENTS[1]!.title, starts_at: EVENTS[1]!.starts_at, ep: 5 },
    ],
    badges: [badge("first_steps", "First Steps", "Attended their first guild event.", "👣", 60)],
    characters: row.main
      ? [row.main, heroChar("Thornwick Ashby", "mage", 42, { race: "Gnome" }), heroChar("Bankalt", "warlock", null)]
      : [],
  };
}

export function heroActivity(row: HeroRow): HeroActivity {
  const days: HeroDay[] = Array.from({ length: 30 }, (_, i) => ({
    day: inDays(-(29 - i)).slice(0, 10),
    messages: 5 + ((i * 3) % 12),
    voice_minutes: (i % 4) * 15,
  }));
  return {
    member_id: row.member_id,
    level: row.chat_level,
    xp: row.chat_level * 1000 + 250,
    xp_into_level: 250,
    xp_for_next_level: 1000,
    xp_rank: row.rank,
    ranked_members: HEROES.length,
    next_reward: { level: row.chat_level + 5, role_name: "Chatterbox" },
    message_count: 480,
    voice_minutes: 2100,
    events_attended: row.events_attended,
    groups_joined: 12,
    messages_30d: 140,
    voice_minutes_30d: 360,
    chat_rank_30d: row.rank,
    voice_rank_30d: row.rank,
    current_streak_days: 4,
    longest_streak_days: 11,
    xp_sources: { chat: 1200, voice: 900, events: row.events_attended * 50, groups: 300, earlier: 150 },
    days,
    heatmap: [
      { weekday: 4, hour: 20, messages: 12, voice_minutes: 45 },
      { weekday: 5, hour: 21, messages: 8, voice_minutes: 30 },
    ],
    tracking_since: inDays(-60),
  };
}

// ——— Server stats (officer /officers/#statistics and hero profiles) ———
const statsPerson = (discord: Me, memberId: number | null = null): StatsPerson => ({
  discord_id: discord.discord_id,
  display_name: discord.display_name,
  avatar_url: null,
  member_id: memberId,
});

export const GUILD_STATS: GuildStats = {
  range: "30d",
  since: inDays(-30).slice(0, 10),
  tracking_since: inDays(-60).slice(0, 10),
  totals: {
    active_members: 3,
    messages: 820,
    voice_minutes: 2400,
    events_attended: 18,
    groups_joined: 14,
    xp_gained: 3200,
  },
  previous: {
    active_members: 2,
    messages: 650,
    voice_minutes: 2000,
    events_attended: 14,
    groups_joined: 9,
    xp_gained: 2600,
  },
  trend_bucket: "day",
  trend: Array.from({ length: 7 }, (_, i) => ({
    start: inDays(-(6 - i)).slice(0, 10),
    messages: 80 + i * 10,
    voice_minutes: 200 + i * 20,
    active_members: 2 + (i % 2),
  })),
  heatmap: [
    { weekday: 4, hour: 20, messages: 60, voice_minutes: 180 },
    { weekday: 5, hour: 21, messages: 40, voice_minutes: 120 },
    { weekday: 6, hour: 15, messages: 10, voice_minutes: 30 },
  ],
  top_chatters: [
    { person: statsPerson(GM, GM.id), value: 240 },
    { person: statsPerson(OFFICER, OFFICER.id), value: 180 },
  ],
  top_voice: [{ person: statsPerson(GM, GM.id), value: 600 }],
  top_events: [{ person: statsPerson(GM, GM.id), value: 18 }],
  top_groups: [{ person: statsPerson(OFFICER, OFFICER.id), value: 7 }],
  top_xp: [{ person: statsPerson(GM, GM.id), value: 1200 }],
  gone_quiet: [{ person: statsPerson(MEMBER, MEMBER.id), last_active_at: inDays(-35), level: 6 }],
};

// ——— Group voice channel fixtures (#lfg) ———
export const GROUP_STATS: GroupStats = {
  days: 30,
  sessions_total: 14,
  sessions_counted: 9,
  grouped_minutes: 540,
  by_kind: [
    { kind: "dungeon", sessions: 5, minutes: 220 },
    { kind: "raid", sessions: 2, minutes: 180 },
    { kind: "world_boss", sessions: 1, minutes: 40 },
    { kind: "social", sessions: 1, minutes: 100 },
  ],
  top_instances: [
    { kind: "dungeon", name: "Deadmines", sessions: 3 },
    { kind: "raid", name: "Molten Core", sessions: 2 },
  ],
  most_grouped: [
    { person: { discord_id: GM.discord_id, display_name: GM.display_name, member_id: GM.id }, value: 240, sessions: 7 },
    {
      person: { discord_id: OFFICER.discord_id, display_name: OFFICER.display_name, member_id: OFFICER.id },
      value: 180,
      sessions: 5,
    },
  ],
  most_social: [
    {
      person: { discord_id: MEMBER.discord_id, display_name: MEMBER.display_name, member_id: MEMBER.id },
      value: 4,
      sessions: 6,
    },
  ],
  best_duos: [
    {
      a: { discord_id: GM.discord_id, display_name: GM.display_name, member_id: GM.id },
      b: { discord_id: OFFICER.discord_id, display_name: OFFICER.display_name, member_id: OFFICER.id },
      minutes: 160,
      sessions: 4,
    },
  ],
  most_led: [
    { person: { discord_id: GM.discord_id, display_name: GM.display_name, member_id: GM.id }, value: 6, sessions: 6 },
  ],
  busy_hours: [
    { weekday: 4, hour: 20, sessions: 5 },
    { weekday: 5, hour: 21, sessions: 3 },
    { weekday: 6, hour: 15, sessions: 1 },
  ],
};

export const GROUP_SESSIONS: GroupSessionSummary[] = [
  {
    id: "aaaaaaaa-1111-4111-8111-111111111111",
    kind: "dungeon",
    name: "Deadmines",
    channel_name: "dungeon-deadmines",
    creator: { discord_id: GM.discord_id, display_name: GM.display_name, member_id: GM.id },
    event_id: null,
    started_at: inDays(-2, 19),
    ended_at: inDays(-2, 20),
    end_reason: "owner",
    peak_size: 5,
    grouped_minutes: 45,
    counted: true,
    has_transcript: true,
  },
  {
    id: "aaaaaaaa-2222-4111-8111-111111111111",
    kind: "raid",
    name: null,
    channel_name: "raid-3",
    creator: { discord_id: OFFICER.discord_id, display_name: OFFICER.display_name, member_id: OFFICER.id },
    event_id: null,
    started_at: inDays(-5, 20),
    ended_at: inDays(-5, 22),
    end_reason: "empty",
    peak_size: 18,
    grouped_minutes: 110,
    counted: true,
    has_transcript: true,
  },
  {
    id: "aaaaaaaa-3333-4111-8111-111111111111",
    kind: "social",
    name: null,
    channel_name: "hangout-1",
    creator: { discord_id: MEMBER.discord_id, display_name: MEMBER.display_name, member_id: MEMBER.id },
    event_id: null,
    started_at: inDays(-1, 18),
    ended_at: null,
    end_reason: null,
    peak_size: 2,
    grouped_minutes: 5,
    counted: false,
    has_transcript: false,
  },
];

export function groupSessionDetail(session: GroupSessionSummary): GroupSessionDetail {
  return {
    ...session,
    note: session.kind === "dungeon" ? "Need one more for the last boss" : null,
    needs: session.kind === "dungeon" ? ["healer"] : [],
    members: [
      { person: session.creator, value: session.grouped_minutes, sessions: 1 },
      {
        person: { discord_id: MEMBER.discord_id, display_name: MEMBER.display_name, member_id: MEMBER.id },
        value: 30,
        sessions: 1,
      },
    ],
    transcript: session.has_transcript
      ? [
          {
            author_discord_id: session.creator.discord_id,
            author_name: session.creator.display_name,
            content: "Ready when you are",
            created_at: session.started_at,
            attachments: [],
          },
        ]
      : null,
    transcript_expires_at: session.has_transcript ? inDays(28) : null,
  };
}

export const GROUP_LEADERBOARD: GroupLeaderboard = {
  month: [
    { member_id: GM.id, display_name: GM.display_name, groups: 7, minutes: 240 },
    { member_id: OFFICER.id, display_name: OFFICER.display_name, groups: 5, minutes: 180 },
  ],
  all_time: [
    { member_id: GM.id, display_name: GM.display_name, groups: 40, minutes: 1800 },
    { member_id: OFFICER.id, display_name: OFFICER.display_name, groups: 22, minutes: 900 },
    { member_id: MEMBER.id, display_name: MEMBER.display_name, groups: 6, minutes: 150 },
  ],
};

// ——— EPGP loot system fixtures ———
export const EPGP_RULES: EpgpRules = {
  ep: { boss_kill: 10, progress: 10, on_time: 5, full_night: 5 },
  gp: {
    INVTYPE_HEAD: 100,
    INVTYPE_CHEST: 100,
    INVTYPE_LEGS: 100,
    INVTYPE_SHOULDER: 75,
    INVTYPE_HAND: 75,
    INVTYPE_WAIST: 75,
    INVTYPE_FEET: 75,
    INVTYPE_NECK: 55,
    INVTYPE_WRIST: 55,
    INVTYPE_CLOAK: 55,
    INVTYPE_FINGER: 55,
    INVTYPE_TRINKET: 125,
    INVTYPE_WEAPON: 150,
    INVTYPE_2HWEAPON: 200,
    INVTYPE_RANGED: 50,
  },
  chase_multiplier: 1.5,
  legendary_gp: 300,
  os_percent: 10,
  base_gp: 100,
  min_gp: 100,
  decay_percent: 15,
  trial_days: 14,
  weekly_reset_weekday: 1,
  weekly_reset_hour_utc: 15,
};

export const EPGP_STANDINGS: EpgpStandingRow[] = [
  {
    member_id: 4,
    name: "Quest Guide",
    main: "Guideline-Whitemane",
    main_name: "Guideline Brightwater",
    class: "PALADIN",
    characters: ["Guideline-Whitemane"],
    ep: 185.2,
    gp: 320.5,
    pr: 0.578,
    trial: false,
  },
  {
    member_id: 7,
    name: "Wanderer",
    main: "Wanderer-Whitemane",
    main_name: "Wanderer Brightwater",
    class: "HUNTER",
    characters: ["Wanderer-Whitemane", "Wanderalt-Whitemane"],
    ep: 120.0,
    gp: 150.0,
    pr: 0.8,
    trial: false,
  },
  {
    member_id: 9,
    name: "Freshface",
    main: "Freshface-Whitemane",
    main_name: "Freshface Brightwater",
    class: "ROGUE",
    characters: ["Freshface-Whitemane"],
    ep: 25.0,
    gp: 100.0,
    pr: 0.25,
    trial: true,
  },
  {
    member_id: null,
    name: "Strayalt-Whitemane",
    main: null,
    main_name: null,
    class: "MAGE",
    characters: ["Strayalt-Whitemane"],
    ep: 10.0,
    gp: 100.0,
    pr: 0.1,
    trial: false,
  },
  {
    // Rostered but hasn't raided yet: the "everyone listed" rule still shows them, at 0 EP and the GP floor.
    member_id: 11,
    name: "Rookie",
    main: "Rookie-Whitemane",
    main_name: "Rookie Brightwater",
    class: "WARRIOR",
    characters: ["Rookie-Whitemane"],
    ep: 0.0,
    gp: 100.0,
    pr: 0.0,
    trial: false,
  },
];

export const EPGP_LOOT: EpgpLootItem[] = [
  {
    id: "loot-1",
    at: inDays(-3),
    item_id: 30896,
    item_name: "Glory of the Defender",
    quality: 4,
    character: "Guideline-Whitemane",
    member_id: 4,
    member_name: "Quest Guide",
    response: "ms",
    gp: 100,
    instance_name: "Hyjal Summit",
    encounter_name: "Rage Winterchill",
    voided: false,
    council_reason: null,
    council_kind: null,
  },
  {
    id: "loot-2",
    at: inDays(-3),
    item_id: 29179,
    item_name: "Cloak of Autumn's Child",
    quality: 3,
    character: "Wanderer-Whitemane",
    member_id: 7,
    member_name: "Wanderer",
    response: "os",
    gp: 5,
    instance_name: "Hyjal Summit",
    encounter_name: "Rage Winterchill",
    voided: false,
    council_reason: null,
    council_kind: null,
  },
  {
    id: "loot-3",
    at: inDays(-10),
    item_id: 29176,
    item_name: "Signet of Unshakable Faith",
    quality: 2,
    character: "Freshface-Whitemane",
    member_id: 9,
    member_name: "Freshface",
    response: "de",
    gp: 0,
    instance_name: "Hyjal Summit",
    encounter_name: "Anetheron",
    voided: true,
    council_reason: null,
    council_kind: null,
  },
  {
    id: "loot-4",
    at: inDays(-3),
    item_id: 19019,
    item_name: "Thunderfury",
    quality: 4,
    character: "Tank1-Whitemane",
    member_id: 4,
    member_name: "Quest Guide",
    response: "council",
    gp: 300,
    instance_name: "Hyjal Summit",
    encounter_name: "Rage Winterchill",
    voided: false,
    council_reason: "Only one in the raid with the quest chain started.",
    council_kind: "legendary",
  },
];

export const EPGP_LEDGER: EpgpLedgerEntry[] = [
  {
    id: "ledger-1",
    at: inDays(-3),
    kind: "ep",
    amount: 10,
    decayed: 10,
    reason: "boss_kill",
    note: null,
    character: "Guideline-Whitemane",
    member_id: 4,
    member_name: "Quest Guide",
    officer: "Officername-Whitemane",
    item_name: null,
    response: null,
    voided: false,
  },
  {
    id: "ledger-2",
    at: inDays(-3),
    kind: "ep",
    amount: 5,
    decayed: 5,
    reason: "on_time",
    note: null,
    character: "Guideline-Whitemane",
    member_id: 4,
    member_name: "Quest Guide",
    officer: "Officername-Whitemane",
    item_name: null,
    response: null,
    voided: false,
  },
  {
    id: "ledger-3",
    at: inDays(-3),
    kind: "gp",
    amount: 100,
    decayed: 100,
    reason: "loot",
    note: null,
    character: "Guideline-Whitemane",
    member_id: 4,
    member_name: "Quest Guide",
    officer: "Officername-Whitemane",
    item_name: "Glory of the Defender",
    response: "ms",
    voided: false,
  },
  {
    id: "ledger-4",
    at: inDays(-20),
    kind: "gp",
    amount: -50,
    decayed: -38.3,
    reason: "adjust",
    note: "Attendance credit",
    character: null,
    member_id: 4,
    member_name: "Quest Guide",
    officer: "Officername-Whitemane",
    item_name: null,
    response: null,
    voided: false,
  },
  {
    id: "ledger-5",
    at: inDays(-3),
    kind: "gp",
    amount: 5,
    decayed: 5,
    reason: "loot",
    note: null,
    character: "Wanderer-Whitemane",
    member_id: 7,
    member_name: "Wanderer",
    officer: "Officername-Whitemane",
    item_name: "Cloak of Autumn's Child",
    response: "os",
    voided: false,
  },
  {
    id: "ledger-6",
    at: inDays(-10),
    kind: "gp",
    amount: 0,
    decayed: 0,
    reason: "loot",
    note: null,
    character: "Freshface-Whitemane",
    member_id: 9,
    member_name: "Freshface",
    officer: "Officername-Whitemane",
    item_name: "Signet of Unshakable Faith",
    response: "de",
    voided: true,
  },
  {
    id: "ledger-7",
    at: inDays(-6),
    kind: "ep",
    amount: 10,
    decayed: 7.65,
    reason: "boss_kill",
    note: null,
    character: "Strayalt-Whitemane",
    member_id: null,
    member_name: null,
    officer: "Officername-Whitemane",
    item_name: null,
    response: null,
    voided: false,
  },
];

export const EPGP_PROGRESSION: EpgpProgressionInstance[] = [
  {
    instance_id: 534,
    name: "Hyjal Summit",
    size: 20,
    encounters: [
      {
        encounter_id: 620,
        name: "Rage Winterchill",
        first_kill_at: inDays(-10),
        kills: 2,
        wipes: 3,
        last_attempt_at: inDays(-3),
      },
      {
        encounter_id: 652,
        name: "Anetheron",
        first_kill_at: null,
        kills: 0,
        wipes: 5,
        last_attempt_at: inDays(-3),
      },
    ],
  },
];

export const EPGP_CHARACTERS: EpgpCharacter[] = [
  {
    id: "char-1",
    name: "Wanderer",
    surname: "Goldleaf",
    class: "HUNTER",
    member_id: 7,
    member_name: "Wanderer",
    is_main: true,
    source: "claim",
    last_seen_at: inDays(-3),
  },
  {
    id: "char-2",
    name: "Strayalt",
    surname: "Oakheart",
    class: "MAGE",
    member_id: null,
    member_name: null,
    is_main: false,
    source: "import",
    last_seen_at: inDays(-3),
  },
];

export const EPGP_ROSTER: EpgpRosterMember[] = [
  { member_id: 4, name: "Quest Guide", raid_status: "raider", trial_started_at: null },
  { member_id: 7, name: "Wanderer", raid_status: "raider", trial_started_at: null },
  { member_id: 9, name: "Freshface", raid_status: "trial", trial_started_at: inDays(-5) },
];

export const EPGP_SYNC_TOKENS: EpgpSyncToken[] = [
  { id: "token-1", name: "Guide's laptop", created_at: inDays(-20), last_used_at: inDays(-2) },
];

export const MCP_TOKENS: McpToken[] = [
  { id: "mcp-token-1", name: "Guide's laptop", created_at: inDays(-10), last_used_at: inDays(-1) },
];

export const DEVICE_AUTH_USER_CODE = "ABCD-EFGH";

export const EPGP_DEVICE_AUTHORIZATION: EpgpDeviceAuthorizationStatus = {
  user_code: DEVICE_AUTH_USER_CODE,
  device_name: "Office PC",
  created_at: new Date().toISOString(),
  expires_at: new Date(Date.now() + 600_000).toISOString(),
  status: "pending",
};
export function epgpImportResult(): EpgpImportResult {
  return {
    recorder: "Guideline-Whitemane",
    sessions: { new: 1, updated: 0 },
    encounters: { new: 2, updated: 0 },
    loot: { new: 2, updated: 0, voided: 0 },
    awards: { new: 6, updated: 0, voided: 0 },
    unlinked_characters: ["Strayalt-Whitemane"],
    attendance: { event_id: EVENTS[0]!.id, marked: 18 },
    conflicts: [],
  };
}

// ——— Guild app v2 fixtures ———
export const GUILD_ROSTER: GuildRoster = {
  taken_at: inDays(0, 10),
  members: [
    {
      member_id: 4,
      name: "Quest Guide",
      rank: "Officer",
      raid_status: "raider",
      main: "Guideline-Whitemane",
      characters: [
        {
          name: "Guideline",
          class: "PALADIN",
          level: 60,
          zone: "Ironforge",
          last_seen_at: inDays(0, 9),
          is_main: true,
        },
        {
          name: "Guidealt",
          class: "ROGUE",
          level: 40,
          zone: "Stormwind City",
          last_seen_at: inDays(-2),
          is_main: false,
        },
      ],
    },
    {
      member_id: 7,
      name: "Wanderer",
      rank: "Member",
      raid_status: "raider",
      main: "Wanderer-Whitemane",
      characters: [
        {
          name: "Wanderer",
          class: "HUNTER",
          level: 60,
          zone: "Hyjal Summit",
          last_seen_at: inDays(0, 10),
          is_main: true,
        },
        { name: "Wanderalt", class: "MAGE", level: 22, zone: "Darnassus", last_seen_at: inDays(-5), is_main: false },
      ],
    },
    {
      member_id: 9,
      name: "Freshface",
      rank: "New Arrival",
      raid_status: "trial",
      main: "Freshface-Whitemane",
      characters: [
        { name: "Freshface", class: "ROGUE", level: 58, zone: "Orgrimmar", last_seen_at: inDays(-1), is_main: true },
      ],
    },
  ],
  unlinked: [{ name: "Driftwood", class: "WARLOCK", level: 35, rank: "Member", last_seen_at: inDays(-3) }],
};

const CRAFTER_RESULTS: GuildCrafterResult[] = [
  {
    recipe_id: 2662,
    recipe_name: "Copper Chain Pants",
    item_id: 2852,
    battlenet_recipe_id: 101,
    crafters: [
      {
        character: "Guideline-Whitemane",
        member_id: 4,
        member_name: "Quest Guide",
        profession: "Blacksmithing",
        skill: 150,
      },
    ],
  },
  {
    recipe_id: 3372,
    recipe_name: "Flask of the Titans",
    item_id: 13510,
    battlenet_recipe_id: null,
    crafters: [
      { character: "Wanderalt-Whitemane", member_id: 7, member_name: "Wanderer", profession: "Alchemy", skill: 275 },
    ],
  },
];

const CRAFTER_PROFESSIONS: GuildCrafterProfession[] = [
  { profession: "Blacksmithing", crafters: 1 },
  { profession: "Alchemy", crafters: 1 },
];

export const GUILD_CRAFTERS = { results: CRAFTER_RESULTS, professions: CRAFTER_PROFESSIONS };

// ——— Class/spec art (GET /api/game/classes, public): small icons the site draws next to class-colored names. ———
export const GAME_CLASSES: GameClass[] = [
  {
    class: "warrior",
    name: "Warrior",
    icon_url: null,
    specs: [
      { id: 71, name: "Arms", icon_url: null },
      { id: 72, name: "Fury", icon_url: null },
      { id: 73, name: "Protection", icon_url: null },
    ],
  },
  {
    class: "paladin",
    name: "Paladin",
    icon_url: null,
    specs: [
      { id: 65, name: "Holy", icon_url: null },
      { id: 66, name: "Protection", icon_url: null },
      { id: 70, name: "Retribution", icon_url: null },
    ],
  },
  {
    class: "hunter",
    name: "Hunter",
    icon_url: null,
    specs: [
      { id: 254, name: "Marksmanship", icon_url: null },
      { id: 255, name: "Survival", icon_url: null },
      { id: 253, name: "Beast Mastery", icon_url: null },
    ],
  },
  {
    class: "rogue",
    name: "Rogue",
    icon_url: null,
    specs: [
      { id: 259, name: "Assassination", icon_url: null },
      { id: 260, name: "Combat", icon_url: null },
      { id: 261, name: "Subtlety", icon_url: null },
    ],
  },
  {
    class: "priest",
    name: "Priest",
    icon_url: null,
    specs: [
      { id: 256, name: "Discipline", icon_url: null },
      { id: 257, name: "Holy", icon_url: null },
      { id: 258, name: "Shadow", icon_url: null },
    ],
  },
  {
    class: "shaman",
    name: "Shaman",
    icon_url: null,
    specs: [
      { id: 262, name: "Elemental", icon_url: null },
      { id: 263, name: "Enhancement", icon_url: null },
      { id: 264, name: "Restoration", icon_url: null },
    ],
  },
  {
    class: "mage",
    name: "Mage",
    icon_url: null,
    specs: [
      { id: 62, name: "Arcane", icon_url: null },
      { id: 63, name: "Fire", icon_url: null },
      { id: 64, name: "Frost", icon_url: null },
    ],
  },
  {
    class: "warlock",
    name: "Warlock",
    icon_url: null,
    specs: [
      { id: 265, name: "Affliction", icon_url: null },
      { id: 266, name: "Demonology", icon_url: null },
      { id: 267, name: "Destruction", icon_url: null },
    ],
  },
  {
    class: "druid",
    name: "Druid",
    icon_url: null,
    specs: [
      { id: 102, name: "Feral Combat", icon_url: null },
      { id: 573, name: "Balance", icon_url: null },
      { id: 105, name: "Restoration", icon_url: null },
    ],
  },
];

// ——— Professions and recipes (GET /api/professions/[/{id}], GET /api/recipes/{id}, public): the recipes room. ———
export const PROFESSIONS: Profession[] = [
  { id: 164, name: "Blacksmithing", type: "PRIMARY", icon_url: null, skill_tier_id: 2938 },
  { id: 171, name: "Alchemy", type: "PRIMARY", icon_url: null, skill_tier_id: 2940 },
];

export const PROFESSION_SKILL_TIERS: Record<number, ProfessionSkillTier> = {
  164: {
    profession_id: 164,
    profession_name: "Blacksmithing",
    categories: [
      {
        name: "Armor",
        recipes: [
          { id: 101, name: "Copper Chain Pants" },
          { id: 102, name: "Heavy Grinding Stone" },
        ],
      },
      { name: "Weapons", recipes: [{ id: 103, name: "Rough Sharpening Stone" }] },
    ],
  },
  171: {
    profession_id: 171,
    profession_name: "Alchemy",
    categories: [{ name: "Potions", recipes: [{ id: 104, name: "Minor Healing Potion" }] }],
  },
};

export const RECIPES: RecipeDetailInfo[] = [
  {
    recipe_id: 101,
    name: "Copper Chain Pants",
    description: "A sturdy set of copper chain leggings.",
    rank: null,
    profession: "Blacksmithing",
    icon_url: null,
    crafted_item: { item_id: 2852, name: "Copper Chain Pants", quality: "Common" },
    crafted_quantity: null,
    reagents: [
      { item_id: 2840, name: "Copper Bar", quantity: 6, quality: null },
      { item_id: 2841, name: "Tin Bar", quantity: 2, quality: null },
    ],
    crafters: [{ character: "Guideline-Whitemane", member_id: 4, member_name: "Quest Guide", skill: 150 }],
  },
  {
    recipe_id: 102,
    name: "Heavy Grinding Stone",
    description: null,
    rank: null,
    profession: "Blacksmithing",
    icon_url: null,
    crafted_item: null,
    crafted_quantity: null,
    reagents: [{ item_id: 2842, name: "Heavy Stone", quantity: 2, quality: null }],
    crafters: [],
  },
];

// ——— Tameable beasts (GET /api/beasts[?q=&family_id=&limit=], GET /api/beasts/{id}, GET /api/beasts/families):
// the Tameable beasts page's portrait grid. A handful of beasts across four families, enough to search and filter.
export const BEASTS: Beast[] = [
  { id: 416, name: "Ashamane", family_id: 2, family: "Cat", image_url: null, display_id: 2001 },
  { id: 417, name: "Barkskin Lynx", family_id: 2, family: "Cat", image_url: null, display_id: null },
  { id: 30, name: "Forest Spider", family_id: 1, family: "Spider", image_url: null, display_id: 382 },
  { id: 250063, name: "Grizzled Timbermaw Bear", family_id: 4, family: "Bear", image_url: null, display_id: 822 },
  { id: 729, name: "Silverback Patriarch", family_id: 4, family: "Bear", image_url: null, display_id: null },
  { id: 1234, name: "Winterspring Wolf", family_id: 3, family: "Wolf", image_url: null, display_id: 3003 },
];

export const BEAST_FAMILIES: BeastFamily[] = [
  { id: 4, name: "Bear", count: 2 },
  { id: 2, name: "Cat", count: 2 },
  { id: 1, name: "Spider", count: 1 },
  { id: 3, name: "Wolf", count: 1 },
];

export const GUILD_DIRECTORY: GuildDirectory = {
  characters: [
    {
      character: "Guideline-Whitemane",
      member_id: 4,
      member_name: "Quest Guide",
      professions: [
        { name: "Mining", skill: 300, max_skill: 300 },
        { name: "Blacksmithing", skill: 150, max_skill: 300 },
        { name: "Cooking", skill: 75, max_skill: 75 },
      ],
      level: 60,
      class: "PALADIN",
      race: "Human",
      spec: "Protection",
      item_level: 58.2,
      attunements: ["onyxia"],
      reputations: [{ faction_id: 529, standing: 6, value: 4200 }],
      cooldowns: [],
      freshness: { prof: inDays(-1), char: inDays(-1), cd: null, market: null, stock: null },
    },
    {
      character: "Wanderer-Whitemane",
      member_id: 7,
      member_name: "Wanderer",
      professions: [
        { name: "Herbalism", skill: 300, max_skill: 300 },
        { name: "Alchemy", skill: 275, max_skill: 300 },
        { name: "Fishing", skill: 150, max_skill: 300 },
      ],
      level: 60,
      class: "HUNTER",
      race: "Orc",
      spec: "Beast Mastery",
      item_level: 60.4,
      attunements: [],
      reputations: [],
      cooldowns: [],
      freshness: { prof: inDays(-1), char: inDays(-1), cd: null, market: null, stock: null },
    },
    {
      character: "Wanderalt-Whitemane",
      member_id: 7,
      member_name: "Wanderer",
      professions: [
        { name: "Mining", skill: 225, max_skill: 300 },
        { name: "Engineering", skill: 100, max_skill: 300 },
      ],
      level: 55,
      class: "HUNTER",
      race: "Orc",
      spec: "Marksmanship",
      item_level: 42.1,
      attunements: [],
      reputations: [],
      cooldowns: [],
      freshness: { prof: inDays(-2), char: inDays(-2), cd: null, market: null, stock: null },
    },
    {
      character: "Freshface-Whitemane",
      member_id: 9,
      member_name: "Freshface",
      professions: [
        { name: "Mining", skill: 180, max_skill: 300 },
        { name: "Skinning", skill: 300, max_skill: 300 },
        { name: "First Aid", skill: 225, max_skill: 300 },
      ],
      level: 58,
      class: "ROGUE",
      race: "Undead",
      spec: "Assassination",
      item_level: 44.0,
      attunements: [],
      reputations: [],
      cooldowns: [],
      freshness: { prof: inDays(-1), char: inDays(-1), cd: null, market: null, stock: null },
    },
    {
      character: "Strayalt-Whitemane",
      member_id: null,
      member_name: null,
      professions: [
        { name: "Tailoring", skill: 300, max_skill: 300 },
        { name: "Enchanting", skill: 120, max_skill: 300 },
        { name: "Cooking", skill: 300, max_skill: 300 },
      ],
      level: 60,
      class: "MAGE",
      race: "Gnome",
      spec: "Frost",
      item_level: 50.5,
      attunements: [],
      reputations: [],
      cooldowns: [],
      freshness: { prof: inDays(-3), char: inDays(-3), cd: null, market: null, stock: null },
    },
    {
      character: "Tank1-Whitemane",
      member_id: 4,
      member_name: "Quest Guide",
      professions: [
        { name: "Mining", skill: 300, max_skill: 300 },
        { name: "Blacksmithing", skill: 300, max_skill: 300 },
      ],
      level: 60,
      class: "WARRIOR",
      race: "Human",
      spec: "Protection",
      item_level: 61.0,
      attunements: ["onyxia", "molten_core"],
      reputations: [],
      cooldowns: [],
      freshness: { prof: inDays(-1), char: inDays(-1), cd: null, market: null, stock: null },
    },
    {
      character: "Ironhide-Whitemane",
      member_id: 15,
      member_name: "Ironhide",
      professions: [
        { name: "Mining", skill: 275, max_skill: 300 },
        { name: "Blacksmithing", skill: 275, max_skill: 300 },
      ],
      level: 60,
      class: "WARRIOR",
      race: "Dwarf",
      spec: "Fury",
      item_level: 56.8,
      attunements: [],
      reputations: [],
      cooldowns: [],
      freshness: { prof: inDays(-1), char: inDays(-1), cd: null, market: null, stock: null },
    },
    {
      character: "Rootmaster-Whitemane",
      member_id: 16,
      member_name: "Rootmaster",
      professions: [
        { name: "Mining", skill: 60, max_skill: 300 },
        { name: "Herbalism", skill: 275, max_skill: 300 },
        { name: "Fishing", skill: 300, max_skill: 300 },
      ],
      level: 59,
      class: "DRUID",
      race: "Tauren",
      spec: "Balance",
      item_level: 48.3,
      attunements: [],
      reputations: [],
      cooldowns: [],
      freshness: { prof: inDays(-2), char: inDays(-2), cd: null, market: null, stock: null },
    },
    {
      character: "Potionmaker-Whitemane",
      member_id: 17,
      member_name: "Potionmaker",
      professions: [
        { name: "Mining", skill: 30, max_skill: 300 },
        { name: "Alchemy", skill: 300, max_skill: 300 },
      ],
      level: 60,
      class: "SHAMAN",
      race: "Tauren",
      spec: "Restoration",
      item_level: 52.6,
      attunements: [],
      reputations: [],
      cooldowns: [],
      freshness: { prof: inDays(-1), char: inDays(-1), cd: null, market: null, stock: null },
    },
  ],
};

export const GUILD_MARKET: GuildMarket = {
  sell: [
    {
      character: "Wanderalt-Whitemane",
      member_name: "Wanderer",
      item_id: 13510,
      item_name: "Flask of the Titans",
      price: 120000,
      qty: 3,
      crafted: true,
    },
  ],
  buy: [
    {
      character: "Guideline-Whitemane",
      member_name: "Quest Guide",
      item_id: 2852,
      item_name: "Heavy Grinding Stone",
      price: 500,
    },
  ],
  requests: [],
};

export const GUILD_NEWS: GuildNewsItem[] = [
  {
    id: "n-1",
    at: inDays(-1),
    kind: "boss_kill",
    text: "Rage Winterchill defeated (Hyjal Summit)",
    character: "Guideline-Whitemane",
    item_id: null,
    quality: null,
  },
  {
    id: "n-2",
    at: inDays(-2),
    kind: "announcement",
    text: "Flasks for Friday please",
    character: null,
    item_id: null,
    quality: null,
  },
];

export const GUILD_OFFICERS: GuildOfficer[] = [
  {
    character: "Guideline-Whitemane",
    name: "Guideline Whitemane",
    rank: "Guild Master",
    rank_index: 0,
    class: "paladin",
    level: 60,
    online: true,
    last_seen_at: inDays(0, 9),
  },
  {
    character: "Wanderer-Whitemane",
    name: "Wanderer Whitemane",
    rank: "Officer",
    rank_index: 1,
    class: "hunter",
    level: 60,
    online: false,
    last_seen_at: inDays(0, 10),
  },
];

export const GUILD_BANK: GuildBankRow[] = [
  {
    id: "bank-1",
    at: inDays(-1),
    character: "Guideline-Whitemane",
    member_name: "Quest Guide",
    kind: "deposit",
    item_id: 2589,
    item_name: "Linen Cloth",
    count: 20,
    money: 0,
    tab: 1,
  },
  {
    id: "bank-2",
    at: inDays(-3),
    character: "Wanderer-Whitemane",
    member_name: "Wanderer",
    kind: "withdraw_money",
    item_id: null,
    item_name: null,
    count: null,
    money: 50000,
    tab: null,
  },
];

export const GUILD_BANK_CONTRIBUTORS: GuildBankContributors = {
  since: inDays(-21),
  rows: [
    {
      member_name: "Quest Guide",
      characters: ["guideline-whitemane", "guidealt-whitemane"],
      gold_in: 250000,
      gold_out: 0,
      repairs: 4550,
      items_in: 60,
      items_out: 0,
      item_value: 74000,
      last_at: inDays(-1),
      items: [
        { item_id: 14047, item_name: "Runecloth", given: 40, taken: 0 },
        { item_id: 2589, item_name: "Linen Cloth", given: 20, taken: 0 },
      ],
    },
    {
      member_name: null,
      characters: ["wanderer-whitemane"],
      gold_in: 0,
      gold_out: 50000,
      repairs: 0,
      items_in: 0,
      items_out: 12,
      item_value: 0,
      last_at: inDays(-3),
      items: [{ item_id: 2589, item_name: "Linen Cloth", given: 0, taken: 12 }],
    },
  ],
};

export const GUILD_ANNOUNCEMENTS: GuildAnnouncement[] = [
  {
    id: "ann-1",
    text: "Flasks for Friday please",
    author: "Quest Guide",
    at: inDays(-2),
    source: "game",
    posted_at: inDays(-2),
  },
];

export const EPGP_RECRUITS: EpgpRecruit[] = [
  {
    id: "recruit-1",
    character: "Hopeful-Whitemane",
    class: "MAGE",
    status: "trial",
    note: "Found in LFG, geared well",
    member_id: null,
    checklist: { talked: true, gear_check: true, first_raid: false, vouched: false },
    votes: [{ officer: "Quest Guide", vote: "yes", at: inDays(-4) }],
    at: inDays(-5),
    slug: "hopeful-whitemane",
    battlenet: {
      slug: "hopeful-whitemane",
      name: "Hopeful",
      surname: "Whitemane",
      level: 60,
      class: "mage",
      race: "Gnome",
      faction: "Alliance",
      guild_name: "Fuzion",
      guild_slug: "fuzion",
      in_roster: false,
      guild_rank: null,
      rank_name: null,
      item_level: 240,
      spec: "Frost",
      achievement_points: 1500,
      honorable_kills: 20,
      pvp_rank: 1,
      last_login_at: inDays(-1),
      profile_found: true,
      fetched_at: inDays(-1),
    },
  },
  {
    id: "recruit-2",
    character: "Greenleaf",
    class: "DRUID",
    status: "applicant",
    note: null,
    member_id: null,
    checklist: { talked: false, gear_check: false, first_raid: false, vouched: false },
    votes: [],
    at: inDays(-1),
    slug: null,
    battlenet: null,
  },
];

export const EPGP_MEMBER_NOTES: Record<number, EpgpMemberNote[]> = {
  7: [
    {
      id: "note-1",
      character: "Wanderer",
      note: "Prefers healing",
      officer: "Quest Guide",
      at: inDays(-6),
      voided: false,
    },
  ],
};

// Item catalog (GET /api/items[?...], GET /api/items/{id}): reuses item_ids already seen on the ledger, guild
// bank and market fixtures above, so an item's own page agrees with where else the site shows it.
export const ITEMS: Item[] = [
  {
    item_id: 30896,
    name: "Glory of the Defender",
    quality: "EPIC",
    quality_name: "Epic",
    item_class: "Armor",
    item_subclass: "Miscellaneous",
    inventory_type: "TRINKET",
    inventory_type_name: "Trinket",
    item_level: 232,
    required_level: 80,
    sell_price: 150000,
    is_equippable: true,
    icon_url: null,
    tooltip: ["Binds when picked up", "Unique", "+96 Stamina", "+64 Critical Strike", "Requires Level 80"],
    loot_price: { main_spec: 125, off_spec: 13, chase: 188 },
  },
  {
    item_id: 29179,
    name: "Cloak of Autumn's Child",
    quality: "RARE",
    quality_name: "Rare",
    item_class: "Armor",
    item_subclass: "Cloth",
    inventory_type: "CLOAK",
    inventory_type_name: "Back",
    item_level: 141,
    required_level: 70,
    sell_price: 42000,
    is_equippable: true,
    icon_url: null,
    tooltip: ["Binds when picked up", "+22 Intellect", "+18 Spirit", "Requires Level 70"],
    loot_price: { main_spec: 55, off_spec: 6, chase: 83 },
  },
  {
    item_id: 29176,
    name: "Signet of Unshakable Faith",
    quality: "UNCOMMON",
    quality_name: "Uncommon",
    item_class: "Miscellaneous",
    item_subclass: "Junk",
    inventory_type: "FINGER",
    inventory_type_name: "Finger",
    item_level: 128,
    required_level: 68,
    sell_price: 18000,
    is_equippable: true,
    icon_url: null,
    tooltip: ["Binds when picked up", "Unique", "+14 Stamina", "Requires Level 68"],
    loot_price: { main_spec: 55, off_spec: 6, chase: 83 },
  },
  {
    item_id: 13510,
    name: "Flask of the Titans",
    quality: "UNCOMMON",
    quality_name: "Uncommon",
    item_class: "Consumable",
    item_subclass: "Flask",
    inventory_type: "",
    inventory_type_name: "",
    item_level: 60,
    required_level: 55,
    sell_price: 2500,
    is_equippable: false,
    icon_url: null,
    tooltip: ["Use: Increases total health by 2000 for 2 hours.", "Requires Level 55"],
    loot_price: null,
  },
  {
    item_id: 2852,
    name: "Heavy Grinding Stone",
    quality: "COMMON",
    quality_name: "Common",
    item_class: "Trade Goods",
    item_subclass: "Materials",
    inventory_type: "",
    inventory_type_name: "",
    item_level: 1,
    required_level: 0,
    sell_price: 150,
    is_equippable: false,
    icon_url: null,
    tooltip: ['"Used by blacksmiths to sharpen weapons."'],
    loot_price: null,
  },
  {
    item_id: 2589,
    name: "Linen Cloth",
    quality: "COMMON",
    quality_name: "Common",
    item_class: "Trade Goods",
    item_subclass: "Cloth",
    inventory_type: "",
    inventory_type_name: "",
    item_level: 1,
    required_level: 0,
    sell_price: 25,
    is_equippable: false,
    icon_url: null,
    tooltip: ['"Harvested from Linen Cloth bolts."'],
    loot_price: null,
  },
  {
    item_id: 19019,
    name: "Thunderfury, Blessed Blade of the Windseeker",
    quality: "LEGENDARY",
    quality_name: "Legendary",
    item_class: "Weapon",
    item_subclass: "Sword",
    inventory_type: "WEAPON",
    inventory_type_name: "One-Hand",
    item_level: 80,
    required_level: 60,
    sell_price: 500000,
    is_equippable: true,
    icon_url: null,
    tooltip: ["Binds when picked up", "Unique", "+10 Agility", "+10 Stamina", "Requires Level 60"],
    loot_price: { main_spec: 300, off_spec: 30, chase: 300 },
  },
];

export function itemSearch(items: Item[], page: number): ItemSearch {
  const perPage = 2;
  const start = (page - 1) * perPage;
  return {
    page,
    page_count: Math.max(1, Math.ceil(items.length / perPage)),
    results: items.slice(start, start + perPage).map((item) => ({
      item_id: item.item_id,
      name: item.name,
      quality: item.quality,
      quality_name: item.quality_name,
      inventory_type: item.inventory_type,
      inventory_type_name: item.inventory_type_name,
      item_level: item.item_level,
      required_level: item.required_level,
    })),
  };
}

// ——— Auction house prices (GET /api/auctions/prices/{item_id}[?ids=], GET/POST/DELETE /api/me/auction-watches):
// faction-wide lowest prices for items already seen above (items, recipe reagents, guild market). Glory of the
// Defender (ITEMS[0]) is listed with a 14-day trend and two houses; Cloak of Autumn's Child (ITEMS[1]) is never
// listed, to exercise the "Not listed right now" state.
function auctionTrend(basePrice: number): ItemAuctionPrice["trend"] {
  return Array.from({ length: 14 }, (_, i) => ({
    day: inDays(-13 + i, 0).slice(0, 10),
    unit_price: basePrice + (i % 3) * 50,
  }));
}

function itemAuctionPrice(itemId: number, unitPrice: number | null): ItemAuctionPrice {
  if (unitPrice === null) {
    return { item_id: itemId, unit_price: null, quantity_total: 0, houses: [], trend: [], updated_at: null };
  }
  return {
    item_id: itemId,
    unit_price: unitPrice,
    quantity_total: 12,
    houses: [
      {
        house_id: 110,
        house_name: "Alliance Auction House",
        unit_price: unitPrice,
        quantity: 7,
        listings: 3,
        updated_at: inDays(0),
      },
      {
        house_id: 111,
        house_name: "Alliance Auction House",
        unit_price: unitPrice + 500,
        quantity: 5,
        listings: 2,
        updated_at: inDays(0),
      },
    ],
    trend: auctionTrend(unitPrice),
    updated_at: inDays(0),
  };
}

export const AUCTION_PRICES: Record<number, ItemAuctionPrice> = {
  [ITEMS[0]!.item_id]: itemAuctionPrice(ITEMS[0]!.item_id, 15000), // Glory of the Defender: 1g 50s
  [ITEMS[1]!.item_id]: itemAuctionPrice(ITEMS[1]!.item_id, null), // Cloak of Autumn's Child: not listed
  2840: itemAuctionPrice(2840, 100), // Copper Bar (recipe 101 reagent, priced)
  2841: itemAuctionPrice(2841, 150), // Tin Bar (recipe 101 reagent, priced \u2014 recipe 101 fully prices)
  2852: itemAuctionPrice(2852, 2000), // Heavy Grinding Stone (recipe 101's crafted item; also a guild market buy row)
  13510: itemAuctionPrice(13510, 50000), // Flask of the Titans (guild market sell row)
  // Recipe 102's reagent (2842, Heavy Stone) is intentionally left unpriced to exercise the missing-price state.
};

export function auctionPriceSummary(itemId: number): ItemPriceSummary {
  const price = AUCTION_PRICES[itemId];
  return price
    ? {
        item_id: itemId,
        unit_price: price.unit_price,
        quantity_total: price.quantity_total,
        updated_at: price.updated_at,
      }
    : { item_id: itemId, unit_price: null, quantity_total: 0, updated_at: null };
}

// The member's own watches (GET/POST/DELETE /api/me/auction-watches), mutated per test like the wishlist.
export const AUCTION_WATCHES: AuctionWatch[] = [
  {
    id: "watch-1",
    item_id: ITEMS[0]!.item_id,
    item_name: ITEMS[0]!.name,
    icon_url: null,
    max_unit_price: 20000,
    current_unit_price: 15000,
    created_at: inDays(-5),
    last_alerted_at: inDays(-1),
  },
];

// Item wishlist (GET/PUT/DELETE /api/me/wishlist[/{item_id}], GET /api/items/{item_id}/wishers): who wants
// ITEMS[0] (Glory of the Defender), highest priority first, reusing EPGP_STANDINGS' EP/GP so the numbers agree
// with the Ledger. The member's own wishlist starts empty; a test adds to it through the API.
export const ITEM_WISHERS: ItemWisher[] = [
  {
    member_id: 7,
    member_name: "Wanderer",
    note: "For my hunter off-spec",
    added_at: inDays(-2),
    ep: 120.0,
    gp: 150.0,
    pr: 0.8,
    trial: false,
  },
  {
    member_id: 9,
    member_name: "Freshface",
    note: null,
    added_at: inDays(-1),
    ep: 25.0,
    gp: 100.0,
    pr: 0.25,
    trial: true,
  },
];

// ——— Quests (GET /api/quests/areas[/{id}], GET /api/quests/{id}) ———
export const QUEST_AREAS: QuestArea[] = [
  {
    id: 15,
    name: "Dustwallow Marsh",
    quests: [
      { id: 1, title: "The Missing Diplomat" },
      { id: 2, title: "Brackenwall Village" },
    ],
  },
  { id: 1, name: "Dun Morogh", quests: [{ id: 3, title: "Rage Scar Hold" }] },
];

export const QUEST_AREA_SUMMARIES = QUEST_AREAS.map(({ id, name }) => ({ id, name }));

export const QUESTS: Quest[] = [
  {
    id: 1,
    title: "The Missing Diplomat",
    description: "Find the diplomat, {class}.",
    area: "Dustwallow Marsh",
    category: "Epic",
    type: "Elite",
    min_level: 20,
    max_level: 60,
    is_repeatable: false,
    is_daily: false,
    is_weekly: false,
    rewards: {
      experience: 550,
      money: 225,
      items: [{ item_id: 159, name: "Refreshing Spring Water" }],
      reputations: [{ faction: "Argent Dawn", value: 75 }],
    },
    requires: [],
    excludes: [],
    chain: [],
    leads_to: [{ id: 2, title: "Brackenwall Village" }],
  },
  {
    id: 2,
    title: "Brackenwall Village",
    description: null,
    area: "Dustwallow Marsh",
    category: null,
    type: null,
    min_level: null,
    max_level: null,
    is_repeatable: false,
    is_daily: false,
    is_weekly: false,
    rewards: { experience: null, money: null, items: [], reputations: [] },
    requires: [{ id: 1, title: "The Missing Diplomat", group: null }],
    excludes: [],
    chain: [{ id: 1, title: "The Missing Diplomat" }],
    leads_to: [],
  },
];

export const QUEST_SEARCH_RESULTS: QuestSearchResult[] = QUEST_AREAS.flatMap((area) =>
  area.quests.map((quest) => ({ id: quest.id, title: quest.title, area: area.name })),
);

// ——— Achievements (GET /api/achievements/categories[/{id}], GET /api/achievements/{id}) ———
export const ACHIEVEMENT_CATEGORIES: AchievementCategoryTree[] = [
  { id: 15568, name: "Classes", children: [{ id: 15587, name: "Alchemy" }] },
];

export const ACHIEVEMENT_CATEGORY_DETAIL: AchievementCategory = {
  id: 15587,
  name: "Alchemy",
  achievements: [{ id: 62012, name: "Journeyman Alchemist", points: 10, icon_url: null }],
};

export const ACHIEVEMENTS: Achievement[] = [
  {
    id: 62012,
    name: "Journeyman Alchemist",
    description: "Learn 150 alchemy recipes.",
    points: 10,
    icon_url: null,
    category: "Alchemy",
    reward_description: null,
    criteria: {
      description: null,
      amount: 0,
      children: [{ description: "Learn Alchemy recipes", amount: 150, children: [] }],
    },
  },
];

// ——— Characters (GET /api/characters/[?q=], GET /api/characters/{slug}, GET /api/characters/boards) ———
// Two roster members (one with a published Battle.net profile, one without) and one non-roster character found
// only by exact name and surname, so a test can exercise all three states.
export const CHARACTERS: CharacterSummary[] = [
  {
    slug: "nox-zul",
    name: "Nox",
    surname: "Zul",
    level: 60,
    class: "warrior",
    race: "Human",
    faction: "Alliance",
    guild_name: "SideQuest",
    guild_slug: "sidequest",
    in_roster: true,
    guild_rank: 0,
    rank_name: "Guild Master",
    item_level: 272,
    spec: "Protection",
    achievement_points: 4820,
    honorable_kills: 312,
    pvp_rank: 6,
    last_login_at: inDays(-1),
    profile_found: true,
    fetched_at: inDays(-1),
  },
  {
    slug: "mira-ashbrook",
    name: "Mira",
    surname: "Ashbrook",
    level: 58,
    class: "priest",
    race: "Night Elf",
    faction: "Alliance",
    guild_name: "SideQuest",
    guild_slug: "sidequest",
    in_roster: true,
    guild_rank: 2,
    rank_name: "Raider",
    item_level: null,
    spec: null,
    achievement_points: null,
    honorable_kills: null,
    pvp_rank: null,
    last_login_at: null,
    profile_found: false,
    fetched_at: inDays(-1),
  },
  {
    slug: "thal-windrunner",
    name: "Thal",
    surname: "Windrunner",
    level: 60,
    class: "hunter",
    race: "Dwarf",
    faction: "Alliance",
    guild_name: null,
    guild_slug: null,
    in_roster: false,
    guild_rank: null,
    rank_name: null,
    item_level: 265,
    spec: "Marksmanship",
    achievement_points: 3100,
    honorable_kills: 50,
    pvp_rank: 3,
    last_login_at: inDays(-5),
    profile_found: true,
    fetched_at: inDays(-5),
  },
];

// ——— Level milestones (GET /api/characters/milestones) ———
export const CHARACTER_MILESTONES: CharacterMilestone[] = [
  {
    id: "milestone-1",
    slug: "nox-zul",
    name: "Nox",
    surname: "Zul",
    class: "warrior",
    level: 60,
    reached_at: inDays(-1),
    posted_at: inDays(-1),
  },
  {
    id: "milestone-2",
    slug: "thal-windrunner",
    name: "Thal",
    surname: "Windrunner",
    class: "hunter",
    level: 40,
    reached_at: inDays(-6),
    posted_at: null,
  },
];

function characterSheet(overrides: Partial<CharacterPage["sheet"]> = {}): NonNullable<CharacterPage["sheet"]> {
  return {
    gear: [
      {
        slot: "HEAD",
        slot_name: "Head",
        item_id: 1001,
        name: "Lionheart Helm",
        quality: "EPIC",
        item_level: 78,
        enchantments: [],
      },
      {
        slot: "CHEST",
        slot_name: "Chest",
        item_id: 1002,
        name: "Breastplate of Valor",
        quality: "RARE",
        item_level: 70,
        enchantments: ["+8 Stamina"],
      },
    ],
    stats: [
      { label: "Health", value: "4820" },
      { label: "Armor", value: "3120" },
      { label: "Strength", value: "210" },
    ],
    talents: [
      { name: "Protection", points: 31 },
      { name: "Arms", points: 15 },
    ],
    professions: [
      { name: "Blacksmithing", skill: 300, max_skill: 300, recipes: 48 },
      { name: "Mining", skill: 300, max_skill: 300, recipes: 0 },
    ],
    reputations: [
      { faction: "Ironforge", standing: "Exalted", value: 42000, max: 42000 },
      { faction: "Argent Dawn", standing: "Honored", value: 18000, max: 21000 },
    ],
    recent_achievements: [{ id: ACHIEVEMENTS[0]!.id, name: "Onyxia's Downfall", completed_at: inDays(-3) }],
    hunter_pets: [],
    mounts: 12,
    pets: 5,
    toys: 3,
    quests_completed: 980,
    ...overrides,
  };
}

export const CHARACTER_PAGES: CharacterPage[] = [
  { ...CHARACTERS[0]!, sheet: characterSheet() },
  { ...CHARACTERS[1]!, sheet: null },
  {
    ...CHARACTERS[2]!,
    sheet: characterSheet({
      professions: [],
      reputations: [],
      recent_achievements: [],
      hunter_pets: [
        { name: "Boar", level: 60, creature: "Great Goretusk", creature_id: 547, active: true },
        { name: "Wolf", level: 58, creature: "Prowler", creature_id: 118, active: false },
      ],
      mounts: 2,
      pets: 0,
      toys: 0,
      quests_completed: null,
    }),
  },
];

// ——— 3D model (GET /api/characters/{slug}/model) ———
// An Undead male in leather with a dagger in each hand: the viewer's slots 21/22 hold the daggers.
export const CHARACTER_MODEL: CharacterModel = {
  model_id: 9,
  customizations: [
    { option_id: 58, choice_id: 918 },
    { option_id: 60, choice_id: 944 },
  ],
  items: [
    { slot: 5, display_id: 8071 },
    { slot: 21, display_id: 20326 },
    { slot: 22, display_id: 20595 },
  ],
};

// Honorable kills, PvP rank and the collection boards are left empty on purpose, to exercise a board's "No one
// yet" state.
export const HERO_BOARDS: HeroBoards = {
  item_level: CHARACTERS.filter((c) => c.in_roster && c.item_level !== null)
    .toSorted((a, b) => (b.item_level ?? 0) - (a.item_level ?? 0))
    .map((c) => ({ slug: c.slug, name: c.name, surname: c.surname, class: c.class, value: c.item_level ?? 0 })),
  honorable_kills: [],
  pvp_rank: [],
  achievement_points: CHARACTERS.filter((c) => c.in_roster && c.achievement_points !== null)
    .toSorted((a, b) => (b.achievement_points ?? 0) - (a.achievement_points ?? 0))
    .map((c) => ({ slug: c.slug, name: c.name, surname: c.surname, class: c.class, value: c.achievement_points ?? 0 })),
  mounts: [],
  pets: [],
  toys: [],
};

// ——— PvP: battleground match history and boards, built from the addon's recorded scoreboards ———
export const PVP_MATCHES: PvpMatchDetail[] = [
  {
    id: "aaaaaaaa-1111-4aaa-8aaa-aaaaaaaaaaaa",
    map: "Warsong Gulch",
    ended_at: inDays(-1),
    duration: 912,
    winner: "alliance",
    guild_faction: "alliance",
    won: true,
    guild_players: [CHARACTERS[0]!.name],
    recorded_by: `${CHARACTERS[0]!.name}-${CHARACTERS[0]!.surname}`,
    players: [
      {
        name: CHARACTERS[0]!.name,
        faction: "alliance",
        race: CHARACTERS[0]!.race,
        class: CHARACTERS[0]!.class,
        killing_blows: 5,
        honorable_kills: 18,
        deaths: 2,
        honor_gained: 210,
        damage_done: 62000,
        healing_done: 1400,
        guild_member: true,
        character_slug: CHARACTERS[0]!.slug,
      },
      {
        name: "Grimtusk",
        faction: "horde",
        race: "Orc",
        class: "warrior",
        killing_blows: 2,
        honorable_kills: 9,
        deaths: 4,
        honor_gained: 120,
        damage_done: 38000,
        healing_done: 0,
        guild_member: false,
        character_slug: null,
      },
    ],
  },
  {
    id: "bbbbbbbb-2222-4bbb-8bbb-bbbbbbbbbbbb",
    map: "Arathi Basin",
    ended_at: inDays(-2),
    duration: 1480,
    winner: "horde",
    guild_faction: "alliance",
    won: false,
    guild_players: [],
    recorded_by: "Someone-Whitemane",
    players: [],
  },
];

export function pvpMatchPage(matches: PvpMatchDetail[], page: number): PvpMatchPage {
  const perPage = 25;
  const start = (page - 1) * perPage;
  return {
    page,
    page_count: Math.max(1, Math.ceil(matches.length / perPage)),
    matches: matches.slice(start, start + perPage).map(({ players: _players, ...summary }) => summary),
  };
}

export const PVP_BOARDS: PvpBoards = {
  matches: PVP_MATCHES.length,
  guild_wins: 1,
  guild_losses: 1,
  wins: [{ name: CHARACTERS[0]!.name, class: CHARACTERS[0]!.class, character_slug: CHARACTERS[0]!.slug, value: 1 }],
  honorable_kills: [
    { name: CHARACTERS[0]!.name, class: CHARACTERS[0]!.class, character_slug: CHARACTERS[0]!.slug, value: 18 },
  ],
  killing_blows: [
    { name: CHARACTERS[0]!.name, class: CHARACTERS[0]!.class, character_slug: CHARACTERS[0]!.slug, value: 5 },
  ],
  honor_gained: [
    { name: CHARACTERS[0]!.name, class: CHARACTERS[0]!.class, character_slug: CHARACTERS[0]!.slug, value: 210 },
  ],
  damage_done: [
    { name: CHARACTERS[0]!.name, class: CHARACTERS[0]!.class, character_slug: CHARACTERS[0]!.slug, value: 62000 },
  ],
  healing_done: [],
};

// ——— Talents (GET /api/talents/{class}, GET /api/talent-builds?class=, GET/POST/DELETE /api/me/talent-builds[/{id}],
// PUT /api/talent-builds/{id}/pin). One class (druid) with two small trees, few enough nodes to spend and check by
// hand: Balance's row 2 (Moonglow) needs 5 points spent in row 1 first, and its Genesis needs Starlight Wrath maxed.
export const TALENTS_DRUID: ClassTalents = {
  class: "druid",
  max_points: 51,
  first_level: 10,
  trees: [
    {
      spec_id: 574,
      name: "Balance",
      icon_url: null,
      nodes: [
        {
          id: 1,
          row: 1,
          col: 1,
          max_rank: 5,
          talent_id: 100,
          name: "Starlight Wrath",
          requires: null,
          icon_url: null,
          ranks: [1, 2, 3, 4, 5].map((rank) => ({
            spell_id: 9100 + rank,
            description: `Reduces the cast time of Wrath and Starfire by ${rank}%.`,
          })),
        },
        {
          id: 2,
          row: 1,
          col: 2,
          max_rank: 1,
          talent_id: 101,
          name: "Nature's Grace",
          requires: null,
          icon_url: null,
          ranks: [
            { spell_id: 9110, description: "Your spell critical strikes reduce the cast time of your next spell." },
          ],
        },
        {
          id: 3,
          row: 1,
          col: 3,
          max_rank: 1,
          talent_id: 102,
          name: "Genesis",
          requires: 1,
          icon_url: null,
          ranks: [{ spell_id: 9120, description: "Increases the damage of your damage over time spells." }],
        },
        {
          id: 4,
          row: 2,
          col: 1,
          max_rank: 1,
          talent_id: 103,
          name: "Moonglow",
          requires: null,
          icon_url: null,
          ranks: [{ spell_id: 9130, description: "Reduces the mana cost of your Moonfire, Starfire and Wrath." }],
        },
      ],
    },
    {
      spec_id: 134,
      name: "Feral Combat",
      icon_url: null,
      nodes: [
        {
          id: 10,
          row: 1,
          col: 1,
          max_rank: 5,
          talent_id: 110,
          name: "Ferocity",
          requires: null,
          icon_url: null,
          ranks: [1, 2, 3, 4, 5].map((rank) => ({
            spell_id: 9210 + rank,
            description: `Reduces the cost of most Cat and Bear Form abilities by ${rank * 2}%.`,
          })),
        },
        {
          id: 11,
          row: 1,
          col: 2,
          max_rank: 1,
          talent_id: 111,
          name: "Feral Aggression",
          requires: null,
          icon_url: null,
          ranks: [{ spell_id: 9220, description: "Increases the attack power bonus of your Tiger's Fury." }],
        },
      ],
    },
  ],
};

export const TALENT_BUILDS: TalentBuild[] = [
  {
    id: "talent-build-1",
    class: "druid",
    name: "Starfire spam",
    code: "5-",
    note: "Maxes Starlight Wrath for raid night.",
    pinned: true,
    member_id: OFFICER.id,
    member_name: OFFICER.display_name,
    created_at: inDays(-6),
  },
];

// ——— Guild market report (GET /api/market/report?kind=daily|weekly): what to gather and craft for gold on
// the guild's one tracked auction house. Trimmed from a real daily report (house 111) kept for reference at
// /private/tmp/bk/market_daily.json: real items, prices, sale counts and recipes, with each section cut down
// to a handful of picks and trends trimmed to the last few days. Arcanite Bar and Mooncloth carry real
// cooldowns (transmutes); Engineering and Enchanting are left out to keep the fixture small.
function marketTrend(prices: number[]): { day: string; price: number }[] {
  return prices.map((price, i) => ({ day: `2026-11-${String(23 + i).padStart(2, "0")}`, price }));
}

const MARKET_GATHERING: MarketGatherSection[] = [
  {
    profession: "Herbalism",
    picks: [
      {
        item: { item_id: 13468, name: "Black Lotus", quality: "UNCOMMON" },
        price: 75400,
        stack_size: 1,
        stack_price: 75400,
        sold_per_day: 213.3,
        change_pct: -5.8,
        skill: 300,
        min_level: 50,
        max_level: 60,
        zones: [
          { name: "Burning Steppes", min_level: 50, max_level: 60 },
          { name: "Eastern Plaguelands", min_level: 55, max_level: 60 },
          { name: "Silithus", min_level: 55, max_level: 60 },
        ],
        trend: marketTrend([92581, 84749, 85219, 83920, 80026]),
      },
      {
        item: { item_id: 8845, name: "Ghost Mushroom", quality: "COMMON" },
        price: 3488,
        stack_size: 1,
        stack_price: 3488,
        sold_per_day: 1523.4,
        change_pct: -6.0,
        skill: 245,
        min_level: 40,
        max_level: 50,
        zones: [{ name: "The Hinterlands", min_level: 40, max_level: 50 }],
        trend: marketTrend([4946, 3872, 4534, 4086, 4052]),
      },
      {
        item: { item_id: 8846, name: "Gromsblood", quality: "COMMON" },
        price: 2203,
        stack_size: 1,
        stack_price: 2203,
        sold_per_day: 3846.6,
        change_pct: 3.3,
        skill: 250,
        min_level: 20,
        max_level: 55,
        zones: [
          { name: "Ashenvale", min_level: 20, max_level: 30 },
          { name: "Desolace", min_level: 30, max_level: 40 },
          { name: "Blasted Lands", min_level: 45, max_level: 55 },
        ],
        trend: marketTrend([2201, 2407, 2834, 2203, 2381]),
      },
      {
        item: { item_id: 8836, name: "Arthas' Tears", quality: "COMMON" },
        price: 2026,
        stack_size: 1,
        stack_price: 2026,
        sold_per_day: 1732.3,
        change_pct: -12.3,
        skill: 220,
        min_level: 45,
        max_level: 60,
        zones: [
          { name: "Western Plaguelands", min_level: 45, max_level: 55 },
          { name: "Felwood", min_level: 48, max_level: 55 },
          { name: "Eastern Plaguelands", min_level: 55, max_level: 60 },
        ],
        trend: marketTrend([2205, 2171, 2505, 2453, 2042]),
      },
      {
        item: { item_id: 13463, name: "Dreamfoil", quality: "COMMON" },
        price: 1667,
        stack_size: 1,
        stack_price: 1667,
        sold_per_day: 7551.1,
        change_pct: -2.0,
        skill: 270,
        min_level: 45,
        max_level: 60,
        zones: [
          { name: "Western Plaguelands", min_level: 45, max_level: 55 },
          { name: "Felwood", min_level: 48, max_level: 55 },
          { name: "Un'Goro Crater", min_level: 50, max_level: 55 },
        ],
        trend: marketTrend([2038, 1631, 1859, 2061, 1909]),
      },
      {
        item: { item_id: 13466, name: "Plaguebloom", quality: "COMMON" },
        price: 1555,
        stack_size: 1,
        stack_price: 1555,
        sold_per_day: 4051.4,
        change_pct: 8.6,
        skill: 285,
        min_level: 45,
        max_level: 60,
        zones: [
          { name: "Western Plaguelands", min_level: 45, max_level: 55 },
          { name: "Felwood", min_level: 48, max_level: 55 },
          { name: "Eastern Plaguelands", min_level: 55, max_level: 60 },
        ],
        trend: marketTrend([1675, 1746, 1737, 2263, 1891]),
      },
    ],
  },
  {
    profession: "Mining",
    picks: [
      {
        item: { item_id: 10620, name: "Thorium Ore", quality: "COMMON" },
        price: 2054,
        stack_size: 20,
        stack_price: 41080,
        sold_per_day: 12040.1,
        change_pct: -9.4,
        skill: 245,
        min_level: 50,
        max_level: 60,
        zones: [
          { name: "Un'Goro Crater", min_level: 50, max_level: 55 },
          { name: "Eastern Plaguelands", min_level: 55, max_level: 60 },
          { name: "Silithus", min_level: 55, max_level: 60 },
        ],
        trend: marketTrend([2304, 2038, 2522, 2186, 2033]),
      },
      {
        item: { item_id: 7911, name: "Truesilver Ore", quality: "UNCOMMON" },
        price: 1385,
        stack_size: 1,
        stack_price: 1385,
        sold_per_day: 2121.7,
        change_pct: -1.8,
        skill: 230,
        min_level: 35,
        max_level: 55,
        zones: [
          { name: "Badlands", min_level: 35, max_level: 45 },
          { name: "Tanaris", min_level: 40, max_level: 50 },
          { name: "The Hinterlands", min_level: 40, max_level: 50 },
        ],
        trend: marketTrend([1390, 1578, 1476, 1762, 1500]),
      },
      {
        item: { item_id: 11370, name: "Dark Iron Ore", quality: "COMMON" },
        price: 1094,
        stack_size: 1,
        stack_price: 1094,
        sold_per_day: 5295.2,
        change_pct: -9.1,
        skill: 230,
        min_level: 49,
        max_level: 56,
        zones: [{ name: "Blackrock Depths", min_level: 49, max_level: 56 }],
        trend: marketTrend([1237, 1070, 1216, 1289, 1115]),
      },
      {
        item: { item_id: 3858, name: "Mithril Ore", quality: "COMMON" },
        price: 1021,
        stack_size: 20,
        stack_price: 20420,
        sold_per_day: 14934.7,
        change_pct: -1.9,
        skill: 175,
        min_level: 35,
        max_level: 55,
        zones: [
          { name: "Badlands", min_level: 35, max_level: 45 },
          { name: "Tanaris", min_level: 40, max_level: 50 },
          { name: "The Hinterlands", min_level: 40, max_level: 50 },
        ],
        trend: marketTrend([1032, 992, 984, 1031, 992]),
      },
      {
        item: { item_id: 2776, name: "Gold Ore", quality: "UNCOMMON" },
        price: 955,
        stack_size: 1,
        stack_price: 955,
        sold_per_day: 3105.1,
        change_pct: 3.1,
        skill: 155,
        min_level: 30,
        max_level: 45,
        zones: [
          { name: "Arathi Highlands", min_level: 30, max_level: 40 },
          { name: "Badlands", min_level: 35, max_level: 45 },
          { name: "Swamp of Sorrows", min_level: 35, max_level: 45 },
        ],
        trend: marketTrend([1052, 958, 940, 1002, 1010]),
      },
      {
        item: { item_id: 2775, name: "Silver Ore", quality: "UNCOMMON" },
        price: 646,
        stack_size: 1,
        stack_price: 646,
        sold_per_day: 2662.7,
        change_pct: 8.3,
        skill: 75,
        min_level: 15,
        max_level: 35,
        zones: [
          { name: "Redridge Mountains", min_level: 15, max_level: 25 },
          { name: "Hillsbrad Foothills", min_level: 20, max_level: 30 },
          { name: "Wetlands", min_level: 20, max_level: 30 },
        ],
        trend: marketTrend([756, 630, 871, 655, 764]),
      },
    ],
  },
  {
    profession: "Skinning",
    picks: [
      {
        item: { item_id: 8170, name: "Rugged Leather", quality: "COMMON" },
        price: 1685,
        stack_size: 1,
        stack_price: 1685,
        sold_per_day: 16386.8,
        change_pct: -4.1,
        skill: 250,
        min_level: 40,
        max_level: 60,
        zones: [
          { name: "Tanaris", min_level: 40, max_level: 50 },
          { name: "Felwood", min_level: 48, max_level: 55 },
          { name: "Un'Goro Crater", min_level: 50, max_level: 55 },
        ],
        trend: marketTrend([1939, 1968, 1951, 1961, 1875]),
      },
      {
        item: { item_id: 4235, name: "Heavy Hide", quality: "COMMON" },
        price: 930,
        stack_size: 1,
        stack_price: 930,
        sold_per_day: 2167.0,
        change_pct: 9.9,
        skill: 150,
        min_level: 20,
        max_level: 45,
        zones: [
          { name: "Duskwood", min_level: 20, max_level: 30 },
          { name: "Hillsbrad Foothills", min_level: 20, max_level: 30 },
          { name: "Wetlands", min_level: 20, max_level: 30 },
        ],
        trend: marketTrend([976, 883, 1076, 1102, 1128]),
      },
      {
        item: { item_id: 4304, name: "Thick Leather", quality: "COMMON" },
        price: 582,
        stack_size: 1,
        stack_price: 582,
        sold_per_day: 26811.1,
        change_pct: -16.0,
        skill: 200,
        min_level: 30,
        max_level: 55,
        zones: [
          { name: "Stranglethorn Vale", min_level: 30, max_level: 45 },
          { name: "Feralas", min_level: 40, max_level: 50 },
          { name: "Tanaris", min_level: 40, max_level: 50 },
        ],
        trend: marketTrend([805, 715, 797, 801, 671]),
      },
      {
        item: { item_id: 8171, name: "Rugged Hide", quality: "COMMON" },
        price: 503,
        stack_size: 1,
        stack_price: 503,
        sold_per_day: 1219.9,
        change_pct: 25.3,
        skill: 250,
        min_level: 40,
        max_level: 60,
        zones: [
          { name: "Tanaris", min_level: 40, max_level: 50 },
          { name: "Felwood", min_level: 48, max_level: 55 },
          { name: "Un'Goro Crater", min_level: 50, max_level: 55 },
        ],
        trend: marketTrend([538, 517, 556, 522, 664]),
      },
      {
        item: { item_id: 8169, name: "Thick Hide", quality: "COMMON" },
        price: 500,
        stack_size: 1,
        stack_price: 500,
        sold_per_day: 2272.1,
        change_pct: -3.7,
        skill: 200,
        min_level: 30,
        max_level: 55,
        zones: [
          { name: "Stranglethorn Vale", min_level: 30, max_level: 45 },
          { name: "Feralas", min_level: 40, max_level: 50 },
          { name: "Tanaris", min_level: 40, max_level: 50 },
        ],
        trend: marketTrend([682, 597, 528, 535, 545]),
      },
    ],
  },
  {
    profession: "Fishing",
    picks: [
      {
        item: { item_id: 13889, name: "Raw Whitescale Salmon", quality: "COMMON" },
        price: 280,
        stack_size: 1,
        stack_price: 280,
        sold_per_day: 5147.3,
        change_pct: 11.2,
        skill: 275,
        min_level: 40,
        max_level: 60,
        zones: [
          { name: "Feralas", min_level: 40, max_level: 50 },
          { name: "Burning Steppes", min_level: 50, max_level: 60 },
          { name: "Eastern Plaguelands", min_level: 55, max_level: 60 },
        ],
        trend: marketTrend([449, 330, 294, 627, 433]),
      },
      {
        item: { item_id: 13760, name: "Raw Sunscale Salmon", quality: "COMMON" },
        price: 180,
        stack_size: 1,
        stack_price: 180,
        sold_per_day: 5505.9,
        change_pct: -7.2,
        skill: 205,
        min_level: 40,
        max_level: 60,
        zones: [
          { name: "Feralas", min_level: 40, max_level: 50 },
          { name: "Azshara", min_level: 42, max_level: 55 },
          { name: "Un'Goro Crater", min_level: 50, max_level: 55 },
        ],
        trend: marketTrend([281, 213, 158, 257, 218]),
      },
      {
        item: { item_id: 13422, name: "Stonescale Eel", quality: "COMMON" },
        price: 165,
        stack_size: 1,
        stack_price: 165,
        sold_per_day: 15876.0,
        change_pct: -6.7,
        skill: 205,
        min_level: 30,
        max_level: 55,
        zones: [
          { name: "Stranglethorn Vale", min_level: 30, max_level: 45 },
          { name: "Feralas", min_level: 40, max_level: 50 },
          { name: "Tanaris", min_level: 40, max_level: 50 },
        ],
        trend: marketTrend([163, 185, 208, 175, 168]),
      },
      {
        item: { item_id: 13759, name: "Raw Nightfin Snapper", quality: "COMMON" },
        price: 100,
        stack_size: 1,
        stack_price: 100,
        sold_per_day: 3853.6,
        change_pct: -30.8,
        skill: 205,
        min_level: 40,
        max_level: 60,
        zones: [
          { name: "Feralas", min_level: 40, max_level: 50 },
          { name: "Azshara", min_level: 42, max_level: 55 },
          { name: "Felwood", min_level: 48, max_level: 55 },
        ],
        trend: marketTrend([216, 238, 427, 211, 157]),
      },
      {
        item: { item_id: 8365, name: "Raw Mithril Head Trout", quality: "COMMON" },
        price: 86,
        stack_size: 1,
        stack_price: 86,
        sold_per_day: 8283.3,
        change_pct: 35.5,
        skill: 150,
        min_level: 30,
        max_level: 45,
        zones: [
          { name: "Arathi Highlands", min_level: 30, max_level: 40 },
          { name: "Stranglethorn Vale", min_level: 30, max_level: 45 },
          { name: "Dustwallow Marsh", min_level: 35, max_level: 45 },
        ],
        trend: marketTrend([74, 78, 71, 90, 103]),
      },
    ],
  },
  {
    profession: "Cloth",
    picks: [
      {
        item: { item_id: 14256, name: "Felcloth", quality: "COMMON" },
        price: 5118,
        stack_size: 1,
        stack_price: 5118,
        sold_per_day: 1541.2,
        change_pct: -8.5,
        skill: 0,
        min_level: 42,
        max_level: 60,
        zones: [
          { name: "Azshara", min_level: 42, max_level: 55 },
          { name: "Blasted Lands", min_level: 45, max_level: 55 },
          { name: "Felwood", min_level: 48, max_level: 55 },
        ],
        trend: marketTrend([5096, 5975, 5957, 5470, 5226]),
      },
      {
        item: { item_id: 4338, name: "Mageweave Cloth", quality: "COMMON" },
        price: 484,
        stack_size: 1,
        stack_price: 484,
        sold_per_day: 26640.6,
        change_pct: 1.0,
        skill: 0,
        min_level: 30,
        max_level: 50,
        zones: [
          { name: "Arathi Highlands", min_level: 30, max_level: 40 },
          { name: "Desolace", min_level: 30, max_level: 40 },
          { name: "Badlands", min_level: 35, max_level: 45 },
        ],
        trend: marketTrend([540, 535, 526, 542, 543]),
      },
      {
        item: { item_id: 4306, name: "Silk Cloth", quality: "COMMON" },
        price: 190,
        stack_size: 20,
        stack_price: 3800,
        sold_per_day: 34744.9,
        change_pct: 0.0,
        skill: 0,
        min_level: 20,
        max_level: 45,
        zones: [
          { name: "Duskwood", min_level: 20, max_level: 30 },
          { name: "Hillsbrad Foothills", min_level: 20, max_level: 30 },
          { name: "Arathi Highlands", min_level: 30, max_level: 40 },
        ],
        trend: marketTrend([205, 204, 205, 208, 205]),
      },
      {
        item: { item_id: 2592, name: "Wool Cloth", quality: "COMMON" },
        price: 124,
        stack_size: 1,
        stack_price: 124,
        sold_per_day: 26107.8,
        change_pct: -1.4,
        skill: 0,
        min_level: 10,
        max_level: 30,
        zones: [
          { name: "Loch Modan", min_level: 10, max_level: 20 },
          { name: "Westfall", min_level: 10, max_level: 20 },
          { name: "Redridge Mountains", min_level: 15, max_level: 25 },
        ],
        trend: marketTrend([135, 140, 158, 142, 139]),
      },
      {
        item: { item_id: 14047, name: "Runecloth", quality: "COMMON" },
        price: 112,
        stack_size: 20,
        stack_price: 2240,
        sold_per_day: 40775.4,
        change_pct: -0.4,
        skill: 0,
        min_level: 40,
        max_level: 60,
        zones: [
          { name: "Searing Gorge", min_level: 40, max_level: 45 },
          { name: "Western Plaguelands", min_level: 45, max_level: 55 },
          { name: "Burning Steppes", min_level: 50, max_level: 60 },
        ],
        trend: marketTrend([545, 537, 573, 535, 539]),
      },
    ],
  },
];

const MARKET_CRAFTING: MarketCraftSection[] = [
  {
    profession: "Alchemy",
    picks: [
      {
        recipe_id: 9840,
        recipe_name: "Transmute: Arcanite",
        item: { item_id: 12360, name: "Arcanite Bar", quality: "UNCOMMON" },
        makes: 1.0,
        price: 336683,
        mats_cost: 142585,
        profit: 177263,
        margin_pct: 124.3,
        sold_per_day: 220.9,
        cooldown_hours: 48,
        change_pct: -11.1,
        reagents: [
          {
            item: { item_id: 12359, name: "Thorium Bar", quality: "COMMON" },
            quantity: 1,
            unit_price: 2495,
            from_vendor: false,
          },
          {
            item: { item_id: 12363, name: "Arcane Crystal", quality: "UNCOMMON" },
            quantity: 1,
            unit_price: 140090,
            from_vendor: false,
          },
        ],
        trend: marketTrend([388224, 370594, 342329, 326110, 316835]),
      },
      {
        recipe_id: 9978,
        recipe_name: "Flask of the Titans",
        item: { item_id: 13510, name: "Flask of the Titans", quality: "COMMON" },
        makes: 1.0,
        price: 195950,
        mats_cost: 143770,
        profit: 42382,
        margin_pct: 29.5,
        sold_per_day: 28.2,
        cooldown_hours: null,
        change_pct: -15.4,
        reagents: [
          {
            item: { item_id: 8846, name: "Gromsblood", quality: "COMMON" },
            quantity: 30,
            unit_price: 2203,
            from_vendor: false,
          },
          {
            item: { item_id: 8925, name: "Crystal Vial", quality: "COMMON" },
            quantity: 1,
            unit_price: 500,
            from_vendor: true,
          },
          {
            item: { item_id: 13423, name: "Stonescale Oil", quality: "COMMON" },
            quantity: 10,
            unit_price: 178,
            from_vendor: false,
          },
          {
            item: { item_id: 13468, name: "Black Lotus", quality: "UNCOMMON" },
            quantity: 1,
            unit_price: 75400,
            from_vendor: false,
          },
        ],
        trend: marketTrend([245607, 243051, 229832, 200032, 199997]),
      },
      {
        recipe_id: 9947,
        recipe_name: "Transmute: Undeath to Water",
        item: { item_id: 7080, name: "Essence of Water", quality: "UNCOMMON" },
        makes: 1.0,
        price: 49506,
        mats_cost: 1971,
        profit: 45059,
        margin_pct: 2286.1,
        sold_per_day: 545.8,
        cooldown_hours: 24,
        change_pct: 21.4,
        reagents: [
          {
            item: { item_id: 12808, name: "Essence of Undeath", quality: "UNCOMMON" },
            quantity: 1,
            unit_price: 1971,
            from_vendor: false,
          },
        ],
        trend: marketTrend([45934, 44454, 50774, 66066, 58715]),
      },
      {
        recipe_id: 9980,
        recipe_name: "Flask of Supreme Power",
        item: { item_id: 13512, name: "Flask of Supreme Power", quality: "COMMON" },
        makes: 1.0,
        price: 169550,
        mats_cost: 143590,
        profit: 17482,
        margin_pct: 12.2,
        sold_per_day: 78.1,
        cooldown_hours: null,
        change_pct: -10.6,
        reagents: [
          {
            item: { item_id: 8925, name: "Crystal Vial", quality: "COMMON" },
            quantity: 1,
            unit_price: 500,
            from_vendor: true,
          },
          {
            item: { item_id: 13463, name: "Dreamfoil", quality: "COMMON" },
            quantity: 30,
            unit_price: 1800,
            from_vendor: false,
          },
          {
            item: { item_id: 13465, name: "Mountain Silversage", quality: "COMMON" },
            quantity: 10,
            unit_price: 1369,
            from_vendor: false,
          },
          {
            item: { item_id: 13468, name: "Black Lotus", quality: "UNCOMMON" },
            quantity: 1,
            unit_price: 75400,
            from_vendor: false,
          },
        ],
        trend: marketTrend([224504, 192704, 224608, 199691, 189622]),
      },
    ],
  },
  {
    profession: "Blacksmithing",
    picks: [
      {
        recipe_id: 54811,
        recipe_name: "Stalwart Helm",
        item: { item_id: 250599, name: "Stalwart Helm", quality: "EPIC" },
        makes: 1.0,
        price: 5599999,
        mats_cost: 4040442,
        profit: 1279557,
        margin_pct: 31.7,
        sold_per_day: 1.7,
        cooldown_hours: null,
        change_pct: -13.3,
        reagents: [
          {
            item: { item_id: 7910, name: "Star Ruby", quality: "UNCOMMON" },
            quantity: 10,
            unit_price: 5299,
            from_vendor: false,
          },
          {
            item: { item_id: 7971, name: "Black Pearl", quality: "UNCOMMON" },
            quantity: 20,
            unit_price: 1113,
            from_vendor: false,
          },
          {
            item: { item_id: 12359, name: "Thorium Bar", quality: "COMMON" },
            quantity: 80,
            unit_price: 2495,
            from_vendor: false,
          },
          {
            item: { item_id: 12800, name: "Azerothian Diamond", quality: "UNCOMMON" },
            quantity: 4,
            unit_price: 11398,
            from_vendor: false,
          },
          {
            item: { item_id: 251290, name: "Legionite Bar", quality: "UNCOMMON" },
            quantity: 12,
            unit_price: 310000,
            from_vendor: false,
          },
        ],
        trend: marketTrend([6110000, 7190476, 7068266, 6099933, 5713154]),
      },
      {
        recipe_id: 13844,
        recipe_name: "Sageblade",
        item: { item_id: 22383, name: "Sageblade", quality: "EPIC" },
        makes: 1.0,
        price: 6980000,
        mats_cost: 5495012,
        profit: 1135988,
        margin_pct: 20.7,
        sold_per_day: 1.3,
        cooldown_hours: null,
        change_pct: -19.5,
        reagents: [
          {
            item: { item_id: 12360, name: "Arcanite Bar", quality: "UNCOMMON" },
            quantity: 12,
            unit_price: 339988,
            from_vendor: false,
          },
          {
            item: { item_id: 12810, name: "Enchanted Leather", quality: "COMMON" },
            quantity: 4,
            unit_price: 14015,
            from_vendor: false,
          },
          {
            item: { item_id: 13512, name: "Flask of Supreme Power", quality: "COMMON" },
            quantity: 2,
            unit_price: 169550,
            from_vendor: false,
          },
          {
            item: { item_id: 20725, name: "Nexus Crystal", quality: "EPIC" },
            quantity: 2,
            unit_price: 509998,
            from_vendor: false,
          },
        ],
        trend: marketTrend([10006500, 9856429, 6971667, 6966666, 6774999]),
      },
      {
        recipe_id: 9331,
        recipe_name: "Lionheart Helm",
        item: { item_id: 12640, name: "Lionheart Helm", quality: "EPIC" },
        makes: 1.0,
        price: 5499997,
        mats_cost: 4624458,
        profit: 600539,
        margin_pct: 13.0,
        sold_per_day: 2.0,
        cooldown_hours: null,
        change_pct: -14.5,
        reagents: [
          {
            item: { item_id: 8146, name: "Wicked Claw", quality: "COMMON" },
            quantity: 40,
            unit_price: 498,
            from_vendor: false,
          },
          {
            item: { item_id: 12359, name: "Thorium Bar", quality: "COMMON" },
            quantity: 80,
            unit_price: 2495,
            from_vendor: false,
          },
          {
            item: { item_id: 12360, name: "Arcanite Bar", quality: "UNCOMMON" },
            quantity: 12,
            unit_price: 339988,
            from_vendor: false,
          },
          {
            item: { item_id: 12361, name: "Blue Sapphire", quality: "UNCOMMON" },
            quantity: 10,
            unit_price: 27949,
            from_vendor: false,
          },
          {
            item: { item_id: 12800, name: "Azerothian Diamond", quality: "UNCOMMON" },
            quantity: 4,
            unit_price: 11398,
            from_vendor: false,
          },
        ],
        trend: marketTrend([7947507, 6791815, 6316654, 6389781, 5635917]),
      },
      {
        recipe_id: 8218,
        recipe_name: "Dark Iron Pulverizer",
        item: { item_id: 11608, name: "Dark Iron Pulverizer", quality: "RARE" },
        makes: 1.0,
        price: 467667,
        mats_cost: 236964,
        profit: 207319,
        margin_pct: 87.5,
        sold_per_day: 1.6,
        cooldown_hours: null,
        change_pct: 43.8,
        reagents: [
          {
            item: { item_id: 7077, name: "Heart of Fire", quality: "COMMON" },
            quantity: 4,
            unit_price: 7500,
            from_vendor: false,
          },
          {
            item: { item_id: 11371, name: "Dark Iron Bar", quality: "COMMON" },
            quantity: 18,
            unit_price: 11498,
            from_vendor: false,
          },
        ],
        trend: marketTrend([471858, 443304, 447033, 458700, 651168]),
      },
    ],
  },
  {
    profession: "Leatherworking",
    picks: [
      {
        recipe_id: 12698,
        recipe_name: "Timbermaw Brawlers",
        item: { item_id: 19049, name: "Timbermaw Brawlers", quality: "RARE" },
        makes: 1.0,
        price: 1280455,
        mats_cost: 673222,
        profit: 543210,
        margin_pct: 80.7,
        sold_per_day: 4.1,
        cooldown_hours: null,
        change_pct: -2.6,
        reagents: [
          {
            item: { item_id: 12803, name: "Living Essence", quality: "UNCOMMON" },
            quantity: 6,
            unit_price: 3644,
            from_vendor: false,
          },
          {
            item: { item_id: 12804, name: "Powerful Mojo", quality: "COMMON" },
            quantity: 6,
            unit_price: 19999,
            from_vendor: false,
          },
          {
            item: { item_id: 12810, name: "Enchanted Leather", quality: "COMMON" },
            quantity: 8,
            unit_price: 14015,
            from_vendor: false,
          },
          {
            item: { item_id: 14227, name: "Ironweb Spider Silk", quality: "COMMON" },
            quantity: 2,
            unit_price: 8435,
            from_vendor: false,
          },
          {
            item: { item_id: 15407, name: "Cured Rugged Hide", quality: "COMMON" },
            quantity: 2,
            unit_price: 201187,
            from_vendor: false,
          },
        ],
        trend: marketTrend([1300000, 1300000, 1300000, 1301133, 1266600]),
      },
      {
        recipe_id: 12355,
        recipe_name: "Hide of the Wild",
        item: { item_id: 18510, name: "Hide of the Wild", quality: "EPIC" },
        makes: 1.0,
        price: 1979990,
        mats_cost: 1345003,
        profit: 535987,
        margin_pct: 39.9,
        sold_per_day: 3.4,
        cooldown_hours: null,
        change_pct: -12.5,
        reagents: [
          {
            item: { item_id: 7080, name: "Essence of Water", quality: "UNCOMMON" },
            quantity: 10,
            unit_price: 57490,
            from_vendor: false,
          },
          {
            item: { item_id: 8170, name: "Rugged Leather", quality: "COMMON" },
            quantity: 30,
            unit_price: 1685,
            from_vendor: false,
          },
          {
            item: { item_id: 12803, name: "Living Essence", quality: "UNCOMMON" },
            quantity: 12,
            unit_price: 3644,
            from_vendor: false,
          },
          {
            item: { item_id: 14341, name: "Rune Thread", quality: "COMMON" },
            quantity: 8,
            unit_price: 4735,
            from_vendor: false,
          },
          {
            item: { item_id: 15407, name: "Cured Rugged Hide", quality: "COMMON" },
            quantity: 3,
            unit_price: 201187,
            from_vendor: false,
          },
          {
            item: { item_id: 18512, name: "Larval Acid", quality: "COMMON" },
            quantity: 8,
            unit_price: 4298,
            from_vendor: false,
          },
        ],
        trend: marketTrend([2550000, 2420455, 2369950, 2126667, 2094771]),
      },
      {
        recipe_id: 55075,
        recipe_name: "Timbermaw Tunic",
        item: { item_id: 252484, name: "Timbermaw Tunic", quality: "EPIC" },
        makes: 1.0,
        price: 1899988,
        mats_cost: 1441848,
        profit: 363140,
        margin_pct: 25.2,
        sold_per_day: 5.6,
        cooldown_hours: null,
        change_pct: -17.3,
        reagents: [
          {
            item: { item_id: 12803, name: "Living Essence", quality: "UNCOMMON" },
            quantity: 20,
            unit_price: 3644,
            from_vendor: false,
          },
          {
            item: { item_id: 12804, name: "Powerful Mojo", quality: "COMMON" },
            quantity: 20,
            unit_price: 19999,
            from_vendor: false,
          },
          {
            item: { item_id: 12810, name: "Enchanted Leather", quality: "COMMON" },
            quantity: 6,
            unit_price: 14015,
            from_vendor: false,
          },
          {
            item: { item_id: 14341, name: "Rune Thread", quality: "COMMON" },
            quantity: 10,
            unit_price: 4735,
            from_vendor: false,
          },
          {
            item: { item_id: 15407, name: "Cured Rugged Hide", quality: "COMMON" },
            quantity: 4,
            unit_price: 201187,
            from_vendor: false,
          },
          {
            item: { item_id: 248825, name: "Fel Leather", quality: "COMMON" },
            quantity: 20,
            unit_price: 863,
            from_vendor: false,
          },
          {
            item: { item_id: 249429, name: "Pristine Scale", quality: "UNCOMMON" },
            quantity: 10,
            unit_price: 1554,
            from_vendor: false,
          },
        ],
        trend: marketTrend([2306579, 2468329, 2260677, 1866648, 1888522]),
      },
      {
        recipe_id: 13416,
        recipe_name: "Stormshroud Gloves",
        item: { item_id: 21278, name: "Stormshroud Gloves", quality: "RARE" },
        makes: 1.0,
        price: 1486965,
        mats_cost: 819686,
        profit: 592930,
        margin_pct: 72.3,
        sold_per_day: 2.8,
        cooldown_hours: null,
        change_pct: 3.9,
        reagents: [
          {
            item: { item_id: 7080, name: "Essence of Water", quality: "UNCOMMON" },
            quantity: 4,
            unit_price: 57490,
            from_vendor: false,
          },
          {
            item: { item_id: 7082, name: "Essence of Air", quality: "UNCOMMON" },
            quantity: 4,
            unit_price: 21598,
            from_vendor: false,
          },
          {
            item: { item_id: 12810, name: "Enchanted Leather", quality: "COMMON" },
            quantity: 6,
            unit_price: 14015,
            from_vendor: false,
          },
          {
            item: { item_id: 14227, name: "Ironweb Spider Silk", quality: "COMMON" },
            quantity: 2,
            unit_price: 8435,
            from_vendor: false,
          },
          {
            item: { item_id: 15407, name: "Cured Rugged Hide", quality: "COMMON" },
            quantity: 2,
            unit_price: 201187,
            from_vendor: false,
          },
        ],
        trend: marketTrend([1624711, 1469244, 1413636, 1423636, 1503560]),
      },
    ],
  },
  {
    profession: "Tailoring",
    picks: [
      {
        recipe_id: 13398,
        recipe_name: "Felcloth Bag",
        item: { item_id: 21341, name: "Felcloth Bag", quality: "RARE" },
        makes: 1.0,
        price: 290328,
        mats_cost: 211596,
        profit: 64215,
        margin_pct: 30.3,
        sold_per_day: 6.6,
        cooldown_hours: null,
        change_pct: 0.0,
        reagents: [
          {
            item: { item_id: 12810, name: "Enchanted Leather", quality: "COMMON" },
            quantity: 6,
            unit_price: 14015,
            from_vendor: false,
          },
          {
            item: { item_id: 14227, name: "Ironweb Spider Silk", quality: "COMMON" },
            quantity: 4,
            unit_price: 8435,
            from_vendor: false,
          },
          {
            item: { item_id: 14256, name: "Felcloth", quality: "COMMON" },
            quantity: 12,
            unit_price: 5325,
            from_vendor: false,
          },
          {
            item: { item_id: 20520, name: "Dark Rune", quality: "UNCOMMON" },
            quantity: 2,
            unit_price: 14933,
            from_vendor: false,
          },
        ],
        trend: marketTrend([297357, 272357, 420050, 328317, 312955]),
      },
      {
        recipe_id: 10423,
        recipe_name: "Robe of Winter Night",
        item: { item_id: 14136, name: "Robe of Winter Night", quality: "RARE" },
        makes: 1.0,
        price: 409365,
        mats_cost: 335569,
        profit: 53327,
        margin_pct: 15.9,
        sold_per_day: 10.3,
        cooldown_hours: null,
        change_pct: 4.0,
        reagents: [
          {
            item: { item_id: 7080, name: "Essence of Water", quality: "UNCOMMON" },
            quantity: 4,
            unit_price: 57490,
            from_vendor: false,
          },
          {
            item: { item_id: 12808, name: "Essence of Undeath", quality: "UNCOMMON" },
            quantity: 4,
            unit_price: 1971,
            from_vendor: false,
          },
          {
            item: { item_id: 14048, name: "Bolt of Runecloth", quality: "COMMON" },
            quantity: 10,
            unit_price: 2909,
            from_vendor: false,
          },
          {
            item: { item_id: 14256, name: "Felcloth", quality: "COMMON" },
            quantity: 12,
            unit_price: 5325,
            from_vendor: false,
          },
          {
            item: { item_id: 14341, name: "Rune Thread", quality: "COMMON" },
            quantity: 1,
            unit_price: 4735,
            from_vendor: false,
          },
        ],
        trend: marketTrend([429945, 396282, 505050, 496683, 481818]),
      },
      {
        recipe_id: 12688,
        recipe_name: "Wisdom of the Timbermaw",
        item: { item_id: 19047, name: "Wisdom of the Timbermaw", quality: "RARE" },
        makes: 1.0,
        price: 279762,
        mats_cost: 214574,
        profit: 51199,
        margin_pct: 23.9,
        sold_per_day: 13.5,
        cooldown_hours: null,
        change_pct: 8.3,
        reagents: [
          {
            item: { item_id: 7076, name: "Essence of Earth", quality: "UNCOMMON" },
            quantity: 3,
            unit_price: 54500,
            from_vendor: false,
          },
          {
            item: { item_id: 12803, name: "Living Essence", quality: "UNCOMMON" },
            quantity: 3,
            unit_price: 3644,
            from_vendor: false,
          },
          {
            item: { item_id: 14048, name: "Bolt of Runecloth", quality: "COMMON" },
            quantity: 8,
            unit_price: 2909,
            from_vendor: false,
          },
          {
            item: { item_id: 14227, name: "Ironweb Spider Silk", quality: "COMMON" },
            quantity: 2,
            unit_price: 8435,
            from_vendor: false,
          },
        ],
        trend: marketTrend([297689, 319213, 273156, 273750, 309562]),
      },
      {
        recipe_id: 10487,
        recipe_name: "Mooncloth",
        item: { item_id: 14342, name: "Mooncloth", quality: "COMMON" },
        makes: 1.0,
        price: 497178,
        mats_cost: 10650,
        profit: 461669,
        margin_pct: 4334.9,
        sold_per_day: 125.5,
        cooldown_hours: 96,
        change_pct: -0.8,
        reagents: [
          {
            item: { item_id: 14256, name: "Felcloth", quality: "COMMON" },
            quantity: 2,
            unit_price: 5325,
            from_vendor: false,
          },
        ],
        trend: marketTrend([513194, 487402, 503034, 511138, 503244]),
      },
    ],
  },
];

const MARKET_RISERS: MarketMover[] = [
  {
    item: { item_id: 279959, name: "Loom", quality: "COMMON" },
    price: 54106,
    change_pct: 120.7,
    profession: "Tailoring",
  },
  {
    item: { item_id: 250541, name: "Shining Mithril Pauldrons", quality: "UNCOMMON" },
    price: 37596,
    change_pct: 50.9,
    profession: "Blacksmithing",
  },
  {
    item: { item_id: 11608, name: "Dark Iron Pulverizer", quality: "RARE" },
    price: 467667,
    change_pct: 43.8,
    profession: "Blacksmithing",
  },
];

const MARKET_FALLERS: MarketMover[] = [
  {
    item: { item_id: 12777, name: "Blazing Rapier", quality: "RARE" },
    price: 310000,
    change_pct: -32.8,
    profession: "Blacksmithing",
  },
  {
    item: { item_id: 13759, name: "Raw Nightfin Snapper", quality: "COMMON" },
    price: 100,
    change_pct: -30.8,
    profession: "Fishing",
  },
  {
    item: { item_id: 252606, name: "Pristine Scorpid Leggings", quality: "EPIC" },
    price: 1450000,
    change_pct: -29.4,
    profession: "Leatherworking",
  },
];

export function marketReport(kind: MarketReportKind): MarketReport {
  return {
    kind,
    house_id: 111,
    house_name: "Alliance Auction House 111",
    data_at: new Date(Date.now() - 2 * 3_600_000).toISOString(),
    stale: false,
    period_start: "2026-11-21",
    period_end: "2026-11-27",
    gathering: MARKET_GATHERING,
    crafting: MARKET_CRAFTING,
    risers: MARKET_RISERS,
    fallers: MARKET_FALLERS,
  };
}

// ——— Soft reserves: GET /api/softres/raids (public), /api/softres/me, /api/softres[/{code}][/...] ———
// One raid with two bosses' loot (matching the shared SQS1 fixture, local://softres_v1.json) plus the other two
// Forever raids with empty loot, enough for the raid picker on /softres/. One sheet with three entries: a
// contested item (278202, reserved twice), a hard reserve (278208) nobody may pick, and `can_manage: true` so the
// leader tools render for the signed-in (officer) test user.
export const SOFTRES_RAIDS: SoftresRaid[] = [
  {
    slug: "barrow-deeps",
    name: "Barrow Deeps",
    size: 10,
    bosses: [],
    source: "OneForAll (CurseForge project 1714201), BarrowDeeps.lua",
  },
  {
    slug: "hyjal-summit",
    name: "Hyjal Summit",
    size: 20,
    bosses: [
      {
        name: "Bandalar",
        loot: [
          {
            id: 278202,
            name: "Dreampiercer",
            slot: "Two-Hand, Polearm",
            quality: "EPIC",
            boss: "Bandalar",
            icon: "inv_polearm_2h_raidhyjalc60_d_01",
          },
          {
            id: 278208,
            name: "Seed of Eternity",
            slot: "Trinket",
            quality: "EPIC",
            boss: "Bandalar",
            icon: "spell_lifegivingseed",
          },
        ],
      },
      {
        name: "Ancient of Decay",
        loot: [
          {
            id: 278217,
            name: "Wyr'raendor, the Rotcleaver",
            slot: "One-Hand, Dagger",
            quality: "EPIC",
            boss: "Ancient of Decay",
            icon: "inv_axe_2h_raidhyjalc60_d_01",
          },
          {
            id: 278271,
            name: "Seed of Unreason",
            slot: "Trinket",
            quality: "EPIC",
            boss: "Ancient of Decay",
            icon: "inv_jewelry_necklace_01",
          },
        ],
      },
    ],
    source: "OneForAll (CurseForge project 1714201), HyjalSummit.lua",
  },
  {
    slug: "onyxias-lair",
    name: "Onyxia's Lair",
    size: 40,
    bosses: [],
    source: "OneForAll (CurseForge project 1714201), OnyxiasLair.lua",
  },
];

export const SOFTRES_IDENTITY_SIGNED_OUT: SoftresIdentity = { discord: null, battlenet: null, characters: [] };

export function softresIdentitySignedIn(me: Me): SoftresIdentity {
  return {
    discord: { name: me.display_name, is_guild_member: me.is_guild_member },
    battlenet: me.battletag ? { battletag: me.battletag, guild_linked: true } : null,
    characters: [],
  };
}

export const SOFTRES_ENTRIES: SoftresEntry[] = [
  {
    id: "3cc08498-a751-49fb-b2a3-777df87c5c81",
    character: "Legs Behindhead",
    class: "paladin",
    items: [278202, 278217],
    note: "",
    discord: true,
    battlenet: true,
    discord_name: "Legs Behindhead",
    created_at: inDays(-3),
    updated_at: inDays(-3),
  },
  {
    id: "1eebf9ed-3ef1-48dd-a971-fcfce906c924",
    character: "Zoe Dawnfeather",
    class: "priest",
    items: [278271, 278271],
    note: "Can split if someone else wants it",
    discord: false,
    battlenet: false,
    discord_name: null,
    created_at: inDays(-2),
    updated_at: inDays(-2),
  },
  {
    id: "bbebbdc2-b659-4711-a09d-b9b77938e3d6",
    character: "Nox Zul",
    class: "warrior",
    items: [278202],
    note: "",
    discord: false,
    battlenet: false,
    discord_name: null,
    created_at: inDays(-1),
    updated_at: inDays(-1),
  },
];

export const SOFTRES_DISCORD_READY: SoftresDiscord = {
  status: "ready",
  invite_url: "https://discord.gg/mock-softres-invite",
  channel_url: "https://discord.com/channels/100000000000000000/200000000000000000",
  requested_at: inDays(-1),
  error: null,
};

export const SOFTRES_DISCORD_REQUESTED: SoftresDiscord = {
  status: "requested",
  invite_url: null,
  channel_url: null,
  requested_at: inDays(0),
  error: null,
};

// ——— Raid signups in Discord servers ———

export const RAIDS_PAGE_ID = "0d1c2b3a-4f5e-4a6b-8c7d-9e0f1a2b3c4d";

export const DISCORD_SERVERS: DiscordServers = {
  invite_url: "https://discord.com/oauth2/authorize?client_id=1&scope=bot+applications.commands&permissions=347136",
  servers: [
    {
      id: "777000",
      name: "Pures Pugs",
      icon_url: null,
      can_manage: true,
      channels: [
        { id: "9001", name: "raid-signups" },
        { id: "9002", name: "pull-reviews" },
      ],
      roles: [
        { id: "8001", name: "Raid Leader" },
        { id: "8002", name: "Trusted" },
      ],
      settings: {
        signups_enabled: true,
        signup_channel_id: "9002",
        organizer_role_ids: ["8001"],
        pull_reviews: "chosen",
        pull_channel_id: null,
        raids_page: true,
      },
      raids_page_id: RAIDS_PAGE_ID,
    },
    {
      id: "777001",
      name: "A Server Where They Only Lead Raids",
      icon_url: null,
      can_manage: false,
      channels: [{ id: "9101", name: "raids" }],
      roles: [],
      settings: {
        signups_enabled: true,
        signup_channel_id: null,
        organizer_role_ids: [],
        pull_reviews: "all",
        pull_channel_id: null,
        raids_page: false,
      },
      raids_page_id: null,
    },
  ],
};

const signedUp = (
  number: number,
  name: string,
  status: RaidAnswer,
  role: RaidRole | null,
  wow_class: CharClass | null,
  spec: string | null,
): SignupPerson => ({ id: `person-${number}`, number, name, status, role, wow_class, spec });

export const RAID_SIGNUP: RaidSignup = {
  id: "5a7f3c52-1d0e-4e0a-9f0e-2f6a7f1c9b10",
  server_id: "777000",
  server_name: "Pures Pugs",
  channel_name: "hyjal",
  title: "Pures Hyjal PUG",
  description: "Hyjal 12/13 Minimum 3 Hours",
  raid: "hyjal-summit",
  raid_name: "Hyjal Summit",
  loot: "msos",
  softres_code: null,
  starts_at: inDays(1, 23),
  ends_at: inDays(2, 2),
  size: 20,
  max_tanks: 2,
  max_healers: 2,
  max_dps: null,
  pull_reviews: false,
  reminder_minutes: 30,
  repeat_days: 0,
  leader_name: "Legs",
  assistants: [{ id: "helper-1", name: "Pure Slav", person_id: "person-7" }],
  closed: false,
  cancelled: false,
  raids_page_id: RAIDS_PAGE_ID,
  message_url: "https://discord.com/channels/777000/9001/5555",
  post_error: null,
  can_manage: true,
  can_assist: true,
  people: [
    signedUp(1, "Ed Villa", "going", "melee", "rogue", "Combat"),
    signedUp(2, "Beast", "going", "melee", "druid", "Feral Combat"),
    signedUp(3, "Legs", "going", "tank", "paladin", "Protection"),
    signedUp(4, "Axel", "going", "healer", "druid", "Restoration"),
    signedUp(5, "Idio", "late", "healer", "druid", "Restoration"),
    signedUp(6, "Trev - Kaz with a very long Discord nickname", "going", "ranged", "hunter", "Marksmanship"),
    signedUp(7, "Pure Slav", "absent", null, null, null),
  ],
};

const raidRow = {
  raid_name: "Hyjal Summit",
  channel_name: "hyjal",
  leader_name: "Legs",
  loot: "msos",
  size: 20,
  max_tanks: 2,
  max_healers: 2,
  max_dps: null,
  tanks: 1,
  healers: 2,
  dps: 3,
  coming: 6,
  closed: false,
  cancelled: false,
} as const;

export const SERVER_RAIDS: ServerRaids = {
  server_name: "Pures Pugs",
  raids: [
    {
      ...raidRow,
      id: "raid-now",
      title: "Barrow Deeps before bed",
      raid_name: "Barrow Deeps",
      starts_at: new Date(Date.now() - 3_600_000).toISOString(),
      ends_at: new Date(Date.now() + 7_200_000).toISOString(),
    },
    { ...raidRow, id: RAID_SIGNUP.id, title: RAID_SIGNUP.title, starts_at: inDays(1, 23), ends_at: inDays(2, 2) },
    {
      ...raidRow,
      id: "raid-full",
      title: "Saturday's very long Onyxia title that somebody typed all the way to the limit of the box, forty",
      raid_name: "Onyxia's Lair",
      channel_name: null,
      loot: "softres",
      size: 6,
      closed: true,
      starts_at: inDays(4),
      ends_at: inDays(4, 23),
    },
    { ...raidRow, id: "raid-off", title: "Called off", cancelled: true, starts_at: inDays(5), ends_at: inDays(5, 23) },
  ],
};

export const SOFTRES_SHEET: SoftresSheet = {
  code: "k3Jd9QaZ",
  title: "Hyjal Summit PUG",
  raid: "hyjal-summit",
  raid_name: "Hyjal Summit",
  raid_size: 20,
  starts_at: inDays(2),
  locks_at: inDays(2, 19),
  reserves_per_player: 2,
  allow_double: true,
  hide_reserves: false,
  require_sign_in: false,
  locked: false,
  locked_at: null,
  note: "Bring flasks and be on time.",
  hard_reserves: [278208],
  downed_bosses: [],
  boss_plan: null,
  extra_items: [],
  leader_name: "Wanderer",
  can_manage: false,
  entry_count: SOFTRES_ENTRIES.length,
  hidden: false,
  entries: SOFTRES_ENTRIES,
  mine: null,
  discord: SOFTRES_DISCORD_READY,
  created_at: inDays(-3),
  updated_at: inDays(-1),
  ended_at: null,
};

const recapTime = (hour: number, minute: number) => `2026-12-24T${String(hour).padStart(2, "0")}:${minute}:00Z`;
/** Two kills out of the guide's order, a boss that held, and a drop from nowhere in particular. */
export const SOFTRES_RECAP: SoftresRecap = {
  started_at: recapTime(5, 45),
  ended_at: null,
  report_id: "recap-kill-pull",
  bosses: [
    {
      name: "Ancient of Decay",
      encounter: true,
      down: true,
      killed_at: recapTime(6, 12),
      fight_ms: 185_086,
      pulls: 2,
      best_pct: null,
      pull_id: null,
      loot: [
        {
          item_id: 278217,
          name: "Wyr'raendor, the Rotcleaver",
          slot: "One-Hand, Dagger",
          quality: "EPIC",
          icon: "inv_axe_2h_raidhyjalc60_d_01",
          kind: "award",
          character: "Legs Behindhead",
          wow_class: "paladin",
          from_character: null,
          detail: "SR roll 87",
          reserved: true,
          at: recapTime(6, 14),
        },
        {
          item_id: 278271,
          name: "Seed of Unreason",
          slot: "Trinket",
          quality: "EPIC",
          icon: "inv_jewelry_necklace_01",
          kind: "de",
          character: null,
          wow_class: null,
          from_character: null,
          detail: null,
          reserved: false,
          at: recapTime(6, 15),
        },
      ],
    },
    {
      name: "Bandalar",
      encounter: true,
      down: true,
      killed_at: recapTime(6, 40),
      fight_ms: 269_862,
      pulls: 1,
      best_pct: null,
      pull_id: "recap-kill-pull",
      loot: [
        {
          item_id: 278202,
          name: "Dreampiercer",
          slot: "Two-Hand, Polearm",
          quality: "EPIC",
          icon: "inv_polearm_2h_raidhyjalc60_d_01",
          kind: "traded",
          character: "Nox Zul",
          wow_class: "warrior",
          from_character: "Legs Behindhead",
          detail: null,
          reserved: true,
          at: recapTime(6, 43),
        },
      ],
    },
    {
      name: "Elder Minderel",
      encounter: true,
      down: false,
      killed_at: null,
      fight_ms: null,
      pulls: 5,
      best_pct: 14.5,
      pull_id: "recap-best-pull",
      loot: [],
    },
    {
      name: "Other drops",
      encounter: false,
      down: false,
      killed_at: null,
      fight_ms: null,
      pulls: 0,
      best_pct: null,
      pull_id: null,
      loot: [
        {
          item_id: 14555,
          name: "Alcor's Sunrazor",
          slot: "",
          quality: "EPIC",
          icon: null,
          kind: "looted",
          character: "Ärithorne Spellwarden",
          wow_class: null,
          from_character: null,
          detail: null,
          reserved: false,
          at: recapTime(6, 30),
        },
      ],
    },
  ],
};

const softresRun = (n: number, run: Partial<SoftresRun> = {}): SoftresRun => ({
  code: `run${String(n).padStart(5, "0")}`,
  title: `Raid ${n}`,
  raid: "hyjal-summit",
  raid_name: "Hyjal Summit",
  leader_name: "Wanderer",
  at: recapTime(5, 45),
  ended: true,
  reserves_per_player: 2,
  entry_count: 20,
  bosses_down: 2,
  boss_count: 12,
  awarded: 3,
  disenchanted: 1,
  can_manage: false,
  ...run,
});
/** The guild's past raids, newest first: two pages of them. */
export const SOFTRES_RUNS: SoftresRun[] = [
  softresRun(1, { code: SOFTRES_SHEET.code, title: "Friday 2 SR" }),
  softresRun(2, {
    raid: "onyxias-lair",
    raid_name: "Onyxia's Lair",
    bosses_down: 1,
    boss_count: 1,
    awarded: 1,
    disenchanted: 0,
  }),
  ...Array.from({ length: 20 }, (_, i) => softresRun(i + 3)),
];

/** Everything won in those raids, newest first. */
export const SOFTRES_RUN_LOOT: SoftresRunLoot[] = SOFTRES_RECAP.bosses
  .flatMap((boss) =>
    boss.loot.map((drop) =>
      Object.assign({}, drop, { boss: boss.name, code: SOFTRES_SHEET.code, raid_name: "Hyjal Summit" }),
    ),
  )
  .toSorted((a, b) => b.at.localeCompare(a.at));
/** The second raid: one boss both nights killed, and one winner. */
export const SOFTRES_RECAP_SHORT: SoftresRecap = {
  ...SOFTRES_RECAP,
  report_id: null,
  bosses: SOFTRES_RECAP.bosses
    .filter((boss) => boss.name === "Bandalar")
    .map((boss) =>
      Object.assign({}, boss, {
        loot: boss.loot.map((drop) => Object.assign({}, drop, { character: "Zed Zeta", wow_class: "mage" as const })),
      }),
    ),
};

export const SOFTRES_SHEETS: SoftresSheetSummary[] = [
  {
    code: SOFTRES_SHEET.code,
    title: SOFTRES_SHEET.title,
    raid: SOFTRES_SHEET.raid,
    raid_name: SOFTRES_SHEET.raid_name,
    starts_at: SOFTRES_SHEET.starts_at,
    locked: SOFTRES_SHEET.locked,
    entry_count: SOFTRES_SHEET.entry_count,
    leader_name: SOFTRES_SHEET.leader_name,
    created_at: SOFTRES_SHEET.created_at,
    ended_at: SOFTRES_SHEET.ended_at,
  },
];

export const SOFTRES_HISTORY: SoftresChange[] = [
  {
    at: inDays(0),
    action: "settings",
    character: null,
    items_before: [],
    items_after: [],
    detail: "HR added: Dreampiercer. Bandalar down",
    actor: "Addon: Coffee",
  },
  {
    at: inDays(-1),
    action: "changed",
    character: "Nox Zul",
    items_before: [278217],
    items_after: [278202],
    detail: null,
    actor: "Name only",
  },
  ...["Legs Behindhead", "Zoe Dawnfeather", "Kaz Rothgalion"].map((character): SoftresChange => ({
    at: inDays(-3, 20),
    action: "leader_added",
    character,
    items_before: [],
    items_after: [278271],
    detail: null,
    actor: SOFTRES_SHEET.leader_name,
  })),
  {
    at: inDays(-3),
    action: "created",
    character: null,
    items_before: [],
    items_after: [],
    detail: null,
    actor: SOFTRES_SHEET.leader_name,
  },
];

// Pull reviews (local://pull-review-contract.md): one pull against Barrow Deeps' first boss, Deepscar Matriarch,
// so the avoidable-damage panel can match its real raid-guide ability (src/data/raids/barrow-deeps.json's
// "Stalagmite Upheaval", spell_id 1302987, answer "everyone"). Short on purpose (12 s, two players): the replay,
// scrubber and panels don't need ten minutes of samples to exercise. Map 3052 has a guide pin but no world bounds.
export const PULL_SUMMARY: PullSummary = {
  v: 1,
  source: {
    companion_version: "0.9.0",
    log_file: "WoWCombatLog-121126_201500.txt",
    build: "1.60.1",
    logger: { guid: "Player-1-00000001", name: "Coffee" },
  },
  encounter: {
    id: 3021,
    name: "Deepscar Matriarch",
    difficulty: 14,
    group_size: 10,
    instance_id: 2847,
    zone: "The Barrow Deeps",
    success: false,
    fight_ms: 12000,
  },
  started_at: inDays(-1, 20),
  ended_at: inDays(-1, 20),
  boss_hp_pct_end: 42.1,
  units: [
    { guid: "Player-1-00000001", name: "Coffee", kind: "player", spec_id: 1488, ilvl: 20.5, max_hp: 1033 },
    { guid: "Player-1-00000002", name: "Nox Zul", kind: "player", spec_id: 1489, ilvl: 19.8, max_hp: 1180 },
    { guid: "Creature-0-00000003", name: "Deepscar Matriarch", kind: "boss", npc_id: 259867, max_hp: 780000 },
  ],
  tracks: {
    step_ms: 500,
    units: {
      "0": Array.from({ length: 25 }, (_, i) => [
        i * 500,
        1260 + i * 0.4,
        -3818.9 - i * 0.2,
        Math.max(0, 100 - i * 4),
        3052,
      ]),
      "1": Array.from({ length: 25 }, (_, i) => [i * 500, 1240 - i * 0.3, -3800.1 + i * 0.3, 100 - i, 3052]),
      "2": Array.from({ length: 25 }, (_, i) => [i * 500, 1250, -3810, 100 - i * 2.4, 3052]),
    },
  },
  deaths: [
    {
      unit: 0,
      t: 8000,
      x: 1263.2,
      y: -3822.5,
      killing_blow: { source: 2, spell_id: 1302987, spell: "Stalagmite Upheaval", amount: 900, overkill: 210 },
      recap: [
        { t: 7000, kind: "damage", source: 2, spell_id: 1302623, spell: "Rime Slam", amount: 220, hp_pct: 61 },
        { t: 8000, kind: "damage", source: 2, spell_id: 1302987, spell: "Stalagmite Upheaval", amount: 900, hp_pct: 0 },
      ],
    },
  ],
  damage_taken: [
    { unit: 0, spell_id: 1302987, spell: "Stalagmite Upheaval", source_npc_id: 259867, hits: 2, amount: 1800 },
    { unit: 1, spell_id: 1302987, spell: "Stalagmite Upheaval", source_npc_id: 259867, hits: 1, amount: 650 },
    { unit: 0, spell_id: 1302623, spell: "Rime Slam", source_npc_id: 259867, hits: 3, amount: 900 },
  ],
  debuffs: [{ unit: 0, spell_id: 1302623, spell: "Rime Slam", count: 1, uptime_ms: 12000 }],
  enemy_casts: [
    { t: 1000, source: 2, event: "start", spell_id: 1302987, spell: "Stalagmite Upheaval", target: 0 },
    { t: 1500, source: 2, event: "success", spell_id: 1302987, spell: "Stalagmite Upheaval", target: 0 },
    { t: 6000, source: 2, event: "start", spell_id: 1302766, spell: "Snowlder Toss", target: 1 },
  ],
  interrupts: [
    {
      t: 3000,
      source: 1,
      target: 2,
      spell_id: 1766,
      spell: "Kick",
      extra_spell_id: 1302987,
      extra_spell: "Stalagmite Upheaval",
    },
  ],
  dispels: [],
  totals: [
    { unit: 0, damage_done: 42000, healing_done: 0, overhealing: 0, damage_taken: 2700 },
    { unit: 1, damage_done: 38500, healing_done: 15000, overhealing: 1200, damage_taken: 650 },
  ],
  boss_hp: [
    [0, 100],
    [6000, 70],
    [12000, 42.1],
  ],
  events_parsed: 412,
};

export const PULL_REVIEW_DONE = {
  status: "done" as const,
  headline: "Wipe at 42%: Coffee died to Stalagmite Upheaval. Spread out before the next pull.",
  notes: {
    raid: ["Spread 5+ yards apart at all times; Stalagmite Upheaval hits everyone within 5 yards of its target."],
    tank: ["Swap around 10 stacks of Rime Slam rather than holding the boss the whole fight."],
    healer: ["Keep the raid above half health through the Blizzard pulls."],
    dps: ["Watch your feet for the snow boulder telegraph."],
  },
  players: [{ name: "Coffee", note: "Stood still for Stalagmite Upheaval at 1:22 and died to the second cast." }],
  next_pull: ["Spread out more before each Stalagmite Upheaval.", "Call out Rime Slam stacks at 8+."],
  model: "test/fixture",
  analysis: {
    boss_max_hp: 780000,
    targets: {
      source: "derived" as const,
      seconds: { reasonable: 1733, stretch: 1300, optimal: 975 },
      raid_dps: { reasonable: 450, stretch: 600, optimal: 800 },
    },
    tanks: [],
    healers: [1],
    dps: [0],
    players: [
      {
        unit: 0,
        name: "Coffee",
        role: "dps" as const,
        active_s: 8,
        dps: 5250,
        hps: 0,
        need: { reasonable: 450, stretch: 600, optimal: 800 },
        verdict: "optimal" as const,
      },
      {
        unit: 1,
        name: "Nox Zul",
        role: "healer" as const,
        active_s: 12,
        dps: 0,
        hps: 1250,
        need: { reasonable: 1700, stretch: 2200, optimal: 2800 },
        verdict: "short" as const,
      },
    ],
    callouts: [
      {
        kind: "avoidable" as const,
        unit: 0,
        name: "Coffee",
        text: "Coffee stood in Stalagmite Upheaval: 2 hits, 1,800 damage.",
      },
    ],
  },
};

export const PULL_DETAIL: PullDetail = {
  id: "pull-deepscar-1",
  url: "https://sidequest-guild.com/pulls/pull/?id=pull-deepscar-1",
  zone: "The Barrow Deeps",
  encounter_name: "Deepscar Matriarch",
  success: false,
  boss_hp_pct_end: 42.1,
  fight_ms: 12000,
  started_at: inDays(-1, 20),
  attempt: 2,
  night_id: "night-1",
  uploaded_by: "Coffee",
  prev_id: "pull-deepscar-0",
  next_id: null,
  softres_sheet_id: null,
  pug: false,
  summary: PULL_SUMMARY,
  review: PULL_REVIEW_DONE,
  review_status: "done",
};

/** A pull uploaded outside a guild raid, unlisted on `/pulls/`'s default Guild tab but visible on "My PUGs" and by
 * direct link. */
export const PULL_DETAIL_PUG: PullDetail = {
  ...PULL_DETAIL,
  id: "pull-pug-0",
  url: "https://sidequest-guild.com/pulls/pull/?id=pull-pug-0",
  encounter_name: "Elder Tangleclaw",
  success: true,
  boss_hp_pct_end: 0,
  attempt: 1,
  night_id: "night-pug-0",
  prev_id: null,
  next_id: null,
  pug: true,
  summary: { ...PULL_SUMMARY, pug: true },
  review: null,
  review_status: "skipped",
};

export const PULLS_LIST: PullListItem[] = [
  {
    id: PULL_DETAIL.id,
    url: PULL_DETAIL.url,
    zone: PULL_DETAIL.zone,
    encounter_name: PULL_DETAIL.encounter_name,
    success: PULL_DETAIL.success,
    boss_hp_pct_end: PULL_DETAIL.boss_hp_pct_end,
    fight_ms: PULL_DETAIL.fight_ms,
    started_at: PULL_DETAIL.started_at,
    attempt: PULL_DETAIL.attempt,
    night_id: PULL_DETAIL.night_id,
    death_count: PULL_SUMMARY.deaths.length,
    review_status: PULL_DETAIL.review_status,
    pug: false,
    can_move: true,
  },
  {
    id: "pull-deepscar-0",
    url: "https://sidequest-guild.com/pulls/pull/?id=pull-deepscar-0",
    zone: "The Barrow Deeps",
    encounter_name: "Deepscar Matriarch",
    success: false,
    boss_hp_pct_end: 55,
    fight_ms: 9000,
    started_at: inDays(-1, 19),
    attempt: 1,
    night_id: "night-1",
    death_count: 1,
    review_status: "skipped",
    pug: false,
  },
  {
    id: "pull-elder-0",
    url: "https://sidequest-guild.com/pulls/pull/?id=pull-elder-0",
    zone: "The Barrow Deeps",
    encounter_name: "Elder Tangleclaw",
    success: true,
    boss_hp_pct_end: 0,
    fight_ms: 180000,
    started_at: inDays(-8, 20),
    attempt: 1,
    night_id: "night-0",
    death_count: 0,
    review_status: "done",
    pug: false,
  },
];

export const PULLS_PUG_LIST: PullListItem[] = [
  {
    id: PULL_DETAIL_PUG.id,
    url: PULL_DETAIL_PUG.url,
    zone: PULL_DETAIL_PUG.zone,
    encounter_name: PULL_DETAIL_PUG.encounter_name,
    success: PULL_DETAIL_PUG.success,
    boss_hp_pct_end: PULL_DETAIL_PUG.boss_hp_pct_end,
    fight_ms: PULL_DETAIL_PUG.fight_ms,
    started_at: PULL_DETAIL_PUG.started_at,
    attempt: PULL_DETAIL_PUG.attempt,
    night_id: PULL_DETAIL_PUG.night_id,
    death_count: 0,
    review_status: PULL_DETAIL_PUG.review_status,
    pug: true,
  },
];

/** `GET /api/pulls/{id}/night`: PULL_DETAIL's night, with its earlier wipe and an invented kill between them. */
export const PULL_NIGHT: PullReportFight[] = [
  {
    id: "pull-deepscar-0",
    encounter_name: "Deepscar Matriarch",
    success: false,
    boss_hp_pct_end: 55,
    fight_ms: 9000,
    started_at: inDays(-1, 19),
    attempt: 1,
    players: [
      { name: "Coffee", character_class: "rogue", damage: 9000, healing: 0 },
      { name: "Nox Zul", character_class: "shaman", damage: 0, healing: 30000 },
    ],
    taken: [{ spell_id: 1302623, spell: "Rime Slam", hits: 1, amount: 100 }],
    timeline: {
      step_ms: 3000,
      damage: [3000, 3000, 3000],
      healing: [9000, 12000, 9000],
      taken: [0, 100, 0],
      estimated: false,
    },
    deaths: [{ name: "Nox Zul", character_class: "shaman", t: 5000, spell: "Rime Slam" }],
  },
  {
    id: "pull-tangleclaw-0",
    encounter_name: "Elder Tangleclaw",
    success: true,
    boss_hp_pct_end: 0,
    fight_ms: 30000,
    started_at: inDays(-1, 19),
    attempt: 1,
    players: [{ name: "Coffee", character_class: "rogue", damage: 60000, healing: 0 }],
    taken: [],
    timeline: null,
    deaths: [],
  },
  {
    id: PULL_DETAIL.id,
    encounter_name: PULL_DETAIL.encounter_name,
    success: false,
    boss_hp_pct_end: 42.1,
    fight_ms: 12000,
    started_at: PULL_DETAIL.started_at,
    attempt: 2,
    players: [],
    taken: [],
    timeline: {
      step_ms: 3000,
      damage: [90000, 60000, 45000, 30000],
      healing: null,
      taken: [0, 0, 220, 900],
      estimated: true,
    },
    deaths: [],
  },
];

/** `GET /api/pulls/{id}/parses` fixture: this pull's two players against the (fictional) guild's Deepscar
 * Matriarch history. Nox Zul has fewer than 5 parses in scope yet, so no percentile; Coffee has one. */
export const PULL_PARSES = {
  pug: false,
  kills: 3,
  players: [
    {
      unit: 0,
      name: "Coffee",
      character_class: "warrior" as const,
      spec: "Fury",
      dps: 5250,
      hps: 0,
      damage: {
        percentile: 82.4,
        samples: 6,
        best: 5600,
        previous_best: 5100,
        record: false,
        history: [
          { started_at: inDays(-20, 20), value: 4300 },
          { started_at: inDays(-13, 20), value: 4800 },
          { started_at: inDays(-6, 20), value: 5100 },
          { started_at: inDays(-1, 20), value: 5600 },
        ],
      },
      healing: null,
    },
    {
      unit: 1,
      name: "Nox Zul",
      character_class: "priest" as const,
      spec: "Holy",
      dps: 0,
      hps: 1250,
      damage: null,
      healing: {
        percentile: null,
        samples: 2,
        best: 1300,
        previous_best: null,
        record: true,
        history: [
          { started_at: inDays(-6, 20), value: 1150 },
          { started_at: inDays(-1, 20), value: 1300 },
        ],
      },
    },
  ],
};

/** `GET /api/pulls/{id}/leaderboard` fixture: every guild player/spec that has killed Deepscar Matriarch,
 * best parse first. */
export const PULL_LEADERBOARD = {
  pug: false,
  kills: 3,
  players: [
    {
      unit: 0,
      name: "Coffee",
      character_class: "warrior" as const,
      spec: "Fury",
      dps: 5600,
      hps: 0,
      damage: PULL_PARSES.players[0]!.damage,
      healing: null,
    },
    {
      unit: 0,
      name: "Miradon",
      character_class: "hunter" as const,
      spec: "Marksmanship",
      dps: 4900,
      hps: 0,
      damage: {
        percentile: 61,
        samples: 6,
        best: 4900,
        previous_best: 4700,
        record: false,
        history: [
          { started_at: inDays(-13, 20), value: 4400 },
          { started_at: inDays(-6, 20), value: 4700 },
          { started_at: inDays(-1, 20), value: 4900 },
        ],
      },
      healing: null,
    },
    {
      unit: 0,
      name: "Nox Zul",
      character_class: "priest" as const,
      spec: "Holy",
      dps: 0,
      hps: 1300,
      damage: null,
      healing: PULL_PARSES.players[1]!.healing,
    },
  ],
};
