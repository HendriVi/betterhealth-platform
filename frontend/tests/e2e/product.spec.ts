import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { devPassword } from "./credentials";
const screenshots = "../documentation/screenshots/";
const prefix = process.env.BH_SCREENSHOT_PREFIX || "phase4";
// These real-API journeys follow the clinical/precision suites. Pace the batch
// to respect the unchanged 30/minute authentication limit on the shared test IP.
test.beforeAll(async () => {
  await new Promise((resolve) => setTimeout(resolve, 15_000));
});
async function demo(page: Page, clinical = false) {
  await page.goto("/");
  await page
    .getByRole("button", {
      name: clinical ? "Open clinician demo" : "Open client demo",
    })
    .click();
  await expect(page.locator("main")).toBeVisible();
  await expect(
    page.getByRole("heading", {
      name: clinical ? "Assigned patients" : "Your daily essentials",
      exact: true,
    }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Use as app", exact: true }).click();
  await expect(page.getByRole("dialog")).toContainText(
    "Keep your laptop and Docker Desktop running",
  );
  await page
    .getByRole("button", { name: "Close installation instructions" })
    .click();
}
async function nav(page: Page, name: string, clinical = false) {
  await page
    .getByRole("navigation", {
      name: clinical ? "Clinical navigation" : "Client navigation",
    })
    .getByRole("button", { name, exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name, exact: true }).first(),
  ).toBeVisible();
}
async function accessible(page: Page) {
  const result = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
    .analyze();
  expect(result.violations).toEqual([]);
}

test("client saves check-in, meal, sleep and medication through the API; records survive refresh", async ({
  page,
}) => {
  await demo(page);
  await page
    .getByRole("button", { name: "Daily check-in", exact: true })
    .click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("slider", { name: /Energy/ }).press("ArrowRight");
  await dialog
    .getByRole("button", { name: "Save record", exact: true })
    .click();
  await expect(dialog).not.toBeVisible();
  await expect(page.locator(".overview-metrics")).toContainText("6");
  await page
    .getByRole("button", { name: /Log a meal/ })
    .first()
    .click();
  await dialog.getByLabel("Food 1", { exact: true }).selectOption({ index: 1 });
  await dialog.getByLabel("Weight (g)", { exact: true }).fill("125");
  await dialog
    .getByRole("checkbox", { name: /I confirm these ingredients/ })
    .check();
  await dialog.getByRole("button", { name: "Save confirmed meal" }).click();
  await expect(dialog).not.toBeVisible();
  await nav(page, "Meals");
  await expect(page.locator(".meal-row").first()).toContainText("125 g");
  await page
    .locator(".meal-row")
    .first()
    .getByText("Observed glucose response", { exact: true })
    .click();
  await expect(page.locator(".meal-row").first()).toContainText(
    "No response metric is shown",
  );
  await nav(page, "Today");
  await page.getByRole("button", { name: /Log sleep/ }).click();
  await dialog.getByLabel("Sleep duration (hours)").fill("7.5");
  await dialog.getByRole("button", { name: "Save record" }).click();
  await expect(dialog).not.toBeVisible();
  await nav(page, "Health");
  await page.getByRole("button", { name: "Medications", exact: true }).click();
  await page.getByRole("button", { name: "Add medication" }).click();
  await dialog
    .getByLabel("Medication or supplement name")
    .fill("SYNTHETIC existing medication");
  await dialog.getByLabel("Dose", { exact: true }).fill("5");
  await dialog.getByLabel("Dose unit").fill("mg");
  await dialog.getByLabel("Started on").fill("2026-01-01");
  await dialog.getByRole("button", { name: "Save record" }).click();
  await expect(dialog).not.toBeVisible();
  await expect(page.locator("main")).toContainText(
    "SYNTHETIC existing medication",
  );
  await nav(page, "Today");
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Your daily essentials" }),
  ).toBeVisible();
  await expect(page.locator(".overview-metrics")).toContainText("7.5");
  await accessible(page);
  await page.screenshot({
    path: screenshots + prefix + "-client-desktop.png",
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(
    page.getByRole("navigation", { name: "Mobile navigation" }),
  ).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await accessible(page);
  await page.screenshot({
    path: screenshots + prefix + "-client-mobile.png",
    fullPage: true,
  });
});

test("clinician drafts and approves an adequate plan; client sees only the approved version", async ({
  page,
  browser,
}) => {
  await demo(page, true);
  await page.getByRole("button", { name: "Open workspace →" }).first().click();
  await expect(
    page.getByRole("heading", { name: "Overview", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Configure episode" }).click();
  const episodeDialog = page.getByRole("dialog");
  const previousGoal = await episodeDialog
    .getByLabel("Individual goal")
    .inputValue();
  const goal = previousGoal.includes("day-to-day energy")
    ? "SYNTHETIC: understand habitual meal responses and recovery"
    : "SYNTHETIC: understand habitual meal responses and day-to-day energy";
  await episodeDialog.getByLabel("Individual goal").fill(goal);
  await episodeDialog.getByRole("button", { name: "Save record" }).click();
  await expect(episodeDialog).not.toBeVisible();
  await expect(page.getByRole("heading", { name: goal })).toBeVisible();
  await expect(page.locator(".clinical-summary")).toContainText(
    "baseline collecting",
  );
  await nav(page, "Plan", true);
  await page.getByRole("button", { name: "Draft plan", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.locator("input[name=foods]").first().check();
  await dialog.getByRole("button", { name: "Save record" }).click();
  await expect(dialog).not.toBeVisible();
  await expect(
    page.getByRole("button", { name: "Approve exact plan version" }).first(),
  ).toBeVisible();
  const context = await browser.newContext({
    ignoreHTTPSErrors: process.env.BH_TEST_LOCAL_CA === "true",
  });
  const client = await context.newPage();
  await demo(client);
  await nav(client, "Plan");
  const before = await client.locator(".plan-detail").count();
  const draftsBefore = await page
    .getByRole("button", { name: "Approve exact plan version" })
    .count();
  const draft = page
    .locator(".plan-version")
    .filter({
      has: page.getByRole("button", { name: "Approve exact plan version" }),
    })
    .first();
  await draft
    .getByLabel("Clinical rationale, adequacy and contraindication review")
    .fill(
      "SYNTHETIC end-to-end clinician approval of conventional nutrient and allergy constraints",
    );
  await draft
    .getByRole("button", { name: "Approve exact plan version" })
    .click();
  await expect(
    page.getByRole("button", { name: "Approve exact plan version" }),
  ).toHaveCount(draftsBefore - 1);
  await client.reload();
  await expect(client.locator(".plan-detail")).toHaveCount(before + 1);
  await expect(client.locator("main")).toContainText("approved");
  await nav(page, "Overview", true);
  await accessible(page);
  await page.screenshot({
    path: screenshots + prefix + "-clinician-desktop.png",
    fullPage: true,
  });
  await context.close();
});

test("external signup verifies local email, sandbox upgrade changes access and cancellation keeps own records", async ({
  page,
}) => {
  await page.goto("/");
  await page
    .getByRole("button", { name: "Create an account", exact: true })
    .click();
  const email = `synthetic-external-${Date.now()}@example.com`;
  await page.getByLabel("Your name").fill("SYNTHETIC external client");
  await page.getByLabel("Age", { exact: true }).fill("32");
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password (at least 12 characters)").fill(devPassword);
  await page.getByRole("checkbox", { name: /I consent to processing/ }).check();
  await page.getByRole("button", { name: "Create demo account" }).click();
  await page.getByRole("button", { name: "Verify demo email" }).click();
  await page.getByLabel("Password", { exact: true }).fill(devPassword);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Your daily essentials" }),
  ).toBeVisible();
  await page
    .locator(".topbar")
    .getByRole("button", { name: "Settings", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Membership and optional services" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Basic access" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Explore Premium" }).click();
  const dialog = page.getByRole("dialog");
  await dialog
    .getByRole("checkbox", { name: /I confirm the displayed/ })
    .check();
  await dialog.getByRole("button", { name: "Continue in sandbox" }).click();
  await dialog.getByRole("button", { name: "Confirm sandbox payment" }).click();
  await expect(dialog).not.toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Premium included / active" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Cancel renewal" }).click();
  await expect(page.locator("main")).toContainText("cancelling");
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export my records" }).click();
  expect((await download).suggestedFilename()).toBe(
    "betterhealth-records.json",
  );
  await accessible(page);
});
