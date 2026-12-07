import { expect, test } from "@playwright/test";

/**
 * The core user journey: sign in → upload a document → wait for ingestion →
 * ask a question about it → the answer cites the uploaded document.
 *
 * Requires a migrated + seeded database (`make migrate seed`). The document body
 * contains a run-specific token so repeated runs never hit the duplicate-upload check.
 */
const ADMIN_EMAIL = process.env.E2E_EMAIL ?? "admin@example.com";
const ADMIN_PASSWORD = process.env.E2E_PASSWORD ?? "demo-password-123";

test("sign in, upload, ask, and see a citation", async ({ page }) => {
  const runId = `${Date.now()}`;
  const title = `Robotics Lab Safety ${runId}`;
  const body = [
    `# ${title}`,
    "",
    "## Lab access",
    "",
    "The robotics lab door code rotates every 14 days. Only staff who completed the",
    "machine-safety induction may request the code from the facilities team.",
    "",
    "## Protective equipment",
    "",
    "Everyone inside the robotics lab must wear ANSI Z87.1 safety goggles while any",
    `robot arm is powered. Reference ${runId}.`,
    "",
  ].join("\n");

  // 1. Sign in.
  await page.goto("/login");
  await page.getByLabel("Work email").fill(ADMIN_EMAIL);
  await page.getByLabel("Password").fill(ADMIN_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/workspace/);

  // 2. Upload a document.
  await page.goto("/documents");
  await page.getByRole("button", { name: "Upload documents" }).first().click();
  await page.getByTestId("file-input").setInputFiles({
    name: `robotics-lab-safety-${runId}.md`,
    mimeType: "text/markdown",
    buffer: Buffer.from(body, "utf-8"),
  });
  await page.getByRole("button", { name: "Upload", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("Uploaded. Ingestion started.")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();

  // 3. Wait for ingestion to finish (the list polls while documents are processing).
  const row = page.getByTestId("document-row").filter({ hasText: `robotics-lab-safety-${runId}.md` });
  await expect(row).toBeVisible();
  await expect(row.locator("[data-status]")).toHaveAttribute("data-status", "ready", { timeout: 90_000 });

  // 4. Ask a question that only the new document answers.
  await page.goto("/chat");
  await page.getByLabel("Your question").fill("How often does the robotics lab door code rotate?");
  await page.getByLabel("Your question").press("Enter");

  // 5. The answer streams in and cites the uploaded document.
  const answer = page.getByTestId("assistant-message").last();
  const chip = answer.getByTestId("citation-chip").filter({ hasText: title });
  await expect(chip.first()).toBeVisible({ timeout: 60_000 });
  await expect(answer).toContainText("14 days");

  // The source drawer shows the cited passage.
  await chip.first().click();
  await expect(page.getByRole("dialog")).toContainText("rotates every 14 days");

  // Clean up so repeated runs don't accumulate documents or chats in the demo workspace.
  const api = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
  const csrf = { "X-Requested-With": "evidencehub" };
  await expect(page).toHaveURL(/\/chat\/[0-9a-f-]{36}$/);
  const conversationId = new URL(page.url()).pathname.split("/").pop();
  expect((await page.request.delete(`${api}/conversations/${conversationId}`, { headers: csrf })).ok()).toBeTruthy();
  const list = await page.request.get(`${api}/documents?q=${runId}`);
  for (const doc of (await list.json()).items as { id: string }[]) {
    const res = await page.request.delete(`${api}/documents/${doc.id}`, { headers: csrf });
    expect(res.ok()).toBeTruthy();
  }
});
