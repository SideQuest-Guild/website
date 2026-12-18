import { copperToGoldCompact, escapeHtml } from "./api";
import { formatMarketMoney } from "./market";
import { DAY } from "./terminal-data";
import { gameEvents, type GameEvent } from "./terminal-events";

export type Sample = { at: number; value: number | null; volume: number | null };
export type Chart = {
  samples: Sample[];
  asOf: number;
  label: string;
  unit: "price" | "gold" | "number";
  volumeLabel: string;
  daily: boolean;
  average: boolean;
};
const counts = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });
const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 2 });
const time = new Intl.DateTimeFormat("en-US", {
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
  timeZone: "UTC",
});
const date = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
export function timestamp(at: number, daily = false) {
  return `${date.format(at * 1000)}${daily ? "" : `, ${time.format(at * 1000)}`} UTC`;
}

export function chartValue(value: number | null, unit: Chart["unit"], short = false): string {
  if (value === null) return "—";
  if (unit === "price") return short ? formatMarketMoney(Math.round(value)) : copperToGoldCompact(Math.round(value));
  return (short ? compact : counts).format(value) + (unit === "gold" ? "g" : "");
}

// Draw on data or size changes only. Scrubbing moves a single crosshair, including from the keyboard.
export function mountChart(root: HTMLElement, signal: AbortSignal) {
  const readout = root.querySelector<HTMLElement>("[data-readout]")!;
  const plot = root.querySelector<HTMLElement>("[data-plot]")!;
  const legend = root.querySelector<HTMLElement>("[data-events]")!;
  const eventInfo = root.querySelector<HTMLElement>("[data-event-info]")!;
  let events: GameEvent[] = [];
  let selected = -1;
  let showing = "";
  let eventNotes: string[] = [];
  let chart: Chart | null = null;
  let focus = 0;
  let xs: number[] = [],
    ys: number[] = [];
  let cursor: SVGGElement | null = null;
  let averages: (number | null)[] = [];

  function eventTime(at: number) {
    return chart?.daily ? Math.floor(at / DAY) * DAY : at;
  }

  function showEvents(at: number) {
    let notes = "";
    for (let i = 0; i < events.length; i++) {
      const event = events[i]!;
      const matches =
        chart?.daily || event.kind === "holiday"
          ? Math.floor(event.at / DAY) === Math.floor(at / DAY)
          : Math.abs(event.at - at) <= 1800;
      if (matches) notes += eventNotes[i];
    }
    if (notes !== showing) {
      showing = notes;
      eventInfo.hidden = !notes;
      eventInfo.innerHTML = notes;
    }
  }

  function scrub(index: number, event?: GameEvent) {
    const sample = chart?.samples[index];
    if (!chart || !sample || !cursor) return;
    focus = index;
    cursor.setAttribute("transform", `translate(${xs[index]} 0)`);
    cursor.querySelector("circle")!.setAttribute("cy", String(ys[index]));
    const { label, unit, daily, volumeLabel, average } = chart;
    const info = `${timestamp(sample.at, daily)} · ${label} ${chartValue(sample.value, unit)} · ${volumeLabel} ${chartValue(sample.volume, "number")}${average ? ` · MA7 ${chartValue(averages[index] ?? null, unit)}` : ""}`;
    readout.textContent = info;
    plot.setAttribute("aria-valuenow", String(index));
    showEvents(event?.at ?? sample.at);
    plot.setAttribute("aria-valuetext", showing ? `${info} · ${eventInfo.textContent}` : info);
  }

  function draw() {
    const width = plot.clientWidth,
      height = plot.clientHeight;
    if (!chart || width < 100 || height < 100) return;
    const { samples, daily, unit, average } = chart;
    const values = samples.flatMap((p) => (p.value === null ? [] : [p.value]));
    cursor = null;
    if (!values.length) {
      plot.removeAttribute("role");
      plot.removeAttribute("tabindex");
      plot.textContent = "No observations in this range. Try a longer period or another metric.";
      readout.textContent = "";
      return;
    }
    const left = 6,
      right = width - (unit === "price" ? 83 : 67),
      top = 14,
      bottom = height - 24;
    const priceBottom = Math.round(bottom * 0.74),
      bars = bottom - priceBottom - 12;
    const min = Math.min(...values),
      max = Math.max(...values);
    const pad = Math.max((max - min) * 0.08, min === max ? max * 0.03 : 0, 1);
    const low = Math.max(0, min - pad),
      high = max + pad;
    const start = samples[0]!.at,
      end = samples.at(-1)!.at;
    const y = (n: number) => top + ((high - n) / (high - low)) * (priceBottom - top);
    const x = (at: number) =>
      end === start ? (left + right) / 2 : left + ((at - start) / (end - start)) * (right - left);
    xs = samples.map((p) => x(p.at));
    ys = samples.map((p) => (p.value === null ? -30 : y(p.value)));
    const marks = new Map<number, string>();
    for (const [index, event] of events.entries()) {
      const at = Math.max(start, eventTime(event.at));
      // A launch and a reset on one daily bucket share a single marker and readout.
      if (event.kind === "reset" && marks.has(at)) continue;
      const reset = event.kind === "reset";
      const shape = reset ? '<circle r="3" cy="7"/>' : '<path d="M0 2L5 7L0 12L-5 7Z"/>';
      const band = !daily && event.kind === "holiday";
      const until = band ? x(Math.min(end, event.at + DAY)) : x(at);
      const line = band
        ? `<rect y="${top}" width="${until - x(at)}" height="${bottom - top}" opacity=".08"/>`
        : `<path d="M0 ${top}V${bottom}" stroke="currentColor" stroke-dasharray="2 4" opacity=".65"/>`;
      marks.set(
        at,
        `<g class="tm-event${reset ? " tm-reset" : ""}" transform="translate(${x(at)} 0)">${shape}${line}<rect data-mark="${index}" x="-6" width="12" height="14" fill="transparent"/></g>`,
      );
    }
    const peak = Math.max(...samples.map((p) => p.volume ?? 0));
    const barWidth = Math.max(1, Math.min(12, ((right - left) / samples.length) * 0.7));
    const gap = daily ? DAY * 1.5 : 90 * 60;
    let markup = `<defs><linearGradient id="trace-wash" x1="0" x2="0" y1="0" y2="1"><stop stop-color="currentColor" stop-opacity=".24"/><stop offset="1" stop-color="currentColor" stop-opacity=".015"/></linearGradient></defs>`;
    const ticks = height > 240 ? 4 : 3;
    for (let i = 0; i <= ticks; i++) {
      const value = low + ((high - low) * i) / ticks;
      markup += `<path class="tm-grid" d="M${left} ${y(value)}H${right}"/><text x="${right + 9}" y="${y(value) + 4}">${chartValue(value, unit, true)}</text>`;
    }
    const steps = Math.min(
      samples.length - 1,
      Math.max(1, Math.floor((right - left) / 95)),
      end - start > DAY ? Math.floor((end - start) / DAY) : Infinity,
    );
    for (let i = 0; i <= steps; i++) {
      const at = start + ((end - start) * i) / (steps || 1);
      const stamp = at * 1000;
      markup += `<path class="tm-grid" d="M${x(at)} ${top}V${bottom}"/><text text-anchor="${i === 0 ? "start" : i === steps ? "end" : "middle"}" x="${x(at)}" y="${height - 4}">${end - start > DAY ? date.format(stamp) : time.format(stamp)}</text>`;
    }
    for (const mark of marks.values()) markup += mark;
    if (peak) markup += `<text x="${right + 9}" y="${bottom - bars + 9}">${compact.format(peak)}</text>`;
    averages = [];
    let trace = "",
      ma = "",
      count = 0,
      rolling = 0,
      first = 0;
    function finish(last: number) {
      if (count === 1) markup += `<circle cx="${xs[first]}" cy="${ys[first]}" r="2.5" fill="currentColor"/>`;
      else if (count)
        markup += `<path fill="url(#trace-wash)" d="${trace}L${xs[last]} ${priceBottom}H${xs[first]}Z"/><path class="tm-line" d="${trace}"/>`;
      trace = "";
      count = 0;
      rolling = 0;
    }
    samples.forEach((point, i) => {
      const prev = samples[i - 1];
      if (prev && (point.at - prev.at > gap || point.value === null)) finish(i - 1);
      if (point.value !== null) {
        if (!count) first = i;
        trace += `${count ? "L" : "M"}${xs[i]} ${ys[i]}`;
        rolling += point.value;
        count++;
        if (count > 7) rolling -= samples[i - 7]!.value!;
        if (count >= 7 && average) {
          averages[i] = rolling / 7;
          ma += `${count === 7 ? "M" : "L"}${xs[i]} ${y(rolling / 7)}`;
        }
      }
      if (point.volume && peak) {
        const h = Math.max(1, (point.volume / peak) * bars);
        const down = prev?.value != null && point.value !== null && prev.value > point.value;
        markup += `<rect x="${xs[i]! - barWidth / 2}" y="${bottom - h}" width="${barWidth}" height="${h}" fill="var(--${down ? "fall" : "rise"})" opacity=".53"/>`;
      }
    });
    finish(samples.length - 1);
    if (ma) markup += `<path class="tm-average" d="${ma}"/>`;
    plot.innerHTML = `<svg width="${width}" height="${height}" aria-hidden="true">${markup}<g data-cursor><path d="M0 ${top}V${bottom}" stroke="var(--mist)" stroke-dasharray="3 4"/><circle r="4" fill="currentColor" stroke="var(--night)" stroke-width="2"/></g></svg>`;
    cursor = plot.querySelector("[data-cursor]");
    plot.tabIndex = 0;
    plot.setAttribute("role", "slider");
    plot.setAttribute("aria-valuemin", "0");
    plot.setAttribute("aria-valuemax", String(samples.length - 1));
    if (selected >= 0) selectEvent(selected);
    else scrub(focus);
  }
  function selectEvent(index: number, pin = true) {
    const event = events[index];
    if (pin && selected !== index) {
      selected = index;
      for (const button of legend.querySelectorAll("button")) {
        button.setAttribute("aria-pressed", String(Number(button.dataset.event) === index));
      }
      const resets = legend.querySelector("select");
      if (resets) resets.value = event?.kind === "reset" ? String(index) : "";
    }
    if (!event || !chart || !cursor) return;
    const at = eventTime(event.at);
    const samples = chart.samples;
    let closest = samples.findIndex((s) => s.at >= at);
    if (closest < 0) closest = samples.length - 1;
    else if (closest > 0 && event.kind !== "holiday" && at - samples[closest - 1]!.at < samples[closest]!.at - at)
      closest--;
    // Keep the actual observation timestamp in the readout even when the unlock fell in a gap.
    scrub(closest, event);
  }
  legend.addEventListener(
    "click",
    (e) => {
      const button = (e.target as Element).closest("button");
      if (button) selectEvent(Number(button.dataset.event));
    },
    { signal },
  );
  legend.addEventListener(
    "change",
    (e) => {
      if (e.target instanceof HTMLSelectElement) selectEvent(Number(e.target.value));
    },
    { signal },
  );
  function inspectPointer(event: PointerEvent) {
    if (!cursor) return;
    if (event.target instanceof SVGElement && event.target.dataset.mark !== undefined) {
      selectEvent(Number(event.target.dataset.mark), event.type === "pointerdown");
      return;
    }
    const pos = event.clientX - plot.getBoundingClientRect().left;
    const next = xs.findIndex((x) => x >= pos);
    scrub(next < 0 ? xs.length - 1 : next > 0 && pos - xs[next - 1]! < xs[next]! - pos ? next - 1 : next);
  }
  plot.addEventListener("pointermove", inspectPointer, { signal });
  plot.addEventListener("pointerdown", inspectPointer, { signal });
  plot.addEventListener(
    "pointerleave",
    (e) => {
      if (e.pointerType !== "mouse") return;
      if (selected >= 0) selectEvent(selected);
      else scrub(xs.length - 1);
    },
    { signal },
  );
  plot.addEventListener(
    "keydown",
    (e) => {
      const keys: Record<string, number> = { ArrowLeft: focus - 1, ArrowRight: focus + 1, Home: 0, End: xs.length - 1 };
      if (keys[e.key] !== undefined) {
        e.preventDefault();
        selectEvent(-1);
        scrub(keys[e.key]!);
      }
    },
    { signal },
  );
  const observer = new ResizeObserver(draw);
  observer.observe(plot);
  signal.addEventListener("abort", () => observer.disconnect());
  return (data: Chart) => {
    chart = data;
    focus = data.samples.length - 1;
    selected = -1;
    showing = "";
    eventInfo.hidden = true;
    eventInfo.replaceChildren();
    events = data.samples.some((p) => p.value !== null)
      ? gameEvents(data.samples[0]!.at, data.samples[focus]!.at, data.daily, data.asOf)
      : [];
    legend.hidden = !events.length;
    eventNotes = events.map((e) => {
      const when = e.kind === "holiday" ? date.format(e.at * 1000) : timestamp(e.at);
      return `<div><a href="${e.source}" target="_blank" rel="noopener noreferrer">${when} · ${escapeHtml(e.title)}</a> — ${escapeHtml(e.detail)}</div>`;
    });
    const multipleResets = events.filter((e) => e.kind === "reset").length > 1;
    let buttons = "";
    let options = "";
    events.forEach((event, index) => {
      const day = date.format(event.at * 1000);
      const reset = event.kind === "reset";
      if (reset && multipleResets) options += `<option value="${index}">${day} · US raid reset</option>`;
      else
        buttons += `<button data-event="${index}" class="${reset ? "tm-reset" : ""}" aria-pressed="false">${day} · ${escapeHtml(event.title)}</button>`;
    });
    if (options)
      buttons += `<select aria-label="US raid resets"><option value="" disabled selected>US raid resets</option>${options}</select>`;
    legend.innerHTML = buttons;
    draw();
  };
}
