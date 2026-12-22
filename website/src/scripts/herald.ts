import { apiFetch, ApiError, escapeHtml as esc, fetchMe } from "./api";
import { itemLink, loadWowheadTooltips, refreshWowheadLinks } from "./items";
import { onPage } from "./page";

type Line = { text: string; url: string };
type Section = { title: string; lines: Line[] };
type Macro = { wow_class: string; title: string; code: string; detail: string };
type Issue = {
  week: string;
  number: number;
  headline: string;
  intro: string;
  sections: Section[];
  lesson: { title: string; body: string[]; tip: string };
  macros: Macro[];
  quiz: { question: string; choices: string[] };
  hunt: { image: string; clue: string } | null;
  prize: string;
  cover: string;
  caption: string;
};
type Newspaper = {
  issue: Issue | null;
  archive: { week: string; headline: string }[];
  open_for_entries: boolean;
  library: Macro[];
};
type Results = { entered: string[]; correct: string[]; titles: string[] };
type Desk = {
  preview: Issue;
  draft: Record<string, string | number | number[] | null> & { quip_ids: number[] };
  lessons: string[];
  contributions: { kind: string; id: number; author: string; value: string }[];
};
const changes: Record<string, true> = {
  Classes: true,
  Professions: true,
  Raids: true,
  Dungeons: true,
  "Blue posts": true,
};
const dateText = (week: string) =>
  new Date(`${week}T12:00:00Z`).toLocaleDateString("en-US", {
    month: "long",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  });
const byId = (id: string) => document.getElementById(id)!;
const message = (error: unknown) =>
  error instanceof ApiError && error.status ? error.detail : "Could not reach the guild site. Please try again.";

function line({ text, url }: Line) {
  const item = /^\/items\/detail\/\?id=(\d+)(?:&house=(\d+))?$/.exec(url);
  if (item) return `<p>${itemLink(Number(item[1]), text, undefined, item[2] ? Number(item[2]) : undefined)}</p>`;
  return `<p>${/^(https:\/\/|\/(?!\/))/.test(url) ? `<a href="${esc(url)}">${esc(text)}</a>` : esc(text)}</p>`;
}
function column(section: Section) {
  return `<section><h2>${esc(section.title)}</h2>${section.lines.map(line).join("")}</section>`;
}
function macro(m: Macro) {
  return `<div class="macro"><h3>${esc(m.title)} <small>· ${esc(m.wow_class)}</small></h3><p>${esc(m.detail)}</p><pre><code>${esc(m.code)}</code></pre><button type="button" data-copy>Copy macro</button></div>`;
}
function report(issue: Issue, plates: string[], prefix = "") {
  const news = issue.sections.filter((s) => !changes[s.title]);
  const notes = issue.sections.filter((s) => changes[s.title]);
  const story = news.find((s) => s.lines[0]?.text === issue.headline);
  const rest = news.filter((s) => s !== story);
  const hasNews = issue.headline !== issue.lesson.title && rest.length > 0;
  const lesson = `<section class="lesson">${hasNews ? `<h2>${esc(issue.lesson.title)}</h2>` : ""}${issue.lesson.body.map((p) => `<p>${esc(p)}</p>`).join("")}<p class="tip"><strong>Field note.</strong> ${esc(issue.lesson.tip)}</p></section>`;
  const lead = story?.lines[0];
  const art = issue.cover || plates[(issue.number - 1) % plates.length];
  return `<div class="front"><div class="lead">
    <h2>${esc(issue.headline)}</h2>${issue.intro ? `<p>${esc(issue.intro)}</p>` : ""}
    <figure><img ${issue.cover ? "" : 'class="plate"'} src="${esc(art)}" referrerpolicy="no-referrer" alt="${esc(issue.caption)}">${issue.caption ? `<figcaption>${esc(issue.caption)}</figcaption>` : ""}</figure>
    ${lead?.url ? line({ url: lead.url, text: story!.title }) : ""}${story?.lines.slice(1).map(line).join("") ?? ""}
    ${hasNews ? "" : `<div id="${prefix}lesson">${lesson}</div>`}
  </div><aside class="rail">${hasNews ? rest.slice(0, 2).map(column).join("") : `<h2>Macro of the week</h2>${issue.macros.map(macro).join("")}`}</aside></div>
  ${
    rest.length > (hasNews ? 2 : 0)
      ? `<div class="spread">${rest
          .slice(hasNews ? 2 : 0)
          .map(column)
          .join("")}</div>`
      : ""
  }
  ${hasNews ? `<div id="${prefix}lesson" class="spread">${lesson}<section><h2>Macros of the week</h2>${issue.macros.map(macro).join("")}</section></div>` : ""}
  ${notes.length ? `<section class="dispatch" id="${prefix}changes"><h2>This week in Azeroth</h2><div class="columns">${notes.map((s) => `<div><h3>${esc(s.title)}</h3>${s.lines.slice(0, 2).map(line).join("")}${s.lines.length > 2 ? `<details><summary>Read ${s.lines.length - 2} more</summary>${s.lines.slice(2).map(line).join("")}</details>` : ""}</div>`).join("")}</div></section>` : ""}`;
}

