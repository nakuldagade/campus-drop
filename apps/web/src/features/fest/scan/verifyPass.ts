/** Offline check of a fest pass with the public keys only (ADR 0020). No secret is ever needed. */
import type { VerifyKeyOut } from "@/lib/api";

export interface PassPayload {
  v: number;
  k: string;
  e: string;
  p: string;
  c: string;
  n: string;
  vf: number;
  vu: number;
}

export type LocalReason =
  "bad_signature" | "unknown_key" | "wrong_event" | "expired" | "not_yet_valid" | "unsupported";

export type LocalResult = { ok: true; payload: PassPayload } | { ok: false; reason: LocalReason };

function fromB64url(text: string): Uint8Array<ArrayBuffer> {
  const binary = atob(text.replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(binary, (c) => c.charCodeAt(0));
}

export async function verifyPass(
  token: string,
  keys: VerifyKeyOut[],
  slug: string,
  nowSeconds: number,
): Promise<LocalResult> {
  const parts = token.trim().split(".");
  const [prefix, body, sig] = parts;
  if (parts.length !== 3 || prefix !== "CDP1" || !body || !sig)
    return { ok: false, reason: "bad_signature" };
  let payload: PassPayload;
  let signature: Uint8Array<ArrayBuffer>;
  try {
    payload = JSON.parse(new TextDecoder().decode(fromB64url(body))) as PassPayload;
    signature = fromB64url(sig);
    if (typeof payload.k !== "string" || typeof payload.p !== "string") throw new TypeError();
  } catch {
    return { ok: false, reason: "bad_signature" };
  }
  const key = keys.find((k) => k.kid === payload.k);
  if (!key) return { ok: false, reason: "unknown_key" };
  try {
    const publicKey = await crypto.subtle.importKey(
      "raw",
      fromB64url(key.public_key_b64url),
      { name: "Ed25519" },
      false,
      ["verify"],
    );
    const signed = new TextEncoder().encode(`${prefix}.${body}`);
    if (!(await crypto.subtle.verify({ name: "Ed25519" }, publicKey, signature, signed)))
      return { ok: false, reason: "bad_signature" };
  } catch {
    return { ok: false, reason: "unsupported" };
  }
  if (payload.e !== slug) return { ok: false, reason: "wrong_event" };
  if (nowSeconds < payload.vf) return { ok: false, reason: "not_yet_valid" };
  if (nowSeconds > payload.vu) return { ok: false, reason: "expired" };
  return { ok: true, payload };
}
