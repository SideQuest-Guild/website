// The pull review page's replay, scrubber and panels, the AI coach's pending -> done polling, and the recent-pulls
// list's night grouping. Uses the Deepscar Matriarch fixture (PULL_DETAIL/PULLS_LIST, e2e/data.ts), built so its
// avoidable damage matches Barrow Deeps' real raid guide ability ("Stalagmite Upheaval", local://pull-review-contract.md).
import { MEMBER, PULL_DETAIL, PULLS_LIST } from "./data";
import { expect, test } from "./fixtures";

test.describe("pull review replay", () => {
  test("the canvas draws a non-blank floor and dots, and scrubbing moves the clock", async ({ page, site }) => {
    site.signIn(null); // a pull review is public, shareable to PUGs
    await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
    await page.waitForLoadState("networkidle");
    await expect(page.locator("#pull-content")).toBeVisible();

    const canvas = page.locator("#pull-replay-canvas");
    await expect(canvas).toBeVisible();
    const hasPixels = await canvas.evaluate((el: HTMLCanvasElement) => {
      const ctx = el.getContext("2d");
      if (!ctx || el.width === 0 || el.height === 0) {
        return false;
      }
      const { data } = ctx.getImageData(0, 0, el.width, el.height);
      for (let i = 3; i < data.length; i += 4) {
        if (data[i] > 0) {
          return true; // some pixel has non-zero alpha: the floor/units drew something
        }
      }
      return false;
    });
    expect(hasPixels, "the replay canvas never drew anything").toBe(true);

    await expect(page.locator("#pull-time")).toHaveText("0:00 / 0:12");
    const scrubber = page.locator("#pull-scrubber");
    await scrubber.fill("500"); // halfway through the 12 s pull
    await scrubber.dispatchEvent("input");
    await expect(page.locator("#pull-time")).toHaveText("0:06 / 0:12");
  });

  test("the whole-map toggle stays hidden until a raid guide has a floor map for the pull's uiMapID", async ({
    page,
    site,
  }) => {
    site.signIn(null);
    await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
    await page.waitForLoadState("networkidle");

    // The fixture's tracks carry uiMapID 3052 (The Barrow Deeps), but no raid guide floor claims that id yet (no
    // floor map has shipped for this raid; see "Raid maps", local://pull-review-contract.md), so PullReplay finds
    // no calibrated map and the toggle stays hidden, same as before the uiMapID plumbing existed.
    await expect(page.locator("#pull-map-toggle-btn")).toBeHidden();
  });

  test("space plays/pauses, arrow keys step, [ and ] change speed", async ({ page, site }) => {
    site.signIn(null);
    await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
    await page.waitForLoadState("networkidle");

    const playBtn = page.locator("#pull-play-btn");
    await expect(playBtn).toHaveAttribute("aria-label", "Play");
    await page.keyboard.press("Space");
    await expect(playBtn).toHaveAttribute("aria-label", "Pause");
    await page.keyboard.press("Space");
    await expect(playBtn).toHaveAttribute("aria-label", "Play");

    await expect(page.locator("#pull-time")).toHaveText("0:00 / 0:12");
    await page.keyboard.press("ArrowRight");
    await expect(page.locator("#pull-time")).toHaveText("0:01 / 0:12");
    await page.keyboard.press("ArrowLeft");
    await expect(page.locator("#pull-time")).toHaveText("0:00 / 0:12");

    await expect(page.locator('[data-speed="1"]')).toHaveClass(/is-active/);
    await page.keyboard.press("]");
    await expect(page.locator('[data-speed="2"]')).toHaveClass(/is-active/);
    await page.keyboard.press("[");
    await expect(page.locator('[data-speed="1"]')).toHaveClass(/is-active/);
  });

  test("clicking a death jumps the scrubber to 3 seconds before it", async ({ page, site }) => {
    site.signIn(null);
    await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
    await page.waitForLoadState("networkidle");

    await page.locator(".pull-death-jump", { hasText: "0:08" }).click();
    // The one death is at t=8000ms; 3s before it is 0:05.
    await expect(page.locator("#pull-time")).toHaveText("0:05 / 0:12");
    const value = Number(await page.locator("#pull-scrubber").inputValue());
    expect(Math.abs(value - Math.round((5000 / 12000) * 1000))).toBeLessThanOrEqual(1);
  });

  test("a death tick on the scrubber timeline also jumps to 3 seconds before it", async ({ page, site }) => {
    site.signIn(null);
    await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
    await page.waitForLoadState("networkidle");

    await page.locator(".pull-tick-death").click();
    await expect(page.locator("#pull-time")).toHaveText("0:05 / 0:12");
  });
});

