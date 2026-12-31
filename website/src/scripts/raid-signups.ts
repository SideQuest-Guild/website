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
};
export type DiscordServer = {
  id: string;
  name: string;
  icon_url: string | null;
  can_manage: boolean;
  channels: Named[];
  roles: Named[];
  settings: ServerSettings;
};
export type DiscordServers = { invite_url: string | null; servers: DiscordServer[] };

export type RaidRole = "tank" | "melee" | "ranged" | "healer";
export type RaidAnswer = "going" | "bench" | "late" | "tentative" | "absent";
export type SignupPerson = {
  number: number;
  name: string;
  status: RaidAnswer;
  role: RaidRole | null;
  wow_class: CharClass | null;
  spec: string | null;
};
export type RaidSignup = {
  id: string;
  server_id: string;
  server_name: string;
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
  closed: boolean;
  cancelled: boolean;
  message_url: string | null;
  post_error: string | null;
  can_manage: boolean;
  people: SignupPerson[];
};
export type SignupCreate = {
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

/** An ISO time as a `datetime-local` value where the visitor is. */
export function localInput(iso: string): string {
  const date = new Date(iso);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

function personHtml(person: SignupPerson, classes: GameClass[]): string {
  const color = person.wow_class ? ` style="color: var(--c-${person.wow_class})"` : "";
  return `<li>
    <span class="signup-number">${person.number}</span>
    ${specIconHtml(classes, person.wow_class, person.spec)}
    <span class="signup-name"${color}>${escapeHtml(person.name)}</span>
  </li>`;
}

function groupHtml(label: string, people: SignupPerson[], classes: GameClass[]): string {
  return `<div class="signup-group">
    <h4>${label} <span>${people.length}</span></h4>
    <ul>${people.map((person) => personHtml(person, classes)).join("")}</ul>
  </div>`;
}

/** Everyone who answered, by role, then those who aren't simply coming. */
export function rosterHtml(signup: RaidSignup, classes: GameClass[]): string {
  if (!signup.people.length) return `<p class="aside">Nobody has signed up yet.</p>`;
  const going = signup.people.filter((person) => person.status === "going");
  const roles = ROLE_LABELS.map(([role, label]) =>
    groupHtml(
      label,
      going.filter((person) => person.role === role),
      classes,
    ),
  );
  const others = OTHER_LABELS.map(([status, label]) => ({
    label,
    people: signup.people.filter((person) => person.status === status),
  })).filter(({ people }) => people.length);
  return `<div class="signup-roster">${roles.join("")}</div>${
    others.length
      ? `<div class="signup-roster signup-others">${others.map(({ label, people }) => groupHtml(label, people, classes)).join("")}</div>`
      : ""
  }`;
}

/** "12 of 20 seats taken". Late raiders keep their seat, as the bot counts them. */
export function seatsText(signup: RaidSignup): string {
  const taken = signup.people.filter((person) => person.status === "going" || person.status === "late").length;
  return `${taken} of ${signup.size} seats taken`;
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
