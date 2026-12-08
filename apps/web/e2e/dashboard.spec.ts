import { readFileSync } from "node:fs";

import { expect, test, type Page } from "@playwright/test";

import { login as fillLogin } from "./helpers";

/**
 * Phase 6: dashboard per role, events with reminders, monthly report exports, the member
 * Attendance tab. One sign-in per role (the API allows 10 logins a minute).
 */

const API = process.env.PLAYWRIGHT_API_URL ?? "http://localhost:5050";

async function login(page: Page, identifier: string) {
  await fillLogin(page, identifier);
  await expect(page).not.toHaveURL(/\/login/, { timeout: 15_000 });
}

/** API calls with the signed-in page's session (no second login). */
async function apiFrom(page: Page) {
  // From the page itself, as the app does: same origin, cookie and CSRF header.
  const access_token = await page.evaluate(async (api) => {
    const res = await fetch(`${api}/api/v1/auth/refresh`, {
      method: "POST",
      credentials: "include",
      headers: { "X-Requested-With": "bhma" },
    });
    return ((await res.json()) as { access_token: string }).access_token;
  }, API);
  expect(access_token).toBeTruthy();
  const headers = { Authorization: `Bearer ${access_token}` };
  return {
    get: async <T>(path: string) =>
      (await (await page.request.get(`${API}${path}`, { headers })).json()) as T,
    delete: async (path: string) => page.request.delete(`${API}${path}`, { headers }),
  };
}

test("Bishop: church dashboard with finance, the switcher, report exports", async ({ page }) => {
  test.setTimeout(90_000);
  await login(page, "bishop@demo.bhma.test");
  await page.goto("/dashboard");
  for (const heading of [
    "Average Sunday attendance",
    "Who came last Sunday",
    "Needs follow-up",
    "Upcoming events",
  ]) {
    await expect(page.getByRole("heading", { name: heading })).toBeVisible();
  }
  await expect(page.getByRole("heading", { name: /collections$/ })).toBeVisible();
  await expect(page.getByText("Total members")).toBeVisible();
  await expect(page.getByRole("link", { name: "Start Gate Register" })).toBeVisible();

  // The switcher moves to one department and back, kept in the address.
  const viewing = page.getByLabel("Viewing:");
  await viewing.selectOption({ label: "Youth" });
  await expect(page).toHaveURL(/department=/);
  await expect(page.getByText("My attendance")).toBeVisible();
  await viewing.selectOption({ label: "Whole church" });
  await expect(page.getByText("Consent pending")).toBeVisible();

  // Reports: open, export, step back a month.
  await page.goto("/reports");
  await expect(page.getByRole("heading", { name: "Attendance each Sunday" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Attendance rate by department" })).toBeVisible();
  const pdf = page.waitForEvent("download");
  await page.getByRole("button", { name: "PDF", exact: true }).click();
  const pdfFile = await pdf;
  expect(pdfFile.suggestedFilename()).toMatch(/^attendance-whole-church-\d{4}-\d{2}\.pdf$/);
  expect(
    readFileSync(await pdfFile.path())
      .subarray(0, 4)
      .toString(),
  ).toBe("%PDF");
  const xlsx = page.waitForEvent("download");
  await page.getByRole("button", { name: "Excel", exact: true }).click();
  const xlsxFile = await xlsx;
  expect(xlsxFile.suggestedFilename()).toMatch(/\.xlsx$/);
  expect(
    readFileSync(await xlsxFile.path())
      .subarray(0, 2)
      .toString(),
  ).toBe("PK"); // a zip
  await page.getByRole("button", { name: "Previous month" }).click();
  await expect(page).toHaveURL(/month=/);
  await expect(page.getByRole("heading", { name: "Attendance each Sunday" })).toBeVisible();
});

test("Secretary: no finance card, adds an event with a reminder, a member's Attendance tab", async ({
  page,
}) => {
  test.setTimeout(90_000);
  await login(page, "secretary@demo.bhma.test");
  await page.goto("/dashboard");
  await expect(page.getByRole("heading", { name: "Needs follow-up" })).toBeVisible();
  await expect(page.getByRole("heading", { name: /collections$/ })).toHaveCount(0);

  const title = `Prayer night ${Date.now().toString().slice(-5)}`;
  await page.goto("/events");
  await page.getByRole("button", { name: "Add event" }).click();
  const form = page.locator("section").filter({ has: page.locator("#event-form-heading") });
  await form.getByLabel("Title").fill(title);
  // The 15th of next month (Nairobi).
  const [y, m] = new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Nairobi" })
    .format(new Date())
    .split("-")
    .map(Number) as [number, number];
  const day = m === 12 ? `${y + 1}-01-15` : `${y}-${String(m + 1).padStart(2, "0")}-15`;
  await form.getByLabel("Date").fill(day);
  await form.getByLabel("Starts").fill("19:00");
  await form.getByLabel("Venue (optional)").fill("Church hall");
  await form.getByRole("button", { name: "Add event" }).click();
  await page.getByRole("button", { name: "Next month" }).click();
  const card = page.getByRole("listitem").filter({ hasText: title });
  await expect(card).toBeVisible();
  await card.getByRole("button", { name: /^Send reminder to Everyone/ }).click();
  await expect(card.getByText(/Reminder scheduled for Everyone/)).toBeVisible();

  const api = await apiFrom(page);
  const month = day.slice(0, 7);
  const list = await api.get<{
    items: { id: string; title: string; reminder: { status: string } }[];
  }>(`/api/v1/events?from=${month}-01&to=${month}-28`);
  const saved = list.items.find((e) => e.title === title);
  expect(saved?.reminder.status).toBe("scheduled");
  await api.delete(`/api/v1/events/${saved!.id}`);

  const members = await api.get<{ items: { id: string }[] }>("/api/v1/members?page_size=5");
  await page.goto(`/members/${members.items[0]!.id}`);
  await page.getByRole("tab", { name: "Attendance" }).click();
  await expect(page.getByRole("heading", { name: "Sunday attendance" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Department meetings" })).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export PDF" }).click();
  expect((await download).suggestedFilename()).toMatch(/\.pdf$/);
});

test("Leader: their team's dashboard and report only", async ({ page }) => {
  await login(page, "leader@demo.bhma.test");
  await page.goto("/dashboard");
  await expect(page.getByText("Team members")).toBeVisible();
  await expect(page.getByText("Church average")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Team follow-up" })).toBeVisible();
  await expect(page.getByText("Total members")).toHaveCount(0);

  await page.goto("/reports");
  await expect(page.getByRole("heading", { name: "Attendance by member" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Whole church" })).toHaveCount(0);
});

test("Usher: no dashboard, the app opens on the gate", async ({ page }) => {
  await login(page, "usher@demo.bhma.test");
  await expect(page).toHaveURL(/\/gate/);
});
