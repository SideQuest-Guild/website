// Raid signups the bot posts in a Discord server: response shapes (mirrors sidequest_common.schemas.raid_signups), the
// "post it in Discord" fields that /signups/ and /softres/ share, and the roster drawn on /signups/ and on a sheet.
import { ApiError, apiFetch, type CharClass, escapeHtml, type GameClass, requireElement, statusMessage } from "./api";
import { loadGameArt, specIconHtml } from "./art";

export type Named = { id: string; name: string };
export type PullReviewMode = "off" | "chosen" | "all";
export type ServerSettings = {
  signups_enabled: boolean;
  signup_channel_id: string | null;
  organizer_role_ids: string[];
  pull_reviews: PullReviewMode;
  pull_channel_id: string | null;
  raids_page: boolean;
};
export type DiscordServer = {
  id: string;
  name: string;
  icon_url: string | null;
  can_manage: boolean;
  channels: Named[];
  roles: Named[];
  settings: ServerSettings;
  raids_page_id: string | null;
};
export type DiscordServers = { invite_url: string | null; servers: DiscordServer[] };

export type RaidRole = "tank" | "melee" | "ranged" | "healer";
export type RaidAnswer = "going" | "bench" | "late" | "tentative" | "absent";
export type SignupPerson = {
  id: string;
  number: number;
  name: string;
  status: RaidAnswer;
  role: RaidRole | null;
  wow_class: CharClass | null;
  spec: string | null;
};
/** `person_id` is their own answer on the signup, if they gave one. */
export type SignupAssistant = { id: string; name: string; person_id: string | null };
/** Seats per role; `null` for no limit of its own. Melee and ranged share one. */
export type RoleLimits = { max_tanks: number | null; max_healers: number | null; max_dps: number | null };
export type RaidSignup = RoleLimits & {
  id: string;
  server_id: string;
  server_name: string;
  channel_name: string | null;
  title: string;
  description: string;
  raid: string | null;
  raid_name: string | null;
  loot: "softres" | "msos";
  softres_code: string | null;
  starts_at: string;
  ends_at: string;
  size: number;
  pull_reviews: boolean;
  reminder_minutes: number;
  repeat_days: number;
  leader_name: string;
  assistants: SignupAssistant[];
  closed: boolean;
  cancelled: boolean;
  raids_page_id: string | null;
  message_url: string | null;
  post_error: string | null;
  can_manage: boolean;
  can_assist: boolean;
  people: SignupPerson[];
};
/** How many people have a seat, late ones included, and out of how many. */
type Seats = RoleLimits & { tanks: number; healers: number; dps: number; coming: number; size: number };
export type ServerRaid = Seats & {
  id: string;
  title: string;
  raid_name: string | null;
  channel_name: string | null;
  leader_name: string;
  loot: "softres" | "msos";
  starts_at: string;
  ends_at: string;
  closed: boolean;
  cancelled: boolean;
};
export type ServerRaids = { server_name: string; raids: ServerRaid[] };
export type SignupCreate = RoleLimits & {
  server_id: string;
  channel_id: string;
  title: string;
  description: string;
  raid: string | null;
  loot: "softres" | "msos";
  softres_code: string | null;
  starts_at: string;
  duration_minutes: number;
  size: number;
  pull_reviews: boolean;
  reminder_minutes: number;
  repeat_days: number;
  timezone: string;
};

const ROLE_LABELS: [RaidRole, string][] = [
  ["tank", "Tanks"],
  ["healer", "Healers"],
  ["melee", "Melee"],
  ["ranged", "Ranged"],
];
const OTHER_LABELS: [RaidAnswer, string][] = [
  ["late", "Late"],
  ["tentative", "Tentative"],
  ["bench", "Bench"],
  ["absent", "Can't come"],
];

const isSeated = (person: SignupPerson) => person.status === "going" || person.status === "late";

