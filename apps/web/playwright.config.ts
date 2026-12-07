import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end tests run against a real API + web server.
 *
 * By default Playwright starts both (or reuses ones already running locally):
 *   - API:  E2E_API_COMMAND  (default: `python -m uvicorn evidencehub.main:app --port 8000`,
 *           run from the repo root with the virtualenv active and DATABASE_URL set)
 *   - Web:  `npm run dev` on E2E_PORT (default 3000)
 * Set E2E_BASE_URL to point at an already-running deployment and skip both servers.
 */
const port = Number(process.env.E2E_PORT ?? 3000);
const external = Boolean(process.env.E2E_BASE_URL);
const baseURL = process.env.E2E_BASE_URL ?? `http://localhost:${port}`;
const apiURL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: external
    ? undefined
    : [
        {
          command: process.env.E2E_API_COMMAND ?? "python -m uvicorn evidencehub.main:app --port 8000",
          cwd: "../..",
          url: `${apiURL}/health`,
          reuseExistingServer: !process.env.CI,
          timeout: 120_000,
          stdout: "pipe",
        },
        {
          command: `npm run dev -- --port ${port}`,
          url: baseURL,
          reuseExistingServer: !process.env.CI,
          timeout: 120_000,
        },
      ],
});
