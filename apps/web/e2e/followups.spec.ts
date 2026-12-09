import { expect, test, type Page } from "@playwright/test";

import { login as fillLogin } from "./helpers";

/**
 * Phase 7: the visitors screen, logging a follow-up, the follow-up list and the automatic
 * rules in settings. Repeatable on the demo data: logs are kept open and the edited threshold
 * is put back. One sign-in per role (the API allows 10 logins a minute).
 */

async function login(page: Page, identifier: string) {
  await fillLogin(page, identifier);
  await expect(page).not.toHaveURL(/\/login/, { timeout: 15_000 });
}

test("Secretary: visitors, log a follow-up, the follow-up list", async ({ page }) => {
  test.setTimeout(90_000);
  await login(page, "secretary@demo.bhma.test");

  await page.goto("/visitors");
  await expect(page.getByRole("heading", { name: "Visitors" })).toBeVisible();
  const chips = page.getByRole("group", { name: "Show visitors" });
  for (const label of [/Need follow-up \d+/, /Attending \d+/, /Followed up \d+/, /All \d+/]) {
    await expect(chips.getByRole("button", { name: label })).toBeVisible();
  }
  await expect(page.getByText(/Alert rule:/)).toBeVisible();
  await chips.getByRole("button", { name: /All \d+/ }).click();
  await expect(page).toHaveURL(/filter=all/);

  // The follow-up list: log a call on the first open one, keeping it open.
  await page.goto("/followups");
  await expect(page.getByRole("heading", { name: "Follow-up" })).toBeVisible();
  await expect(page.getByRole("link", { name: /Visitors/ })).toBeVisible();
  const list = page.getByRole("list", { name: "Follow-ups" });
  await expect(list).toBeVisible();
  const card = list.getByRole("listitem").first();
  await card.getByRole("button", { name: "Log follow-up" }).click();
  const form = page.getByRole("form", { name: /Log follow-up for/ });
  await form.getByRole("button", { name: "Call", exact: true }).click();
  await form.getByRole("button", { name: "Will come" }).click();
  await form.getByLabel("Note (optional)").fill("Spoke on the phone");
  await form.getByRole("switch", { name: "Keep open" }).click();
  await form.getByRole("button", { name: "Save" }).click();
  await expect(form).toBeHidden();
  await expect(
    list.getByText(/Last: Called .* · Will come · “Spoke on the phone”/).first(),
  ).toBeVisible();

  // Kinds filter keeps to the address.
  await page
    .getByRole("group", { name: "Kind of follow-up" })
    .getByRole("button", { name: /Members absent/ })
    .click();
  await expect(page).toHaveURL(/kind=member_absent_sundays/);
  await page
    .getByRole("group", { name: "Open or closed" })
    .getByRole("button", { name: "Closed" })
    .click();
  await expect(page).toHaveURL(/status=closed/);
});

test("Bishop: change a rule threshold in settings (R-39)", async ({ page }) => {
  await login(page, "bishop@demo.bhma.test");
  await page.goto("/settings");
  const rules = page.getByRole("region", { name: "Automatic rules" });
  await expect(rules.getByRole("heading", { name: "Automatic rules" })).toBeVisible();
  const row = rules.getByRole("listitem").filter({ hasText: "Visitor follow-up alert" });
  await expect(row.getByText("Notify the pastor when a visitor misses 2 Sundays")).toBeVisible();

  await row.getByRole("button", { name: "Change number" }).click();
  await row.getByLabel("Number of Sundays").fill("3");
  await row.getByRole("button", { name: "Save" }).click();
  await expect(row.getByText("Notify the pastor when a visitor misses 3 Sundays")).toBeVisible();

  // Put it back.
  await row.getByRole("button", { name: "Change number" }).click();
  await row.getByLabel("Number of Sundays").fill("2");
  await row.getByRole("button", { name: "Save" }).click();
  await expect(row.getByText("Notify the pastor when a visitor misses 2 Sundays")).toBeVisible();
  await expect(rules.getByRole("switch", { name: "Birthday SMS", exact: true })).toBeVisible();
});

test("Usher: no visitors list", async ({ page }) => {
  await login(page, "usher@demo.bhma.test");
  await page.goto("/visitors");
  await expect(page.getByRole("heading", { name: "Visitors" })).toBeHidden();
});
