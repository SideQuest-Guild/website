import { copperToGoldCompact } from "./api";
import { formatMarketMoney } from "./market";
import { DAY } from "./terminal-data";

export type Sample = { at: number; value: number | null; volume: number | null };
export type Chart = {
  samples: Sample[];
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
  let chart: Chart | null = null;
  let focus = 0;
  let xs: number[] = [],
    ys: number[] = [];
  let cursor: SVGGElement | null = null;
  let averages: (number | null)[] = [];

  function scrub(index: number) {
    const sample = chart?.samples[index];
    if (!chart || !sample || !cursor) return;
    focus = index;
    cursor.setAttribute("transform", `translate(${xs[index]} 0)`);
    cursor.querySelector("circle")!.setAttribute("cy", String(ys[index]));
    const { label, unit, daily, volumeLabel, average } = chart;
    const info = `${timestamp(sample.at, daily)} · ${label} ${chartValue(sample.value, unit)} · ${volumeLabel} ${chartValue(sample.volume, "number")}${average ? ` · MA7 ${chartValue(averages[index] ?? null, unit)}` : ""}`;
    readout.textContent = info;
    plot.setAttribute("aria-valuenow", String(index));
    plot.setAttribute("aria-valuetext", info);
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
    scrub(focus);
  }
  function inspectPointer(event: PointerEvent) {
    if (!cursor) return;
    const pos = event.clientX - plot.getBoundingClientRect().left;
    const next = xs.findIndex((x) => x >= pos);
    scrub(next < 0 ? xs.length - 1 : next > 0 && pos - xs[next - 1]! < xs[next]! - pos ? next - 1 : next);
  }
  plot.addEventListener("pointermove", inspectPointer, { signal });
  plot.addEventListener("pointerdown", inspectPointer, { signal });
  plot.addEventListener(
    "pointerleave",
    (e) => {
      if (e.pointerType === "mouse") scrub(xs.length - 1);
    },
    { signal },
  );
  plot.addEventListener(
    "keydown",
    (e) => {
      const keys: Record<string, number> = { ArrowLeft: focus - 1, ArrowRight: focus + 1, Home: 0, End: xs.length - 1 };
      if (keys[e.key] !== undefined) {
        e.preventDefault();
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
    draw();
  };
}
