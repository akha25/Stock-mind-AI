import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "@/lib/api";

afterEach(() => vi.restoreAllMocks());

describe("api client", () => {
  it("sends credentials and JSON, returns body", async () => {
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ ok: 1 }), { status: 200 }));
    expect(await api("/x", { method: "POST", json: { a: 1 } })).toEqual({ ok: 1 });
    const [url, init] = f.mock.calls[0];
    expect(url).toBe("/api/x");
    expect((init as RequestInit).credentials).toBe("include");
    expect((init as RequestInit).body).toBe('{"a":1}');
  });
  it("turns FastAPI validation errors into readable messages", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ detail: [{ loc: ["body", "quantity"], msg: "must be > 0" }] }), { status: 422 }));
    await expect(api("/y")).rejects.toThrow("quantity: must be > 0");
  });
  it("refreshes the session once on 401 then retries", async () => {
    const f = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response("{}", { status: 401 }))
      .mockResolvedValueOnce(new Response("{}", { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ v: 2 }), { status: 200 }));
    expect(await api("/z")).toEqual({ v: 2 });
    expect(f.mock.calls[1][0]).toBe("/api/auth/refresh");
  });
  it("exposes status on ApiError", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ detail: "nope" }), { status: 404 }));
    const e = await api("/q").catch((x) => x);
    expect(e).toBeInstanceOf(ApiError);
    expect(e.status).toBe(404);
  });
});
