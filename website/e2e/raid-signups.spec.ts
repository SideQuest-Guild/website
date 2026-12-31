import { DISCORD_SERVERS, MEMBER, OFFICER, RAID_SIGNUP, RAIDS_PAGE_ID, SOFTRES_SHEET } from "./data";
import { expect, test } from "./fixtures";
import type { RaidSignup, SignupCreate } from "../src/scripts/raid-signups";

const signup = `**/api/raid-signups/${RAID_SIGNUP.id}`;

test("an MS > OS signup goes to the picked server and channel, then shows who's coming", async ({ page, site }) => {
  // Someone from another server: signups aren't only for the guild.
  site.signIn({ ...MEMBER, is_guild_member: false });
  let sent: SignupCreate | null = null;
  await page.route("**/api/raid-signups", (route) => {
    sent = route.request().postDataJSON() as SignupCreate;
    return route.fulfill({ status: 201, json: { ...RAID_SIGNUP, message_url: null } });
  });
  // As the bot's /signup button opens it.
  await page.goto("/signups/?server=777000&channel=9001");
  await expect(page.getByLabel("Soft reserve: also makes the reserve sheet")).toBeDisabled();
  await expect(page.locator("#su-channel")).toHaveValue("9001");
  await page.locator("#ns-raid").selectOption({ label: "Hyjal Summit" });
  await page.locator("#ns-title").fill("Pures Hyjal PUG");
  await page.locator("#ns-starts").fill("2027-01-02T23:00");
  await page.locator("#ns-description").fill("12/13 minimum");
  await page.locator("#su-hours").fill("2.5");
  await expect(page.getByLabel("Reminder").first()).toHaveValue("30");
  await page.locator("#su-tanks").fill("2");
  await page.locator("#su-healers").fill("0");
  await page.locator("#su-reminder").selectOption({ label: "1 hour before" });
  await page.locator("#su-repeat").selectOption({ label: "Every week" });
  await page.getByLabel("Post this raid's pull reviews there too").check();
  await page.getByRole("button", { name: "Post signup" }).click();

  await expect(page).toHaveURL(`/signups/?id=${RAID_SIGNUP.id}`);
  const local = await page.evaluate(() => new Date("2027-01-02T23:00").toISOString());
  expect(sent).toMatchObject({
    server_id: "777000",
    channel_id: "9001",
    title: "Pures Hyjal PUG",
    description: "12/13 minimum",
    raid: "hyjal-summit",
    loot: "msos",
    softres_code: null,
    starts_at: local,
    duration_minutes: 150,
    pull_reviews: true,
    max_tanks: 2,
    max_healers: 0,
    max_dps: null,
    reminder_minutes: 60,
    repeat_days: 7,
    timezone: await page.evaluate(() => new Intl.DateTimeFormat().resolvedOptions().timeZone),
  });
  const tanks = page.locator(".signup-group", { hasText: "Tanks" });
  await expect(tanks.locator("li")).toHaveText([/Legs/]);
  await expect(page.locator(".signup-group", { hasText: "Late" })).toContainText("Idio");
  await expect(page.locator("#signup-counts li")).toHaveText(["Tanks1/2", "Healers2/2", "DPS3", "Everyone6/20"]);
});

test("a new sheet can post its signup, and a failed post never makes a second sheet", async ({ page, site }) => {
  site.signIn(MEMBER);
  let sheets = 0;
  page.on("request", (request) => {
    if (request.method() === "POST" && new URL(request.url()).pathname === "/api/softres") sheets += 1;
  });
  await page.route("**/api/raid-signups", (route) =>
    route.fulfill({ status: 403, json: { detail: "You can't post signups in that server" } }),
  );
  await page.goto("/softres/");
  await page.locator("#sr-title").fill("Hyjal");
  await page.locator("#su-server").selectOption({ label: "Pures Pugs" });
  await expect(page.locator("#su-channel")).toHaveValue("9002");
  await page.getByRole("button", { name: "Create sheet" }).click();
  await expect(page.locator("#softres-create-status")).toHaveText("Set a start time to post a signup.");
  expect(sheets).toBe(0);

  await page.locator("#sr-starts").fill("2027-01-02T23:00");
  await page.getByRole("button", { name: "Create sheet" }).click();
  await expect(page.locator("#softres-create-status")).toContainText("You can't post signups in that server");
  await expect(page.locator("#softres-create-form")).toBeHidden();
  await expect(page.getByRole("link", { name: "Try the signup again" })).toHaveAttribute("href", /\/signups\/\?sheet=/);
  expect(sheets).toBe(1);
});

