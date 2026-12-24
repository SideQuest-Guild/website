"""Turn a dungeon's map files into world-space triangles, tagged with the building piece ("group") they belong to.

World axes are the game's own: +x north, +y west, +z up, in yards.
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field
from functools import cache
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from casc import Casc

TILE = 1600 / 3
CHUNK = TILE / 16
UNIT = CHUNK / 8
CENTER = 32 * TILE
VERTEX = np.dtype([("position", "f4", 3), ("normal", "f4", 3), ("uv", "f4", 2), ("color", "f4", 4)])
WATER, LAVA, SLIME = -1, -2, -3
type Layers = Sequence[tuple[int, np.ndarray | None]]
LAVA_KINDS = {7, 11, 19, 121, 141, 404, 412}  # LiquidType rows that are magma


@dataclass
class Batch:
    texture: int
    blend: int
    two_sided: bool
    indices: np.ndarray
    layers: Layers = ()  # painted ground: each texture with its strength across the chunk


@dataclass
class Mesh:
    vertices: np.ndarray
    batches: list[Batch]


@dataclass
class Piece:
    """One placed mesh. `group` is None for terrain and for props that stand outside any building."""

    mesh: Mesh
    matrix: np.ndarray
    kind: str
    group: int | None = None
    low: np.ndarray = field(init=False)
    high: np.ndarray = field(init=False)

    def __post_init__(self) -> None:
        corners = self.mesh.vertices["position"]
        low, high = corners.min(0), corners.max(0)
        box = np.array([[x, y, z, 1] for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])])
        world = (box @ self.matrix.T)[:, :3]
        self.low, self.high = world.min(0), world.max(0)


# A building piece: its id, walls and floors, liquid, and the props that stand in it.
type Group = tuple[int, Mesh | None, Mesh | None, list[int]]


def chunks(data: bytes, at: int = 0, *, flip: bool = True) -> Iterator[tuple[str, bytes]]:
    while at + 8 <= len(data):
        tag, size = data[at : at + 4], struct.unpack_from("<I", data, at + 4)[0]
        yield (tag[::-1] if flip else tag).decode("latin1"), data[at + 8 : at + 8 + size]
        at += 8 + size


def _rotate(axis: int, degrees: float) -> np.ndarray:
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    m = np.eye(4)
    a, b = [(1, 2), (2, 0), (0, 1)][axis]
    m[a, a], m[a, b], m[b, a], m[b, b] = c, -s, s, c
    return m


def _translate(x: float, y: float, z: float) -> np.ndarray:
    m = np.eye(4)
    m[:3, 3] = x, y, z
    return m


def _placement(position: Sequence[float], rotation: Sequence[float], scale: float) -> np.ndarray:
    x, y, z = position
    return (
        _rotate(0, 90)
        @ _rotate(1, 90)
        @ _translate(CENTER - x, y, CENTER - z)
        @ _rotate(1, rotation[1] - 270)
        @ _rotate(2, -rotation[0])
        @ _rotate(0, rotation[2] - 90)
        @ np.diag([scale, scale, scale, 1])
    )


def _quaternion(x: float, y: float, z: float, w: float) -> np.ndarray:
    m = np.eye(4)
    m[:3, :3] = [
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ]
    return m


class Loader:
    def __init__(self, casc: Casc) -> None:
        self.casc = casc
        self.model = cache(self._model)
        self.building = cache(self._building)

    def _model(self, fdid: int) -> Mesh | None:
        data = self.casc.read(fdid)
        if not data:
            return None
        if data[:4] == b"MD20":
            return None
        parts = dict(chunks(data, flip=False))
        md, skins = parts.get("MD21"), parts.get("SFID")
        if not md or not skins:
            return None
        files = np.frombuffer(parts.get("TXID", b""), "<u4")
        skin = self.casc.read(struct.unpack_from("<I", skins)[0])
        count, at = struct.unpack_from("<2I", md, 0x3C)
        if not count or not skin:
            return None
        raw = np.frombuffer(
            md, np.dtype([("p", "<f4", 3), ("w", "V8"), ("n", "<f4", 3), ("uv", "<f4", 2), ("uv2", "V8")]), count, at
        )
        vertices = np.zeros(count, VERTEX)
        vertices["position"], vertices["normal"], vertices["uv"], vertices["color"] = raw["p"], raw["n"], raw["uv"], 1
        materials = np.frombuffer(
            md, "<u2", struct.unpack_from("<I", md, 0x70)[0] * 2, struct.unpack_from("<I", md, 0x74)[0]
        )
        materials = materials.reshape(-1, 2)
        lookup = np.frombuffer(md, "<u2", *struct.unpack_from("<2I", md, 0x80))
        nv, av, ni, ai, _, _, ns, sa, nb, ba = struct.unpack_from("<10I", skin, 4)
        remap = np.frombuffer(skin, "<u2", nv, av)
        indices = remap[np.frombuffer(skin, "<u2", ni, ai)].astype("u4")
        batches = []
        for i in range(nb):
            section, _, _, material, layer, _, texture = struct.unpack_from("<2Hh4H", skin, ba + i * 24 + 4)
            # Later layers are shine and detail passes over the same triangles.
            if layer or section >= ns or material >= len(materials) or texture >= len(lookup):
                continue
            _, level, _, _, start, length = struct.unpack_from("<6H", skin, sa + section * 48)
            flags, blend = materials[material]
            slot = lookup[texture]
            image = int(files[slot]) if slot < len(files) else 0
            if blend > 2 or not image:
                continue
            start += level << 16
            batches.append(Batch(image, int(blend), bool(flags & 4), indices[start : start + length]))
        return Mesh(vertices, batches) if batches else None

    def _building(self, fdid: int) -> tuple[list[Group], list[tuple[int, list[float]]], list[tuple[int, int]]] | None:
        data = self.casc.read(fdid)
        if not data:
            return None
        root = dict(chunks(data))
        head = root["MOHD"]
        count = struct.unpack_from("<I", head, 4)[0]
        ambient = np.frombuffer(head, "u1", 3, 28)[::-1] / 255
        materials = []
        for i in range(len(root["MOMT"]) // 64):
            flags, shader, blend, texture = struct.unpack_from("<4I", root["MOMT"], i * 64)
            if "MOTX" in root:
                texture = 0
            materials.append((flags, shader, blend, texture))
        files = np.frombuffer(root["GFID"], "<u4")[:count].tolist()
        blobs = self.casc.read_all(files)
        groups = [self._group(blobs[f], materials, ambient) for f in files if blobs.get(f)]
        props = []
        names = np.frombuffer(root.get("MODI", b""), "<u4")
        for i in range(len(root.get("MODD", b"")) // 40):
            name, *rest = struct.unpack_from("<I8f", root["MODD"], i * 40)
            name &= 0xFFFFFF
            if name < len(names) and names[name]:
                props.append((int(names[name]), rest))
            else:
                props.append((0, rest))
        sets = [struct.unpack_from("<2I", root["MODS"], i * 32 + 20) for i in range(len(root.get("MODS", b"")) // 32)]
        return groups, props, sets

    @staticmethod
    def _group(data: bytes, materials: list[tuple[int, int, int, int]], ambient: np.ndarray) -> Group:
        body = dict(chunks(data))["MOGP"]
        (flags,) = struct.unpack_from("<I", body, 8)
        liquid_type, unique = struct.unpack_from("<2I", body, 52)
        parts: dict[str, bytes] = {}
        for tag, part in chunks(body, 68):
            parts.setdefault(tag, part)
        position = np.frombuffer(parts.get("MOVT", b""), "<f4").reshape(-1, 3)
        vertices = np.zeros(len(position), VERTEX)
        vertices["position"] = position
        vertices["normal"] = np.frombuffer(parts["MONR"], "<f4").reshape(-1, 3) if "MONR" in parts else (0, 0, 1)
        if "MOTV" in parts:
            vertices["uv"] = np.frombuffer(parts["MOTV"], "<f4").reshape(-1, 2)
        # Indoor pieces carry baked torchlight in their vertex colours; outdoor ones are lit by the sun.
        if flags & 0x2000 and len(parts.get("MOCV", b"")) == len(position) * 4:
            baked = np.frombuffer(parts["MOCV"], "u1").reshape(-1, 4)[:, 2::-1] / 255
            vertices["color"][:, :3] = baked + ambient
            vertices["color"][:, 3] = 0
        else:
            vertices["color"] = 1
        indices = (
            np.frombuffer(parts["MOVX"], "<u4") if "MOVX" in parts else np.frombuffer(parts.get("MOVI", b""), "<u2")
        )
        batches = []
        for i in range(len(parts.get("MOBA", b"")) // 24):
            large, start, length, _, _, wide, material = struct.unpack_from("<HI3H2B", parts["MOBA"], i * 24 + 10)
            if wide & 2:
                material = large
            if material >= len(materials):
                continue
            style, _, blend, texture = materials[material]
            if blend > 2 or not texture:
                continue
            batches.append(Batch(texture, blend, bool(style & 4), indices[start : start + length].astype("u4")))
        refs = np.frombuffer(parts.get("MODR", b""), "<u2").tolist()
        mesh = Mesh(vertices, batches) if batches else None
        return unique, mesh, _liquid(parts.get("MLIQ"), liquid_type), refs

    def place_building(self, fdid: int, matrix: np.ndarray, doodad_set: int, out: list[Piece]) -> None:
        loaded = self.building(fdid)
        if not loaded:
            return
        groups, props, sets = loaded
        shown = {
            i for n, (start, count) in enumerate(sets) if n in (0, doodad_set) for i in range(start, start + count)
        }
        self.casc.read_all({props[i][0] for i in shown if i < len(props)})
        home = {}
        for unique, mesh, liquid, refs in groups:
            if mesh:
                out.append(Piece(mesh, matrix, "building", unique))
            if liquid:
                out.append(Piece(liquid, matrix, "liquid", unique))
            for ref in refs:
                home.setdefault(ref, unique)
        for i in shown:
            if i >= len(props) or not props[i][0]:
                continue
            mesh = self.model(props[i][0])
            if mesh:
                x, y, z, a, b, c, d, scale = props[i][1]
                local = _translate(x, y, z) @ _quaternion(a, b, c, d) @ np.diag([scale, scale, scale, 1])
                out.append(Piece(mesh, matrix @ local, "prop", home.get(i)))

    def dungeon(self, wdt: int, bounds: list[tuple[float, float, float, float]], turn: float = 0) -> list[Piece]:
        """Every piece of a dungeon near any of `bounds` (x0, x1, y0, y1), with the world turned by `turn` degrees."""
        if turn:
            spun = _rotate(2, turn)
            corners = [[(x, y, 0, 1) for x in (x0, x1) for y in (y0, y1)] for x0, x1, y0, y1 in bounds]
            flat = [np.array(box) @ spun for box in corners]  # a row vector times M is the inverse turn
            bounds = [(b[:, 0].min(), b[:, 0].max(), b[:, 1].min(), b[:, 1].max()) for b in flat]
            pieces = self.dungeon(wdt, bounds)
            return [Piece(piece.mesh, spun @ piece.matrix, piece.kind, piece.group) for piece in pieces]
        data = self.casc.read(wdt)
        if not data:
            raise ValueError(wdt)  # this build has no such map file
        root = dict(chunks(data))
        out: list[Piece] = []
        if len(root.get("MODF", b"")) >= 64:
            fdid, _, *spot = struct.unpack_from("<2I6f", root["MODF"])
            doodads, _, scale = struct.unpack_from("<3H", root["MODF"], 58)
            # A map that is one building puts it at the origin, not at a tile offset.
            matrix = _translate(-CENTER, -CENTER, 0) @ _placement((0, 0, 0), spot[3:], (scale or 1024) / 1024)
            matrix = matrix if not any(spot[:3]) else _placement(spot[:3], spot[3:], (scale or 1024) / 1024)
            self.place_building(fdid, matrix, doodads, out)
        tiles = np.frombuffer(root.get("MAID", b""), "<u4").reshape(-1, 8)
        seen: set[int] = set()
        for number, files in enumerate(tiles):
            row, column = divmod(number, 64)
            north, west = CENTER - row * TILE, CENTER - column * TILE
            if not files[0] or not any(
                x0 - 60 < north and x1 + 60 > north - TILE and y0 - 60 < west and y1 + 60 > west - TILE
                for x0, x1, y0, y1 in bounds
            ):
                continue
            self._tile(files, out, seen)
        return out

    def _tile(self, files: np.ndarray, out: list[Piece], seen: set[int]) -> None:
        blobs = self.casc.read_all(int(f) for f in (files[0], files[1], files[3]))
        ground, objects, paint = (blobs.get(int(f)) for f in (files[0], files[1], files[3]))
        if ground:
            _terrain(ground, paint, out)
            _sea(ground, out)
        if not objects:
            return
        parts = dict(chunks(objects))
        for i in range(len(parts.get("MODF", b"")) // 64):
            fdid, key, *spot = struct.unpack_from("<2I6f", parts["MODF"], i * 64)
            flags, doodads, _, scale = struct.unpack_from("<4H", parts["MODF"], i * 64 + 56)
            if key in seen or not flags & 8:
                continue
            seen.add(key)
            scale = scale / 1024 if flags & 4 else 1
            self.place_building(fdid, _placement(spot[:3], spot[3:], scale), doodads, out)
        props = []
        for i in range(len(parts.get("MDDF", b"")) // 36):
            fdid, key, *spot, scale, flags = struct.unpack_from("<2I6f2H", parts["MDDF"], i * 36)
            if key not in seen and flags & 0x40:
                seen.add(key)
                props.append((fdid, spot, scale / 1024))
        self.casc.read_all({fdid for fdid, _, _ in props})
        for fdid, spot, scale in props:
            mesh = self.model(fdid)
            if mesh:
                out.append(Piece(mesh, _placement(spot[:3], spot[3:], scale), "prop"))


def _liquid(data: bytes | None, kind: int) -> Mesh | None:
    if not data:
        return None
    across, down, tiles_x, tiles_y, x, y, z, _ = struct.unpack_from("<4I3fH", data)
    raw = np.frombuffer(data, np.dtype([("flow", "V4"), ("height", "<f4")]), across * down, 30)
    tiles = np.frombuffer(data, "u1", tiles_x * tiles_y, 30 + across * down * 8)
    vertices = np.zeros(across * down, VERTEX)
    column, row = np.tile(np.arange(across), down), np.repeat(np.arange(down), across)
    height = np.where(np.abs(raw["height"]) < 1e5, raw["height"], z)
    vertices["position"] = np.stack([x + column * UNIT, y + row * UNIT, height], 1)
    vertices["normal"], vertices["color"] = (0, 0, 1), 1
    vertices["uv"] = np.stack([column, row], 1) / 4
    faces = []
    for i in np.flatnonzero((tiles & 0x0F) != 0x0F).tolist():
        r, c = divmod(i, tiles_x)
        a = r * across + c
        faces += [a, a + 1, a + across, a + 1, a + across + 1, a + across]
    if not faces:
        return None
    # Old files keep the liquid's kind in each tile; newer ones name a LiquidType row on the group.
    shown = tiles[(tiles & 0x0F) != 0x0F]
    basic = int(shown[0] & 3) if kind in (0, 15) else (kind - 1) & 3 if kind < 21 else 0
    if kind in LAVA_KINDS:
        basic = 2
    return Mesh(
        vertices, [Batch({2: LAVA, 3: SLIME}.get(basic, WATER), 2, two_sided=True, indices=np.array(faces, "u4"))]
    )


def _terrain(ground: bytes, paint: bytes | None, out: list[Piece]) -> None:
    painted = [body for tag, body in chunks(paint) if tag == "MCNK"] if paint else []
    names = dict(chunks(paint)).get("MDID", b"") if paint else b""
    textures = np.frombuffer(names, "<u4")
    number = -1
    for tag, body in chunks(ground):
        if tag != "MCNK":
            continue
        number += 1
        flags = struct.unpack_from("<I", body)[0]
        north, west, base = struct.unpack_from("<3f", body, 0x68)
        parts: dict[str, bytes] = {}
        for name, part in chunks(body, 128):
            parts.setdefault(name, part)
        if "MCVT" not in parts:
            continue
        heights = np.frombuffer(parts["MCVT"], "<f4", 145)
        order = np.arange(145)
        row, column = np.divmod(order, 17)
        inner = column > 8
        r = row + np.where(inner, 0.5, 0)
        c = np.where(inner, column - 9 + 0.5, column)
        vertices = np.zeros(145, VERTEX)
        vertices["position"] = np.stack([north - r * UNIT, west - c * UNIT, base + heights], 1)
        vertices["uv"] = np.stack([c, r], 1) / 8
        normal = np.frombuffer(parts["MCNR"], "i1", 435).reshape(-1, 3) / 127 if "MCNR" in parts else (0, 0, 1)
        vertices["normal"] = normal
        vertices["color"] = 1
        if "MCCV" in parts:
            vertices["color"][:, :3] = np.frombuffer(parts["MCCV"], "u1", 580).reshape(-1, 4)[:, 2::-1] / 127
        holes = struct.unpack_from("<Q", body, 0x14)[0] if flags & 0x10000 else None
        coarse = struct.unpack_from("<H", body, 0x3C)[0]
        faces = []
        for y in range(8):
            for x in range(8):
                gone = holes >> (y * 8 + x) & 1 if holes is not None else coarse >> (y // 2 * 4 + x // 2) & 1
                if gone:
                    continue
                a = y * 17 + x
                m = a + 9
                faces += [m, a, a + 17, m, a + 17, a + 18, m, a + 18, a + 1, m, a + 1, a]
        if not faces:
            continue
        layers = _layers(painted[number], textures) if number < len(painted) else ()
        batch = Batch(0, 0, two_sided=True, indices=np.array(faces, "u4"), layers=layers)
        out.append(Piece(Mesh(vertices, [batch]), np.eye(4), "terrain"))


def _sea(ground: bytes, out: list[Piece]) -> None:
    """Outdoor water, one flat sheet per terrain chunk at its surface height."""
    water = dict(chunks(ground)).get("MH2O")
    if not water:
        return
    corners = [struct.unpack_from("<2f", body, 0x68) for tag, body in chunks(ground) if tag == "MCNK"]
    for number, (north, west) in enumerate(corners):
        at, layers, _ = struct.unpack_from("<3I", water, number * 12)
        for layer in range(layers):
            kind, _, low, _, x, y, width, height, shown, _ = struct.unpack_from("<2H2f4B2I", water, at + layer * 24)
            faces, spots = [], []
            for tile in range(width * height):
                if shown and not water[shown + tile // 8] >> tile % 8 & 1:
                    continue
                r, c = divmod(tile, width)
                n = len(spots)
                spots += [(r + y + dr, c + x + dc) for dr in (0, 1) for dc in (0, 1)]
                faces += [n, n + 1, n + 2, n + 1, n + 3, n + 2]
            if not faces:
                continue
            vertices = np.zeros(len(spots), VERTEX)
            r, c = np.array(spots, "f4").T
            vertices["position"] = np.stack([north - r * UNIT, west - c * UNIT, np.full(len(r), low)], 1)
            vertices["normal"], vertices["color"] = (0, 0, 1), 1
            surface = LAVA if kind in LAVA_KINDS else WATER
            out.append(
                Piece(
                    Mesh(vertices, [Batch(surface, 2, two_sided=True, indices=np.array(faces, "u4"))]),
                    np.eye(4),
                    "liquid",
                )
            )


def _layers(body: bytes, textures: np.ndarray) -> Layers:
    """The chunk's ground textures with how strongly each one shows, 64 x 64 across the chunk."""
    parts: dict[str, bytes] = dict(chunks(body))
    table = np.frombuffer(parts.get("MCLY", b""), "<u4").reshape(-1, 4)
    alpha = parts.get("MCAL", b"")
    out: list[tuple[int, np.ndarray | None]] = []
    for i, (texture, style, at, _) in enumerate(table.tolist()):
        if texture >= len(textures):
            continue
        fdid = int(textures[texture])
        if i == 0 or not style & 0x100:
            out.append((fdid, None))
            continue
        end = next((int(t[2]) for t in table[i + 1 :] if t[1] & 0x100), len(alpha))
        if style & 0x200:
            values, read = bytearray(), at
            while len(values) < 4096 and read < len(alpha):
                code = alpha[read]
                n = code & 0x7F
                if code & 0x80:
                    values += alpha[read + 1 : read + 2] * n
                    read += 2
                else:
                    values += alpha[read + 1 : read + 1 + n]
                    read += 1 + n
            mask = np.frombuffer(bytes(values[:4096]).ljust(4096, b"\0"), "u1")
        elif end - at >= 4096:
            mask = np.frombuffer(alpha, "u1", 4096, at)
        else:
            packed = np.frombuffer(alpha[at : at + 2048].ljust(2048, b"\0"), "u1")
            mask = np.stack([packed & 15, packed >> 4], 1).reshape(-1) * 17
        out.append((fdid, mask.reshape(64, 64)))
    return out
