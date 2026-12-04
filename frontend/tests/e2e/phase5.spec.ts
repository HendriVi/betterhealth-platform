import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { devPassword } from "./credentials";
async function signIn(page: Page, clinical = true) {
  const response = await page.request.post("/api/v1/auth/login", {
    data: {
      email: clinical
        ? "synthetic-clinician@example.com"
        : "synthetic-patient-01@example.com",
      password: devPassword,
    },
  });
  expect(response.ok()).toBeTruthy();
  const tokens = await response.json();
  const base = process.env.BH_E2E_URL || "http://localhost:3000";
  await page.context().addCookies([
    {
      name: "bh_access",
      value: tokens.access_token,
      url: base,
      httpOnly: true,
      secure: base.startsWith("https:"),
      sameSite: "Strict",
    },
  ]);
  await page.goto(clinical ? "/clinician/care" : "/client/progress");
  await expect(
    page.getByRole("heading", {
      name: clinical ? "Care operations" : "Progress",
      exact: true,
    }),
  ).toBeVisible();
}
async function accessible(page: Page) {
  expect(
    (
      await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
        .analyze()
    ).violations,
  ).toEqual([]);
}
const prefix = process.env.BH_SCREENSHOT_PREFIX || "phase5";
const now = () => new Date().toISOString().slice(0, 16);

test("clinical appointment and weekly outcome reach the client workspace", async ({
  page,
  browser,
}) => {
  await signIn(page);
  await page.getByText("Request an appointment", { exact: true }).click();
  const request = page.locator("form").filter({
    has: page.getByRole("button", { name: "Send appointment request" }),
  });
  await request.getByLabel("Appointment type").selectOption("consultation");
  await request.getByLabel("Preferred appointment time").fill(now());
  await request
    .getByRole("button", { name: "Send appointment request" })
    .click();
  const appointment = page
    .locator("article")
    .filter({
      has: page.getByRole("heading", {
        name: "consultation · requested",
        exact: true,
      }),
    })
    .last();
  await appointment.getByLabel("Confirmed appointment time").fill(now());
  await appointment
    .getByRole("button", { name: "Confirm appointment", exact: true })
    .click();
  await expect(
    page
      .getByRole("heading", { name: "consultation · confirmed", exact: true })
      .last(),
  ).toBeVisible();
  await page
    .getByText("Record or correct a weekly outcome", { exact: true })
    .first()
    .click();
  const outcome = page
    .locator("form")
    .filter({ has: page.getByRole("button", { name: "Save weekly outcome" }) })
    .first();
  await outcome.getByLabel("Outcome week").selectOption("0");
  await outcome.getByLabel("Actual measurement date and time").fill(now());
  await outcome.getByLabel("Fatigue (0–10)", { exact: true }).fill("4");
  await outcome.getByLabel("Function (0–10)", { exact: true }).fill("6");
  await outcome.getByLabel("Adherence (%)").fill("80");
  await outcome.getByLabel("Satisfaction (1–5)").fill("4");
  await outcome.getByLabel("Clinician workload (minutes, if known)").fill("18");
  await outcome.getByRole("button", { name: "Save weekly outcome" }).click();
  await expect(
    page
      .getByRole("table", { name: "Assessment schedule" })
      .first()
      .getByRole("row")
      .nth(1),
  ).toContainText("6");
  await accessible(page);
  await page.screenshot({
    path: `../documentation/screenshots/${prefix}-clinician-care.png`,
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await accessible(page);
  const context = await browser.newContext({
      ignoreHTTPSErrors: process.env.BH_TEST_LOCAL_CA === "true",
    }),
    client = await context.newPage();
  await signIn(client, false);
  await expect(
    client
      .getByRole("table", { name: "Assessment schedule" })
      .first()
      .getByRole("row")
      .nth(1),
  ).toContainText("6");
  await client.setViewportSize({ width: 390, height: 844 });
  await accessible(client);
  await client.screenshot({
    path: `../documentation/screenshots/${prefix}-client-progress.png`,
    fullPage: true,
  });
  await context.close();
});

test("processed neurophysiology and psychiatric responses reach clinical review", async ({
  page,
}) => {
  await signIn(page);
  await page
    .getByText("Record processed neurophysiology", { exact: true })
    .click();
  const neuro = page.locator("form").filter({
    has: page.getByRole("button", { name: "Save neurophysiology record" }),
  });
  await neuro.getByLabel("Modality", { exact: true }).selectOption("qEEG");
  await neuro.getByLabel("Measurement time", { exact: true }).fill(now());
  for (const label of [
    "Device manufacturer",
    "Device model",
    "Firmware/software version",
    "Measurement method",
    "Protocol identifier",
    "Protocol/assessment version",
    "Laboratory or source",
  ])
    await neuro
      .getByLabel(label, { exact: true })
      .fill("SYNTHETIC protocol-v1");
  await neuro
    .getByLabel("Original measurement unit", { exact: true })
    .fill("uV^2");
  await neuro
    .getByLabel("Measurement conditions", { exact: true })
    .fill("SYNTHETIC eyes-closed acquisition");
  await neuro
    .getByLabel("Artifact fraction (0–1)", { exact: true })
    .fill("0.03");
  await neuro
    .getByLabel("Processed feature JSON", { exact: true })
    .fill('{"alpha_power":2.1}');
  const saved = page.waitForResponse(
    (r) =>
      r.url().includes("/neurotechnology/patients/") &&
      r.request().method() === "POST",
  );
  await neuro
    .getByRole("button", { name: "Save neurophysiology record" })
    .click();
  expect((await saved).status()).toBe(201);
  await page.getByText("Record an assessment", { exact: true }).click();
  const assessment = page.locator("form").filter({
    has: page.getByRole("button", { name: "Save structured assessment" }),
  });
  await assessment
    .getByLabel("Instrument", { exact: true })
    .selectOption("PHQ-9");
  await assessment
    .getByLabel("Instrument/method version", { exact: true })
    .fill("SYNTHETIC software-test-v1");
  await assessment.getByLabel("Assessment time", { exact: true }).fill(now());
  await assessment
    .getByLabel("Responses in item order, separated by commas", { exact: true })
    .fill("0,0,0,0,0,0,0,0,1");
  await assessment
    .getByLabel("Usage and translation permission reference", { exact: true })
    .fill("SYNTHETIC scoring fixture; no item wording redistributed");
  await assessment
    .getByLabel("Assessment methodology", { exact: true })
    .fill("SYNTHETIC scoring test");
  await assessment
    .getByLabel("Device", { exact: true })
    .fill("SYNTHETIC desktop");
  await assessment
    .getByLabel("Completion conditions", { exact: true })
    .fill("SYNTHETIC supervised test");
  await assessment
    .getByRole("button", { name: "Save structured assessment" })
    .click();
  await page
    .getByRole("navigation", { name: "Clinical navigation" })
    .getByRole("button", { name: "Overview", exact: true })
    .click();
  await expect(
    page
      .getByRole("heading", { name: "Psychiatric response awaiting review" })
      .first(),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Record clinical follow-up", exact: true })
    .first()
    .click();
  await expect(
    page.getByRole("heading", { name: "Psychiatric response awaiting review" }),
  ).toHaveCount(0);
});
