import {
  apiFetch,
  ApiError,
  classLabel,
  escapeHtml,
  normalizeClass,
  requireElement as el,
  statusMessage,
  type CharacterPage,
} from "./api";
import { refreshWowheadLinks } from "./items";
import {
  fateText,
  itemFate,
  itemLimitRow,
  limitLines,
  parseCharacterSlug,
  pickBlocked,
  pickLimit,
  typeLines,
  type SoftresBoss,
  type SoftresEntry,
  type SoftresIdentity,
  type SoftresItem,
  type SoftresSheet,
} from "./softres";
import { characterMatches } from "./softres-matches";
import { SKULL } from "./softres-plan";
import { fillSpecs, specFromTree, specKey } from "./softres-spec";
import { recommendLoot, type RaidSuggestions } from "./softres-gear";

type Step = "character" | "bosses" | "loot" | "review" | "saved";
type Draft = {
  sheet: SoftresSheet;
  bosses: SoftresBoss[];
  items: Map<number, SoftresItem>;
  picks: number[];
};

type GuideOptions = {
  signal: AbortSignal;
  identity: () => SoftresIdentity | null;
  draft: () => Draft;
  setGuided: (guided: boolean) => void;
  save: () => Promise<SoftresEntry>;
  tile: (id: number, item?: SoftresItem) => string;
};

const startsAt = (iso: string) =>
  new Date(iso).toLocaleString(undefined, {
    weekday: "long",
    month: "long",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });

