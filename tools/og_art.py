# /// script
# requires-python = ">=3.13"
# dependencies = ["httpx", "pillow"]
# ///
"""Cuts each raid's and dungeon's link-preview picture from its official WoW: Forever loading screen.

When a guide link is pasted in Discord (or anywhere that reads Open Graph tags), the preview shows the instance's
own loading screen, the art the game shows while you port in. The art is Blizzard Entertainment's, read from the
game's files through wago.tools: the ``Map`` table gives each instance's ``LoadingScreenID``, ``LoadingScreens``
gives the texture, and ``/api/casc/<file id>`` serves the texture itself.

Two kinds of loading screen:

* The 2026 Forever instances (and the two new raids) have a 2992x1684 painting with flat grey bars above and below;
  the bars are found and dropped.
* The classic instances have a 2048x2048 texture the game shows squashed to 4:3, inside a carved frame with the
  World of Warcraft logo hanging over the top of the painting; it is unsquashed and the band below the logo kept.

Each band is cropped to 1200x630 (the Open Graph size) around ``Target.focus`` and written to
``website/assets/og/<dungeon>.webp``, keyed like ``Guide.dungeon`` so wings of one instance share a picture.

Usage::

    uv run tools/og_art.py                     # every target, newest Forever build
    uv run tools/og_art.py --only onyxias-lair --build 1.60.1.71427

Run via ``make og-art``.
"""

from __future__ import annotations

import argparse
import csv
import io
import time
from pathlib import Path
from typing import NamedTuple

import httpx
from PIL import Image, ImageStat

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = REPO_ROOT / "website/assets/og"
WAGO = "https://wago.tools"
# wago.tools sits behind Cloudflare, which turns away clients that don't look like a browser.
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
OG_SIZE = (1200, 630)
# Classic screens, once unsquashed to 2048x1536: the painting runs from under the logo's lowest point to just above
# the frame's bottom rail. (Measured on Onyxia's Lair and the Deadmines; every classic screen shares the frame.)
CLASSIC_BAND = (370, 1216)
# A row of the grey bars on the new screens varies by under 2 (of 255) across the whole row; painted rows by 15+.
BAR_ROW_SPREAD = 4.0


class Target(NamedTuple):
    map_id: int
    #: Where the 1200x630 crop sits in the band, 0..1 from the left and from the top.
    focus: tuple[float, float] = (0.5, 0.5)


# Keyed by `Guide.dungeon` (website/src/data/{dungeons,raids}/*.json).
TARGETS: dict[str, Target] = {
    # raids
    "onyxias-lair": Target(249),
    "hyjal-summit": Target(2981),
    "barrow-deeps": Target(3052),
    # dungeons
    "alcaz-prison": Target(2994),
    "blackfathom-deeps": Target(48),
    "blackmaw-hold": Target(2974),
    "blackrock-depths": Target(230),
    "blackrock-spire": Target(229),
    "city-of-dalaran": Target(2959),
    "deadmines": Target(36),
    "dire-maul": Target(429),
    "drowned-city": Target(2970),
    "excavation-site-wetlands": Target(2998),
    "gnomeregan": Target(90),
    "hall-of-thanes": Target(3065),
    "kroldok-stronghold": Target(3039),
    "maraudon": Target(349),
    "ragefire-chasm": Target(389),
    "razorfen-downs": Target(129),
    "razorfen-kraul": Target(47),
    "ruins-of-lordaeron": Target(2999),
    "scarlet-monastery": Target(189),
    "scholomance": Target(289),
    "shadowfang-keep": Target(33),
    "shapers-terrace": Target(3001),
    "stockade": Target(34),
    "stratholme": Target(329),
    "sunken-temple": Target(109),
    "uldaman": Target(70),
    "wailing-caverns": Target(43),
    "zul-farrak": Target(209),
}

# The texture columns of a LoadingScreens row, best first.
TEXTURE_COLUMNS = ("MainImageFileDataID", "WideScreen169FileDataID", "WideScreenFileDataID", "NarrowScreenFileDataID")


def newest_build(client: httpx.Client) -> str:
    """The newest WoW: Forever client build wago.tools has (product ``wowf``)."""
    builds = client.get(f"{WAGO}/api/builds").raise_for_status().json()
    return builds["wowf"][0]["version"]


def table(client: httpx.Client, name: str, build: str) -> dict[str, dict[str, str]]:
    text = client.get(f"{WAGO}/db2/{name}/csv", params={"build": build}).raise_for_status().text
    return {row["ID"]: row for row in csv.DictReader(io.StringIO(text))}


def texture_id(maps: dict[str, dict[str, str]], screens: dict[str, dict[str, str]], map_id: int) -> int:
    screen = screens[maps[str(map_id)]["LoadingScreenID"]]
    for column in TEXTURE_COLUMNS:
        if file_id := int(screen[column]):
            return file_id
    msg = f"map {map_id}: loading screen {screen['ID']} names no texture"
    raise LookupError(msg)


def texture(client: httpx.Client, file_id: int, build: str) -> Image.Image:
    # wago.tools rate-limits bursts with a short text body ("error code: 1015") instead of the file.
    for attempt in range(5):
        body = client.get(f"{WAGO}/api/casc/{file_id}", params={"version": build, "download": ""}).content
        if body.startswith(b"BLP"):
            return Image.open(io.BytesIO(body)).convert("RGB")
        time.sleep(2**attempt)
    msg = f"file {file_id}: wago.tools sent no BLP texture"
    raise RuntimeError(msg)


def painting(image: Image.Image) -> Image.Image:
    """The painted band of a loading screen, without its bars or frame."""
    if image.width == image.height:
        unsquashed = image.resize((image.width, image.width * 3 // 4), Image.Resampling.LANCZOS)
        return unsquashed.crop((0, CLASSIC_BAND[0], unsquashed.width, CLASSIC_BAND[1]))
    gray = image.convert("L")
    painted = [
        y
        for y in range(image.height)
        if ImageStat.Stat(gray.crop((0, y, image.width, y + 1))).stddev[0] > BAR_ROW_SPREAD
    ]
    # a few rows in from each edge: the painting's border blends into the bar over 2-3 px
    return image.crop((0, painted[0] + 4, image.width, painted[-1] - 3))


def og_crop(band: Image.Image, focus: tuple[float, float]) -> Image.Image:
    ratio = OG_SIZE[0] / OG_SIZE[1]
    height = min(band.height, round(band.width / ratio))
    width = round(height * ratio)
    left = round((band.width - width) * focus[0])
    top = round((band.height - height) * focus[1])
    return band.crop((left, top, left + width, top + height)).resize(OG_SIZE, Image.Resampling.LANCZOS)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--build", help="WoW: Forever build, e.g. 1.60.1.71427 (default: the newest)")
    parser.add_argument("--only", nargs="+", choices=sorted(TARGETS), help="only these instances")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    args.output.mkdir(parents=True, exist_ok=True)
    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=60, follow_redirects=True) as client:
        build = args.build or newest_build(client)
        maps, screens = table(client, "Map", build), table(client, "LoadingScreens", build)
        for key in args.only or TARGETS:
            target = TARGETS[key]
            file_id = texture_id(maps, screens, target.map_id)
            image = og_crop(painting(texture(client, file_id, build)), target.focus)
            path = args.output / f"{key}.webp"
            image.save(path, quality=90, method=6)
            print(f"{key}: map {target.map_id}, file {file_id} -> {path}")


if __name__ == "__main__":
    main()
