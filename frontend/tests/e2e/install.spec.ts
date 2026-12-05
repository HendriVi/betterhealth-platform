import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { writeFileSync } from "node:fs";

test("manifest and branded icons are served by the real backend without offline health caching", async ({
  page,
  request,
}) => {
  const boot = page.waitForResponse((response) =>
    response.url().endsWith("/api/v1/auth/browser/config"),
  );
  await page.goto("/");
  expect((await boot).headers()["cache-control"]).toBe("no-store");
  const response = await request.get("/manifest.webmanifest");
  expect(response.status()).toBe(200);
  expect(response.headers()["content-type"]).toContain(
    "application/manifest+json",
  );
  const manifest = await response.json();
  expect(manifest.display).toBe("standalone");
  expect(manifest.start_url).toBe("/");
  expect(manifest.scope).toBe("/");
  for (const icon of manifest.icons) {
    const r = await request.get(icon.src);
    expect(r.status()).toBe(200);
    const bytes = await r.body();
    const [width, height] = icon.sizes.split("x").map(Number);
    expect(bytes.readUInt32BE(16)).toBe(width);
    expect(bytes.readUInt32BE(20)).toBe(height);
  }
  const apple = await request.get(
    (await page.locator('link[rel="apple-touch-icon"]').getAttribute("href")) ||
      "",
  );
  expect(apple.status()).toBe(200);
  expect((await apple.body()).readUInt32BE(16)).toBe(180);
  expect(
    await page.evaluate(
      async () => (await navigator.serviceWorker.getRegistrations()).length,
    ),
  ).toBe(0);
  expect(await page.evaluate(async () => await caches.keys())).toEqual([]);
  const cdp = await page.context().newCDPSession(page);
  const parsed = await cdp.send("Page.getAppManifest");
  expect(parsed.errors).toEqual([]);
  const eligibility = await cdp.send("Page.getInstallabilityErrors");
  writeFileSync(
    "test-results/installability.json",
    JSON.stringify(
      {
        manifestParseErrors: parsed.errors,
        chromiumInstallabilityErrors: eligibility.installabilityErrors,
        scope:
          "Headless Chromium check; not a native Windows or phone installation",
      },
      null,
      2,
    ),
  );
});

test("German installation guidance fits a phone viewport and preserves keyboard accessibility", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "Change interface language" }).click();
  await page
    .getByRole("button", { name: "Als App verwenden", exact: true })
    .click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toHaveAttribute("lang", "de");
  await expect(dialog).toContainText("Zum Home-Bildschirm");
  await expect(dialog).toContainText("127.0.0.1 auf dem Telefon");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  expect(
    (
      await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
        .analyze()
    ).violations,
  ).toEqual([]);
  await page.screenshot({
    path: "../documentation/screenshots/pwa-install-phone-de.png",
    fullPage: true,
  });
  await page.keyboard.press("Escape");
  await expect(dialog).not.toBeVisible();
  await page.getByLabel("Email address").fill("synthetic-offline@example.com");
  await page.context().setOffline(true);
  await expect(page.getByRole("status")).toContainText("Keine Verbindung");
  await expect(page.getByLabel("Email address")).toHaveValue(
    "synthetic-offline@example.com",
  );
  await page.context().setOffline(false);
  await expect(page.getByRole("status")).not.toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem("bh_locale"))).toBe(
    "de",
  );
});
