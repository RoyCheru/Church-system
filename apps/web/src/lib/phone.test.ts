import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { formatPhone, normalisePhone } from "./phone";

const cases = JSON.parse(
  readFileSync(resolve(__dirname, "../../../api/tests/fixtures/phone_cases.json"), "utf8"),
) as { valid: [string, string][]; invalid: string[] };

describe("normalisePhone (shared cases with the API)", () => {
  it.each(cases.valid)("%s → %s", (raw, expected) => {
    expect(normalisePhone(raw)).toBe(expected);
  });

  it.each(cases.invalid)("%s is invalid", (raw) => {
    expect(normalisePhone(raw)).toBeNull();
  });
});

describe("formatPhone", () => {
  it("formats E.164 for display", () => {
    expect(formatPhone("+254712345678")).toBe("0712 345 678");
    expect(formatPhone(null)).toBe("");
  });
});