export function reserveGuide({ signal, identity, draft, setGuided, save, tile }: GuideOptions) {
  const guide = el("sr-guide");
  const content = el("sheet-content");
  const fields = el("identity-fields");
  const input = el<HTMLInputElement>("id-character");
  const classes = el<HTMLSelectElement>("id-class");
  const mySpec = el<HTMLSelectElement>("id-spec");
  const hint = el("id-character-hint");
  const matches = el("id-matches");
  const search = el<HTMLInputElement>("sr-search");
  const suggested = el<HTMLButtonElement>("sr-suggested");
  const all = el<HTMLButtonElement>("sr-all");
  const message = el("sr-error");
  const spec = el<HTMLSelectElement>("sr-spec");
  let ranking: AbortController | undefined;
  let rankingKey = "";
  let data: RaidSuggestions | null = null;
  signal.addEventListener("abort", () => ranking?.abort(), { once: true });
  let step: Step = "character";
  let profile: CharacterPage | null = null;
  let lookup: AbortController | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let showAll = false;
  let suggestions: ReturnType<typeof recommendLoot> = [];
  let available: SoftresItem[] = [];
  const counts = new Map<number, number>();

  function cancelLookup() {
    clearTimeout(timer);
    lookup?.abort();
    matches.replaceChildren();
    hint.textContent = "";
    profile = null;
  }
  signal.addEventListener("abort", cancelLookup, { once: true });

  function checkName(typed = false) {
    cancelLookup();
    const name = input.value.trim();
    if (name.length < 2) return;
    const slug = parseCharacterSlug(name);
    if (!slug) hint.textContent = "Add your surname to look up your character. You can also continue without it.";
    lookup = new AbortController();
    const current = lookup.signal;
    timer = setTimeout(
      () => {
        const viewer = identity();
        if (typed && viewer) {
          void characterMatches(name, viewer, draft().sheet, current).then((rows) => {
            if (current.aborted || profile || input.value.trim() !== name) return;
            matches.innerHTML = rows
              .map(
                (row) =>
                  `<button type="button" class="sr-link" data-class="${row.wowClass ?? ""}">${escapeHtml(row.name)}</button>`,
              )
              .join("");
          });
        }
        if (!slug) return;
        void apiFetch<CharacterPage>(`/api/characters/${encodeURIComponent(slug)}`, { signal: current })
          .then((page) => {
            if (current.aborted || input.value.trim() !== name) return;
            profile = page;
            if (page.class && page.class !== classes.value) {
              classes.value = page.class;
              fillSpecs(classes, mySpec);
            }
            if (!mySpec.value) mySpec.value = specFromTree(page.class, page.spec);
            matches.replaceChildren();
            hint.textContent = `Found ${page.name} ${page.surname} on Battle.net${page.class ? ` (${classLabel(page.class)})` : ""}.`;
            if (!guide.hidden && (step === "bosses" || step === "loot")) void loadSuggestions();
          })
          .catch((err: unknown) => {
            if (current.aborted) return;
            hint.textContent =
              err instanceof ApiError && err.status === 404
                ? "No exact match. Check the spelling or continue with this name."
                : "Battle.net lookup unavailable. You can still pick a class and continue.";
          });
      },
      typed ? 375 : 0,
    );
  }
  input.addEventListener(
    "input",
    () => {
      message.textContent = "";
      checkName(true);
    },
    { signal },
  );
  matches.addEventListener(
    "click",
    (event) => {
      const button = (event.target as Element).closest("button");
      if (!button) return;
      input.value = button.textContent ?? "";
      classes.value = button.dataset.class ?? "";
      fillSpecs(classes, mySpec, "");
      input.focus();
      checkName();
    },
    { signal },
  );
  fields.addEventListener(
    "change",
    (event) => {
      if ((event.target as HTMLInputElement).name === "id-character-pick") checkName();
    },
    { signal },
  );

  /** Picks for the character typed here, with any extra ones they get. */
  const myLimit = (sheet: SoftresSheet) => pickLimit(sheet, input.value, normalizeClass(classes.value), mySpec.value);

  function intro({ sheet, items, bosses }: Draft) {
    const limit = myLimit(sheet);
    const types = typeLines(sheet);
    const rules = limitLines(sheet).join(" ");
    el("sr-raid").textContent = sheet.raid_name;
    el("sr-event").textContent = [
      sheet.title,
      `Led by ${sheet.leader_name}`,
      sheet.starts_at && startsAt(sheet.starts_at),
    ]
      .filter(Boolean)
      .join(" · ");
    el("sr-allowance").textContent = !limit
      ? "The raid has started, so late players get no soft reserves. Roll MS > OS on items nobody reserved."
      : `You have ${limit} soft reserve${limit === 1 ? "" : "s"} (SR). If your item drops, you get priority. If others reserve it too, you roll against them.` +
        (limit > 1
          ? sheet.allow_double
            ? " You can use more than one pick on the same item."
            : " Pick different items."
          : "") +
        (rules && !sheet.downed_bosses.length ? ` ${rules}` : "");
    el("sr-leader-note").textContent = sheet.note;
    el("sr-hr").innerHTML = sheet.hard_reserves.length
      ? "The leader set these aside (HR). You can’t pick them." +
        sheet.hard_reserves
          .map((id) => {
            const fate = itemLimitRow(sheet.limits, id)?.de ? "de" : "hr";
            return `<span title="${escapeHtml(fateText(sheet, id, fate))}">${tile(id, items.get(id))}</span>`;
          })
          .join("")
      : types.length
        ? ""
        : "None. The leader hasn’t set any loot aside.";
    if (types.length) el("sr-hr").insertAdjacentHTML("beforeend", `<span>${escapeHtml(types.join(" "))}</span>`);
    el("sr-identity-help").textContent = identity()?.characters.length
      ? "Choose a character or enter another name. We’ll check for gear upgrades where Armory data is available."
      : "Enter your name and class, or sign in with Battle.net to load your characters and compare gear.";
    const skipped = sheet.boss_plan?.skipped ?? [];
    const planned = bosses.filter((b) => !skipped.includes(b.name));
    const dead = planned.filter((b) => sheet.downed_bosses.includes(b.name)).length;
    el("sr-plan-heading").textContent =
      `${planned.length} ${planned.length === 1 ? "boss" : "bosses"} planned${dead ? `, ${dead} down` : ""}`;
    el("sr-route").innerHTML = bosses
      .map(({ name }) => {
        const label = escapeHtml(name);
        if (skipped.includes(name))
          return `<li class="skipped"><s>${label}</s><span class="sr-only"> (not this run)</span></li>`;
        return sheet.downed_bosses.includes(name)
          ? `<li class="down">${label}${SKULL}<span class="sr-only"> (dead)</span></li>`
          : `<li>${label}</li>`;
      })
      .join("");
    el("sr-extra").textContent =
      sheet.boss_plan?.extra_rule === "one_sr"
        ? "If we add a wing, you get one new soft reserve for it. Make that pick with the leader when the wing opens. It doesn’t use a pick here."
        : "For extra bosses, main spec rolls before off spec (MS > OS). Your picks here only cover the planned run.";
  }

  function competition(id: number, sheet: SoftresSheet) {
    if (sheet.hidden) return "Reserves hidden until lock";
    const count = counts.get(id) ?? 0;
    const text = `${count} other ${count === 1 ? "player" : "players"}`;
    if (!count) return text;
    return `<strong${draft().picks.includes(id) ? ' class="softres-rivals"' : ""}>${text}</strong>`;
  }

  async function loadSuggestions(requestedSpec?: string) {
    const { sheet } = draft();
    const wowClass = normalizeClass(classes.value);
    const character = parseCharacterSlug(input.value);
    const key = `${sheet.raid}/${wowClass}/${character}/${mySpec.value}`;
    if (key === rankingKey && !requestedSpec && (data || ranking)) return;
    ranking?.abort();
    rankingKey = key;
    ranking = undefined;
    data = null;
    if (!requestedSpec) el("sr-build").hidden = true;
    if (!wowClass) {
      if (step === "loot") rank();
      return;
    }
    ranking = new AbortController();
    const current = ranking.signal;
    const query = new URLSearchParams({ wow_class: wowClass });
    if (character) query.set("character", character);
    const build = requestedSpec ?? specKey(mySpec.value);
    if (build) query.set("spec", build);
    if (step === "loot") rank();
    try {
      const result = await apiFetch<RaidSuggestions>(
        `/api/softres/raids/${encodeURIComponent(sheet.raid)}/suggestions?${query}`,
        { signal: current },
      );
      if (current.aborted) return;
      data = result;
      spec.replaceChildren(...result.specs.map((s) => new Option(s.label, s.key)));
      spec.value = result.spec;
      el("sr-build").hidden = result.specs.length === 0;
    } catch (err) {
      if (current.aborted) return;
      if (!(err instanceof ApiError)) throw err;
    }
    ranking = undefined;
    if (step === "loot") rank();
  }

  function rank() {
    const { sheet, items } = draft();
    const wowClass = normalizeClass(classes.value);
    available = Array.from(items.values()).filter((i) => !i.boss || !sheet.boss_plan?.skipped.includes(i.boss));
    const eligible = available.filter(
      (i) => !itemFate(sheet, i) && !blockedReason(sheet, i.id) && !(i.boss && sheet.downed_bosses.includes(i.boss)),
    );
    suggestions = data ? recommendLoot(eligible, data) : [];
    suggested.hidden = !suggestions.length;
    el("sr-loot-title").textContent = `Choose up to ${myLimit(sheet)} for ${input.value.trim()}`;
    const advice = ranking
      ? "Looking up gear suggestions…"
      : !wowClass
        ? "Choose a class on the character step for suggestions."
        : !data
          ? "Gear suggestions are unavailable right now."
          : !suggestions.length
            ? "No suggested drops for this build on the planned bosses."
            : data.character && data.items.some((item) => item.replaces)
              ? `Comparing ${data.character}’s Armory gear where possible.`
              : `Ranked by ${classLabel(wowClass)} stat weights, without an Armory comparison.`;
    el("sr-advice").textContent =
      advice +
      (suggestions.length ? " Trinket effects and set bonuses aren’t scored." : "") +
      " All loot includes off-spec items.";
    renderDrops();
  }

  const blockedReason = (sheet: SoftresSheet, id: number) =>
    pickBlocked(sheet, id, counts.get(id) ?? 0, {
      wowClass: normalizeClass(classes.value),
      usable: sheet.limits?.usable && data ? new Set(data.usable) : null,
    });

  function renderDrops() {
    const { sheet, picks, items } = draft();
    const query = search.value.trim().toLowerCase();
    const browse = showAll || !suggestions.length;
    suggested.setAttribute("aria-pressed", String(!browse));
    all.setAttribute("aria-pressed", String(browse));
    const rows = browse ? available.map((item) => ({ item, reason: "" })) : suggestions;
    const html = rows
      .filter(({ item }) => !query || `${item.name} ${item.slot} ${item.boss ?? ""}`.toLowerCase().includes(query))
      .map(({ item, reason }) => {
        const id = item.id;
        const n = picks.filter((p) => p === id).length;
        const fate = itemFate(sheet, item);
        const unavailable = fate
          ? fate === "de"
            ? "For disenchant"
            : "Hard reserved"
          : item.boss && sheet.downed_bosses.includes(item.boss)
            ? "Defeated"
            : blockedReason(sheet, id);
        const same = sheet.allow_double ? (sheet.limits?.copies ?? Infinity) : 1;
        const full = picks.length >= myLimit(sheet) || (n > 0 && n >= same);
        const action = unavailable || (n ? (full ? "Picked" : "Add again") : "Reserve");
        return `<li data-selected="${n > 0}" data-rivals="${n > 0 && !sheet.hidden && counts.has(id)}"><div>${tile(id, item)}<small>${escapeHtml([item.boss, item.slot].filter(Boolean).join(" · "))}</small>${reason ? `<small class="sr-reason">${escapeHtml(reason)}</small>` : ""}</div>
        <span>${unavailable ? "" : competition(id, sheet)}</span><button type="button" data-add="${id}" aria-label="${action}: ${escapeHtml(item.name)}" ${full || unavailable ? "disabled" : ""}>${action}</button></li>`;
      });
    el("sr-drops").innerHTML = html.length
      ? `<ul class="sr-list">${html.join("")}</ul>`
      : `<p>${query ? "Nothing matches this search." : "No loot is listed for this run."}</p>`;
    el("sr-picked").innerHTML =
      `<strong>${picks.length} of ${myLimit(sheet)} picked</strong>` +
      picks
        .map(
          (id, i) =>
            `<button type="button" data-remove="${i}" aria-label="Remove ${escapeHtml(items.get(id)?.name ?? `Item ${id}`)}">${escapeHtml(items.get(id)?.name ?? `Item ${id}`)} <span aria-hidden="true">×</span></button>`,
        )
        .join("");
    el<HTMLButtonElement>("sr-review-btn").disabled = !picks.length;
    refreshWowheadLinks();
  }

  function receipt(entry?: SoftresEntry) {
    const { sheet, items, picks } = draft();
    const selected = entry?.items ?? picks;
    el("sr-result").textContent = entry ? `You’re in, ${entry.character}` : "Check your picks";
    el("sr-player").textContent = (
      entry
        ? [sheet.starts_at ? `See you ${startsAt(sheet.starts_at)}` : "Your reserves are saved", entry.note]
        : [input.value.trim(), sheet.title, mySpec.value]
    )
      .filter(Boolean)
      .join(" · ");
    el("sr-drop-tip").hidden = !entry;
    el("sr-receipt").innerHTML = selected
      .map(
        (id) =>
          `<li><div>${entry ? tile(id, items.get(id)).replace("/medium/", "/large/") : tile(id, items.get(id))}<small>${escapeHtml(items.get(id)?.boss ?? "")}</small></div><span>${competition(id, sheet)}</span></li>`,
      )
      .join("");
    const left = myLimit(sheet) - selected.length;
    el("sr-next").textContent = entry
      ? `You can change your picks until ${sheet.locks_at ? startsAt(sheet.locks_at) : "the leader locks the sheet"}.` +
        (!entry.battlenet && !entry.discord ? " Use this browser to edit them." : "")
      : left > 0
        ? `You still have ${left} unused ${left === 1 ? "pick" : "picks"}. You can save now or go back.`
        : "Save to put these picks on the raid sheet.";
    el("sr-confirm").hidden = Boolean(entry);
    el("sr-complete").hidden = !entry;
    const join = el<HTMLAnchorElement>("sr-join");
    const url = sheet.discord?.status === "ready" && (sheet.discord.invite_url || sheet.discord.channel_url);
    join.hidden = !url;
    if (url) join.href = url;
    refreshWowheadLinks();
  }

  function go(next: Step, focus = true, saved?: SoftresEntry) {
    if (next === "bosses" && !input.value.trim()) {
      message.textContent = "Enter your character name to continue.";
      input.focus();
      return;
    }
    step = next;
    guide.dataset.step = step;
    message.textContent = "";
    const stages = ["character", "bosses", "loot", "review"];
    const active = step === "saved" ? "review" : step;
    el("sr-steps").hidden = step === "saved";
    el("sr-steps")
      .querySelectorAll("li")
      .forEach((li, i) => {
        if (stages[i] === active) li.setAttribute("aria-current", "step");
        else li.removeAttribute("aria-current");
      });
    for (const section of stages) el(section === "review" ? "sr-summary" : `sr-${section}`).hidden = section !== active;
    if (step === "bosses") {
      showAll = false;
      search.value = "";
      void loadSuggestions();
    } else if (step === "loot") {
      rank();
    } else if (active === "review") receipt(saved);
    if (focus) {
      el("sr-step").focus({ preventScroll: true });
      guide.scrollIntoView({ block: "start" });
    }
  }

  function close() {
    guide.hidden = true;
    delete content.dataset.guided;
    el("identity-chamber").append(fields);
    setGuided(false);
    el("start-guide").focus();
  }
  function open(initial = false) {
    const current = draft();
    const { sheet } = current;
    if (sheet.locked || sheet.ended_at) return;
    counts.clear();
    if (!sheet.hidden) {
      for (const entry of sheet.entries) {
        if (entry.id === sheet.mine?.id) continue;
        for (const id of new Set(entry.items)) counts.set(id, (counts.get(id) ?? 0) + 1);
      }
    }
    guide.hidden = false;
    content.dataset.guided = "";
    setGuided(true);
    el("sr-fields").append(fields);
    intro(current);
    const saved = initial ? sheet.mine : null;
    if (!saved) checkName();
    go(saved ? "saved" : "character", !initial, saved ?? undefined);
    refreshWowheadLinks();
  }
  el("start-guide").addEventListener("click", () => open(), { signal });
  guide.addEventListener(
    "click",
    (event) => {
      const button = (event.target as Element).closest("button");
      if (!button) return;
      const { go: target, add, remove } = button.dataset;
      if (target === "advanced") close();
      else if (target) go(target as Step);
      else if (button === suggested || button === all) {
        showAll = button === all;
        search.value = "";
        renderDrops();
      } else if (add || remove !== undefined) {
        const { picks } = draft();
        if (add) {
          if (!suggestions.length) showAll = true;
          picks.push(Number(add));
        } else picks.splice(Number(remove), 1);
        renderDrops();
        const control = add
          ? guide.querySelector<HTMLButtonElement>(`[data-add="${add}"]:enabled`)
          : guide.querySelector<HTMLButtonElement>("[data-remove]");
        (control ?? (picks.length ? el("sr-review-btn") : all)).focus({ preventScroll: true });
      }
    },
    { signal },
  );
  spec.addEventListener(
    "change",
    () => {
      search.value = "";
      showAll = false;
      void loadSuggestions(spec.value);
    },
    { signal },
  );
  search.addEventListener(
    "input",
    () => {
      if (search.value) showAll = true;
      renderDrops();
    },
    { signal },
  );
  el("sr-submit").addEventListener(
    "click",
    async () => {
      guide.inert = true;
      message.textContent = "";
      el("sr-submit").textContent = "Saving…";
      try {
        const entry = await save();
        guide.inert = false;
        if (!signal.aborted) go("saved", true, entry);
      } catch (err) {
        message.textContent =
          err instanceof ApiError && err.status === 409 && err.detail === "locked"
            ? "The sheet just locked. Your changes weren’t saved. Contact the leader."
            : statusMessage(err);
      } finally {
        guide.inert = false;
        el("sr-submit").textContent = "Save my reserves";
      }
    },
    { signal },
  );
  return {
    open,
    close,
    cancelLookup,
    get active() {
      return !guide.hidden;
    },
  };
}
