import { expect, test, type Page } from "@playwright/test";

import { login as fillLogin } from "./helpers";

/**
 * Phase 9: the Bishop records a collection for the Treasurer to verify and sees the month and
 * a member's giving; the Treasurer confirms it without seeing totals; the Super Admin is kept
 * out. Repeatable: each run records a new amount.
 */

async function login(page: Page, identifier: string) {
  await fillLogin(page, identifier);
  await expect(page).not.toHaveURL(/\/login/, { timeout: 15_000 });
}

test.describe.configure({ mode: "serial" });

const amount = String(1000 + (Date.now() % 9000));
const shown = `KES ${Number(amount).toLocaleString("en-KE")}`;

test("Bishop: month totals, record for the Treasurer, audit log, giving", async ({ page }) => {
  test.setTimeout(120_000);
  await login(page, "bishop@demo.bhma.test");
  await page.goto("/finance");
  const month = page.getByRole("region", { name: /collections$/ });
  await expect(month).toBeVisible({ timeout: 30_000 });
  await expect(month.getByText(/^KES [\d,]+$/)).toBeVisible();

  const form = page.getByRole("form", { name: "Record a collection" });
  await form.getByRole("group", { name: "Type" }).getByRole("button", { name: "Offering" }).click();
  await form.getByLabel("Amount (KES)").fill(amount);
  await form.getByLabel("Verified by").selectOption({ label: "Peter Otieno" });
  await form.getByRole("button", { name: "Save & send for verification" }).click();
  await expect(form.getByText(/Peter Otieno has been asked to verify it/)).toBeVisible();
  const entry = page.getByRole("listitem").filter({ hasText: shown }).first();
  await expect(entry.getByText("Awaiting 2nd counter")).toBeVisible();
  await expect(entry.getByRole("button", { name: /^Confirm/ })).toHaveCount(0); // not theirs

  await page.getByRole("link", { name: "Audit log →" }).click();
  await expect(page.getByRole("heading", { name: "Finance audit log" })).toBeVisible({
    timeout: 30_000,
  });
  await expect(page.getByText(/^Recorded · Samuel Kariuki/).first()).toBeVisible();
});

test("Treasurer: confirms the entry, sees no totals", async ({ page }) => {
  test.setTimeout(90_000);
  await login(page, "treasurer@demo.bhma.test");
  await page.goto("/finance");
  const waiting = page.getByRole("list", { name: "Waiting for you to verify" });
  await expect(waiting).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("region", { name: /collections$/ })).toHaveCount(0);
  const mine = waiting.getByRole("listitem").filter({ hasText: shown }).first();
  await mine.getByRole("button", { name: `Confirm ${shown}` }).click();
  await expect(
    page.getByRole("listitem").filter({ hasText: shown }).first().getByText("Verified"),
  ).toBeVisible();
});

test("Super Admin cannot open Finance", async ({ page }) => {
  await login(page, "admin@demo.bhma.test");
  await page.goto("/finance");
  await expect(page.getByRole("form", { name: "Record a collection" })).toBeHidden();
  await expect(page.getByRole("heading", { name: "Finance", level: 1 })).toBeHidden();
});
