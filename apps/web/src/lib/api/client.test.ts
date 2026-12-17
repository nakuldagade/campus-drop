import { http, HttpResponse } from "msw";
import { API_BASE_URL } from "../env";
import { CSRF, db, problem, server } from "@/test/msw";
import { api } from "./endpoints";
import { isApiError } from "./errors";

describe("api client", () => {
  it("fetches a CSRF token before the first unsafe request and sends it", async () => {
    await api.emailStart("a@svkmmumbai.onmicrosoft.com");
    expect(db.calls).toEqual(["start:a@svkmmumbai.onmicrosoft.com"]);
  });

  it("sends credentials: include on every request", async () => {
    const spy = vi.spyOn(globalThis, "fetch");
    await api.swiggyStatus().catch(() => undefined);
    expect(spy.mock.calls[0]?.[1]?.credentials).toBe("include");
    spy.mockRestore();
  });

  it("refreshes the token and retries once after csrf-failed", async () => {
    let attempts = 0;
    let csrfFetches = 0;
    server.use(
      http.get(`${API_BASE_URL}/auth/csrf`, () => {
        csrfFetches += 1;
        return HttpResponse.json({ csrf_token: csrfFetches === 1 ? "stale" : CSRF });
      }),
      http.post(`${API_BASE_URL}/auth/logout`, ({ request }) => {
        attempts += 1;
        return request.headers.get("X-CSRFToken") === CSRF
          ? new HttpResponse(null, { status: 204 })
          : problem("csrf-failed", 403);
      }),
    );
    await api.logout();
    expect(attempts).toBe(2);
    expect(csrfFetches).toBe(2);
  });

  it("parses problem+json, including Retry-After", async () => {
    server.use(
      http.post(`${API_BASE_URL}/auth/email/start`, () =>
        problem("otp-cooldown", 429, { retry_after_seconds: 42 }),
      ),
    );
    const err = await api.emailStart("a@svkmmumbai.onmicrosoft.com").catch((e: unknown) => e);
    expect(isApiError(err)).toBe(true);
    if (isApiError(err)) {
      expect(err.slug).toBe("otp-cooldown");
      expect(err.status).toBe(429);
      expect(err.retryAfterSeconds).toBe(42);
      expect(err.correlationId).toBe("corr-test-0001");
    }
  });

  it("maps a dropped connection to a network error", async () => {
    server.use(http.get(`${API_BASE_URL}/me`, () => HttpResponse.error()));
    const err = await api.me().catch((e: unknown) => e);
    expect(isApiError(err) && err.slug).toBe("network");
  });
});
