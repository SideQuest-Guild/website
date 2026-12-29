# SideQuest Guild website

The website and API for SideQuest, an Alliance guild on World of Warcraft: Forever. Members sign in with Discord,
sign up for events, check their loot points and see the Hall of Heroes. Officers run events, attendance and the
roster from the Officers page. It runs at [sidequest-guild.com](https://sidequest-guild.com).

Two other repos work with it: the Discord bot, [SideQuest-Guild/bot](https://github.com/SideQuest-Guild/bot), and the
in-game addon, [SideQuest-Guild/addon](https://github.com/SideQuest-Guild/addon). Neither one opens the database. They
both go through the API.

```mermaid
flowchart LR
    Browser -->|"/ (static site)"| API
    Discord <-->|gateway + REST| Bot["SideQuest-Guild/bot<br/>discord.py plugins"]
    Bot -->|"/api/guilds/... + X-API-Key"| API["api/<br/>Litestar backend"]
    Addon["SideQuest-Guild/addon<br/>in game"] -->|"raid nights via /officers/sync/"| API
    Website["website/<br/>Astro → dist/"] -.->|built output| API
    API --> DB[(PostgreSQL)]
    Common["packages/sidequest-common<br/>models · schemas · leveling math"] -.-> Bot & API
```

## What's on the site

| Page | Who sees it | What it's for |
|---|---|---|
| `/` | everyone | The next raid, who is in Discord right now, what the guild is recruiting, and the current officers' character names and ranks, for anyone who wants an in-game invite. |
| `/events/` | everyone | Upcoming and past events. Members also see who signed up, and can sign up themselves. |
| `/raids/` | everyone | How raid nights, SQL loot and attendance work. |
| `/ledger/` | everyone | Past soft-reserve raids and who won what, for guild members. |
| `/ledger/points/` | everyone, not linked | SQL standings, loot rules, loot history and boss kills. Off the menus until the guild decides on SQL. |
| `/dungeons/` | everyone | A guide to every WoW: Forever dungeon, grouped by level: the fastest route on the dungeon's floor maps and, where there is one, a safer way for groups under the level range or short on gear; every boss in kill order with what it does and who answers it; tank, healer, DPS and kicks-and-CC notes; and notable loot. Some guides also have special runs, the shortcut runs groups advertise for one goal (Blackrock Depths' lava, princess and arena runs), each with its own line on the maps and its own steps, including the jumps and swims the main route never makes. Classic dungeons use the game's own floor maps (except Scholomance, whose printed maps show the later remake, so ours are drawn from the game's files), and the dungeons Forever added use Santiago Reyes's fan maps, credited on the page. Each mapped boss's positioning is shown on its real room from above, drawn from the game's own files (`uv run tools/dungeon_arenas/arenas.py` redraws them after a patch or a new boss). Routes are checked against written walkthroughs…
| `/raid-guides/` | everyone | The same guide shape, built for Forever's three raids (Barrow Deeps, Hyjal Summit, Onyxia's Lair): every boss in kill order, tank/healer/DPS/kicks-and-CC notes, and notable loot, with a credited video, each boss's own clip of it, and a 3D model of the boss. Barrow Deeps and Hyjal Summit have a map with the bosses marked, from Kushen's ForeverDungeonScout addon, credited on the page; Onyxia's Lair has none, since the game has no map for it. The soft-reserve sheet links each boss straight to its spot in the guide. |
| `/pulls/` | public pull pages, everyone; the list is members | Only raids appear in the guild list and Discord. Open dungeon reviews from Companion or a shared link. Keep the list open to see raid uploads and watch analysis finish. In 2D and 3D, shields mark tanks and crosses mark healers. Rings and solid dots show class. Guide maps flag approximate placement. Drag to orbit a 3D raid room and select a player or boss to trace their movement or follow them. Markers sit at players’ feet by default. Choose Spread markers to separate a stack and trace each player’s line back to the floor. Each raid encounter has its own illustrative scenery. Time-Lost Battalion uses the same camp layout in 2D and 3D. Landmark placement is approximate. Choose Whole map to see Hyjal Summit. Boss model in guide opens the guide’s model viewer where available. To use your own model in the replay, select a tracked boss in 3D and choose Load GLB. The file stays in this tab. Scrub through a cast to see it frame by frame if the model has a Cast clip. Whole map opens the 2D view, which also works without WebGL 2. WoWF Guides links open external walkthroughs. Scrub the timeline or search by player or spell. Filter by Debuffs & dispels to follow affected players. Lime rings need an upload with debuff timing. On Ancient of Decay, each Mycosis dispel marks the player's estimated position for eight seconds, even on older pulls with tracks. The log doesn't give pool size or lifetime. Select a hit in Biggest hits to highlight the player, then Watch lead-up to replay the previous three seconds. Older uploads only have individual hits in death recaps. Switch between DPS, Heals and All in Totals. Pets and totems count toward their recorded owner. Select a death time to replay the lead-up, or expand a name for the last ten seconds. |
| `/heroes/` | everyone (the rest is members) | The Hall of Heroes: a public "most grouped" board and seven character hero boards (item level, honorable kills, PvP rank, achievement points, mounts, pets and toys collected), each name shown with a small class icon, plus Renown, raids attended, chat level and badges for each member. A member's profile also shows a MEE6-style activity section: level, XP bar, message and voice stats, streaks and activity charts. |
| `/guild/` | members | The in-game roster, who can craft what (from the addon, or Battle.net's profile for members who don't run it), the guild bank log with what each player has put in and taken out, and guild news. |
| `/pvp/` | members | Battleground match history and PvP boards, recorded by members' addons. |
| `/addons/` | everyone | The addons the guild uses, with download links, grouped into required for raids and suggested for raids, everyone, leveling and PvP. |
| `/items/` | everyone | Find an item, see its tooltip, its auction house prices across every Alliance house, and who in the guild has already looted it. Members can keep a wishlist with a note and watch an item's price, with a DM alert when it drops to their target; officers see who wants it next to their loot points. |
| `/characters/` | everyone | The SideQuest roster's gear, item level, spec and last login, straight from Battle.net, each row marked with a small class icon. Search finds any stored character; an exact name and surname looks anyone else up directly, since Battle.net has no name search. A Milestones row shows the latest characters to reach level 40 or 60. A character's page can show them in 3D: Wowhead's model viewer draws their race, barber choices and worn gear from Battle.net. |
| `/talents/` | everyone | A classic talent calculator: pick a class, spend points across its three trees (each node shows its spell icon), and copy a share link. Members can save builds with a note; officers can pin a build as a raid recommendation. |
| `/recipes/` | everyone | Browse every profession and its recipes, straight from Battle.net: what each one makes and the reagents it needs, plus a crafting cost and profit when every reagent is priced. A recipe's page also lists the guild characters who know it, linked from the Guild Hall's crafter search. |
| `/market/` | members | What sells on our auction house. For each gathering profession: the best materials by level, where to find them, and the skill you need. For each crafting profession: the crafts that make a profit when you buy the materials. Today and this week. |
| `/quests/` | everyone | Browse every quest zone from Battle.net, search a quest by name, and see one quest's description, rewards, requirements and chain: the earlier quests leading up to it, which of them it requires or must not have been done, and what it leads to next. |
| `/beasts/` | everyone | Browse every tameable beast in Forever, straight from Battle.net: its family and a look at its portrait, searchable by name and filterable by family. Each card links out to its Wowhead page. |
| `/account/` | anyone signed in | Link Battle.net, get a calendar link, mark away dates, manage your auction price alerts, or delete your account. |
| `/officers/` | officers | Events, addons, recruiting, attendance, group voice stats, and guild-wide activity stats and leaderboards. Game Masters also get members, the activity log and the moderation case book, including the reports members send the officers from Discord and the private "your side" threads officers open with a reported member, grouped into incidents with saved thread transcripts. |
| `/officers/sync/` | officers | Move a raid night from the addon to the site, and points back to the addon. Vets recruits: link a recruit's Battle.net character by name and surname to see their level, gear, current guild (flagged if it isn't SideQuest) and last login. |
| `/rules/`, `/privacy/`, `/terms/` | everyone | Guild rules, what the site keeps about you, and the terms. |
| `/api-reference/` | everyone | The same API reference below, styled like the rest of the site. |

