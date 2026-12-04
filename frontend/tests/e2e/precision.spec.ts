import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { devPassword } from "./credentials";
async function signIn(page: Page, clinical: boolean) {
  const r = await page.request.post("/api/v1/auth/login", {
    data: {
      email: clinical
        ? "synthetic-clinician@example.com"
        : "synthetic-patient-01@example.com",
      password: devPassword,
    },
  });
  expect(r.ok()).toBeTruthy();
  const { access_token } = await r.json();
  const base = process.env.BH_E2E_URL || "http://localhost:3000";
  await page.context().addCookies([
    {
      name: "bh_access",
      value: access_token,
      url: base,
      httpOnly: true,
      secure: base.startsWith("https:"),
      sameSite: "Strict",
    },
  ]);
  await page.goto(clinical ? "/clinician/nutrition" : "/client/meals");
  await expect(
    page.getByRole("heading", { name: "Individual measured-response memory" }),
  ).toBeVisible();
  await expect(page.getByText("Loading measured responses…")).toHaveCount(0, {
    timeout: 25000,
  });
}
test("client confirms a meal start and compares proposals without logging consumption", async ({
  page,
}) => {
  await signIn(page, false);
  await page
    .getByRole("button", { name: "Confirm meal start now", exact: true })
    .click();
  await expect(
    page.getByText("Meal start recorded. Link your meal after logging it."),
  ).toBeVisible();
  const comparison = page.locator("section").filter({
    has: page.getByRole("heading", {
      name: "Compare proposed meals",
      exact: true,
    }),
  });
  const opts = comparison.locator("fieldset");
  for (let n = 0; n < 2; n++) {
    await opts
      .nth(n)
      .getByLabel("Find an ingredient")
      .fill("SYNTHETIC balanced ingredient");
    await opts
      .nth(n)
      .getByRole("button", { name: "Search ingredients" })
      .click();
    await expect(
      opts.nth(n).getByLabel("Ingredient", { exact: true }),
    ).toBeVisible();
    await opts
      .nth(n)
      .getByRole("button", { name: "Add ingredient", exact: true })
      .click();
  }
  await comparison
    .getByRole("button", { name: "Compare proposed meals", exact: true })
    .click();
  await expect(
    comparison.getByText(
      "Proposed meals are not recorded as eaten. No universal meal score is produced.",
    ),
  ).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  expect(
    (
      await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
        .analyze()
    ).violations,
  ).toEqual([]);
  await page.screenshot({
    path: "test-results/client-measured-mobile.png",
    fullPage: true,
  });
});
test("clinician designs a protocol and saves a weekly candidate in the unified plan workflow", async ({
  page,
}) => {
  await signIn(page, true);
  await page
    .getByRole("button", { name: "Design calibration protocol", exact: true })
    .click();
  await expect(
    page.getByRole("table", { name: "Proposed calibration schedule" }),
  ).toBeVisible();
  await expect(
    page.getByText(/Expected scorable responses under simulation assumptions/),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Generate weekly draft", exact: true })
    .click();
  await expect(
    page.getByText(
      "Weekly draft saved. Review it in Care plan before approving the exact version.",
    ),
  ).toBeVisible({ timeout: 20000 });
  expect(
    (
      await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
        .analyze()
    ).violations,
  ).toEqual([]);
  await page.screenshot({
    path: "test-results/clinician-metabolic-workspace.png",
    fullPage: true,
  });
});
