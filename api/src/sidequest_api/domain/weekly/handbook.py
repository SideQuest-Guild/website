"""Sixteen weeks of rotating lessons, trivia, and the guild's macro library.

For the Herald's ``lesson``, ``quiz``, and ``macros`` fields.

``LESSONS`` holds one ``(Lesson, Quiz, correct_choice_index)`` tuple per week. The Herald picks a lesson by
issue number and never shows the correct index to a reader; it stays server-side until the quiz closes.

``MACROS`` is the guild's own macro book: a few macros for every player, then a short set for each of the
nine classes, beginners first. Every macro here is a known, working pattern. Server-specific limits (for
example, which macro conditions Classic-style macros accept) can differ by patch, so test a new macro on a
dummy before a raid.
"""

from __future__ import annotations

from sidequest_api.domain.weekly.schemas import Lesson, Macro, Quiz

LESSONS: tuple[tuple[Lesson, Quiz, int], ...] = (
    (
        Lesson(
            title="Macros for absolute beginners",
            body=[
                (
                    "A macro is a short script. It runs one or more game commands when you press one key or "
                    "click one button."
                ),
                (
                    "Type /macro. Click New, choose an icon and give it a name. Paste the commands below. "
                    "Drag the icon to an action bar."
                ),
                "Try /focus on a party member. Now target an enemy. Your focus stays on your friend.",
                (
                    "Put each command on its own line. A macro cannot wait for the global cooldown. "
                    "If two spells trigger it, you need two presses."
                ),
            ],
            tip="Type /cast and a space. Shift-click a spell in your spellbook to insert its name.",
        ),
        Quiz(
            question="Where do you drag a finished macro so you can use it?",
            choices=["An action bar", "The chat window", "The minimap"],
        ),
        0,
    ),
    (
        Lesson(
            title="BiS and pre-raid BiS",
            body=[
                (
                    "BiS means 'best in slot': the strongest item this game offers for one gear slot, for your "
                    "class and spec."
                ),
                (
                    "Pre-raid BiS is a shorter list. It names the best item for each slot that you can get "
                    "before your first raid: from quests, dungeons, professions, and the auction house."
                ),
                (
                    "A pre-raid BiS list is a target, not a rule. Use it to pick your next quest reward or "
                    "craft, then move on when a raid drop replaces it."
                ),
                (
                    "Check your class guide or sim results often. A pre-raid BiS list can change after a patch "
                    "or a hotfix."
                ),
            ],
            tip="A sim (short for simulation) ranks items by the damage, healing, or threat they add for "
            "your exact character, not a generic average.",
        ),
        Quiz(
            question="What does a pre-raid BiS list cover?",
            choices=[
                "Gear from a guild's twentieth raid lockout",
                "Gear you can get before your first raid",
                "Gear for a class you do not play",
            ],
        ),
        1,
    ),
    (
        Lesson(
            title="The bank alt",
            body=[
                (
                    "A bank alt is a second character you keep mostly in a capital city. Its job is storage, "
                    "not adventure."
                ),
                "Mail items and gold to your bank alt instead of filling every bag slot on your main.",
                (
                    "Give your bank alt its own bags and bank slots for one material each: cloth, ore, herbs, "
                    "and so on. This makes a crafting run fast."
                ),
                (
                    "A guild bank does the same job for shared items. Ask an officer how your guild sorts its "
                    "tabs before you deposit anything rare."
                ),
            ],
            tip="Mail is free between your own characters on the same account and realm, so a bank alt "
            "costs you only a little travel time.",
        ),
        Quiz(
            question="What is the main job of a bank alt?",
            choices=["Storage for items and gold", "Extra raid damage", "Faster leveling"],
        ),
        0,
    ),
    (
        Lesson(
            title="Crafting for gold",
            body=[
                (
                    "Pick one or two recipes your profession already knows well, then craft and sell them in "
                    "batches instead of one at a time."
                ),
                (
                    "Check the auction house for the current price of your materials and of the finished item "
                    "before you craft. A recipe can lose money some weeks."
                ),
                "Bags, bandages, and consumables sell steadily because raiders use them up every week.",
                ("Post a few items at a time. A full auction house page of the same item drives the price down."),
            ],
            tip="A low-level recipe with cheap materials and steady demand can out-earn a rare, expensive "
            "recipe that few players need.",
        ),
        Quiz(
            question="Why check the auction house before you craft to sell?",
            choices=[
                "Materials and finished items change price",
                "The auction house caps how much you can craft",
                "Crafting always loses money",
            ],
        ),
        0,
    ),
    (
        Lesson(
            title="First raid prep and consumables",
            body=[
                (
                    "Before your first raid, repair your gear and fill every empty bag slot with food, water, "
                    "and bandages."
                ),
                (
                    "A flask or an elixir, a weapon oil or stone, and a combat potion are consumables: one-time "
                    "items that boost you for a fight, then run out."
                ),
                (
                    "Buy or craft consumables a day early. The auction house and your profession trainers get "
                    "busy right before a raid."
                ),
                (
                    "Ask your raid leader which consumables the guild expects. Expectations can differ between "
                    "a casual run and a progression night."
                ),
            ],
            tip="A consumable you forget to use helps nobody. Pop your flask or elixir before the pull, not mid-fight.",
        ),
        Quiz(
            question="What is a consumable?",
            choices=[
                "A one-time item that gives a short boost",
                "Gear you keep forever",
                "A quest reward",
            ],
        ),
        0,
    ),
    (
        Lesson(
            title="Threat and aggro",
            body=[
                ("Threat is a hidden number. Each monster attacks whoever holds the highest threat against it."),
                "Aggro means a monster's attention: you have aggro when you hold the top threat.",
                ("A tank builds threat on purpose, so the monster attacks the tank and not a squishier player."),
                (
                    "If you deal damage or healing too fast early in a fight, you can pull aggro off the tank. "
                    "Watch your threat meter and ease off if you get close to the top."
                ),
            ],
            tip="Many threat-builder abilities cost little mana or energy on purpose, so a tank can use "
            "them often without running dry.",
        ),
        Quiz(
            question="What does it mean when a monster has 'aggro' on you?",
            choices=[
                "You hold the top threat against it",
                "You are out of mana",
                "You are standing in fire",
            ],
        ),
        0,
    ),
    (
        Lesson(
            title="Soft reserves",
            body=[
                "A soft reserve lets a raider call one item from a boss's loot table before the pull.",
                (
                    "Only players who reserved an item from that boss can roll for it when the boss dies. "
                    "Everyone else passes."
                ),
                ("Reserve early. Many guilds lock reserves once the raid starts, so a late request can miss out."),
                ("Check our soft reserve sheet before every raid, and change your reserve there if your plan changes."),
            ],
            tip="A soft reserve does not guarantee an item. It only narrows who can roll for it, so you "
            "still need the roll.",
        ),
        Quiz(
            question="What does a soft reserve on an item do?",
            choices=[
                "Narrows who can roll for that item",
                "Guarantees you the item",
                "Removes the item from the loot table",
            ],
        ),
        0,
    ),
    (
        Lesson(
            title="Waylaid crates",
            body=[
                (
                    "A Waylaid Crate is a world drop. Monsters and chests across Azeroth can drop one, and you "
                    "can also buy an empty crate on the auction house."
                ),
                (
                    "Use the crate to read its label. The label names one of several bundles of profession "
                    "materials it wants filled."
                ),
                (
                    "Fill the crate with the named bundle, then hand it to your faction's supply camp for "
                    "Merchant's Favor, a currency for that faction's quartermaster."
                ),
                (
                    "You can also sell an empty crate, or turn a filled one in for reputation once you reach "
                    "Friendly with the faction."
                ),
            ],
            tip="Read the label before you spend materials filling a crate. Each crate wants one specific "
            "bundle, and the wrong bundle will not complete it.",
        ),
        Quiz(
            question="What do you do with a Waylaid Crate before you fill it?",
            choices=["Read its label", "Sell it to a trainer", "Disenchant it"],
        ),
        0,
    ),
    (
        Lesson(
            title="Professions",
            body=[
                (
                    "Most characters can learn two primary professions, plus the secondary professions "
                    "everyone gets: First Aid, Cooking, and Fishing."
                ),
                (
                    "A gathering profession, such as Mining or Herbalism, feeds a crafting profession, such as "
                    "Blacksmithing or Alchemy. Pair the two for cheap materials."
                ),
                ("Visit a trainer in a capital city to learn a profession and raise its skill cap as you level."),
                (
                    "Some recipes drop from monsters or come from a quest instead of a trainer. Keep an eye on "
                    "quest rewards for your profession."
                ),
            ],
            tip="A profession trainer teaches new recipes only up to your current skill level, so revisit "
            "them as you level, not just once.",
        ),
        Quiz(
            question="What are First Aid, Cooking, and Fishing?",
            choices=["Secondary professions everyone can learn", "Primary professions only", "Raid roles"],
        ),
        0,
    ),
    (
        Lesson(
            title="Enchants",
            body=[
                (
                    "An Enchanter can add a permanent bonus to a weapon, armor piece, cloak, ring, or shield "
                    "with an enchanting rod and the right materials."
                ),
                (
                    "Many enchants need a shard or an essence, made by disenchanting an item you no longer need "
                    "instead of selling it."
                ),
                (
                    "Enchant your gear before a raid, not during one. A bare weapon or empty chest slot is a "
                    "free upgrade you are leaving unused."
                ),
                (
                    "Ask in guild chat before you disenchant a rare item. Another player may want it for its "
                    "set bonus or its look."
                ),
            ],
            tip="Disenchanting destroys the item for good, so check its value on the auction house before "
            "you turn it into dust or a shard.",
        ),
        Quiz(
            question="What does disenchanting an item give you?",
            choices=["Shards or essences for enchants", "Extra gold from a vendor", "A new quest"],
        ),
        0,
    ),
    (
        Lesson(
            title="Combat logs",
            body=[
                "The combat log is a running record of every attack, heal, and effect near you.",
                (
                    "Turn it on with /combatlog, then open it from the chat window to read the raw text, or use "
                    "an addon to read it for you."
                ),
                (
                    "A damage or healing meter addon reads the combat log and turns it into simple numbers: who "
                    "did what, and how much."
                ),
                ("Check the combat log after a wipe to see what killed the raid, not just who parsed highest."),
            ],
            tip="A high damage number on a meter is not the whole story. Staying alive and hitting the "
            "right target matter more than topping a chart.",
        ),
        Quiz(
            question="What does a damage meter addon read to build its numbers?",
            choices=["The combat log", "Your quest log", "The auction house"],
        ),
        0,
    ),
    (
        Lesson(
            title="Dungeon quests",
            body=[
                (
                    "Many quests send you into a dungeon for a kill, an item, or a full clear. Pick these up "
                    "before you queue or form a group."
                ),
                (
                    "Check your quest log for every dungeon quest that matches the instance before you go in. "
                    "Turning in two or three quests from one run saves everyone time."
                ),
                ("Share a quest with your party if it allows sharing, so the whole group benefits from one run."),
                (
                    "Some dungeon quests chain into the next one at the quest turn-in. Read the follow-up quest "
                    "before you leave the instance."
                ),
            ],
            tip="A quest giver just outside a dungeon entrance often starts a chain built for that exact instance.",
        ),
        Quiz(
            question="What should you check before you queue for a dungeon?",
            choices=[
                "Your quest log for matching dungeon quests",
                "The weather in Azeroth",
                "Your guild's raid roster",
            ],
        ),
        0,
    ),
    (
        Lesson(
            title="AH deposits",
            body=[
                (
                    "The auction house charges a deposit when you list an item. You get the deposit back only "
                    "if the item sells."
                ),
                (
                    "The deposit scales with the item's vendor value and how long you list it. A longer "
                    "listing costs more up front."
                ),
                (
                    "If an item does not sell, you lose the deposit. Price items close to the going rate so "
                    "they sell instead of expiring."
                ),
                (
                    "Use a shorter listing time for an item that sells fast, and save the longer, costlier "
                    "listing for something rare."
                ),
            ],
            tip="Check what an item has sold for recently before you list it. A price far above the market "
            "rate mostly buys you a lost deposit.",
        ),
        Quiz(
            question="When do you get your auction house deposit back?",
            choices=["Only if the item sells", "Always, right away", "Only for rare items"],
        ),
        0,
    ),
    (
        Lesson(
            title="Hit caps",
            body=[
                "Hit chance is your odds of landing an attack or a spell instead of it missing.",
                (
                    "A hit cap is the amount of hit rating you need so your attacks stop missing a raid boss, "
                    "under normal conditions."
                ),
                (
                    "The cap differs for melee attacks, spells, and whether you face a boss or a lower-level "
                    "monster, so check the cap for your own class and spell school."
                ),
                (
                    "Gear, talents, and buffs can all add hit rating. Check your sim or class guide for how "
                    "close you are to your cap."
                ),
            ],
            tip="Hit rating past your cap adds nothing more against a hit-capped boss, so a stat like crit "
            "or haste helps you more once you reach the cap.",
        ),
        Quiz(
            question="What does a hit cap tell you?",
            choices=[
                "How much hit rating stops your attacks from missing a boss",
                "The highest damage you can deal",
                "How many items you can equip",
            ],
        ),
        0,
    ),
    (
        Lesson(
            title="Guild tools",
            body=[
                (
                    "Our guild uses a mix of tools: this website, our Discord server, and in-game guild chat "
                    "and the guild roster."
                ),
                (
                    "Use the website for soft reserves, raid guides, and this Herald. Use Discord for sign-ups, "
                    "announcements, and voice during a raid."
                ),
                (
                    "Check the in-game guild roster to see who is online and what rank they hold before you ask "
                    "a question in guild chat."
                ),
                (
                    "Link your character to the website and Discord once, early, so sign-ups and loot tools "
                    "recognize you on raid night."
                ),
            ],
            tip="A linked character saves you from re-entering your name every week on sign-up sheets and loot tools.",
        ),
        Quiz(
            question="Where does the guild run its soft reserves and raid guides?",
            choices=["The guild website", "In-game mail", "A third-party realm forum"],
        ),
        0,
    ),
    (
        Lesson(
            title="Fresh 60",
            body=[
                "Reaching the level cap is the start of a new stage, not the end of the game.",
                (
                    "Visit a trainer to learn every spell and ability your class offers at the cap; some do not "
                    "come automatically."
                ),
                ("Run early dungeons for quick, reliable gear upgrades while you build up gold and reputation."),
                (
                    "Join our Discord and ask for a guide to pre-raid BiS, consumables, and hit caps; this "
                    "Herald has covered all three."
                ),
            ],
            tip="A fresh level cap character often still has low skill in weapons, armor, and professions. "
            "Train those up alongside your gear.",
        ),
        Quiz(
            question="What should you check right after reaching the level cap?",
            choices=[
                "That you have trained every available spell and ability",
                "That you have deleted all your bags",
                "That you have left the guild",
            ],
        ),
        0,
    ),
)

