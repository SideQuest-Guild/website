"""A curated table of gatherable trade materials: herbs, ores, gems, leather, cloth, and fish.

Herbs, ores, gems and cloth are checked against data, not memory (November 2026):

- Which zones: node and humanoid spawns from QuestieDB's Forever data, open-world Alliance and contested zones only,
  most nodes first. Rich Thorium Vein counts, Mount Hyjal included, are Wowhead Forever's.
- Which node gives what, and the skill a node needs: ``warcraft.wiki.gg``'s *Forever mining techniques* and *Forever
  herbalism techniques* pages, and Wowhead Forever's Heavy Thorium Vein loot.
- Mount Hyjal leads the zones of anything a Rich or Heavy Thorium Vein gives: it has the most Rich Thorium Veins and
  the only Heavy Thorium Veins.

Skinning and fishing are by the level of beast or water, from the original game. Forever may move a node or add a
material; treat this as a best-effort reference, not a live game data feed.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping


@dataclass(frozen=True, slots=True)
class Gathered:
    """One gatherable material: the profession that gathers it, the skill it needs, and its best zones."""

    profession: str
    """``'Herbalism' | 'Mining' | 'Skinning' | 'Fishing' | 'Cloth'``."""
    skill: int
    """The gathering skill needed, 1-300. 0 for cloth (it drops from humanoids, not gathered with a skill)."""
    zones: tuple[str, ...]
    """Where it's gathered, most nodes first, up to 4."""


GATHER_PROFESSIONS: tuple[str, ...] = ("Herbalism", "Mining", "Skinning", "Fishing", "Cloth")
"""Gathering professions, in report order."""

ZONE_LEVELS: Mapping[str, tuple[int, int]] = MappingProxyType(
    {
        "Elwynn Forest": (1, 10),
        "Dun Morogh": (1, 10),
        "Westfall": (10, 20),
        "Loch Modan": (10, 20),
        "Darkshore": (10, 20),
        "Redridge Mountains": (15, 25),
        "Stonetalon Mountains": (15, 25),
        "Duskwood": (20, 30),
        "Wetlands": (20, 30),
        "Hillsbrad Foothills": (20, 30),
        "Ashenvale": (20, 30),
        "Thousand Needles": (25, 35),
        "Alterac Mountains": (30, 40),
        "Arathi Highlands": (30, 40),
        "Desolace": (30, 40),
        "Stranglethorn Vale": (30, 45),
        "Swamp of Sorrows": (35, 45),
        "Badlands": (35, 45),
        "Dustwallow Marsh": (35, 45),
        "Searing Gorge": (40, 45),
        "The Hinterlands": (40, 50),
        "Tanaris": (40, 50),
        "Feralas": (40, 50),
        "Blasted Lands": (45, 55),
        "Western Plaguelands": (45, 55),
        "Azshara": (42, 55),
        "Felwood": (48, 55),
        "Un'Goro Crater": (50, 55),
        "Burning Steppes": (50, 60),
        "Eastern Plaguelands": (55, 60),
        "Winterspring": (55, 60),
        "Silithus": (55, 60),
        "Mount Hyjal": (55, 60),
        "Teldrassil": (1, 10),
    }
)
"""Every zone used in ``GATHERED``, with its level range."""

