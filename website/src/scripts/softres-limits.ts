// The leader's reserve limits on a sheet: one item's own rules, and extra reserves for a player, class or role.
import { escapeHtml, requireElement as el, statusMessage } from "./api";
import {
  bonusName,
  itemFate,
  itemLimitRow,
  type SoftresBonusReserve,
  type SoftresItem,
  type SoftresLimitItem,
  type SoftresLimits,
  type SoftresSettingsBody,
  type SoftresSheet,
} from "./softres";

type Options = {
  signal: AbortSignal;
  sheet: () => SoftresSheet | null;
  /** Saves these limits over the sheet's own, and shows the sheet the server returns. */
  save: (edit: (limits: SoftresLimits) => Partial<SoftresLimits>, rest?: () => SoftresSettingsBody) => Promise<void>;
};

function say(target: HTMLElement, text: string, tone = "") {
  target.dataset.tone = tone;
  target.textContent = text;
}

const same = (a: SoftresBonusReserve, b: SoftresBonusReserve) =>
  a.who === b.who && a.name.toLowerCase() === b.name.toLowerCase();

export function sheetLimits({ signal, sheet, save }: Options) {
  const dialog = el<HTMLDialogElement>("item-rules");
  const form = el<HTMLFormElement>("item-rules-form");
  const fate = el<HTMLSelectElement>("item-fate");
  const cap = el<HTMLInputElement>("item-cap");
  const note = el<HTMLInputElement>("item-note");
  const classes = Array.from(el("item-classes").querySelectorAll("input"));
  const itemStatus = el("item-rules-status");
  let editing: SoftresItem | null = null;

  /** Opens the rules of one item. */
  function open(item: SoftresItem) {
    const current = sheet();
    if (!current) return;
    editing = item;
    const row = itemLimitRow(current.limits, item.id);
    el("item-rules-name").textContent = item.name;
    fate.value = current.hard_reserves.includes(item.id) ? (itemFate(current, item) ?? "") : row?.open ? "open" : "";
    cap.value = row?.cap ? String(row.cap) : "";
    cap.placeholder = current.limits?.cap ? `${current.limits.cap}, like the rest` : "Any number";
    note.value = row?.note ?? "";
    for (const box of classes) box.checked = Boolean(row?.classes?.includes(box.value));
    say(itemStatus, "");
    dialog.showModal();
  }

  form.addEventListener(
    "submit",
    async (event) => {
      event.preventDefault();
      if (!editing) return;
      const { id } = editing;
      const row: SoftresLimitItem = { id };
      if (cap.value) row.cap = Number(cap.value);
      if (note.value.trim()) row.note = note.value.trim();
      if (fate.value === "de") row.de = true;
      if (fate.value === "open") row.open = true;
      const only = classes.filter((box) => box.checked).map((box) => box.value);
      if (only.length) row.classes = only;
      const hard = fate.value === "hr" || fate.value === "de";
      say(itemStatus, "Saving…", "loading");
      try {
        await save(
          ({ items }) => ({ items: [...(items ?? []).filter((other) => other.id !== id), row] }),
          () => {
            const others = (sheet()?.hard_reserves ?? []).filter((other) => other !== id);
            return { hard_reserves: hard ? [...others, id] : others };
          },
        );
        dialog.close();
      } catch (err) {
        if (!signal.aborted) say(itemStatus, statusMessage(err), "error");
      }
    },
    { signal },
  );
  el("item-rules-cancel").addEventListener("click", () => dialog.close(), { signal });

  const who = el<HTMLSelectElement>("bonus-who");
  const player = el<HTMLInputElement>("bonus-player");
  const count = el<HTMLInputElement>("bonus-count");
  const list = el("bonus-list");
  const bonusStatus = el("bonus-status");

  async function saveBonus(edit: (bonus: SoftresBonusReserve[]) => SoftresBonusReserve[], done: string) {
    say(bonusStatus, "Saving…", "loading");
    try {
      await save(({ bonus }) => ({ bonus: edit(bonus ?? []) }));
      say(bonusStatus, done);
      return true;
    } catch (err) {
      if (!signal.aborted) say(bonusStatus, statusMessage(err), "error");
      return false;
    }
  }

  who.addEventListener("change", () => (el("bonus-player-field").hidden = who.value !== "player"), { signal });
  el<HTMLFormElement>("bonus-form").addEventListener(
    "submit",
    async (event) => {
      event.preventDefault();
      const typed = player.value;
      const [kind, name = typed.trim().replace(/\s+/g, " ")] = who.value.split(":");
      if (!name) return say(bonusStatus, "Type the player's name.", "error");
      const row = { who: kind, name, n: Number(count.value) || 1 } as SoftresBonusReserve;
      const saved = await saveBonus(
        (bonus) => [...bonus.filter((other) => !same(other, row)), row],
        `${bonusName(row)}: +${row.n}.`,
      );
      if (saved && player.value === typed) player.value = "";
    },
    { signal },
  );
  list.addEventListener(
    "click",
    (event) => {
      const index = (event.target as Element).closest<HTMLElement>("[data-bonus]")?.dataset.bonus;
      const row = index === undefined ? undefined : sheet()?.limits?.bonus?.[Number(index)];
      if (row) void saveBonus((bonus) => bonus.filter((other) => !same(other, row)), "Removed.");
    },
    { signal },
  );

  function render() {
    const bonus = sheet()?.limits?.bonus ?? [];
    list.innerHTML = bonus
      .map((row, i) => {
        const name = escapeHtml(bonusName(row));
        return `<li><span><strong>${name}</strong> +${row.n}</span><button type="button" class="btn-quiet" data-bonus="${i}" aria-label="Remove the extra reserves for ${name}">Remove</button></li>`;
      })
      .join("");
  }

  return { open, render };
}
