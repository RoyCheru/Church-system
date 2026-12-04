import { defineConfig, devices } from "@playwright/test";

/**
 * Smoke tests (login per role, gate register online/offline, import review, dashboard per role)
 * arrive from Phase 1. Not run in CI during Phase 0.
 */
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  retries: process.env.CI ? 1 : 0,
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL ?? "http://localhost:3000",
    trace: "on-first-retry",
  },
  projects: [
    { name: "mobile", use: { ...devices["Pixel 7"] } },
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
  ],
});
