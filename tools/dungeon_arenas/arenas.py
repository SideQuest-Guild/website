# /// script
# requires-python = ">=3.12"
# dependencies = ["moderngl", "numpy", "pillow"]
# ///
"""Draw the real room behind every mapped dungeon boss, from the live game's own files.

    uv run tools/dungeon_arenas/arenas.py [guide ...] [--sheet DIR]

Writes website/assets/arenas/dungeons/<guide>/<boss>.webp, on the same 480 x 360 board the guide's markers use. By
default a picture covers exactly the piece of the floor map that Positions.astro would otherwise crop. `--sheet` also
saves each room beside that crop with the markers on it, one colour per phase, to check that walls and doors line up.
Markers that aren't over floor are listed as it runs. A dungeon whose floor maps Blizzard never drew gets those too, as
website/assets/dungeons/<dungeon>/<map>.

floors.json holds what the live client no longer ships:

- `dungeons`: the world rectangle each floor map covers, in yards (south, north, east, west), and the building pieces
  on that floor, from Cataclysm Classic's UiMapAssignment table. The dungeons Forever added have no such table, so
  theirs is fitted from landmarks on the credited fan maps: `turn` is how far those are turned from north, in degrees,
  and `span` how many yards wide a room is drawn when the map's own crop would take in half the dungeon. Indoor
  dungeons turn `terrain` off, since theirs is only a flat placeholder under the building. A floor with `heights` is
  drawn here: its `groups`, between those two heights, with `labels` naming rooms at world positions.
- `rooms`: settings for single bosses. `z` is the height the boss stands at (from cMaNGOS spawns where one exists),
  `at` centres the picture on a world position when the floor map draws a different room or, with `span`, none at all
  (then the boss needs no pin), `shift` moves the markers
  across the room, in board units, when the map's pin sits on a wall or roof, and `headroom` and `depth` are how many
  yards are kept above and below the floor.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

import numpy as np
from casc import Casc
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont
from render import VOID, Renderer, surfaces
from scene import Loader

if TYPE_CHECKING:
    from scene import Piece

WEBSITE = Path(__file__).parents[2] / "website"
MAP = (1009, 673)
CROP = (120, 90)
SIZE = (960, 720)
HEADROOM = 14
DEPTH = 60
NIGHT = tuple(round(value * 255) for value in VOID)
PHASES = ("yellow", "cyan", "magenta", "lime")


class View(NamedTuple):
    window: tuple[float, float, float, float]
    """North, south, west and east edges, in world yards."""
    spot: tuple[float, float]
    """Where the boss stands."""
    corner: tuple[int, int] | None
    """Top left of the matching crop, in floor map pixels; None for a boss the map doesn't draw."""

    def world(self, x: float, y: float) -> tuple[float, float]:
        """A marker's board position in the world."""
        north, south, west, east = self.window
        return north - y / 360 * (north - south), west - (x - 80) / 480 * (west - east)


def slug(name: str) -> str:
    """File name for a boss; `roomImage` in src/data/dungeons/index.ts builds the same one."""
    return "-".join("".join(c if c.isalnum() else " " for c in name.lower().replace("'", "")).split())


def on(color: tuple[int, ...], image: Image.Image) -> Image.Image:
    return Image.alpha_composite(Image.new("RGBA", image.size, (*color, 255)), image).convert("RGB")


