import { apiFetch, ApiError, escapeHtml, requireElement, type CharacterRun } from "./api";

const PAGE_SIZE = 6;
const source = { guild: "Guild", pug: "My PUG", raid: "Raid attendance", event: "Event", pvp: "Battleground" };
const date = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", year: "numeric" });
const time = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });

function runRow(run: CharacterRun): string {
  const when = new Date(run.started_at);
  const heading = `<time datetime="${escapeHtml(run.started_at)}">${date.format(when)}<small>${time.format(when)}</small></time>
    <span>${escapeHtml(run.title)}<small>${source[run.kind]}${run.standby ? " · Standby" : ""}</small></span>`;
  const [first] = run.pulls;
  if (!first) {
    const link = run.match_id
      ? `<a href="/pvp/match/?id=${encodeURIComponent(run.match_id)}">Scoreboard</a>`
      : run.event_id
        ? `<a href="/events/detail/?id=${encodeURIComponent(run.event_id)}">Event details</a>`
        : "";
    return `<li class="char-run"><div class="char-run-head">${heading}</div>${link}</li>`;
  }
  const kills = run.pulls.reduce((count, pull) => count + Number(pull.success), 0);
  const attempts = run.pulls
    .map(
      (pull) => `<li>
      <a href="/pulls/pull/?id=${encodeURIComponent(pull.id)}">
        <time>${time.format(new Date(pull.started_at))}</time>
        <span>${escapeHtml(pull.encounter)}</span>
        <span class="${pull.success ? "char-kill" : ""}">${pull.success ? "Kill" : "Wipe"}</span>
      </a>
    </li>`,
    )
    .join("");
  return `<li class="char-run">
    <details name="character-night">
      <summary class="char-run-head">${heading}
        <span class="char-run-result">${run.pulls.length} ${run.pulls.length === 1 ? "pull" : "pulls"} · ${kills} ${kills === 1 ? "kill" : "kills"}</span>
      </summary>
      <ol class="char-attempts">${attempts}</ol>
    </details>
    <a href="/pulls/pull/?id=${encodeURIComponent(first.id)}&amp;fights=all">Raid report</a>
  </li>`;
}

/** Load the private index only on first use. The public sheet must never contain member-only report IDs. */
export function setupCharacterHistory(slug: string, signal: AbortSignal): () => void {
  const status = requireElement("char-history-status");
  const list = requireElement("char-history-list");
  const pager = requireElement("char-history-pager");
  const newer = requireElement<HTMLButtonElement>("char-newer");
  const older = requireElement<HTMLButtonElement>("char-older");
  const retry = requireElement("char-history-retry");
  let runs: CharacterRun[] = [];
  let offset = 0;
  let started = false;

  function render(): void {
    list.innerHTML = runs
      .slice(offset, offset + PAGE_SIZE)
      .map(runRow)
      .join("");
    status.textContent = runs.length
      ? "Guild activity and your own PUG uploads. Select a pull count to see the attempts."
      : "No recorded runs for this character yet.";
    pager.hidden = runs.length <= PAGE_SIZE;
    newer.disabled = offset === 0;
    older.disabled = offset + PAGE_SIZE >= runs.length;
    requireElement("char-history-page").textContent =
      `${offset + 1}–${Math.min(offset + PAGE_SIZE, runs.length)} of ${runs.length}`;
  }

  async function load(): Promise<void> {
    if (started) return;
    started = true;
    retry.hidden = true;
    status.textContent = "Loading history…";
    try {
      runs = await apiFetch<CharacterRun[]>(`/api/characters/${encodeURIComponent(slug)}/history`, { signal });
      if (!signal.aborted) render();
    } catch (error) {
      if (signal.aborted) return;
      if (error instanceof ApiError && error.status === 401) {
        const next = encodeURIComponent(location.pathname + location.search + "#history");
        status.innerHTML = `Run history is for guild members. <a href="/auth/discord/login?next=${next}">Sign in with Discord</a>`;
      } else if (error instanceof ApiError && error.status === 403) {
        status.textContent = "Only SideQuest guild members can browse run history.";
      } else {
        started = false;
        status.textContent = "Couldn't load this character's history.";
        retry.hidden = false;
      }
    }
  }

  retry.addEventListener("click", () => void load());
  newer.addEventListener("click", () => {
    offset -= PAGE_SIZE;
    render();
  });
  older.addEventListener("click", () => {
    offset += PAGE_SIZE;
    render();
  });
  return () => void load();
}
