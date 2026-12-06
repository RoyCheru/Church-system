import { expect, request, test, type BrowserContext, type Page } from "@playwright/test";

import { DEMO_PASSWORD } from "./demo-users";
import { login as fillLogin } from "./helpers";

const API = process.env.PLAYWRIGHT_API_URL ?? "http://localhost:5050";
const USHER = "usher@demo.bhma.test";

type Service = { id: string; start_time: string; title: string; counts?: { total: number } };

/** Sign in and wait until the app has taken us off the login page. */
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
  };
}

/** A fresh ad-hoc service for this test, so runs never share check-ins. */
async function freshService(): Promise<Service> {
  const api = await apiAs("secretary@demo.bhma.test");
  for (;;) {
    const m = Math.floor(Math.random() * 60 * 24);
    const time = `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
    const s = await api.post<Service & { error?: unknown }>("/api/v1/services", {
      title: `Test ${Date.now().toString().slice(-5)}`,
      start_time: time,
    });
    if (!s.error) return s;
  }
}

async function openGate(page: Page, service: Service) {
  await page.goto("/gate");
  const chip = page.getByRole("button", { name: `${service.start_time} ${service.title}` });
  await chip.click();
  await expect(chip).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("status").filter({ hasText: "All synced" })).toBeVisible({
    timeout: 20_000,
  });
  await expect(page.getByRole("button", { name: /^Present: / }).first()).toBeVisible();
}

async function serverTotal(serviceId: string): Promise<number> {
  const api = await apiAs("secretary@demo.bhma.test");
  const s = await api.get<{ counts: { total: number } }>(`/api/v1/services/${serviceId}/summary`);
  return s.counts.total;
}

async function addVisitor(page: Page, name: string, gender: "Man" | "Woman") {
  await page.getByRole("button", { name: "New visitor" }).click();
  const form = page.getByRole("region", { name: "New visitor" });
  await form.getByLabel("Full name").fill(name);
  await form.getByRole("radio", { name: gender, exact: true }).click();
  await form.getByRole("button", { name: "Add and check in" }).click();
  await expect(form).toBeHidden();
}

test("exit criterion: offline, 30 check-ins and 2 visitors sync once on reconnect", async ({
  page,
  context,
}) => {
  test.setTimeout(120_000);
  const service = await freshService();
  await login(page, USHER);
  await expect(page).toHaveURL(/\/gate$/);
  await openGate(page, service);

  await context.setOffline(true);
  const present = page.getByRole("button", { name: /^Present: / });
  for (let i = 0; i < 30; i++) {
    await present.first().click();
    await expect(page.getByTestId("checked-in-total")).toHaveText(String(i + 1));
  }
  const tag = Date.now().toString().slice(-5);
  await addVisitor(page, `Offline Visitor A${tag}`, "Woman");
  await addVisitor(page, `Offline Visitor B${tag}`, "Man");
  await expect(page.getByTestId("checked-in-total")).toHaveText("32");
  await expect(page.getByText("Offline · 32 to sync")).toBeVisible();

  await context.setOffline(false);
  await expect(page.getByRole("status").filter({ hasText: "All synced" })).toBeVisible({
    timeout: 30_000,
  });
  expect(await serverTotal(service.id)).toBe(32);

  // Syncing again (another round, a reload) changes nothing.
  await page.reload();
  await expect(page.getByRole("status").filter({ hasText: "All synced" })).toBeVisible({
    timeout: 20_000,
  });
  expect(await serverTotal(service.id)).toBe(32);
});

test("exit criterion: two ushers checking in the same person make one record", async ({
  browser,
}) => {
  test.setTimeout(90_000);
  const service = await freshService();
  const phones: BrowserContext[] = [await browser.newContext(), await browser.newContext()];
  const pages = await Promise.all(phones.map((c) => c.newPage()));
  await login(pages[0], USHER);
  await login(pages[1], "secretary@demo.bhma.test");
  await expect(pages[1]).toHaveURL(/\/dashboard$/);
  for (const p of pages) await openGate(p, service);

  // Both offline, both tap the same first person, both reconnect.
  const name = await pages[0]
    .getByRole("button", { name: /^Present: / })
    .first()
    .getAttribute("aria-label");
  for (const [i, p] of pages.entries()) {
    await phones[i].setOffline(true);
    await p.getByRole("button", { name: name! }).click();
  }
  for (const [i, p] of pages.entries()) {
    await phones[i].setOffline(false);
    await expect(p.getByRole("status").filter({ hasText: "All synced" })).toBeVisible({
      timeout: 30_000,
    });
  }
  expect(await serverTotal(service.id)).toBe(1);
  await Promise.all(phones.map((c) => c.close()));
});

test("the gate opens again after a reload with no connection", async ({ page, context }) => {
  test.setTimeout(90_000);
  const service = await freshService();
  await login(page, USHER);
  await openGate(page, service);
  // The service worker must be in charge before the network goes away.
  await page.evaluate(async () => {
    await navigator.serviceWorker.ready;
  });
  await page.reload();
  await expect(page.getByRole("button", { name: /^Present: / }).first()).toBeVisible();

  await context.setOffline(true);
  await page.reload();
  await expect(page.getByText(/Offline · \d+ to sync/)).toBeVisible({ timeout: 20_000 });
  await page.getByRole("button", { name: `${service.start_time} ${service.title}` }).click();
  await page
    .getByRole("button", { name: /^Present: / })
    .first()
    .click();
  await expect(page.getByText("Offline · 1 to sync")).toBeVisible();
  await context.setOffline(false);
  await expect(page.getByRole("status").filter({ hasText: "All synced" })).toBeVisible({
    timeout: 30_000,
  });
  expect(await serverTotal(service.id)).toBe(1);
});

test("a leader sees who from their team has arrived and marks an early arrival", async ({
  page,
}) => {
  await login(page, "leader@demo.bhma.test");
  await page.goto("/gate");
  await expect(page.getByRole("heading", { name: "My teams today" })).toBeVisible();
  const headline = page.getByText(/today: \d+ of \d+ arrived/);
  await expect(headline).toBeVisible();
  const before = Number(/: (\d+) of/.exec((await headline.textContent()) ?? "")?.[1]);
  const waiting = page.getByRole("region", { name: "Not arrived yet" });
  const early = waiting.getByRole("button", { name: "Arrived early" });
  if ((await early.count()) === 0) test.skip(true, "everyone in the team has arrived already");
  await early.first().click();
  await expect(headline).toHaveText(new RegExp(`: ${before + 1} of`));
  await expect(
    page.getByRole("region", { name: "Arrived" }).getByText("· early").first(),
  ).toBeVisible();
});
