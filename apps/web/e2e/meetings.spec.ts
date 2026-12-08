import { expect, request, test, type Page } from "@playwright/test";

import { DEMO_PASSWORD } from "./demo-users";
import { login as fillLogin } from "./helpers";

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
    delete: async (path: string) => ctx.delete(path, { headers }),
  };
}

type Register = {
  meeting: { id: string; title: string; locked: boolean };
  people: { id: string; full_name: string }[];
  marks: { member_id: string; status: string; absence_reason: string | null }[];
  counts: { present: number; late: number; absent: number; marked: number; total: number };
};

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

function nairobiToday(): { weekday: string } {
  const name = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Africa/Nairobi",
    weekday: "long",
  }).format(new Date());
  return { weekday: String(WEEKDAYS.indexOf(name)) };
}

test("exit criterion: a leader sets up a weekly practice, takes the register offline, it syncs", async ({
  page,
  context,
}) => {
  test.setTimeout(120_000);
  const api = await apiAs(LEADER);
  const tree = await api.get<{ items: { id: string; name: string }[] }>("/api/v1/departments");
  const dept = tree.items[0];
  const title = `Practice ${Date.now().toString().slice(-5)}`;

  await login(page, LEADER);
  await page.goto(`/departments/${dept.id}`);
  await page.getByRole("button", { name: "Add weekly meeting" }).click();
  const form = page.getByRole("form", { name: "New weekly meeting" });
  await form.getByLabel("Title").fill(title);
  await form.getByLabel("Every").selectOption(nairobiToday().weekday);
  await form.getByLabel("Time").fill("23:30");
  await form.getByRole("button", { name: "Save weekly meeting" }).click();
  await expect(page.getByRole("list", { name: "Weekly meetings" }).getByText(title)).toBeVisible();

  // Today's practice is there, ready for the register.
  await page.getByRole("link", { name: /Open registers/ }).click();
  await page
    .getByRole("list", { name: "Today" })
    .getByRole("link", { name: new RegExp(title) })
    .click();
  await expect(page.getByRole("region", { name: "Department register" })).toBeVisible();
  const meetingId = new URL(page.url()).searchParams.get("id")!;
  const people = page.getByRole("list", { name: "Register" }).getByRole("listitem");
  await expect(people.first()).toBeVisible();
  await expect(page.getByRole("status").filter({ hasText: "All synced" })).toBeVisible({
    timeout: 20_000,
  });

  // No signal from here on.
  await context.setOffline(true);
  const absent = people.nth(0);
  const late = people.nth(1);
  await absent.getByRole("radio", { name: "Absent" }).click();
  await expect(page.getByRole("button", { name: "Pick a reason for 1 absent" })).toBeDisabled();
  await absent.getByRole("radio", { name: "Travel" }).click();
  await late.getByRole("radio", { name: "Late" }).click();
  await page.getByRole("button", { name: "Mark all present" }).click();
  const total = await people.count();
  await expect(page.getByRole("button", { name: /^Save register/ })).toHaveText(
    `Save register · ${total - 1} of ${total} present`,
  );
  await expect(page.getByText(`Offline · ${total} to sync`)).toBeVisible();
  await expect(
    page.getByText("Saved on this phone. It syncs when you're back online."),
  ).toBeVisible();

  // Back online: everything reaches the server once.
  await context.setOffline(false);
  await expect(page.getByRole("status").filter({ hasText: "All synced" })).toBeVisible({
    timeout: 30_000,
  });
  const server = await api.get<Register>(`/api/v1/meetings/${meetingId}/register`);
  expect(server.counts).toMatchObject({ marked: total, absent: 1, late: 1, present: total - 1 });
  expect(server.marks.find((m) => m.status === "absent")?.absence_reason).toBe("travel");

  await page.getByRole("button", { name: /^Save register/ }).click();
  await expect(page).toHaveURL(/\/meetings$/);

  // Tidy up: remove the schedule (the marked meeting and its marks stay, ADR-022).
  const schedules = await api.get<{ items: { id: string; title: string }[] }>(
    `/api/v1/departments/${dept.id}/meeting-schedules`,
  );
  const mine = schedules.items.find((s) => s.title === title);
  if (mine) await api.delete(`/api/v1/meeting-schedules/${mine.id}`);
});

test("the register opens again after a reload with no connection", async ({ page, context }) => {
  test.setTimeout(90_000);
  await login(page, LEADER);
  await page.goto("/meetings");
  await page.evaluate(async () => {
    await navigator.serviceWorker.ready;
  });
  await page.reload();
  const first = page
    .getByRole("list", { name: /Today|Coming up/ })
    .getByRole("link")
    .first();
  await first.click();
  await expect(page.getByRole("region", { name: "Department register" })).toBeVisible();
  await expect(
    page.getByRole("list", { name: "Register" }).getByRole("listitem").first(),
  ).toBeVisible();

  await context.setOffline(true);
  await page.reload();
  await expect(page.getByRole("region", { name: "Department register" })).toBeVisible({
    timeout: 20_000,
  });
  await expect(
    page.getByRole("list", { name: "Register" }).getByRole("listitem").first(),
  ).toBeVisible();
  await context.setOffline(false);
});

test("exit criterion: a locked register changes only with a note", async ({ page }) => {
  const api = await apiAs(LEADER);
  const list = await api.get<{
    items: { id: string; locked: boolean; counts: { marked: number } }[];
  }>("/api/v1/meetings");
  const locked = list.items.find((m) => m.locked && m.counts.marked > 0);
  test.skip(!locked, "no locked register with marks in the demo data");
  await login(page, LEADER);
  await page.goto(`/meetings/register?id=${locked!.id}`);
  await expect(page.getByText(/Locked since/)).toBeVisible();
  const people = page.getByRole("list", { name: "Register" }).getByRole("listitem");
  await expect(people.first().getByRole("radio", { name: "Late" })).toBeDisabled();

  await page.getByRole("button", { name: "Edit with a note" }).click();
  const before = await api.get<Register>(`/api/v1/meetings/${locked!.id}/register`);
  const target = people.first();
  const name = (await target.getAttribute("aria-label"))!;
  const was = before.marks.find(
    (m) => m.member_id === before.people.find((p) => p.full_name === name)?.id,
  )?.status;
  const next = was === "late" ? "Present" : "Late";
  await target.getByRole("radio", { name: next }).click();
  const save = page.getByRole("button", { name: "Save changes" });
  await expect(save).toBeDisabled(); // no note yet
  await page
    .getByLabel("Why are you changing a locked register?")
    .fill("Arrived late, told me after");
  await save.click();
  await expect(page.getByText("Changes need a note")).toBeHidden();
  const after = await api.get<Register>(`/api/v1/meetings/${locked!.id}/register`);
  const id = after.people.find((p) => p.full_name === name)!.id;
  expect(after.marks.find((m) => m.member_id === id)?.status).toBe(next.toLowerCase());
});
