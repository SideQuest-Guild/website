import { escapeHtml, requireElement, type PullSummary } from "./api";
import { after, timestamp, type Moment } from "./pull-events";
import { POOL_MARKER_MS } from "./pull-effects";
import { playerOwner, specClass } from "./pull-review-helpers";
import type { PullReplay } from "./pull-review-replay";
import { setupScore } from "./pull-score";

const PAGE = 40;
const button = (id: string) => requireElement<HTMLButtonElement>(`pull-${id}`);
const labels = {
  hit: "Hit",
  cast: "Cast",
  death: "Death",
  interrupt: "Interrupt",
  debuff: "Debuff",
  dispel: "Dispel",
  heal: "Heal",
};

export function setupTimeline(
  summary: PullSummary,
  replay: PullReplay,
  seek: (t: number) => void,
  refresh: () => void,
  signal: AbortSignal,
) {
  const events = replay.events;
  const list = requireElement("pull-timeline");
  const readout = requireElement("pull-moment");
  const search = requireElement<HTMLInputElement>("pull-find");
  const kind = requireElement<HTMLSelectElement>("pull-kind");
  const ranked = button("ranked"),
    timeline = button("chronological");
  const prev = button("event-prev"),
    next = button("event-next"),
    lead = button("lead");
  const earlier = button("earlier"),
    later = button("later");
  const count = requireElement("pull-event-count");
  const score = setupScore(replay.durationMs, summary.boss_hp, seek, select, signal);
  const data = summary.damage_hits;
  const coverage = requireElement("pull-coverage");
  coverage.textContent = !data
    ? "This upload only records individual hits in death recaps. Damage totals cover the full fight."
    : data.hits.length < data.total
      ? `Showing the ${data.hits.length.toLocaleString()} biggest of ${data.total.toLocaleString()} recorded hits. Totals cover the full fight.`
      : `${data.total.toLocaleString()} individual ${data.total === 1 ? "hit" : "hits"} recorded. Heals appear only in death recaps.`;

  if (!summary.debuff_windows && (summary.debuffs.length || summary.dispels.length)) {
    coverage.append(" This upload has no debuff start times.");
  } else if (summary.debuff_windows?.length === 4096) {
    coverage.append(" Debuff timing is limited to the first 4,096 applications.");
  }
  if (events.some((e) => e.effect?.pool)) {
    coverage.append(
      ` Mycosis pools mark estimated dispel positions for ${POOL_MARKER_MS / 1000} seconds. Size and duration aren’t logged.`,
    );
  }

  let byDamage = false;
  let rows: Moment[] = [],
    ordered: Moment[] = [];
  let page = 0;
  let active: Moment | undefined, chosen: Moment | undefined;
  let cursor = -1;

  function describe(e: Moment, full = false) {
    const unit = e.unit == null ? undefined : summary.units[e.unit];
    const klass = specClass(unit?.spec_id);
    const pct = e.kind === "hit" && unit?.max_hp ? ` · ${Math.round((100 * e.amount) / unit.max_hp)}% of max HP` : "";
    const amount = e.amount ? `${e.kind === "hit" ? "−" : "+"}${e.amount.toLocaleString()}` : labels[e.kind];
    const title = escapeHtml(e.title);
    const actor =
      klass && e.kind !== "cast"
        ? `<span class="cls-${klass}"><span class="event-actor">${title}</span></span>`
        : `<span>${title}</span>`;
    return `<time>${timestamp(e.t)}</time>${actor}<strong>${amount}</strong><span class="event-detail">${escapeHtml(e.detail)}${full ? pct : ""}</span>`;
  }

  function renderPage() {
    const start = page * PAGE;
    const end = Math.min(start + PAGE, ordered.length);
    list.innerHTML =
      ordered
        .slice(start, end)
        .map(
          (e, i) =>
            `<li><button type="button" data-event="${start + i}" data-kind="${e.kind}" aria-current="${e === active}">${describe(e)}</button></li>`,
        )
        .join("") ||
      `<li class="aside">${search.value ? "No matching events. Try another player or spell." : "No events recorded for this selection."}</li>`;
    list.scrollTop = 0;
    count.textContent =
      ordered.length > PAGE ? `${start + 1}–${end} of ${ordered.length}` : `${end} ${end === 1 ? "event" : "events"}`;
    earlier.hidden = later.hidden = ordered.length <= PAGE;
    earlier.disabled = !page;
    later.disabled = end >= ordered.length;
  }

  function select(e: Moment, leadUp = false) {
    if (byDamage && e.kind !== "hit") {
      kind.value = "";
      mode(false);
    }
    chosen = e;
    const player = e.unit == null ? null : playerOwner(summary.units, e.unit);
    replay.select(player);
    seek(leadUp ? Math.max(0, e.t - 3000) : e.t);
  }

  function update(time: number) {
    score.update(time);
    const index = chosen?.t === time ? rows.indexOf(chosen) : after(rows, time) - 1;
    const current = rows[index];
    const upcoming = index < 0 && rows.length > 0;
    const event = current ?? rows[0];
    const noPrevious = index < 0 || (index === 0 && time === current?.t);
    if (prev.disabled !== noPrevious) prev.disabled = noPrevious;
    if (cursor === index && event === active) return;
    cursor = index;
    active = event;
    next.disabled = index + 1 >= rows.length;
    lead.hidden = !event?.t;
    if (event) {
      readout.dataset.kind = event.kind;
      readout.innerHTML = `${upcoming ? '<span class="event-next">Next</span>' : ""}${describe(event, true)}`;
    } else {
      readout.textContent = "No matching events";
    }
    list.querySelector('[aria-current="true"]')?.setAttribute("aria-current", "false");
    if (!current) return;
    const item = byDamage ? ordered.indexOf(current) : index;
    const targetPage = Math.floor(item / PAGE);
    const follow = !byDamage || (current === chosen && current.t === time);
    if (page !== targetPage && follow) {
      page = targetPage;
      renderPage();
    }
    const row = list.querySelector<HTMLElement>(`[data-event="${item}"]`);
    if (row) {
      row.setAttribute("aria-current", "true");
      if (
        follow &&
        (row.offsetTop < list.scrollTop || row.offsetTop + row.offsetHeight > list.scrollTop + list.clientHeight)
      ) {
        list.scrollTop = row.offsetTop - (list.clientHeight - row.offsetHeight) / 2;
      }
    }
  }

  function filter() {
    const query = search.value.trim().toLowerCase();
    const matches = query ? events.filter((e) => `${e.title} ${e.detail}`.toLowerCase().includes(query)) : events;
    const type = byDamage ? "hit" : kind.value;
    rows = type ? matches.filter((e) => e.kind === type || (type === "debuff" && e.kind === "dispel")) : matches;
    ordered = byDamage ? rows.toSorted((a, b) => b.amount - a.amount) : rows;
    chosen = active = undefined;
    cursor = -2;
    page = 0;
    renderPage();
    score.show(byDamage ? matches : rows);
    update(replay.time);
  }
  function mode(rank: boolean) {
    byDamage = rank;
    ranked.setAttribute("aria-pressed", String(rank));
    timeline.setAttribute("aria-pressed", String(!rank));
    kind.hidden = rank;
    filter();
  }
  list.addEventListener(
    "click",
    (ev) => {
      const row = (ev.target as Element).closest<HTMLElement>("[data-event]");
      if (!row) return;
      select(ordered[Number(row.dataset.event)]!);
      if (list.closest(".pull-director")!.getBoundingClientRect().top < -100) {
        requireElement("pull-replay-canvas").scrollIntoView({ block: "start" });
      }
    },
    { signal },
  );
  lead.addEventListener(
    "click",
    () => {
      if (!active) return;
      const target = active;
      select(target, true);
      replay.play(target.t);
      refresh();
    },
    { signal },
  );
  prev.addEventListener("click", () => select(rows[cursor - (rows[cursor]!.t === replay.time ? 1 : 0)]!), { signal });
  next.addEventListener("click", () => select(rows[cursor + 1]!), { signal });
  earlier.addEventListener(
    "click",
    () => {
      page--;
      renderPage();
    },
    { signal },
  );
  later.addEventListener(
    "click",
    () => {
      page++;
      renderPage();
    },
    { signal },
  );
  timeline.addEventListener("click", () => mode(false), { signal });
  ranked.addEventListener("click", () => mode(true), { signal });
  search.addEventListener("input", filter, { signal });
  kind.addEventListener("change", filter, { signal });
  filter();
  return { update, atSelection: () => chosen?.t === replay.time };
}
