// The ledger's Past raids: each soft-reserve raid on one line, with its recap underneath once it's opened.
import { MEMBER } from "./data";
import { expect, test } from "./fixtures";

test("a guild member opens a past raid and sees who got what", async ({ page, site }) => {
  site.signIn(MEMBER);
  await page.goto("/ledger/");
  const runs = page.locator("#runs-chamber");
  await expect(runs.locator(".run")).toHaveCount(20);
  const run = runs.locator(".run").first();
  await expect(run.locator("summary")).toContainText(
    /Hyjal Summit.*Friday 2 SR.*2 of 12 bosses · 3 drops · 1 disenchanted/s,
  );
  const recap = page.waitForRequest("**/recap");
  await run.locator("summary").click();
  await recap;
  await expect(run.locator(".recap-loot").first()).toContainText(/Wyr'raendor.*Legs Behindhead.*SR roll 87/s);
  await expect(run.getByRole("link", { name: "Open the sheet" })).toHaveAttribute("href", /\/softres\/sheet\/\?id=/);
  expect(await runs.evaluate((el) => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
  await page.screenshot({ path: test.info().outputPath("past-raids.png") });

  await runs.getByRole("button", { name: "Older raids" }).click();
  await expect(runs.locator(".run")).toHaveCount(22);
  await expect(runs.getByRole("button", { name: "Older raids" })).toBeHidden();
  await runs.getByLabel("Raid", { exact: true }).selectOption("onyxias-lair");
  await expect(runs.locator(".run")).toHaveCount(1);
  await runs.getByLabel("Item or winner").fill("nothing like this");
  await expect(runs.locator("#runs-status")).toHaveText("No raid matches.");
});

test("past raids stay hidden from visitors", async ({ page, site }) => {
  site.signIn(null);
  await page.goto("/ledger/");
  await expect(page.locator("#standings-rows tr:not(.detail-row)")).toHaveCount(5);
  await expect(page.locator("#runs-chamber")).toBeHidden();
});
