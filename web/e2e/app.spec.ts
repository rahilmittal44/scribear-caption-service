import { readFile } from "node:fs/promises";

import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import {
  deleteCaptionFile,
  markCompleted,
  markFailed,
  markProcessing,
  SAMPLE_VTT,
} from "./backend";

const VIDEO_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ";
const VIDEO_TEXT = "youtube.com/watch?v=dQw4w9WgXcQ";
const JOB_PAGE = /\/jobs\/([0-9a-f-]{36})#token=(.+)$/;
const UNKNOWN_JOB = "00000000-0000-4000-8000-000000000000";
const MAX_UNFINISHED_JOBS = 5;
const PHONE_WIDTHS = [460, 390, 381, 351, 350, 320];
const PHONE_HEIGHT = 844;
// The page checks a job every 5 seconds.
const WITHIN_ONE_POLL = { timeout: 15_000 };

async function submit(page: Page, url = VIDEO_URL) {
  await page.goto("/");
  await page.getByLabel("YouTube video URL").fill(url);
  await page.getByRole("button", { name: "Generate captions" }).click();
  await page.waitForURL(JOB_PAGE);
  const [, jobId = "", token = ""] = JOB_PAGE.exec(page.url()) ?? [];
  return { jobId, token, trackingUrl: page.url() };
}

async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(results.violations.map((violation) => `${violation.id}: ${violation.help}`)).toEqual([]);
}

async function expectNoSidewaysScroll(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
}

test.describe("Home", () => {
  test("starts empty and explains itself", async ({ page }) => {
    await page.goto("/");
    await expect(page).toHaveTitle("ScribeAR Captions");
    await expect(page.getByRole("heading", { name: "Caption a YouTube video" })).toBeVisible();
    await expect(page.getByText("No jobs yet")).toBeVisible();
    await expectAccessible(page);
  });

  test("rejects links that are not a single YouTube video", async ({ page }) => {
    await page.goto("/");
    const field = page.getByLabel("YouTube video URL");

    await field.fill("https://vimeo.com/812345");
    await page.getByRole("button", { name: "Generate captions" }).click();
    await expect(page.getByRole("alert")).toHaveText("Enter a supported public YouTube video URL.");
    await expect(field).toBeFocused();
    await expect(field).toHaveValue("https://vimeo.com/812345");
    await expectAccessible(page);

    await field.fill("https://www.youtube.com/playlist?list=PL8dPuuaLjXtN0ge7yDk_UA0ldZJdhwkoV");
    await field.press("Enter");
    await expect(page.getByRole("alert")).toContainText("This is a playlist link.");
    await expect(page.getByText("No jobs yet")).toBeVisible();
  });

  test("creates a job, opens its tracking page and lists it", async ({ page }) => {
    await page.goto("/");
    await page.getByLabel("YouTube video URL").fill(VIDEO_URL);
    await page.getByRole("button", { name: "Generate captions" }).click();
    await expect(page.getByRole("status").filter({ hasText: "Job created" })).toBeVisible();
    await page.waitForURL(JOB_PAGE);

    await expect(page.getByRole("heading", { name: "Waiting in line" })).toBeVisible();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(VIDEO_TEXT);
    await expect(page.getByRole("textbox", { name: "Tracking link" })).toHaveValue(page.url());

    const trackingUrl = page.url();
    await page.getByRole("link", { name: "Caption another video" }).click();
    await expect(page).toHaveURL("/");
    const row = page.getByRole("list", { name: "Recent jobs" }).getByRole("listitem");
    await expect(row).toHaveCount(1);
    await expect(row.getByText("Queued")).toBeVisible();
    await expect(row.getByText("Submitted just now")).toBeVisible();

    await row.getByRole("link", { name: VIDEO_TEXT }).click();
    await expect(page).toHaveURL(trackingUrl);
  });

  test("refuses a sixth unfinished job with the server's reason", async ({ page }) => {
    for (let count = 0; count < MAX_UNFINISHED_JOBS; count += 1) await submit(page);

    await page.goto("/");
    await expect(page.getByRole("list", { name: "Recent jobs" }).getByRole("listitem")).toHaveCount(
      MAX_UNFINISHED_JOBS,
    );
    await page.getByLabel("YouTube video URL").fill(VIDEO_URL);
    await page.getByRole("button", { name: "Generate captions" }).click();

    const banner = page.getByRole("alert");
    await expect(banner).toContainText("Too many videos in progress");
    await expect(banner).toContainText("Your link was not submitted.");
    await expect(page).toHaveURL("/");
    await expect(page.getByRole("list", { name: "Recent jobs" }).getByRole("listitem")).toHaveCount(
      MAX_UNFINISHED_JOBS,
    );
    await expectAccessible(page);
  });

  test("updates rows by itself and downloads finished captions", async ({ page }) => {
    const { jobId } = await submit(page);
    await page.goto("/");
    const row = page.getByRole("list", { name: "Recent jobs" }).getByRole("listitem");
    await expect(row.getByText("Queued")).toBeVisible();

    markCompleted(jobId);
    await expect(row.getByText("Completed")).toBeVisible(WITHIN_ONE_POLL);

    const [download] = await Promise.all([
      page.waitForEvent("download"),
      row.getByRole("button", { name: /Download \.vtt/ }).click(),
    ]);
    expect(download.suggestedFilename()).toBe(`${jobId}.vtt`);
    expect(await readFile(await download.path(), "utf8")).toBe(SAMPLE_VTT);

    deleteCaptionFile(jobId);
    await row.getByRole("button", { name: /Download \.vtt/ }).click();
    await expect(row.getByRole("button", { name: "Captions expired" })).toBeDisabled();
    await expectAccessible(page);
  });
});

