// The /softres/ "Import a softres.it sheet" panel: a guild member pastes a softres.it raid link to bring in a
// one-time snapshot (POST /api/softres/import/softres-it), and the ?softres=<code> prefill that a shared link uses
// to fill (never submit) that field, surviving a sign-in redirect for a signed-out visitor.
import { MEMBER, OFFICER, SOFTRES_SHEET } from "./data";
import { expect, test } from "./fixtures";

test("a guild member imports a softres.it sheet and lands on its native page", async ({ page, site }) => {
  site.signIn(MEMBER);
  await page.goto("/softres/");
  const input = page.getByLabel("softres.it link");
  await input.fill("https://softres.it/raid/Pdy8KL6b/?token=private#extra");
  const request = page.waitForRequest("**/api/softres/import/softres-it");
  await page.getByRole("button", { name: "Import sheet" }).click();
  expect((await request).postDataJSON()).toEqual({ link: "https://softres.it/raid/Pdy8KL6b" });
  await expect(page).toHaveURL(/\/softres\/sheet\/\?id=AbCd0123$/);
  await expect(page.locator("#sheet-entry-count")).toHaveText("2 players · 3 soft reserves · 1 HR");
  await page.locator("#sheet-entry-count").click();
  const roster = page.locator("#everyone-list");
  await expect(roster.locator("li").filter({ hasText: "Nox Zul" })).toContainText("Dreampiercer, Dreampiercer");
  await expect(roster.locator("li").filter({ hasText: "Zoe Dawnfeather" })).toContainText("Dreampiercer");
});

test("a leader can fill an existing empty sheet without changing its link", async ({ page, site }) => {
  site.signIn(OFFICER);
  await page.goto("/softres/");
  await page.locator(".raid-pick").filter({ hasText: "Hyjal Summit" }).click();
  await page.locator("#sr-title").fill("Wednesday Hyjal");
  await page.getByRole("button", { name: "Create sheet" }).click();
  await expect(page.locator("#sheet-title-line")).toHaveText("Wednesday Hyjal");
  const url = page.url();
  await page.getByLabel("Softres.it link").fill("https://softres.it/raid/Pdy8KL6b");
  await page.getByRole("button", { name: "Import reserves" }).click();
  await expect(page.locator("#sheet-entry-count")).toHaveText("2 players · 3 soft reserves · 1 HR");
  await expect(page).toHaveURL(url);
  await expect(page.locator("#sheet-title-line")).toHaveText("Wednesday Hyjal");
  await expect(page.locator("#empty-sheet-import")).toBeHidden();
  await expect(page.locator('.softres-item-btn[data-item-id="278202"]')).toContainText("Nox Zul ×2");
});

test("a deleted sheet can be restored from the sheet list", async ({ page, site }) => {
  site.signIn(OFFICER);
  await page.goto("/softres/");
  await expect(page.locator("#softres-sheet-list li")).toHaveCount(1);
  await expect(page.locator("#softres-deleted")).toBeHidden();
  await page.locator("#softres-sheet-list a").click();
  await page.locator("#leader-chamber").getByRole("button", { name: "Settings", exact: true }).click();
  page.once("dialog", (dialog) => {
    expect(dialog.message()).toContain("30 days");
    void dialog.accept();
  });
  await page.getByRole("button", { name: "Delete this sheet" }).click();
  const deleted = page.locator("#softres-deleted");
  await expect(deleted).toContainText("deleted by");
  await expect(page.locator("#softres-sheet-list li")).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await deleted.getByRole("button", { name: /^Restore / }).click();
  await expect(page.locator("#softres-restore-status")).toContainText("Restored");
  await expect(page.locator("#softres-sheet-list li")).toHaveCount(1);
  await expect(deleted).toBeHidden();
});

