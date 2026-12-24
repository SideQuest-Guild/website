import { onPage } from "./page";

function normalize(value: string): string {
  return value
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "");
}

// Index the rendered links once: Enter prefers a matching encounter over the whole guide.
export function setupGuideSearch(root: string): void {
  onPage(root, (signal) => {
    const section = document.querySelector<HTMLElement>(root)!;
    const input = section.querySelector<HTMLInputElement>("[data-guide-query]")!;
    const resetButton = section.querySelector<HTMLButtonElement>("[data-guide-reset]")!;
    const status = section.querySelector<HTMLElement>("[data-guide-status]")!;
    const groups = document.querySelectorAll<HTMLElement>("[data-guide-group]");
    const rows = Array.from(document.querySelectorAll<HTMLElement>("[data-guide-row]"), (row) => ({
      row,
      name: normalize(row.dataset.guideName!),
      details: row.querySelector("details"),
      bosses: Array.from(row.querySelectorAll<HTMLAnchorElement>("[data-boss-name]"), (link) => ({
        link,
        name: normalize(link.dataset.bossName!),
      })),
    }));

    function apply(): void {
      const query = normalize(input.value.trim());
      let visible = 0;
      for (const { row, name, bosses, details } of rows) {
        let matched = false;
        for (const boss of bosses) {
          const hit = query !== "" && boss.name.includes(query);
          boss.link.classList.toggle("is-match", hit);
          matched ||= hit;
        }
        if (details) details.open = matched;
        row.hidden = !matched && !name.includes(query);
        if (!row.hidden) visible++;
      }
      for (const group of groups) group.hidden = !group.querySelector("[data-guide-row]:not([hidden])");
      resetButton.hidden = !query;
      status.textContent = !query
        ? ""
        : visible
          ? `Showing ${visible} of ${rows.length} guides`
          : "No matching guides or bosses.";
    }

    input.addEventListener("input", apply, { signal });
    input.addEventListener(
      "keydown",
      (event) => {
        if (event.key !== "Enter" || !input.value.trim() || event.isComposing) return;
        const link =
          document.querySelector<HTMLAnchorElement>("[data-boss-name].is-match") ??
          document.querySelector<HTMLAnchorElement>("[data-guide-row]:not([hidden]) a.quest");
        if (link) {
          event.preventDefault();
          link.click();
        }
      },
      { signal },
    );
    resetButton.addEventListener(
      "click",
      () => {
        input.value = "";
        apply();
        input.focus();
      },
      { signal },
    );
    document.addEventListener(
      "keydown",
      (event) => {
        if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey || event.isComposing) return;
        if (
          event.key === "/" &&
          !(event.target instanceof Element && event.target.closest("input, select, textarea, [contenteditable]"))
        ) {
          event.preventDefault();
          input.focus();
          input.select();
        } else if (event.key === "Escape" && document.activeElement === input && input.value !== "") {
          input.value = "";
          apply();
        }
      },
      { signal },
    );
    section.hidden = false;
    apply();
  });
}
