import { escapeHtml, requireElement, type PvpMatchSummary } from "./api";
import { setupTablist } from "./tablist";

/** A wide sheet shows both panes at once; phones switch between them. */
export function setupPvpPanels(signal: AbortSignal): void {
  const tabs = requireElement("pvp-tabs");
  const narrow = matchMedia("(max-width: 760px)");
  const panels = Array.from(tabs.querySelectorAll("button"), (tab) => ({
    tab,
    panel: requireElement(tab.getAttribute("aria-controls")!),
  }));
  const tablist = setupTablist(tabs, (active) => {
    for (const { tab, panel } of panels) panel.hidden = narrow.matches && tab !== active;
  });
  function resize(): void {
    tabs.hidden = !narrow.matches;
    for (const { panel } of panels) {
      if (narrow.matches) panel.setAttribute("role", "tabpanel");
      else panel.removeAttribute("role");
    }
    tablist.select(tabs.querySelector<HTMLButtonElement>('[aria-selected="true"]') ?? panels[0]!.tab);
  }
  narrow.addEventListener("change", resize, { signal });
  resize();
}

export function formatDuration(seconds: number): string {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

export function resultLabel(match: PvpMatchSummary): string {
  if (match.won === null) return match.winner === "draw" ? "Draw" : "Unknown";
  return match.won ? "Won" : "Lost";
}

export function playerName(name: string, wowClass: string | null, slug: string | null): string {
  const label = `<span class="${wowClass ? `cls-${escapeHtml(wowClass)}` : ""}">${escapeHtml(name)}</span>`;
  return slug ? `<a href="/characters/detail/?slug=${encodeURIComponent(slug)}">${label}</a>` : label;
}
