/** Mirrors the server rule (COLLEGE_EMAIL_DOMAINS): exact domain, case-insensitive, no subdomains. */
export const COLLEGE_EMAIL_DOMAINS = ["svkmmumbai.onmicrosoft.com"] as const;
export const EMAIL_HINT = "Use your SVKM college email (@svkmmumbai.onmicrosoft.com)";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function normaliseEmail(raw: string): string {
  return raw.trim().toLowerCase();
}

export function isValidEmail(raw: string): boolean {
  const e = normaliseEmail(raw);
  return e.length <= 254 && EMAIL_RE.test(e);
}

export function isAllowedCollegeEmail(raw: string): boolean {
  const e = normaliseEmail(raw);
  if (!isValidEmail(e)) return false;
  const domain = e.slice(e.lastIndexOf("@") + 1);
  return (COLLEGE_EMAIL_DOMAINS as readonly string[]).includes(domain);
}

/**
 * Only same-app relative paths may be used as a post-login target. A query string is allowed
 * (e.g. /profile?swiggy=connected); anything with a scheme, host, `//` or backslash is not.
 */
export function safeNext(next: string | null | undefined, fallback = "/app"): string {
  return next && /^\/(?!\/)[A-Za-z0-9/_-]{0,200}(\?[A-Za-z0-9=&_.%-]{0,200})?$/.test(next)
    ? next
    : fallback;
}
