# Changelog

## Unreleased

- An item can take **no reserves** at all, so everyone rolls when it drops. Pick it under the item's **Rules**, or in game
  under **Pick items**.
- **A reason for each type you hard reserve**, like "repair bots" for greens and blues, under **Plan run & rules**. Types
  without one still use the general reason.
- **A page of every upcoming raid in a Discord server**, with how full each one is. Signup posts and pages link to it, and
  anyone with the link can open it. Server admins can turn it off under **Discord servers**.

## v0.3.0 (2026-12-31)

- **Raid signups in Discord.** Post one in any server with the bot, for a soft reserve sheet or an MS > OS raid. People
  answer with a button for their role, or Bench, Late, Tentative or Absence, and the site shows who's coming.
- **Signup reminders, repeating raids and an automatic bench.** Pick a reminder and everyone coming is pinged before the
  start. A raid can repeat every week or every 2 weeks, with a new reserve sheet each time. When a seat opens up, whoever
  is waiting for one gets it, and a ping.
- **Role limits and moving people.** A signup can cap its tanks, healers and DPS, and leaders move anyone between roles and
  the bench, on the site or in Discord. The signup's page opens with the date, time and a count for each role.
- **Signup assistants.** Leaders pick people to help run a raid: they can move people, close signups and ping everyone, but
  not change or cancel the raid. The signup's page also names its Discord channel and has an icon for each role.
- **Discord servers:** add the bot to your own server and choose who can post signups, where they go, and whether pull
  reviews are posted for every raid, chosen raids or none.
- Raid leaders can take any single item, such as a mount or a token, off the table with a **Hard reserve** button on the
  item. It was a small "HR" before, and marking several quickly could lose some.
- The Ledger names every item handed out, with its icon and quality color. Shards, books, crates and other items outside
  the raid's drop table showed as a number.
- Warcraft Logs percentiles on pull reviews and character pages: each player's parse for that very kill and their best on
  the boss, beside their DPS or HPS too, plus a **Parses** tab with every boss. Healers are ranked by healing. Several kills added
  together show the average.
- **Trends** on a character's page: their DPS or HPS and how long they stayed alive in every logged pull of each boss,
  wipes included, with each night next to the one before. Guild members only.
- Raiders a boss charmed count as themselves on pull reviews. They were lumped together as "Unowned summons", with no
  name, parse or trend.
- A pull review opens with what went wrong: the deaths the raid never recovered from, what those players were going
  through, the raid guide's advice, and how the pull compares with the night's other tries. **Copy for Discord** puts it
  in a message.
- **Before the pull** lists who had no flask, elixir or food, and which class buffs they were missing. Needs Companion
  0.18.
- Every pull review gets AI coaching notes, and PUG raids post in Discord like guild raids. Turn on PUG mode in Companion
  before the pull to keep a run out of Discord.
- Protection paladins count as tanks on a pull review even when the other tank took most of the hits.
- Player rankings on a pull review show the top 5, with a button for everyone.
- The Ledger is one screen instead of a long scroll. Pick a past raid to see its bosses in kill order with what they
  dropped, then a boss or a player to see only their loot. Each raid links its raid report and pull reviews. **Loot** lists everything won, by player. Guild members only.
- Whoever ran a raid, or an officer, can hide it from the Ledger and bring it back. Raids where nothing died and nobody
  won anything are left out.
- SQL standings, rules and the calculator are off the Ledger until the guild decides on SQL.
- Soft-reserve sheets can limit how many players reserve an item and how often one player may reserve it, for the whole
  sheet or one item.
- Leaders can keep an item for certain classes, mark it for disenchant, and add a note such as who it's for.
- Give a player, class or role extra reserves under **Leader tools → Extra reserves**.
- Sheets can require everyone to sign in, one character each, and reserve only what their class can use.
- Hard reserve or disenchant whole types under **Plan run & rules**, now including greens and blues, with a reason.
- These limits sync with the SideQuest addon, both ways.

- Download SideQuest Express 1.3.0 from the Addons page. It adds **Dungeon Only: 13–60**, a route for leveling in
  dungeons with a group.

- The terminal opens on your detected auction house and shows the addon's 14-day market price separately
  from the recent price and lowest ask. Shared charts still open on the sender's house.

- Battle.net now links your SideQuest roster characters even before the addon sees them. In **Account → Characters**,
  choose **Refresh from Battle.net** to find other alts and link them without typing their names.

- PvP recognizes full character names in earlier battlegrounds. Check the guild record and rankings beside match
  history, then open a match to compare teams and find a player's results.

- Browse items, quests, achievements and recipes in compact Library sheets. Pick a zone, category or profession
  beside the results instead of scrolling past the entire list.
- Sign up for events with a linked character or enter another name. For social events like Movie Night,
  you can use your Discord display name instead.

- Open a player's character sheet from their name in raid damage, healing, deaths, and gear tables.
- Character sheets open with gear around the 3D model. Choose **Show stats** to see attributes instead.
- Guild members can open **History** on a character sheet for raid reports, pull reviews, recorded attendance, and
  battleground scoreboards.
  Pickup runs appear only for the member who uploaded them.

- Shared soft-reserve sheets guide players through character selection, planned bosses and loot picks.
  Leaders can set the rule for extra bosses under **Plan run**. **Advanced mode** keeps the full sheet available.

- 3D replay markers now stay at players’ feet. Choose **Spread markers** to inspect a stack.
  Longer runs between sparse log entries no longer squeeze into the final second.

- The Herald now checks the current guild roster before naming characters in Milestones and Standout Loot.

