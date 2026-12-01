import { afterEach, expect, it, vi } from "vitest";
import { api } from "./api";

afterEach(() => vi.unstubAllGlobals());

it("renews one browser session for concurrent expired requests", async () => {
  let refreshed = false;
  let refreshes = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      if (url.endsWith("/auth/browser/refresh")) {
        refreshes++;
        await new Promise((resolve) => setTimeout(resolve, 10));
        refreshed = true;
        return Response.json({ renewed: true });
      }
      return refreshed
        ? Response.json({ available: true })
        : Response.json({}, { status: 401 });
    }),
  );
  const responses = await Promise.all([
    api("/product/session"),
    api("/patients"),
  ]);
  expect(refreshes).toBe(1);
  expect(responses).toEqual([{ available: true }, { available: true }]);
});

it("does not repeatedly refresh an invalid browser session", async () => {
  const fetcher = vi.fn(async () => Response.json({}, { status: 401 }));
  vi.stubGlobal("fetch", fetcher);
  await expect(api("/product/session")).rejects.toThrow("session has ended");
  expect(fetcher).toHaveBeenCalledTimes(2);
});
