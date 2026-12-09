import { expect, test, type Page } from "@playwright/test";

import { login as fillLogin } from "./helpers";

/**
 * Phase 10: the Secretary makes a contact-update form; a visitor answers it on the public link;
 * the unmatched answer becomes a new member (AC2); the same person's later update is approved
 * change by change (AC1, R-47). The usher can't open Forms. Repeatable: each run uses a new
 * form and phone number.
 */

async function login(page: Page, identifier: string) {
  await fillLogin(page, identifier);
  await expect(page).not.toHaveURL(/\/login/, { timeout: 15_000 });
}

test.describe.configure({ mode: "serial" });

const stamp = Date.now() % 100_000;
const title = `Contact check ${stamp}`;
const name = `Esther Test${stamp}`;
const phone = `0799${String(stamp).padStart(6, "0")}`;
let slug = "";

async function answer(page: Page, location: string, sms: "Yes" | "No") {
  await page.goto(`/f/${slug}`);
  await expect(page.getByRole("heading", { name: title })).toBeVisible({ timeout: 30_000 });
  await page.getByLabel("Full name").fill(name);
  await page.getByLabel("Phone number").fill(phone);
  await page.getByLabel("Location").fill(location);
  await page.getByRole("button", { name: sms, exact: true }).click();
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByRole("heading", { name: "Thank you!" })).toBeVisible();
}

async function openResponses(page: Page) {
  await page.goto("/forms");
  await page.getByRole("button", { name: new RegExp(title) }).click({ timeout: 30_000 });
  await page.getByRole("tab", { name: /Responses/ }).click();
}

test("Secretary makes a contact-update form", async ({ page }) => {
  test.setTimeout(90_000);
  await login(page, "secretary@demo.bhma.test");
  await page.goto("/forms");
  await page.getByRole("button", { name: "New form" }).click({ timeout: 30_000 });
  const make = page.getByRole("form", { name: "New form" });
  await make.getByLabel("Title").fill(title);
  await make.getByRole("button", { name: "Contact update" }).click();
  await make.getByRole("button", { name: "Make form" }).click();
  await expect(page.getByRole("heading", { name: title })).toBeVisible();
  const questions = page.getByRole("list", { name: "Questions" });
  await expect(questions.getByText("Phone · used to match the member")).toBeVisible();
  await expect(questions.getByText("Yes / No · records SMS consent")).toBeVisible();
  await page.getByRole("tab", { name: "Share" }).click();
  const link = await page.getByTestId("public-link").innerText();
  slug = link.split("/f/")[1]!.trim();
  expect(slug).toBeTruthy();
});

test("A visitor answers; the Secretary adds them as a new member (AC2)", async ({ page }) => {
  test.setTimeout(120_000);
  await answer(page, "Ruaka", "Yes");
  await login(page, "secretary@demo.bhma.test");
  await openResponses(page);
  const card = page.getByRole("listitem").filter({ hasText: name }).first();
  await expect(card.getByText("Not on the list")).toBeVisible();
  await card.getByRole("button", { name: "Review" }).click();
  await card.getByLabel("Gender").selectOption("female");
  await card.getByRole("button", { name: "Add to members" }).click();
  await expect(page.getByText(`${name} is now on the list.`)).toBeVisible();
});

test("Their update is approved change by change (AC1)", async ({ page }) => {
  test.setTimeout(120_000);
  await answer(page, "Gachie", "No");
  await login(page, "secretary@demo.bhma.test");
  await openResponses(page);
  const card = page
    .getByRole("listitem")
    .filter({ hasText: "Matched" })
    .filter({ hasText: name })
    .first();
  await card.getByRole("button", { name: "Review" }).click();
  await expect(card.getByText("Ruaka → Gachie")).toBeVisible();
  // Untick the SMS change; approve only the location.
  await card.getByRole("checkbox").nth(1).uncheck();
  await card.getByRole("button", { name: "Approve 1 change" }).click();
  // It leaves "To review"; under All it shows what was applied.
  await expect(card).toBeHidden();
  await page.getByRole("button", { name: /^All/ }).click();
  await expect(page.getByText(/Location: Ruaka → Gachie/).first()).toBeVisible();
});

test("The usher can't open Forms", async ({ page }) => {
  await login(page, "usher@demo.bhma.test");
  await page.goto("/forms");
  await expect(page.getByRole("tab", { name: "Builder" })).toBeHidden();
  await expect(page.getByRole("button", { name: "New form" })).toBeHidden();
});
