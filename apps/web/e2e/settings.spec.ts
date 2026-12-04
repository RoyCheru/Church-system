import { expect, test } from "@playwright/test";

import { expectOn, login } from "./helpers";

test.describe.configure({ mode: "serial" });

test("super admin invites a user who must then set a password", async ({ page, browser }, info) => {
  test.skip(info.project.name !== "desktop", "runs once");
  const phone = `07${String(Date.now()).slice(-8)}`;
  await login(page, "admin@demo.bhma.test");
  await expectOn(page, "/settings");
  await page.getByRole("link", { name: "Invite" }).click();
  await page.getByLabel("Full name", { exact: true }).fill("Test Usher");
  await page.getByLabel("Male", { exact: true }).check();
  await page.getByLabel("Phone number", { exact: true }).fill(phone);
  await page.getByLabel("Role", { exact: true }).selectOption({ label: "Gate Usher" });
  await page.getByRole("button", { name: "Invite" }).click();
  const temp = (await page.getByTestId("temp-password").textContent())?.trim() ?? "";
  expect(temp).toHaveLength(12);

  const ctx = await browser.newContext();
  const newcomer = await ctx.newPage();
  await login(newcomer, phone, temp);
  await expectOn(newcomer, "/change-password");
  await newcomer.getByLabel("Temporary password").fill(temp);
  await newcomer.getByLabel("New password", { exact: true }).fill("My-own-pass-1");
  await newcomer.getByLabel("Repeat new password").fill("My-own-pass-1");
  await newcomer.getByRole("button", { name: "Save new password" }).click();
  await expectOn(newcomer, "/gate");
  await ctx.close();
});

test("super admin cannot switch on finance permissions; the Bishop can toggle pastoral notes", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "runs once");
  await login(page, "admin@demo.bhma.test");
  await page.getByRole("tab", { name: "Secretary" }).click();
  await expect(page.getByRole("switch", { name: "Read pastoral notes for Secretary" })).toHaveCount(
    0,
  );
  await expect(
    page.getByRole("switch", { name: "Add & edit members for Secretary" }),
  ).toBeVisible();

  await page.goto("/more");
  await page.getByRole("button", { name: "Log out" }).click();
  await expectOn(page, "/login");
  await login(page, "bishop@demo.bhma.test");
  await expectOn(page, "/dashboard");
  await page.goto("/settings");
  await page.getByRole("tab", { name: "Secretary" }).click();
  const toggle = page.getByRole("switch", { name: "Read pastoral notes for Secretary" });
  await expect(toggle).toHaveAttribute("aria-checked", "false");
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-checked", "true");
  await toggle.click(); // restore the install default
  await expect(toggle).toHaveAttribute("aria-checked", "false");
  await expect(page.getByRole("switch", { name: "Add & edit members for Secretary" })).toHaveCount(
    0,
  );
});
