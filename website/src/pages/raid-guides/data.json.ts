// Static `/raid-guides/data.json`: every raid guide's bosses and abilities, trimmed to what a consumer outside
// Astro needs to match a pull's encounter and damage sources to a guide (shared contract, local://pull-review-contract.md).
// Built once at build time from the same `RAID_GUIDES` the guide pages render, so it can never drift from them.
import type { APIRoute } from "astro";
import { stopId } from "../../data/dungeons";
import { RAID_GUIDES } from "../../data/raids";

export const prerender = true;

export const GET: APIRoute = () => {
  const raids = RAID_GUIDES.map((guide) => ({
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
        abilities: stop.abilities.map((ability) => ({
          name: ability.name,
          spell_id: ability.spell_id,
          what: ability.what,
          answer: ability.answer,
        })),
        tank: stop.tank,
        healer: stop.healer,
        dps: stop.dps,
        kicks_cc: stop.kicks_cc,
      })),
  }));

  return new Response(JSON.stringify({ raids }), {
    status: 200,
    headers: { "content-type": "application/json" },
  });
};