const seal = `<svg class="seal" viewBox="0 0 80 80" aria-hidden="true"><path fill="currentColor" d="M40 3Q49 0 55 7T68 14Q78 18 76 31T78 46Q79 55 69 62T56 73Q51 80 39 76T24 74Q15 75 11 65T4 52Q0 46 5 36T7 21Q8 14 18 11T28 5Q32 2 40 3Z"/><circle cx="40" cy="40" r="29" fill="none" stroke="#e6b06c" stroke-width="2"/><path fill="#ffdfa2" d="m40 13 4 22 18 5-18 4-4 22-4-22-18-4 18-5z"/></svg>`;
function readers(issue: Issue, open: boolean, signedIn: boolean) {
  const actions = open && signedIn;
  const form = (kind: string, fields: string, label: string) =>
    `<form data-kind="${kind}">${fields}${actions ? `<button>${label}</button>` : ""}<p role="status"></p></form>`;
  const login = (section: string) =>
    `/auth/discord/login?next=${encodeURIComponent(`/weekly/?week=${issue.week}#${section}`)}`;
  const invite = !open
    ? "Entries have closed for this issue."
    : `${signedIn ? "" : `<a href="${login("readers")}">Sign in as a guild member</a> to enter. `}One entry per activity. Entries close Sunday at 11:59 pm Central.${issue.prize ? " We publish the winner’s name next Monday." : ""}`;
  const prize =
    open && issue.prize
      ? `<p><strong>${issue.hunt ? "Treasure hunt prize" : "Prize draw"}: ${esc(issue.prize)}</strong></p>${!issue.hunt && actions ? form("giveaway", "", "Enter the draw") : ""}`
      : "";
  const quiz = form(
    "quiz",
    `<fieldset ${actions ? "" : "disabled"}><legend>${esc(issue.quiz.question)}</legend>${issue.quiz.choices.map((v, i) => `<label class="answer"><input type="radio" name="value" value="${i}" required>${esc(v)}</label>`).join("")}</fieldset>`,
    "Check my answer",
  );
  const tavern = open
    ? `<section id="tavern"><h3>Overheard at the Tavern</h3>
      <p>What happened this week, in game or out? “Our tank went AFK to put the kids to bed. They’re both raiding with us now.”</p>
      <p>Monday’s public issue prints the first four stories with the writers’ Discord names unless an officer changes the picks. Ask before naming someone.</p>
      ${actions ? form("quip", '<label>Your one-liner (160 characters max)<textarea name="value" rows="2" maxlength="160" required></textarea></label>', "Send to the Tavern") : `<a href="${login("tavern")}">Sign in to send a story</a>`}</section>`
    : "";
  const hunt = issue.hunt
    ? `<div><h3>Lost in Azeroth</h3><figure><img loading="lazy" referrerpolicy="no-referrer" src="${esc(issue.hunt.image)}" alt="Mystery location"><figcaption>${esc(issue.hunt.clue)}</figcaption></figure>${actions ? form("hunt", '<label>Location<input name="value" maxlength="90" required></label>', "Submit location") : ""}</div>`
    : "";
  return `<section class="letters" id="readers"><h2>Readers’ corner</h2><p>${invite}</p>${prize}<div class="columns"><div><h3>Weekly trivia</h3>${quiz}${hunt}</div>${tavern}</div>
    ${
      actions
        ? `<details><summary>Send a letter or a screenshot</summary><p>Officers review submissions. If they select yours, we publish it with your Discord display name.</p>${form("spotlight", '<label>Nominate a guildmate<textarea name="value" required maxlength="240"></textarea></label>', "Send letter")}${form("photo", '<label>Public screenshot link<input name="value" type="url" required maxlength="600" pattern="https://.*"></label>', "Send screenshot")}</details>
    <div class="press">${form("read", "", "Mark as read")}<span id="titles"></span></div><details><summary>How to earn Discord titles</summary><p>Mark 3 issues as read for Subscriber, 10 for Regular Reader and 25 for Loremaster. Answer 5 questions correctly for Scholar.</p><p>Win a hunt for Cartographer. A published letter or Tavern story earns Correspondent. A cover photo earns Guild Photographer.</p></details>`
        : ""
    }</section>`;
}
function showResults(root: HTMLElement, results: Results) {
  for (const kind of results.entered) {
    const form = root.querySelector<HTMLFormElement>(`form[data-kind="${kind}"]`);
    if (!form) continue;
    form.querySelectorAll("button, input, textarea").forEach((el) => el.setAttribute("disabled", ""));
    const status = form.querySelector<HTMLElement>("[role=status]")!;
    if (kind === "read") {
      form.querySelector("button")?.remove();
      status.innerHTML = `${seal} Issue read`;
    } else if (kind === "quiz" || kind === "hunt")
      status.textContent = results.correct.includes(kind)
        ? kind === "hunt"
          ? "Correct. You’re in the hunt draw!"
          : "Correct. That counts toward Scholar."
        : "Not quite. Try again next week.";
    else status.textContent = kind === "giveaway" ? "You’re in the draw." : "Sent to the editors.";
  }
  const titles = root.querySelector("#titles");
  if (titles) titles.textContent = results.titles.join(" · ");
}
function library(macros: Macro[]) {
  byId("library").hidden = false;
  const select = byId("macro-class") as HTMLSelectElement;
  const classes = new Set(macros.map((m) => m.wow_class));
  for (const name of classes) select.add(new Option(name, name));
  const key = "sq-herald-class";
  try {
    const last = localStorage.getItem(key);
    if (last && classes.has(last)) select.value = last;
  } catch {
    // The library also works when the browser blocks storage.
  }
  const show = () => {
    byId("macro-pages").innerHTML = macros
      .filter((m) => m.wow_class === select.value)
      .map(macro)
      .join("");
  };
  select.addEventListener("change", () => {
    show();
    try {
      localStorage.setItem(key, select.value);
    } catch {
      // Keep this choice for the current page only.
    }
  });
  show();
}
function editor(desk: Desk) {
  const { draft, preview, lessons, contributions } = desk;
  const field = (key: string, label: string, max: number, type = "text") =>
    `<label>${label}<input name="${key}" type="${type}" maxlength="${max}" value="${esc(String(draft[key] ?? ""))}"></label>`;
  const menu = (key: string, label: string, options: { id: number; value: string }[]) =>
    `<label>${label} <select name="${key}"><option value="">Automatic</option>${options.map((o) => `<option value="${o.id}" ${draft[key] === o.id ? "selected" : ""}>${esc(o.value)}</option>`).join("")}</select></label>`;
  const entries = (kind: string) =>
    contributions.filter((c) => c.kind === kind).map((c) => ({ id: c.id, value: `${c.author}: ${c.value}` }));
  const quips = entries("quip");
  return `<form id="edit-paper"><input type="hidden" name="week" value="${preview.week}"><p>Next issue: ${dateText(preview.week)}, 6 pm Central. Leave fields empty to use the weekly report.</p><div class="fields">
  ${field("headline", "Headline", 95)}${field("intro", "Opening note", 320)}${field("cover", "Cover image (HTTPS)", 600, "url")}${field("caption", "Photo caption", 120)}
  ${menu(
    "lesson_index",
    "Lesson",
    lessons.map((value, id) => ({ id, value })),
  )}${menu("spotlight_id", "Publish a letter", entries("spotlight"))}${menu("photo_id", "Feature a photo instead of the cover", entries("photo"))}
  ${field("prize", "Prize for the hunt, or a separate draw without a hunt", 100)}</div>
  <fieldset class="tavern-picks"><legend>Overheard at the Tavern</legend>
  ${
    quips.length
      ? `<p>Leave all unchecked to print the first four. Pick up to four to print only those stories.</p>${quips
          .map(
            ({ id, value }) =>
              `<label class="answer"><input type="checkbox" name="quip_ids" value="${id}" ${draft.quip_ids.includes(id) ? "checked" : ""}>${esc(value)}</label>`,
          )
          .join("")}`
      : "<p>No stories yet.</p>"
  }  <label class="answer"><input type="checkbox" name="skip_tavern" ${draft.skip_tavern ? "checked" : ""}>Skip the column this week</label></fieldset>
  ${contributions
    .filter((c) => c.kind === "photo")
    .map((c) => `<p><a target="_blank" rel="noreferrer" href="${esc(c.value)}">Review ${esc(c.author)}’s photo</a></p>`)
    .join("")}
  <h3>Lost in Azeroth</h3><p>Fill all three fields to run a hunt. Use a link that will not expire.</p>${field("image", "Mystery image (HTTPS)", 600, "url")}${field("clue", "Clue", 150)}${field("answer", "Exact location (private)", 90)}
  <button>Save and preview</button><p role="status"></p></form>
  <details><summary>Preview: ${esc(preview.headline)}</summary>${report(preview, JSON.parse(byId("top").dataset.plates!), "preview-")}<p>${esc(preview.quiz.question)}</p>${preview.hunt ? `<figure><img referrerpolicy="no-referrer" src="${esc(preview.hunt.image)}" alt="Mystery location"><figcaption>${esc(preview.hunt.clue)}</figcaption></figure>` : ""}</details>`;
}

