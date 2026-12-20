import { afterEach, describe, expect, it, vi } from "vitest";

afterEach(() => {
  vi.resetModules();
  vi.doUnmock("../env");
});

async function loadBuildUrl(base: string) {
  vi.resetModules();
  vi.doMock("../env", () => ({ API_BASE_URL: base }));
  return (await import("./client")).buildUrl;
}

describe("buildUrl", () => {
  it("keeps an absolute API base as it is", async () => {
    const buildUrl = await loadBuildUrl("http://localhost:8000/api/v1");
    expect(buildUrl("/rooms/ABC/state", { since: 3 })).toBe(
      "http://localhost:8000/api/v1/rooms/ABC/state?since=3",
    );
  });

  it("resolves a relative API base against the page origin", async () => {
    const buildUrl = await loadBuildUrl("/api/v1");
    expect(buildUrl("auth/csrf")).toBe(`${window.location.origin}/api/v1/auth/csrf`);
  });

  it("tolerates a trailing slash on the base and a leading slash on the path", async () => {
    const buildUrl = await loadBuildUrl("/api/v1/");
    expect(buildUrl("/me")).toBe(`${window.location.origin}/api/v1/me`);
  });

  it("skips undefined query values", async () => {
    const buildUrl = await loadBuildUrl("/api/v1");
    expect(buildUrl("x", { a: 1, b: undefined })).toBe(`${window.location.origin}/api/v1/x?a=1`);
  });
});