test.describe("avoidable damage", () => {
  test("matches a damage row to the raid guide's ability and labels it", async ({ page, site }) => {
    site.signIn(null);
    await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
    await page.waitForLoadState("networkidle");

    await expect(page.locator("#pull-avoidable-note")).toContainText("Per the raid guide");
    await expect(page.locator("#pull-avoidable")).toContainText("Stalagmite Upheaval");
    await expect(page.locator("#pull-guide-link")).toHaveAttribute("href", "/raid-guides/barrow-deeps/#stop-1");
  });
});

test.describe("AI coach notes", () => {
  test("shows a calm pending state, then the headline once a poll finds it done", async ({ page, site }) => {
    site.signIn(null);
    const pendingDetail = { ...PULL_DETAIL, review_status: "pending" as const, review: null };
    // Gate on elapsed time, not request count: the page's own <link rel=preload as=fetch> in <head> fires a
    // second request for the same URL alongside load()'s apiFetch, so counting requests is flaky.
    const start = Date.now();
    await page.route(`**/api/pulls/${PULL_DETAIL.id}`, (route) => {
      void route.fulfill({ json: Date.now() - start < 2000 ? pendingDetail : PULL_DETAIL });
    });

    await page.goto(`/pulls/pull/?id=${PULL_DETAIL.id}`);
    await page.waitForLoadState("networkidle");
    await expect(page.locator("#pull-coach-pending")).toHaveText("Coach is writing notes…");
    await expect(page.locator("#pull-coach-done")).toBeHidden();

    // The page polls every 3 s; the second poll's response is "done".
    await expect(page.locator("#pull-coach-done")).toBeVisible({ timeout: 6000 });
    await expect(page.locator("#pull-coach-headline")).toHaveText(PULL_DETAIL.review!.headline);
    await expect(page.locator("#pull-coach-pending")).toBeEmpty();
  });
});

test.describe("recent pulls list", () => {
  test("signed-out visitors see an explanation, not the list", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/pulls/");
    await page.waitForLoadState("networkidle");
    await expect(page.locator("#pulls-gate")).toBeVisible();
    await expect(page.locator("#pulls-gate-message")).toContainText("Sign in with Discord");
    await expect(page.locator("#pulls-body")).toBeHidden();
  });

  test("members see pulls grouped by night, newest first, with an AI-notes badge", async ({ page, site }) => {
    site.signIn(MEMBER);
    await page.goto("/pulls/");
    await page.waitForLoadState("networkidle");
    await expect(page.locator("#pulls-body")).toBeVisible();

    const nights = page.locator(".pull-night");
    await expect(nights).toHaveCount(2);
    await expect(nights.nth(0)).toContainText("The Barrow Deeps");
    await expect(nights.nth(0).locator(".pull-row")).toHaveCount(2); // pull-deepscar-1 and pull-deepscar-0
    await expect(nights.nth(1).locator(".pull-row")).toHaveCount(1); // pull-elder-0

    const doneRow = nights.nth(1).locator(".pull-row", { hasText: "Elder Tangleclaw" });
    await expect(doneRow.locator(".pull-row-badge")).toHaveText("AI notes");
    expect(PULLS_LIST.find((p) => p.id === "pull-deepscar-0")?.review_status).toBe("skipped");
  });
});
