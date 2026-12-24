// Evidence-backed rotation/talent/gear guides for WoW Forever's caster DPS and healer specs, for the per-player
// inline advice on a pull review page. Sourced from Method's WoW Forever class guides (method.gg) and cross-checked
// against the WoW Forever talent tree overview (wow-forever.gg) for Battle.net tree names. `priority` steps carry a
// `needs` list whenever they name a spell or proc a talent gives (checked against wowsims/forever's talent tree data,
// ui/sim/talents/trees/*.json — not vanilla/Classic memory, since Forever's trees differ).
import type { RotationGuide } from "./rotation-guides";

export const casters: RotationGuide[] = [
  {
    className: "mage",
    role: "dps",
    tree: "Fire",
    priority: [
      { text: "Maintain 5 stacks of Fire Vulnerability with Scorch." },
      { needs: ["Arcane Blast"], text: "Keep 1+ stack of Arcane Blast up." },
      { needs: ["Pyroblast", "Heating Up"], text: "Dump 3 stacks of Heating Up into Pyroblast." },
      { text: "Weave Fire Blast on cooldown, fill with Fireball." },
      { needs: ["Missile Barrage"], text: "Cast Arcane Missiles on Missile Barrage procs." },
    ],
    spells: ["Scorch", "Arcane Blast", "Pyroblast", "Fire Blast", "Arcane Missiles", "Fireball"],
    talents: [
      {
        name: "Heating Up",
        why: "Non-periodic crits cut your next Pyroblast's cast time by 25%, up to 3 stacks.",
      },
      {
        name: "Critical Mass",
        why: "The tree's main crit source, and Ignite/Heating Up both depend on crit chance.",
      },
      {
        name: "Ignite",
        why: "Adds a DoT to Fire crits that applies per-Mage, so all of the value is yours.",
      },
    ],
    gear: "Hit to the 17% raid-boss cap first, then Spell Damage > Crit > Haste > Spell Piercing > Intellect > Spirit > Stamina (Method's stat priority); missed casts cost you Heating Up stacks as much as raw DPS.",
    sources: [
      {
        name: "Mobalytics: Fire Mage",
        url: "https://mobalytics.gg/wow-forever/classes/fire-mage-guide",
      },
      {
        name: "Method: Fire Mage Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/fire-mage/rotation-and-playstyle",
      },
      {
        name: "Method: Fire Mage Talents & Builds",
        url: "https://www.method.gg/wow-forever/class-guides/fire-mage/talents",
      },
      {
        name: "Method: Fire Mage BIS Gear & Stats",
        url: "https://www.method.gg/wow-forever/class-guides/fire-mage/bis-gear-and-stats",
      },
    ],
  },
  {
    className: "mage",
    role: "dps",
    tree: "Frost",
    priority: [
      { needs: ["Ice Barrier"], text: "Keep Ice Barrier up." },
      { needs: ["Ice Lance", "Fingers of Frost"], text: "Spend Fingers of Frost procs on Ice Lance." },
      { needs: ["Winter's Chill"], text: "Cast Cone of Cold at 5 stacks of Winter's Chill." },
      { text: "Fill with Frostbolt." },
      {
        needs: ["Incineration", "Missile Barrage"],
        text: "Cast Arcane Missiles on Missile Barrage procs before Frostbolt, instead of Cone of Cold.",
      },
    ],
    spells: ["Ice Lance", "Cone of Cold", "Frostbolt"],
    talents: [
      {
        name: "Fingers of Frost",
        why: "Treats your next spell as if the target were Frozen, feeding Ice Lance.",
      },
      {
        name: "Shatter",
        why: "Large crit bonus against Frozen targets; stacks with Ice Shards' crit damage.",
      },
      {
        name: "Winter's Chill",
        why: "Frostbolt and empowered Ice Lance apply it, buffing your next Cone of Cold.",
      },
    ],
    gear: "Hit to 17% first, then Spell Damage > Crit > Haste > Intellect > Spell Piercing > Spirit > Stamina (Method); Ice Barrier now also buffs your Frost damage, so keep it up for damage, not only survival.",
    sources: [
      {
        name: "Mobalytics: Frost Mage",
        url: "https://mobalytics.gg/wow-forever/classes/frost-mage-guide-progress",
      },
      {
        name: "Method: Frost Mage Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/frost-mage/rotation-and-playstyle",
      },
      {
        name: "Method: Frost Mage Talents & Builds",
        url: "https://www.method.gg/wow-forever/class-guides/frost-mage/talents",
      },
    ],
  },
  {
    className: "mage",
    role: "dps",
    tree: "Arcane",
    priority: [
      { needs: ["Arcane Blast"], text: "Build Arcane Blast stacks." },
      { needs: ["Pyroblast", "Heating Up"], text: "Dump into Pyroblast at 3 stacks of Heating Up." },
      { needs: ["Arcane Wrath", "Arcane Blast"], text: "Cast Arcane Wrath at 4 Arcane Blast stacks." },
      { needs: ["Presence of Mind"], text: "Use Presence of Mind to skip a long cast." },
      { needs: ["Missile Barrage"], text: "Spend Missile Barrage procs on Arcane Missiles." },
      { needs: ["Arcane Power"], text: "Time Arcane Power around your biggest hits." },
    ],
    spells: ["Pyroblast", "Fire Blast", "Arcane Missiles", "Arcane Wrath", "Arcane Blast"],
    talents: [
      {
        name: "Arcane Blast",
        why: "The stacking main spell and foundation of the build; mandatory for damage.",
      },
      {
        name: "Missile Barrage",
        why: "Procs a fast, free Arcane Missiles off every Arcane Blast cast.",
      },
      {
        name: "Arcane Concentration",
        why: "Gives free casts, which matters on such a mana-restricted spec.",
      },
    ],
    gear: "Hit to 17% first, then Spell Damage > Crit Strike > Spell Piercing > Haste > Intellect > Spirit > Stamina (Method); Haste matters more here than for other mage specs since it fits extra casts into Arcane Power.",
    sources: [
      {
        name: "Method: Arcane Mage Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/arcane-mage/rotation-and-playstyle",
      },
      {
        name: "Method: Arcane Mage Talents & Builds",
        url: "https://www.method.gg/wow-forever/class-guides/arcane-mage/talents",
      },
      {
        name: "Method: Arcane Mage BIS Gear & Stats",
        url: "https://www.method.gg/wow-forever/class-guides/arcane-mage/bis-gear-and-stats",
      },
    ],
  },
  {
    className: "warlock",
    role: "dps",
    tree: "Affliction",
    priority: [
      {
        text: "Apply your assigned curse, then Bane of Agony, Corruption and Immolate, letting each run its full duration before recasting (Forever has no pandemic refresh).",
      },
      { needs: ["Siphon Life"], text: "Add Siphon Life the same way." },
      { needs: ["Nightfall"], text: "Spend Nightfall procs immediately." },
      { needs: ["Wrack"], text: "Wrack can replace Shadow Bolt as the filler." },
      { text: "Fill with Shadow Bolt, and only Life Tap if you'll spend the mana before the fight ends." },
    ],
    spells: ["Bane of Agony", "Corruption", "Siphon Life", "Immolate", "Shadow Bolt"],
    talents: [
      {
        name: "Improved Corruption",
        why: "5/5 makes Corruption instant, useful for applying DoTs on multiple targets fast.",
      },
      {
        name: "Suppression",
        why: "Lowers the hit chance you need on gear and cuts threat; worth keeping even hit-capped.",
      },
      {
        name: "Shadow Mastery",
        why: "Buffs Shadow damage, which both builds' main filler (Shadow Bolt/Wrack) deals.",
      },
    ],
    gear: "Hit to 17% first (DoTs don't benefit from Haste, so it's deprioritized), then Spell Damage > Shadow Spell Damage > Spell Piercing (to 0 resist) > Crit > Intellect > Haste > MP5 > Spirit (Method stat priority).",
    sources: [
      {
        name: "Method: Affliction Warlock Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/affliction-warlock/rotation-and-playstyle",
      },
      {
        name: "Method: Affliction Warlock Talents & Builds",
        url: "https://www.method.gg/wow-forever/class-guides/affliction-warlock/talents",
      },
      {
        name: "Method: Affliction Warlock BIS Gear & Stats",
        url: "https://www.method.gg/wow-forever/class-guides/affliction-warlock/bis-gear-and-stats",
      },
    ],
  },
  {
    className: "warlock",
    role: "dps",
    tree: "Demonology",
    priority: [
      { text: "Precast Soul Fire so it lands as the pull happens, and keep Bane of Doom, Corruption and Immolate up." },
      { needs: ["Decimation"], text: "Spend Decimation procs on Soul Fire." },
      {
        text: "Fill with Searing Pain (Fire Brand) or Shadow Bolt (Shadow Brand); only Life Tap if you'll spend the mana before the fight ends.",
      },
    ],
    spells: ["Bane of Doom", "Corruption", "Immolate", "Soul Fire", "Searing Pain"],
    talents: [
      {
        name: "Decimation",
        why: "Lets you cast Soul Fire without spending a Soul Shard; the build's core execute talent.",
      },
      {
        name: "Demonic Brand",
        why: "Shifts threat from your shadow damage onto your pet in the Shadow Brand build.",
      },
      {
        name: "Suppression",
        why: "An Affliction-tree pickup worth taking if you're struggling for hit chance.",
      },
    ],
    gear: "Hit to 17% first, then Spell Damage > matching school damage (Fire for Fire Brand, Shadow for Shadow Brand) > Spell Piercing > Crit > Haste > Intellect > MP5 > Spirit (Method stat priority).",
    sources: [
      {
        name: "Method: Demonology Warlock Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/demonology-warlock/rotation-and-playstyle",
      },
      {
        name: "Method: Demonology Warlock Talents & Builds",
        url: "https://www.method.gg/wow-forever/class-guides/demonology-warlock/talents",
      },
      {
        name: "Method: Demonology Warlock BIS Gear & Stats",
        url: "https://www.method.gg/wow-forever/class-guides/demonology-warlock/bis-gear-and-stats",
      },
    ],
  },
  {
    className: "warlock",
    role: "dps",
    tree: "Destruction",
    priority: [
      { text: "Keep Immolate and Corruption up." },
      { needs: ["Conflagrate"], text: "Conflagrate whenever Immolate is active." },
      { needs: ["Shadowburn"], text: "Save Shadowburn for execute range." },
      {
        needs: ["Incinerate"],
        text: "Fill with Incinerate; pre-pull cast Incinerate from range so it lands as the tank engages.",
      },
    ],
    spells: ["Immolate", "Corruption", "Conflagrate", "Shadowburn", "Incinerate"],
    talents: [
      {
        name: "Fire and Brimstone",
        why: "A free crit chance buff that's the core of this build's damage.",
      },
      {
        name: "Ruin",
        why: "A large crit damage multiplier that pays off given how consistently you'll be critting.",
      },
      {
        name: "Shadow and Flame",
        why: "Conflagrate no longer consumes Immolate, simplifying the rotation.",
      },
    ],
    gear: "Hit to 17% first, then Spell Piercing (to 0 resist) > Spell Damage > Haste > Fire Spell Damage > Shadow Spell Damage > Crit > Intellect > MP5 > Spirit (Method); talents already give plenty of crit, so don't overpay for it on gear.",
    sources: [
      {
        name: "Method: Destruction Warlock Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/destruction-warlock/rotation-and-playstyle",
      },
      {
        name: "Method: Destruction Warlock Talents & Builds",
        url: "https://www.method.gg/wow-forever/class-guides/destruction-warlock/talents",
      },
      {
        name: "Method: Destruction Warlock BIS Gear & Stats",
        url: "https://www.method.gg/wow-forever/class-guides/destruction-warlock/bis-gear-and-stats",
      },
    ],
  },
  {
    className: "priest",
    role: "dps",
    tree: "Shadow Magic",
    priority: [
      { text: "Pre-cast Mind Blast before the pull (skip if threat is tight)." },
      { text: "Keep Shadow Word: Pain and Devouring Plague up and let them fall off before recasting." },
      { text: "Weave Mind Blast and Shadow Word: Death on cooldown." },
      { needs: ["Mind Flay"], text: "Fill with Mind Flay." },
    ],
    spells: ["Mind Blast", "Shadow Word: Pain", "Devouring Plague", "Shadow Word: Death", "Mind Flay"],
    talents: [
      {
        name: "Shadowform",
        why: "Cuts Shadow spell mana cost 50% and buffs crit damage 100%; the spec's core form.",
      },
      {
        name: "Devouring Contagion",
        why: "Cuts Devouring Plague's mana cost and lets it spread to nearby targets.",
      },
      {
        name: "Twin Disciplines",
        why: "Buffs instant casts, hitting Shadow Word: Pain, Shadow Word: Death, Devouring Plague and Mind Flay.",
      },
    ],
    gear: "Hit Chance to cap > Spell Damage > Crit Chance > Intellect > Spirit (Method stat priority); Shadowform's 50% mana discount means you can lean harder into Spell Damage than other casters.",
    sources: [
      {
        name: "Mobalytics: Shadow Priest",
        url: "https://mobalytics.gg/wow-forever/classes/shadow-priest-guide",
      },
      {
        name: "Method: Shadow Priest Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/shadow-priest/rotation-and-playstyle",
      },
      {
        name: "Method: Shadow Priest Talents & Builds",
        url: "https://www.method.gg/wow-forever/class-guides/shadow-priest/talents",
      },
      {
        name: "Method: Shadow Priest BIS Gear & Stats",
        url: "https://www.method.gg/wow-forever/class-guides/shadow-priest/bis-gear-and-stats",
      },
    ],
  },
  {
    className: "priest",
    role: "healer",
    tree: "Holy",
    priority: [
      { needs: ["Prayer of Mending"], text: "Keep Prayer of Mending on cooldown on the active tank." },
      { text: "Pre-shield predictable damage with Power Word: Shield." },
      { needs: ["Penance"], text: "Penance also pre-shields well if you've put a point into it." },
      { text: "Prayer of Healing covers incoming group damage." },
      { needs: ["Inner Focus"], text: "Save Inner Focus for the biggest hit of that damage." },
      {
        needs: ["Litany of Light"],
        text: "Alternate your heal spells rather than repeating the same cast to keep triggering Litany of Light's mana refund.",
      },
    ],
    spells: ["Prayer of Mending", "Power Word: Shield", "Prayer of Healing", "Flash Heal", "Greater Heal"],
    talents: [
      {
        name: "Prayer of Mending",
        why: "Highest HPM and HPS spell in the kit; cast on the tank every ~10s.",
      },
      {
        name: "Litany of Light",
        why: "Refunds 10% of a spell's mana cost whenever you alternate healing spells.",
      },
      {
        name: "Spiritual Guidance",
        why: "Converts part of your Spirit into spell damage/healing, a core mana-sustain pick.",
      },
    ],
    gear: "Favor +Healing/Spell Damage and Intellect for your mana pool, and downrank Greater Heal/Heal to the tank's actual incoming damage instead of always casting max rank (Method); Crit matters for Litany of Light-style spell weaving but is secondary to raw throughput.",
    sources: [
      {
        name: "Method: Holy Priest Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/holy-priest/rotation-and-playstyle",
      },
      {
        name: "Method: Holy Priest Talents & Builds",
        url: "https://www.method.gg/wow-forever/class-guides/holy-priest/talents",
      },
    ],
  },
  {
    className: "priest",
    role: "healer",
    tree: "Discipline",
    priority: [
      { text: "Shield proactively before predictable damage." },
      { needs: ["Penance"], text: "Weave Penance on cooldown on the tank or lowest-health target." },
      { text: "Prayer of Healing covers heavy raid damage." },
      { needs: ["Inner Focus"], text: "Pair it with Inner Focus for the biggest hit." },
      {
        needs: ["Renewed Hope"],
        text: "Cycle Weakened Soul targets with downranked Greater Heal to trigger Renewed Hope.",
      },
    ],
    spells: ["Power Word: Shield", "Penance", "Prayer of Healing", "Flash Heal", "Greater Heal"],
    talents: [
      {
        name: "Soul Warding",
        why: "Removes Power Word: Shield's cooldown and cuts its mana cost by 60%.",
      },
      {
        name: "Penance",
        why: "Doubled base healing with an instant first tick; your strongest single-target heal.",
      },
      {
        name: "Renewed Hope",
        why: "+10% crit on Weakened Soul targets and cuts its duration, feeding Divine Aegis.",
      },
    ],
    gear: "With Soul Warding already cutting Power Word: Shield's mana cost 60%, lean into +Healing/Spell Damage and Crit for Divine Aegis and Renewed Hope procs over pure Spirit regen (Method).",
    sources: [
      {
        name: "Method: Discipline Priest Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/discipline-priest/rotation-and-playstyle",
      },
      {
        name: "Method: Discipline Priest Talents & Builds",
        url: "https://www.method.gg/wow-forever/class-guides/discipline-priest/talents",
      },
    ],
  },
  {
    className: "druid",
    role: "dps",
    tree: "Balance",
    priority: [
      { text: "Pre-cast two Wrath casts before the pull." },
      { text: "Apply Moonfire." },
      { needs: ["Insect Swarm"], text: "Apply Insect Swarm." },
      { needs: ["Eclipse"], text: "Weave Starfire whenever Eclipse is active." },
      { text: "Fill with Wrath; swap to Hurricane at 4+ targets." },
    ],
    spells: ["Moonfire", "Insect Swarm", "Starfire", "Wrath"],
    talents: [
      {
        name: "Nature's Focus",
        why: "Default pick over Heart of the Wild unless you expect no spell pushback at all.",
      },
      {
        name: "Dreamstate",
        why: "Worth considering if you ever off-heal, since you keep Innervate's benefit when casting it on someone else.",
      },
      {
        name: "Overgrowth",
        why: "Lets you hold up to 3 targets indefinitely; powerful but rarely comes up in raid.",
      },
    ],
    gear: "Spell Piercing (6+ to matter at all) > Hit to 17% > Haste > Spell Damage > Crit > Arcane/Nature Damage > Intellect > MP5 > Spirit (Method); gear grants Crit/Hit in 0.1% increments, so weigh 0.1% of either against roughly 1 point of Spell Damage or Intellect when comparing items.",
    sources: [
      {
        name: "Method: Balance Druid Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/balance-druid/rotation-and-playstyle",
      },
      {
        name: "Method: Balance Druid Talents & Builds",
        url: "https://www.method.gg/wow-forever/class-guides/balance-druid/talents",
      },
      {
        name: "Method: Balance Druid BIS Gear & Stats",
        url: "https://www.method.gg/wow-forever/class-guides/balance-druid/bis-gear-and-stats",
      },
    ],
  },
  {
    className: "druid",
    role: "healer",
    tree: "Restoration",
    priority: [
      { text: "Blanket Rejuvenation ahead of incoming damage, use Regrowth for immediate spot-healing." },
      {
        needs: ["Swiftmend"],
        text: "Swiftmend any target already carrying Rejuvenation or Regrowth for an instant emergency heal.",
      },
      { needs: ["Wild Growth"], text: "Save Wild Growth for Omen of Clarity procs or heavy group damage." },
      { text: "Tranquility also covers heavy group damage." },
    ],
    spells: ["Rejuvenation", "Regrowth", "Swiftmend", "Wild Growth", "Tranquility", "Healing Touch"],
    talents: [
      {
        name: "Naturalist",
        why: "Cuts Wild Growth's cooldown to 2.5 seconds, the build's capstone AoE throughput pick.",
      },
      {
        name: "Reflection",
        why: "Improves mana regeneration while in combat, a core mana-sustain talent.",
      },
      {
        name: "Improved Regrowth",
        why: "Strengthens one of your two main direct-healing spells.",
      },
    ],
    gear: "Favor +Healing/Spell Damage and Intellect for mana pool; downrank Rejuvenation and use max-rank Regrowth to manage mana, and spend Omen of Clarity procs on max-rank Regrowth, Wild Growth or Tranquility (Method).",
    sources: [
      {
        name: "Method: Restoration Druid Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/restoration-druid/rotation-and-playstyle",
      },
      {
        name: "Method: Restoration Druid Talents & Builds",
        url: "https://www.method.gg/wow-forever/class-guides/restoration-druid/talents",
      },
    ],
  },
  {
    className: "shaman",
    role: "dps",
    tree: "Elemental Combat",
    priority: [
      { text: "Drop Searing Totem and utility totems, keep Flame Shock refreshed before it falls off." },
      { needs: ["Lightning Mastery"], text: "Use Lightning Mastery with your racial for burst." },
      {
        text: "Fill with Lightning Bolt; swap to Magma Totem + Fire Nova + Chain Lightning spam at 3+ targets.",
      },
    ],
    spells: ["Flame Shock", "Lightning Bolt", "Chain Lightning"],
    talents: [
      {
        name: "Elemental Alacrity",
        why: "The biggest DPS increase and QoL pick, cutting your lightning spells' cast time.",
      },
      {
        name: "Lightning Mastery",
        why: "Your big damage cooldown; pair it with racials or trinkets.",
      },
      {
        name: "Elemental Focus",
        why: "Keeps your intense mana costs in check via Clearcasting.",
      },
    ],
    gear: "Hit to 17% first, then Spell Power > Haste > Crit > Intellect > MP5 > Spirit (Method); Haste didn't exist on Classic gear but is arguably your best stat if you find it on Forever items.",
    sources: [
      {
        name: "Method: Elemental Shaman Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/elemental-shaman/rotation-and-playstyle",
      },
      {
        name: "Method: Elemental Shaman Talents & Builds",
        url: "https://www.method.gg/wow-forever/class-guides/elemental-shaman/talents",
      },
      {
        name: "Method: Elemental Shaman BIS Gear & Stats",
        url: "https://www.method.gg/wow-forever/class-guides/elemental-shaman/bis-gear-and-stats",
      },
    ],
  },
  {
    className: "shaman",
    role: "healer",
    tree: "Restoration",
    priority: [
      { text: "Keep the right totems up (Strength of Earth, Searing, Windfury)." },
      { needs: ["Riptide"], text: "Put Riptide on whoever is taking sustained damage." },
      {
        text: "Use Healing Wave as your efficient single-target heal, and match downranked Healing Wave/Chain Heal to the damage taken rather than always casting max rank.",
      },
    ],
    spells: ["Riptide", "Healing Wave", "Chain Heal", "Lesser Healing Wave"],
    talents: [
      {
        name: "Riptide",
        why: "The capstone HoT; keep it on the main tank and anyone taking constant damage.",
      },
      {
        name: "Mana Tide Totem",
        why: "A big party-wide mana regen cooldown, one of the biggest QoL upgrades in the tree.",
      },
      {
        name: "Ancestral Healing",
        why: "Worth casting downranked heals on the tank just to proc its strong buff.",
      },
    ],
    gear: "Stack +Healing/Spell Damage and Intellect for mana pool; lean on Water Shield and Mana Tide Totem for regen rather than chasing pure Spirit/MP5 on gear, and downrank Chain Heal when it would overheal (Method).",
    sources: [
      {
        name: "Method: Restoration Shaman Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/restoration-shaman/rotation-and-playstyle",
      },
      {
        name: "Method: Restoration Shaman Talents & Builds",
        url: "https://www.method.gg/wow-forever/class-guides/restoration-shaman/talents",
      },
    ],
  },
  {
    className: "paladin",
    role: "healer",
    tree: "Holy",
    priority: [
      { text: "Use Flash of Light between big hits and Holy Light for heavier damage." },
      { needs: ["Infusion of Light"], text: "Save Infusion of Light procs for Holy Light." },
      { needs: ["Holy Shock"], text: "Save Holy Shock for movement or an emergency." },
      { needs: ["Light's Vigil"], text: "Before party damage, put Light's Vigil on an ally." },
      { needs: ["Holy Shock"], text: "Follow with Holy Shock." },
    ],
    spells: ["Flash of Light", "Holy Light", "Holy Shock"],
    talents: [
      {
        name: "Illumination",
        why: "Refunds 50% of a spell's mana on crit; Paladins regen mana at only 30% while casting, so this carries your sustain.",
      },
      {
        name: "Holy Power",
        why: "+50% critical strike bonus on Holy spells, which directly feeds Illumination.",
      },
      {
        name: "Reverence",
        why: "A core mana-management talent; mana efficiency is the spec's main skill expression.",
      },
    ],
    gear: "Because Holy Paladins only keep 30% of their Spirit regen while casting (versus 50% for other healers), Illumination's 50% mana refund on crits makes Critical Strike a stronger gear stat for you than for other healers (Method); otherwise prioritize +Healing/Spell Damage and Intellect.",
    sources: [
      {
        name: "Mobalytics: Holy Paladin",
        url: "https://mobalytics.gg/wow-forever/classes/holy-paladin-guide-progress",
      },
      {
        name: "Method: Holy Paladin Rotation & Playstyle",
        url: "https://www.method.gg/wow-forever/class-guides/holy-paladin/rotation-and-playstyle",
      },
      {
        name: "Method: Holy Paladin Talents & Builds",
        url: "https://www.method.gg/wow-forever/class-guides/holy-paladin/talents",
      },
    ],
  },
];
