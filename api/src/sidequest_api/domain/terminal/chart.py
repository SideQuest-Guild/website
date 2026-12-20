"""A fixed-size Discord chart. Keep gaps, volume selection and MA7 aligned with terminal-chart.ts."""

from collections import deque
from datetime import UTC, datetime
from io import BytesIO
from typing import NamedTuple

from PIL import Image, ImageDraw, ImageFont

DAY = 86400
RISE, FALL = "#64dfbb", "#ff8f87"
INK, MUTED, GRID, GOLD = "#f5f7fc", "#b4c3db", "#29384f", "#efc779"
LEFT, RIGHT, TOP, BOTTOM, BASE = 30, 818, 88, 318, 436
MA = 7


class Sample(NamedTuple):
    """One observation, with a missing price distinct from a zero count."""

    at: int
    value: float | None
    volume: float | None


def money(copper: float) -> str:
    """Format a copper amount without dropping small price movements."""
    gold, rest = divmod(round(copper), 10000)
    silver, coins = divmod(rest, 100)
    parts = (f"{gold:,}g" if gold else "", f"{silver}s" if silver else "", f"{coins}c" if coins else "")
    return " ".join(filter(None, parts)) or "0c"


def display(value: float, unit: str) -> str:
    """Format a chart value for a tick or embed field."""
    if unit == "price":
        return money(value)
    return f"{value:,.1f}".removesuffix(".0") + ("g" if unit == "gold" else "")


def _trace(draw: ImageDraw.ImageDraw, points: list[tuple[int, int]], color: str, width: int) -> None:
    if len(points) == 1:
        x, y = points[0]
        draw.ellipse((x - 4, y - 4, x + 4, y + 4), fill=color)
    elif points:
        draw.line(points, fill=color, width=width, joint="curve")
    points.clear()


def render(samples: list[Sample], *, label: str, unit: str, volume: str, days: int, average: bool, color: str) -> bytes:
    """Render the selected metric on top, with companion volume on its own scale below."""
    image = Image.new("RGB", (1000, 500), "#0c1424")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=22)
    title = ImageFont.load_default(size=30)
    period = "24H" if days == 1 else f"{days}D"
    draw.text((LEFT, 34), f"{label}   /   {period}", fill=INK, font=title, anchor="lm")
    values = [p.value for p in samples if p.value is not None]
    draw.text((970, 34), display(values[-1], unit), fill=color, font=title, anchor="rm")
    lo, hi = min(values), max(values)
    pad = max((hi - lo) * 0.08, hi * 0.03 if hi == lo else 0, 1)
    lo, hi = max(0, lo - pad), hi + pad
    start, end = samples[0].at, samples[-1].at
    for tick in range(5):
        y = round(TOP + tick * (BOTTOM - TOP) / 4)
        draw.line((LEFT, y, RIGHT, y), fill=GRID)
        text = display(hi - tick * (hi - lo) / 4, unit)
        draw.text((RIGHT + 15, y), text, fill=MUTED, font=font, anchor="lm")
    span = end - start
    steps = min(5, len(samples) - 1, max(1, span // DAY) if span > DAY else 5)
    pattern = "%b %d" if span > DAY else "%H:%M"
    for tick in range(steps + 1):
        fraction = tick / steps if steps else 0.5
        x = round(LEFT + fraction * (RIGHT - LEFT))
        date = datetime.fromtimestamp(start + fraction * (end - start), UTC)
        draw.line((x, TOP, x, BASE), fill=GRID)
        align = "lm" if fraction == 0 else "rm" if fraction == 1 else "mm"
        draw.text((x, 466), date.strftime(pattern), fill=MUTED, font=font, anchor=align)
    draw.text((RIGHT + 15, 466), "UTC", fill=MUTED, font=font, anchor="lm")
    peak = max(p.volume or 0 for p in samples)
    draw.text((RIGHT + 15, 365), volume, fill=MUTED, font=font, anchor="lm")
    draw.text((RIGHT + 15, 399), f"{peak:,.0f}" if peak else "-", fill=INK, font=font, anchor="lm")
    _series(draw, samples, lo, hi, peak, days=days, average=average, color=color)
    out = BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def _series(
    draw: ImageDraw.ImageDraw,
    samples: list[Sample],
    lo: float,
    hi: float,
    peak: float,
    *,
    days: int,
    average: bool,
    color: str,
) -> None:
    start, end = samples[0].at, samples[-1].at
    gap = 36 * 3600 if days in (30, 90) else 90 * 60
    half = max(1, min(12, round((RIGHT - LEFT) * 0.35 / len(samples))))
    line: list[tuple[int, int]] = []
    moving: list[tuple[int, int]] = []
    window: deque[float] = deque(maxlen=MA)
    for i, (at, value, volume) in enumerate(samples):
        previous = samples[i - 1] if i else None
        if value is None or (previous and at - previous.at > gap):
            _trace(draw, line, color, 4)
            _trace(draw, moving, GOLD, 3)
            window.clear()
        x = round(LEFT + (RIGHT - LEFT) * ((at - start) / (end - start) if end > start else 0.5))
        if volume:
            down = previous and previous.value is not None and value is not None and previous.value > value
            draw.rectangle((x - half, BASE - 88 * volume / peak, x + half, BASE), "#aa6567" if down else "#408d80")
        if value is not None:
            line.append((x, round(BOTTOM - (value - lo) / (hi - lo) * (BOTTOM - TOP))))
            window.append(value)
            if average and len(window) == MA:
                moving.append((x, round(BOTTOM - (sum(window) / MA - lo) / (hi - lo) * (BOTTOM - TOP))))
    _trace(draw, line, color, 4)
    _trace(draw, moving, GOLD, 3)
    if average:
        draw.text((500, 34), "MA7", fill=GOLD, font=ImageFont.load_default(size=22), anchor="mm")
