"""Draw a piece of a dungeon from straight above, lit and textured, with everything over head height cut away."""

from __future__ import annotations

import io
import struct
from typing import TYPE_CHECKING

import moderngl
import numpy as np
from PIL import Image
from scene import LAVA, SLIME, VERTEX, WATER

if TYPE_CHECKING:
    from casc import Casc
    from scene import Batch, Layers, Mesh, Piece

VOID = (0.035, 0.045, 0.07)
LIQUIDS = {WATER: (0.10, 0.27, 0.36, 0.58), LAVA: (0.95, 0.33, 0.06, 0.96), SLIME: (0.24, 0.42, 0.10, 0.85)}

VERTEX_SHADER = """
#version 330
uniform mat4 place; uniform vec4 window; uniform vec2 depth;
in vec3 position; in vec3 normal; in vec2 uv; in vec4 color;
out vec3 world; out vec3 facing; out vec2 at; out vec4 tint;
void main() {
  vec4 p = place * vec4(position, 1.0);
  world = p.xyz; facing = mat3(place) * normal; at = uv; tint = color;
  // The map's left edge is the most westerly (+y), its top the most northerly (+x).
  gl_Position = vec4((window.z - p.y) / (window.z - window.w) * 2.0 - 1.0,
                     (p.x - window.y) / (window.x - window.y) * 2.0 - 1.0,
                     (depth.x - p.z) / (depth.x - depth.y) * 2.0 - 1.0, 1.0);
}
"""

FRAGMENT_SHADER = """
#version 330
uniform sampler2D image; uniform vec4 liquid; uniform float cutoff; uniform float ceiling; uniform float lowest;
uniform float ground;
uniform bool oneSided; uniform bool lit; uniform bool solid;
in vec3 world; in vec3 facing; in vec2 at; in vec4 tint;
out vec4 result;
void main() {
  if (world.z > ceiling || world.z < lowest || (oneSided && !gl_FrontFacing)) discard;
  vec4 paint = liquid.a > 0.0 ? liquid : texture(image, at);
  if (paint.a < cutoff) discard;
  vec3 n = normalize(facing);
  float sun = 0.62 + 0.55 * max(dot(n, normalize(vec3(0.35, 0.45, 0.82))), 0.0);
  // Baked indoor light is dim in places players see by torch; lift it so the floor always reads.
  vec3 light = tint.a > 0.5 ? tint.rgb * sun : (0.55 + 0.9 * clamp(tint.rgb, 0.0, 1.0)) * (0.55 + 0.45 * max(n.z, 0.0));
  if (!lit) light = vec3(1.0);
  // Ledges stand out from the floor and pits fall away from it.
  float rise = world.z - ground;
  light *= rise < 0.0 ? max(0.42, 1.0 + rise * 0.022) : 1.0 + min(rise, 12.0) * 0.006;
  result = vec4(pow(max(paint.rgb * light, 0.0), vec3(0.88)) * 1.12, solid ? 1.0 : paint.a);
}
"""


