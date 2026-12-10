import { expect, request, test, type Page } from "@playwright/test";

import { DEMO_PASSWORD } from "./demo-users";
import { login as fillLogin } from "./helpers";

/** Phase 10a: outside guests at meetings (R-49, ADR-050). */

const API = process.env.PLAYWRIGHT_API_URL ?? "http://localhost:5050";
const LEADER = "leader@demo.bhma.test";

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
    post: async <T>(path: string, data: unknown) =>
      (await (await ctx.post(path, { headers, data })).json()) as T,
    delete: async (path: string) => ctx.delete(path, { headers }),
  };
}

type Register = {
  outside_guests: { id: string; full_name: string; note: string | null }[];
  counts: { present: number; marked: number; total: number; outside_guests: number };
};

function nairobiToday(): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Nairobi" }).format(new Date());
}

async function newMeeting(api: Awaited<ReturnType<typeof apiAs>>, title: string) {
  const tree = await api.get<{ items: { id: string }[] }>("/api/v1/departments");
  return api.post<{ id: string }>("/api/v1/meetings", {
    department_id: tree.items[0].id,
    title,
    type: "meeting",
    date: nairobiToday(),
    time: "23:45",
  });
}

test("exit criterion: nobody found, added as an outside guest; saved, shown, not counted", async ({
  page,
}) => {
  test.setTimeout(90_000);
  const api = await apiAs(LEADER);
  const meeting = await newMeeting(api, `Guests ${Date.now().toString().slice(-5)}`);
  const name = `Bishop Zawadi ${Date.now().toString().slice(-4)}`;

  await login(page, LEADER);
  await page.goto(`/meetings/register?id=${meeting.id}`);
  const people = page.getByRole("list", { name: "Register" }).getByRole("listitem");
  await expect(people.first()).toBeVisible();
  const total = await people.count();
  await page.getByRole("button", { name: "Mark all present" }).click();

  await page.getByRole("button", { name: "Add guest" }).click();
  await page.getByLabel("Find a member or visitor").fill(name);
  await expect(page.getByText("Nobody by that name in the church records.")).toBeVisible();
  await page.getByRole("button", { name: `Add "${name}" as an outside guest` }).click();
  const form = page.getByRole("form", { name: "Outside guest" });
  await expect(form.getByLabel("Name")).toHaveValue(name);
  await form.getByLabel("Note (optional)").fill("Guest speaker from Nakuru");
  await form.getByRole("button", { name: "Add outside guest" }).click();

  const outside = page.getByRole("region", { name: "Outside guests" });
  await expect(outside.getByText(name)).toBeVisible();
  await expect(outside.getByText(/Guest speaker from Nakuru/)).toBeVisible();
  // Shown, not counted.
  await expect(page.getByRole("button", { name: /^Save register/ })).toHaveText(
    `Save register · ${total} of ${total} present · 1 outside guest`,
  );
  await page.getByRole("button", { name: /^Save register/ }).click();
  await expect(page).toHaveURL(/\/meetings$/);

  const server = await api.get<Register>(`/api/v1/meetings/${meeting.id}/register`);
  expect(server.outside_guests.map((g) => [g.full_name, g.note])).toEqual([
    [name, "Guest speaker from Nakuru"],
  ]);
  expect(server.counts).toMatchObject({ present: total, total, outside_guests: 1 });

  // Still there when the register is opened again.
  await page.goto(`/meetings/register?id=${meeting.id}`);
  await expect(page.getByRole("region", { name: "Outside guests" }).getByText(name)).toBeVisible();

  await api.delete(`/api/v1/meetings/${meeting.id}`);
});

test("an outside guest added with no connection syncs when back online", async ({
  page,
  context,
}) => {
  test.setTimeout(90_000);
  const api = await apiAs(LEADER);
  const meeting = await newMeeting(api, `Offline guests ${Date.now().toString().slice(-5)}`);

  await login(page, LEADER);
  await page.goto(`/meetings/register?id=${meeting.id}`);
  await expect(
    page.getByRole("list", { name: "Register" }).getByRole("listitem").first(),
  ).toBeVisible();
  await expect(page.getByRole("status").filter({ hasText: "All synced" })).toBeVisible({
    timeout: 20_000,
  });

  await context.setOffline(true);
  await page.getByRole("button", { name: "Add outside guest" }).click();
  const form = page.getByRole("form", { name: "Outside guest" });
  await form.getByLabel("Name").fill("Pastor Wekesa");
  await form.getByRole("button", { name: "Add outside guest" }).click();
  const outside = page.getByRole("region", { name: "Outside guests" });
  await expect(outside.getByText("Pastor Wekesa")).toBeVisible();
  await expect(outside.getByText(/not sent yet/)).toBeVisible();

  await context.setOffline(false);
  await expect(page.getByRole("status").filter({ hasText: "All synced" })).toBeVisible({
    timeout: 30_000,
  });
  await expect(outside.getByText(/not sent yet/)).toHaveCount(0);
  const server = await api.get<Register>(`/api/v1/meetings/${meeting.id}/register`);
  expect(server.outside_guests.map((g) => g.full_name)).toEqual(["Pastor Wekesa"]);

  await api.delete(`/api/v1/meetings/${meeting.id}`);
});
