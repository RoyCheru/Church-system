import { expect, test, type Page } from "@playwright/test";

import { login as fillLogin } from "./helpers";

/**
 * Phase 8: compose and send an SMS (mock provider in dev), see it in Recent messages with its
 * progress, schedule one and cancel it, and who cannot open Messages. One sign-in per role.
 */

async function login(page: Page, identifier: string) {
  await fillLogin(page, identifier);
  await expect(page).not.toHaveURL(/\/login/, { timeout: 15_000 });
}

test("Secretary: send to a department, schedule and cancel", async ({ page }) => {
  test.setTimeout(90_000);
  await login(page, "secretary@demo.bhma.test");
  await page.goto("/messages");
  await expect(page.getByRole("heading", { name: "Messages", level: 1 })).toBeVisible({
    timeout: 30_000,
  });
  await expect(page.getByText("Sending via church phone").filter({ visible: true })).toBeVisible();

  const form = page.getByRole("form", { name: "New message" });
  const sendTo = form.getByRole("group", { name: "Send to" });
  for (const label of [/^Everyone \d+$/, /^Men \d+$/, /^Women \d+$/, /^Visitors \d+$/]) {
    await expect(sendTo.getByRole("button", { name: label })).toBeVisible();
  }
  const depts = form.getByLabel("Or choose a department");
  const youth = await depts.locator("option", { hasText: /^Youth \(/ }).getAttribute("value");
  await depts.selectOption(youth ?? "");
  const stamp = Date.now().toString().slice(-6);
  await form.getByRole("group", { name: "Template" }).getByRole("button").first().click();
  await form.getByLabel("Message").fill(`Youth meeting moved to 3pm (${stamp}). See you `);
  await form.getByRole("button", { name: "{first_name}" }).click();
  await expect(form.getByLabel("Message")).toHaveValue(/See you \{first_name\}/);
  await expect(form.getByText(/\d+ chars · 1 SMS/)).toBeVisible();
  const send = form.getByRole("button", { name: /^Send for \d+ (person|people)$/ });
  await expect(send).toBeEnabled();
  await send.click();
  await expect(form.getByText(/^Sending to \d+ (person|people)/)).toBeVisible();

  const recent = page.getByRole("list", { name: "Recent messages" });
  const card = recent.getByRole("listitem").filter({ hasText: "Youth" }).first();
  await expect(card).toBeVisible();
  await expect(card.getByText(/delivered/)).toBeVisible();

  // Schedule for later, then cancel it from its page.
  await sendTo.getByRole("button", { name: /^Women \d+$/ }).click();
  await form.getByLabel("Message").fill(`Women's fellowship on Saturday (${stamp})`);
  await form.getByRole("switch", { name: "Schedule for later" }).click();
  await expect(form.getByLabel("Date and time")).toBeVisible();

  // Phase 10c (R-51): review the recipients and leave one person out of this message.
  const schedule = form.getByRole("button", { name: /^Schedule for \d+ (person|people)$/ });
  const before = Number((await schedule.textContent())!.match(/\d+/)![0]);
  await form.getByRole("button", { name: "Review recipients" }).click();
  const people = form.getByRole("list", { name: "Recipients" });
  const first = people
    .getByRole("listitem")
    .filter({ has: page.getByRole("checkbox", { checked: true }) })
    .first();
  const leftOut = (await first.getAttribute("aria-label"))!;
  await first.getByRole("checkbox").uncheck();
  await expect(form.getByRole("button", { name: /Review recipients · 1 left out/ })).toBeVisible();
  await expect(schedule).toHaveText(new RegExp(`^Schedule for ${before - 1} (person|people)$`));
  await schedule.click();
  await expect(form.getByText(/^Scheduled for /)).toBeVisible();
  const scheduled = recent
    .getByRole("listitem")
    .filter({ hasText: /Scheduled for \d+ people/ })
    .first();
  await scheduled.getByRole("link", { name: "Women" }).click();
  await expect(page.getByRole("heading", { name: "Women", level: 1 })).toBeVisible({
    timeout: 30_000,
  });
  const list = page.getByRole("list", { name: "People" });
  await expect(list.getByRole("listitem").filter({ hasText: leftOut })).toContainText(
    "Left out by",
  );
  page.once("dialog", (d) => void d.accept());
  await page.getByRole("button", { name: "Cancel message" }).click();
  await expect(page.getByText("Cancelled", { exact: true }).first()).toBeVisible();
});

test("Gate usher cannot open Messages", async ({ page }) => {
  await login(page, "0711 000 005");
  await page.goto("/messages");
  await expect(page.getByRole("form", { name: "New message" })).toBeHidden();
  await expect(page.getByRole("heading", { name: "Messages", level: 1 })).toBeHidden();
});
