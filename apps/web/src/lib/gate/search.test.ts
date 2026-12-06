import { describe, expect, it } from "vitest";

import { nameKey, type GatePerson, type LocalCheckin } from "@/lib/gate/db";
import { countCheckins, isPhoneQuery, ordinal, personLine, searchPeople } from "@/lib/gate/search";

function p(id: string, full_name: string, extra: Partial<GatePerson> = {}): GatePerson {
  return {
    id,
    full_name,
    category: "woman",
    location: null,
    phone_last3: null,
    status: "member",
    visit_count: 0,
    ...extra,
  };
}

const people = [
  p("1", "Grace Wanjiru", { phone_last3: "004", location: "Banana" }),
  p("2", "Grace Akinyi"),
  p("3", "Peter Kamau", { category: "man", phone_last3: "101" }),
  p("4", "José Otieno", { category: "man" }),
  p("5", "Mary Wangari", { status: "visitor", visit_count: 1 }),
];

describe("gate search", () => {
  it("finds by the start of any word, best match first", () => {
    expect(searchPeople(people, "gra wan").map((x) => x.id)).toEqual(["1"]);
    expect(searchPeople(people, "grace").map((x) => x.id)).toEqual(["2", "1"]);
    expect(searchPeople(people, "wan").map((x) => x.id)).toEqual(["1", "5"]); // tie: A-Z
  });

  it("ignores accents and case", () => {
    expect(searchPeople(people, "jose").map((x) => x.id)).toEqual(["4"]);
    expect(searchPeople(people, "PETER").map((x) => x.id)).toEqual(["3"]);
  });

  it("phone digits match the last three digits only (ADR-012)", () => {
    expect(isPhoneQuery("0711 000 004")).toBe(true);
    expect(isPhoneQuery("gr4")).toBe(false);
    expect(searchPeople(people, "0711 000 004").map((x) => x.id)).toEqual(["1"]);
    expect(searchPeople(people, "101").map((x) => x.id)).toEqual(["3"]);
  });

  it("empty query: nothing", () => {
    expect(searchPeople(people, "  ")).toEqual([]);
  });

  it("is fast enough on a big congregation (PRD: < 100 ms)", () => {
    // As stored by refreshPeople: name_key precomputed once per download.
    const many = Array.from({ length: 3000 }, (_, i) => {
      const name = `Person Number ${i} Kamau`;
      return p(`x${i}`, name, { name_key: nameKey(name) });
    });
    searchPeople(many, "warm up");
    const runs = Array.from({ length: 5 }, () => {
      const t = performance.now();
      searchPeople(many, "person 29");
      return performance.now() - t;
    });
    // Best of five: other test files run in parallel and steal the CPU now and then.
    expect(Math.min(...runs)).toBeLessThan(100);
  });
});

describe("gate counters and labels", () => {
  it("counts men, women and children", () => {
    const map = new Map(
      [p("a", "A", { category: "man" }), p("b", "B"), p("c", "C", { category: "child" })].map(
        (x) => [x.id, x],
      ),
    );
    const ci = (member_id: string) => ({ member_id }) as LocalCheckin;
    expect(countCheckins([ci("a"), ci("b"), ci("c"), ci("b2")], map)).toEqual({
      total: 4,
      men: 1,
      women: 1,
      children: 1,
    });
  });

  it("labels visitors by visit number", () => {
    expect(personLine(people[4])).toBe("Visitor · 2nd visit");
    expect(personLine(people[0])).toBe("Woman · Banana · …004");
    expect([1, 2, 3, 4, 11, 12, 13, 21, 22].map(ordinal)).toEqual([
      "1st",
      "2nd",
      "3rd",
      "4th",
      "11th",
      "12th",
      "13th",
      "21st",
      "22nd",
    ]);
  });
});
