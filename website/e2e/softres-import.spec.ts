// The /softres/ "Import a softres.it sheet" panel: a guild member pastes a softres.it raid link to bring in a
// one-time snapshot (POST /api/softres/import/softres-it), and the ?softres=<code> prefill that a shared link uses
// to fill (never submit) that field, surviving a sign-in redirect for a signed-out visitor.
import { MEMBER, OFFICER } from "./data";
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
  await pick.selectOption({ label: "Dreampiercer" });
  await tools.getByRole("button", { name: "Settings", exact: true }).click();
  await expect(pick).toBeHidden();
  await expect(tools.getByLabel("Start time")).toBeVisible();
  await tools.getByRole("button", { name: "Add player" }).click();
  await expect(pick).toHaveValue("278202");
  await tools.getByRole("button", { name: "History" }).click();
  await expect(tools.locator("#history-list")).toBeVisible();
  await tools.getByRole("button", { name: "History" }).click();
  await expect(tools.locator("#history-list")).toBeHidden();
  await tools.getByRole("button", { name: "Add item" }).click();
  await tools.locator("#add-item-input").fill("12345");
  await tools.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.locator('.softres-item-btn[data-item-id="12345"]')).toBeVisible();
  await tools.getByRole("button", { name: "Add player" }).click();
  await pick.selectOption({ label: "Item 12345" });
  await expect(pick).toHaveValue("12345");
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
  await page.getByLabel("Reserve 1", { exact: true }).selectOption({ label: "Seed of Unreason" });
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
