import { afterEach, describe, expect, it, vi } from "vitest";

import { queryString } from "./api";
import { focusOnMount } from "./focus";
import { ApiError, post, put, remove, request } from "./http";
import { messageOf, pageSlots, remember, remembered } from "./lib";

afterEach(() => vi.unstubAllGlobals());

function answer(body: unknown, status = 200) {
  const fetch = vi.fn(async (_path: string, _init?: RequestInit) => new Response(typeof body === "string" ? body : JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

describe("requests", () => {
  it("send JSON only when there is a body", async () => {
    const fetch = answer({ ok: true });
    expect(await request("/a")).toEqual({ ok: true });
    await post("/b");
    await put("/c", { x: 1 });
    await remove("/d");
    expect(fetch.mock.calls.map(([path, init]) => [path, init?.method, init?.body, init?.headers])).toEqual([
      ["/a", undefined, undefined, undefined],
      ["/b", "POST", "{}", { "Content-Type": "application/json" }],
      ["/c", "PUT", '{"x":1}', { "Content-Type": "application/json" }],
      ["/d", "DELETE", undefined, undefined],
    ]);
  });

  it("fail with the server's reason, or a plain one", async () => {
    answer({ error: "There is no such entry." }, 404);
    await expect(request("/a")).rejects.toMatchObject({ message: "There is no such entry.", status: 404 });
    answer("<html>", 502);
    await expect(request("/a")).rejects.toBeInstanceOf(ApiError);
    await expect(request("/a")).rejects.toThrow("Please try again");
  });

  it("leave empty filters out of the address", () => {
    expect(queryString({ q: "a b", kind: "", offset: 0 })).toBe("q=a+b&offset=0");
  });
});

describe("small helpers", () => {
  it("give a failure's message or the fallback", () => {
    expect([messageOf(new Error("why"), "x"), messageOf("why", "x"), messageOf(new Error(""), "x")]).toEqual(["why", "x", "x"]);
  });

  it("remember an allowed choice", () => {
    const kept = new Map<string, string>();
    vi.stubGlobal("localStorage", { getItem: (key: string) => kept.get(key) ?? null, setItem: (key: string, value: string) => kept.set(key, value) });
    expect(remembered("sort", ["a", "b"], "a")).toBe("a");
    remember("sort", "b");
    expect(remembered("sort", ["a", "b"], "a")).toBe("b");
    remember("sort", "old");
    expect(remembered("sort", ["a", "b"], "a")).toBe("a");
  });

  it("work without browser storage", () => {
    const refuse = () => {
      throw new Error("refused");
    };
    vi.stubGlobal("localStorage", { getItem: refuse, setItem: refuse });
    expect(() => remember("sort", "b")).not.toThrow();
    expect(remembered("sort", ["a", "b"], "a")).toBe("a");
  });

  it("keep seven page slots", () => {
    expect(pageSlots(0, 3)).toEqual([0, 1, 2]);
    expect(pageSlots(1, 20)).toEqual([0, 1, 2, 3, 4, null, 19]);
    expect(pageSlots(9, 20)).toEqual([0, null, 8, 9, 10, null, 19]);
    expect(pageSlots(18, 20)).toEqual([0, null, 15, 16, 17, 18, 19]);
  });

  it("focus an element once it is there", () => {
    const focus = vi.fn();
    focusOnMount({ focus } as unknown as HTMLElement);
    focusOnMount(null);
    expect(focus).toHaveBeenCalledOnce();
  });
});
