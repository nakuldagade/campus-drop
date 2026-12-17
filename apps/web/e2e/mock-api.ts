import type { Page, Route } from "@playwright/test";
import type { DropWorld } from "./drop-world";

/**
 * A mocked /api/v1 that follows docs/api-contract-m0.md, for running the journeys without the
 * backend. Set E2E_REAL_API=1 to skip mocking and run against the real stack (the OTP must then be
 * supplied in E2E_OTP, e.g. from the dev mail backend).
 */
export const OTP = process.env.E2E_OTP ?? "123456";
export const GOOD_EMAIL = "student@svkmmumbai.onmicrosoft.com";
const CSRF = "e2e-csrf";
const URN = "urn:campus-drop:problem:";
const API = process.env.E2E_API_PATTERN ?? "**/api/v1/**";

const SECTIONS = {
  sections: [
    {
      id: "11111111-1111-4111-8111-111111111111",
      code: "DEMO-A",
      name: "Demo Section A",
      is_demo: true,
      campus: { id: "c1", code: "DJSCE", name: "SVKM DJSCE, Mumbai" },
      break_slots: [0, 1, 2, 3, 4, 5, 6].map((weekday) => ({
        weekday,
        start_time: "12:45",
        end_time: "13:45",
      })),
    },
  ],
};

export class MockApi {
  signedIn = false;
  swiggyConnected = false;
  wrongCodeAttempts = 0;
  me = {
    id: "00000000-0000-4000-8000-000000000001",
    email: GOOD_EMAIL,
    display_name: null as string | null,
    section: null as unknown,
    diet_preferences: [] as string[],
    roles: [] as string[],
    consents: {
      essential: { granted: true, version: "1", updated_at: "2026-12-15T06:30:00Z" },
      analytics: { granted: false, version: "1", updated_at: "2026-12-15T06:30:00Z" },
    },
    swiggy_connected: false,
    profile_complete: false,
    created_at: "2026-12-15T06:30:00Z",
  };
  patches: unknown[] = [];

  /** Shared M1 state; omit for the M0 journeys. */
  constructor(private readonly world?: Pick<DropWorld, "handle">) {}

  /** Start already signed in, as a user of the shared world. */
  as(user: { id: string; name: string }, over: { swiggy?: boolean; roles?: string[] } = {}) {
    this.signedIn = true;
    this.swiggyConnected = over.swiggy ?? false;
    Object.assign(this.me, {
      id: user.id,
      display_name: user.name,
      section: { ...SECTIONS.sections[0], campus_code: "DJSCE" },
      roles: over.roles ?? [],
      swiggy_connected: this.swiggyConnected,
      profile_complete: true,
    });
    return this;
  }

  private cors(route: Route) {
    const origin = route.request().headers()["origin"] ?? "*";
    return {
      "Access-Control-Allow-Origin": origin,
      "Access-Control-Allow-Credentials": "true",
      "Access-Control-Allow-Headers": "content-type,x-csrftoken,accept,idempotency-key,if-match",
      "Access-Control-Allow-Methods": "GET,POST,PUT,PATCH,DELETE,OPTIONS",
      "Cache-Control": "no-store",
    };
  }

  private json(route: Route, status: number, body: unknown, extra: Record<string, string> = {}) {
    return route.fulfill({
      status,
      contentType: "application/json",
      headers: { ...this.cors(route), ...extra },
      body: JSON.stringify(body),
    });
  }

  private problem(
    route: Route,
    slug: string,
    status: number,
    detail?: string,
    extra: Record<string, unknown> = {},
  ) {
    return route.fulfill({
      status,
      contentType: "application/problem+json",
      headers: this.cors(route),
      body: JSON.stringify({
        type: `${URN}${slug}`,
        title: slug.replace(/-/g, " "),
        status,
        detail,
        correlation_id: "e2e-corr-0001",
        ...extra,
      }),
    });
  }

