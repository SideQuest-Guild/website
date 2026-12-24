// The report's graph: damage, healing and damage taken per second across the chosen fights, end to end.
import { escapeHtml, requireElement } from "./api";
import { graphOf, type Graph, type GraphPoint } from "./pull-report-totals";
import { formatDuration } from "./pull-review-helpers";

type Fights = Parameters<typeof graphOf>[0];
type Series = "damage" | "healing" | "taken";

const HEIGHT = 250;
const PAD = { top: 10, right: 12, bottom: 24, left: 46 };
const SERIES: Series[] = ["taken", "healing", "damage"]; // damage is drawn last, on top
const short = new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 });
const whole = new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 });

/** A round step that puts about `count` lines under `max`. */
function niceStep(max: number, count: number): number {
  const rough = max / count;
  const power = 10 ** Math.floor(Math.log10(rough));
  return power * ([1, 2, 2.5, 5, 10].find((n) => n * power >= rough) ?? 10);
}

/** Minutes between time labels, so they never touch. */
function timeStep(ms: number, width: number): number {
  const room = Math.max(1, Math.floor(width / 64));
  return [15, 30, 60, 120, 300, 600, 1200, 1800, 3600].find((s) => ms / (s * 1000) <= room)! * 1000 || 7_200_000;
}

export function setupGraph(signal: AbortSignal): (fights: Fights) => void {
  const panel = requireElement("report-graph");
  const plot = requireElement("report-plot");
  const readout = requireElement("report-readout");
  let chosen: Fights = [];
  let graph: Graph | null = null;
  let span = 1; // pixels the time axis covers

  function draw(): void {
    const width = plot.clientWidth;
    const inner = width - PAD.left - PAD.right;
    if (inner <= 0) return;
    graph = graphOf(chosen, inner / 2.5);
    if (!graph) return;
    const { fights, ms } = graph;
    const points = fights.flatMap((fight) => fight.points);
    const max = Math.max(1, ...points.flatMap((p) => [p.damage, p.healing ?? 0, p.taken ?? 0]));
    const step = niceStep(max, 4);
    const top = Math.ceil(max / step) * step;
    span = inner;
    const x = (t: number) => PAD.left + (t / ms) * inner;
    const y = (value: number) => HEIGHT - PAD.bottom - (value / top) * (HEIGHT - PAD.top - PAD.bottom);
    const line = (series: Series) =>
      fights
        .map((fight) =>
          fight.points
            .filter((p) => p[series] != null)
            .map((p, i) => `${i ? "L" : "M"}${x(p.t).toFixed(1)} ${y(p[series]!).toFixed(1)}`)
            .join(""),
        )
        .join("");
    const levels = Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step);
    const every = timeStep(ms, inner);
    const times = Array.from({ length: Math.floor(ms / every) + 1 }, (_, i) => i * every);
    plot.innerHTML = `<svg width="${width}" height="${HEIGHT}" viewBox="0 0 ${width} ${HEIGHT}" aria-hidden="true">
      ${levels.map((v) => `<path class="graph-grid" d="M${PAD.left} ${y(v)}H${width - PAD.right}"/><text x="${PAD.left - 8}" y="${y(v) + 4}" text-anchor="end">${short.format(v)}</text>`).join("")}
      ${times.map((t) => `<text x="${x(t)}" y="${HEIGHT - 5}" text-anchor="${t ? "middle" : "start"}">${formatDuration(t)}</text>`).join("")}
      ${fights
        .slice(1)
        .map((fight) => `<path class="graph-split" d="M${x(fight.t)} ${PAD.top}V${HEIGHT - PAD.bottom}"/>`)
        .join("")}
      ${SERIES.map((series) => `<path class="graph-line" data-series="${series}" d="${line(series)}"/>`).join("")}
      <path class="graph-cursor" d=""/></svg>`;
  }

  function point(event: PointerEvent): void {
    if (!graph) return;
    const { ms } = graph;
    const x = (t: number) => PAD.left + (t / ms) * span;
    const at = event.clientX - plot.getBoundingClientRect().left;
    let best: { fight: Graph["fights"][number]; p: GraphPoint } | undefined;
    for (const fight of graph.fights) {
      for (const p of fight.points) {
        if (!best || Math.abs(x(p.t) - at) < Math.abs(x(best.p.t) - at)) best = { fight, p };
      }
    }
    if (!best) return;
    const { fight, p } = best;
    plot.querySelector(".graph-cursor")!.setAttribute("d", `M${x(p.t)} ${PAD.top}V${HEIGHT - PAD.bottom}`);
    const value = (series: Series, label: string) =>
      p[series] == null ? "" : `<span data-series="${series}">${whole.format(p[series])} ${label}</span>`;
    readout.innerHTML = `<b>${escapeHtml(fight.name)}</b> ${formatDuration(p.t - fight.t)} ${value("damage", "damage")}${value("healing", "healing")}${value("taken", "taken")}`;
  }

  function leave(): void {
    plot.querySelector(".graph-cursor")?.setAttribute("d", "");
    readout.replaceChildren();
  }

  plot.addEventListener("pointermove", point, { signal });
  plot.addEventListener("pointerdown", point, { signal });
  plot.addEventListener("pointerleave", leave, { signal });
  const sized = new ResizeObserver(draw);
  sized.observe(plot);
  signal.addEventListener("abort", () => sized.disconnect());

  return (fights) => {
    chosen = fights;
    graph = graphOf(fights);
    panel.hidden = !graph;
    if (!graph) return;
    const points = graph.fights.flatMap((fight) => fight.points);
    const has = (series: Series) => points.some((p) => p[series] != null);
    for (const key of panel.querySelectorAll<HTMLElement>(".report-legend [data-series]")) {
      key.hidden = !has(key.dataset.series as Series);
    }
    requireElement("report-graph-note").hidden = !graph.estimated;
    const peak = points.reduce((best, p) => (p.damage > best.damage ? p : best), points[0]!);
    plot.setAttribute(
      "aria-label",
      `Per second over ${formatDuration(graph.ms)}. Damage peaks at ${whole.format(peak.damage)}, ${formatDuration(peak.t)} in.`,
    );
    leave();
    draw();
  };
}
