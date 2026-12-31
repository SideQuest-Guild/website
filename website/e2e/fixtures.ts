// Every test runs against the built site (website/dist, served by `astro preview`) with the API answered here, so
// the suite needs no database and behaves the same locally and in CI. The mock follows the server's rules that the
// pages depend on: signed-out visitors get event headlines only, and sign-in, sign-out and Battle.net links are
// full page loads. Any API call the mock doesn't know fails the test, so a page can't quietly drift from it.
import { test as base, expect, type Page, type Route } from "@playwright/test";

import type {
  Addon,
  AttendanceMark,
  AuctionWatch,
  AuctionWatchCreate,
  AwayRange,
  EpgpAdjustmentCreate,
  EpgpCharacter,
  EpgpRecruit,
  EventDetail,
  EventSummary,
  GuildAnnouncement,
  GuildOfficer,
  GuildStats,
  HeroRow,
  Item,
  ItemWish,
  ItemWishUpdate,
  MarketReport,
  Me,
  Recruiting,
  RecruitPayoutMarkPaid,
  TalentBuild,
  TalentBuildCreate,
} from "../src/scripts/api";
import type { SoftresEntry, SoftresEntryBody, SoftresSettingsBody, SoftresSheet } from "../src/scripts/softres";
import {
  ACHIEVEMENT_CATEGORIES,
  ACHIEVEMENT_CATEGORY_DETAIL,
  ACHIEVEMENTS,
  ADDONS,
  ATTENDANCE_EVENTS,
  ATTENDANCE_REPORT,
  ATTENDANCE_TRENDS,
  AUCTION_PRICES,
  AUCTION_WATCHES,
  BEASTS,
  BEAST_FAMILIES,
  CASE_TRANSCRIPT,
  CHARACTER_MILESTONES,
  CHARACTER_MODEL,
  CHARACTER_PAGES,
  CHARACTERS,
  DISCORD_SERVERS,
  EPGP_CHARACTERS,
  EPGP_DEVICE_AUTHORIZATION,
  EPGP_LEDGER,
  EPGP_LOOT,
  EPGP_MEMBER_NOTES,
  EPGP_PROGRESSION,
  EPGP_RECRUITS,
  EPGP_ROSTER,
  EPGP_RULES,
  EPGP_STANDINGS,
  EPGP_SYNC_TOKENS,
  EVENTS,
  GAME_CLASSES,
  GM_CASES,
  GM_INCIDENTS,
  GM_MEMBERS,
  GROUP_LEADERBOARD,
  GROUP_SESSIONS,
  GROUP_STATS,
  GUILD_ANNOUNCEMENTS,
  GUILD_BANK,
  GUILD_BANK_CONTRIBUTORS,
  GUILD_CRAFTERS,
  GUILD_DIRECTORY,
  GUILD_MARKET,
  GUILD_NEWS,
  GUILD_OFFICERS,
  GUILD_ROSTER,
  GUILD_STATS,
  HERO_BOARDS,
  HEROES,
  ITEM_WISHERS,
  ITEMS,
  LIVE,
  MCP_TOKENS,
  MIN_ITEM_LEVEL,
  ONLINE,
  PROFESSIONS,
  PROFESSION_SKILL_TIERS,
  PULL_DETAIL,
  PULL_DETAIL_PUG,
  PULL_LEADERBOARD,
  PULL_NIGHT,
  PULL_PARSES,
  PULLS_LIST,
  PULLS_PUG_LIST,
  PVP_BOARDS,
  PVP_MATCHES,
  QUEST_AREA_SUMMARIES,
  QUEST_AREAS,
  QUESTS,
  QUEST_SEARCH_RESULTS,
  RAID_SIGNUP,
  RAIDS_PAGE_ID,
  SERVER_RAIDS,
  RECIPES,
  SOFTRES_DISCORD_REQUESTED,
  SOFTRES_HISTORY,
  SOFTRES_IDENTITY_SIGNED_OUT,
  SOFTRES_RAIDS,
  SOFTRES_RECAP,
  SOFTRES_RECAP_SHORT,
  SOFTRES_RUN_LOOT,
  SOFTRES_RUNS,
  SOFTRES_SHEET,
  RECRUITING,
  RECRUITMENT_DRIVE,
  RECRUITMENT_PAYOUTS,
  SIGNUPS,
  TALENTS_DRUID,
  TALENT_BUILDS,
  attendanceDetail,
  auctionPriceSummary,
  epgpImportResult,
  eventDetail,
  gmIncidentDetail,
  gmMemberDetail,
  groupSessionDetail,
  heroActivity,
  heroLeaderboard,
  heroProfile,
  itemSearch,
  marketReport as marketReportFixture,
  pvpMatchPage,
  softresIdentitySignedIn,
} from "./data";

type Site = {
  /** Who `/api/me` says is signed in; `null` (the default) is a signed-out visitor. */
  signIn(me: Me | null): void;
  /** Sets the soft-reserve sheet's limits. */
  limits(limits: SoftresSheet["limits"]): void;
  /** What `/api/addons` lists; `ADDONS` by default. */
  addons(list: Addon[]): void;
  /** What `/api/recruiting` reports; `RECRUITING` (nothing wanted) by default. */
  recruiting(data: Recruiting): void;
  /** What `/api/market/report` returns; `marketReport(kind)` by default, `null` for "no feed yet" (404). */
  marketReport(data: MarketReport | null): void;
  /** What `/api/guild/officers` lists; `GUILD_OFFICERS` by default. */
  officers(list: GuildOfficer[]): void;
  /** API calls that reached the mock without a handler. */
  unmocked: string[];
  /** Uncaught page errors and `console.error` lines. */
  errors: string[];
};

function anonymousSummary(event: EventSummary): EventSummary {
  return { ...event, notes: null, counts: null };
}

function anonymousDetail(detail: EventDetail): EventDetail {
  return { ...detail, notes: null, counts: null, signups: [], my_signup: null, discord_interest: null, away: null };
}

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

// A trimmed copy of the real API's OpenAPI document (api/src/sidequest_api/app.py), just enough paths and shapes
// to exercise the API reference page's chrome, sidebar and an operation's parameters/responses without the
// hundreds of real routes.
const OPENAPI_SPEC = {
  openapi: "3.1.0",
  info: {
    title: "SideQuest Guild API",
    version: "0.1.0",
    description: "The API behind the SideQuest site, the Discord bot and the in-game addon.",
  },
  servers: [{ url: "/" }],
  tags: [
    { name: "Events", description: "Upcoming and past guild events." },
    { name: "Me", description: "The signed-in visitor." },
    { name: "Bot", description: "Called by the Discord bot with its shared key." },
  ],
  paths: {
    "/api/events": {
      get: {
        tags: ["Events"],
        summary: "List events",
        operationId: "list_events",
        parameters: [
          { name: "when", in: "query", schema: { type: "string", enum: ["upcoming", "past"] } },
          { name: "kind", in: "query", schema: { type: "string" } },
        ],
        responses: {
          "200": {
            description: "Events matching the filters",
            content: {
              "application/json": {
                schema: { type: "array", items: { $ref: "#/components/schemas/EventSummary" } },
              },
            },
          },
        },
      },
    },
    "/api/me": {
      get: {
        tags: ["Me"],
        summary: "The signed-in visitor",
        operationId: "get_me",
        security: [{ SessionAuth: [] }],
        responses: {
          "200": { description: "Signed in", content: { "application/json": { schema: { type: "object" } } } },
          "401": { description: "Not signed in" },
        },
      },
    },
    "/api/guilds/{guild_id}/members": {
      get: {
        tags: ["Bot"],
        summary: "List guild members",
        operationId: "bot_list_members",
        security: [{ ApiKeyAuth: [] }],
        parameters: [{ name: "guild_id", in: "path", required: true, schema: { type: "string" } }],
        responses: { "200": { description: "The guild's members" } },
      },
    },
  },
  components: {
    securitySchemes: {
      ApiKeyAuth: { type: "apiKey", in: "header", name: "X-API-Key" },
      SessionAuth: { type: "apiKey", in: "cookie", name: "session" },
    },
    schemas: {
      EventSummary: {
        type: "object",
        required: ["id", "title", "starts_at"],
        properties: {
          id: { type: "string" },
          title: { type: "string" },
          starts_at: { type: "string", format: "date-time" },
        },
      },
    },
  },
};

