import { expect, type Page } from "@playwright/test";

import { DEMO_PASSWORD } from "./demo-users";

export async function login(page: Page, identifier: string, password = DEMO_PASSWORD) {
  await page.goto("/login");
  await page.getByLabel("Phone number or email").fill(identifier);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Log in" }).click();
}

export async function expectOn(page: Page, path: string) {
  await expect(page).toHaveURL(new RegExp(`${path}$`));
}
