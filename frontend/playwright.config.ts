import { existsSync } from "node:fs";
import { defineConfig } from "@playwright/test";
if (
  process.env.BH_TEST_LOCAL_CA === "true" &&
  !["localhost", "127.0.0.1"].includes(
    new URL(process.env.BH_E2E_URL || "http://localhost:3000").hostname,
  )
)
  throw new Error(
    "Certificate exception is restricted to loopback test servers",
  );
export default defineConfig({
  testDir: "./tests/e2e",
  timeout: 120000,
  expect: { timeout: 15000 },
  fullyParallel: false,
  workers: 1,
  reporter: [["list"], ["json", { outputFile: "test-results/results.json" }]],
  use: {
    baseURL: process.env.BH_E2E_URL || "http://localhost:3000",
    headless: true,
    ignoreHTTPSErrors: process.env.BH_TEST_LOCAL_CA === "true",
    launchOptions: {
      executablePath:
        process.env.BH_CHROMIUM ||
        (existsSync("/usr/bin/chromium") ? "/usr/bin/chromium" : undefined),
      args: ["--no-sandbox", "--disable-dev-shm-usage"],
    },
    trace: "retain-on-failure",
  },
  projects: [
    { name: "desktop", use: { viewport: { width: 1360, height: 1000 } } },
  ],
});