/** Reads `SignupRoles.astro`. */
export function roleLimits(prefix: string): RoleLimits {
  const read = (role: string) => {
    const { value } = requireElement<HTMLInputElement>(`${prefix}-${role}`);
    return value === "" ? null : Number(value);
  };
  return { max_tanks: read("tanks"), max_healers: read("healers"), max_dps: read("dps") };
}

/** The seats taken on a signup, counted from its people. */
export function countSeats(signup: RaidSignup): Seats {
  const seated = signup.people.filter(isSeated);
  const count = (...roles: RaidRole[]) => seated.filter(({ role }) => role && roles.includes(role)).length;
  return {
    ...signup,
    tanks: count("tank"),
    healers: count("healer"),
    dps: count("melee", "ranged"),
    coming: seated.length,
  };
}

/** How many of each role have a seat, out of how many: "Tanks 2/2", "DPS 9". */
export function countsHtml(seats: Seats): string {
  const groups: [string, number, number | null][] = [
    ["Tanks", seats.tanks, seats.max_tanks],
    ["Healers", seats.healers, seats.max_healers],
    ["DPS", seats.dps, seats.max_dps],
    ["Everyone", seats.coming, seats.size],
  ];
  return groups
    .map(([label, taken, limit]) => {
      const full = limit !== null && taken >= limit ? " data-full" : "";
      return `<li${full}>${label}<b>${taken}${limit === null ? "" : `/${limit}`}</b></li>`;
    })
    .join("");
}

/** What went wrong, in the server's own words: unlike most pages these aren't only for guild members. */
export function signupError(err: unknown): string {
  return err instanceof ApiError && [400, 403, 404, 409].includes(err.status) ? err.detail : statusMessage(err);
}

/** "Wed, Dec 30, 11:00 PM" where the visitor is. */
export function raidTime(iso: string): string {
  return new Intl.DateTimeFormat(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(iso));
}

/** The visitor's time zone, which a repeated raid keeps its start time in. */
export function timeZone(): string {
  return new Intl.DateTimeFormat().resolvedOptions().timeZone;
}

/** "every week", or nothing for a single raid. */
export function repeatText(days: number): string {
  if (!days) return "";
  return days === 7 ? "every week" : `every ${days / 7} weeks`;
}

/** "Wednesday, December 30, 2026 · 11:00 PM - 2:00 AM" where the visitor is. */
export function raidWhenHtml(signup: RaidSignup): string {
  const date = new Intl.DateTimeFormat(undefined, { dateStyle: "full" }).format(new Date(signup.starts_at));
  const time = new Intl.DateTimeFormat(undefined, { timeStyle: "short" });
  const [start, end] = [signup.starts_at, signup.ends_at].map((iso) => time.format(new Date(iso)));
  return `${escapeHtml(date)} · ${escapeHtml(start)} <span>- ${escapeHtml(end)}</span>`;
}

