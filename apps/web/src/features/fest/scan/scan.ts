/** One scan, start to verdict: the server when reachable, the signature alone when not. */
import { festApi, isApiError } from "@/lib/api";
import type { VerifyKeyOut, VerifyOut } from "@/lib/api";
import { formatDateTimeIST } from "@/lib/format";
import { scanStore } from "./scanStore";
import { verifyPass } from "./verifyPass";

export interface Verdict {
  tone: "ok" | "warn" | "bad";
  title: string;
  detail: string;
}

const REASONS: Record<string, string> = {
  bad_signature: "Not a genuine pass.",
  unknown_key: "Signed with a key this scanner doesn't know.",
  expired: "This pass has expired.",
  not_yet_valid: "This pass is not valid yet.",
  wrong_event: "This pass is for another event.",
  revoked: "This pass was revoked.",
  not_found: "No pass matches that code.",
  unsupported: "This browser can't check passes offline. Reconnect to check.",
};

const rejected = (reason: string): Verdict => ({
  tone: "bad",
  title: "Do not admit",
  detail: REASONS[reason] ?? "This pass could not be checked.",
});

export function serverVerdict(out: VerifyOut): Verdict {
  if (!out.valid) return rejected(out.reason);
  const name = out.holder_first_name ?? "Student";
  if (out.reason === "already_checked_in")
    return {
      tone: "warn",
      title: `Already checked in: ${name}`,
      detail: out.checked_in_at
        ? `First check-in ${formatDateTimeIST(out.checked_in_at)}.`
        : "Checked in before.",
    };
  return { tone: "ok", title: `Valid: ${name}`, detail: "Checked in." };
}

const nowSeconds = () => Math.floor(Date.now() / 1000);

async function offlineVerdict(token: string, keys: VerifyKeyOut[], slug: string): Promise<Verdict> {
  const local = await verifyPass(token, keys, slug, nowSeconds());
  if (!local.ok) return rejected(local.reason);
  const store = scanStore(slug);
  const { p, n } = local.payload;
  if (store.hasSeen(p))
    return {
      tone: "warn",
      title: "Already scanned on this device",
      detail: `${n}. Check with them before admitting again.`,
    };
  store.markSeen(p);
  store.enqueue({ token, scanned_at: new Date().toISOString() });
  return { tone: "ok", title: `Valid: ${n}`, detail: "Checked offline. It syncs when online." };
}

export async function scan(input: string, keys: VerifyKeyOut[], slug: string): Promise<Verdict> {
  const text = input.trim();
  const isToken = text.startsWith("CDP1.");
  const offline = () =>
    isToken
      ? offlineVerdict(text, keys, slug)
      : Promise.resolve<Verdict>({
          tone: "warn",
          title: "Typed codes need a connection",
          detail: "Scan the QR instead, or reconnect.",
        });
  if (!navigator.onLine) return offline();
  try {
    const out = await festApi.verify(
      isToken ? { token: text, check_in: true } : { short_code: text, check_in: true },
    );
    if (out.valid && isToken) {
      const local = await verifyPass(text, keys, slug, nowSeconds());
      if (local.ok) scanStore(slug).markSeen(local.payload.p);
    }
    return serverVerdict(out);
  } catch (e) {
    if (isApiError(e) && (e.slug === "network" || e.status >= 500)) return offline();
    return {
      tone: "warn",
      title: "Couldn't check",
      detail: isApiError(e) ? (e.detail ?? e.title) : "Try again.",
    };
  }
}

export interface SyncReport {
  sent: number;
  rejected: string[];
  left: number;
}

/** Sends queued offline scans one by one. Stops at the first failure and keeps the rest. */
export async function syncQueue(slug: string): Promise<SyncReport> {
  const store = scanStore(slug);
  const report: SyncReport = { sent: 0, rejected: [], left: 0 };
  for (const item of store.queue()) {
    try {
      const out = await festApi.verify({ ...item, check_in: true });
      report.sent += 1;
      if (!out.valid || out.reason === "already_checked_in") {
        const who = out.holder_first_name ?? "A pass";
        report.rejected.push(`${who}: ${REASONS[out.reason] ?? "was already checked in."}`);
      }
      store.dequeue(item);
    } catch (e) {
      if (isApiError(e) && e.status === 422) {
        store.dequeue(item);
        continue;
      }
      break;
    }
  }
  report.left = store.queue().length;
  return report;
}