export function initHerald() {
  onPage(".herald", (signal) => {
    const root = byId("top");
    const paper = byId("paper");
    const state = byId("paper-state");
    const params = new URLSearchParams(location.search);
    const week = params.get("week");
    let current = "";
    root.addEventListener("click", async (e) => {
      const btn = (e.target as Element).closest<HTMLButtonElement>("[data-copy]");
      if (!btn) return;
      const code = btn.parentElement!.querySelector("code")!;
      try {
        await navigator.clipboard.writeText(code.textContent!);
        btn.textContent = "Copied";
      } catch {
        window.getSelection()?.selectAllChildren(code);
        btn.textContent = "Selected. Copy with Ctrl+C or ⌘C.";
      }
    });
    root.addEventListener("submit", async (e) => {
      e.preventDefault();
      const form = e.target as HTMLFormElement;
      const button = form.querySelector("button")!;
      const data = new FormData(form);
      const status = form.querySelector<HTMLElement>("[role=status]")!;
      button.disabled = true;
      try {
        if (form.id === "edit-paper") {
          const fields: Record<string, unknown> = Object.fromEntries(data);
          const picks = data.getAll("quip_ids").map(Number);
          if (picks.length > 4) {
            status.textContent = "Pick up to four Tavern stories.";
            button.disabled = false;
            return;
          }
          fields.quip_ids = picks;
          fields.skip_tavern = data.has("skip_tavern");
          for (const name of ["lesson_index", "spotlight_id", "photo_id"])
            fields[name] = fields[name] === "" ? null : Number(fields[name]);
          const saved = await apiFetch<Desk>("/api/weekly/desk", {
            method: "PUT",
            body: JSON.stringify(fields),
            signal,
          });
          if (signal.aborted) return;
          byId("editor").innerHTML = editor(saved);
          const preview = byId("editor").querySelector("details")!;
          preview.open = true;
          byId("editor").querySelector("[role=status]")!.textContent = "Saved for Monday.";
          preview.scrollIntoView();
        } else {
          const results = await apiFetch<Results>("/api/weekly/entries", {
            method: "POST",
            body: JSON.stringify({ week: current, kind: form.dataset.kind, value: data.get("value") ?? "" }),
            signal,
          });
          showResults(root, results);
        }
      } catch (error) {
        status.textContent = message(error);
        button.disabled = false;
      }
    });
    async function load() {
      const [news, me] = await Promise.all([
        apiFetch<Newspaper>(`/api/weekly${week ? `?week=${encodeURIComponent(week)}` : ""}`, { signal }),
        fetchMe().catch(() => null),
      ]);
      if (signal.aborted) return;
      library(news.library);
      const issue = news.issue;
      if (!issue) {
        state.textContent = "The first issue is on its way. Browse the macro library below.";
      } else {
        current = issue.week;
        state.hidden = true;
        byId("edition-number").textContent = `Issue No. ${issue.number}`;
        byId("edition-date").textContent = dateText(current);
        byId("contents").hidden = false;
        byId("contents").innerHTML =
          `<a href="#lesson">Handbook</a>${issue.sections.some((s) => changes[s.title]) ? '<a href="#changes">This week in Azeroth</a>' : ""}<a href="#readers">${news.open_for_entries && issue.prize ? `Win ${esc(issue.prize)}` : issue.hunt ? "Treasure hunt" : "Weekly trivia"}</a>${news.open_for_entries ? '<a href="#tavern">Send a story</a>' : ""}<a href="#library">Macro library</a><a href="/events/">Raid signups</a>`;
        paper.innerHTML =
          report(issue, JSON.parse(root.dataset.plates!)) +
          readers(issue, news.open_for_entries, !!me?.is_guild_member);
        if (paper.querySelector("[data-wowhead]")) void loadWowheadTooltips().then(refreshWowheadLinks);
        if (me?.is_guild_member && news.open_for_entries) {
          try {
            showResults(root, await apiFetch<Results>(`/api/weekly/me?week=${current}`, { signal }));
          } catch (error) {
            state.hidden = false;
            state.textContent = message(error);
          }
        }
      }
      if (signal.aborted) return;
      byId("archive").hidden = !news.archive.length;
      byId("top").querySelector<HTMLAnchorElement>('a[href="#archive"]')!.hidden = !news.archive.length;
      byId("archive").querySelector("ol")!.innerHTML = news.archive
        .map(
          (a) =>
            `<li><time>${dateText(a.week)}</time> <a href="/weekly/?week=${a.week}" ${a.week === current ? 'aria-current="page"' : ""}>${esc(a.headline)}</a></li>`,
        )
        .join("");
      if (me?.is_officer || me?.is_gm) {
        const desk = byId("desk") as HTMLDetailsElement;
        desk.hidden = false;
        desk.addEventListener("toggle", async () => {
          const out = byId("editor");
          if (!desk.open || out.querySelector("form")) return;
          out.textContent = "Preparing next Monday’s edition…";
          try {
            const model = await apiFetch<Desk>("/api/weekly/desk", { signal });
            if (!signal.aborted) out.innerHTML = editor(model);
          } catch (error) {
            out.textContent = message(error);
          }
        });
        if (location.hash === "#desk" || params.has("preview")) desk.open = true;
      }
      if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
    }
    load().catch((error) => {
      state.hidden = false;
      state.innerHTML = `${esc(message(error))} <a href="/weekly/">Open the latest issue</a>`;
    });
  });
}
