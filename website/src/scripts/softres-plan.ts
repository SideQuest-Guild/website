// The leader's boss order list on a reserve sheet: drag a row, or use its buttons. Rows are kept and moved, never
// rebuilt, so nothing flickers, loses its place or scrolls.
import { escapeHtml } from "./api";

export type PlanRow = { name: string; skipped: boolean; down: boolean };

const icon = (paths: string) =>
  `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths}</svg>`;

/** Beside a boss that is dead. Say so in words nearby for screen readers. */
export const SKULL = `<span class="boss-skull">${icon(
  '<path d="M15 22a1 1 0 0 0 1-1v-1a2 2 0 0 0 1.6-3.2 8 8 0 1 0-11.2 0A2 2 0 0 0 8 20v1a1 1 0 0 0 1 1z"/><circle cx="15" cy="12" r="1"/><circle cx="9" cy="12" r="1"/><path d="m12.5 17-.5-1-.5 1z"/>',
)}</span>`;

const MOVES = [
  ["top", "to top", '<path d="M5 4h14M12 20V9M7 13l5-5 5 5"/>'],
  ["up", "up", '<path d="M12 19V6M6 11l6-6 6 6"/>'],
  ["down", "down", '<path d="M12 5v13M6 13l6 6 6-6"/>'],
  ["bottom", "to bottom", '<path d="M5 20h14M12 4v11M7 11l5 5 5-5"/>'],
] as const;

function build(name: string): HTMLLIElement {
  const row = document.createElement("li");
  const label = escapeHtml(name);
  row.dataset.name = name;
  row.innerHTML = `
    <span class="run-grip" title="Drag to reorder">${icon('<path d="M9 5h.01M15 5h.01M9 12h.01M15 12h.01M9 19h.01M15 19h.01"/>')}</span>
    <span class="run-name">${label}</span>${SKULL}
    <div class="run-moves">${MOVES.map(([move, words, paths]) => `<button type="button" data-plan="${move}" aria-label="Move ${label} ${words}" title="Move ${words}">${icon(paths)}</button>`).join("")}</div>
    <button type="button" data-plan="skip"></button>`;
  return row;
}

type Options = {
  list: HTMLElement;
  signal: AbortSignal;
  reorder: (names: string[]) => void;
  skip: (name: string) => void;
};

export function bossOrder({ list, signal, reorder, skip }: Options) {
  const rows = new Map<string, HTMLLIElement>();
  let shown: PlanRow[] = [];
  let stopDrag: (() => void) | null = null;

  const names = () => Array.from(list.children, (row) => (row as HTMLElement).dataset.name!);

  function render(next: PlanRow[]) {
    // A save finishing mid-drag must not pull the row out of the player's hand.
    if (stopDrag) return;
    shown = next;
    const focused = list.contains(document.activeElement) ? (document.activeElement as HTMLElement) : null;
    const before = new Map(Array.from(rows, ([name, row]) => [name, row.getBoundingClientRect().top]));
    let moved = false;
    next.forEach(({ name, skipped, down }, i) => {
      let row = rows.get(name);
      if (!row) rows.set(name, (row = build(name)));
      if (list.children[i] !== row) {
        moved = true;
        list.insertBefore(row, list.children[i] ?? null);
      }
      row.classList.toggle("skipped", skipped);
      row.classList.toggle("down", down);
      const button = (move: string) => row.querySelector<HTMLButtonElement>(`[data-plan="${move}"]`)!;
      button("top").disabled = button("up").disabled = i === 0;
      button("bottom").disabled = button("down").disabled = i === next.length - 1;
      const toggle = button("skip");
      toggle.textContent = skipped ? "Include" : "Not this run";
      toggle.setAttribute("aria-label", skipped ? `Include ${name}` : `${name}: Not this run`);
    });
    while (list.children.length > next.length) list.lastElementChild!.remove();
    if (!moved) return;
    if (focused?.isConnected) {
      const row = focused.closest("li")!;
      const target = (focused as HTMLButtonElement).disabled
        ? row.querySelector<HTMLElement>(".run-moves button:enabled")
        : focused;
      target?.focus({ preventScroll: true });
    }
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    for (const [name, row] of rows) {
      const from = before.get(name);
      const shift = from === undefined ? 0 : from - row.getBoundingClientRect().top;
      if (shift) row.animate([{ transform: `translateY(${shift}px)` }, { transform: "none" }], 160);
    }
  }

  list.addEventListener(
    "click",
    (event) => {
      const button = (event.target as Element).closest<HTMLButtonElement>("button[data-plan]");
      const name = button?.closest("li")?.dataset.name;
      if (!button || !name) return;
      const move = button.dataset.plan!;
      if (move === "skip") return skip(name);
      const order = names();
      const from = order.indexOf(name);
      const to = { top: 0, up: from - 1, down: from + 1, bottom: order.length - 1 }[move];
      if (to === undefined || to < 0 || to >= order.length) return;
      order.splice(to, 0, ...order.splice(from, 1));
      reorder(order);
    },
    { signal },
  );

  // A mouse can drag the whole row. A finger must use the grip, or it couldn't scroll the page.
  list.addEventListener(
    "pointerdown",
    (event) => {
      const target = event.target as Element;
      const row = target.closest("li");
      const grip = target.closest(".run-grip");
      if (!row || stopDrag || event.button !== 0) return;
      if (!grip && (event.pointerType !== "mouse" || target.closest("button"))) return;
      event.preventDefault();
      const drag = new AbortController();
      const start = names();
      const held = event.clientY - row.getBoundingClientRect().top;
      list.setPointerCapture(event.pointerId);

      function follow(y: number) {
        const next = Array.from(list.children).find((other) => {
          if (other === row) return false;
          const { top, height } = other.getBoundingClientRect();
          return y < top + height / 2;
        });
        if (row!.nextElementSibling !== (next ?? null)) list.insertBefore(row!, next ?? null);
        row!.style.transform = "";
        row!.style.transform = `translateY(${y - held - row!.getBoundingClientRect().top}px)`;
      }

      function stop(keep: boolean) {
        drag.abort();
        stopDrag = null;
        row!.style.transform = "";
        row!.classList.remove("dragging");
        const order = names();
        if (keep && order.some((name, i) => name !== start[i])) reorder(order);
        else render(shown);
      }
      stopDrag = () => stop(false);

      const options = { signal: drag.signal };
      list.addEventListener(
        "pointermove",
        ({ clientY }) => {
          if (!row.classList.contains("dragging") && Math.abs(clientY - event.clientY) < 4) return;
          row.classList.add("dragging");
          const edge = 70;
          if (clientY < edge) scrollBy(0, -12);
          else if (clientY > innerHeight - edge) scrollBy(0, 12);
          follow(clientY);
        },
        options,
      );
      list.addEventListener("pointerup", () => stop(true), options);
      list.addEventListener("pointercancel", () => stop(false), options);
      document.addEventListener("keydown", (key) => key.key === "Escape" && stop(false), options);
    },
    { signal },
  );
  signal.addEventListener("abort", () => stopDrag?.(), { once: true });

  return { render };
}
