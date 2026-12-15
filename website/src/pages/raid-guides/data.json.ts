// Static `/raid-guides/data.json`: every raid guide's bosses and abilities, trimmed to what a consumer outside
// Astro needs to match a pull's encounter and damage sources to a guide (shared contract, local://pull-review-contract.md),
// plus each raid's calibrated floor maps for the pull review replay ("Raid maps" in the contract). Built once at
// build time from the same `RAID_GUIDES` the guide pages render, so it can never drift from them.
import { getImage } from "astro:assets";
import type { APIRoute } from "astro";
import { floorImage, stopId } from "../../data/dungeons";
import { RAID_GUIDES } from "../../data/raids";

export const prerender = true;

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
          tank: stop.tank,
          healer: stop.healer,
          dps: stop.dps,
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

  return new Response(JSON.stringify({ raids }), {
    status: 200,
    headers: { "content-type": "application/json" },
  });
};
