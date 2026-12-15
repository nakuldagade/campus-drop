import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import type { DevToolsOut, MeOut, Problem, SectionsOut, SwiggyStatusOut } from "@/lib/api";
import { API_BASE_URL } from "@/lib/env";

export const CSRF = "csrf-test-token";
export const OTP = "123456";
const URN = "urn:campus-drop:problem:";

export function problem(slug: string, status: number, extra: Partial<Problem> = {}) {
  const body: Problem = {
    type: `${URN}${slug}`,
    title: slug.replace(/-/g, " "),
    status,
    correlation_id: "corr-test-0001",
    ...extra,
  };
  return HttpResponse.json(body, {
    status,
    headers: {
      "Content-Type": "application/problem+json",
      ...(extra.retry_after_seconds ? { "Retry-After": String(extra.retry_after_seconds) } : {}),
    },
  });
}

export const sections: SectionsOut = {
  sections: [
    {
      id: "11111111-1111-4111-8111-111111111111",
      code: "DEMO-A",
      name: "Demo Section A",
      is_demo: true,
      campus: { id: "c1", code: "DJSCE", name: "SVKM DJSCE, Mumbai" },
      break_slots: [0, 1, 2, 3, 4].map((weekday) => ({
        weekday: weekday as 0,
        start_time: "12:45",
        end_time: "13:45",
      })),
    },
    {
      id: "22222222-2222-4222-8222-222222222222",
      code: "DEMO-B",
      name: "Demo Section B",
      is_demo: true,
      campus: { id: "c1", code: "DJSCE", name: "SVKM DJSCE, Mumbai" },
      break_slots: [],
    },
  ],
};

export function makeMe(over: Partial<MeOut> = {}): MeOut {
  return {
    id: "00000000-0000-4000-8000-000000000001",
    email: "student@svkmmumbai.onmicrosoft.com",
    display_name: null,
    section: null,
    diet_preferences: [],
    roles: [],
    consents: {
      essential: { granted: true, version: "1", updated_at: "2026-12-15T06:30:00Z" },
      analytics: { granted: false, version: "1", updated_at: "2026-12-15T06:30:00Z" },
    },
    swiggy_connected: false,
    profile_complete: false,
    created_at: "2026-12-15T06:30:00Z",
    ...over,
  };
}

/** Mutable in-memory backend. Reset before each test. */
export const db = {
  me: null as MeOut | null,
  swiggy: {
    connected: false,
    connected_at: null,
    expires_at: null,
    scope: null,
  } as SwiggyStatusOut,
  upstreamRevoked: true,
  patches: [] as unknown[],
  calls: [] as string[],
  devTools: null as DevToolsOut | null,
};

export function resetDb() {
  db.me = null;
  db.swiggy = { connected: false, connected_at: null, expires_at: null, scope: null };
  db.upstreamRevoked = true;
  db.patches = [];
  db.calls = [];
  db.devTools = null;
}

const A = (path: string) => `${API_BASE_URL}/${path}`;
const csrfOk = (req: Request) => req.headers.get("X-CSRFToken") === CSRF;
const needAuth = () => (db.me ? null : problem("unauthenticated", 401));

export const handlers = [
  http.get(A("auth/csrf"), () => HttpResponse.json({ csrf_token: CSRF })),

  http.post(A("auth/email/start"), async ({ request }) => {
    if (!csrfOk(request)) return problem("csrf-failed", 403);
    const { email } = (await request.json()) as { email: string };
    db.calls.push(`start:${email}`);
    if (!email.endsWith("@svkmmumbai.onmicrosoft.com")) {
      return problem("email-domain-not-allowed", 422, {
        detail: "Use your SVKM college email (@svkmmumbai.onmicrosoft.com)",
      });
    }
    return HttpResponse.json(
      { status: "sent", expires_in_seconds: 600, resend_after_seconds: 60 },
      { status: 202 },
    );
  }),

  http.post(A("auth/email/verify"), async ({ request }) => {
    if (!csrfOk(request)) return problem("csrf-failed", 403);
    const { email, code } = (await request.json()) as { email: string; code: string };
    if (code !== OTP) return problem("otp-invalid", 400);
    db.me = makeMe({ email });
    return HttpResponse.json({ me: db.me, csrf_token: CSRF });
  }),

  http.post(A("auth/logout"), ({ request }) => {
    if (!csrfOk(request)) return problem("csrf-failed", 403);
    db.me = null;
    return new HttpResponse(null, { status: 204 });
  }),

  http.get(A("me"), () => needAuth() ?? HttpResponse.json(db.me)),

  http.patch(A("me"), async ({ request }) => {
    if (!csrfOk(request)) return problem("csrf-failed", 403);
    const denied = needAuth();
    if (denied) return denied;
    const body = (await request.json()) as Record<string, unknown>;
    db.patches.push(body);
    const me = db.me!;
    if ("display_name" in body) me.display_name = body.display_name as string;
    if ("section_id" in body) {
      me.section = body.section_id
        ? {
            id: body.section_id as string,
            code: "DEMO-A",
            name: "Demo Section A",
            campus_code: "DJSCE",
            is_demo: true,
          }
        : null;
    }
    if ("diet_preferences" in body) me.diet_preferences = body.diet_preferences as never;
    const consents = body.consents as { analytics: boolean } | undefined;
    if (consents) me.consents.analytics.granted = consents.analytics;
    me.profile_complete = Boolean(me.display_name && me.section);
    return HttpResponse.json(me);
  }),

  http.get(
    A("me/export"),
    () =>
      needAuth() ??
      new HttpResponse(JSON.stringify({ export_version: "1" }), {
        headers: {
          "Content-Type": "application/json",
          "Content-Disposition": 'attachment; filename="campus-drop-export-20261215.json"',
        },
      }),
  ),

  http.delete(A("me"), ({ request }) => {
    if (!csrfOk(request)) return problem("csrf-failed", 403);
    db.calls.push("delete-me");
    db.me = null;
    return new HttpResponse(null, { status: 204 });
  }),

  http.get(A("campus/sections"), () => needAuth() ?? HttpResponse.json(sections)),

  http.get(A("swiggy/connect"), ({ request }) => {
    const denied = needAuth();
    if (denied) return denied;
    db.calls.push(`connect:${new URL(request.url).searchParams.get("return_to")}`);
    return HttpResponse.json({
      authorize_url: "https://auth.example.test/authorize?state=abc",
      expires_at: "2026-12-15T06:40:00Z",
    });
  }),

  http.get(A("swiggy/status"), () => needAuth() ?? HttpResponse.json(db.swiggy)),

  http.post(A("swiggy/disconnect"), ({ request }) => {
    if (!csrfOk(request)) return problem("csrf-failed", 403);
    db.swiggy = { connected: false, connected_at: null, expires_at: null, scope: null };
    return HttpResponse.json({ connected: false, upstream_revoked: db.upstreamRevoked });
  }),

  http.get(A("dev/swiggy/tools"), () => {
    const denied = needAuth();
    if (denied) return denied;
    if (!db.swiggy.connected) return problem("swiggy-not-connected", 409);
    return HttpResponse.json(db.devTools);
  }),
];

export const server = setupServer(...handlers);
