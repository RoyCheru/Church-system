import { expect, test, type Page } from "@playwright/test";

import { expectOn, login } from "./helpers";

async function openMember(page: Page, name: string) {
  await page.goto("/members");
  await page.getByRole("searchbox", { name: "Search members" }).fill(name);
  await page
    .getByRole("list", { name: "Members" })
    .getByRole("link", { name: new RegExp(name) })
    .first()
    .click();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
}

test("exit criterion: a leader sees only their departments' members", async ({ page }) => {
  // Find a member outside Praise & Worship as the Secretary.
  await login(page, "secretary@demo.bhma.test");
  await expectOn(page, "/dashboard");
  await openMember(page, "Baraka Kimani"); // Children's Ministry only
  const outsider = page.url();

  await page.context().clearCookies();
  await login(page, "leader@demo.bhma.test"); // leads Praise & Worship (incl. Choir, Instrumentalists)
  await page.waitForURL((u) => !u.pathname.startsWith("/login"));
  await page.goto("/members");
  const list = page.getByRole("list", { name: "Members" });
  await expect(list).toBeVisible();
  await page.getByRole("searchbox", { name: "Search members" }).fill("Grace Wanjiru");
  await expect(list.getByRole("link", { name: /Grace Wanjiru/ })).toBeVisible(); // in Choir
  await page.getByRole("searchbox", { name: "Search members" }).fill("Baraka");
  await expect(page.getByText("No one matches.")).toBeVisible();

  await page.goto(outsider);
  await expect(page.getByText("not found, or is outside your departments")).toBeVisible();

  await page.goto("/departments");
  const tree = page.getByRole("list", { name: "Departments" });
  await expect(tree.getByRole("link", { name: /Praise & Worship/ })).toBeVisible();
  await expect(tree.getByRole("link", { name: /Elders/ })).toHaveCount(0);
});

test("secretary adds a member and is warned about a duplicate", async ({ page }) => {
  await login(page, "secretary@demo.bhma.test");
  await expectOn(page, "/dashboard");
  await page.goto("/members/new");
  await page.getByLabel("Full name").fill("Grace Wanjiru");
  await page.getByText("Female", { exact: true }).click();
  await expect(page.getByText("Woman", { exact: true })).toBeVisible(); // live category badge
  await page.getByRole("button", { name: "Add member" }).click();
  await expect(page.getByText("This might be someone already on the list.")).toBeVisible();

  const name = `E2E Person ${Date.now()}`;
  await page.getByLabel("Full name").fill(name);
  await page.getByText("Male", { exact: true }).click();
  await page.getByText("Child", { exact: true }).click();
  await expect(page.getByText("Child", { exact: true }).last()).toBeVisible();
  await page.getByRole("button", { name: "Add member" }).click();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Details" })).toHaveAttribute("aria-selected", "true");
});

test("profile: pastoral notes for the Bishop only", async ({ page }) => {
  await login(page, "bishop@demo.bhma.test");
  await expectOn(page, "/dashboard");
  await openMember(page, "Grace Wanjiru");
  await expect(page.getByRole("heading", { name: "Contact & personal" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Departments" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Pastoral notes" })).toBeVisible();
  await expect(page.getByText("Leads the Tuesday prayer meeting", { exact: false })).toBeVisible();
  await expect(page.getByRole("link", { name: "Call" })).toHaveAttribute("href", /^tel:\+254/);

  await page.context().clearCookies();
  await login(page, "secretary@demo.bhma.test");
  await expectOn(page, "/dashboard");
  await openMember(page, "Grace Wanjiru");
  await expect(page.getByRole("heading", { name: "Data & privacy" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Pastoral notes" })).toHaveCount(0);
});

test("departments tree expands to sub-teams", async ({ page }) => {
  await login(page, "secretary@demo.bhma.test");
  await expectOn(page, "/dashboard");
  await page.goto("/departments");
  await page.getByRole("button", { name: /Show sub-teams of Praise & Worship/ }).click();
  await expect(page.getByRole("link", { name: /Choir/ })).toBeVisible();
  await expect(page.getByRole("button", { name: "Add sub-team" })).toBeVisible();
  await page.getByRole("link", { name: /Choir/ }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Choir" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Leaders" })).toBeVisible();
});
