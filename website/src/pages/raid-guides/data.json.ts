// Static `/raid-guides/data.json`: every raid guide's bosses and abilities, trimmed to what a consumer outside
// Astro needs to match a pull's encounter and damage sources to a guide (shared contract, local://pull-review-contract.md),
// plus each raid's calibrated floor maps for the pull review replay ("Raid maps" in the contract). Built once at
// build time from the same `RAID_GUIDES` the guide pages render, so it can never drift from them.
import { getImage } from "astro:assets";
import type { APIRoute } from "astro";
import { floorImage, GUIDES, isMapped, MAP_HEIGHT, MAP_WIDTH, stopId } from "../../data/dungeons";
import { RAID_GUIDES } from "../../data/raids";

export const prerender = true;

// Pull reviews and the Discord coach consume each role's advice as plain text.
function roleText(advice: string | string[]): string {
  return Array.isArray(advice) ? advice.join(" ") : advice;
}

export const GET: APIRoute = async () => {
  const raids = await Promise.all(
    RAID_GUIDES.map(async (guide) => ({
      slug: guide.slug,
      name: guide.name,
      bosses: guide.stops
        .filter((stop) => stop.kind === "boss")
        .map((stop) => ({
          name: stop.name,
          aliases: stop.aliases ?? [],
          npc_id: stop.npc_id,
          model_id: stop.model_id,
          anchor: stopId(stop),
          url: `/raid-guides/${guide.slug}/#${stopId(stop)}`,
          kill_targets: stop.kill_targets ?? null,
          abilities: stop.abilities.map((ability) => ({
            name: ability.name,
            spell_id: ability.spell_id,
            what: ability.what,
            answer: ability.answer,
            front: ability.front ?? false,
          })),
          tank: roleText(stop.tank),
          healer: roleText(stop.healer),
          dps: roleText(stop.dps),
          kicks_cc: stop.kicks_cc,
        })),
      floors: await Promise.all(
        guide.floors
          .map((floor, i) => ({ floor, i }))
          .filter(({ floor }) => floor.ui_map_id != null && floor.world_bounds != null)
          .map(async ({ floor, i }) => {
            const image = floorImage(guide, floor);
            const [webp, avif] = await Promise.all([
              getImage({ src: image, format: "webp", quality: 72 }),
              getImage({ src: image, format: "avif", quality: 55 }),
            ]);
            return {
              floor: i,
              ui_map_id: floor.ui_map_id!,
              world_bounds: floor.world_bounds!,
              width: image.width,
              height: image.height,
              webp: webp.src,
              avif: avif.src,
            };
          }),
      ),
    })),
  );

  // Guide pins supply approximate room context, separately from calibrated world rectangles.
  const arenas = [...RAID_GUIDES, ...GUIDES].flatMap((guide) =>
    guide.floors.flatMap((floor, i) => {
      const bosses = guide.stops
        .filter(isMapped)
        .filter((s) => s.kind === "boss" && s.floor === i)
        .map((s) => ({
          names: [s.name, ...(s.aliases ?? [])],
          npc: s.npc_id,
          x: s.x / MAP_WIDTH,
          y: s.y / MAP_HEIGHT,
        }));
      if (!bosses.length) return [];
      return [
        {
          title: floor.title,
          src: floorImage(guide, floor).src,
          credit: floor.credit,
          mapId: floor.ui_map_id,
          bosses,
        },
      ];
    }),
  );

  return new Response(JSON.stringify({ raids, arenas }), {
    status: 200,
    headers: { "content-type": "application/json" },
  });
};
