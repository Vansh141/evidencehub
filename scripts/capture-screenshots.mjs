// Regenerate the README screenshots in docs/screenshots/.
// Needs the app running with the sample KB ingested (`make dev` + `make ingest`) and Chromium
// installed for Playwright (`npx playwright install chromium`).
//
//   node scripts/capture-screenshots.mjs                 # web on http://localhost:3000
//   WEB_URL=http://localhost:3100 node scripts/capture-screenshots.mjs
import { mkdir } from "node:fs/promises";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const WEB = process.env.WEB_URL ?? "http://localhost:3000";
const API = process.env.API_URL ?? "http://localhost:8000";
const OUT = fileURLToPath(new URL("../docs/screenshots/", import.meta.url));
const EMAIL = process.env.DEMO_EMAIL ?? "admin@example.com";
const PASSWORD = process.env.DEMO_PASSWORD ?? "demo-password-123";

await mkdir(OUT, { recursive: true });
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
const shot = (name) => page.screenshot({ path: join(OUT, name) });

await page.goto(`${WEB}/login`);
await page.getByLabel("Work email").fill(EMAIL);
await page.getByLabel("Password").fill(PASSWORD);
await page.getByRole("button", { name: "Sign in" }).click();
await page.waitForURL(/\/workspace/);

// Chat: a grounded answer, then a refusal.
await page.goto(`${WEB}/chat`);
for (const question of [
  "How many PTO days do I get, and how many can I carry over?",
  "What is the deductible on the company dental plan?",
]) {
  const before = await page.getByTestId("assistant-message").count();
  await page.getByLabel("Your question").fill(question);
  await page.getByLabel("Your question").press("Enter");
  await page.getByTestId("assistant-message").nth(before).locator("text=/ms|s$/").first().waitFor();
  await page.waitForTimeout(500);
}
await shot("chat.png");
await page.waitForURL(/\/chat\/[0-9a-f-]{36}$/);
const conversationId = new URL(page.url()).pathname.split("/").pop();

// Debugger for the first answer.
await page.getByRole("button", { name: "Debug retrieval" }).first().click();
await page.getByRole("dialog").waitFor();
await page.waitForTimeout(600);
await shot("debugger.png");
await page.keyboard.press("Escape");

// Source drawer for a citation.
await page.getByTestId("citation-chip").first().click();
await page.getByRole("dialog").waitFor();
await page.waitForTimeout(600);
await shot("citation.png");
await page.keyboard.press("Escape");

await page.goto(`${WEB}/documents`);
await page.getByTestId("document-row").first().waitFor();
await shot("documents.png");

await page.goto(`${WEB}/evaluation`);
await page.waitForTimeout(1500);
await shot("evaluation.png");

// Don't leave the screenshot conversation in the demo user's history.
await page.request.delete(`${API}/conversations/${conversationId}`, {
  headers: { "X-Requested-With": "evidencehub" },
});
await browser.close();
console.log(`Screenshots written to ${OUT}`);
