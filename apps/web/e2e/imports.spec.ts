import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

import { expectOn, login } from "./helpers";

const REGISTERS = path.resolve(__dirname, "../../api/tests/fixtures/registers");

/** The visible review entry for a person: a card on phones, a table row on desktop. */
function entry(page: Page, name: string) {
  return page.locator(`:is(li, tbody)[aria-label="${name}"]:visible`);
}

async function undoFromReview(page: Page) {
  await page.getByRole("button", { name: "Undo this import" }).click();
  await page.getByRole("button", { name: "Yes, remove the people it added" }).click();
  await expect(page.getByText("This import was undone.")).toBeVisible();
}

test("sheet import: review, fix a flagged row, skip the duplicate, save, undo", async ({
  page,
}) => {
  const digits = Date.now().toString().slice(-6);
  // Letters only: digits in a search are also matched against phone numbers.
  const tag = [...digits].map((d) => "abcdefghij"[Number(d)]).join("");
  const csv = [
    "BANANA HILLS MEMBERS",
    "Jina,Simu,Makazi,Jinsia",
    `Amos Kibet ${tag},0722 ${digits.slice(0, 3)} ${digits.slice(3)},Ruaka,M`,
    `Neema Atieno ${tag},,Karuri,X`,
    "Grace Wanjiru,0711 000 004,Banana,F",
  ].join("\n");

  await login(page, "secretary@demo.bhma.test");
  await expectOn(page, "/dashboard");
  await page.goto("/members/import");
  await page.getByRole("link", { name: /Import Excel \/ CSV/ }).click();
  await page.locator("#sheet-file").setInputFiles({
    name: "members.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(csv),
  });
  await page.getByRole("button", { name: "Read the file" }).click();

  await expect(page.getByRole("heading", { name: "Review import" })).toBeVisible();
  const save = page.getByRole("button", { name: "Import 2 members" });
  await expect(save).toBeDisabled(); // a row needs review

  const grace = entry(page, "Grace Wanjiru");
  await expect(grace.getByText(/Possible duplicate of Grace Wanjiru/)).toBeVisible();

  await page.getByRole("button", { name: "Needs review 1" }).click();
  const neema = entry(page, `Neema Atieno ${tag}`);
  await expect(neema.getByText(/Gender "X" not recognised/)).toBeVisible();
  await neema.getByRole("radio", { name: "F" }).click();
  await expect(page.getByRole("button", { name: "Needs review 0" })).toBeVisible();

  await expect(save).toBeEnabled();
  await save.click();
  await expect(page.getByText("2 people added.")).toBeVisible();

  await page.goto("/members");
  await page.getByRole("searchbox", { name: "Search members" }).fill(`Atieno ${tag}`);
  await expect(page.getByRole("list", { name: "Members" }).getByRole("link")).toHaveCount(1);

  await page.goto("/members/import");
  await page
    .getByRole("link", { name: /members\.csv/ })
    .first()
    .click();
  await undoFromReview(page);
  await page.goto("/members");
  await page.getByRole("searchbox", { name: "Search members" }).fill(`Atieno ${tag}`);
  await expect(page.getByText("No one matches.")).toBeVisible();
});

test("photo import: pages are read, guesses must be confirmed, then saved", async ({ page }) => {
  await login(page, "secretary@demo.bhma.test");
  await expectOn(page, "/dashboard");
  await page.goto("/members");
  await page.getByRole("button", { name: "Add people" }).click();
  await page.getByRole("menuitem", { name: "Scan paper register" }).click();
  await page.locator("#photo-files").setInputFiles(path.join(REGISTERS, "04.jpg"));
  await expect(page.getByRole("img", { name: "Page 1" })).toBeVisible();
  await page.getByRole("button", { name: "Read the page" }).click();

  await expect(page.getByRole("heading", { name: "Review import" })).toBeVisible();
  await expect(page.getByRole("img", { name: "Page 1 photo" })).toBeVisible();
  const reviewChip = page.getByRole("button", { name: /^Needs review \d+$/ });
  await expect(reviewChip).not.toHaveText("Needs review 0"); // page 4 has no headings: guesses
  const save = page.getByRole("button", { name: /^Import \d+ members?$/ });
  await expect(save).toBeDisabled();

  await reviewChip.click();
  for (let i = 0; i < 30; i++) {
    const text = (await reviewChip.textContent()) ?? "";
    if (text.endsWith(" 0")) break;
    const first = page.locator(":is(li, tbody)[aria-label]:visible").first();
    const phone = first.getByLabel("Phone");
    if ((await phone.getAttribute("aria-invalid")) === "true") {
      await phone.fill("");
      await phone.blur();
      await expect(phone).not.toHaveAttribute("aria-invalid", "true");
    }
    const confirm = first.getByRole("button", { name: /Looks right/ });
    if (await confirm.isVisible()) await confirm.click();
    await expect(reviewChip).not.toHaveText(text);
  }
  await expect(reviewChip).toHaveText("Needs review 0");
  await expect(save).toBeEnabled();
  await save.click();
  await expect(page.getByText(/\d+ people added/)).toBeVisible();
  await undoFromReview(page); // leave the demo data as it was
});