GATHERED: Mapping[int, Gathered] = MappingProxyType(
    {
        # Herbalism: every classic herb, Silverleaf through Black Lotus, plus the Season of Mastery add Wintersbite.
        765: Gathered(
            profession="Herbalism", skill=1, zones=("Loch Modan", "Elwynn Forest", "Darkshore", "Dun Morogh")
        ),
        2447: Gathered(
            profession="Herbalism", skill=1, zones=("Dun Morogh", "Elwynn Forest", "Teldrassil", "Loch Modan")
        ),
        2449: Gathered(
            profession="Herbalism", skill=15, zones=("Dun Morogh", "Elwynn Forest", "Redridge Mountains", "Westfall")
        ),
        785: Gathered(
            profession="Herbalism", skill=50, zones=("Ashenvale", "Darkshore", "Westfall", "Redridge Mountains")
        ),
        2450: Gathered(profession="Herbalism", skill=70, zones=("Duskwood", "Ashenvale", "Westfall", "Darkshore")),
        3820: Gathered(
            profession="Herbalism", skill=85, zones=("Stranglethorn Vale", "Wetlands", "Ashenvale", "Darkshore")
        ),
        2453: Gathered(
            profession="Herbalism",
            skill=100,
            zones=("Stonetalon Mountains", "Hillsbrad Foothills", "Wetlands", "Ashenvale"),
        ),
        3355: Gathered(
            profession="Herbalism",
            skill=115,
            zones=("Arathi Highlands", "Stonetalon Mountains", "Stranglethorn Vale", "Wetlands"),
        ),
        3369: Gathered(
            profession="Herbalism", skill=120, zones=("Duskwood", "Desolace", "Wetlands", "Arathi Highlands")
        ),
        3356: Gathered(
            profession="Herbalism",
            skill=125,
            zones=("Stranglethorn Vale", "Ashenvale", "Wetlands", "Hillsbrad Foothills"),
        ),
        3357: Gathered(
            profession="Herbalism",
            skill=150,
            zones=("Stranglethorn Vale", "Wetlands", "Arathi Highlands", "Alterac Mountains"),
        ),
        3818: Gathered(
            profession="Herbalism",
            skill=160,
            zones=("Arathi Highlands", "Swamp of Sorrows", "Alterac Mountains", "Stranglethorn Vale"),
        ),
        3821: Gathered(
            profession="Herbalism",
            skill=170,
            zones=("Stranglethorn Vale", "Arathi Highlands", "Swamp of Sorrows", "Alterac Mountains"),
        ),
        3358: Gathered(
            profession="Herbalism",
            skill=185,
            zones=("Stranglethorn Vale", "Arathi Highlands", "Swamp of Sorrows", "Alterac Mountains"),
        ),
        3819: Gathered(profession="Herbalism", skill=195, zones=("Alterac Mountains",)),
        4625: Gathered(
            profession="Herbalism", skill=205, zones=("Tanaris", "Searing Gorge", "Blasted Lands", "Badlands")
        ),
        8831: Gathered(profession="Herbalism", skill=210, zones=("Azshara", "The Hinterlands", "Tanaris", "Feralas")),
        8836: Gathered(
            profession="Herbalism", skill=220, zones=("Western Plaguelands", "Eastern Plaguelands", "Felwood")
        ),
        8838: Gathered(
            profession="Herbalism", skill=230, zones=("Azshara", "The Hinterlands", "Feralas", "Eastern Plaguelands")
        ),
        8839: Gathered(profession="Herbalism", skill=235, zones=("Swamp of Sorrows", "Un'Goro Crater")),
        8845: Gathered(profession="Herbalism", skill=245, zones=("The Hinterlands", "Desolace")),
        8846: Gathered(profession="Herbalism", skill=250, zones=("Felwood", "Blasted Lands", "Desolace", "Ashenvale")),
        13464: Gathered(
            profession="Herbalism", skill=260, zones=("Un'Goro Crater", "Azshara", "Eastern Plaguelands", "Felwood")
        ),
        13463: Gathered(
            profession="Herbalism", skill=270, zones=("Azshara", "Eastern Plaguelands", "Un'Goro Crater", "Felwood")
        ),
        13465: Gathered(
            profession="Herbalism", skill=280, zones=("Winterspring", "Un'Goro Crater", "Azshara", "Burning Steppes")
        ),
        13466: Gathered(
            profession="Herbalism", skill=285, zones=("Eastern Plaguelands", "Felwood", "Western Plaguelands")
        ),
        13467: Gathered(profession="Herbalism", skill=290, zones=("Winterspring",)),
        13468: Gathered(
            profession="Herbalism",
            skill=300,
            zones=("Burning Steppes", "Winterspring", "Eastern Plaguelands", "Silithus"),
        ),
        # Forever: Mount Hyjal's own herbs (Death Lotus comes off any Hyjal herb with the Lotus Claw glove enchant),
        # and the Scarce bonus finds that come off ordinary herbs in a range of skill.
        248821: Gathered(profession="Herbalism", skill=300, zones=("Mount Hyjal",)),
        248823: Gathered(profession="Herbalism", skill=300, zones=("Mount Hyjal",)),
        248822: Gathered(profession="Herbalism", skill=300, zones=("Mount Hyjal",)),
        249399: Gathered(
            profession="Herbalism", skill=15, zones=("Ashenvale", "Wetlands", "Stonetalon Mountains", "Duskwood")
        ),
        249424: Gathered(
            profession="Herbalism",
            skill=150,
            zones=("Stranglethorn Vale", "Arathi Highlands", "Alterac Mountains", "Swamp of Sorrows"),
        ),
        249274: Gathered(
            profession="Herbalism", skill=230, zones=("Mount Hyjal", "Eastern Plaguelands", "Azshara", "Un'Goro Crater")
        ),
        # Mining: ore veins Copper through Thorium (plus Dark Iron), and the stones mined alongside them.
        2770: Gathered(profession="Mining", skill=1, zones=("Westfall", "Wetlands", "Loch Modan", "Duskwood")),
        2835: Gathered(profession="Mining", skill=1, zones=("Westfall", "Wetlands", "Loch Modan", "Duskwood")),
        2771: Gathered(
            profession="Mining", skill=65, zones=("Arathi Highlands", "Stranglethorn Vale", "Westfall", "Wetlands")
        ),
        2836: Gathered(
            profession="Mining", skill=65, zones=("Arathi Highlands", "Stranglethorn Vale", "Westfall", "Wetlands")
        ),
        2775: Gathered(
            profession="Mining",
            skill=75,
            zones=("Arathi Highlands", "Stranglethorn Vale", "Westfall", "Alterac Mountains"),
        ),
        2772: Gathered(
            profession="Mining",
            skill=125,
            zones=("Arathi Highlands", "Stranglethorn Vale", "Alterac Mountains", "Badlands"),
        ),
        2838: Gathered(
            profession="Mining",
            skill=125,
            zones=("Arathi Highlands", "Stranglethorn Vale", "Alterac Mountains", "Badlands"),
        ),
        2776: Gathered(
            profession="Mining",
            skill=155,
            zones=("Arathi Highlands", "Burning Steppes", "Stranglethorn Vale", "Alterac Mountains"),
        ),
        3858: Gathered(
            profession="Mining",
            skill=175,
            zones=("Arathi Highlands", "Burning Steppes", "Stranglethorn Vale", "Badlands"),
        ),
        7912: Gathered(
            profession="Mining",
            skill=175,
            zones=("Arathi Highlands", "Burning Steppes", "Stranglethorn Vale", "Badlands"),
        ),
        11370: Gathered(profession="Mining", skill=230, zones=("Burning Steppes", "Searing Gorge")),
        7911: Gathered(
            profession="Mining", skill=230, zones=("Arathi Highlands", "Burning Steppes", "Badlands", "Blasted Lands")
        ),
        10620: Gathered(
            profession="Mining",
            skill=245,
            zones=("Mount Hyjal", "Burning Steppes", "Eastern Plaguelands", "Blasted Lands"),
        ),
        12365: Gathered(
            profession="Mining",
            skill=245,
            zones=("Mount Hyjal", "Burning Steppes", "Eastern Plaguelands", "Blasted Lands"),
        ),
        # Gems: the chance finds in each vein, skill from the lowest vein that gives them. Arcane Crystal and Huge
        # Emerald come only from Rich Thorium Veins (and Huge Emerald from Heavy Thorium Veins).
        774: Gathered(profession="Mining", skill=1, zones=("Westfall", "Wetlands", "Loch Modan", "Duskwood")),
        818: Gathered(profession="Mining", skill=1, zones=("Westfall", "Wetlands", "Loch Modan", "Duskwood")),
        1210: Gathered(profession="Mining", skill=1, zones=("Arathi Highlands", "Westfall", "Wetlands", "Loch Modan")),
        1206: Gathered(
            profession="Mining", skill=65, zones=("Arathi Highlands", "Stranglethorn Vale", "Westfall", "Wetlands")
        ),
        1705: Gathered(
            profession="Mining",
            skill=65,
            zones=("Arathi Highlands", "Stranglethorn Vale", "Wetlands", "Alterac Mountains"),
        ),
        1529: Gathered(
            profession="Mining", skill=65, zones=("Arathi Highlands", "Stranglethorn Vale", "Wetlands", "Duskwood")
        ),
        3864: Gathered(
            profession="Mining",
            skill=125,
            zones=("Arathi Highlands", "Burning Steppes", "Badlands", "Stranglethorn Vale"),
        ),
        7909: Gathered(
            profession="Mining",
            skill=125,
            zones=("Arathi Highlands", "Burning Steppes", "Badlands", "Alterac Mountains"),
        ),
        7910: Gathered(
            profession="Mining",
            skill=175,
            zones=("Mount Hyjal", "Burning Steppes", "Arathi Highlands", "Blasted Lands"),
        ),
        12361: Gathered(
            profession="Mining",
            skill=245,
            zones=("Mount Hyjal", "Burning Steppes", "Eastern Plaguelands", "Blasted Lands"),
        ),
        12799: Gathered(
            profession="Mining",
            skill=245,
            zones=("Mount Hyjal", "Burning Steppes", "Eastern Plaguelands", "Blasted Lands"),
        ),
        12800: Gathered(
            profession="Mining",
            skill=245,
            zones=("Mount Hyjal", "Burning Steppes", "Eastern Plaguelands", "Blasted Lands"),
        ),
        12364: Gathered(
            profession="Mining", skill=275, zones=("Mount Hyjal", "Eastern Plaguelands", "Winterspring", "Azshara")
        ),
        12363: Gathered(
            profession="Mining", skill=275, zones=("Mount Hyjal", "Eastern Plaguelands", "Winterspring", "Azshara")
        ),
        # Forever: Mount Hyjal's Heavy Thorium Veins (the ore, and Fel Crystal and Torbernite now and then), and the
        # Scarce bonus finds that come off ordinary veins by tier. Pitchblende is only confirmed from Heavy Thorium.
        248815: Gathered(profession="Mining", skill=300, zones=("Mount Hyjal",)),
        248819: Gathered(profession="Mining", skill=300, zones=("Mount Hyjal",)),
        248820: Gathered(profession="Mining", skill=300, zones=("Mount Hyjal",)),
        249391: Gathered(
            profession="Mining", skill=1, zones=("Arathi Highlands", "Westfall", "Wetlands", "Loch Modan")
        ),
        249425: Gathered(
            profession="Mining",
            skill=125,
            zones=("Arathi Highlands", "Stranglethorn Vale", "Badlands", "Alterac Mountains"),
        ),
        249426: Gathered(profession="Mining", skill=300, zones=("Mount Hyjal",)),
        # Skinning: leather and hides by the level of beast they come from, low to high.
        2934: Gathered(profession="Skinning", skill=1, zones=("Elwynn Forest", "Dun Morogh", "Loch Modan", "Westfall")),
        2318: Gathered(profession="Skinning", skill=1, zones=("Elwynn Forest", "Dun Morogh", "Loch Modan", "Westfall")),
        783: Gathered(profession="Skinning", skill=75, zones=("Elwynn Forest", "Dun Morogh", "Loch Modan", "Westfall")),
        2319: Gathered(
            profession="Skinning", skill=100, zones=("Westfall", "Loch Modan", "Redridge Mountains", "Duskwood")
        ),
        4232: Gathered(
            profession="Skinning", skill=100, zones=("Westfall", "Loch Modan", "Redridge Mountains", "Duskwood")
        ),
        4234: Gathered(
            profession="Skinning",
            skill=150,
            zones=("Wetlands", "Hillsbrad Foothills", "Stranglethorn Vale", "Duskwood"),
        ),
        4235: Gathered(
            profession="Skinning",
            skill=150,
            zones=("Wetlands", "Hillsbrad Foothills", "Stranglethorn Vale", "Duskwood"),
        ),
        4304: Gathered(
            profession="Skinning", skill=200, zones=("Stranglethorn Vale", "Tanaris", "Un'Goro Crater", "Feralas")
        ),
        8169: Gathered(
            profession="Skinning", skill=200, zones=("Stranglethorn Vale", "Tanaris", "Un'Goro Crater", "Feralas")
        ),
        8170: Gathered(profession="Skinning", skill=250, zones=("Tanaris", "Un'Goro Crater", "Silithus", "Felwood")),
        8171: Gathered(profession="Skinning", skill=250, zones=("Tanaris", "Un'Goro Crater", "Silithus", "Felwood")),
        # Forever: Mount Hyjal's beasts (55-60) give Fel Hide and Fel Leather; Pristine finds come off ordinary beasts.
        248824: Gathered(profession="Skinning", skill=275, zones=("Mount Hyjal",)),
        248825: Gathered(profession="Skinning", skill=275, zones=("Mount Hyjal",)),
        249427: Gathered(
            profession="Skinning", skill=1, zones=("Elwynn Forest", "Dun Morogh", "Loch Modan", "Westfall")
        ),
        249428: Gathered(
            profession="Skinning",
            skill=100,
            zones=("Duskwood", "Wetlands", "Hillsbrad Foothills", "Stranglethorn Vale"),
        ),
        249429: Gathered(
            profession="Skinning", skill=200, zones=("Tanaris", "Feralas", "Un'Goro Crater", "Mount Hyjal")
        ),
        # Fishing: raw fish used in cooking recipes and the three oil fish used in alchemy.
        6291: Gathered(profession="Fishing", skill=1, zones=("Elwynn Forest", "Loch Modan", "Dun Morogh", "Darkshore")),
        6289: Gathered(profession="Fishing", skill=1, zones=("Elwynn Forest", "Loch Modan", "Dun Morogh", "Darkshore")),
        6308: Gathered(
            profession="Fishing", skill=50, zones=("Duskwood", "Ashenvale", "Hillsbrad Foothills", "Darkshore")
        ),
        6361: Gathered(
            profession="Fishing", skill=50, zones=("Ashenvale", "Darkshore", "Hillsbrad Foothills", "Westfall")
        ),
        6358: Gathered(
            profession="Fishing", skill=75, zones=("Darkshore", "Hillsbrad Foothills", "Westfall", "Arathi Highlands")
        ),
        6359: Gathered(
            profession="Fishing",
            skill=105,
            zones=("Hillsbrad Foothills", "Wetlands", "Arathi Highlands", "Stranglethorn Vale"),
        ),
        8365: Gathered(
            profession="Fishing",
            skill=150,
            zones=("Swamp of Sorrows", "Stranglethorn Vale", "Arathi Highlands", "Dustwallow Marsh"),
        ),
        13422: Gathered(profession="Fishing", skill=205, zones=("Azshara", "Feralas", "Stranglethorn Vale", "Tanaris")),
        4603: Gathered(
            profession="Fishing",
            skill=205,
            zones=("Arathi Highlands", "Dustwallow Marsh", "Feralas", "Stranglethorn Vale"),
        ),
        13759: Gathered(profession="Fishing", skill=205, zones=("Azshara", "Felwood", "Feralas", "Winterspring")),
        13760: Gathered(
            profession="Fishing", skill=205, zones=("Azshara", "Feralas", "Un'Goro Crater", "Winterspring")
        ),
        13889: Gathered(
            profession="Fishing", skill=275, zones=("Burning Steppes", "Eastern Plaguelands", "Feralas", "Winterspring")
        ),
        # Cloth: dropped by humanoids, not gathered with a skill. Zones have the most humanoids that drop it.
        2589: Gathered(
            profession="Cloth", skill=0, zones=("Westfall", "Elwynn Forest", "Redridge Mountains", "Darkshore")
        ),
        2592: Gathered(profession="Cloth", skill=0, zones=("Ashenvale", "Redridge Mountains", "Wetlands", "Duskwood")),
        4306: Gathered(
            profession="Cloth", skill=0, zones=("Stranglethorn Vale", "Ashenvale", "Desolace", "Arathi Highlands")
        ),
        4338: Gathered(
            profession="Cloth", skill=0, zones=("Stranglethorn Vale", "Desolace", "Arathi Highlands", "The Hinterlands")
        ),
        14047: Gathered(
            profession="Cloth",
            skill=0,
            zones=("Eastern Plaguelands", "Western Plaguelands", "Blasted Lands", "Silithus"),
        ),
        14256: Gathered(profession="Cloth", skill=0, zones=("Felwood", "Blasted Lands", "Azshara", "Winterspring")),
    }
)
"""Every gatherable material this report knows, by item id."""
