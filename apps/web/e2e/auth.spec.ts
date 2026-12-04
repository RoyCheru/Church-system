import { expect, test } from "@playwright/test";

import { DEMO_ROLES } from "./demo-users";
import { expectOn, login } from "./helpers";

test.describe("each seeded role sees the right navigation", () => {
  for (const r of DEMO_ROLES) {
    test(`${r.role}`, async ({ page }, info) => {
      await login(page, r.login);
      await expectOn(page, r.home);
      if (info.project.name === "desktop") {
        const sidebar = page.locator("aside nav[aria-label='Main'] a");
        await expect(sidebar).toHaveText(r.sidebar);
      }
    });
  }
});

test("mobile: usher gets only Register and More in the bottom nav", async ({ page }, info) => {
  test.skip(info.project.name !== "mobile");
  await login(page, "usher@demo.bhma.test");
  await expectOn(page, "/gate");
  const bottom = page.locator("nav[aria-label='Main']:visible a");
  await expect(bottom).toHaveText(["Register", "More"]);
});

test("mobile: secretary bottom nav", async ({ page }, info) => {
  test.skip(info.project.name !== "mobile");
  await login(page, "secretary@demo.bhma.test");
  const bottom = page.locator("nav[aria-label='Main']:visible a");
  await expect(bottom).toHaveText(["Home", "Members", "Register", "Messages", "More"]);
});

test("restricted screen for a page outside the role", async ({ page }) => {
  await login(page, "usher@demo.bhma.test");
  await expectOn(page, "/gate");
  await page.goto("/members");
  await expect(page.getByRole("heading", { name: "Restricted" })).toBeVisible();
  await page.getByRole("link", { name: "Go to my home screen" }).click();
  await expectOn(page, "/gate");
});

test("signed-out visitors are sent to login and back afterwards", async ({ page }) => {
  await page.goto("/settings");
  await expect(page).toHaveURL(/\/login\?next=%2Fsettings$/);
  await page.getByLabel("Phone number or email").fill("admin@demo.bhma.test");
  await page.getByLabel("Password").fill("Demo-pass-2026");
  await page.getByRole("button", { name: "Log in" }).click();
  await expectOn(page, "/settings");
});

test("wrong password shows an error", async ({ page }) => {
  await login(page, "bishop@demo.bhma.test", "not-the-password");
  await expect(
    page.getByRole("alert").filter({ hasText: "Wrong phone/email or password." }),
  ).toBeVisible();
});

test("session survives a reload (refresh cookie) and ends on logout", async ({ page }) => {
  await login(page, "secretary@demo.bhma.test");
  await expectOn(page, "/dashboard");
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Ruth");
  await page.goto("/more");
  await page.getByRole("button", { name: "Log out" }).click();
  await expectOn(page, "/login");
  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/login/);
});
