// The raid guides' click-to-load video player (no request to YouTube before the visitor presses play) and the
// soft-reserve sheet's quiet "Guide"/"Video" links from each boss to its raid guide stop.
import { SOFTRES_SHEET } from "./data";
import { expect, test } from "./fixtures";

test.describe("raid guide video", () => {
  test("loads nothing from YouTube until the visitor presses play, then opens the nocookie player", async ({
    page,
    site,
  }) => {
    site.signIn(null);
    const thirdPartyRequests: string[] = [];
    page.on("request", (request) => {
      const url = request.url();
      if (url.includes("youtube.com") || url.includes("ytimg.com") || url.includes("youtube-nocookie.com")) {
        thirdPartyRequests.push(url);
      }
    });

    await page.goto("/raid-guides/barrow-deeps/");
    await page.waitForLoadState("networkidle");
    expect(thirdPartyRequests, "a request to YouTube before the video was played").toEqual([]);

    const playButton = page.locator("[data-video-play]");
    await expect(playButton).toBeVisible();
    await playButton.focus();
    await expect(playButton).toBeFocused();
    await playButton.press("Enter");

    const iframe = page.locator("[data-video-frame] iframe");
    await expect(iframe).toHaveAttribute("src", /^https:\/\/www\.youtube-nocookie\.com\/embed\/Rxwn_khWclA\?/);
  });

  test("a stop's Watch button seeks the player to that boss's timestamp", async ({ page, site }) => {
    site.signIn(null);
    await page.goto("/raid-guides/barrow-deeps/#stop-1");
    await page.waitForLoadState("networkidle");

    const watchButton = page.locator("#stop-1 [data-video-watch]");
    await expect(watchButton).toHaveText(/Watch · 0:25/);
    await watchButton.click();

    const iframe = page.locator("[data-video-frame] iframe");
    await expect(iframe).toHaveAttribute("src", /start=25/);
  });
});

test.describe("soft-reserve sheet boss links", () => {
  test("a matched boss gets a quiet Guide link (and a Video link when its stop has a timestamp)", async ({
    page,
    site,
  }) => {
    site.signIn(null);
    await page.goto(`/softres/sheet/?id=${SOFTRES_SHEET.code}`);
    await page.waitForLoadState("networkidle");

    const bandalarGroup = page.locator(".softres-boss-group", { has: page.getByRole("heading", { name: "Bandalar" }) });
    const guideLink = bandalarGroup.getByRole("link", { name: "Guide" });
    await expect(guideLink).toHaveAttribute("href", "/raid-guides/hyjal-summit/#stop-1");

    const videoLink = bandalarGroup.getByRole("link", { name: /Video/ });
    await expect(videoLink).toHaveAttribute("href", /^https:\/\/www\.youtube\.com\/watch\?v=itCVJvogAM0&t=81s$/);
    await expect(videoLink).toHaveAttribute("target", "_blank");
  });
});