A **member** is anyone in the SideQuest Discord who has signed in. An **officer** holds Quest Master or Quest Guide,
and a **Game Master** holds Quest Master. Roles are read at sign-in and kept up to date by the bot, so a promotion in
Discord shows on the site within a few minutes.

## Run it on your computer

You need [uv](https://docs.astral.sh/uv/), [mise](https://mise.jdx.dev) and Docker. uv installs the right Python and
mise installs the right Node.

```sh
cp .env.example .env      # set API_KEY to any long random string
make install              # Python and Node packages
make db-up migrate        # start Postgres in Docker and create the tables
make dev                  # the site and the API at http://localhost:8000
```

`make dev` reloads as you edit. The site and the API share port 8000, so the sign-in cookie works on both.

Signing in needs a Discord app (see [Sign-in](#sign-in)). Without one, the public pages still work and the sign-in
button returns an error.

To run the bot against your local API, clone the bot repo and set its `API_URL` to `http://localhost:8000` and its
`API_KEY` to the same value as yours.

`make help` lists every command.

## Before you push

`make ci` runs every check GitHub runs: formatting, lint, type checks, the Python tests, the website checks, a build
and the browser tests. `make fmt` fixes formatting.

- **Python tests** (`make test`) start the real API with a fresh database for each test, so they don't need Postgres.
- **Browser tests** (`make web-e2e`; run `make web-e2e-install` once first) open every page in desktop Chrome, on an
  iPhone, an Android phone and a 320px phone. The API is faked from `website/e2e/data.ts`. A test fails if anything
  scrolls sideways, falls off the screen, doesn't load or logs an error. `npx playwright show-report` in `website/`
  shows the screenshots.
- **Type checks** fail only on new errors. Known ones are listed in `pyrefly-baseline.json`. After you fix some, run
  `make type-baseline`.

After you change a database model, `make migration MSG="add away dates"` writes the migration and `make migrate`
applies it.

## Where things are

| Folder | What's in it |
|---|---|
| `api/` | The API, built with Litestar. Each feature has a folder in `api/src/sidequest_api/domain/`. Migrations are in `api/src/sidequest_api/lib/migrations/`. |
| `website/` | The site, built with Astro. Pages are in `src/pages/`, page scripts in `src/scripts/`, paintings in `assets/`. |
| `packages/sidequest-common/` | The database models, the shape of every API request and reply, and the SQL loot rules. The bot uses it too. |
| `tests/` | Python tests. |
| `website/e2e/` | Browser tests. |

With the API running, `/schema` lists every route with what it takes and returns; `/api-reference/` on the site shows
the same thing, themed to match, with routes grouped by who calls them (public, members, officers, Game Masters, the
addon's sync tool, MCP, and the Discord bot).

## How the pieces talk

- **The bot** calls `/api/guilds/{guild_id}/...` with the shared `API_KEY`. About once a minute it asks what changed
  (new events, sign-ups, who should hold which role) and reports what happened in Discord (button clicks, voice
  channels, name and role changes). A change on either side reaches the other within about a minute.
- **The addon** records raid nights in game. An officer sends one to the site from `/officers/sync/` by pasting a
  `SQX1:` string, uploading the addon's save file, running `sidequest-sync`, or running
  [SideQuest Companion](https://github.com/SideQuest-Guild/companion), a tray app that uploads on its own and stages
  the import back. The site sends points back as an `SQI1:` string for `/sq import`. Both formats are in
  `packages/sidequest-common/src/sidequest_common/schemas/` (`epgp.py` and `guild_hub.py`).
- **The bot pins `sidequest-common` to a commit of this repo.** If you change a schema the bot uses, keep the old
  fields working until the bot moves to the new commit.
- **Recruitment drives are additive.** The bot must deploy on a `sidequest-common` commit that has
  `EventKind.RECRUITMENT` before anyone creates a drive on the site; an older bot parses `kind` as a fixed enum and
  fails on an unrecognized value.

## How the features work

**Raid parses and pickup groups.**

Use **Pull reviews** to compare damage and healing. SideQuest compares successful attempts on the same boss, difficulty and group size. Summons count toward their owner. The comparison uses each character's best rate in the same class and dominant talent tree. At least five distinct characters with a positive rate are needed for a percentile. Ties split the difference. An unknown or tied tree gets no percentile. A wipe still shows throughput, deaths and cooldowns, but doesn't set records. The pull view stops at that attempt; the leaderboard includes later kills.

These are SideQuest numbers, not global ranks. For public rankings use the [Forever Logs Uploader](https://foreverlogs.gg/live-log-uploader) or [Warcraft Logs client](https://www.warcraftlogs.com/client/download). Configure sharing in the official client separately.

The site sorts a raid with fewer than half the group in the guild as a PUG. Its pulls post to Discord like any raid. To keep a run out of Discord, choose PUG mode in Companion **before** the pull. Only the uploader can browse **My PUGs** and its leaderboard. Anyone with a shared review link can still see that report, its participants' progression and adjacent attempts that night. Pickup logs get the same AI notes as guild raids. They never feed guild standings or weekly stories. Other uploaders choose their own sharing settings.

**Events.** Each event on the site gets a Discord event and a thread in the events forum. The thread has Going, Maybe
and Can't buttons, so members can sign up from either place. Edits on the site reach Discord in about 15 seconds,
and edits in Discord reach the site at once. A repeating event keeps its next 14 days filled in as ordinary events,
each with its own sign-ups.

**Recruitment drives.** A drive is a 14-day event (`kind: "recruitment"`) with no sign-ups: invites come from the
in-game guild log, which officers' addons read on their roster sweep and send in their export, so members don't need
the addon. The thread's starter post shows a live
leaderboard instead of Going/Maybe/Can't buttons, and the bot shouts out a recruit once they qualify. A recruit
qualifies after staying 7 days, reaching level 10, being new to the guild, and not being the inviter's own alt;
whoever invites the most qualifying recruits wins 10g (ties each win 10g), settled 7 days after
the drive ends and shown on the Officers page's Recruitment tab with a
"Mark paid" button, or via the addon's mail-send button. The qualification engine is
`RecruitmentService.evaluate()` in `api/src/sidequest_api/domain/recruitment/services.py`; it reruns after every
addon import, after the roster sync, and before serving a drive or the payouts list, so it's always safe to call.

**Two kinds of points.** *Renown* is for the Hall of Heroes. Each event is worth some: a raid 10, a dungeon or world
boss 5, leveling and PvP 3, anything else 2, and an officer can change it for one event. *EP and GP* are the SQL loot
points. The addon records them and the site shows them on `/ledger/points/`. In the code and the API, Renown is still
called `ep`. The loot rules and prices are in `schemas/epgp.py`.

**Attendance.** Officers mark who came on the Officers page. Anyone who spent 30 minutes in voice during the event is
ticked already. Every number about who came (Hall of Heroes, badges, Renown, the attendance report) uses one rule,
`attended_condition()` in `api/src/sidequest_api/lib/attendance.py`. Use it for any new one too.

**Incidents and transcripts.** A Quest Master/Guide can ask a reported member for their side: the bot opens a new
private thread with just that member and the handlers, recorded as a `response` case alongside `report` cases. A
report, its responses, and any actions taken can be grouped into a named incident with its own notes and open/closed
status, so officers see the whole story together; one post in `#moderator-only` lists every case in the incident and
stays current. The bot records a report or response thread's messages as they're posted, not just at close, so
officers can reread it later exactly as it happened: an edited message keeps its earlier text, a deleted one stays
readable but marked deleted, and attachments get their own copy on the site (not just Discord's expiring link) up to
10 MiB. A case also keeps the Discord display names the bot saw for the people on it, so it still reads right for
someone with no site account. All of this lives under `/officers/#moderation` and `/officers/#incidents`, Game
Masters only; the API side is `api/src/sidequest_api/domain/cases/` and `api/src/sidequest_api/domain/incidents/`.

**Hall of Heroes and badges.** Seasons are listed in `SEASONS` in `schemas/heroes.py`. Season One starts on November
4, 2026. Each badge is also a Discord role, which the bot grants and announces.

| Badge | How to earn it |
|---|---|
| First Steps | Come to your first guild event. |
| First Raid | Come to your first raid. |
| Raid Regular | Come to 10 raids. |
| Raid Veteran | Come to 25 raids. |
| Perfect Month | Come to every raid in a month that had at least 4. |
| Founding Member | Be on the guild roster before launch. |
| Chatterbox | Reach chat level 10. |
| Top Helper | Come to the most dungeons and leveling groups last month. It moves to the next winner each month. |
| Party Animal | Group up from `#lfg` 50 times, ten minutes or more with at least one other member. |
| Party Leader | Start 25 groups from `#lfg` that others joined. |
| Open Road | Host a first PUG group from `#lfg`: outside players grouped with the guild for ten minutes. |
| Crossroads Host | Host 10 PUG groups from `#lfg` that outside players joined. |
| Caravan Master | Host 25 PUG groups from `#lfg` that outside players joined. |

**Discord roles from the site.** Signing in gives *Signed the Ledger*, and linking Battle.net gives *Battle-Tagged*.
New people who haven't signed in get *At the Gate*. Once a member is confirmed on the in-game roster they get *New
Arrival*, which opens the guild channels: a Game Master confirms them by hand, the roster sync confirms them
automatically when a linked Battle.net character turns up in the guild, or an officer approves their sign-in notice
or runs **Confirm in guild** on them in Discord for someone who never signs in on the site (that still gives *New
Arrival* without *Signed the Ledger*). An officer's removal sticks until an officer confirms them again — the roster
sync never re-confirms it.
The bot checks every member once a minute, and it never hands out a role with moderator powers or one above its own.

**Calendar and away dates.** Each member can get a private calendar link for Google or Apple Calendar with the events
they signed up for. Anyone with the link can read it, so "Make a new link" on `/account/` turns the old one off.
Members can also mark dates they'll be away. The bot gives them *Away on a Quest* for those days, and the raid chart
shows who is away.

**Groups and `#lfg` voice channels.** A locked `#lfg` channel in Discord has one button per kind of group: Dungeon,
Raid, World Boss, Leveling, PvP, Hangout and PUG. Clicking one makes a voice channel right away, and a live card in
`#lfg` shows who's in it. The owner can rename it, set a player cap, lock it, hand it off or end it from buttons in
its own text chat. A channel that sits empty, or that nobody joins, goes away by itself after two minutes. A PUG
group also gets a temporary Discord role and an invite link the creator can share with outside players: joining
through it grants the PUG role and the group's own role, and shows only that group's channel plus
`#sign-the-ledger`. Thirty minutes after a PUG group ends, the bot removes anyone who joined through it and never
signed the ledger or got confirmed; signing it or being confirmed lifts the PUG role right away. The bot reports
each group to the API: who started it, what kind, who was in it and for how long, and who grouped with whom.
Officers see it all on `/officers/#groups`: most grouped, best duos, busiest hours, what gets run most, and a list of
groups with their chat (kept 30 days for moderation, then deleted). Everyone sees a "most grouped" board on
`/heroes/`, and the *Party Animal* and *Party Leader* badges come from it too, as do the *Open Road*, *Crossroads
Host* and *Caravan Master* badges for hosting PUG groups outside players join. A soft-reserves sheet's one-click
Discord group (below) opens the same way and holds its channel open past the usual empty-channel teardown while
its raid is starting. The Discord side is `plugins/group_finder.py` in the bot repo; the API side is
`api/src/sidequest_api/domain/groups/`.

**Sims.** In the Discord **Gear sims** post in `#class-halls`, a member writes a message naming a character and up
to 6 items to try (a Wowhead link, item id, or item name; `slot:` in front picks the slot, `+enchant` after adds an
enchant). For swaps and `wearing:` lines, the sim corrects a single typo when only one item matches and notes
the correction in the result. For ambiguous names, use the item id or Wowhead link instead.
The bot queues it through the API, which takes the character's gear from its Battle.net sheet, runs
[wowsims/forever](https://github.com/wowsims/forever)'s CLI in the web process (one sim at a time per pod, 5,000
runs per scenario), and the bot replies with threat and damage-taken changes for tanks or DPS changes for everyone
else, per target count and mob type, with differences inside two standard errors marked as noise. The sim models
level 60 against generic mobs, not real encounters. Lower-level characters keep their gear but use level-60 stats
and spell ranks. The `/sim` command searches the same catalog as the runner via `GET /api/guilds/{guild_id}/sims/items`.
Healers, enhancement shamans and warlocks can't be simmed yet: wowsims has no healing rotation, and the other two rotations
are only built by the wowsims website. Battle.net doesn't publish talent ranks, so a sim uses the spec's default
talents unless the post gives a talent string. The CLI and its data come from a pinned wowsims/forever commit in the
Dockerfile (`WOWSIMS_DIR`, default `/opt/wowsims`); the API side is `api/src/sidequest_api/domain/sims/`.

**Market report.** A price tracker sends one auction house's numbers to `POST /api/market/feed` about twice an
hour, with its own key (`WEB_MARKET_FEED_KEY`). The feed has each material and crafted item's price, what it sold for
and how many sold a day, plus the recipes. The site keeps only the latest feed and builds the report from it, in
`api/src/sidequest_api/domain/market/`. `gathering.py` says which profession gathers each material, at what skill,
and in which zones. Members read the report on `/market/`. At 10:00 Central the bot posts the day's report to the
channel set with `/marketreport channel`. It skips the post while the data is more than 36 hours old.

**Trading terminal.** At `/terminal/` a signed-in member with the configured role gets the guild's private trading
terminal: their entitlement identity, a default market gathering overview (which profession gathers each material,
at what skill, and in which zones, from `domain/market/gathering.py`, the same table the market report uses), and
the terminal's own gzip-compressed JSON history shards. It's one entry in `WEB_PRIVATE_APPS` (see `.env.example`)
marked `"terminal": true`; at most one app may set that. `GET /api/terminal` returns the identity and overview;
`GET /api/terminal/{name}` serves only its two reserved shard names, `terminal.json.gz` and
`terminal-<integer>.json.gz` (history shards), gzip-encoded. Both routes need a
signed-in session holding the app's configured Discord role; unlike the rest of `/api/private-apps/*`, no sync
token or publisher key reads them, and the generic `/api/private-apps/{slug}/shared/{name}` route refuses to
serve those two reserved names to anyone, so they're only ever read through `/api/terminal/{name}`. `Me.terminal_name`
carries the app's display name (or `null`) so the nav can show or hide the terminal link without a separate request.
Discord links use `/terminal/?house=110&item=123` for a chart, `&view=pulse` instead of the item for the 24-hour
overview, or `&view=flips` for resale candidates. Without a house in the link, the terminal uses the faction
house detected in the signed-in member's own shared scan. Without a match, it uses the member's selection on
this browser, then the guild market report's house. With none of these, an item opens the lowest tracked ask.
Market is the addon's 14-day weighted price. Recent price and lowest ask refer to the selected house's snapshot.

**Post to Discord** shares the selected item or market overview in the guild's `/marketreport channel`.
The bot needs `DISCORD_TOKEN` on the API and permission to send messages, embed links and attach files in
that channel. Anyone there can read the shared image and figures, even without terminal access. The link
opens the same house, metric, range and moving average for authorized members. Posts show the member's
Discord name. The guild can submit two posts per rolling second.

**Soft reserves.** A signed-in guild member can start a sheet at `/softres/` or paste a public Softres.it raid
link for Barrow Deeps, Hyjal Summit or Onyxia's Lair. The import makes a separate copy of the visible picks and
hard reserves. Changes do not sync back to Softres.it. Import after locking the original if you want the final roster. Choose
**Copy for addon** on the sheet to use it in game. If you already shared an empty sheet, open it and use
**Import reserves** to keep its link. This won't overwrite anyone's picks. A raid with no visible picks or
hard reserves won't create a blank sheet.

Players pick their reserves from that raid's loot table, identifying with Discord,
Battle.net, both, or just a typed character name. Members who linked Battle.net through the guild don't need a second
sign-in. The leader and officers can mark bosses down or undo a kill beside the guide and video links, even after
locking the sheet. Defeated bosses collapse without losing picks. Anyone can select a boss's name to see the loot
again without changing the kill status. Under **Leader tools → Boss order & skips**, use **Up** and **Down**
to set the route. **Not this run** hides a boss without marking it dead or deleting reserves. For one wing,
choose **Skip all** and then **Include** its bosses. Use **Copy for addon** again to bring the plan into the game.

To send changes back, the sheet creator or an officer can select **Raids → Reserves → Export to website**
in game, then `/reload` or log out with Companion running. This sends the players, soft and hard reserves,
boss order, skips, kills and loot. For a manual update, paste the `SQR1:` text into **From addon** on the same sheet.
If the website has newer changes, compare the two versions before importing a fresh copy into the addon.

**Limits.** Under **Leader tools → Settings**, set how many players may reserve an item, how often one player may
reserve the same one, whether everyone signs in (one character each), and whether players can only reserve what their class
can use. **•••** beside an item holds its own rules: hard reserved or for disenchant, a note, a player limit and classes.
**Extra reserves** gives a player, class or role more picks. The leader's own edits ignore these limits. All of them except
the sign-in rule sync with the addon.

When adding or editing a player, search by item name, boss, slot or item ID. The leader can fix a name or class, see
who changed what and when under **Leader tools → History**, and copy either the `SQS1:` string for the SideQuest
addon (shows reservations against the live raid roster and announces reservers when loot drops) or a CSV.
`make softres-loot` refreshes the raid guides
and reserve lists together from OneForAll and [wowtbc.gg](https://wowtbc.gg/warcraftforever/loot-tables/raids/).
**End raid** (on the sheet, or under **Reserves → History** in the addon) locks the sheet and marks bosses with a kill or
loot down. The **Raid recap** lists each boss in kill order with who got what. Loot comes from the leader's addon, which
also reads Gargul awards. Kill times come from uploaded pulls. Loot is saved even when newer website picks block a sync.
A deleted sheet stays under **Recently deleted** on `/softres/` for 30 days. Its creator or an officer can restore it
with the same link, picks and history. The bot's daily purge then erases it.
Unassigned drops have a known raid but no confirmed boss. When Battle.net doesn't list a drop yet, its item page
shows the raid and slot. A leader can add a missing item to a sheet. The leader (or an officer) can also click **Start
Discord group** to have the bot open the same PUG voice/chat group as `#lfg`'s PUG button, named after the sheet;
the 24-hour invite shows on the sheet for every visitor, goes in the copied Discord post and the `SQS1:` string,
and the addon whispers it with the sheet link. Anyone can join that group's voice channel to listen, but only its
raid's people (and anyone with the sheet's linked character) can talk until the owner opens the mic; a leader who
instead opened a PUG raid group from `#lfg` can start its sheet from the group's own chat, already linked.

**Your data.** If you start keeping something new about members, add it to `/privacy/` and make `delete_account` in
`api/src/sidequest_api/domain/members/services.py` remove it.

## MCP access for officers

Officers can let Claude Code, omp or any other MCP client work on the guild for them: look up members, read and
post in channels, post announcements, make, change or cancel events, and look up game items and who in the guild
looted them. Game Masters can also make a Discord text channel, with its access copied from an existing channel and
placed right below another one. Make a token on `/officers/` under
**Claude / MCP access**, then run:

```sh
claude mcp add --transport http sidequest https://sidequest-guild.com/api/mcp --header "Authorization: Bearer <token>"
```

- The site shows the token once and keeps only a scrambled copy. Revoke it on the same page.
- It works only while you are an officer. A few tools, such as the attendance report and making a channel, need a
  Game Master.
- No tool can hand out or take away a role with moderator powers, a role another app manages, or a role above the
  bot's own.
- Everything a token does shows in the log on `/officers/#log`, under your name.
- The site calls Discord with the bot's token (`DISCORD_TOKEN`). Without it, the Discord tools say so and the rest
  work.

The code is in `api/src/sidequest_api/domain/mcp/`.

## Sign-in

**Discord.** In the Discord Developer Portal, open the Game Master app, then OAuth2. Add the redirect
`http://localhost:8000/auth/discord/callback` (on the live site, `https://sidequest-guild.com/auth/discord/callback`).
Copy the client ID and secret into `WEB_DISCORD_CLIENT_ID` and `WEB_DISCORD_CLIENT_SECRET`, and set
`WEB_SESSION_SECRET` to a long random string. Without it, everyone is signed out each time the API restarts.

**Battle.net.** Make a client at [develop.battle.net](https://develop.battle.net/access/clients) with the redirect
`http://localhost:8000/auth/battlenet/callback`, and copy its ID and secret into `WEB_BATTLENET_CLIENT_ID` and
`WEB_BATTLENET_CLIENT_SECRET`. The site asks only for the BattleTag. It can't read characters yet, because Blizzard
hasn't said whether Forever will be in its API.

## Deploying

Push to `main`. When CI passes, Cabotage builds the Docker image, runs the migrations, then starts the new version.
It takes about 13 minutes. Two things to know:

- A push deploys only if its newest commit changes app files. A commit that touches only `.github/` deploys nothing,
  even if older commits under it were never deployed.
- For a minute the old and new versions run side by side, and the migrations run first. So a migration must work
  with the old code too: give new columns a default or let them be empty.

After each deploy, the **Deployed** workflow clears Cloudflare's cache and runs the browser tests against the live
site. `gh run list --workflow deployed.yml` shows how it went. Each deploy also starts two or three runs that skip
themselves, so look for the one that didn't.

The `Procfile` has two processes from the same image: `release` runs the migrations, and `web` serves the API and the
site. The health check path is `/health/live`. Settings for the live site:

| Setting | Value |
|---|---|
| `DB_URL` | `postgresql+asyncpg://...?ssl=verify-full`, built from the database's `SIDEQUEST_PG*` settings |
| `PGSSLROOTCERT` | the database's `SIDEQUEST_PGSSLROOTCERT` |
| `API_KEY` | a long random string, the same one the bot uses |
| `WEB_BASE_URL` | `https://sidequest-guild.com` |
| `WEB_COOKIE_SECURE` | `true` |
| `WEB_SESSION_SECRET` | at least 32 characters |
| `WEB_DISCORD_CLIENT_ID`, `WEB_DISCORD_CLIENT_SECRET` | the Discord app |
| `WEB_BATTLENET_CLIENT_ID`, `WEB_BATTLENET_CLIENT_SECRET` | the Battle.net client |
| `WEB_WCL_CLIENT_ID`, `WEB_WCL_CLIENT_SECRET` | a [Warcraft Logs](https://www.warcraftlogs.com/api/clients/) v2 client, for percentiles |
| `WEB_OFFICER_ROLE_IDS`, `WEB_GM_ROLE_IDS` | only to change who counts as an officer or Game Master |

To run the whole thing in Docker on your computer, use `make docker-up`, and `make docker-down` to stop it.

### Cloudflare

Cloudflare answers almost every request itself, so the server rarely sees a visitor.

| What | How long Cloudflare keeps it |
|---|---|
| `/_astro/*` (scripts, fonts, pictures) | a year. The file names change with every build. |
| Pages | a minute. After that it shows the copy it has while it fetches a new one. |
| `/api/discord/live` | 15 seconds. Everyone sees the same counts. |
| `/api/modelviewer/*` (the 3D viewer's model files, relayed from Wowhead) | never kept yet: the route asks for a month, but the cache rule doesn't list it. Browsers keep them a week. |
| Everything else in `/api/` and `/auth/` | never kept |

Cloudflare can cache downloads by file extension even outside the page rule. Private app and terminal responses
explicitly forbid browser and edge storage, including redirects and errors. Public pages skip the session so they
cannot share cookies. The cache rule is "Pages and live counts at the edge" on the `sidequest-guild.com`
zone. It ignores the query string, so every `/events/detail/?id=...` is one page. Smart Tiered Cache, 0-RTT and Early
Hints are on.

### Page scripts and the offline copy

Links change the page without a full reload. A page script must start with `onPage` from
`website/src/scripts/page.ts`, or it runs only on the first page a visitor opens.

After the first visit, a service worker (`website/service-worker/sw.js`) keeps pages, scripts and fonts on the
device. The 3D replay and API reference renderers are cached on first use. Public data shows from the device first and updates when the fresh
copy arrives. The saved data is deleted on every sign-up, edit, sign-in and sign-out, so nobody sees another
person's data. To turn the service worker off, set `SERVICE_WORKER = false` in `website/astro.config.mjs` and deploy.
It deletes its copies and removes itself.