MACROS: tuple[Macro, ...] = (
    Macro(
        wow_class="General",
        title="Target nearest enemy",
        code="/targetenemy",
        detail="Cycles your target through nearby hostile units. Good for a fast pull without clicking.",
    ),
    Macro(
        wow_class="General",
        title="Focus a target",
        code="/focus",
        detail="Sets your current target as your focus, a second target you keep tracked separately from "
        "your main target. Type /clearfocus to remove it.",
    ),
    Macro(
        wow_class="General",
        title="Stop casting",
        code="/stopcasting",
        detail="Cancels your current cast or channel at once. Bind it on its own key so you can cut off a "
        "spell the instant you need to move.",
    ),
    Macro(
        wow_class="General",
        title="Follow a party member",
        code="/follow",
        detail="Follows your current target. Target a party member first, or type the character's name "
        "after the command, for example /follow Grommash.",
    ),
    Macro(
        wow_class="General",
        title="Assist your target",
        code="/assist",
        detail="Targets whatever your target is targeting. Type your raid or party leader's name after the "
        "command, for example /assist Grommash, to pick up their target fast.",
    ),
    Macro(
        wow_class="General",
        title="Focus the unit under your cursor",
        code="/focus [@mouseover,exists][]",
        detail="Point at a player or a unit frame and press the key. With no unit under the cursor, "
        "the macro uses your current target.",
    ),
    Macro(
        wow_class="General",
        title="Dismount or cancel shapeshift",
        code="/dismount\n/cancelform",
        detail="Dismounts you if you are riding, or drops a shapeshift form (for example Bear Form or Cat "
        "Form) if you are in one. Safe to press even when you are neither.",
    ),
    Macro(
        wow_class="Warrior",
        title="Charge or Intercept",
        code="/cast [combat] Intercept; Charge",
        detail="Use Intercept in combat and Charge outside combat. Check your stance, range and rage first.",
    ),
    Macro(
        wow_class="Warrior",
        title="Mouseover Hamstring",
        code="/cast [target=mouseover,harm][harm][target=target] Hamstring",
        detail="Casts Hamstring on the enemy under your cursor; if your cursor is not over an enemy, it "
        "falls back to your current target.",
    ),
    Macro(
        wow_class="Paladin",
        title="Mouseover Flash of Light",
        code="/cast [target=mouseover,help][help][target=target] Flash of Light",
        detail="Heals the friendly unit under your cursor, such as a party frame, without changing your "
        "current target. Falls back to your current target if the cursor is not over a friendly unit.",
    ),
    Macro(
        wow_class="Paladin",
        title="Seal or Judgement",
        code="/cast [mod:shift] Judgement; Seal of Righteousness",
        detail="Press once for Seal of Righteousness. Hold Shift and press again to judge your target. "
        "Choose a key whose Shift binding is free.",
    ),
    Macro(
        wow_class="Hunter",
        title="Mouseover Concussive Shot",
        code="/cast [target=mouseover,harm][harm][target=target] Concussive Shot",
        detail="Slow an enemy near your healer without changing targets. With no enemy under the cursor, "
        "you slow your target.",
    ),
    Macro(
        wow_class="Hunter",
        title="Send pet to attack my target",
        code="/petattack",
        detail="Sends your pet to attack whatever you are currently targeting. Pair it on the same key as "
        "your opening shot for a fast pull.",
    ),
    Macro(
        wow_class="Rogue",
        title="Sap from stealth",
        code="/cast [stealth,nocombat,harm,nodead] Sap",
        detail="Target an enemy you can Sap. This checks that you are in stealth and out of combat. "
        "Check that the enemy is also out of combat.",
    ),
    Macro(
        wow_class="Rogue",
        title="Mouseover Kidney Shot",
        code="/cast [target=mouseover,harm][harm][target=target] Kidney Shot",
        detail="Stuns the enemy under your cursor without changing your current target. Needs combo points "
        "on that same enemy to land.",
    ),
    Macro(
        wow_class="Rogue",
        title="Vanish or Stealth",
        code="/stopattack\n/cast [combat] Vanish; [nostealth] Stealth",
        detail="Stop attacking. Use Vanish in combat or enter Stealth outside combat.",
    ),
    Macro(
        wow_class="Priest",
        title="Mouseover Power Word: Shield",
        code="/cast [target=mouseover,help][help][target=target] Power Word: Shield",
        detail="Shields the friendly unit under your cursor without changing your current target. Falls "
        "back to your current target if the cursor is not over a friendly unit.",
    ),
    Macro(
        wow_class="Priest",
        title="Fade to drop threat",
        code="/cast Fade",
        detail="Puts the spell on your bar on its own so you can hit it fast the moment your threat gets "
        "close to the tank's.",
    ),
    Macro(
        wow_class="Shaman",
        title="Drop Strength of Earth",
        code="/cast Strength of Earth Totem",
        detail="Drops the named totem from one key. Swap the totem name per key so each of your four totem "
        "slots gets its own macro.",
    ),
    Macro(
        wow_class="Shaman",
        title="Mouseover Chain Heal",
        code="/cast [target=mouseover,help][help][target=target] Chain Heal",
        detail="Heals the friendly unit under your cursor and lets the heal chain to nearby injured allies, "
        "without changing your current target.",
    ),
    Macro(
        wow_class="Mage",
        title="Mouseover Polymorph",
        code="/cast [@mouseover,harm,nodead][] Polymorph",
        detail="Point at an enemy to Polymorph it. If the cursor is clear, the spell goes to your current target.",
    ),
    Macro(
        wow_class="Mage",
        title="Interrupt a focus target",
        code="/stopcasting\n/cast [@focus,harm,nodead][] Counterspell",
        detail="Set your focus with /focus. Press the key to stop your cast and interrupt that enemy. "
        "If your focus is gone, you interrupt your target.",
    ),
    Macro(
        wow_class="Warlock",
        title="Mouseover Corruption",
        code="/cast [target=mouseover,harm][harm][target=target] Corruption",
        detail="Apply damage over time to the enemy under your cursor without changing targets.",
    ),
    Macro(
        wow_class="Warlock",
        title="Health Funnel my pet",
        code="/cast [target=pet] Health Funnel",
        detail="Casts Health Funnel on your pet directly, even if your pet is not your current target.",
    ),
    Macro(
        wow_class="Druid",
        title="Mouseover Rejuvenation",
        code="/cast [target=mouseover,help][help][target=target] Rejuvenation",
        detail="Heals the friendly unit under your cursor over time, without changing your current target.",
    ),
    Macro(
        wow_class="Druid",
        title="Bear Form or Growl",
        code="/cast [form:1] Growl; Bear Form",
        detail="Press once to enter Bear Form. In bear form, press to taunt. "
        "If you know Dire Bear Form, use that name instead.",
    ),
)