export const test = base.extend<{ site: Site }>({
  site: async ({ context, baseURL }, use) => {
    let me: Me | null = null;
    let addons = ADDONS;
    let recruiting = RECRUITING;
    let marketReportOverride: MarketReport | null | "default" = "default";
    let officers = GUILD_OFFICERS;
    // A per-test copy: the payouts "paid" handler mutates this, and a shared RECRUITMENT_PAYOUTS array would leak
    // that into the next test.
    const recruitmentPayouts = RECRUITMENT_PAYOUTS.map((p) => Object.assign({}, p));
    let calendarToken = "mock-calendar-token";
    let awayRanges: AwayRange[] = [];
    // A per-test copy: the raid chart's PATCH handler mutates this, and a shared SIGNUPS array would leak those
    // group/bench changes into the next test.
    const signups = SIGNUPS.map((s) => Object.assign({}, s));
    // The raid chart's officer-set gear floor; PUT /api/raid-readiness mutates this per test.
    let minItemLevel: number | null = MIN_ITEM_LEVEL;
    // Per-test copies, mutated by the officer sync console and the account page's character CRUD.
    const epgpCharacters = EPGP_CHARACTERS.map((c) => Object.assign({}, c));
    const epgpRoster = EPGP_ROSTER.map((m) => Object.assign({}, m));
    const epgpSyncTokens = EPGP_SYNC_TOKENS.map((t) => Object.assign({}, t));
    const mcpTokens = MCP_TOKENS.map((t) => Object.assign({}, t));
    let deviceAuth = { ...EPGP_DEVICE_AUTHORIZATION };
    let deviceAuthPolled = false;
    const DEVICE_CODE = "mock-device-code";
    const epgpRecruits = EPGP_RECRUITS.map((r) =>
      Object.assign({}, r, { checklist: { ...r.checklist }, votes: [...r.votes] }),
    );
    let guildAnnouncements = GUILD_ANNOUNCEMENTS.map((a) => Object.assign({}, a));
    let myCharacters: EpgpCharacter[] = [];
    let myWishlist: ItemWish[] = [];
    let myAuctionWatches: AuctionWatch[] = AUCTION_WATCHES.map((w) => Object.assign({}, w));
    let nextCharacterId = 100;
    let talentBuilds: TalentBuild[] = TALENT_BUILDS.map((b) => Object.assign({}, b));
    let nextTalentBuildId = 100;
    // Per-test copies: the Incidents panel's create/edit/add-case/remove-case handlers mutate these.
    const gmCases = GM_CASES.map((c) => Object.assign({}, c));
    let gmIncidents = GM_INCIDENTS.map((i) => Object.assign({}, i));
    let nextIncidentNumber = gmIncidents.length + 1;
    const unmocked: string[] = [];
    const errors: string[] = [];
    // Soft reserves: one mutable sheet (deep-cloned so a settings/entry mutation in one test never leaks into the
    // next) and the viewer's token-identified entry (set by PUT /entry when they're not signed in).
    const unlistedRuns = new Set<string>();
    let softresSheet: SoftresSheet = JSON.parse(JSON.stringify(SOFTRES_SHEET));
    let creatorDiscordId: string | null = null;
    let softresDeleted = false;
    const softresSummary = () => ({
      code: softresSheet.code,
      title: softresSheet.title,
      raid: softresSheet.raid,
      raid_name: softresSheet.raid_name,
      starts_at: softresSheet.starts_at,
      locked: softresSheet.locked,
      entry_count: softresSheet.entries.length,
      leader_name: softresSheet.leader_name,
      created_at: softresSheet.created_at,
      ended_at: softresSheet.ended_at,
    });
    let softresMyEntryId: string | null = null;
    let softresMyToken: string | null = null;
    // Resolves the viewer's own entry: a signed-in member always sees their tracked entry; an anonymous (typed-name)
    // viewer only sees it when their request carries the token this mock handed back on create.
    const softresMine = (token: string | null): SoftresEntry | null => {
      if (softresMyEntryId === null) {
        return null;
      }
      const entry = softresSheet.entries.find((e) => e.id === softresMyEntryId) ?? null;
      if (!entry) {
        return null;
      }
      return me || (token && token === softresMyToken) ? entry : null;
    };
    const softresView = (token: string | null): SoftresSheet => {
      const canManage = Boolean(me && (me.is_officer || me.discord_id === creatorDiscordId));
      const hidden = softresSheet.hide_reserves && !softresSheet.locked && !canManage;
      return {
        ...softresSheet,
        can_manage: canManage,
        mine: softresMine(token),
        hidden,
        entries: hidden ? [] : softresSheet.entries,
        entry_count: softresSheet.entries.length,
      };
    };

    // Nothing reaches any other host (Discord, CDNs, Cloudflare's analytics beacon): the site under test is the only
    // origin. An empty answer rather than an abort, so the browser doesn't log a load failure for it.
    const origin = new URL(baseURL ?? "http://localhost").origin;
    await context.route(
      (url) => url.origin !== origin,
      (route) => route.fulfill({ status: 204 }),
    );
    await context.route("https://wow.zamimg.com/images/wow/icons/**", (route) =>
      route.fulfill({
        contentType: "image/svg+xml",
        body: '<svg xmlns="http://www.w3.org/2000/svg" width="56" height="56"><rect width="56" height="56" fill="#345"/></svg>',
      }),
    );
    await context.route("**/api/**", async (route) => {
      const request = route.request();
      const url = new URL(request.url());
      const path = url.pathname;
      const method = request.method();

      if (path === "/api/me") {
        return me ? json(route, me) : json(route, { detail: "Not signed in" }, 401);
      }
      if (path === "/api/discord/live") {
        return json(route, LIVE);
      }
      if (path === "/api/discord/online") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_guild_member) {
          return json(route, { detail: "Not a guild member" }, 403);
        }
        return json(route, ONLINE);
      }
      if (path === "/api/addons" && method === "GET") {
        return json(route, addons);
      }
      if (path === "/api/recruiting" && method === "GET") {
        return json(route, recruiting);
      }
      if (path === "/api/recruiting" && method === "PUT") {
        recruiting = { ...JSON.parse(request.postData() ?? "{}"), updated_at: new Date().toISOString() };
        return json(route, recruiting);
      }
      if (path === "/api/me/calendar" && method === "GET") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        return json(route, { token: calendarToken, url: `${origin}/api/calendar/${calendarToken}.ics` });
      }
      if (path === "/api/me/calendar/rotate" && method === "POST") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        calendarToken = `mock-calendar-token-${Date.now()}`;
        return json(route, { token: calendarToken, url: `${origin}/api/calendar/${calendarToken}.ics` });
      }
      if (path === "/api/me/away" && method === "GET") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        return json(route, awayRanges);
      }
      if (path === "/api/me/away" && method === "POST") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        const body = JSON.parse(request.postData() ?? "{}");
        const created: AwayRange = { id: `away-${awayRanges.length + 1}`, note: null, ...body };
        awayRanges = [...awayRanges, created].toSorted((a, b) => a.start_date.localeCompare(b.start_date));
        return json(route, created, 201);
      }
      const awayDeleteMatch = /^\/api\/me\/away\/([^/]+)$/.exec(path);
      if (awayDeleteMatch && method === "DELETE") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!awayRanges.some((range) => range.id === awayDeleteMatch[1])) {
          return json(route, { detail: "No such away range" }, 404);
        }
        awayRanges = awayRanges.filter((range) => range.id !== awayDeleteMatch[1]);
        return route.fulfill({ status: 204 });
      }
      if (path === "/api/event-series" && method === "GET") {
        return json(route, []);
      }
      if (path === "/api/events" && method === "GET") {
        const now = Date.now();
        const when = url.searchParams.get("when");
        const kind = url.searchParams.get("kind");
        const events = EVENTS.filter((e) =>
          when === "past" ? Date.parse(e.starts_at) < now : Date.parse(e.starts_at) >= now,
        )
          .filter((e) => !kind || e.kind === kind)
          .map((e) => (me ? e : anonymousSummary(e)));
        return json(route, events);
      }
      const eventMatch = /^\/api\/events\/([^/]+)$/.exec(path);
      if (eventMatch && method === "GET") {
        const event = EVENTS.find((e) => e.id === eventMatch[1]);
        if (!event) {
          return json(route, { detail: "No such event" }, 404);
        }
        // Mirrors the real API: below_minimum is derived from the event's current min_item_level, not stored.
        const liveSignups = signups.map((s) =>
          s.readiness
            ? {
                ...s,
                readiness: {
                  ...s.readiness,
                  below_minimum:
                    s.readiness.item_level !== null && minItemLevel !== null && s.readiness.item_level < minItemLevel,
                },
              }
            : s,
        );
        const detail = { ...eventDetail(event, minItemLevel), signups: liveSignups };
        return json(route, me ? detail : anonymousDetail(detail));
      }
      const recruitmentMatch = /^\/api\/events\/([^/]+)\/recruitment$/.exec(path);
      if (recruitmentMatch && method === "GET") {
        if (!me?.is_guild_member) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (recruitmentMatch[1] !== RECRUITMENT_DRIVE.event_id) {
          return json(route, { detail: "Not a recruitment drive" }, 404);
        }
        return json(route, RECRUITMENT_DRIVE);
      }
      if (path === "/api/recruitment/payouts" && method === "GET") {
        if (!me?.is_officer) {
          return json(route, { detail: "Officers only" }, 401);
        }
        return json(route, recruitmentPayouts);
      }
      if (path === "/api/recruitment/payouts/paid" && method === "POST") {
        if (!me?.is_officer) {
          return json(route, { detail: "Officers only" }, 401);
        }
        const body = JSON.parse(request.postData() ?? "{}") as RecruitPayoutMarkPaid;
        const target = recruitmentPayouts.find((p) => p.event_id === body.event_id && p.inviter === body.inviter);
        if (target) {
          target.paid_at = new Date().toISOString();
          target.paid_by = me?.display_name ?? "Officer";
          target.paid_via = "site";
        }
        return route.fulfill({ status: 204 });
      }
      if (path === "/api/raid-readiness" && method === "PUT") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_officer) {
          return json(route, { detail: "Only officers can set this" }, 403);
        }
        const body = JSON.parse(request.postData() ?? "{}");
        minItemLevel = body.min_item_level ?? null;
        return json(route, { min_item_level: minItemLevel });
      }
      if (/^\/api\/events\/[^/]+\/signup$/.test(path) && method === "PUT") {
        return json(route, { ...eventDetail(EVENTS[0]).signups[0], ...JSON.parse(request.postData() ?? "{}") });
      }
      const chartMatch = /^\/api\/events\/[^/]+\/signups\/([^/]+)$/.exec(path);
      if (chartMatch && method === "PATCH") {
        const target = signups.find((s) => s.id === chartMatch[1]);
        if (!target) {
          return json(route, { detail: "No such signup" }, 404);
        }
        Object.assign(target, JSON.parse(request.postData() ?? "{}"));
        return json(route, target);
      }
      if (path === "/api/gm/members") {
        return json(route, GM_MEMBERS);
      }
      const memberMatch = /^\/api\/gm\/members\/(\d+)$/.exec(path);
      if (memberMatch) {
        const member = GM_MEMBERS.find((m) => m.id === Number(memberMatch[1]));
        return member ? json(route, gmMemberDetail(member)) : json(route, { detail: "No such member" }, 404);
      }
      if (path === "/api/gm/log") {
        return json(route, { entries: [], next_before: null });
      }
      if (path === "/api/gm/cases") {
        return json(route, gmCases);
      }
      const caseMatch = /^\/api\/gm\/cases\/(\d+)$/.exec(path);
      if (caseMatch && method === "PATCH") {
        const target = gmCases.find((c) => c.case_number === Number(caseMatch[1]));
        if (!target) {
          return json(route, { detail: "No such case" }, 404);
        }
        Object.assign(target, JSON.parse(request.postData() ?? "{}"));
        return json(route, target);
      }
      const transcriptMatch = /^\/api\/gm\/cases\/(\d+)\/transcript$/.exec(path);
      if (transcriptMatch) {
        const target = gmCases.find((c) => c.case_number === Number(transcriptMatch[1]));
        if (!target) {
          return json(route, { detail: "No such case" }, 404);
        }
        return json(route, target.has_transcript ? CASE_TRANSCRIPT : []);
      }
      if (path === "/api/gm/incidents" && method === "GET") {
        return json(route, gmIncidents);
      }
      if (path === "/api/gm/incidents" && method === "POST") {
        const body = JSON.parse(request.postData() ?? "{}") as { title: string; case_numbers: number[] };
        const incidentNumber = nextIncidentNumber++;
        for (const caseNumber of body.case_numbers) {
          const target = gmCases.find((c) => c.case_number === caseNumber);
          if (!target) {
            return json(route, { detail: `No case #${caseNumber}` }, 404);
          }
          target.incident_number = incidentNumber;
        }
        const now = new Date().toISOString();
        const incident = {
          incident_number: incidentNumber,
          title: body.title,
          status: "open" as const,
          notes: null,
          created_at: now,
          updated_at: now,
          case_count: body.case_numbers.length,
          people: [],
        };
        gmIncidents = [incident, ...gmIncidents];
        return json(route, gmIncidentDetail(incident), 201);
      }
      const incidentMatch = /^\/api\/gm\/incidents\/(\d+)$/.exec(path);
      if (incidentMatch && method === "GET") {
        const incident = gmIncidents.find((i) => i.incident_number === Number(incidentMatch[1]));
        return incident ? json(route, gmIncidentDetail(incident)) : json(route, { detail: "No such incident" }, 404);
      }
      if (incidentMatch && method === "PATCH") {
        const incident = gmIncidents.find((i) => i.incident_number === Number(incidentMatch[1]));
        if (!incident) {
          return json(route, { detail: "No such incident" }, 404);
        }
        Object.assign(incident, JSON.parse(request.postData() ?? "{}"));
        return json(route, gmIncidentDetail(incident));
      }
      const incidentCasesMatch = /^\/api\/gm\/incidents\/(\d+)\/cases$/.exec(path);
      if (incidentCasesMatch && method === "POST") {
        const incident = gmIncidents.find((i) => i.incident_number === Number(incidentCasesMatch[1]));
        if (!incident) {
          return json(route, { detail: "No such incident" }, 404);
        }
        const body = JSON.parse(request.postData() ?? "{}") as { case_number: number };
        const target = gmCases.find((c) => c.case_number === body.case_number);
        if (!target) {
          return json(route, { detail: `No case #${body.case_number}` }, 404);
        }
        target.incident_number = incident.incident_number;
        return json(route, gmIncidentDetail(incident), 201);
      }
      const incidentCaseMatch = /^\/api\/gm\/incidents\/(\d+)\/cases\/(\d+)$/.exec(path);
      if (incidentCaseMatch && method === "DELETE") {
        const incident = gmIncidents.find((i) => i.incident_number === Number(incidentCaseMatch[1]));
        if (!incident) {
          return json(route, { detail: "No such incident" }, 404);
        }
        const target = gmCases.find((c) => c.case_number === Number(incidentCaseMatch[2]));
        if (target) {
          target.incident_number = null;
        }
        return json(route, gmIncidentDetail(incident));
      }
      if (path === "/api/attendance/events") {
        return json(route, ATTENDANCE_EVENTS);
      }
      const attendanceMatch = /^\/api\/events\/([^/]+)\/attendance$/.exec(path);
      if (attendanceMatch && (method === "GET" || method === "PUT")) {
        const summary = ATTENDANCE_EVENTS.find((e) => e.id === attendanceMatch[1]) ?? ATTENDANCE_EVENTS[0];
        if (method === "PUT") {
          const body = JSON.parse(request.postData() ?? "{}") as AttendanceMark;
          const detail = attendanceDetail({
            ...summary,
            attendance_taken_at: new Date().toISOString(),
            needs_attendance: false,
          });
          detail.signups = detail.signups.map((s) => {
            const entry = body.entries.find((e) => e.signup_id === s.signup_id);
            return entry ? { ...s, attended: entry.attended } : s;
          });
          return json(route, detail);
        }
        return json(route, attendanceDetail(summary));
      }
      if (path === "/api/attendance/report") {
        return json(route, ATTENDANCE_REPORT);
      }
      if (path === "/api/attendance/trends") {
        return json(route, ATTENDANCE_TRENDS);
      }
      if (path === "/api/heroes" && method === "GET") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        return json(route, heroLeaderboard(url.searchParams.get("season") ?? "season-one"));
      }
      const heroMatch = /^\/api\/heroes\/(\d+)$/.exec(path);
      if (heroMatch && method === "GET") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        const row = HEROES.find((h: HeroRow) => h.member_id === Number(heroMatch[1]));
        return row ? json(route, heroProfile(row)) : json(route, { detail: "No such member" }, 404);
      }
      const heroActivityMatch = /^\/api\/heroes\/(\d+)\/activity$/.exec(path);
      if (heroActivityMatch && method === "GET") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        const row = HEROES.find((h: HeroRow) => h.member_id === Number(heroActivityMatch[1]));
        return row ? json(route, heroActivity(row)) : json(route, { detail: "No such member" }, 404);
      }
      if (path === "/api/stats" && method === "GET") {
        if (!me?.is_officer) {
          return json(route, { detail: "Officers only" }, 401);
        }
        return json(route, { ...GUILD_STATS, range: (url.searchParams.get("range") ?? "30d") as GuildStats["range"] });
      }
      if (path === "/api/groups/stats" && method === "GET") {
        if (!me?.is_officer) {
          return json(route, { detail: "Officers only" }, 401);
        }
        return json(route, { ...GROUP_STATS, days: Number(url.searchParams.get("days") ?? "30") });
      }
      if (path === "/api/groups/sessions" && method === "GET") {
        if (!me?.is_officer) {
          return json(route, { detail: "Officers only" }, 401);
        }
        const before = url.searchParams.get("before");
        const limit = Number(url.searchParams.get("limit") ?? "50");
        const sorted = GROUP_SESSIONS.toSorted((a, b) => b.started_at.localeCompare(a.started_at));
        const filtered = before ? sorted.filter((s) => s.started_at < before) : sorted;
        return json(route, filtered.slice(0, limit));
      }
      const groupSessionMatch = /^\/api\/groups\/sessions\/([^/]+)$/.exec(path);
      if (groupSessionMatch && method === "GET") {
        if (!me?.is_officer) {
          return json(route, { detail: "Officers only" }, 401);
        }
        const session = GROUP_SESSIONS.find((s) => s.id === groupSessionMatch[1]);
        return session ? json(route, groupSessionDetail(session)) : json(route, { detail: "No such session" }, 404);
      }
      if (path === "/api/groups/leaderboard" && method === "GET") {
        return json(route, GROUP_LEADERBOARD);
      }
      if (path === "/api/epgp/standings" && method === "GET") {
        return json(route, { generated_at: new Date().toISOString(), rules: EPGP_RULES, rows: EPGP_STANDINGS });
      }
      if (path === "/api/epgp/loot" && method === "GET") {
        const itemId = url.searchParams.get("item_id");
        const memberId = url.searchParams.get("member_id");
        const responseFilter = url.searchParams.get("response");
        const instanceName = url.searchParams.get("instance_name");
        const encounterName = url.searchParams.get("encounter_name");
        const q = url.searchParams.get("q")?.toLowerCase();
        const since = url.searchParams.get("since");
        const before = url.searchParams.get("before");
        const voided = url.searchParams.get("voided");
        const limit = Number(url.searchParams.get("limit") ?? 50) || 50;
        const page = Number(url.searchParams.get("page") ?? 1) || 1;
        let items = EPGP_LOOT;
        if (itemId) {
          items = items.filter((item) => item.item_id === Number(itemId));
        }
        if (memberId) {
          items = items.filter((item) => item.member_id === Number(memberId));
        }
        if (responseFilter) {
          items = items.filter((item) => item.response === responseFilter);
        }
        if (instanceName) {
          items = items.filter((item) => item.instance_name === instanceName);
        }
        if (encounterName) {
          items = items.filter((item) => item.encounter_name === encounterName);
        }
        if (q) {
          items = items.filter((item) => item.item_name.toLowerCase().includes(q));
        }
        if (since) {
          items = items.filter((item) => item.at >= since);
        }
        if (before) {
          items = items.filter((item) => item.at <= before);
        }
        if (voided === "true") {
          items = items.filter((item) => item.voided);
        } else if (voided === "false") {
          items = items.filter((item) => !item.voided);
        }
        const total = items.length;
        const pageCount = Math.max(1, Math.ceil(total / limit));
        const paged = items.slice((page - 1) * limit, page * limit);
        return json(route, { items: paged, page, page_count: pageCount, total });
      }
      if (path === "/api/epgp/ledger" && method === "GET") {
        const memberId = url.searchParams.get("member_id");
        const character = url.searchParams.get("character");
        let entries = EPGP_LEDGER;
        if (memberId) {
          entries = entries.filter((entry) => entry.member_id === Number(memberId));
        } else if (character) {
          entries = entries.filter((entry) => entry.character?.toLowerCase() === character.toLowerCase());
        }
        return json(route, { entries });
      }
      if (path === "/api/items" && method === "GET") {
        const q = url.searchParams.get("q") ?? "";
        if (q.length < 3 || q.length > 100) {
          return json(route, { detail: "q must be 3-100 characters" }, 400);
        }
        const qualities = url.searchParams.getAll("quality");
        const slot = url.searchParams.get("slot");
        const page = Number(url.searchParams.get("page") ?? 1);
        const matches = ITEMS.filter(
          (item) =>
            item.name.toLowerCase().includes(q.toLowerCase()) &&
            (qualities.length === 0 || qualities.includes(item.quality)) &&
            (!slot || item.inventory_type === slot),
        );
        return json(route, itemSearch(matches, page));
      }
      const itemMatch = /^\/api\/items\/(\d+)$/.exec(path);
      if (itemMatch && method === "GET") {
        const item: Item | undefined = ITEMS.find((candidate) => candidate.item_id === Number(itemMatch[1]));
        return item ? json(route, item) : json(route, { detail: "No such item" }, 404);
      }
      const wishersMatch = /^\/api\/items\/(\d+)\/wishers$/.exec(path);
      if (wishersMatch && method === "GET") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_officer) {
          return json(route, { detail: "Officers only" }, 403);
        }
        const wishers = Number(wishersMatch[1]) === ITEMS[0]?.item_id ? ITEM_WISHERS : [];
        return json(route, wishers);
      }
      if (path === "/api/characters/boards" && method === "GET") {
        return json(route, HERO_BOARDS);
      }
      if (path === "/api/characters/milestones" && method === "GET") {
        return json(route, CHARACTER_MILESTONES);
      }
      if (path === "/api/characters/" && method === "GET") {
        const q = url.searchParams.get("q");
        if (q !== null) {
          if (q.length < 2 || q.length > 60) {
            return json(route, { detail: "q must be 2-60 characters" }, 400);
          }
          const needle = q.toLowerCase();
          const matches = CHARACTERS.filter(
            (c) => `${c.name} ${c.surname}`.toLowerCase().includes(needle) || c.slug.includes(needle),
          );
          return json(route, matches.slice(0, 25));
        }
        const roster = CHARACTERS.filter((c) => c.in_roster).toSorted(
          (a, b) => (a.guild_rank ?? 99) - (b.guild_rank ?? 99),
        );
        return json(route, roster);
      }
      const characterModelMatch = /^\/api\/characters\/([^/]+)\/model$/.exec(path);
      if (characterModelMatch && method === "GET") {
        const found = CHARACTER_PAGES.find((c) => c.slug === characterModelMatch[1] && c.sheet !== null);
        return found
          ? json(route, CHARACTER_MODEL)
          : json(route, { detail: `Battle.net has no appearance for ${characterModelMatch[1]}` }, 404);
      }
      const characterMatch = /^\/api\/characters\/([^/]+)$/.exec(path);
      if (characterMatch && method === "GET") {
        const slug = characterMatch[1] ?? "";
        const found = CHARACTER_PAGES.find((c) => c.slug === slug);
        if (found) {
          return json(route, found);
        }
        if (!/^[^\s/?#-]+-[^\s/?#-]+$/.test(slug)) {
          return json(route, { detail: "slug must be name-surname" }, 400);
        }
        return json(
          route,
          { detail: `Battle.net has no character ${slug}. It publishes a character some time after it logs out.` },
          404,
        );
      }
      if (path === "/api/quests/areas" && method === "GET") {
        return json(route, QUEST_AREA_SUMMARIES);
      }
      const questAreaMatch = /^\/api\/quests\/areas\/(\d+)$/.exec(path);
      if (questAreaMatch && method === "GET") {
        const area = QUEST_AREAS.find((a) => a.id === Number(questAreaMatch[1]));
        return area ? json(route, area) : json(route, { detail: "No such quest area" }, 404);
      }
      if (path === "/api/quests/search" && method === "GET") {
        const q = (url.searchParams.get("q") ?? "").trim().toLowerCase();
        const limit = Number(url.searchParams.get("limit") ?? "10");
        const matches = q ? QUEST_SEARCH_RESULTS.filter((r) => r.title.toLowerCase().includes(q)) : [];
        return json(route, matches.slice(0, limit));
      }
      const questMatch = /^\/api\/quests\/(\d+)$/.exec(path);
      if (questMatch && method === "GET") {
        const quest = QUESTS.find((q) => q.id === Number(questMatch[1]));
        return quest ? json(route, quest) : json(route, { detail: "No such quest" }, 404);
      }
      if (path === "/api/achievements/categories" && method === "GET") {
        return json(route, ACHIEVEMENT_CATEGORIES);
      }
      const achievementCategoryMatch = /^\/api\/achievements\/categories\/(\d+)$/.exec(path);
      if (achievementCategoryMatch && method === "GET") {
        return Number(achievementCategoryMatch[1]) === ACHIEVEMENT_CATEGORY_DETAIL.id
          ? json(route, ACHIEVEMENT_CATEGORY_DETAIL)
          : json(route, { detail: "No such achievement category" }, 404);
      }
      const achievementMatch = /^\/api\/achievements\/(\d+)$/.exec(path);
      if (achievementMatch && method === "GET") {
        const achievement = ACHIEVEMENTS.find((a) => a.id === Number(achievementMatch[1]));
        return achievement ? json(route, achievement) : json(route, { detail: "No such achievement" }, 404);
      }
      if (path === "/api/professions/" && method === "GET") {
        return json(route, PROFESSIONS);
      }
      const professionMatch = /^\/api\/professions\/(\d+)$/.exec(path);
      if (professionMatch && method === "GET") {
        const tier = PROFESSION_SKILL_TIERS[Number(professionMatch[1])];
        return tier ? json(route, tier) : json(route, { detail: "No such profession" }, 404);
      }
      const recipeMatch = /^\/api\/recipes\/(\d+)$/.exec(path);
      if (recipeMatch && method === "GET") {
        const recipe = RECIPES.find((r) => r.recipe_id === Number(recipeMatch[1]));
        return recipe ? json(route, recipe) : json(route, { detail: "No such recipe" }, 404);
      }
      if (path === "/api/auctions/prices" && method === "GET") {
        const ids = (url.searchParams.get("ids") ?? "")
          .split(",")
          .map((raw) => Number(raw))
          .filter((id) => Number.isInteger(id) && id > 0);
        if (ids.length === 0 || ids.length > 200) {
          return json(route, { detail: "ids must have 1-200 entries" }, 400);
        }
        return json(route, { prices: ids.map((id) => auctionPriceSummary(id)) });
      }
      const auctionPriceMatch = /^\/api\/auctions\/prices\/(\d+)$/.exec(path);
      if (auctionPriceMatch && method === "GET") {
        const itemId = Number(auctionPriceMatch[1]);
        return json(
          route,
          AUCTION_PRICES[itemId] ?? {
            item_id: itemId,
            unit_price: null,
            quantity_total: 0,
            houses: [],
            trend: [],
            updated_at: null,
          },
        );
      }
      if (path === "/api/game/classes" && method === "GET") {
        return json(route, GAME_CLASSES);
      }
      if (path === "/api/beasts/families" && method === "GET") {
        return json(route, BEAST_FAMILIES);
      }
      if (path === "/api/beasts/" && method === "GET") {
        const familyId = url.searchParams.get("family_id");
        const q = url.searchParams.get("q");
        const limit = url.searchParams.get("limit");
        let beasts = BEASTS;
        if (familyId) {
          beasts = beasts.filter((beast) => beast.family_id === Number(familyId));
        }
        if (q) {
          const folded = q.toLowerCase();
          beasts = beasts
            .filter((beast) => beast.name.toLowerCase().includes(folded))
            .toSorted((a, b) => {
              const aPrefix = a.name.toLowerCase().startsWith(folded);
              const bPrefix = b.name.toLowerCase().startsWith(folded);
              return aPrefix === bPrefix ? a.name.localeCompare(b.name) : aPrefix ? -1 : 1;
            });
        }
        if (limit) {
          beasts = beasts.slice(0, Number(limit));
        }
        return json(route, beasts);
      }
      const beastMatch = /^\/api\/beasts\/(\d+)$/.exec(path);
      if (beastMatch && method === "GET") {
        const beast = BEASTS.find((b) => b.id === Number(beastMatch[1]));
        return beast ? json(route, beast) : json(route, { detail: "No such tameable beast" }, 404);
      }
      if (path === "/api/epgp/progression" && method === "GET") {
        return json(route, { instances: EPGP_PROGRESSION });
      }
      if (path === "/api/epgp/imports" && method === "POST") {
        if (!me?.is_officer) {
          return json(route, { detail: "Officers only" }, 401);
        }
        return json(route, epgpImportResult());
      }
      if (path === "/api/epgp/game-import" && method === "GET") {
        if (!me?.is_officer) {
          return json(route, { detail: "Officers only" }, 401);
        }
        return json(route, { payload: "SQI1:bW9jay1pbXBvcnQtc3RyaW5n", generated_at: new Date().toISOString() });
      }
      if (path === "/api/epgp/adjustments" && method === "POST") {
        if (!me?.is_officer) {
          return json(route, { detail: "Officers only" }, 401);
        }
        const body = JSON.parse(request.postData() ?? "{}") as EpgpAdjustmentCreate;
        return json(route, {
          id: `adjust-${Date.now()}`,
          at: new Date().toISOString(),
          kind: body.kind,
          amount: body.amount,
          decayed: body.amount,
          reason: "adjust",
          note: body.reason,
          character: null,
          member_id: body.member_id,
          member_name: epgpRoster.find((m) => m.member_id === body.member_id)?.name ?? null,
          officer: me.display_name,
          item_name: null,
          voided: false,
        });
      }
      if (path === "/api/epgp/characters" && method === "GET") {
        if (!me?.is_officer) {
          return json(route, { detail: "Officers only" }, 401);
        }
        return json(route, { characters: epgpCharacters });
      }
      const epgpCharacterMatch = /^\/api\/epgp\/characters\/([^/]+)$/.exec(path);
      if (epgpCharacterMatch && method === "PUT") {
        if (!me?.is_officer) {
          return json(route, { detail: "Officers only" }, 401);
        }
        const target = epgpCharacters.find((c) => c.id === epgpCharacterMatch[1]);
        if (!target) {
          return json(route, { detail: "No such character" }, 404);
        }
        const body = JSON.parse(request.postData() ?? "{}") as { member_id: number | null; is_main: boolean };
        target.member_id = body.member_id;
        target.member_name = epgpRoster.find((m) => m.member_id === body.member_id)?.name ?? null;
        target.is_main = body.is_main;
        return json(route, target);
      }
      if (path === "/api/epgp/roster" && method === "GET") {
        if (!me?.is_officer) {
          return json(route, { detail: "Officers only" }, 401);
        }
        return json(route, { members: epgpRoster });
      }
      const epgpRosterMatch = /^\/api\/epgp\/roster\/(\d+)$/.exec(path);
      if (epgpRosterMatch && method === "PUT") {
        if (!me?.is_officer) {
          return json(route, { detail: "Officers only" }, 401);
        }
        const target = epgpRoster.find((m) => m.member_id === Number(epgpRosterMatch[1]));
        if (!target) {
          return json(route, { detail: "No such member" }, 404);
        }
        const body = JSON.parse(request.postData() ?? "{}") as { raid_status: "trial" | "raider" | null };
        target.raid_status = body.raid_status;
        target.trial_started_at = body.raid_status === "trial" ? new Date().toISOString() : null;
        return json(route, target);
      }
      if (path === "/api/epgp/sync-tokens" && method === "GET") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_guild_member) {
          return json(route, { detail: "Not a guild member" }, 403);
        }
        return json(route, { tokens: epgpSyncTokens });
      }
      if (path === "/api/epgp/sync-tokens" && method === "POST") {
        if (!me?.is_officer) {
          return json(route, { detail: "Officers only" }, 403);
        }
        const body = JSON.parse(request.postData() ?? "{}") as { name: string };
        const id = `token-${epgpSyncTokens.length + 1}`;
        epgpSyncTokens.push({ id, name: body.name, created_at: new Date().toISOString(), last_used_at: null });
        return json(route, { id, name: body.name, token: `sqs_${"x".repeat(40)}` }, 201);
      }
      if (path === "/api/private-apps" && method === "GET") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        return json(route, []);
      }
      const epgpTokenDeleteMatch = /^\/api\/epgp\/sync-tokens\/([^/]+)$/.exec(path);
      if (epgpTokenDeleteMatch && method === "DELETE") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_guild_member) {
          return json(route, { detail: "Not a guild member" }, 403);
        }
        const index = epgpSyncTokens.findIndex((t) => t.id === epgpTokenDeleteMatch[1]);
        if (index === -1) {
          return json(route, { detail: "No such token" }, 404);
        }
        epgpSyncTokens.splice(index, 1);
        return route.fulfill({ status: 204 });
      }
      if (path === "/api/me/mcp-tokens" && method === "GET") {
        if (!me?.is_officer) {
          return json(route, { detail: "Officers only" }, 401);
        }
        return json(route, { tokens: mcpTokens });
      }
      if (path === "/api/me/mcp-tokens" && method === "POST") {
        if (!me?.is_officer) {
          return json(route, { detail: "Officers only" }, 401);
        }
        const body = JSON.parse(request.postData() ?? "{}") as { name: string };
        const id = `mcp-token-${mcpTokens.length + 1}`;
        mcpTokens.push({ id, name: body.name, created_at: new Date().toISOString(), last_used_at: null });
        return json(route, { id, name: body.name, token: `sqm_${"x".repeat(40)}` }, 201);
      }
      const mcpTokenDeleteMatch = /^\/api\/me\/mcp-tokens\/([^/]+)$/.exec(path);
      if (mcpTokenDeleteMatch && method === "DELETE") {
        if (!me?.is_officer) {
          return json(route, { detail: "Officers only" }, 401);
        }
        const index = mcpTokens.findIndex((t) => t.id === mcpTokenDeleteMatch[1]);
        if (index === -1) {
          return json(route, { detail: "No such token" }, 404);
        }
        mcpTokens.splice(index, 1);
        return route.fulfill({ status: 204 });
      }
      if (path === "/api/epgp/device-authorizations" && method === "POST") {
        const body = JSON.parse(request.postData() ?? "{}") as { device_name: string };
        deviceAuth = { ...EPGP_DEVICE_AUTHORIZATION, device_name: body.device_name, status: "pending" };
        deviceAuthPolled = false;
        return json(
          route,
          {
            device_code: DEVICE_CODE,
            user_code: deviceAuth.user_code,
            verification_uri: `${origin}/companion/authorize/`,
            verification_uri_complete: `${origin}/companion/authorize/?code=${deviceAuth.user_code}`,
            expires_in: 600,
            interval: 5,
          },
          201,
        );
      }
      if (path === "/api/epgp/device-authorizations/token" && method === "POST") {
        const body = JSON.parse(request.postData() ?? "{}") as { device_code: string };
        if (body.device_code !== DEVICE_CODE) {
          return json(route, { status: "expired", token: null, name: null });
        }
        if (deviceAuth.status === "approved" && !deviceAuthPolled) {
          deviceAuthPolled = true;
          return json(route, {
            status: "approved",
            token: `sqs_${"x".repeat(40)}`,
            name: `SideQuest Companion on ${deviceAuth.device_name}`,
          });
        }
        if (deviceAuth.status === "approved") {
          return json(route, { status: "expired", token: null, name: null });
        }
        return json(route, { status: deviceAuth.status, token: null, name: null });
      }
      const deviceAuthStatusMatch = /^\/api\/epgp\/device-authorizations\/([^/]+)$/.exec(path);
      if (deviceAuthStatusMatch && method === "GET") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_guild_member) {
          return json(route, { detail: "Not a guild member" }, 403);
        }
        if (deviceAuthStatusMatch[1].replaceAll("-", "").toUpperCase() !== deviceAuth.user_code.replaceAll("-", "")) {
          return json(route, { detail: "No such device authorization" }, 404);
        }
        return json(route, deviceAuth);
      }
      const deviceAuthApproveMatch = /^\/api\/epgp\/device-authorizations\/([^/]+)\/approve$/.exec(path);
      if (deviceAuthApproveMatch && method === "POST") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_guild_member) {
          return json(route, { detail: "Not a guild member" }, 403);
        }
        deviceAuth = { ...deviceAuth, status: "approved" };
        return route.fulfill({ status: 204 });
      }
      const deviceAuthDenyMatch = /^\/api\/epgp\/device-authorizations\/([^/]+)\/deny$/.exec(path);
      if (deviceAuthDenyMatch && method === "POST") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_guild_member) {
          return json(route, { detail: "Not a guild member" }, 403);
        }
        deviceAuth = { ...deviceAuth, status: "denied" };
        return route.fulfill({ status: 204 });
      }
      if (path === "/api/guild/roster" && method === "GET") {
        if (!me?.is_guild_member) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        return json(route, GUILD_ROSTER);
      }
      if (path === "/api/guild/crafters" && method === "GET") {
        if (!me?.is_guild_member) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        return json(route, GUILD_CRAFTERS);
      }
      if (path === "/api/guild/directory" && method === "GET") {
        if (!me?.is_guild_member) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        return json(route, GUILD_DIRECTORY);
      }
      if (path === "/api/guild/market" && method === "GET") {
        if (!me?.is_guild_member) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        return json(route, GUILD_MARKET);
      }
      if (path === "/api/market/report" && method === "GET") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_guild_member) {
          return json(route, { detail: "Not a guild member" }, 403);
        }
        const kind = url.searchParams.get("kind") === "weekly" ? "weekly" : "daily";
        if (marketReportOverride !== "default") {
          if (marketReportOverride === null) {
            return json(route, { detail: "No market data yet" }, 404);
          }
          return json(route, marketReportOverride);
        }
        return json(route, marketReportFixture(kind));
      }
      if (path === "/api/guild/stock" && method === "GET") {
        if (!me?.is_guild_member) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        return json(route, { item_id: Number(url.searchParams.get("item_id")), item_name: null, rows: [] });
      }
      if (path === "/api/guild/news" && method === "GET") {
        return json(route, { items: GUILD_NEWS });
      }
      if (path === "/api/guild/officers" && method === "GET") {
        return json(route, { officers });
      }
      if (path === "/api/guild/bank" && method === "GET") {
        if (!me?.is_guild_member) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        return json(route, { rows: GUILD_BANK, totals: { deposits_30d: 4, withdrawals_30d: 1 } });
      }
      if (path === "/api/guild/bank/contributors" && method === "GET") {
        if (!me?.is_guild_member) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        return json(route, GUILD_BANK_CONTRIBUTORS);
      }
      if (path === "/api/guild/announcements" && method === "GET") {
        return json(route, { items: guildAnnouncements });
      }
      if (path === "/api/guild/announcements" && method === "POST") {
        if (!me?.is_officer) {
          return json(route, { detail: "Officers only" }, 401);
        }
        const body = JSON.parse(request.postData() ?? "{}") as { text: string; discord: boolean };
        const created: GuildAnnouncement = {
          id: `ann-${guildAnnouncements.length + 1}`,
          text: body.text,
          author: me.display_name,
          at: new Date().toISOString(),
          source: "site",
          posted_at: body.discord ? null : null,
        };
        guildAnnouncements = [created, ...guildAnnouncements];
        return json(route, created, 201);
      }
      if (path === "/api/epgp/recruits" && method === "GET") {
        if (!me?.is_officer) {
          return json(route, { detail: "Officers only" }, 401);
        }
        return json(route, { recruits: epgpRecruits });
      }
      const recruitMatch = /^\/api\/epgp\/recruits\/([^/]+)$/.exec(path);
      if (recruitMatch && method === "PUT") {
        if (!me?.is_officer) {
          return json(route, { detail: "Officers only" }, 401);
        }
        const target = epgpRecruits.find((r) => r.id === recruitMatch[1]);
        if (!target) {
          return json(route, { detail: "No such recruit" }, 404);
        }
        const body = JSON.parse(request.postData() ?? "{}") as Partial<EpgpRecruit>;
        if ("slug" in body) {
          if (body.slug === null) {
            target.slug = null;
            target.battlenet = null;
            return json(route, target);
          }
          const slug = body.slug as string;
          const found = CHARACTERS.find((c) => c.slug === slug);
          if (!found) {
            return json(route, { detail: `Battle.net has no character ${slug}.` }, 404);
          }
          target.slug = slug;
          target.battlenet = found;
          return json(route, target);
        }
        Object.assign(target, body);
        return json(route, target);
      }
      const recruitVoteMatch = /^\/api\/epgp\/recruits\/([^/]+)\/votes$/.exec(path);
      if (recruitVoteMatch && method === "POST") {
        if (!me?.is_officer) {
          return json(route, { detail: "Officers only" }, 401);
        }
        const target = epgpRecruits.find((r) => r.id === recruitVoteMatch[1]);
        if (!target) {
          return json(route, { detail: "No such recruit" }, 404);
        }
        const body = JSON.parse(request.postData() ?? "{}") as { vote: "yes" | "no" | "wait" };
        target.votes = [
          ...target.votes.filter((v) => v.officer !== me?.display_name),
          { officer: me.display_name, vote: body.vote, at: new Date().toISOString() },
        ];
        return json(route, target);
      }
      if (path === "/api/epgp/member-notes" && method === "GET") {
        if (!me?.is_officer) {
          return json(route, { detail: "Officers only" }, 401);
        }
        const memberId = Number(url.searchParams.get("member_id"));
        return json(route, { notes: EPGP_MEMBER_NOTES[memberId] ?? [] });
      }
      if (path === "/api/me/characters" && method === "GET") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        return json(route, { characters: myCharacters });
      }
      if (path === "/api/me/characters" && method === "POST") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        const body = JSON.parse(request.postData() ?? "{}") as { name: string; surname: string; class?: string };
        const existing = epgpCharacters.find(
          (c) =>
            c.name.toLowerCase() === body.name.toLowerCase() && c.surname?.toLowerCase() === body.surname.toLowerCase(),
        );
        if (existing && existing.member_id !== null && existing.member_id !== me.id) {
          return json(route, { detail: "Another member already has that character." }, 409);
        }
        const created: EpgpCharacter = {
          id: `char-me-${nextCharacterId++}`,
          name: body.name,
          surname: body.surname,
          class: body.class ?? null,
          member_id: me.id,
          member_name: me.display_name,
          is_main: myCharacters.length === 0,
          source: "claim",
          last_seen_at: null,
        };
        myCharacters = [...myCharacters, created];
        return json(route, created, 201);
      }
      const myCharacterDeleteMatch = /^\/api\/me\/characters\/([^/]+)$/.exec(path);
      if (myCharacterDeleteMatch && method === "DELETE") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!myCharacters.some((c) => c.id === myCharacterDeleteMatch[1])) {
          return json(route, { detail: "No such character" }, 404);
        }
        myCharacters = myCharacters.filter((c) => c.id !== myCharacterDeleteMatch[1]);
        return route.fulfill({ status: 204 });
      }
      if (path === "/api/me/wishlist" && method === "GET") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_guild_member) {
          return json(route, { detail: "Not a guild member" }, 403);
        }
        return json(route, myWishlist);
      }
      const wishlistPutMatch = /^\/api\/me\/wishlist\/(\d+)$/.exec(path);
      if (wishlistPutMatch && method === "PUT") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_guild_member) {
          return json(route, { detail: "Not a guild member" }, 403);
        }
        const wishItemId = Number(wishlistPutMatch[1]);
        const wishedItem = ITEMS.find((candidate) => candidate.item_id === wishItemId);
        if (!wishedItem) {
          return json(route, { detail: "No such item" }, 404);
        }
        const body = JSON.parse(request.postData() ?? "{}") as ItemWishUpdate;
        const existing = myWishlist.find((wish) => wish.item_id === wishItemId);
        if (existing) {
          existing.note = body.note ?? null;
        } else {
          if (myWishlist.length >= 50) {
            return json(route, { detail: "Your wishlist already has 50 items." }, 409);
          }
          myWishlist = [
            {
              item_id: wishedItem.item_id,
              name: wishedItem.name,
              quality: wishedItem.quality,
              inventory_type_name: wishedItem.inventory_type_name,
              note: body.note ?? null,
              added_at: new Date().toISOString(),
            },
            ...myWishlist,
          ];
        }
        return json(route, myWishlist);
      }
      const wishlistDeleteMatch = /^\/api\/me\/wishlist\/(\d+)$/.exec(path);
      if (wishlistDeleteMatch && method === "DELETE") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        myWishlist = myWishlist.filter((wish) => wish.item_id !== Number(wishlistDeleteMatch[1]));
        return route.fulfill({ status: 204 });
      }
      if (path === "/api/me/auction-watches" && method === "GET") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_guild_member) {
          return json(route, { detail: "Not a guild member" }, 403);
        }
        return json(route, myAuctionWatches);
      }
      if (path === "/api/me/auction-watches" && method === "POST") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_guild_member) {
          return json(route, { detail: "Not a guild member" }, 403);
        }
        const body = JSON.parse(request.postData() ?? "{}") as AuctionWatchCreate;
        const item = ITEMS.find((candidate) => candidate.item_id === body.item_id);
        const existing = myAuctionWatches.find((watch) => watch.item_id === body.item_id);
        if (existing) {
          existing.max_unit_price = body.max_unit_price;
          return json(route, existing);
        }
        if (myAuctionWatches.length >= 25) {
          return json(route, { detail: "You can only watch 25 items at once." }, 409);
        }
        const price = AUCTION_PRICES[body.item_id];
        const created: AuctionWatch = {
          id: `watch-${myAuctionWatches.length + 2}`,
          item_id: body.item_id,
          item_name: item?.name ?? null,
          icon_url: item?.icon_url ?? null,
          max_unit_price: body.max_unit_price,
          current_unit_price: price?.unit_price ?? null,
          created_at: new Date().toISOString(),
          last_alerted_at: null,
        };
        myAuctionWatches = [created, ...myAuctionWatches];
        return json(route, created, 201);
      }
      const auctionWatchDeleteMatch = /^\/api\/me\/auction-watches\/(\d+)$/.exec(path);
      if (auctionWatchDeleteMatch && method === "DELETE") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!myAuctionWatches.some((watch) => watch.item_id === Number(auctionWatchDeleteMatch[1]))) {
          return json(route, { detail: "No such watch" }, 404);
        }
        myAuctionWatches = myAuctionWatches.filter((watch) => watch.item_id !== Number(auctionWatchDeleteMatch[1]));
        return route.fulfill({ status: 204 });
      }
      if (path === "/api/pvp/matches" && method === "GET") {
        if (!me?.is_guild_member) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        const page = Number(url.searchParams.get("page") ?? 1);
        return json(route, pvpMatchPage(PVP_MATCHES, page));
      }
      const pvpMatchDetailMatch = /^\/api\/pvp\/matches\/([^/]+)$/.exec(path);
      if (pvpMatchDetailMatch && method === "GET") {
        if (!me?.is_guild_member) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        const match = PVP_MATCHES.find((candidate) => candidate.id === pvpMatchDetailMatch[1]);
        return match ? json(route, match) : json(route, { detail: "No such battleground" }, 404);
      }
      if (path === "/api/pvp/boards" && method === "GET") {
        if (!me?.is_guild_member) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        return json(route, PVP_BOARDS);
      }
      if (path === "/api/pulls" && method === "GET") {
        if (!me?.is_guild_member) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        return json(route, url.searchParams.get("pug") === "true" ? PULLS_PUG_LIST : PULLS_LIST);
      }
      const pullDetailMatch = /^\/api\/pulls\/([^/]+)$/.exec(path);
      if (pullDetailMatch && method === "GET") {
        const detail = [PULL_DETAIL, PULL_DETAIL_PUG].find((d) => d.id === pullDetailMatch[1]);
        return detail ? json(route, detail) : json(route, { detail: "No such pull" }, 404);
      }
      if (/^\/api\/pulls\/[^/]+\/night$/.test(path) && method === "GET") {
        return json(route, PULL_NIGHT);
      }
      if (/^\/api\/pulls\/[^/]+\/warcraftlogs$/.test(path) && method === "GET") {
        return json(route, []);
      }
      if (/^\/api\/characters\/[^/]+\/warcraftlogs$/.test(path) && method === "GET") {
        return json(route, { url: null, raids: [] });
      }
      if (/^\/api\/characters\/[^/]+\/trends$/.test(path) && method === "GET") {
        return json(route, []);
      }
      if (/^\/api\/pulls\/[^/]+\/gear$/.test(path) && method === "GET") {
        return json(route, []);
      }
      const pullParsesMatch = /^\/api\/pulls\/([^/]+)\/parses$/.exec(path);
      if (pullParsesMatch && method === "GET") {
        const detail = [PULL_DETAIL, PULL_DETAIL_PUG].find((d) => d.id === pullParsesMatch[1]);
        return detail ? json(route, PULL_PARSES) : json(route, { detail: "No such pull" }, 404);
      }
      const pullLeaderboardMatch = /^\/api\/pulls\/([^/]+)\/leaderboard$/.exec(path);
      if (pullLeaderboardMatch && method === "GET") {
        if (!me?.is_guild_member) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        const detail = [PULL_DETAIL, PULL_DETAIL_PUG].find((d) => d.id === pullLeaderboardMatch[1]);
        return detail ? json(route, PULL_LEADERBOARD) : json(route, { detail: "No such pull" }, 404);
      }
      const talentsClassMatch = /^\/api\/talents\/([^/]+)$/.exec(path);
      if (talentsClassMatch && method === "GET") {
        return talentsClassMatch[1] === "druid"
          ? json(route, TALENTS_DRUID)
          : json(route, { detail: "Unknown class" }, 400);
      }
      if (path === "/api/talent-builds" && method === "GET") {
        const cls = url.searchParams.get("class");
        return json(
          route,
          talentBuilds.filter((build) => build.pinned && build.class === cls),
        );
      }
      if (path === "/api/me/talent-builds" && method === "GET") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        return json(
          route,
          talentBuilds.filter((build) => build.member_id === me?.id),
        );
      }
      if (path === "/api/me/talent-builds" && method === "POST") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        const body = JSON.parse(request.postData() ?? "{}") as TalentBuildCreate;
        if (!body.name || body.name.length > 60) {
          return json(route, { detail: "Name must be 1-60 characters" }, 400);
        }
        if (talentBuilds.filter((build) => build.member_id === me?.id).length >= 20) {
          return json(route, { detail: "You've already saved 20 talent builds." }, 409);
        }
        const created: TalentBuild = {
          id: `talent-build-${nextTalentBuildId++}`,
          class: body.class,
          name: body.name,
          code: body.code,
          note: body.note ?? null,
          pinned: false,
          member_id: me.id,
          member_name: me.display_name,
          created_at: new Date().toISOString(),
        };
        talentBuilds = [created, ...talentBuilds];
        return json(route, created, 201);
      }
      const talentBuildDeleteMatch = /^\/api\/me\/talent-builds\/([^/]+)$/.exec(path);
      if (talentBuildDeleteMatch && method === "DELETE") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        const target = talentBuilds.find((build) => build.id === talentBuildDeleteMatch[1]);
        if (!target || target.member_id !== me.id) {
          return json(route, { detail: "No such build" }, 404);
        }
        talentBuilds = talentBuilds.filter((build) => build.id !== target.id);
        return route.fulfill({ status: 204 });
      }
      const talentBuildPinMatch = /^\/api\/talent-builds\/([^/]+)\/pin$/.exec(path);
      if (talentBuildPinMatch && method === "PUT") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_officer) {
          return json(route, { detail: "Officers only" }, 403);
        }
        const target = talentBuilds.find((build) => build.id === talentBuildPinMatch[1]);
        if (!target) {
          return json(route, { detail: "No such build" }, 404);
        }
        const body = JSON.parse(request.postData() ?? "{}") as { pinned: boolean };
        target.pinned = body.pinned;
        return json(route, target);
      }

      const softresSheetMatch = /^\/api\/softres\/([^/]+)$/.exec(path);
      const softresEntryMatch = /^\/api\/softres\/([^/]+)\/entry$/.exec(path);
      const softresEntriesMatch = /^\/api\/softres\/([^/]+)\/entries$/.exec(path);
      const softresEntryIdMatch = /^\/api\/softres\/([^/]+)\/entries\/([a-f0-9-]{36})$/.exec(path);
      const softresHistoryMatch = /^\/api\/softres\/([^/]+)\/history$/.exec(path);
      const softresCsvMatch = /^\/api\/softres\/([^/]+)\/csv$/.exec(path);
      const softresAddonMatch = /^\/api\/softres\/([^/]+)\/addon$/.exec(path);
      const softresDiscordMatch = /^\/api\/softres\/([^/]+)\/discord$/.exec(path);
      const softresToken = request.headers()["x-softres-token"] ?? null;

      if (path === "/api/softres/raids" && method === "GET") {
        return json(route, SOFTRES_RAIDS);
      }
      if (path === "/api/softres/characters" && method === "GET") {
        return json(route, []);
      }
      if (path === "/api/softres/me" && method === "GET") {
        return json(route, me ? softresIdentitySignedIn(me) : SOFTRES_IDENTITY_SIGNED_OUT);
      }
      if (path === "/api/softres/me/battlenet/forget" && method === "POST") {
        return route.fulfill({ status: 204 });
      }
      if (path === "/api/servers" && method === "GET") {
        return me ? json(route, DISCORD_SERVERS) : json(route, { detail: "Not signed in" }, 401);
      }
      if (path === "/api/raid-signups" && method === "GET") {
        return json(route, []);
      }
      if (path === "/api/raid-signups/mine" && method === "GET") {
        return me ? json(route, [RAID_SIGNUP]) : json(route, { detail: "Not signed in" }, 401);
      }
      if (path === `/api/raid-signups/servers/${RAIDS_PAGE_ID}` && method === "GET") {
        return json(route, SERVER_RAIDS);
      }
      if (path === `/api/raid-signups/${RAID_SIGNUP.id}` && method === "GET") {
        return json(route, { ...RAID_SIGNUP, can_manage: me !== null });
      }
      if (path === "/api/softres" && method === "GET") {
        if (!me?.is_guild_member) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        return json(route, softresDeleted ? [] : [softresSummary()]);
      }
      if (path === "/api/softres/runs" && method === "GET") {
        if (!me?.is_guild_member) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        const [raid, q] = [url.searchParams.get("raid"), url.searchParams.get("q")?.toLowerCase()];
        const page = Number(url.searchParams.get("page") ?? 1);
        const officer = me.is_officer;
        const hiding = url.searchParams.get("hidden") === "true";
        const found = SOFTRES_RUNS.filter(
          (run) =>
            unlistedRuns.has(run.code) === hiding &&
            (!raid || run.raid === raid) &&
            (!q || run.title.toLowerCase().includes(q)),
        );
        return json(route, {
          items: found.slice((page - 1) * 20, page * 20).map((run) => Object.assign({}, run, { can_manage: officer })),
          hidden: officer ? unlistedRuns.size : 0,
          page,
          page_count: Math.max(1, Math.ceil(found.length / 20)),
          total: found.length,
        });
      }
      if (path === "/api/softres/runs/loot" && method === "GET") {
        return me?.is_guild_member
          ? json(
              route,
              SOFTRES_RUN_LOOT.filter((drop) => !unlistedRuns.has(drop.code)),
            )
          : json(route, { detail: "Not signed in" }, 401);
      }
      const runMatch = /^\/api\/softres\/(run\d{5})(\/recap)?$/.exec(path);
      if (runMatch && method === "GET") {
        return json(route, runMatch[1] === "run00002" ? SOFTRES_RECAP_SHORT : SOFTRES_RECAP);
      }
      if (runMatch && method === "PATCH") {
        const { unlisted } = JSON.parse(request.postData() ?? "{}") as SoftresSettingsBody;
        if (unlisted) unlistedRuns.add(runMatch[1]!);
        else unlistedRuns.delete(runMatch[1]!);
        return json(route, softresSheet);
      }
      if (path === "/api/softres/deleted" && method === "GET") {
        if (!me?.is_guild_member) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        return json(
          route,
          softresDeleted
            ? [
                {
                  ...softresSummary(),
                  deleted_at: "2026-12-24T09:00:00Z",
                  deleted_by: me.display_name,
                  erased_at: "2027-01-23T09:00:00Z",
                },
              ]
            : [],
        );
      }
      if (path === `/api/softres/${softresSheet.code}/restore` && method === "POST") {
        softresDeleted = false;
        return route.fulfill({ status: 204 });
      }
      if (path === "/api/softres" && method === "POST") {
        if (!me?.is_guild_member) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        const body = JSON.parse(request.postData() ?? "{}") as SoftresSettingsBody;
        const raid = SOFTRES_RAIDS.find((r) => r.slug === body.raid);
        creatorDiscordId = me.discord_id;
        softresSheet = {
          code: `mock-${Date.now()}`,
          title: body.title ?? "",
          raid: body.raid ?? "",
          raid_name: raid?.name ?? body.raid ?? "",
          raid_size: raid?.size ?? 0,
          starts_at: body.starts_at ?? null,
          locks_at: body.locks_at ?? null,
          reserves_per_player: body.reserves_per_player ?? 2,
          allow_double: body.allow_double ?? false,
          hide_reserves: body.hide_reserves ?? false,
          require_sign_in: body.require_sign_in ?? false,
          locked: false,
          locked_at: null,
          ended_at: null,
          note: body.note ?? "",
          hard_reserves: [],
          downed_bosses: [],
          boss_plan: null,
          extra_items: [],
          leader_name: me.display_name,
          can_manage: true,
          entry_count: 0,
          hidden: false,
          entries: [],
          mine: null,
          discord: body.discord_group
            ? {
                status: "requested",
                invite_url: null,
                channel_url: null,
                requested_at: new Date().toISOString(),
                error: null,
              }
            : null,
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
        };
        softresMyEntryId = null;
        softresMyToken = null;
        return json(route, softresSheet, 201);
      }
      if (path === "/api/softres/import/softres-it" && method === "POST") {
        if (!me?.is_guild_member) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        const body = JSON.parse(request.postData() ?? "{}") as { link: string; sheet_code?: string };
        const match = /raid\/([^/?#]+)/.exec(body.link ?? "");
        if (!match) {
          return json(route, { detail: "That doesn't look like a softres.it raid link." }, 422);
        }
        if (match[1] === "DdwjyBmb") {
          return json(route, { detail: "That raid isn't one this site tracks." }, 400);
        }
        if (!body.sheet_code) creatorDiscordId = me.discord_id;
        softresSheet = {
          ...softresSheet,
          code: body.sheet_code ?? "AbCd0123",
          title: body.sheet_code ? softresSheet.title : `Imported: ${match[1]}`,
          leader_name: me.display_name,
          can_manage: true,
          entry_count: 2,
          entries: [
            { ...SOFTRES_SHEET.entries[2], items: [278202, 278202] },
            { ...SOFTRES_SHEET.entries[1], items: [278202] },
          ],
          allow_double: true,
          hard_reserves: [278208],
          mine: null,
          discord: null,
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
        };
        softresMyEntryId = null;
        softresMyToken = null;
        return json(route, softresSheet, 201);
      }
      if (softresSheetMatch && method === "GET") {
        if (softresSheetMatch[1] !== softresSheet.code) {
          return json(route, { detail: "No such soft reserve sheet" }, 404);
        }
        return json(route, softresView(softresToken));
      }
      if (softresSheetMatch && method === "PATCH") {
        if (softresSheetMatch[1] !== softresSheet.code) {
          return json(route, { detail: "No such soft reserve sheet" }, 404);
        }
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_officer) {
          return json(route, { detail: "Officers only" }, 403);
        }
        const body = JSON.parse(request.postData() ?? "{}") as SoftresSettingsBody;
        if (body.locked === true) {
          softresSheet.locked = true;
          softresSheet.locked_at = new Date().toISOString();
        } else if (body.locked === false) {
          softresSheet.locked = false;
          softresSheet.locked_at = null;
          softresSheet.locks_at = null;
        }
        if (body.ended !== undefined) {
          softresSheet.ended_at = body.ended ? new Date().toISOString() : null;
          softresSheet.locked ||= body.ended;
        }
        if (body.limits !== undefined) {
          softresSheet.limits = body.limits;
        }
        if (body.require_sign_in !== undefined) {
          softresSheet.require_sign_in = body.require_sign_in;
        }
        if (body.title !== undefined) {
          softresSheet.title = body.title;
        }
        if (body.starts_at !== undefined) {
          softresSheet.starts_at = body.starts_at;
        }
        if (body.locks_at !== undefined && body.locked === undefined) {
          softresSheet.locks_at = body.locks_at;
        }
        if (body.reserves_per_player !== undefined) {
          softresSheet.reserves_per_player = body.reserves_per_player;
        }
        if (body.allow_double !== undefined) {
          softresSheet.allow_double = body.allow_double;
        }
        if (body.hide_reserves !== undefined) {
          softresSheet.hide_reserves = body.hide_reserves;
        }
        if (body.note !== undefined) {
          softresSheet.note = body.note;
        }
        if (body.boss_plan) softresSheet.boss_plan = body.boss_plan;
        if (body.boss_status) {
          const { name, down } = body.boss_status;
          softresSheet.downed_bosses = softresSheet.downed_bosses.filter((boss) => boss !== name);
          if (down) {
            softresSheet.downed_bosses.push(name);
          }
        }
        if (body.hard_reserves !== undefined) {
          softresSheet.hard_reserves = body.hard_reserves;
        }
        if (body.extra_items !== undefined) {
          softresSheet.extra_items = body.extra_items.map((id) => ({
            id,
            name: `Item ${id}`,
            slot: "Trinket",
            quality: "EPIC",
            boss: null,
          }));
        }
        softresSheet.updated_at = new Date().toISOString();
        return json(route, softresView(softresToken));
      }
      if (softresSheetMatch && method === "DELETE") {
        if (softresSheetMatch[1] !== softresSheet.code) {
          return json(route, { detail: "No such soft reserve sheet" }, 404);
        }
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_officer) {
          return json(route, { detail: "Officers only" }, 403);
        }
        softresDeleted = true;
        return route.fulfill({ status: 204 });
      }
      if (softresEntryMatch && method === "PUT") {
        if (softresEntryMatch[1] !== softresSheet.code) {
          return json(route, { detail: "No such soft reserve sheet" }, 404);
        }
        if (softresSheet.locked) {
          return json(route, { detail: "locked" }, 409);
        }
        const body = JSON.parse(request.postData() ?? "{}") as SoftresEntryBody;
        let token: string | null = null;
        let entry = softresMine(softresToken);
        if (entry) {
          entry.character = body.character;
          entry.class = body.wow_class ?? null;
          entry.items = body.items;
          entry.note = body.note ?? "";
          entry.updated_at = new Date().toISOString();
        } else {
          entry = {
            id: crypto.randomUUID(),
            character: body.character,
            class: body.wow_class ?? null,
            items: body.items,
            note: body.note ?? "",
            discord: Boolean(me),
            battlenet: false,
            discord_name: me?.display_name ?? null,
            created_at: new Date().toISOString(),
            updated_at: new Date().toISOString(),
          };
          softresSheet.entries.push(entry);
          softresMyEntryId = entry.id;
          if (!me) {
            token = `mock-softres-token-${entry.id}`;
            softresMyToken = token;
          }
        }
        return json(route, { entry, token });
      }
      if (softresEntryMatch && method === "DELETE") {
        if (softresEntryMatch[1] !== softresSheet.code) {
          return json(route, { detail: "No such soft reserve sheet" }, 404);
        }
        if (softresMyEntryId !== null) {
          softresSheet.entries = softresSheet.entries.filter((e) => e.id !== softresMyEntryId);
          softresMyEntryId = null;
          softresMyToken = null;
        }
        return route.fulfill({ status: 204 });
      }
      if (softresEntriesMatch && method === "POST") {
        if (softresEntriesMatch[1] !== softresSheet.code) {
          return json(route, { detail: "No such soft reserve sheet" }, 404);
        }
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_officer) {
          return json(route, { detail: "Officers only" }, 403);
        }
        const body = JSON.parse(request.postData() ?? "{}") as SoftresEntryBody;
        const entry: SoftresEntry = {
          id: crypto.randomUUID(),
          character: body.character,
          class: body.wow_class ?? null,
          items: body.items,
          note: body.note ?? "",
          discord: false,
          battlenet: false,
          discord_name: null,
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
        };
        softresSheet.entries.push(entry);
        return json(route, entry, 201);
      }
      if (softresEntryIdMatch && method === "PUT") {
        if (softresEntryIdMatch[1] !== softresSheet.code) {
          return json(route, { detail: "No such soft reserve sheet" }, 404);
        }
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_officer) {
          return json(route, { detail: "Officers only" }, 403);
        }
        const id = softresEntryIdMatch[2];
        const existing = softresSheet.entries.find((e) => e.id === id);
        if (!existing) {
          return json(route, { detail: "No such entry" }, 404);
        }
        const body = JSON.parse(request.postData() ?? "{}") as SoftresEntryBody;
        existing.character = body.character;
        existing.class = body.wow_class ?? null;
        existing.items = body.items;
        existing.note = body.note ?? "";
        existing.updated_at = new Date().toISOString();
        return json(route, existing);
      }
      if (softresEntryIdMatch && method === "DELETE") {
        if (softresEntryIdMatch[1] !== softresSheet.code) {
          return json(route, { detail: "No such soft reserve sheet" }, 404);
        }
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_officer) {
          return json(route, { detail: "Officers only" }, 403);
        }
        const id = softresEntryIdMatch[2];
        softresSheet.entries = softresSheet.entries.filter((e) => e.id !== id);
        if (softresMyEntryId === id) {
          softresMyEntryId = null;
          softresMyToken = null;
        }
        return route.fulfill({ status: 204 });
      }
      if (path === `/api/softres/${softresSheet.code}/recap` && method === "GET") {
        return json(route, { ...SOFTRES_RECAP, ended_at: softresSheet.ended_at });
      }
      if (softresHistoryMatch && method === "GET") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_officer) {
          return json(route, { detail: "Officers only" }, 403);
        }
        return json(route, SOFTRES_HISTORY);
      }
      if (softresAddonMatch && method === "GET") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_officer) {
          return json(route, { detail: "Officers only" }, 403);
        }
        const payload = `SQS1:${Buffer.from(JSON.stringify({ v: 1, code: softresSheet.code })).toString("base64")}`;
        return json(route, { payload, generated_at: new Date().toISOString() });
      }
      if (softresAddonMatch && method === "POST") {
        if (softresAddonMatch[1] !== softresSheet.code) {
          return json(route, { detail: "No such soft reserve sheet" }, 404);
        }
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_officer) {
          return json(route, { detail: "Officers only" }, 403);
        }
        const body = JSON.parse(request.postData() ?? "{}") as { payload?: string };
        const payload = body.payload ?? "";
        if (!payload.startsWith("SQR1:")) {
          return json(route, { detail: "That isn't an SQR1: addon export string." }, 422);
        }
        let decoded: { code?: string; entries?: { name: string; items: number[] }[]; hard_reserves?: number[] };
        try {
          decoded = JSON.parse(Buffer.from(payload.slice("SQR1:".length), "base64").toString("utf8"));
        } catch {
          return json(route, { detail: "That export string is corrupted." }, 422);
        }
        if (decoded.code !== softresSheet.code) {
          return json(route, { detail: "That export is for a different sheet and wasn't applied." }, 409);
        }
        const entries = decoded.entries ?? [];
        softresSheet = {
          ...softresSheet,
          entries: entries.map((e, i) => ({
            id: softresSheet.entries[i]?.id ?? `addon-entry-${i}`,
            character: e.name.replace("-", " "),
            class: softresSheet.entries[i]?.class ?? null,
            items: e.items,
            note: softresSheet.entries[i]?.note ?? "",
            discord: softresSheet.entries[i]?.discord ?? false,
            battlenet: softresSheet.entries[i]?.battlenet ?? false,
            discord_name: softresSheet.entries[i]?.discord_name ?? null,
            created_at: softresSheet.entries[i]?.created_at ?? new Date().toISOString(),
            updated_at: new Date().toISOString(),
          })),
          hard_reserves: decoded.hard_reserves ?? softresSheet.hard_reserves,
          entry_count: entries.length,
          updated_at: new Date().toISOString(),
        };
        softresMyEntryId = null;
        softresMyToken = null;
        return json(route, { status: "applied", message: `Applied ${entries.length} reserves from the addon.` });
      }
      if (softresCsvMatch && method === "GET") {
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_officer) {
          return json(route, { detail: "Officers only" }, 403);
        }
        return route.fulfill({
          status: 200,
          contentType: "text/csv",
          body: "character,class,item_id,item,boss,note,updated_at\n",
        });
      }
      if (softresDiscordMatch && method === "POST") {
        if (softresDiscordMatch[1] !== softresSheet.code) {
          return json(route, { detail: "No such soft reserve sheet" }, 404);
        }
        if (!me) {
          return json(route, { detail: "Not signed in" }, 401);
        }
        if (!me.is_officer) {
          return json(route, { detail: "Officers only" }, 403);
        }
        if (
          softresSheet.discord &&
          softresSheet.discord.status !== "ended" &&
          softresSheet.discord.status !== "failed"
        ) {
          return json(route, { detail: "discord_busy" }, 409);
        }
        softresSheet.discord = { ...SOFTRES_DISCORD_REQUESTED, requested_at: new Date().toISOString() };
        return json(route, softresView(softresToken));
      }
    });
    // Sign-in leaves the site (the real server redirects to Discord): a stub shows the browser really loaded it.
    await context.route("**/auth/**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "text/html",
        body: "<!doctype html><title>auth</title><p>auth stub</p>",
      }),
    );
    // The API reference page (src/pages/api-reference/) reads this directly, not through /api/.
    await context.route("**/schema/openapi.json", (route) => json(route, OPENAPI_SPEC));

    for (const page of context.pages()) {
      watchErrors(page, origin, errors);
    }
    context.on("page", (page) => watchErrors(page, origin, errors));
    await use({
      signIn: (who) => (me = who),
      limits: (limits) => (softresSheet.limits = limits),
      addons: (list) => (addons = list),
      recruiting: (data) => (recruiting = data),
      marketReport: (data) => (marketReportOverride = data),
      officers: (list) => (officers = list),
      unmocked,
      errors,
    });
    expect(unmocked, "API calls the mock doesn't handle").toEqual([]);
    expect(errors, "page errors").toEqual([]);
  },
});

/** Errors from the site's own pages and code. Skipped: the browser loading the sign-in stub (e.g. a skipped page
 * transition), and third-party resources (Cloudflare's injected analytics beacon on a live run). */
function watchErrors(page: Page, origin: string, errors: string[]): void {
  const onSite = () => !new URL(page.url()).pathname.startsWith("/auth/");
  const offSiteUrl = (text: string) =>
    [...text.matchAll(/https?:\/\/[^\s'"]+/g)].some(([url]) => !url.startsWith(origin));
  page.on("pageerror", (error) => {
    if (onSite() && !offSiteUrl(error.message)) {
      errors.push(`${page.url()}: ${error.message}`);
    }
  });
  page.on("console", (message) => {
    const text = message.text();
    // A 401 from /api/me is how a signed-out visitor looks, and the market report's 403 is how a signed-in
    // non-member looks; the browser logs every non-2xx fetch as an error.
    if (onSite() && message.type() === "error" && !/status of 40[134]/.test(text) && !offSiteUrl(text)) {
      errors.push(`${page.url()}: ${text}`);
    }
  });
}

export { expect };
