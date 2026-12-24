import { navigate } from "astro:transitions/client";

/** Keep the existing #stop-N URLs used by the map, pull reviews and reserve sheets. Without JS every stop is readable. */
export function setupGuideSwitcher(nav: HTMLElement, signal: AbortSignal, stopMedia: () => void): void {
  const picker = nav.querySelector("select")!;
  const previous = nav.querySelector<HTMLButtonElement>("[data-previous]")!;
  const next = nav.querySelector<HTMLButtonElement>("[data-next]")!;
  const destinations = Array.from(picker.options).filter((option) => !option.hasAttribute("data-section"));
  const chambers = nav.parentElement!.querySelectorAll<HTMLElement>(":scope > .chamber");
  const pages = new Map<HTMLElement, string>();
  let page = "briefing";
  for (const chamber of chambers) {
    // Sections belong to the preceding page: routes to the overview, Onyxia's phases to her fight.
    if (destinations.some((option) => option.value === chamber.id)) page = chamber.id;
    pages.set(chamber, page);
  }

  function neighbor(button: HTMLButtonElement, delta: number, direction: string): void {
    const option = destinations[currentIndex + delta];
    button.disabled = !option;
    const name = option?.text.replace(/^\d+\. /, "") ?? "";
    button.querySelector("span")!.textContent = name;
    button.setAttribute("aria-label", `${direction}: ${name}`);
  }

  let currentIndex = -1;
  function show(id: string): void {
    const target = document.getElementById(id);
    const chamber = target?.closest<HTMLElement>(".chamber");
    const selected = (chamber && pages.get(chamber)) ?? "briefing";
    picker.value = chamber?.id ?? selected;
    // Deep links to a run step or a floor must reveal the owning tab even on same-page navigation.
    const tabPanel = target?.closest<HTMLElement>("[data-run-panel], [data-floor-panel]");
    if (tabPanel?.hidden) document.getElementById(tabPanel.getAttribute("aria-labelledby")!)!.click();
    if (destinations[currentIndex]?.value === selected) return;
    currentIndex = destinations.findIndex((option) => option.value === selected);
    stopMedia();
    // Back/Forward can leave an encounter while its arena still owns the top layer.
    nav.parentElement!.querySelector<HTMLDialogElement>(".positions dialog[open]")?.close();
    for (const [panel, owner] of pages) panel.hidden = selected !== owner;
    neighbor(previous, -1, "Previous");
    neighbor(next, 1, "Next");
  }
  function choose(id: string): void {
    show(id);
    void navigate(`#${id}`);
  }
  picker.addEventListener("change", () => choose(picker.value), { signal });
  previous.addEventListener("click", () => choose(destinations[currentIndex - 1]!.value), { signal });
  next.addEventListener("click", () => choose(destinations[currentIndex + 1]!.value), { signal });

  // Reveal a destination before the router scrolls to it. Astro uses pushState for in-page links, which
  // doesn't fire hashchange. History traversal and pasted fragments also need to restore the selected page.
  document.addEventListener(
    "click",
    (event) => {
      if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const link = event.target instanceof Element && event.target.closest('a[href^="#"]');
      if (!link || link.hasAttribute("data-show-floor")) return;
      const id = link.getAttribute("href")!.slice(1);
      const chamber = document.getElementById(id)?.closest<HTMLElement>(".chamber");
      if (chamber && pages.has(chamber)) show(id);
    },
    { capture: true, signal },
  );
  const restore = () => show(location.hash.slice(1));
  window.addEventListener("popstate", restore, { capture: true, signal });
  window.addEventListener("hashchange", restore, { signal });
  restore();
  nav.hidden = false;
}
