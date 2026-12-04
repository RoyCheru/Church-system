import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, api, getAccessToken, setAccessToken } from "./client";

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  setAccessToken(null);
});

describe("api()", () => {
  it("refreshes once for many concurrent 401s, then retries each request", async () => {
    setAccessToken("old");
    let refreshCalls = 0;
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/auth/refresh")) {
        refreshCalls += 1;
        expect(init?.credentials).toBe("include");
        expect(new Headers(init?.headers).get("X-Requested-With")).toBe("bhma");
        await new Promise((r) => setTimeout(r, 10));
        return json(200, { access_token: "new" });
      }
      const auth = new Headers(init?.headers).get("Authorization");
      return auth === "Bearer new"
        ? json(200, { ok: true })
        : json(401, { error: { code: "token_expired", message: "expired", details: {} } });
    });
    vi.stubGlobal("fetch", fetchMock);

    const results = await Promise.all([api("/a"), api("/b"), api("/c")]);

    expect(results).toEqual([{ ok: true }, { ok: true }, { ok: true }]);
    expect(refreshCalls).toBe(1);
    expect(getAccessToken()).toBe("new");
  });

  it("clears the token and throws when refresh fails", async () => {
    setAccessToken("old");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        url.endsWith("/auth/refresh")
          ? json(401, { error: { code: "unauthorized", message: "no", details: {} } })
          : json(401, { error: { code: "token_expired", message: "expired", details: {} } }),
      ),
    );
    await expect(api("/a")).rejects.toMatchObject({ status: 401, code: "token_expired" });
    expect(getAccessToken()).toBeNull();
  });

  it("maps the standard error shape, including field errors", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        json(422, {
          error: {
            code: "validation_error",
            message: "Some fields are invalid.",
            details: { fields: { phone: "Bad phone" } },
          },
        }),
      ),
    );
    const err = await api("/x").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).fields).toEqual({ phone: "Bad phone" });
  });

  it("reports network failures clearly", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }),
    );
    await expect(api("/x")).rejects.toMatchObject({ code: "network_error" });
  });
});