test("the leader closes signups, and cancelling takes a second press", async ({ page, site }) => {
  site.signIn(MEMBER);
  let current: RaidSignup = { ...RAID_SIGNUP };
  const changes: object[] = [];
  await page.route(signup, (route) => {
    if (route.request().method() === "PATCH") {
      const change = route.request().postDataJSON() as Partial<RaidSignup>;
      changes.push(change);
      current = { ...current, ...change };
    }
    return route.fulfill({ json: current });
  });
  await page.goto(`/signups/?id=${RAID_SIGNUP.id}`);
  await page.getByRole("button", { name: "Close signups" }).click();
  await expect(page.getByRole("button", { name: "Reopen signups" })).toBeVisible();
  await page.getByRole("button", { name: "Cancel the raid" }).click();
  expect(changes).toEqual([{ closed: true }]);
  await page.getByRole("button", { name: /Really cancel/ }).click();
  await expect(page.locator("#signup-state")).toHaveText("This raid was cancelled.");
  expect(changes).toEqual([{ closed: true }, { cancelled: true }]);
});

test("a cancelled raid that repeats can still be stopped, and an edit shows its reminder", async ({ page, site }) => {
  site.signIn(MEMBER);
  let current: RaidSignup = { ...RAID_SIGNUP, repeat_days: 14, reminder_minutes: 120 };
  const changes: Partial<RaidSignup>[] = [];
  await page.route(signup, (route) => {
    if (route.request().method() === "PATCH") {
      const change = route.request().postDataJSON() as Partial<RaidSignup>;
      changes.push(change);
      current = { ...current, ...change };
    }
    return route.fulfill({ json: current });
  });
  await page.goto(`/signups/?id=${RAID_SIGNUP.id}`);
  await expect(page.locator("#signup-facts")).toContainText("every 2 weeks");
  await page.getByRole("button", { name: "Edit" }).click();
  await expect(page.locator("#se-reminder")).toHaveValue("120");
  await expect(page.locator("#se-repeat")).toHaveValue("14");
  await page.locator("#se-reminder").selectOption({ label: "None" });
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.locator("#signup-leader-status")).toContainText("Saved.");
  expect(changes[0]).toMatchObject({ reminder_minutes: 0, repeat_days: 14 });
  expect(changes[0], "the raid keeps the time zone it was set up in").not.toHaveProperty("timezone");

  await page.getByRole("button", { name: "Cancel the raid" }).click();
  await page.getByRole("button", { name: "Really cancel just this raid?" }).click();
  await expect(page.locator("#signup-state")).toContainText("The next one is still posted");
  await expect(page.getByRole("button", { name: "Edit" })).toBeHidden();
  await page.getByRole("button", { name: "Stop repeating" }).click();
  await expect(page.locator("#signup-leader")).toBeHidden();
  await expect(page.locator("#signup-state")).toHaveText("This raid was cancelled.");
  expect(changes.slice(1)).toEqual([{ cancelled: true }, { repeat_days: 0 }]);
});