- Pull reviews now show each player's rotation, gear and talent choices alongside their DPS or healing.
  New combat logs support comparing damage builds in WoWSims.

- Account → Apps now offers the addon ZIP alongside desktop downloads when a private app includes both.

- Search loot history on the Ledger, see awards and GP by raider, filter to your own wins, and export matching awards as CSV.
- Officer imports now identify the winning character and include the reason for council awards.

## v0.2.0 (2026-10-30)

### New

- The game-import route accepts a sync token, and calendar events say their kind and your sign-up status
- SideQuest Companion sign-in and sync tokens open to every guild member
- The API reference groups routes by who can use them, names and describes each one in plain words, and runs full width

### Fixed

- The service worker can precache the Companion sign-in redirect page
- The device authorizations migration follows the forever_feed_channel migration, not a sibling of it
- The Online now roster's long single-word names fit their two-line wrap in every browser
- The homepage nav sits at the same height as every other page, reads clearly over the painting, and the Guild menu links to the docs and the API reference
- The API reference no longer lists the routes that serve the reference itself
## v0.1.0 (2026-10-30)

### New

- Initial SideQuest guild platform
- Member hub, Docker image, litestar-vite dev serving
- Link Battle.net accounts and give officers a member list
- Mobile menu, 44px targets, text panel, back-to-top
- Two-way sync between site raids and Discord scheduled events
- Guild events with kinds and repeating schedules; rotating bot status line
- Live voice channel counts and online total in the Discord band
- Discord roles for site sign-in and Battle.net link
- Answer Alex's mentions, once every four hours
- DELETE /api/me erases the member and their event sign-ups
- Guild rules, privacy and terms pages; delete account on /account/
- Gate role for members who haven't signed in on the site
- Officers confirm members on the guild roster to open the member channels
- Class halls follow role holders into their forum post; role menus in guild gold
- Discord interest on event pages and an events forum post per event
- Event forum sign-up comments @-mention the member and quote their comment
- GM console API — members, activity log, moderation cases and an officer audit trail
- Every inner page is a room of the citadel, with a GM console on the officers page
- Drop the channel list from the homepage Discord band, keep the online count
- Events carry attendance EP, preset per kind with an officer override, plus a transmog kind
- One nav on every page, sized like the homepage; the Officers link only for signed-in officers
- Event details and rosters for signed-in members only; addons say whether SideQuest made them
- Discord name, nickname, avatar and role changes reach the site; GM roster shows usernames
- New sign-ups post to officers with Approve and More info; deleting an account erases chat XP
- Voice hearths on the homepage; paintings ship as AVIF with a blur-up, and hashed assets cache for a year
- Deleting a site account strips the member's Discord roles and returns them to the gate
- Links swap the page in place instead of reloading; every page script starts and stops with its page
- New guests get a private welcome DM on sign-in, and a pinned Start here button shows it again
- Discord sign-ups, weekly board, calendar feed, away dates, recruiting, Hall of Heroes with badge roles, raid group builder, attendance report, online-now roster
- Role icons for every rank, class, gate and badge role; the bot keeps badge role icons and shows them on announcements
- A Raiding page (sign-ups, EPGP and soft-reserve loot, alts, attendance, FAQ) linked from the nav; officers console pairs line up and Recruiting uses the full width
- EPGP loot ledger and guild hub synced from the SideQuest addon: raid sessions, boss kills, loot and EP/GP standings; roster, crafters, bank log, news, announcements to Discord, recruits and in-game sign-ups; Ledger and Guild pages, officers' sync console
- Progression loot is SQL (SideQuest Loot), our EPGP plus loot council mix, with the decided rules on the raiding page; guild participation points are now Renown; GitHub link in the footer
- The homepage addons band links to the guild's addon on CurseForge and its source
- Officers can connect Claude Code or omp to the guild through an MCP endpoint
- An API page shows the API reference in the site's own style, linked from the footer
- The nav is a short bar: Events, Raids, Guild and Addons, with Raids and Guild opening one shared quest-log panel that slides between them, a Discord icon and your account chip; phones get a full-height menu
- Guild config gains forever_feed_channel_id, where the bot posts WoW: Forever news

### Fixed

- Keep link-role sync alive when the bot deploys before the API
- Stack member and series row actions on phones
- Keep the /linkroles description under Discord's 100-character limit
- Event titles, notes, raid chart and header fit phones
- An API response in the wrong shape is an APIError, so bot loops survive rolling deploys
- Events already on Discord get their forum post once the forum is set
- The phone homepage hero spans the screen again, and the sign-in plaque fits 320px phones
- Members a Quest Master approves get the New Arrival role; the bot was never told who was approved
- The events page only asks signed-out visitors to sign in; note when Cabotage skips a deploy
- The Hall of Heroes lists the whole roster and badge holders before anyone earns EP; account deletion is a red Danger Zone with an in-page confirmation that says it removes your Discord roles
- The recruiting band lays roles and classes out as even rows of three cards instead of one ragged strip
- Remove a node_modules symlink committed by mistake, which broke the image build; .gitignore now ignores node_modules links too
- The bot's Approve route confirms the notice's member by site id, not the clicking GM
- Long names in the homepage Online now roster no longer run into each other; each person's slot grows to fit, wraps, and shows the full name on hover

### Faster

- Homepage plates as AVIF, API calls start with the HTML, one /api/me per page, prerender on hover
- Pages and live counts cache at Cloudflare's edge, never carry a session cookie, and inline their CSS
- A service worker serves pages, scripts, fonts and paintings from the device and shows public data before refreshing it
