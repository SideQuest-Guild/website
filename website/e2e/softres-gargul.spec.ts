// "Copy for Gargul" on a sheet: leaders find it in the leader tools, other raiders under everyone's reserves.
import { OFFICER, SOFTRES_SHEET } from "./data";
import { expect, test } from "./fixtures";

const url = `/softres/sheet/?id=${SOFTRES_SHEET.code}`;
const button = { name: "Copy for Gargul", exact: true };

test.beforeEach(async ({ page }) => {
  await page.route("**/api/softres/*/gargul", (route) =>
    route.fulfill({ json: { payload: "eJxGARGUL==", generated_at: "2026-12-24T12:00:00Z" } }),
  );
  // WebKit has no clipboard permission to grant, so record what the page writes.
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: (text: string) => ((document.documentElement.dataset.copied = text), Promise.resolve()) },
    });
  });
});

test("a leader copies the sheet for Gargul from the leader tools", async ({ page, site }) => {
  site.signIn(OFFICER);
  await page.goto(url);
  await expect(page.getByRole("button", button)).toHaveCount(1);
  await page.getByRole("button", button).click();
  await expect(page.locator("#export-status")).toContainText("/gl softreserves");
  await expect(page.locator("html")).toHaveAttribute("data-copied", "eJxGARGUL==");
});

test("a raider running loot copies it from everyone's reserves", async ({ page, site }) => {
  site.signIn(null);
  await page.goto(url);
  await page.getByRole("button", { name: "Advanced mode" }).click();
  await page.getByRole("button", button).click();
  await expect(page.locator("#everyone-gargul-status")).toContainText("Copied");
});