class Renderer:
    def __init__(self, casc: Casc, ground_size: int = 512) -> None:
        self.casc = casc
        self.ground_size = ground_size
        self.gl = moderngl.create_standalone_context()
        self.program = self.gl.program(vertex_shader=VERTEX_SHADER, fragment_shader=FRAGMENT_SHADER)
        self.textures: dict[int, moderngl.Texture] = {}
        self.meshes: dict[int, tuple] = {}
        self.grounds: dict[int, moderngl.Texture] = {}
        self.targets: dict[tuple[int, int], tuple] = {}

    def forget(self) -> None:
        """Free one dungeon's graphics memory before the next."""
        for buffer, drawn in self.meshes.values():
            buffer.release()
            for _, index, array in drawn:
                array.release()
                index.release()
        for texture in (*self.textures.values(), *self.grounds.values()):
            texture.release()
        self.meshes, self.textures, self.grounds = {}, {}, {}

    def picture(self, fdid: int) -> Image.Image | None:
        data = self.casc.read(fdid)
        if not data:
            return None
        try:
            # Pillow reads BLP files in Python; its compiled DDS decoder takes the same blocks far faster.
            packing, _, alpha, _, width, height = struct.unpack_from("<4B2I", data, 8)
            if data[:4] == b"BLP2" and packing == 2:
                at, size = struct.unpack_from("<I", data, 20)[0], struct.unpack_from("<I", data, 84)[0]
                kind = {0: (1, "DXT1"), 1: (2, "DXT3"), 7: (3, "DXT5")}[alpha]
                return Image.frombytes("RGBA", (width, height), data[at : at + size], "bcn", *kind)
            return Image.open(io.BytesIO(data)).convert("RGBA")
        except OSError, ValueError, KeyError, NotImplementedError:
            return None

    def _upload(self, image: Image.Image) -> moderngl.Texture:
        texture = self.gl.texture(image.size, 4, image.tobytes())
        texture.build_mipmaps()
        texture.anisotropy = 8
        return texture

    def texture(self, fdid: int) -> moderngl.Texture:
        if fdid not in self.textures:
            self.textures[fdid] = self._upload(self.picture(fdid) or Image.new("RGBA", (4, 4), (112, 104, 96, 255)))
        return self.textures[fdid]

    def ground(self, layers: Layers) -> moderngl.Texture:
        """Bake one terrain chunk's painted layers into a single texture."""
        key = id(layers)
        if key not in self.grounds:
            size = self.ground_size
            out = np.full((size, size, 3), 90, "f4")
            for fdid, mask in layers:
                image = self.picture(fdid)
                if not image:
                    continue
                # Ground textures repeat four times across a chunk.
                tile = np.asarray(image.convert("RGB").resize((size // 4, size // 4), Image.Resampling.BOX), "f4")
                paint = np.tile(tile, (4, 4, 1))
                if mask is None:
                    out = paint
                else:
                    weight = np.asarray(Image.fromarray(mask).resize((size, size), Image.Resampling.BILINEAR), "f4")
                    out += (paint - out) * (weight / 255)[:, :, None]
            rgba = np.dstack([out.clip(0, 255), np.full((size, size), 255)]).astype("u1")
            texture = self._upload(Image.fromarray(rgba, "RGBA"))
            texture.repeat_x = texture.repeat_y = False
            self.grounds[key] = texture
        return self.grounds[key]

    def mesh(self, mesh: Mesh) -> list[tuple[Batch, moderngl.Buffer, moderngl.VertexArray]]:
        if id(mesh) not in self.meshes:
            assert mesh.vertices.dtype == VERTEX
            buffer = self.gl.buffer(mesh.vertices.tobytes())
            drawn = []
            for batch in mesh.batches:
                if not len(batch.indices):
                    continue
                index = self.gl.buffer(batch.indices.astype("u4").tobytes())
                layout = [(buffer, "3f 3f 2f 4f", "position", "normal", "uv", "color")]
                drawn.append((batch, index, self.gl.vertex_array(self.program, layout, index)))
            self.meshes[id(mesh)] = buffer, drawn
        return self.meshes[id(mesh)][1]

    def draw(
        self,
        pieces: list[Piece],
        window: tuple[float, float, float, float],
        ground: float,
        heights: tuple[float, float],
        size: tuple[int, int],
        *,
        supersample: int = 3,
    ) -> Image.Image:
        """`window` is (north, south, west, east) in world yards; `heights` the lowest and highest kept."""
        lowest, ceiling = heights
        north, south, west, east = window
        shape = size[0] * supersample, size[1] * supersample
        if shape not in self.targets:
            target = self.gl.framebuffer([self.gl.texture(shape, 4)], self.gl.depth_renderbuffer(shape))
            self.targets[shape] = target, None
        target = self.targets[shape][0]
        target.use()
        # Alpha records where solid ground was drawn, so water can't spill past the walls that hold it.
        target.clear(*VOID, 0.0)
        near = [
            piece
            for piece in pieces
            if piece.low[0] < north
            and piece.high[0] > south
            and piece.low[1] < west
            and piece.high[1] > east
            and piece.low[2] < ceiling
            and piece.high[2] > lowest
        ]
        if not near:
            raise ValueError(window, heights)  # nothing there to draw
        bottom = min(piece.low[2] for piece in near) - 5
        program = self.program
        program["window"].value = (north, south, west, east)
        program["depth"].value = (ceiling + 5, bottom)
        program["ceiling"].value = ceiling
        program["lowest"].value = lowest
        program["ground"].value = ground
        self.gl.enable(moderngl.DEPTH_TEST)
        for see_through in (False, True):
            if see_through:
                self.gl.enable(moderngl.BLEND)
                self.gl.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA, moderngl.ZERO, moderngl.ONE
                target.depth_mask = False
            for piece in near:
                program["place"].write(piece.matrix.T.astype("f4").tobytes())
                for batch, _, array in self.mesh(piece.mesh):
                    if (batch.blend == 2) != see_through:
                        continue
                    if batch.texture < 0:
                        program["liquid"].value = LIQUIDS[batch.texture]
                    else:
                        program["liquid"].value = (0, 0, 0, 0)
                        (self.ground(batch.layers) if batch.layers else self.texture(batch.texture)).use(0)
                    program["lit"].value = batch.texture != LAVA
                    program["cutoff"].value = {0: 0.0, 1: 0.5, 2: 0.02}[batch.blend]
                    program["oneSided"].value = not batch.two_sided
                    program["solid"].value = not see_through
                    array.render()
            if see_through:
                self.gl.disable(moderngl.BLEND)
                target.depth_mask = True
        image = Image.frombytes("RGBA", shape, target.read(components=4))
        background = Image.new("RGBA", shape, (*(round(v * 255) for v in VOID), 255))
        image = Image.alpha_composite(background, image).convert("RGB")
        return image.transpose(Image.Transpose.FLIP_TOP_BOTTOM).resize(size, Image.Resampling.LANCZOS)


def surfaces(pieces: list[Piece], x: float, y: float, *, props: bool = False) -> list[tuple[float, int | None]]:
    """Heights a player could stand at over one point, highest first, with the building piece each belongs to."""
    found = []
    for piece in pieces:
        if piece.kind == "liquid" or (piece.kind == "prop" and not props):
            continue
        if not (piece.low[0] <= x <= piece.high[0] and piece.low[1] <= y <= piece.high[1]):
            continue
        position = piece.mesh.vertices["position"]
        world = position @ piece.matrix[:3, :3].T + piece.matrix[:3, 3]
        faces = np.concatenate([batch.indices for batch in piece.mesh.batches]).reshape(-1, 3)
        a, b, c = (world[faces[:, i]] for i in range(3))
        area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
        with np.errstate(divide="ignore", invalid="ignore"):
            u = ((x - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (y - a[:, 1])) / area
            v = ((b[:, 0] - a[:, 0]) * (y - a[:, 1]) - (x - a[:, 0]) * (b[:, 1] - a[:, 1])) / area
            slope = area / np.linalg.norm(np.cross(b - a, c - a), axis=1).clip(1e-9)
            hit = (u >= 0) & (v >= 0) & (u + v <= 1) & (slope > 0.6)
        height = a[hit, 2] + u[hit] * (b[hit, 2] - a[hit, 2]) + v[hit] * (c[hit, 2] - a[hit, 2])
        found += [(float(z), piece.group) for z in height]
    return sorted(found, reverse=True, key=lambda s: s[0])
