import { expect, request, test, type Page } from "@playwright/test";

import { DEMO_PASSWORD } from "./demo-users";
import { login as fillLogin } from "./helpers";

/** Phase 10b: attendance refinements (R-50, ADR-051/052/053). */

const API = process.env.PLAYWRIGHT_API_URL ?? "http://localhost:5050";

async function login(page: Page, identifier: string) {
  await fillLogin(page, identifier);
  await expect(page).not.toHaveURL(/\/login/, { timeout: 15_000 });
}

async function apiAs(identifier: string) {
  const ctx = await request.newContext({ baseURL: API });
  const res = await ctx.post("/api/v1/auth/login", {
    data: { identifier, password: DEMO_PASSWORD },
  });
  expect(res.ok()).toBeTruthy();
  const { access_token } = (await res.json()) as { access_token: string };
  const headers = { Authorization: `Bearer ${access_token}` };
  return {
    get: async <T>(path: string) => (await (await ctx.get(path, { headers })).json()) as T,
  };
}

type Sundays = { sundays: { date: string; services: { id: string }[] }[] };
type Backfill = {
  people: { id: string; full_name: string; present: boolean; method: string | null }[];
};

test("exit criterion: the Secretary records who came on a past Sunday", async ({ page }) => {
  test.setTimeout(90_000);
  const api = await apiAs("secretary@demo.bhma.test");
  const { sundays } = await api.get<Sundays>("/api/v1/backfill/sundays");
  // The oldest Sunday in the window: often one the app never saw.
  const day = sundays[sundays.length - 1]!.date;

  await login(page, "secretary@demo.bhma.test");
  await page.goto(`/attendance?date=${day}&tab=record`);
  const setUp = page.getByRole("button", { name: "Set up this Sunday to record who came" });
  const people = page.getByRole("list", { name: "People" });
  await expect(setUp.or(people)).toBeVisible({ timeout: 15_000 });
  if (await setUp.isVisible()) await setUp.click();
  await expect(people).toBeVisible();

  // Pick someone not yet ticked.
  await page.getByLabel("Find a person").fill("Wairimu");
  const box = people.getByRole("checkbox").first();
  const name = (await people.getByRole("listitem").first().getAttribute("aria-label"))!;
  const wasTicked = await box.isChecked();
  await box.click();
  await page.getByRole("button", { name: /^Save · \d+ present/ }).click();
  await expect(page.getByText(/^Saved: \d+ added, \d+ removed\.$/)).toBeVisible();

  const services = (await api.get<Sundays>("/api/v1/backfill/sundays")).sundays.find(
    (s) => s.date === day,
  )!.services;
  const view = await api.get<Backfill>(`/api/v1/services/${services[0]!.id}/backfill`);
  const row = view.people.find((p) => p.full_name === name)!;
  expect(row.present).toBe(!wasTicked);

  // Put it back as it was (an untick voids the backfilled row; nothing is deleted).
  await people.getByRole("checkbox").first().click();
  await page.getByRole("button", { name: /^Save · \d+ present/ }).click();
  await expect(page.getByText(/^Saved: /)).toBeVisible();
});

test("exit criterion: a leader opens Absent from the dashboard and adds a reason", async ({
  page,
}) => {
  test.setTimeout(90_000);
  await login(page, "leader@demo.bhma.test");
  await page.goto("/dashboard");
  await page.getByRole("link", { name: /see who and why/ }).click();
  await expect(page).toHaveURL(/\/attendance\?.*tab=absent/);
  const list = page.getByRole("list", { name: "Absent" });
  await expect(list.or(page.getByText("Nobody was missing."))).toBeVisible({ timeout: 15_000 });
  test.skip(!(await list.isVisible()), "Nobody in the leader's team missed last Sunday.");

  const first = list.getByRole("listitem").first();
  const name = (await first.getAttribute("aria-label"))!;
  await first.getByRole("button", { name: /(Add|Change) reason for/ }).click();
  const form = page.getByRole("form", { name: `Reason for ${name}` });
  await form.getByRole("button", { name: "Travel", exact: true }).click();
  await form.getByRole("button", { name: "Save reason" }).click();
  await expect(form).toHaveCount(0); // closes once saved
  await expect(
    list.getByRole("listitem", { name }).getByText("Travel", { exact: true }),
  ).toBeVisible();

  // Filters on the phone: "With reason" now includes them.
  await page
    .getByRole("group", { name: "Show" })
    .getByRole("button", { name: /^With reason/ })
    .click();
  await expect(list.getByRole("listitem", { name })).toBeVisible();
});

test("a member's Attendance tab reads X of Y Sundays, by month", async ({ page }) => {
  await login(page, "secretary@demo.bhma.test");
  const api = await apiAs("secretary@demo.bhma.test");
  const members = await api.get<{ items: { id: string }[] }>("/api/v1/members?page_size=5");
  await page.goto(`/members/${members.items[0]!.id}`);
  await page.getByRole("tab", { name: "Attendance" }).click();
  await expect(
    page.getByText(/^(\d+ of \d+ Sundays? \(\d+%\)|No Sundays counted yet)$/),
  ).toBeVisible();
  await expect(page.getByRole("list", { name: "Last 6 months" }).getByRole("listitem")).toHaveCount(
    6,
  );
  await page.getByRole("button", { name: "Previous month" }).click();
  await expect(page.getByRole("button", { name: "Next month" })).toBeEnabled();
  await page.getByRole("button", { name: "This year" }).click();
  await expect(
    page.getByRole("heading", { name: String(new Date().getFullYear()) }).first(),
  ).toBeVisible();
});
