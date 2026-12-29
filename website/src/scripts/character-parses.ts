// The Parses tab of a character page: Warcraft Logs percentiles for every boss they have a ranked kill of.
import { apiFetch, escapeHtml, requireElement, type CharacterParses } from "./api";
import { wclBadge } from "./pull-review-helpers";

const numbers = new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 });

/** Returns the loader for the first time the tab opens. */
export function setupCharacterParses(slug: string, signal: AbortSignal): () => void {
  const list = requireElement("char-parses-list");
  const status = requireElement("char-parses-status");
  let asked = false;

  function render({ url, raids }: CharacterParses): void {
    status.textContent = raids.length
      ? "Best and usual percentile against everyone of the same spec on Warcraft Logs. Only kills are ranked."
      : "No ranked kills on Warcraft Logs yet.";
    list.innerHTML =
      raids
        .map(
          (raid) => `<section><h2 class="sub-title">${escapeHtml(raid.name)}</h2>
          <table class="char-parses"><thead><tr><th scope="col">Boss</th><th scope="col">Best</th><th scope="col">Usual</th><th scope="col">Kills</th><th scope="col">Best ${raid.metric === "hps" ? "HPS" : "DPS"}</th></tr></thead>
          <tbody>${raid.bosses
            .map(
              (
                boss,
              ) => `<tr><th scope="row">${escapeHtml(boss.name)}${boss.spec ? `<small>${escapeHtml(boss.spec)}</small>` : ""}</th>
              <td>${wclBadge(boss.best)}</td><td>${wclBadge(boss.median)}</td><td>${boss.kills}</td><td>${numbers.format(boss.amount)}</td></tr>`,
            )
            .join("")}</tbody>
          ${raid.average == null ? "" : `<tfoot><tr><th scope="row">Average of the bests</th><td>${wclBadge(raid.average)}</td><td colspan="3"></td></tr></tfoot>`}</table></section>`,
        )
        .join("") +
      (url
        ? `<p><a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">Open on Warcraft Logs</a></p>`
        : "");
  }

  return () => {
    if (asked) return;
    asked = true;
    status.textContent = "Loading…";
    void apiFetch<CharacterParses>(`/api/characters/${slug}/warcraftlogs`, { signal }).then(render, () => {
      if (signal.aborted) return;
      asked = false; // opening the tab again tries again
      status.textContent = "Couldn't load Warcraft Logs. Open this tab again to retry.";
    });
  };
}
