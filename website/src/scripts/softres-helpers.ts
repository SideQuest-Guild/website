// Sharing a reserve sheet: the leader's helper code and list of helpers, and the box where a helper enters the code.
// An invite link carries the code after `#help=`, which browsers never send to a server.
import { apiFetch, ApiError, escapeHtml, requireElement as el, statusMessage } from "./api";
import type { SoftresIdentity, SoftresSheet } from "./softres";

type Options = {
  signal: AbortSignal;
  code: string;
  sheet: () => SoftresSheet | null;
  identity: () => SoftresIdentity | null;
  /** Shows a sheet the server returned. Running it may just have started or stopped being allowed. */
  update: (sheet: SoftresSheet) => void;
};

/** "ABCD-2345": easier to read out than eight letters in a row. The site ignores the dash and case. */
const spoken = (code: string) => `${code.slice(0, 4)}-${code.slice(4)}`;

function say(target: HTMLElement, text: string, tone = "") {
  target.dataset.tone = tone;
  target.textContent = text;
}

export function sheetHelpers({ signal, code, sheet, identity, update }: Options) {
  const panel = el("helpers-panel");
  const status = el("helpers-status");
  const join = el("helper-join");
  const input = el<HTMLInputElement>("helper-code-input");
  const joinStatus = el("helper-join-status");
  // Discord sign-in returns to the address without its `#`, so keep an invite for this tab.
  const inviteKey = `sq-softres-help-${code}`;
  const invited = /^#help=([\w-]+)$/.exec(location.hash)?.[1];
  if (invited) {
    sessionStorage.setItem(inviteKey, invited);
    history.replaceState(history.state, "", location.pathname + location.search);
  }

  async function send(path: string, init: RequestInit, target: HTMLElement, done: string) {
    say(target, "Saving…", "loading");
    try {
      update(await apiFetch<SoftresSheet>(`/api/softres/${code}/${path}`, { ...init, signal }));
      say(target, done);
      return true;
    } catch (err) {
      say(target, err instanceof ApiError && err.status === 403 ? err.detail : statusMessage(err), "error");
      return false;
    }
  }

  function render() {
    const current = sheet();
    if (!current) return;
    const invite = sessionStorage.getItem(inviteKey);
    for (const button of document.querySelectorAll<HTMLElement>("[data-helper-join]")) {
      button.hidden = current.can_manage;
    }
    if (current.can_manage) {
      join.hidden = true;
      sessionStorage.removeItem(inviteKey);
    } else {
      if (invite) {
        join.hidden = false;
        input.value ||= invite;
      }
      const signedIn = Boolean(identity()?.discord);
      el("helper-join-form").hidden = !signedIn;
      const signIn = el<HTMLAnchorElement>("helper-sign-in");
      signIn.hidden = signedIn;
      signIn.href = `/auth/discord/login?next=${encodeURIComponent(location.pathname + location.search)}`;
      return;
    }
    const owner = Boolean(current.is_owner);
    const helpers = current.helpers ?? [];
    el("helper-intro").textContent = owner
      ? "Share the code or link with anyone who should run this raid with you, in the guild or not. They sign in with Discord and can do everything except delete the sheet or manage helpers. History shows who did what."
      : `You're helping ${current.leader_name} run this sheet. History shows your changes under your name.`;
    el("helper-code-row").hidden = !owner || !current.helper_code;
    el("helper-code").textContent = current.helper_code ? spoken(current.helper_code) : "";
    const make = el("helper-make");
    make.hidden = !owner;
    make.textContent = current.helper_code ? "New code" : "Make a helper code";
    el("helper-off").hidden = !owner || !current.helper_code;
    el("helper-list").innerHTML = helpers.length
      ? helpers
          .map(({ id, name, is_me: me }) => {
            const action = me ? "Stop helping" : owner ? "Remove" : "";
            return `<li><span>${escapeHtml(name)}${me ? " (you)" : ""}</span>${action ? `<button type="button" class="btn-quiet btn-small" data-helper="${id}" data-name="${escapeHtml(name)}" ${me ? "data-me" : ""} aria-label="${action === "Remove" ? `Remove ${escapeHtml(name)}` : action}">${action}</button>` : ""}</li>`;
          })
          .join("")
      : '<li class="aside">Nobody is helping yet.</li>';
  }

  panel.addEventListener(
    "click",
    (event) => {
      const button = (event.target as Element).closest("button");
      const current = sheet();
      if (!button || !current) return;
      const { helper, name, me } = button.dataset;
      if (helper) {
        const question =
          me === undefined
            ? `Remove ${name}? They can't use the old code again, so share the new one with anyone else you invited.`
            : "Stop helping with this sheet? You'll need the code to come back.";
        if (confirm(question)) {
          const done = me === undefined ? `Removed ${name}. The code changed.` : "You stopped helping.";
          void send(`helpers/${helper}`, { method: "DELETE" }, status, done);
        }
      } else if (button.id === "helper-make") {
        void send("helper-code", { method: "POST" }, status, "New code ready. The old one no longer works.");
      } else if (button.id === "helper-off") {
        void send("helper-code", { method: "DELETE" }, status, "Code turned off. Current helpers stay.");
      } else if (current.helper_code && (button.id === "helper-copy" || button.id === "helper-copy-link")) {
        const link = button.id === "helper-copy-link";
        const url = `${location.origin}/softres/sheet/?id=${code}#help=${current.helper_code}`;
        void navigator.clipboard
          .writeText(link ? url : spoken(current.helper_code))
          .then(() => say(status, link ? "Copied the invite link." : "Copied the code."));
      }
    },
    { signal },
  );

  for (const button of document.querySelectorAll("[data-helper-join]")) {
    button.addEventListener(
      "click",
      () => {
        join.hidden = !join.hidden;
        if (!join.hidden) (el("helper-join-form").hidden ? el("helper-sign-in") : input).focus();
      },
      { signal },
    );
  }

  el("helper-join-form").addEventListener(
    "submit",
    (event) => {
      event.preventDefault();
      const body = JSON.stringify({ helper_code: input.value.trim() });
      void send("helpers", { method: "POST", body }, joinStatus, "").then((joined) => {
        if (!joined) return;
        input.value = "";
        say(status, "You're in. The leader tools are yours to use.");
        const tool = document.querySelector<HTMLElement>('[aria-controls="helpers-panel"]');
        if (tool?.getAttribute("aria-expanded") === "false") tool.click();
        tool?.focus({ preventScroll: true });
        tool?.scrollIntoView({ block: "center" });
      });
    },
    { signal },
  );

  return { render };
}
