import type { RotationGuide } from "./rotation-guides";

/** Physical-damage and tank class rotation guides for WoW Forever (Classic-based, patch 1.60.1), sourced from
 * current community guides. No Retail or Classic Era numbers; see each entry's `sources` for the pages used.
 * `priority` steps carry a `needs` list whenever they name a spell or proc a talent gives (checked against
 * wowsims/forever's talent tree data, ui/sim/talents/trees/*.json — not vanilla/Classic memory, since Forever's
 * trees differ). */
export const physical: RotationGuide[] = [
  {
    className: "hunter",
    role: "dps",
    tree: "Beast Mastery",
    priority: [
      { text: "Pre-pull: feed pet, mark the boss." },
      {
        needs: ["Summon Hawk"],
        text: "Open Aimed Shot then Summon Hawk x2 (never call hawks before the pull — each lives only 18s).",
      },
      {
        text: "Single target: Auto Shot (never cut a shot short by moving) > Aimed Shot on cooldown > Serpent Sting only on bosses that live its full 15s.",
      },
      {
        needs: ["Summon Hawk"],
        text: "Summon Hawk whenever under 2 hawks > Arcane Shot once both hawks are up. Summon Hawk and Arcane Shot share one 6s cooldown.",
      },
      { text: "AoE: Explosive Trap on the pack, Multi-Shot on cooldown, Volley only if it will not overcap mana." },
    ],
    spells: ["Auto Shot", "Summon Hawk", "Aimed Shot", "Arcane Shot", "Serpent Sting"],
    talents: [
      {
        name: "Bestial Discipline",
        why: "Mana, not damage, is BM's real ceiling at 60 — a full-uptime hawk/Arcane Shot loop runs a Hunter dry about halfway through a 3-minute boss without it.",
      },
      {
        name: "Bestial Wrath",
        why: "Main damage cooldown on a 2-minute cooldown, boosting the Hunter and pet together; line it up on every pull.",
      },
    ],
    gear: "Tame a fast-attacking pet for raid damage — Broken Tooth (Badlands, 1.0s) or The Rake (Mulgore, 1.2s); pet attack speed is a fixed taming trait, not a gear stat. Swap to a Furious Howl wolf only in a melee-heavy group.",
    sources: [
      {
        name: "conquestcapped — Beast Mastery Hunter Rotation",
        url: "https://conquestcapped.com/guides/wow-forever/wow-forever-beast-mastery-hunter-rotation",
      },
      {
        name: "timesaver.gg — Beast Mastery Hunter Rotation",
        url: "https://timesaver.gg/guides/wow-forever/hunter/beast-mastery/rotation",
      },
    ],
  },
  {
    className: "rogue",
    role: "dps",
    tree: "Combat",
    priority: [
      {
        text: "Keep Slice and Dice active while in melee. One opener: two Sinister Strikes, Shank, then Slice and Dice. Use Shank when it won’t cap Energy. Build with Sinister Strike and spend five points on Eviscerate only if Slice and Dice has time left.",
      },
      { needs: ["Blade Flurry"], text: "Use Blade Flurry for attack speed even on one target." },
    ],
    spells: ["Sinister Strike", "Shank", "Slice and Dice", "Eviscerate"],
    talents: [
      {
        name: "Aggression",
        why: "3/3 adds 30% to Sinister Strike and Eviscerate damage after the Dec 7 hotfix — the core single-target damage talent.",
      },
      {
        name: "Improved Slice and Dice",
        why: "Extends a 5-combo-point Slice and Dice to about 30s, so it is refreshed less often and costs less Energy over a fight.",
      },
      {
        name: "Flash of Steel",
        why: "5/5 makes Shank return 40 Energy on an 8s cooldown, the single biggest Energy source in the Forever Combat kit.",
      },
    ],
    gear: "Try Instant Poison on a slow main hand and Deadly Poison on a fast off hand. Check whether Deadly stays at five stacks.",
    sources: [
      {
        name: "Mobalytics: Combat Rogue PvE",
        url: "https://mobalytics.gg/wow-forever/classes/combat-rogue-pve-endgame-don-the-crown",
      },
      {
        name: "conquestcapped — Combat Rogue Rotation",
        url: "https://conquestcapped.com/guides/wow-forever/wow-forever-combat-rogue-rotation/",
      },
    ],
  },
  {
    className: "warrior",
    role: "dps",
    tree: "Fury",
    priority: [
      { text: "Pre-pull: Bloodrage a few seconds before the pull, stay in Berserker Stance." },
      { text: "Single target: Whirlwind on cooldown, even on one target." },
      { needs: ["Bloodthirst"], text: "Bloodthirst on cooldown, holding 30 Rage as it recharges." },
      {
        text: "Overpower when a dodge lights it up and Rage is under ~25 > Sunder Armor to 5 stacks if no one else keeps it > Heroic Strike with Rage to spare (~65+).",
      },
      {
        needs: ["Bloodthirst"],
        text: "Below 20% health, Execute slots in right after Whirlwind; once Bloodthirst outdamages Execute (roughly 2000+ Attack Power), keep Bloodthirst ahead of it.",
      },
    ],
    spells: ["Bloodthirst", "Whirlwind", "Overpower", "Heroic Strike", "Execute"],
    talents: [
      {
        name: "Improved Whirlwind",
        why: "Cuts Whirlwind's cooldown to 8s, turning it from a pure AoE button into a single-target core attack.",
      },
      {
        name: "Death Wish",
        why: "+20% Physical damage for 30s every 3 min at the cost of 5% more damage taken — the main offensive cooldown, best timed to cover the Execute phase.",
      },
      {
        name: "Dual Wield Specialization",
        why: "Raises off-hand Rage generation by 50%, which is why dual wield out-sustains two-handed Fury without a Windfury Totem in the group.",
      },
    ],
    gear: "Without a Shaman's Windfury Totem in the raid, two-handed Fury's Rage comes in unreliable spikes and loses more uptime than dual wield — default to dual wield unless Windfury Totem is covered.",
    sources: [
      {
        name: "conquestcapped — Fury Warrior Rotation",
        url: "https://conquestcapped.com/guides/wow-forever/wow-forever-fury-warrior-rotation",
      },
      {
        name: "Method.gg — Fury Warrior Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/fury-warrior/rotation-and-playstyle",
      },
    ],
  },
  {
    className: "warrior",
    role: "tank",
    tree: "Protection",
    priority: [
      { text: "Pre-pull: Bloodrage ~10s out." },
      {
        text: "Pre-pull: optionally Battle Stance → Retaliation → back to Defensive Stance for a threat lead (Tactical Mastery keeps 10 Rage through the swap).",
      },
      {
        text: "Single target: Shield Block right before the boss swings (off the GCD) > Revenge after a block/dodge/parry.",
      },
      { needs: ["Shield Slam"], text: "Shield Slam on its 6s cooldown." },
      {
        text: "Sunder Armor to 5 stacks, refresh before it expires > Thunder Clap / Demoralizing Shout under 5s remaining > filler Sunder Armor > Heroic Strike at ~40+ Rage.",
      },
      {
        needs: ["Shield Slam"],
        text: "On packs, lead with Thunder Clap every cooldown and tab Shield Slam/Revenge across targets.",
      },
    ],
    spells: ["Shield Slam", "Revenge", "Shield Block", "Sunder Armor", "Heroic Strike"],
    talents: [
      {
        name: "Improved Shield Wall",
        why: "Cuts Shield Wall's cooldown from 15 to 4 minutes, turning it from an occasional panic button into a per-pull defensive cooldown.",
      },
      {
        name: "Vanguard",
        why: "Lets you Charge straight from Defensive Stance, closing the gap on the pull without a stance swap that would cost most of your Bloodrage Rage.",
      },
      {
        name: "Shield Specialization",
        why: "Gives 5 Rage on every block, feeding the Shield Block → Revenge loop that generates most of this spec's threat.",
      },
    ],
    gear: "A shield is mandatory, not optional: Shield Specialization's Rage-on-block, Revenge's proc and Shield Slam's scaling with Block Value all depend on one. Rage from damage taken is normalized in Forever, so raw armor on gear does not shrink your Rage income.",
    sources: [
      {
        name: "conquestcapped — Protection Warrior Rotation",
        url: "https://conquestcapped.com/guides/wow-forever/wow-forever-protection-warrior-rotation",
      },
      {
        name: "Method.gg — Protection Warrior Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/protection-warrior/rotation-and-playstyle",
      },
    ],
  },
  {
    className: "druid",
    role: "dps",
    tree: "Feral Combat",
    priority: [
      { text: "Pre-pull: buff, shift to Cat Form at full mana, Prowl in behind the boss, open with Ravage." },
      {
        text: "Single target: Faerie Fire if missing > Ferocious Bite at 5 combo points with Rip at 3s+ remaining and 70+ Energy (40 with Clearcasting).",
      },
      { needs: ["Shifting Power"], text: "Shifting Power when at or under 55 Energy." },
      {
        text: "Shred on a Clearcasting proc > keep Rip up at 5 combo points (use at 4 rather than let it fall off) > keep Rake up, never recast over an existing one > Shred (Claw if you cannot get behind the target) to fill Energy. Always attack from behind — Shred/Ravage require it and it avoids frontal cleave/parry.",
      },
    ],
    spells: ["Shred", "Rake", "Rip", "Ferocious Bite", "Faerie Fire"],
    talents: [
      {
        name: "Predatory Discipline",
        why: "Ferocious Bite deals bonus damage for Energy held above its cost without spending it — the reason the priority waits for 70 Energy before biting.",
      },
      {
        name: "Natural Shapeshifter",
        why: "Lowers Shifting Power's mana cost; worth taking when mana, not Energy, is cutting a fight short.",
      },
    ],
    gear: "Wolfshead Helm adds 5 Energy to every Shifting Power cast and Howling Idol shortens its cooldown — the default cat idol for sustaining the Energy/mana loop through a full fight.",
    sources: [
      {
        name: "conquestcapped — Feral Druid Rotation",
        url: "https://conquestcapped.com/guides/wow-forever/wow-forever-feral-druid-rotation/",
      },
      {
        name: "Method.gg — Feral Druid DPS Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/feral-dps-druid/rotation-and-playstyle",
      },
    ],
  },
  {
    className: "druid",
    role: "tank",
    tree: "Feral Combat",
    priority: [
      {
        text: "Pre-pull: Enrage a few seconds before the pull (it drops base armor 16% while active, so time it before the hit lands, not mid-swing), queue Maul, Faerie Fire to open.",
      },
      { needs: ["Feral Charge"], text: "Or Feral Charge (Bear) to open." },
      { needs: ["Lacerate"], text: "Single target: refresh Lacerate at 5 stacks with 3s or less left." },
      { text: "Faerie Fire if the armor debuff is missing." },
      { needs: ["Primal Bite"], text: "Primal Bite whenever off cooldown." },
      { needs: ["Lacerate"], text: "Demoralizing Roar if missing > Lacerate as filler, building toward 5 stacks." },
      { text: "Maul above ~35 Rage (does not use the GCD)." },
      {
        needs: ["Lacerate"],
        text: "On 3+ targets, Demoralizing Roar and Swipe take priority over Lacerate.",
      },
    ],
    spells: ["Primal Bite", "Lacerate", "Faerie Fire", "Demoralizing Roar", "Maul"],
    talents: [
      {
        name: "Feral Charge",
        why: "Gap-closing opener used to reach ranged pulls quickly and queue Maul for snap threat on the first swing.",
      },
      {
        name: "Blood Frenzy",
        why: "Adds 5 Rage per crit, which matters most exactly when Rage is short — off-tanking, soft-hitting bosses, or the opening seconds of a pull.",
      },
    ],
    gear: "Enrage costs 16% base armor in Dire Bear Form while it lasts, so pop it right before the pull lands, not while already being hit; Greater Stoneshield Potion (2000 armor, 2 min) and Major Healing Potion share a cooldown with Mighty Rage Potion, so plan which one opens the pull.",
    sources: [
      {
        name: "conquestcapped — Feral Tank Druid Rotation",
        url: "https://conquestcapped.com/guides/wow-forever/wow-forever-feral-tank-druid-rotation/",
      },
      {
        name: "Method.gg — Feral Tank Druid Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/feral-tank-druid/rotation-and-playstyle",
      },
    ],
  },
  {
    className: "paladin",
    role: "tank",
    tree: "Protection",
    priority: [
      { text: "Pre-pull: Seal of Fury with a shield equipped, open with Judgement on the main target." },
      { needs: ["Holy Shield"], text: "Then Holy Shield as the pack reaches you." },
      { needs: ["Holy Shield"], text: "Single target: Holy Shield on cooldown (recast the instant it is up)." },
      { text: "Judgement on cooldown (does not consume the Seal) > Holy Strike on cooldown." },
      {
        text: "AoE: Consecration first every time it is ready, then the same priority, using Judgement to pull stragglers back off the healer.",
      },
    ],
    spells: ["Judgement", "Holy Shield", "Holy Strike", "Consecration"],
    talents: [
      {
        name: "Holy Shield",
        why: "The core of Protection's threat and mana: each block deals Holy damage/threat and, with Shield Specialization, returns mana.",
      },
      {
        name: "Shield Specialization",
        why: "Returns a slice of max mana on a block (at most every 3s) — the tank's main mana-sustain tool, so blocking uptime matters more than avoidance alone.",
      },
      {
        name: "Improved Righteous Fury",
        why: "Named by WoW Forever guides as one of the talents the Protection rotation needs to hold threat reliably.",
      },
    ],
    gear: "A shield is mandatory, not a choice — Seal of Fury's per-hit absorb, Holy Shield's block chance, and Shield Specialization's mana return all require one equipped at all times.",
    sources: [
      {
        name: "warcraftmaps — Protection Paladin Tank Rotation",
        url: "https://warcraftmaps.com/classes/paladin/protection/rotation",
      },
      {
        name: "Method.gg — Protection Paladin Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/protection-paladin/rotation-and-playstyle",
      },
    ],
  },
  {
    className: "paladin",
    role: "dps",
    tree: "Retribution",
    priority: [
      { text: "Pre-pull: racials/trinkets/potions on long fights." },
      {
        text: "Single target: Seal of the Crusader judged on a target that will live a few seconds.",
      },
      { needs: ["Seal of Command"], text: "Then switch to Seal of Command and keep it up." },
      {
        text: "Judgement on cooldown > Hammer of Wrath below 20% health > Holy Strike on cooldown (refreshes Judgement effects).",
      },
      {
        needs: ["Seal of Command", "Unsealed Wrath"],
        text: "Swap to Seal of Righteousness for one swing at 3 Unsealed Wrath stacks, then back to Seal of Command.",
      },
      { text: "Consecration only if AoE is needed and mana allows." },
    ],
    spells: ["Judgement", "Holy Strike", "Hammer of Wrath"],
    talents: [
      {
        name: "Seal of Command",
        why: "Adds Holy damage equal to 70% of weapon damage on every swing — the core damage talent, and the reason weapon damage outweighs weapon speed in the stat priority.",
      },
      {
        name: "Sanctified Judgement",
        why: "Returns 60% of the judged Seal's mana each Judgement, letting the rotation judge on every cooldown instead of holding back for mana.",
      },
      {
        name: "Vindication",
        why: "Lowers the target's Attack Power by 204 for 3 points — raid/tank utility worth keeping if no one else in the raid brings it.",
      },
    ],
    gear: "Equip the slowest two-hander available: Seal of Command's bonus Holy damage scales off weapon damage, not speed, so raw weapon damage is the top stat priority ahead of hit-to-8% and expertise-to-about-6.5%.",
    sources: [
      {
        name: "foreverspec.com — Retribution Paladin",
        url: "https://foreverspec.com/classes/paladin/retribution",
      },
      {
        name: "thewowdb.com — Retribution Paladin Rotation and Cooldowns",
        url: "https://thewowdb.com/wow-forever/classes/paladin/retribution/rotation",
      },
    ],
  },
  {
    className: "shaman",
    role: "dps",
    tree: "Enhancement",
    priority: [
      {
        text: "Pre-pull: drop Windfury/Strength of Earth/Mana Spring/Magma totems (or Call of the Elements), open with Flame Shock.",
      },
      {
        text: "Single target: keep Magma Totem up near the boss > keep Flame Shock on the target (refresh roughly every 4th shock).",
      },
      { needs: ["Stormstrike"], text: "Stormstrike every time it is ready." },
      {
        needs: ["Maelstrom Weapon"],
        text: "Lightning Bolt the instant you hit 5 Maelstrom Weapon stacks (never hold at 5).",
      },
      { text: "Earth Shock on the shock cooldown." },
      { needs: ["Stormstrike"], text: "Ideally right after Stormstrike for its +20% bonus." },
      {
        text: "Fire Nova as filler. Never hard-cast a spell while already swinging in melee — it resets the swing timer.",
      },
    ],
    spells: ["Stormstrike", "Earth Shock", "Flame Shock", "Lightning Bolt", "Fire Nova"],
    talents: [
      {
        name: "Improved Stormstrike",
        why: "Gives 50% mana regeneration while casting for 15s after each Stormstrike — keep Stormstrike on cooldown and the buff never drops, solving most of the spec's mana problem.",
      },
      {
        name: "Maelstrom Weapon",
        why: "Since the Dec 7 hotfix, each point adds 3% damage per stack to the instant Lightning Bolt it enables — the 5-stack bolt is a meaningfully bigger hit than before, reinforcing spending stacks immediately.",
      },
      {
        name: "Shamanistic Focus",
        why: "Cuts shock and Lightning Shield costs by 45%, the main mana-sustain lever alongside Improved Stormstrike.",
      },
    ],
    gear: "Put Windfury Weapon on the main-hand two-hander and keep Windfury Totem up at the same time — the totem's attacks respect armor but still account for roughly 4% of logged damage per dungeon parses, on top of stacking with the weapon imbue.",
    sources: [
      {
        name: "conquestcapped — Enhancement Shaman Rotation",
        url: "https://conquestcapped.com/guides/wow-forever/wow-forever-enhancement-shaman-rotation",
      },
    ],
  },
  {
    className: "shaman",
    role: "tank",
    tree: "Enhancement",
    priority: [
      { text: "Dungeon-only role: no taunt, no defensive cooldown." },
      {
        needs: ["Spirit Weapons"],
        text: "Keep Rockbiter Weapon on at all times: Spirit Weapons swings from -30% to +30% threat with it.",
      },
      {
        needs: ["Stormstrike"],
        text: "Single target: Stormstrike then Earth Shock as the threat burst (Earth Shock also doubles as the interrupt).",
      },
      {
        text: "On packs: drop the Fire totem in the middle and spam Fire Nova, which has no target cap, while Lightning Shield adds passive threat from everything that hits you.",
      },
    ],
    spells: ["Stormstrike", "Earth Shock", "Fire Nova"],
    talents: [
      {
        name: "Spirit Weapons",
        why: "The defining talent of the role: +30% threat with Rockbiter Weapon active, -30% without it, plus a chance to parry.",
      },
      {
        name: "Improved Stormstrike",
        why: "Every dodge or parry resets Stormstrike's cooldown, and each cast sustains mana regeneration while casting for 15s.",
      },
      {
        name: "Anticipation",
        why: "+6% dodge chance — meaningful survivability given this role has no defensive cooldown to fall back on.",
      },
    ],
    gear: "Rockbiter Weapon must stay on the weapon for the whole pull: it is the single buff that decides whether Spirit Weapons adds or subtracts 30% of all your threat, more consequential than any armor or stat upgrade for this role.",
    sources: [
      {
        name: "conquestcapped — WoW Forever Shaman Tank Guide",
        url: "https://conquestcapped.com/guides/wow-forever/wow-forever-shaman-tank",
      },
      {
        name: "timesaver.gg — WoW Forever Shaman Tank Guide",
        url: "https://timesaver.gg/guides/wow-forever/shaman/tank",
      },
    ],
  },
  {
    className: "hunter",
    role: "dps",
    tree: "Marksmanship",
    priority: [
      { text: "Pre-pull: pet." },
      { needs: ["Lone Wolf"], text: "Or Lone Wolf instead of a pet." },
      {
        needs: ["Improved Tracking"],
        text: "Pre-pull: the tracking that matches the pull, for Improved Tracking's 5%.",
      },
      { text: "Pre-pull: Hunter's Mark, then Rapid Fire + racial." },
      {
        needs: ["Sniper Shot"],
        text: "Pre-pull: start Sniper Shot from range as the tank pulls so its cast finishes before the boss arrives.",
      },
      {
        text: "Single target: Auto Shot (never cut short) > Aimed Shot on cooldown (shares a cooldown with Multi-Shot) > Arcane Shot on cooldown (press Aimed Shot first when both are ready — Arcane Shot was cut about 30%) > Serpent Sting only on bosses living the full 15s.",
      },
      {
        needs: ["Sniper Shot"],
        text: "Sniper Shot whenever you can stand still 4s, always during Rapid Fire (~3s cast).",
      },
    ],
    spells: ["Auto Shot", "Aimed Shot", "Arcane Shot", "Serpent Sting", "Sniper Shot"],
    talents: [
      {
        name: "Efficiency",
        why: "Marksmanship has no Aspect of the Viper in Forever, so mana-cost reduction talents are mandatory to sustain a full shot rotation on a long fight.",
      },
      {
        name: "Rapid Recuperation",
        why: "A landed Serpent Sting lets mana regeneration continue at 50% (100% on a Rapid Killing proc) while casting for 15s — the spec's main mana-sustain tool.",
      },
      {
        name: "Lone Wolf",
        why: "Gives 15% more personal damage with no pet to feed or position, the default choice for raids after the December hotfix lowered it from 20% but removed the pet-upkeep tradeoff.",
      },
    ],
    gear: "Wear Intellect pieces where available — Careful Aim converts Intellect into both Attack Power and mana, so it pays double for a spec whose main constraint is running out of mana mid-fight.",
    sources: [
      {
        name: "conquestcapped — Marksmanship Hunter Rotation",
        url: "https://conquestcapped.com/guides/wow-forever/wow-forever-marksmanship-hunter-rotation",
      },
      {
        name: "Method.gg — Marksmanship Hunter Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/marksmanship-hunter/rotation-and-playstyle",
      },
    ],
  },
  {
    className: "hunter",
    role: "dps",
    tree: "Survival",
    priority: [
      { text: "Pre-pull: Hunter's Mark, feed the pet, correct tracking for the pull's creature type." },
      {
        text: "Two builds trade difficulty for damage: Ranged/Melee Weaving steps in and out of melee for more damage but more movement; Full Melee stays in range and plays easier for less damage. Both open with pet in, Rapid Fire + racial, Aimed Shot, Multi-Shot, then Raptor Strike on cooldown.",
      },
      { needs: ["Strider Kick"], text: "Strider Kick on cooldown alongside Raptor Strike." },
      {
        needs: ["Expose Prey"],
        text: "Mongoose Bite the instant Expose Prey procs. It does not stack, so a second proc before you use it is wasted.",
      },
      { text: "Explosive Trap on packs or Immolation Trap on one target." },
    ],
    spells: ["Aimed Shot", "Multi-Shot", "Raptor Strike", "Mongoose Bite", "Immolation Trap"],
    talents: [
      {
        name: "Improved Tracking",
        why: "Only pays off when the active tracking type matches the mob's race or species for 5% extra damage — switch it per pull or the talent point does nothing.",
      },
      {
        name: "Expose Prey",
        why: "Procs a non-stacking damage window off auto attacks that must be spent on Mongoose Bite immediately, since another proc before you use it is lost.",
      },
    ],
    gear: "Tame a boar early — its Charge builds strong initial aggro, it is tanky and eats almost anything you feed it; switch to a Tallstrider for its armor-reducing Dust Cloud once endgame mobs carry real armor.",
    sources: [
      {
        name: "Method.gg — Survival Hunter Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/survival-hunter/rotation-and-playstyle",
      },
      {
        name: "thewowdb.com — Survival Hunter Rotation and Cooldowns",
        url: "https://thewowdb.com/wow-forever/classes/hunter/survival/rotation",
      },
    ],
  },
  {
    className: "rogue",
    role: "dps",
    tree: "Subtlety",
    priority: [
      {
        text: "A PvP-leaning spec in Forever — community guides call it a secondary raid pick, but it is playable for DPS. Pre-pull: Deadly Poison V and Instant Poison VI on daggers.",
      },
      { needs: ["Premeditation"], text: "Opener: Premeditation, Slice and Dice, Vanish into Garrote, Shank." },
      { needs: ["Hemorrhage"], text: "Hemorrhage, Rupture to finish the opener." },
      {
        text: "Rotation: keep Slice and Dice up with as few combo points as possible > keep Rupture up, applying it at 3 combo points > Shank whenever it is up without overcapping Energy.",
      },
      {
        needs: ["Hemorrhage"],
        text: "Hemorrhage as the main combo-point builder > spend excess points on Eviscerate.",
      },
    ],
    spells: ["Hemorrhage", "Shank", "Slice and Dice", "Rupture", "Eviscerate"],
    talents: [
      {
        name: "Opportunity",
        why: "Adds 20% damage to Backstab, Garrote and Ambush — the core damage talent behind the spec's opener and builders.",
      },
      {
        name: "Serrated Blades",
        why: "9% armor ignored plus 30% more Rupture damage, the main source of sustained bleed damage outside the opener.",
      },
      {
        name: "Ruthlessness",
        why: "A finisher has a 60% chance to leave one combo point on the target, so the next build cycle often starts at 1 instead of 0.",
      },
    ],
    gear: "Use a dagger in the main hand — Hemorrhage hits for 210% weapon damage with a dagger versus 145% with any other weapon, a direct weapon-type requirement, not just a stat preference.",
    sources: [
      {
        name: "Method.gg — Subtlety Rogue Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/subtlety-rogue/rotation-and-playstyle",
      },
      {
        name: "foreverspec.com — Subtlety Rogue",
        url: "https://foreverspec.com/classes/rogue/subtlety",
      },
    ],
  },
  {
    className: "rogue",
    role: "dps",
    tree: "Assassination",
    priority: [
      { text: "Pre-pull: full Energy in Stealth. Opener: Garrote from Stealth behind the target." },
      { needs: ["Venom"], text: "Shank to open the Venom window." },
      {
        needs: ["Mutilate"],
        text: "Mutilate to 2 combo points, Slice and Dice, then Mutilate to 4-5 and start the priority.",
      },
      {
        text: "Single target: keep Slice and Dice up or about to expire > Shank off cooldown unless Energy is nearly full > Eviscerate at 4-5 combo points.",
      },
      {
        needs: ["Mutilate"],
        text: "Mutilate at 0-3 combo points (never at 4 — it awards 2 points and wastes them against the 5-point cap).",
      },
    ],
    spells: ["Mutilate", "Shank", "Slice and Dice", "Eviscerate"],
    talents: [
      {
        name: "Venom",
        why: "Shank opens a 6s window of 30% stronger Poisons and a higher chance to apply them, so Mutilates should land inside that window whenever possible.",
      },
      {
        name: "Seal Fate",
        why: "A critical Mutilate awards 3 combo points instead of 2, accelerating the build-to-finisher cycle.",
      },
      {
        name: "Ruthlessness",
        why: "Gives finishers a chance to leave a combo point behind, smoothing the next cycle's builder count.",
      },
    ],
    gear: "Dual-wield daggers coated with Deadly Poison V (main hand) and Instant Poison VI (off-hand) — Forever poisons scale with Attack Power, can crit, and last 30 minutes, so refresh them between pulls, not mid-fight.",
    sources: [
      {
        name: "conquestcapped — Assassination Rogue Rotation",
        url: "https://conquestcapped.com/guides/wow-forever/wow-forever-assassination-rogue-rotation",
      },
    ],
  },
  {
    className: "warrior",
    role: "dps",
    tree: "Arms",
    priority: [
      {
        text: "Pre-pull: pool Rage on the last trash pack before a boss, Bloodrage a few seconds before the pull, Charge to open when it is available.",
      },
      {
        text: "Single target: Rend when missing (refreshing early throws away the remaining bleed) > Overpower whenever it lights up.",
      },
      { needs: ["Mortal Strike"], text: "Mortal Strike on cooldown, holding 30 Rage as it recharges." },
      { needs: ["Spearing Strike"], text: "Spearing Strike on cooldown (generates Rage instead of costing it)." },
      {
        text: "Slam as a cooldown-free filler > Sunder Armor to 5 stacks if uncovered > Heroic Strike only with Rage left over.",
      },
      {
        needs: ["Mortal Strike"],
        text: "Below 20% health, Execute slots in after Overpower and Mortal Strike and Heroic Strike stops.",
      },
    ],
    spells: ["Rend", "Mortal Strike", "Overpower", "Slam", "Execute"],
    talents: [
      {
        name: "Improved Slam",
        why: "Cuts Slam's cooldown to 10s and removes its swing-timer delay, turning it from a damage loss into a free filler hit between Mortal Strikes.",
      },
      {
        name: "Improved Tactical Mastery",
        why: "Retain more Rage when switching to Berserker Stance for Whirlwind or an interrupt.",
      },
      {
        name: "Improved Bloodrage",
        why: "Adds 50% more Rage from Bloodrage, the main tool for a spec that starts every fight Rage-starved.",
      },
    ],
    gear: "Equip one slow two-hander — Mortal Strike's 150% weapon-damage scaling and the big Rage chunks a slow weapon brings in both favor it over fast weapons; keep a one-hander and shield in bags, since Shield Wall and Retaliation run on separate cooldowns from Recklessness.",
    sources: [
      {
        name: "conquestcapped — Arms Warrior Rotation",
        url: "https://conquestcapped.com/guides/wow-forever/wow-forever-arms-warrior-rotation/",
      },
      {
        name: "Method.gg — Arms Warrior Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/arms-warrior/rotation-and-playstyle",
      },
    ],
  },
];
