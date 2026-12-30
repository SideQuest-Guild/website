// A character page tab with members-only data. The public sheet must never contain member-only report ids, so it
// loads on first use.
import { apiFetch, ApiError, requireElement } from "./api";

export type MemberTab<T> = {
  /** The tab's key: `char-<key>-status` and `char-<key>-retry` are on the page, and `#<key>` opens it. */
  key: string;
  url: string;
  /** What visitors, other Discord users and an unlucky member are told. */
  visitors: string;
  outsiders: string;
  failed: string;
  render: (data: T) => void;
  signal: AbortSignal;
};

/** Returns the loader for when the tab opens; it loads once, and again only after a failure. */
export function memberTab<T>({ key, url, visitors, outsiders, failed, render, signal }: MemberTab<T>): () => void {
  const status = requireElement(`char-${key}-status`);
  const retry = requireElement(`char-${key}-retry`);
  let started = false;

  async function load(): Promise<void> {
    if (started) return;
    started = true;
    retry.hidden = true;
    status.textContent = "Loading…";
    try {
      const data = await apiFetch<T>(url, { signal });
      if (!signal.aborted) render(data);
    } catch (error) {
      if (signal.aborted) return;
      if (error instanceof ApiError && error.status === 401) {
        const next = encodeURIComponent(`${location.pathname}${location.search}#${key}`);
        status.innerHTML = `${visitors} <a href="/auth/discord/login?next=${next}">Sign in with Discord</a>`;
      } else if (error instanceof ApiError && error.status === 403) {
        status.textContent = outsiders;
      } else {
        started = false;
        status.textContent = failed;
        retry.hidden = false;
      }
    }
  }

  retry.addEventListener("click", () => void load());
  return () => void load();
}