def draw_floor(name: str, floor: dict, pieces: list[Piece], renderer: Renderer) -> Image.Image:
    """A whole storey on parchment, to sit beside the game's own floor maps."""
    south, north, east, west = floor["bounds"]
    low, high = floor["heights"]
    groups = set(floor["groups"])
    shown = [piece for piece in pieces if piece.group in groups]
    scale = 2
    size = MAP[0] * scale, MAP[1] * scale
    rooms = renderer.draw(shown, (north, south, west, east), low, (low, high), size)
    # Parchment: a warm base, mottled at two sizes, darker towards the edges.
    noise = np.random.default_rng(sum(name.encode()))
    paper = np.full((size[1], size[0]), 1.0)
    for cells, strength in ((14, 0.16), (90, 0.09)):
        mottle = Image.fromarray((noise.random((cells * 2 // 3, cells)) * 255).astype("u1"))
        paper += (np.asarray(mottle.resize(size, Image.Resampling.BICUBIC), "f4") / 255 - 0.5) * strength
    y, x = np.mgrid[-1 : 1 : size[1] * 1j, -1 : 1 : size[0] * 1j]
    paper *= 1 - 0.45 * np.clip(np.maximum(abs(x), abs(y)) ** 6, 0, 1)
    page = Image.fromarray((paper[..., None] * (143, 110, 60)).clip(0, 255).astype("u1"), "RGB")
    # The rooms sit in the page with an inked edge and a soft shadow.
    solid = rooms.getchannel("A").point(lambda alpha: 255 if alpha > 90 else 0)
    page.paste((48, 32, 14), mask=solid.filter(ImageFilter.GaussianBlur(26)).point(lambda v: min(200, v * 2)))
    page.paste((36, 23, 9), mask=ImageChops.lighter(solid.filter(ImageFilter.MaxFilter(9)), solid))
    page.paste(rooms.convert("RGB"), mask=rooms.getchannel("A"))
    pen = ImageDraw.Draw(page)
    font = ImageFont.truetype(WEBSITE / "src/fonts/EBGaramond.woff2", 23 * scale)
    for label, (at_x, at_y) in floor["labels"].items():
        spot = (west - at_y) / (west - east) * size[0], (north - at_x) / (north - south) * size[1]
        pen.text(spot, label, (255, 226, 140), font, "mm", stroke_width=3 * scale, stroke_fill=(43, 28, 12))
    return page.resize(MAP, Image.Resampling.LANCZOS)


def view_of(stop: dict, floor: dict | None, room: dict) -> View:
    if floor is None:
        (x, y), span = room["at"], room["span"]
        return View((x + span * 3 / 8, x - span * 3 / 8, y + span / 2, y - span / 2), (x, y), None)
    south, north, east, west = floor["bounds"]
    across, down = (west - east) / MAP[0], (north - south) / MAP[1]
    center = stop.get("roomCenter") or (stop["x"], stop["y"])
    left, top = (max(0, min(m - c, at - c / 2)) for m, c, at in zip(MAP, CROP, center, strict=True))
    span = room.get("span", floor.get("span", CROP[0] * across))
    x, y = room.get("at", (north - (top + CROP[1] / 2) * down, west - (left + CROP[0] / 2) * across))
    right, lower = room.get("shift", (0, 0))
    x, y = x - lower * span / 480, y - right * span / 480
    moved = room.keys() & {"at", "shift"} or "span" in floor
    spot = (x, y) if moved else (north - stop["y"] * down, west - stop["x"] * across)
    return View((x + span * 3 / 8, x - span * 3 / 8, y + span / 2, y - span / 2), spot, (int(left), int(top)))


def storey(below: list[tuple[float, int | None]], groups: set[int]) -> float | None:
    """The lowest floor under a pin: on this floor's own pieces, else on any building, else on the ground."""
    for wanted in (
        [z for z, group in below if group in groups],
        [z for z, group in below if group is not None],
        [z for z, _ in below],
    ):
        if wanted:
            return wanted[-1]
    return None


def on_this_floor(pieces: list[Piece], groups: set[int], home: int | None, floors: list[set[int]]) -> list[Piece]:
    """Drop pieces that belong only to other floors' maps, so another storey can't cover the room."""
    known = set().union(*floors)
    if home in known - groups:
        # A pit or balcony can belong to the next floor's map; then that whole floor is drawn too.
        groups = groups.union(*(other for other in floors if home in other))
    return [piece for piece in pieces if piece.group is None or piece.group in groups or piece.group not in known]


def check_markers(stop: dict, pieces: list[Piece], view: View, z: float) -> None:
    for phase in stop["positions"]:
        for role, (x, y) in phase["spots"].items():
            if not any(abs(height - z) < 8 for height, _ in surfaces(pieces, *view.world(x, y), props=True)):
                print(f"  {phase['name']}: {role} at {x},{y} is off the floor")


def sheet_cell(stop: dict, image: Image.Image, floor_map: Path | None, view: View, label: str) -> Image.Image:
    small = image.resize((400, 300))
    pen = ImageDraw.Draw(small)
    for shade, phase in zip(PHASES, stop["positions"], strict=False):
        for role, (x, y) in phase["spots"].items():
            dot = (x - 80) / 1.2, y / 1.2
            pen.circle(dot, 7, fill="black", outline=shade)
            pen.text((dot[0] - 3, dot[1] - 6), role[0].upper(), fill=shade)
    cell = Image.new("RGB", (800, 318))
    if floor_map and view.corner:
        left, top = view.corner
        cell.paste(Image.open(floor_map).crop((left, top, left + CROP[0], top + CROP[1])).resize((400, 300)), (0, 18))
    cell.paste(small, (400, 18))
    ImageDraw.Draw(cell).text((4, 3), label, fill="white")
    return cell


def draw_guide(name: str, guide: dict, config: dict, renderer: Renderer) -> list[Image.Image]:
    dungeon = config["dungeons"][guide["dungeon"]]
    floors = [dungeon["floors"][floor["map"]] for floor in guide["floors"]]
    pieces = Loader(renderer.casc).dungeon(dungeon["wdt"], [f["bounds"] for f in floors], dungeon.get("turn", 0))
    if not dungeon.get("terrain", True):
        pieces = [piece for piece in pieces if piece.kind != "terrain"]
    for file, floor in dungeon["floors"].items():
        if "heights" in floor:
            path = WEBSITE / "assets/dungeons" / guide["dungeon"] / file
            draw_floor(file, floor, pieces, renderer).save(path, quality=88, method=6)
    every_floor = [set(floor["groups"]) for floor in dungeon["floors"].values()]
    cells = []
    for stop in guide["stops"]:
        boss = slug(stop["name"])
        room = config["rooms"].get(f"{name}/{boss}", {})
        if not stop.get("positions") or (stop["x"] is None and "at" not in room):
            continue
        floor = None if stop["floor"] is None else floors[stop["floor"]]
        view = view_of(stop, floor, room)
        groups = set(floor["groups"]) if floor else set()
        below = surfaces(pieces, *view.spot)
        z = room.get("z", storey(below, groups))
        heights = sorted({round(height) for height, _ in below})
        print(f"{name}/{boss}: z {z} of {heights}")
        if z is None:
            print("  nothing to stand on here: set `z` or `at`")
            continue
        check_markers(stop, pieces, view, z)
        home = min(below, key=lambda surface: abs(surface[0] - z))[1] if below else None
        shown = on_this_floor(pieces, groups, home, every_floor) if floor else pieces
        kept = z - room.get("depth", DEPTH), z + room.get("headroom", HEADROOM)
        image = on(NIGHT, renderer.draw(shown, view.window, z, kept, SIZE))
        path = WEBSITE / "assets/arenas/dungeons" / name / f"{boss}.webp"
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(path, quality=78, method=6)
        floor_map = floor and WEBSITE / "assets/dungeons" / guide["dungeon"] / guide["floors"][stop["floor"]]["map"]
        cells.append(sheet_cell(stop, image, floor_map, view, f"{stop['name']}  z={z:.0f} of {heights}"))
    renderer.forget()
    return cells


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("guides", nargs="*")
    parser.add_argument("--sheet", type=Path)
    options = parser.parse_args()
    config = json.loads(Path(__file__).with_name("floors.json").read_text())
    guides = {path.stem: json.loads(path.read_text()) for path in (WEBSITE / "src/data/dungeons").glob("*.json")}
    casc = Casc()
    renderer = Renderer(casc)
    print(f"build {casc.version}")
    for name in options.guides or sorted(guides):
        cells = draw_guide(name, guides[name], config, renderer)
        if options.sheet and cells:
            page = Image.new("RGB", (1600, 318 * -(-len(cells) // 2)))
            for i, cell in enumerate(cells):
                page.paste(cell, (800 * (i % 2), 318 * (i // 2)))
            options.sheet.mkdir(parents=True, exist_ok=True)
            page.save(options.sheet / f"{name}.jpg", quality=85)


if __name__ == "__main__":
    main()