test.describe("Tracking page", () => {
  test("follows a job to completion without a reload and downloads the file", async ({ page }) => {
    const { jobId } = await submit(page);
    await expect(page.getByText("It’s safe to close this page.")).toBeVisible();
    await expectAccessible(page);

    markProcessing(jobId);
    await expect(page.getByRole("heading", { name: "Creating your captions" })).toBeVisible(
      WITHIN_ONE_POLL,
    );
    await expect(page.locator('[aria-current="step"]')).toContainText("Processing");

    markCompleted(jobId);
    await expect(page.getByRole("heading", { name: "Your captions are ready" })).toBeVisible(
      WITHIN_ONE_POLL,
    );
    await expect(page.getByText("It’s safe to close this page.")).toBeHidden();
    await expectAccessible(page);

    const [download] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: "Download captions (.vtt)" }).click(),
    ]);
    expect(download.suggestedFilename()).toBe(`${jobId}.vtt`);
    expect(await readFile(await download.path(), "utf8")).toBe(SAMPLE_VTT);
  });

  test("shows why a job failed", async ({ page }) => {
    const { jobId } = await submit(page);
    markFailed(jobId);
    await expect(page.getByRole("heading", { name: "We couldn’t caption this video" })).toBeVisible(
      WITHIN_ONE_POLL,
    );
    await expect(page.getByText("Could not generate captions for this job.")).toBeVisible();
    await expect(page.locator('[aria-current="step"]')).toContainText("Failed");
    await expectAccessible(page);

    await page.getByRole("link", { name: "Try another video" }).click();
    await expect(page).toHaveURL("/");
    await expect(page.getByText("Could not generate captions for this job.")).toBeVisible();
  });

  test("shows captions as expired once the file is gone", async ({ page }) => {
    const { jobId } = await submit(page);
    markCompleted(jobId);
    deleteCaptionFile(jobId);
    await page.reload();

    await page.getByRole("button", { name: "Download captions (.vtt)" }).click();
    await expect(page.getByRole("heading", { name: "Captions expired" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Captions expired" })).toBeDisabled();
    await expectAccessible(page);

    await page.getByRole("link", { name: "Submit this video again" }).click();
    await expect(page.getByLabel("YouTube video URL")).toHaveValue(VIDEO_URL);
  });

  test("opens from the tracking link alone in another browser", async ({ page, browser }) => {
    const { jobId, trackingUrl } = await submit(page);
    markCompleted(jobId);

    const elsewhere = await browser.newContext();
    const visitor = await elsewhere.newPage();
    await visitor.goto(trackingUrl);
    await expect(visitor.getByRole("heading", { name: "Your captions are ready" })).toBeVisible();
    // The status endpoint does not return the video URL to a visitor without the session.
    await expect(visitor.getByRole("heading", { level: 1 })).toHaveText("YouTube video");
    await expect(visitor.getByRole("textbox", { name: "Tracking link" })).toHaveValue(trackingUrl);

    const [download] = await Promise.all([
      visitor.waitForEvent("download"),
      visitor.getByRole("button", { name: "Download captions (.vtt)" }).click(),
    ]);
    expect(await readFile(await download.path(), "utf8")).toBe(SAMPLE_VTT);

    await visitor.goto("/");
    await expect(visitor.getByText("No jobs yet")).toBeVisible();
    await elsewhere.close();
  });

  test("refuses a job without valid access", async ({ page, browser }) => {
    const { jobId } = await submit(page);
    const elsewhere = await browser.newContext();
    const visitor = await elsewhere.newPage();
    const cannotOpen = visitor.getByRole("heading", { name: "We can’t open this job" });

    for (const path of [
      `/jobs/${jobId}`,
      `/jobs/${jobId}#token=${jobId}:forged`,
      `/jobs/${UNKNOWN_JOB}`,
      "/jobs/J7Q2-M4KX",
    ]) {
      await visitor.goto("/");
      await visitor.goto(path);
      await expect(cannotOpen, path).toBeVisible();
      await expect(visitor.getByRole("textbox", { name: "Tracking link" })).toHaveCount(0);
    }
    await expectAccessible(visitor);
    await visitor.getByRole("link", { name: "Caption a video" }).click();
    await expect(visitor).toHaveURL("/");
    await elsewhere.close();
  });

  test("opens when the full link is pasted over one without its token", async ({
    page,
    browser,
  }) => {
    const { jobId, token } = await submit(page);
    const elsewhere = await browser.newContext();
    const visitor = await elsewhere.newPage();
    await visitor.goto(`/jobs/${jobId}`);
    await expect(visitor.getByRole("heading", { name: "We can’t open this job" })).toBeVisible();

    // Only the fragment changes, so the browser does not reload the page.
    await visitor.goto(`/jobs/${jobId}#token=${token}`);
    await expect(visitor.getByRole("heading", { name: "Waiting in line" })).toBeVisible();
    await elsewhere.close();
  });

  test("still opens for the submitting browser when the token is mistyped", async ({ page }) => {
    const { jobId, trackingUrl } = await submit(page);
    await page.goto("/");
    await page.goto(`/jobs/${jobId}#token=${jobId}:mistyped`);
    await expect(page.getByRole("heading", { name: "Waiting in line" })).toBeVisible();
    // The link it offers to save is the working one, not the mistyped one.
    await expect(page.getByRole("textbox", { name: "Tracking link" })).toHaveValue(trackingUrl);
  });

  test("moves keyboard focus to the new page after a page swap", async ({ page }) => {
    await submit(page);
    await expect(page.getByRole("main")).toBeFocused();
    await page.getByRole("link", { name: "Caption another video" }).click();
    await expect(page.getByRole("main")).toBeFocused();
  });

  test("treats a lost connection as a connection problem, then recovers", async ({ page }) => {
    const { jobId } = await submit(page);
    await page.route(`**/api/jobs/${jobId}/`, (route) => route.abort());

    const banner = page.getByRole("alert");
    await expect(banner).toContainText("Can’t check for updates right now", WITHIN_ONE_POLL);
    await expect(banner).toContainText("Your job has not failed");
    await expect(page.getByText("Queued", { exact: true }).first()).toBeVisible();
    await expect(page.getByText("Failed", { exact: true })).toHaveCount(0);
    await expectAccessible(page);

    await page.unroute(`**/api/jobs/${jobId}/`);
    await banner.getByRole("button", { name: "Check now" }).click();
    await expect(banner).toBeHidden();
    await expect(page.getByText(/^Checks automatically · Last checked/)).toBeVisible();
  });

  test("copies the tracking link", async ({ page, context }) => {
    await context.grantPermissions(["clipboard-read", "clipboard-write"]);
    const { trackingUrl } = await submit(page);
    await page.getByRole("button", { name: "Copy tracking link" }).click();
    await expect(page.getByRole("button", { name: "Link copied" })).toBeVisible();
    expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(trackingUrl);
    await expect(page.getByRole("button", { name: "Copy tracking link" })).toBeVisible();
  });
});

test.describe("Site", () => {
  test("keeps stepper labels whole in a wide fallback font", async ({ browser }) => {
    // The site's CSP blocks inline styles, including the font override this test adds.
    const context = await browser.newContext({
      viewport: { width: 320, height: PHONE_HEIGHT },
      bypassCSP: true,
    });
    await context.route(/fonts\.(googleapis|gstatic)\.com/, (route) => route.abort());
    const page = await context.newPage();
    await submit(page);
    await expect(page.locator(".step-label")).toHaveCount(3);
    // System fonts differ by machine, so force a wide one to stand in for the worst case.
    await page.addStyleTag({
      content: "* { font-family: Verdana, 'DejaVu Sans', sans-serif !important; }",
    });
    for (const width of [300, 320, 350, 351, 380, 381, 412, 460, 461]) {
      await page.setViewportSize({ width, height: PHONE_HEIGHT });
      const heights = await page
        .locator(".step-label")
        .evaluateAll((labels) =>
          labels.map((label) =>
            Math.round(
              label.getBoundingClientRect().height / parseFloat(getComputedStyle(label).lineHeight),
            ),
          ),
        );
      expect(heights, `${width}px`).toEqual([1, 1, 1]);
      await expectNoSidewaysScroll(page);
    }
    await context.close();
  });

  test("serves the app for an unknown address", async ({ page }) => {
    await page.goto("/nothing/here");
    await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
  });

  test("remembers the chosen theme and keeps both themes accessible", async ({ page }) => {
    await page.goto("/");
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    await page.getByRole("button", { name: "Dark theme" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await expect(page.getByText("No jobs yet")).toBeVisible();
    await expectAccessible(page);

    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await expect(page.getByRole("button", { name: "Light theme" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    const { jobId } = await submit(page);
    markFailed(jobId);
    await expect(page.getByRole("heading", { name: "We couldn’t caption this video" })).toBeVisible(
      WITHIN_ONE_POLL,
    );
    await expectAccessible(page);
  });

  test("starts dark when the system prefers dark", async ({ browser }) => {
    const context = await browser.newContext({ colorScheme: "dark" });
    const page = await context.newPage();
    await page.goto("/");
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await context.close();
  });

  for (const width of PHONE_WIDTHS) {
    test(`fits a ${width}px phone screen without sideways scrolling`, async ({ browser }) => {
      const context = await browser.newContext({ viewport: { width, height: PHONE_HEIGHT } });
      const page = await context.newPage();
      const { jobId } = await submit(page);
      await expectNoSidewaysScroll(page);
      await expect(page.getByRole("button", { name: "Dark theme" })).toBeInViewport({ ratio: 1 });
      // No stepper label may break mid-word, even the longest one.
      await expect(page.locator(".step-label")).toHaveCount(3);
      await page.evaluate(() => document.fonts.ready);
      const labelLines = await page
        .locator(".step-label")
        .evaluateAll((labels) =>
          labels.map((label) =>
            Math.round(
              label.getBoundingClientRect().height / parseFloat(getComputedStyle(label).lineHeight),
            ),
          ),
        );
      expect(labelLines).toEqual([1, 1, 1]);

      markCompleted(jobId);
      await expect(page.getByRole("heading", { name: "Your captions are ready" })).toBeVisible(
        WITHIN_ONE_POLL,
      );
      await expectNoSidewaysScroll(page);
      const download = page.getByRole("button", { name: "Download captions (.vtt)" });
      const card = await page.locator(".job-card").boundingBox();
      const button = await download.boundingBox();
      expect((button?.x ?? 0) + (button?.width ?? 0)).toBeLessThanOrEqual(
        (card?.x ?? 0) + (card?.width ?? 0),
      );

      await page.goto("/");
      await expect(page.getByRole("list", { name: "Recent jobs" })).toBeVisible();
      await expectNoSidewaysScroll(page);
      await context.close();
    });
  }
});
