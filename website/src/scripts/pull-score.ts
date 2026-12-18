import { requireElement, type PullBossHpPoint } from "./api";
import { after, timestamp, type Moment } from "./pull-events";

const colors = {
  hit: "#ff9378",
  cast: "#90baff",
  interrupt: "#81debd",
  dispel: "#81debd",
  debuff: "#d6f778",
  heal: "#81debd",
  death: "#ff7584",
};
const lanes = { hit: 1, cast: 2, interrupt: 3, debuff: 3, dispel: 3, heal: 3, death: 4 };
const edges = [0, 42, 94, 120, 146, 174];

/** Paint only on resize or filtering. The playhead is a separate layer, never a full chart redraw. */
export function setupScore(
  duration: number,
  health: PullBossHpPoint[],
  seek: (time: number) => void,
  select: (event: Moment, lead: boolean) => void,
  signal: AbortSignal,
) {
  const canvas = requireElement<HTMLCanvasElement>("pull-wave");
  const plot = requireElement("pull-plot");
  const input = requireElement<HTMLInputElement>("pull-scrubber");
  const head = requireElement("pull-playhead");
  const ticks = requireElement("pull-scrubber-ticks");
  const preview = requireElement("pull-preview");
  const hp = requireElement("pull-boss-health");
  const span = Math.max(duration, 1);
  let events: Moment[] = [];
  let samples = 0;
  let width = 0;
  let drag: { id: number; start: number; moved: boolean; nearest?: Moment } | null = null;
  const x = (t: number) => (t / span) * width;

  function draw() {
    width = canvas.clientWidth;
    if (!width) return;
    const dpr = Math.min(devicePixelRatio, 2);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(canvas.clientHeight * dpr);
    const ctx = canvas.getContext("2d")!;
    ctx.scale(dpr, dpr);
    ctx.strokeStyle = "#96acd233";
    ctx.fillStyle = "#c4cddd";
    ctx.font = "12px Georgia, serif";
    ctx.beginPath();
    const target = span / Math.max(1, Math.floor(width / 72));
    const step =
      [100, 200, 500, 1000, 2000, 5000, 10000, 15000, 30000, 60000, 120000, 300000].find((n) => n >= target) ??
      Math.ceil(target / 60000) * 60000;
    for (let t = 0; ; t = Math.min(t + step, span)) {
      const px = Math.round(x(t));
      ctx.moveTo(px + 0.5, 0);
      ctx.lineTo(px + 0.5, 179);
      ctx.textAlign = t === 0 ? "left" : t === span ? "right" : "center";
      if (t === span || width - px >= 47) {
        ctx.fillText(timestamp(t).slice(0, t % 1000 ? -2 : -4), px, 193);
      }
      if (t === span) break;
    }
    for (const y of edges) {
      ctx.moveTo(0, y + 0.5);
      ctx.lineTo(width, y + 0.5);
    }
    ctx.stroke();
    if (health.length) {
      ctx.beginPath();
      for (const [t, pct] of health) ctx.lineTo(x(t), 39 - pct * 0.35);
      ctx.lineWidth = 1.7;
      ctx.strokeStyle = "#d8ab5c";
      ctx.stroke();
      ctx.lineTo(x(health.at(-1)![0]), 41);
      ctx.lineTo(x(health[0]![0]), 41);
      ctx.fillStyle = "#d8ab5c22";
      ctx.fill();
    }
    let max = 1;
    for (const e of events) if (e.kind === "hit") max = Math.max(max, e.amount);
    ticks.replaceChildren();
    let previousDeath = -Infinity;
    for (const e of events) {
      const px = Math.min(width - 1, Math.max(1, Math.round(x(e.t))));
      ctx.fillStyle = colors[e.kind];
      if (e.kind === "hit") {
        const height = Math.max(3, Math.round((42 * e.amount) / max));
        ctx.fillRect(px - 1, 92 - height, 3, height);
        ctx.fillRect(px - 2, 91 - height, 5, 3);
      } else if (e.kind === "death") {
        // Keep dense wipe markers visible without stacking dozens of overlapping button targets.
        ctx.fillRect(px - 1, 153, 2, 14);
        if (px - previousDeath < 26) continue;
        previousDeath = px;
        const button = document.createElement("button");
        button.type = "button";
        button.className = "pull-tick-death";
        button.style.left = `${px}px`;
        button.title = `${e.title} at ${timestamp(e.t)} · Jump back 3 seconds`;
        button.setAttribute("aria-label", button.title);
        button.innerHTML =
          '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M5 14a8 8 0 1 1 10 0v4H5Z" fill="currentColor"/><path d="M5 8h4v4H5zm6 0h4v4h-4zM8 15v3m4-3v3" fill="var(--night)" stroke="var(--night)"/></svg>';
        button.addEventListener("click", () => select(e, true));
        ticks.append(button);
      } else if (e.kind === "cast") {
        ctx.beginPath();
        ctx.moveTo(px, 100);
        ctx.lineTo(px + 4, 107);
        ctx.lineTo(px, 114);
        ctx.lineTo(px - 4, 107);
        ctx.fill();
      } else if (e.kind === "debuff") {
        ctx.fillRect(px - 1, 123, 3, 9);
        ctx.fillRect(px, 126, Math.max(1, x(e.effect!.end) - px), 2);
      } else if (e.kind === "dispel") {
        ctx.fillRect(px - 1, 133, 3, 10);
        ctx.fillRect(px - 4, 136, 9, 3);
      } else {
        ctx.fillRect(px - 1, 133, 3, 10);
      }
    }
  }

  function position(ev: PointerEvent) {
    const rect = canvas.getBoundingClientRect();
    const t = Math.round(Math.min(1, Math.max(0, (ev.clientX - rect.left) / rect.width)) * duration);
    const y = ev.clientY - rect.top;
    const lane = edges.findIndex((end) => y < end) - 1;
    let nearest: Moment | undefined;
    if (lane > 0) {
      const radius = (10 * span) / rect.width;
      for (let i = after(events, t - radius); i < events.length; i++) {
        const e = events[i]!;
        if (e.t > t + radius) break;
        if (lanes[e.kind] !== lane) continue;
        const distance = Math.abs(x(e.t) - x(t));
        const best = nearest ? Math.abs(x(nearest.t) - x(t)) : Infinity;
        if (!nearest || distance < best - 1 || (Math.abs(distance - best) <= 1 && e.amount > nearest.amount))
          nearest = e;
      }
    }
    return { t, nearest };
  }

  canvas.addEventListener(
    "pointerdown",
    (ev) => {
      if (!ev.isPrimary || ev.button !== 0) return;
      ev.preventDefault();
      input.focus({ preventScroll: true });
      canvas.setPointerCapture(ev.pointerId);
      // Capture the lane before the readout wraps to a different height on a narrow phone.
      const { t, nearest } = position(ev);
      drag = { id: ev.pointerId, start: ev.clientX, moved: false, nearest };
      preview.hidden = true;
      seek(t);
    },
    { signal },
  );
  canvas.addEventListener(
    "pointermove",
    (ev) => {
      if (!ev.isPrimary) return;
      const { t, nearest } = position(ev);
      if (drag) {
        if (Math.abs(ev.clientX - drag.start) > 3) drag.moved = true;
        seek(t);
      } else if (ev.pointerType === "mouse") {
        preview.textContent = nearest
          ? `${timestamp(nearest.t)} · ${nearest.title}${nearest.amount ? ` · ${nearest.amount.toLocaleString()}` : ""} · ${nearest.detail}`
          : timestamp(t);
        preview.style.left = `${x(t)}px`;
        preview.style.translate = `${(-100 * t) / span}% 0`;
        preview.hidden = false;
      }
    },
    { signal },
  );
  canvas.addEventListener(
    "pointerup",
    (ev) => {
      if (drag?.id !== ev.pointerId) return;
      if (!drag.moved && drag.nearest) select(drag.nearest, drag.nearest.kind === "death");
      else seek(position(ev).t);
      drag = null;
    },
    { signal },
  );
  canvas.addEventListener(
    "lostpointercapture",
    () => {
      drag = null;
    },
    { signal },
  );
  canvas.addEventListener(
    "pointerleave",
    () => {
      preview.hidden = true;
    },
    { signal },
  );
  let currentTime = 0;
  input.addEventListener("input", () => seek((Number(input.value) * duration) / 1000), { signal });
  input.addEventListener(
    "keydown",
    (ev) => {
      if (ev.key !== "ArrowLeft" && ev.key !== "ArrowRight") return;
      ev.preventDefault();
      seek(currentTime + (ev.key === "ArrowLeft" ? -1000 : 1000));
    },
    { signal },
  );
  const observer = new ResizeObserver(draw);
  observer.observe(plot);
  signal.addEventListener("abort", () => observer.disconnect());
  return {
    show(rows: Moment[]) {
      events = rows;
      draw();
    },
    update(time: number) {
      currentTime = time;
      const ratio = time / span;
      head.style.left = `${ratio * 100}%`;
      input.value = String(Math.round(ratio * 1000));
      input.setAttribute("aria-valuetext", `${timestamp(time)} of ${timestamp(duration)}`);
      while (samples > 0 && health[samples - 1]![0] > time) samples--;
      while (samples < health.length && health[samples]![0] <= time) samples++;
      const value = samples ? `${Math.round(health[samples - 1]![1])}%` : "—";
      if (hp.textContent !== value) hp.textContent = value;
    },
  };
}
