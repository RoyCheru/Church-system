import { describe, expect, it } from "vitest";

import { emptyValues, toPayload } from "./member-form";

describe("member form payload", () => {
  it("sends consent only when creating", () => {
    const v = { ...emptyValues(true), full_name: " Faith Akinyi ", gender: "female" as const };
    const create = toPayload({ ...v, consent: "verbal" }, "create");
    expect(create).toMatchObject({
      full_name: "Faith Akinyi",
      status: "member",
      consent_status: "given",
      consent_method: "verbal",
    });
    expect(create).not.toHaveProperty("sms_opt_out");
    const edit = toPayload(v, "edit");
    expect(edit).not.toHaveProperty("consent_status");
    expect(edit).toHaveProperty("sms_opt_out", false);
  });

  it("prefers the full date of birth over the year", () => {
    const v = { ...emptyValues(true), birth_year: "1990", date_of_birth: "1988-05-02" };
    expect(toPayload(v, "create")).toMatchObject({ date_of_birth: "1988-05-02", birth_year: null });
    expect(toPayload({ ...v, date_of_birth: "" }, "create")).toMatchObject({ birth_year: 1990 });
  });

  it("drops the guardian for adults and defaults visitors when not allowed to confirm", () => {
    const guardian = { id: "g", full_name: "Parent", category: "woman" as const };
    const v = { ...emptyValues(false), guardian };
    expect(v.status).toBe("visitor");
    expect(toPayload(v, "create").guardian_member_id).toBeNull();
    expect(toPayload({ ...v, age_group: "child" }, "create").guardian_member_id).toBe("g");
  });
});