  private async handle(route: Route) {
    const req = route.request();
    const url = new URL(req.url());
    const path = url.pathname.replace(/^.*\/api\/v1\//, "");
    const method = req.method();
    if (method === "OPTIONS") {
      return route.fulfill({ status: 204, headers: this.cors(route) });
    }
    const unsafe = method !== "GET";
    if (unsafe && req.headers()["x-csrftoken"] !== CSRF)
      return this.problem(route, "csrf-failed", 403);
    const body =
      unsafe && req.postData() ? (JSON.parse(req.postData()!) as Record<string, unknown>) : {};

    switch (`${method} ${path}`) {
      case "GET auth/csrf":
        return this.json(route, 200, { csrf_token: CSRF });
      case "POST auth/email/start": {
        const email = String(body.email ?? "")
          .trim()
          .toLowerCase();
        if (!email.endsWith("@svkmmumbai.onmicrosoft.com")) {
          return this.problem(
            route,
            "email-domain-not-allowed",
            422,
            "Use your SVKM college email (@svkmmumbai.onmicrosoft.com)",
          );
        }
        return this.json(route, 202, {
          status: "sent",
          expires_in_seconds: 600,
          resend_after_seconds: 60,
        });
      }
      case "POST auth/email/verify":
        if (body.code !== OTP) {
          this.wrongCodeAttempts += 1;
          return this.problem(route, "otp-invalid", 400);
        }
        this.signedIn = true;
        return this.json(route, 200, { me: this.me, csrf_token: CSRF });
      case "POST auth/logout":
        this.signedIn = false;
        return route.fulfill({ status: 204, headers: this.cors(route) });
      case "GET me":
        return this.signedIn
          ? this.json(route, 200, this.me)
          : this.problem(route, "unauthenticated", 401);
      case "PATCH me": {
        this.patches.push(body);
        if (typeof body.display_name === "string") this.me.display_name = body.display_name;
        if (body.section_id) this.me.section = { ...SECTIONS.sections[0], campus_code: "DJSCE" };
        if (Array.isArray(body.diet_preferences))
          this.me.diet_preferences = body.diet_preferences as string[];
        this.me.profile_complete = Boolean(this.me.display_name && this.me.section);
        return this.json(route, 200, this.me);
      }
      case "GET campus/sections":
        return this.json(route, 200, SECTIONS);
      case "GET swiggy/status":
        return this.json(route, 200, {
          connected: this.swiggyConnected,
          connected_at: this.swiggyConnected ? "2026-12-15T06:30:00Z" : null,
          expires_at: this.swiggyConnected ? "2026-12-20T06:30:00Z" : null,
          scope: this.swiggyConnected ? "mcp:tools" : null,
        });
      case "GET swiggy/connect":
        return this.json(route, 200, {
          authorize_url: "https://swiggy-authorize.invalid/authorize?state=e2e",
          expires_at: "2026-12-15T06:40:00Z",
        });
      case "POST swiggy/disconnect":
        this.swiggyConnected = false;
        return this.json(route, 200, { connected: false, upstream_revoked: true });
      case "GET dev/swiggy/tools":
        return this.swiggyConnected
          ? this.json(route, 200, {
              mode: "fake",
              generated_at: "2026-12-15T06:30:00Z",
              servers: (["food", "im", "dineout", "scenes"] as const).map((server) => ({
                server,
                status: "ok",
                cached: false,
                fetched_at: "2026-12-15T06:30:00Z",
                tool_count: 1,
                tools: [
                  {
                    name: `${server}_example_tool`,
                    title: null,
                    description: "Example tool from the mocked API",
                    input_schema: { type: "object" },
                    output_schema: null,
                    annotations: null,
                  },
                ],
                error: null,
              })),
            })
          : this.problem(route, "swiggy-not-connected", 409);
      default: {
        const user = { id: this.me.id, name: this.me.display_name ?? "Student" };
        const reply = this.signedIn
          ? this.world?.handle(user, method, path, url.searchParams, body, req.headers())
          : undefined;
        if (!reply) return this.problem(route, "not-found", 404);
        if (reply.status === 204) return route.fulfill({ status: 204, headers: this.cors(route) });
        if (reply.problem) {
          const { slug, extra } = reply.problem;
          return this.problem(route, slug, reply.status, undefined, extra);
        }
        return this.json(route, reply.status, reply.body);
      }
    }
  }

  async install(page: Page) {
    if (process.env.E2E_REAL_API === "1") return;
    await page.route(API, (route) => this.handle(route));
    // Stand-in for Swiggy's authorize page: bounce back to the app as the backend callback would.
    await page.route("https://swiggy-authorize.invalid/**", async (route) => {
      this.swiggyConnected = true;
      this.me.swiggy_connected = true;
      const origin = new URL(page.url()).origin;
      await route.fulfill({
        status: 302,
        headers: { Location: `${origin}/profile?swiggy=connected` },
      });
    });
  }
}
