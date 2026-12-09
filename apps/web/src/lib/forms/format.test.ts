import { describe, expect, it } from "vitest";

import {
  answerText,
  changeText,
  checkAnswer,
  fieldSummary,
  formMeta,
  linksFor,
  move,
} from "@/lib/forms/format";
import type { FormSummary, PublicField } from "@/lib/forms/types";

const form = (over: Partial<FormSummary>): FormSummary => ({
  id: "f",
  title: "T",
  description: null,
  kind: "general",
  slug: "t",
  public_url: "http://x/f/t",
  closes_on: null,
  closed_at: null,
  open: true,
  responses: 126,
  pending: 0,
  created_at: "2026-12-01T00:00:00Z",
  ...over,
});

const field = (over: Partial<PublicField>): PublicField => ({
  id: "q",
  label: "Q",
  type: "short_text",
  options: [],
  required: false,
  system: false,
  ...over,
});

describe("forms wording", () => {
  it("summarises questions as the mockup does", () => {
    expect(fieldSummary({ type: "phone", options: [], maps_to: "phone" })).toBe(
      "Phone · used to match the member",
    );
    expect(fieldSummary({ type: "choice", options: ["Worship", "Youth"], maps_to: null })).toBe(
      "Choice · Worship, Youth",
    );
    expect(fieldSummary({ type: "number", options: [], maps_to: "birth_year" })).toBe(
      "Number · updates year of birth",
    );
    expect(fieldSummary({ type: "short_text", options: [], maps_to: null })).toBe("Short text");
  });

  it("describes a form's state", () => {
    expect(formMeta(form({ closes_on: "2026-12-31" }))).toBe("126 responses · closes 31 Dec");
    expect(formMeta(form({ open: false, closes_on: "2026-11-30", responses: 1 }))).toBe(
      "1 response · closed 30 Nov",
    );
    expect(formMeta(form({}))).toBe("126 responses");
  });

  it("shows answers and changes plainly", () => {
    expect(answerText("rating", "4")).toBe("★★★★☆");
    expect(answerText("phone", "+254712345678")).toContain("712");
    expect(changeText({ key: "location", label: "Location", old: "Kitusuru", new: "Ruaka" })).toBe(
      "Kitusuru → Ruaka",
    );
    expect(changeText({ key: "birth_year", label: "Year", old: null, new: 1985 })).toBe(
      "nothing → 1985",
    );
    expect(changeText({ key: "department", label: "D", old: null, new: "Youth" })).toBe(
      "Would like to join Youth",
    );
  });

  it("checks answers before sending", () => {
    expect(checkAnswer(field({ required: true }), " ")).toBe("Please answer this question.");
    expect(checkAnswer(field({}), "")).toBeNull();
    expect(checkAnswer(field({ type: "phone" }), "12345")).toMatch(/Kenyan/);
    expect(checkAnswer(field({ type: "phone" }), "0712 345 678")).toBeNull();
    expect(checkAnswer(field({ type: "number" }), "19x5")).toMatch(/whole number/);
    expect(checkAnswer(field({ type: "rating" }), "6")).toMatch(/1 to 5/);
  });

  it("limits links and keeps consent last", () => {
    expect(linksFor("general").map((l) => l.key)).toEqual(["full_name", "phone"]);
    expect(linksFor("contact_update")).toHaveLength(7);
    const list = [{ n: 1 }, { n: 2 }, { n: 3, system: true }];
    expect(move(list, 1, -1).map((x) => x.n)).toEqual([2, 1, 3]);
    expect(move(list, 1, 1)).toBe(list); // can't pass the consent question
    expect(move(list, 0, -1)).toBe(list);
  });
});