test("the leader benches someone, seats someone else, and lifts a role limit", async ({ page, site }) => {
  site.signIn(MEMBER);
  let current: RaidSignup = { ...RAID_SIGNUP };
  const moves: [string, unknown][] = [];
  let edited: Partial<RaidSignup> = {};
  await page.route(signup, (route) => {
    if (route.request().method() === "PATCH") {
      edited = route.request().postDataJSON() as Partial<RaidSignup>;
      current = { ...current, ...edited };
    }
    return route.fulfill({ json: current });
  });
  await page.route(`${signup}/people/*`, (route) => {
    const id = new URL(route.request().url()).pathname.split("/").at(-1) ?? "";
    const { to } = route.request().postDataJSON() as { to: "tank" | "bench" };
    moves.push([id, to]);
    if (id === "person-6") return route.fulfill({ status: 404, json: { detail: "They're no longer on this signup" } });
    const people = current.people.map((person): RaidSignup["people"][number] => {
      if (person.id !== id) return person;
      return to === "bench" ? { ...person, status: "bench" } : { ...person, status: "going", role: to };
    });
    current = { ...current, people };
    return route.fulfill({ json: current });
  });
  await page.goto(`/signups/?id=${RAID_SIGNUP.id}`);
  await expect(page.locator("#signup-when")).toContainText("11:00 PM");
  await expect(page.locator(".signup-move")).toHaveCount(0);
  await page.getByRole("button", { name: "Move people" }).click();
  await expect(page.locator(".signup-move"), "not the one who can't come").toHaveCount(6);
  await page.getByLabel("Move Ed Villa").selectOption({ label: "Bench" });
  await expect(page.getByRole("heading", { name: "Bench 1" })).toBeVisible();
  await expect(page.locator("#signup-leader-status")).toHaveText("Ed Villa: Bench.");
  await page.getByLabel("Move Beast").selectOption({ label: "Tank" });
  await expect(page.locator("#signup-counts li").first()).toHaveText("Tanks2/2");
  await page.getByLabel(/^Move Trev/).selectOption({ label: "Healer" });
  await expect(page.locator("#signup-leader-status")).toHaveText("They're no longer on this signup");
  await expect(page.getByLabel(/^Move Trev/)).toBeEnabled();
  expect(moves).toEqual([
    ["person-1", "bench"],
    ["person-2", "tank"],
    ["person-6", "healer"],
  ]);

  await page.getByRole("button", { name: "Edit" }).click();
  await expect(page.locator("#se-tanks")).toHaveValue("2");
  await page.locator("#se-tanks").fill("");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.locator("#signup-counts li").first()).toHaveText("Tanks2");
  expect(edited).toMatchObject({ max_tanks: null, max_healers: 2, max_dps: null });
});

test("the leader adds and removes an assistant", async ({ page, site }) => {
  site.signIn(MEMBER);
  let current: RaidSignup = { ...RAID_SIGNUP };
  await page.route(signup, (route) => route.fulfill({ json: current }));
  await page.route(`${signup}/assistants`, (route) => {
    expect(route.request().postDataJSON()).toEqual({ person_id: "person-2" });
    const beast = { id: "helper-2", name: "Beast", person_id: "person-2" };
    current = { ...current, assistants: [beast, ...current.assistants] };
    return route.fulfill({ json: current });
  });
  await page.route(`${signup}/assistants/helper-1`, (route) => {
    expect(route.request().method()).toBe("DELETE");
    current = { ...current, assistants: current.assistants.filter(({ id }) => id !== "helper-1") };
    return route.fulfill({ json: current });
  });
  await page.goto(`/signups/?id=${RAID_SIGNUP.id}`);
  await expect(page.locator("#signup-facts")).toContainText("led by Legs · with Pure Slav · Pures Pugs · #hyjal");
  await expect(page.locator(".signup-group h4 .ico")).toHaveCount(4);
  await page.getByRole("button", { name: "Assistants" }).click();
  const menu = page.getByLabel("Add an assistant");
  await expect(menu.locator("option", { hasText: "Pure Slav" }), "already one").toHaveCount(0);
  await menu.selectOption({ label: "Beast" });
  await expect(page.locator("#signup-facts")).toContainText("with Beast, Pure Slav");
  await page.getByRole("button", { name: "Remove Pure Slav" }).click();
  await expect(page.locator("#signup-facts")).toContainText("with Beast · Pures Pugs");
});

test("an assistant moves people and closes signups, but can't change the raid", async ({ page, site }) => {
  site.signIn(MEMBER);
  await page.route(signup, (route) =>
    route.fulfill({ json: { ...RAID_SIGNUP, can_manage: false, repeat_days: 7 } satisfies RaidSignup }),
  );
  await page.goto(`/signups/?id=${RAID_SIGNUP.id}`);
  await expect(page.getByRole("button", { name: "Close signups" })).toBeVisible();
  await page.getByRole("button", { name: "Move people" }).click();
  await expect(page.locator(".signup-move")).toHaveCount(6);
  for (const name of ["Edit", "Assistants", "Stop repeating", "Cancel the raid"]) {
    await expect(page.getByRole("button", { name, exact: true })).toBeHidden();
  }
});

test("a visitor sees the raid but no leader tools", async ({ page, site }) => {
  site.signIn(null);
  await page.route(signup, (route) =>
    route.fulfill({ json: { ...RAID_SIGNUP, can_manage: false, can_assist: false } }),
  );
  await page.goto(`/signups/?id=${RAID_SIGNUP.id}`);
  await expect(page.getByRole("link", { name: "Sign up in Discord" })).toBeVisible();
  await expect(page.locator("#signup-leader")).toBeHidden();
});