test("ending a raid shows who got what from each boss, in kill order", async ({ page, site }) => {
  site.signIn(OFFICER);
  await page.goto(`/softres/sheet/?id=${SOFTRES_SHEET.code}`);
  const recap = page.locator("#recap-chamber");
  await expect(recap.locator(".recap-boss h3")).toHaveText([
    "Ancient of Decay",
    "Bandalar",
    "Elder Minderel",
    "Other drops",
  ]);
  const boss = (name: string) => recap.locator(".recap-boss", { has: page.getByRole("heading", { name }) });
  await expect(boss("Ancient of Decay").locator(".recap-loot").first()).toContainText(
    /Wyr'raendor.*Legs Behindhead.*SR roll 87/s,
  );
  await expect(boss("Ancient of Decay").locator(".recap-loot").nth(1)).toContainText(/Seed of Unreason.*Disenchant/s);
  await expect(boss("Ancient of Decay")).toContainText("Pull 2 · 3:05 fight");
  await expect(boss("Bandalar")).toContainText(/Dreampiercer.*Nox Zul.*Traded by Legs Behindhead/s);
  await expect(boss("Bandalar").getByRole("link", { name: "Pull review" })).toHaveAttribute("href", /recap-kill-pull/);
  await expect(boss("Elder Minderel")).toContainText(/Not killed.*5 pulls · best 1[45]%/s);
  await expect(boss("Other drops")).toContainText("Looted, no roll recorded");
  await expect(recap.locator(".recap-icon img")).toHaveCount(3);

  await page.getByRole("button", { name: "End raid" }).click();
  await expect(page.locator("#sheet-lock-state")).toHaveText("Raid ended");
  await expect(page.locator("#identity-chamber")).toBeHidden();
  await expect(page.locator("#sheet-content > section").first()).toHaveId("recap-chamber");
  await expect(page.locator("#save-picks-btn")).toBeHidden();
  expect(await recap.evaluate((el) => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
  await page.getByRole("button", { name: "Reopen raid" }).click();
  await expect(page.locator("#sheet-lock-state")).toHaveText("Locked");
  await expect(page.locator("#identity-chamber")).toBeVisible();
  await expect(page.locator("#sheet-content > section").first()).not.toHaveId("recap-chamber");
});

test("leader tools open above the roster and keep player picks while switching panels", async ({ page, site }) => {
  site.signIn(OFFICER);
  await page.goto("/softres/?softres=Pdy8KL6b");
  await page.getByRole("button", { name: "Import sheet" }).click();
  const tools = page.locator("#leader-chamber");
  await expect(tools).toBeVisible();
  expect(
    await tools.evaluate(
      (el) => el.getBoundingClientRect().top < document.querySelector("#everyone-chamber")!.getBoundingClientRect().top,
    ),
  ).toBe(true);
  await tools.getByRole("button", { name: "Add player" }).click();
  const pick = tools.getByLabel("Reserve 1", { exact: true });
  await pick.fill("bandalar");
  await expect(tools.getByRole("option", { name: /Seed of Eternity/ })).toHaveCount(0);
  await tools.getByRole("option", { name: /Dreampiercer/ }).click();
  await tools.getByRole("button", { name: "Settings", exact: true }).click();
  await expect(pick).toBeHidden();
  await expect(tools.getByLabel("Start time")).toBeVisible();
  await tools.getByRole("button", { name: "Add player" }).click();
  await expect(pick).toHaveValue("Dreampiercer");
  await tools.getByRole("button", { name: "History" }).click();
  await expect(tools.locator("#history-list")).toBeVisible();
  await expect(tools.locator("#history-list")).toContainText(/HR added\s*Dreampiercer\s*Bandalar down/);
  const log = tools.locator("#history-list");
  await expect(log.locator("img")).not.toHaveCount(0);
  await expect(log.getByRole("link", { name: "Nox Zul" })).toHaveAttribute("href", "/characters/detail/?slug=nox-zul");
  await expect(log.locator('[data-change="added"]', { hasText: "Dreampiercer" })).toBeVisible();
  await expect(log.locator('[data-change="removed"]', { hasText: "Wyr'raendor" })).toBeVisible();
  // One import is one line until it is opened.
  await expect(log.getByRole("link", { name: "Kaz Rothgalion" })).toBeHidden();
  await log.getByText(/added 3 players/).click();
  await expect(log.getByRole("link", { name: "Kaz Rothgalion" })).toBeVisible();
  expect(await log.evaluate((el) => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
  await tools.getByRole("button", { name: "History" }).click();
  await expect(tools.locator("#history-list")).toBeHidden();
  await tools.getByRole("button", { name: "Add item" }).click();
  await tools.locator("#add-item-input").fill("12345");
  await tools.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.locator('.softres-item-btn[data-item-id="12345"]')).toBeVisible();
  await tools.getByRole("button", { name: "Add player" }).click();
  await pick.fill("12345");
  await pick.press("Enter");
  await expect(pick).toHaveValue("Item 12345");
});

test("managers edit and remove the selected UUID without touching other reserves", async ({ page, site }) => {
  site.signIn(OFFICER);
  await page.goto("/softres/?softres=Pdy8KL6b");
  await page.getByRole("button", { name: "Import sheet" }).click();
  const search = page.getByRole("searchbox", { name: "Find a player or item" });
  await search.fill("Nox");
  const roster = page.locator("#everyone-list");
  const nox = roster.locator("li").filter({ hasText: "Nox Zul" });
  await nox.getByRole("button", { name: "Edit" }).click();
  await expect(page.locator("#edit-character")).toHaveValue("Nox Zul");
  const pick = page.getByLabel("Reserve 1", { exact: true });
  await expect(pick).toHaveValue("Dreampiercer");
  await pick.fill("not a drop");
  await expect(page.getByText("No matching items.")).toBeVisible();
  await pick.press("Escape");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(pick).toBeFocused();
  await pick.fill("trinket unreason");
  await expect(page.getByRole("option", { name: /Seed of Unreason/ })).toContainText("Ancient of Decay");
  await pick.press("ArrowDown");
  await pick.press("Enter");
  await expect(pick).toHaveValue("Seed of Unreason");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(nox.locator(".everyone-picks")).toHaveText("Seed of Unreason, Dreampiercer");
  await page.reload();
  await expect(nox.locator(".everyone-picks")).toHaveText("Seed of Unreason, Dreampiercer");
  page.once("dialog", (dialog) => dialog.accept());
  await nox.getByRole("button", { name: "Remove" }).click();
  await expect(nox).toHaveCount(0);
  await expect(roster).toContainText("Zoe Dawnfeather");
  await expect(page.locator("#sheet-entry-count")).toContainText("1 player · 1 soft reserve");
});

test("boss order and skipped bosses persist without changing reserves or kills", async ({ page, site }) => {
  site.signIn(OFFICER);
  await page.goto("/softres/?softres=Pdy8KL6b");
  await page.getByRole("button", { name: "Import sheet" }).click();
  await page.getByRole("button", { name: "Boss order & skips" }).click();
  const plan = page.locator("#run-rows");
  const loot = page.locator(".softres-boss-heading h3");
  await plan.getByRole("button", { name: "Move Bandalar down" }).click();
  await expect(loot.first()).toHaveText("Ancient of Decay");
  await plan.getByRole("button", { name: "Bandalar: Not this run" }).click();
  await expect(loot).toHaveCount(1);
  await expect(page.locator("#boss-progress")).toHaveText("0 of 1 bosses down");
  await expect(page.locator("#plan-status")).toHaveText("Boss plan saved.");
  await page.reload();
  await expect(loot).toHaveCount(1);
  await expect(page.locator("#sheet-entry-count")).toContainText("3 soft reserves");
  await page.getByRole("button", { name: "Plan run" }).click();
  await plan.getByRole("button", { name: "Include Bandalar" }).click();
  await expect(loot.last()).toHaveText("Bandalar");
  await expect(page.locator("#boss-progress")).toHaveText("0 of 2 bosses down");
  await page.getByRole("button", { name: "Reset order" }).click();
  await expect(loot.first()).toHaveText("Bandalar");
  await page.getByRole("button", { name: "Skip all", exact: true }).click();
  await expect(loot).toHaveCount(0);
  await plan.getByRole("button", { name: "Include Ancient of Decay" }).click();
  await expect(loot).toHaveText(["Ancient of Decay"]);
  await page.getByRole("button", { name: "Include all", exact: true }).click();
  await expect(loot).toHaveCount(2);
  await plan.getByRole("button", { name: "Move Ancient of Decay up" }).click();
  await expect(loot.first()).toHaveText("Ancient of Decay");
});

function sqr1Payload(data: Record<string, unknown>): string {
  const update = {
    v: 1,
    seq: 1,
    raid: "Hyjal Summit",
    generated_at: "2026-12-23T17:21:22Z",
    downed_bosses: [],
    revived_bosses: [],
    hard_reserves: [],
    ...data,
  };
  return `SQR1:${Buffer.from(JSON.stringify(update)).toString("base64")}`;
}

test("a manager applies a pasted addon export and the sheet refreshes with its reserves", async ({ page, site }) => {
  site.signIn(OFFICER);
  await page.goto("/softres/?softres=Pdy8KL6b");
  await page.getByRole("button", { name: "Import sheet" }).click();
  await expect(page.locator("#sheet-entry-count")).toHaveText("2 players · 3 soft reserves · 1 HR");
  await page.getByRole("button", { name: "From addon" }).click();
  const textarea = page.getByLabel("Addon export");
  await textarea.fill(
    sqr1Payload({
      code: "AbCd0123",
      entries: [
        { name: "Nox-Zul", items: [278202] },
        { name: "Zoe-Dawnfeather", items: [278208] },
        { name: "Bron-Ironfist", items: [278202, 278208] },
      ],
      hard_reserves: [278217, 278271],
    }),
  );
  await page.getByRole("button", { name: "Apply to this sheet" }).click();
  await expect(page.locator("#addon-apply-status")).toHaveText("Applied 3 reserves from the addon.");
  await expect(page.locator("#sheet-entry-count")).toHaveText("3 players · 4 soft reserves · 2 HR");
  await expect(page.locator("#everyone-list")).toContainText("Bron Ironfist");
  await expect(textarea).toHaveValue("");
});

test("a conflicting addon export is rejected and the pasted text stays put", async ({ page, site }) => {
  site.signIn(OFFICER);
  await page.goto("/softres/?softres=Pdy8KL6b");
  await page.getByRole("button", { name: "Import sheet" }).click();
  await page.getByRole("button", { name: "From addon" }).click();
  const textarea = page.getByLabel("Addon export");
  const pasted = sqr1Payload({ code: "ZxYw5678", entries: [{ name: "Bron-Ironfist", items: [278202] }] });
  await textarea.fill(pasted);
  const rejection = page.waitForResponse("**/api/softres/AbCd0123/addon");
  await page.getByRole("button", { name: "Apply to this sheet" }).click();
  expect((await rejection).status()).toBe(409);
  await expect(page.locator("#addon-apply-status")).toHaveText(
    "That export is for a different sheet and wasn't applied.",
  );
  await expect(textarea).toHaveValue(pasted);
  await expect(page.locator("#sheet-entry-count")).toHaveText("2 players · 3 soft reserves · 1 HR");
  if (site.errors.length) {
    expect(site.errors).toEqual([expect.stringMatching(/Failed to load resource: .*status of 409\b/)]);
    site.errors.pop();
  }
});

test("pasting something other than an SQR1 export shows an error and keeps the pasted text", async ({ page, site }) => {
  site.signIn(OFFICER);
  await page.goto("/softres/?softres=Pdy8KL6b");
  await page.getByRole("button", { name: "Import sheet" }).click();
  await page.getByRole("button", { name: "From addon" }).click();
  const textarea = page.getByLabel("Addon export");
  await textarea.fill("not an export string");
  await page.getByRole("button", { name: "Apply to this sheet" }).click();
  await expect(page.locator("#addon-apply-status")).toHaveText("Paste the SQR1: export string from the addon.");
  await expect(textarea).toHaveValue("not an export string");
  await expect(page.locator("#sheet-entry-count")).toHaveText("2 players · 3 soft reserves · 1 HR");
});

test("an unparsable link shows an error instead of submitting", async ({ page, site }) => {
  site.signIn(MEMBER);
  await page.goto("/softres/");
  const input = page.getByLabel("softres.it link");
  await input.fill("not a link");
  await page.getByRole("button", { name: "Import sheet" }).click();
  await expect(page.locator("#softres-import-status")).toContainText("softres.it raid link");
  await expect(page).toHaveURL("/softres/");
});

test("a raid the site doesn't track comes back as an informative error", async ({ page, site }) => {
  site.signIn(MEMBER);
  await page.goto("/softres/");
  const input = page.getByLabel("softres.it link");
  await input.fill("https://softres.it/raid/DdwjyBmb");
  const rejection = page.waitForResponse("**/api/softres/import/softres-it");
  await page.getByRole("button", { name: "Import sheet" }).click();
  expect((await rejection).status()).toBe(400);
  await expect(page.locator("#softres-import-status")).toContainText("isn't one this site tracks");
  await expect(page.getByRole("button", { name: "Import sheet" })).toBeEnabled();
  // The browser logs the expected HTTP rejection separately from the page's error message.
  if (site.errors.length) {
    expect(site.errors).toEqual([expect.stringMatching(/Failed to load resource: .*status of 400\b/)]);
    site.errors.pop();
  }
});

test("?softres= prefills the import link with the exact case from the URL, without submitting", async ({
  page,
  site,
}) => {
  site.signIn(MEMBER);
  await page.goto("/softres/?softres=Pdy8KL6b");
  await expect(page.getByLabel("softres.it link")).toHaveValue("https://softres.it/raid/Pdy8KL6b");
  // Still on /softres/: the prefill never auto-submits.
  await expect(page).toHaveURL(/\/softres\/\?softres=Pdy8KL6b$/);
});

test("a signed-out visitor with a shared link gets an informative sign-in CTA that preserves the code", async ({
  page,
  site,
}) => {
  site.signIn(null);
  await page.goto("/softres/?softres=Pdy8KL6b");
  await expect(page.locator("#softres-signed-out")).toBeVisible();
  await expect(page.locator("#softres-signin-import-note")).toBeVisible();
  const signinLink = page.locator("#softres-signin-link");
  await expect(signinLink).toHaveAttribute("href", /next=%2Fsoftres%2F%3Fsoftres%3DPdy8KL6b/);
});

test("a signed-in non-member sees importing is guild-members-only, same as creating", async ({ page, site }) => {
  site.signIn({ ...MEMBER, is_guild_member: false });
  await page.goto("/softres/");
  await expect(page.locator("#softres-not-member")).toContainText("Only guild members can create or import");
  await expect(page.locator("#softres-import-form")).toBeHidden();
});
