import { describe, expect, it } from "vitest";

import { cn } from "./utils";

describe("cn", () => {
  it("joins classes and drops falsy values", () => {
    expect(cn("px-2", false, undefined, "py-1")).toBe("px-2 py-1");
  });

  it("lets later Tailwind classes override earlier ones", () => {
    expect(cn("px-2", "px-4")).toBe("px-4");
  });
});
