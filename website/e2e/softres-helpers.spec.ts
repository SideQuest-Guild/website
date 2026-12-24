import type { Page, Route } from "@playwright/test";

import { MEMBER, OFFICER, SOFTRES_SHEET } from "./data";
import { expect, test } from "./fixtures";
import type { SoftresSheet } from "../src/scripts/softres";

const url = `/softres/sheet/?id=${SOFTRES_SHEET.code}`;
const api = `**/api/softres/${SOFTRES_SHEET.code}`;
const helper = { id: "3cc08498-a751-49fb-b2a3-777df87c5c99", name: "Wanderer", joined_at: "2026-12-24T01:00:00Z" };

/** A sheet somebody else leads, whose helper code is GOOD2345. */
async function led(page: Page, signedIn: boolean) {
  let sheet: SoftresSheet = { ...SOFTRES_SHEET, can_manage: false, is_owner: false, helper_code: null, helpers: [] };
  const answer = (route: Route) => route.fulfill({ json: sheet });
  await page.route("**/api/softres/me", (route) =>
    route.fulfill({
      json: {
        discord: signedIn ? { name: "Wanderer", is_guild_member: false } : null,
        battlenet: null,
        characters: [],
      },
    }),
  );
  await page.route(api, answer);
  await page.route(`${api}/helpers`, (route) => {
    const typed = (route.request().postDataJSON() as { helper_code: string }).helper_code;
    if (typed !== "GOOD2345") {
      return route.fulfill({ status: 403, json: { detail: "That helper code doesn't work. Ask the raid leader." } });
    }
    sheet = { ...sheet, can_manage: true, helpers: [{ ...helper, is_me: true }] };
    return answer(route);
  });
  await page.route(`${api}/helpers/*`, (route) => {
    sheet = { ...sheet, can_manage: false, helpers: [] };
    return answer(route);
  });
}

test("an invite survives Discord sign-in, and the helper gets the leader tools without a reload", async ({
  page,
  site,
}, testInfo) => {
  site.signIn(null);
  await led(page, false);
  await page.goto(`${url}#help=GOOD2345`);
  const join = page.locator("#helper-join");
  await expect(join).toBeVisible();
  await expect(join.getByRole("link", { name: "Sign in with Discord" })).toHaveAttribute("href", /next=.*id%3D/);
  // The code must not stay in the address, where a shared screen or a copied link would leak it.
  expect(page.url()).not.toContain("GOOD2345");

  await join.screenshot({ path: testInfo.outputPath("join.png"), scale: "css" });

  // Back from Discord, at the address without its hash.
  site.signIn(MEMBER);
  await led(page, true);
  await page.goto(url);
  await expect(page.locator("#helper-code-input")).toHaveValue("GOOD2345");
  await page.getByRole("button", { name: "Start helping" }).click();
  await expect(page.locator("#leader-chamber")).toBeVisible();
});

test("a helper types the code, sees a wrong one refused, runs the sheet and can stop", async ({
  page,
  site,
}, testInfo) => {
  site.signIn(MEMBER);
  await led(page, true);
  await page.goto(url);
  await page.locator("[data-helper-join]:visible").first().click();
  const input = page.getByLabel("Helper code", { exact: true }).first();
  await expect(input).toBeFocused();
  await input.fill("NOPE2345");
  await page.getByRole("button", { name: "Start helping" }).click();
  await expect(page.locator("#helper-join-status")).toHaveText(/doesn't work/);
  await expect(page.locator("#leader-chamber")).toBeHidden();
  await input.fill("GOOD2345");
  await page.getByRole("button", { name: "Start helping" }).click();
  await expect(page.locator("#helper-join")).toBeHidden();
  await expect(page.locator("#sr-guide")).toBeHidden();
  const panel = page.locator("#helpers-panel");
  await expect(panel).toContainText("You're helping Wanderer run this sheet");
  await expect(panel.locator("#helper-list")).toContainText("Wanderer (you)");
  await expect(panel.getByRole("button", { name: /code/i })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Add player" })).toBeVisible();
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await expect(page.locator("#settings-form")).toBeVisible();
  await expect(page.getByRole("button", { name: "Delete this sheet" })).toBeHidden();
  await page.getByRole("button", { name: "Helpers", exact: true }).click();
  await panel.screenshot({ path: testInfo.outputPath("helper.png"), scale: "css" });
  page.once("dialog", (dialog) => void dialog.accept());
  await panel.getByRole("button", { name: "Stop helping" }).click();
  await expect(page.locator("#leader-chamber")).toBeHidden();
});

test("the leader makes a code, copies the invite and removes a helper", async ({ page, site }, testInfo) => {
  site.signIn(OFFICER);
  let sheet: SoftresSheet = { ...SOFTRES_SHEET, can_manage: true, is_owner: true, helper_code: null, helpers: [] };
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: async (text: string) => void Object.assign(window, { copied: text }) },
    });
  });
  await page.route(api, (route) => route.fulfill({ json: sheet }));
  await page.route(`${api}/helper-code`, (route) => {
    sheet = { ...sheet, helper_code: "GOOD2345", helpers: [{ ...helper, is_me: false }] };
    return route.fulfill({ json: sheet });
  });
  await page.route(`${api}/helpers/*`, (route) => {
    sheet = { ...sheet, helper_code: "NEWW2345", helpers: [] };
    return route.fulfill({ json: sheet });
  });
  await page.goto(url);
  await page.getByRole("button", { name: "Helpers", exact: true }).click();
  const panel = page.locator("#helpers-panel");
  await expect(panel).toContainText("Nobody is helping yet.");
  await panel.getByRole("button", { name: "Make a helper code" }).click();
  await expect(panel.locator("#helper-code")).toHaveText("GOOD-2345");
  await panel.getByRole("button", { name: "Copy invite link" }).click();
  await expect(panel.locator("#helpers-status")).toHaveText("Copied the invite link.");
  expect(await page.evaluate(() => (window as unknown as { copied: string }).copied)).toContain(
    `?id=${SOFTRES_SHEET.code}#help=GOOD2345`,
  );
  expect(await panel.evaluate((node) => node.scrollWidth <= node.clientWidth + 1)).toBe(true);
  await panel.screenshot({ path: testInfo.outputPath("leader.png"), scale: "css" });
  page.once("dialog", (dialog) => void dialog.accept());
  await panel.getByRole("button", { name: "Remove Wanderer" }).click();
  await expect(panel.locator("#helper-code")).toHaveText("NEWW-2345");
  await expect(panel).toContainText("Nobody is helping yet.");
});
