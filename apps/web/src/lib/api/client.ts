import { API_BASE_URL } from "../env";
import { ApiError, fromProblem, networkError } from "./errors";
import type { CsrfOut, Problem } from "./generated";

const UNSAFE = new Set(["POST", "PATCH", "PUT", "DELETE"]);

let csrfToken: string | null = null;
let csrfInflight: Promise<string> | null = null;

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

async function ensureCsrf(force = false): Promise<string> {
  if (csrfToken && !force) return csrfToken;
  csrfInflight ??= (async () => {
    try {
      const res = await rawFetch("auth/csrf", { method: "GET" });
      const body = (await res.json()) as CsrfOut;
      csrfToken = body.csrf_token;
      return csrfToken;
    } finally {
      csrfInflight = null;
    }
  })();
  return csrfInflight;
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  query?: Record<string, string | number | boolean | undefined>;
  /** Extra request headers, e.g. Idempotency-Key and If-Match. */
  headers?: Record<string, string>;
  signal?: AbortSignal | undefined;
}

/**
 * API_BASE_URL may be absolute (local dev: http://localhost:8000/api/v1) or relative (a hosted
 * build that proxies /api/v1 through the web host, so cookies stay same-origin). The second
 * argument only matters for the relative case; an absolute base ignores it.
 */
export function buildUrl(path: string, query?: RequestOptions["query"]): string {
  const origin = typeof window === "undefined" ? "http://localhost" : window.location.origin;
  const url = new URL(`${API_BASE_URL.replace(/\/$/, "")}/${path.replace(/^\//, "")}`, origin);
  for (const [k, v] of Object.entries(query ?? {})) {
    if (v !== undefined) url.searchParams.set(k, String(v));
  }
  return url.toString();
}

async function rawFetch(path: string, opts: RequestOptions, csrf?: string): Promise<Response> {
  const headers: Record<string, string> = {
    Accept: "application/json, application/problem+json",
    ...opts.headers,
  };
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  if (csrf) headers["X-CSRFToken"] = csrf;
  let res: Response;
  try {
    res = await fetch(buildUrl(path, opts.query), {
      method: opts.method ?? "GET",
      credentials: "include",
      headers,
      body: opts.body === undefined ? null : JSON.stringify(opts.body),
      signal: opts.signal ?? null,
    });
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw networkError();
  }
  if (!res.ok) {
    let body: Partial<Problem> | null = null;
    try {
      body = (await res.json()) as Partial<Problem>;
    } catch {
      body = null;
    }
    throw fromProblem(body, res.status, res.headers.get("Retry-After"));
  }
  return res;
}

/** Fetch with CSRF handling. Returns the raw Response (for downloads). */
export async function apiRequest(path: string, opts: RequestOptions = {}): Promise<Response> {
  const unsafe = UNSAFE.has(opts.method ?? "GET");
  if (!unsafe) return rawFetch(path, opts);
  try {
    return await rawFetch(path, opts, await ensureCsrf());
  } catch (e) {
    if (e instanceof ApiError && e.slug === "csrf-failed") {
      return rawFetch(path, opts, await ensureCsrf(true));
    }
    throw e;
  }
}

/** JSON helper; resolves `undefined` for 204. */
export async function apiJson<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const res = await apiRequest(path, opts);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}