/** An ISO time as a `datetime-local` value where the visitor is. */
export function localInput(iso: string): string {
  const date = new Date(iso);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

const MOVES: [RaidRole | "bench", string][] = [
  ["tank", "Tank"],
  ["healer", "Healer"],
  ["melee", "Melee"],
  ["ranged", "Ranged"],
  ["bench", "Bench"],
];

/** The leader's menu beside a name. Someone who can't come stays where they are. */
function moveHtml(person: SignupPerson): string {
  if (person.status === "absent") return "";
  const now = isSeated(person) ? person.role : person.status;
  const choices = MOVES.filter(([to]) => to !== now).map(([to, label]) => `<option value="${to}">${label}</option>`);
  return `<select class="signup-move" data-person="${person.id}" aria-label="Move ${escapeHtml(person.name)}">
    <option value="">Move</option>${choices.join("")}
  </select>`;
}

function personHtml(person: SignupPerson, classes: GameClass[], moving: boolean): string {
  const color = person.wow_class ? ` style="color: var(--c-${person.wow_class})"` : "";
  return `<li>
    <span class="signup-number">${person.number}</span>
    ${specIconHtml(classes, person.wow_class, person.spec)}
    <span class="signup-name"${color}>${escapeHtml(person.name)}</span>${moving ? moveHtml(person) : ""}
  </li>`;
}

const ROLE_ICONS: Record<RaidRole, string> = {
  tank: `<svg class="ico role-tank" aria-hidden="true"><use href="#i-tank"></use></svg>`,
  healer: `<svg class="ico role-healer" aria-hidden="true"><use href="#i-healer"></use></svg>`,
  melee: `<svg class="ico role-dps" aria-hidden="true"><use href="#i-dps"></use></svg>`,
  ranged: `<svg class="ico role-dps" aria-hidden="true"><use href="#i-ranged"></use></svg>`,
};

/** The assistants with a way to remove each, and a menu of everyone else on the signup to pick from. */
export function assistantsHtml(signup: RaidSignup): string {
  const chosen = new Set(signup.assistants.map(({ person_id }) => person_id));
  const others = signup.people.filter(({ id }) => !chosen.has(id));
  const rows = signup.assistants.map(
    ({ id, name }) => `<li>
      <span class="signup-name">${escapeHtml(name)}</span>
      <button type="button" class="btn-quiet" data-remove="${id}" aria-label="Remove ${escapeHtml(name)}">Remove</button>
    </li>`,
  );
  return `${rows.length ? `<ul class="signup-assistants">${rows.join("")}</ul>` : ""}
    <div class="field">
      <label for="signup-assistant">Add an assistant</label>
      <select id="signup-assistant">
        <option value="">Pick someone on the signup</option>
        ${others.map(({ id, name }) => `<option value="${id}">${escapeHtml(name)}</option>`).join("")}
      </select>
    </div>`;
}

function groupHtml(label: string, people: SignupPerson[], classes: GameClass[], moving: boolean): string {
  return `<div class="signup-group">
    <h4>${label} <span>${people.length}</span></h4>
    <ul>${people.map((person) => personHtml(person, classes, moving)).join("")}</ul>
  </div>`;
}

/** Everyone who answered, by role, then those who aren't simply coming. `moving` adds the leader's menus. */
export function rosterHtml(signup: RaidSignup, classes: GameClass[], moving = false): string {
  if (!signup.people.length) return `<p class="aside">Nobody has signed up yet.</p>`;
  const going = signup.people.filter((person) => person.status === "going");
  const roles = ROLE_LABELS.map(([role, label]) =>
    groupHtml(
      `${ROLE_ICONS[role]} ${label}`,
      going.filter((person) => person.role === role),
      classes,
      moving,
    ),
  );
  const others = OTHER_LABELS.map(([status, label]) => ({
    label,
    people: signup.people.filter((person) => person.status === status),
  })).filter(({ people }) => people.length);
  return `<div class="signup-roster">${roles.join("")}</div>${
    others.length
      ? `<div class="signup-roster signup-others">${others.map(({ label, people }) => groupHtml(label, people, classes, moving)).join("")}</div>`
      : ""
  }`;
}

/** "12 of 20 seats taken". Late raiders keep their seat, as the bot counts them. */
export function seatsText(signup: RaidSignup): string {
  return `${signup.people.filter(isSeated).length} of ${signup.size} seats taken`;
}

export function createSignup(body: SignupCreate, signal: AbortSignal): Promise<RaidSignup> {
  return apiFetch<RaidSignup>("/api/raid-signups", { method: "POST", body: JSON.stringify(body), signal });
}

function options(items: Named[], selected: string | null, prefix = ""): string {
  return items
    .map(
      ({ id, name }) =>
        `<option value="${escapeHtml(id)}"${id === selected ? " selected" : ""}>${prefix}${escapeHtml(name)}</option>`,
    )
    .join("");
}

/** `<option>`s for a server's channels. */
export function channelOptions(server: DiscordServer, selected: string | null): string {
  return options(server.channels, selected, "#");
}

type Fields = {
  /** The picked server and its raid details, or `null` when the visitor chose not to post. */
  value(): Omit<SignupCreate, "title" | "description" | "raid" | "loot" | "softres_code" | "starts_at"> | null;
  setSize(size: number): void;
};

/**
 * Fills in `SignupFields.astro`. With `optional`, posting is off until a server is picked. The bot's `/signup` link
 * names its server and channel in the address, so they come preselected.
 */
export async function mountSignupFields({
  signal,
  optional,
}: {
  signal: AbortSignal;
  optional: boolean;
}): Promise<Fields> {
  const serverSelect = requireElement<HTMLSelectElement>("su-server");
  const channelSelect = requireElement<HTMLSelectElement>("su-channel");
  const details = requireElement("su-details");
  const none = requireElement("su-none");
  const picker = requireElement("su-server-field");
  const hoursInput = requireElement<HTMLInputElement>("su-hours");
  const sizeInput = requireElement<HTMLInputElement>("su-size");
  const reminderSelect = requireElement<HTMLSelectElement>("su-reminder");
  const repeatSelect = requireElement<HTMLSelectElement>("su-repeat");
  const pullsInput = requireElement<HTMLInputElement>("su-pulls");
  const pullsField = requireElement("su-pulls-field");
  const query = new URLSearchParams(location.search);

  const { servers } = await apiFetch<DiscordServers>("/api/servers", { signal });
  const usable = servers.filter((server) => server.settings.signups_enabled && server.channels.length);
  const asked = usable.find((server) => server.id === query.get("server"));
  none.hidden = usable.length > 0;
  picker.hidden = usable.length === 0;
  serverSelect.innerHTML =
    (optional ? `<option value="">Don't post a signup</option>` : "") +
    options(usable, asked?.id ?? (optional ? null : (usable[0]?.id ?? null)));

  const picked = () => usable.find((server) => server.id === serverSelect.value);
  function showServer(): void {
    const server = picked();
    details.hidden = !server;
    if (!server) return;
    const channel = server === asked ? query.get("channel") : null;
    channelSelect.innerHTML = channelOptions(server, channel ?? server.settings.signup_channel_id);
    // The server's admins may have settled it: always, or never.
    pullsField.hidden = server.settings.pull_reviews !== "chosen";
  }
  serverSelect.addEventListener("change", showServer, { signal });
  showServer();

  return {
    value() {
      const server = picked();
      if (!server) return null;
      return {
        server_id: server.id,
        channel_id: channelSelect.value,
        duration_minutes: Math.round(Number(hoursInput.value) * 60),
        size: Number(sizeInput.value),
        ...roleLimits("su"),
        pull_reviews: pullsInput.checked && !pullsField.hidden,
        reminder_minutes: Number(reminderSelect.value),
        repeat_days: Number(repeatSelect.value),
        timezone: timeZone(),
      };
    },
    setSize(size) {
      sizeInput.value = String(size);
    },
  };
}

/** Keeps a soft reserve sheet's "Who's coming" chamber up to date while the page is open. */
export function mountSheetSignups(code: string, signal: AbortSignal): void {
  const chamber = requireElement("signups-chamber");
  const list = requireElement("sheet-signups");
  requireElement<HTMLAnchorElement>("post-signup-link").href = `/signups/?sheet=${encodeURIComponent(code)}`;

  async function refresh(): Promise<void> {
    try {
      const [signups, classes] = await Promise.all([
        apiFetch<RaidSignup[]>(`/api/raid-signups?sheet=${encodeURIComponent(code)}`, { signal }),
        loadGameArt(),
      ]);
      chamber.hidden = signups.length === 0;
      list.innerHTML = signups
        .map(
          (signup) => `<article class="sheet-signup">
            <p>
              <a href="/signups/?id=${encodeURIComponent(signup.id)}">${escapeHtml(signup.server_name)}</a>
              · ${escapeHtml(raidTime(signup.starts_at))} · ${seatsText(signup)}
            </p>
            ${rosterHtml(signup, classes)}
          </article>`,
        )
        .join("");
    } catch {
      // The sheet itself works without it; the next round tries again.
    }
  }
  void refresh();
  const timer = setInterval(() => {
    if (!document.hidden) void refresh();
  }, 30_000);
  signal.addEventListener("abort", () => clearInterval(timer));
}