test("a server manager chooses who posts and which raids get pull reviews", async ({ page, site }) => {
  site.signIn(MEMBER);
  let saved: object | null = null;
  await page.route("**/api/servers/777000", (route) => {
    saved = route.request().postDataJSON() as object;
    return route.fulfill({ json: { ...DISCORD_SERVERS.servers[0], raids_page_id: null } });
  });
  await page.goto("/servers/");
  const managed = page.locator('[data-server="777000"]');
  const raids = page.getByRole("link", { name: "Upcoming raids" });
  await expect(raids, "only the server with its page on").toHaveCount(1);
  await expect(raids).toHaveAttribute("href", `/servers/raids/?id=${RAIDS_PAGE_ID}`);
  await managed.getByLabel("Show upcoming raids to anyone with the page's link").uncheck();
  await managed.getByLabel("Trusted").check();
  await managed.getByLabel("For every raid signed up here").check();
  await managed.getByLabel("Post them in").selectOption({ label: "#pull-reviews" });
  await managed.getByRole("button", { name: "Save" }).click();
  await expect(managed.getByText("Saved.")).toBeVisible();
  expect(saved).toEqual({
    signups_enabled: true,
    signup_channel_id: "9002",
    organizer_role_ids: ["8001", "8002"],
    pull_reviews: "all",
    pull_channel_id: "9002",
    raids_page: false,
  });
  await expect(raids).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Save" })).toHaveCount(1);
});

test("a signup leads to its server's upcoming raids, open to anyone with the link", async ({ page, site }) => {
  site.signIn(null);
  await page.goto(`/signups/?id=${RAID_SIGNUP.id}`);
  await page.getByRole("link", { name: "All raids in this server" }).click();
  await expect(page).toHaveURL(`/servers/raids/?id=${RAIDS_PAGE_ID}`);
  await expect(page.getByRole("heading", { name: "Pures Pugs" })).toBeVisible();
  const raids = page.locator(".server-raid");
  await expect(raids).toHaveCount(4);
  await expect(raids.nth(0)).toContainText("Under way");
  await expect(raids.nth(1)).toContainText("Hyjal Summit · led by Legs · #hyjal · MS > OS");
  await expect(raids.nth(1).locator("li")).toHaveText(["Tanks1/2", "Healers2/2", "DPS3", "Everyone6/20"]);
  await expect(raids.nth(2)).toContainText("Signups closed");
  await expect(raids.nth(3)).toContainText("Cancelled");
  await expect(raids.nth(3).locator("li")).toHaveCount(0);
  await raids.nth(1).getByRole("link").click();
  await expect(page.locator("#signup-title")).toHaveText(RAID_SIGNUP.title);
});

test("a server's raids page says when there are none, or when it's turned off", async ({ page }) => {
  const url = `**/api/raid-signups/servers/${RAIDS_PAGE_ID}`;
  await page.route(url, (route) => route.fulfill({ json: { server_name: "Pures Pugs", raids: [] } }));
  await page.goto(`/servers/raids/?id=${RAIDS_PAGE_ID}`);
  await expect(page.getByText("No raids coming up.")).toBeVisible();

  const detail = "This page doesn't exist, or the server turned it off";
  await page.route(url, (route) => route.fulfill({ status: 404, json: { detail } }));
  await page.reload();
  await expect(page.locator("#server-raids-status")).toHaveText(detail);
  await expect(page.locator("#server-raids")).toBeHidden();
});

test("a sheet shows who signed up in Discord", async ({ page, site }) => {
  site.signIn(OFFICER);
  await page.route("**/api/raid-signups?sheet=*", (route) =>
    route.fulfill({ json: [{ ...RAID_SIGNUP, loot: "softres", softres_code: SOFTRES_SHEET.code }] }),
  );
  await page.goto(`/softres/sheet/?id=${SOFTRES_SHEET.code}`);
  const coming = page.locator("#signups-chamber");
  await expect(coming.locator(".signup-group", { hasText: "Healers" })).toContainText("Axel");
  await expect(coming.getByRole("link", { name: "Pures Pugs" })).toHaveAttribute("href", /\/signups\/\?id=/);
});
