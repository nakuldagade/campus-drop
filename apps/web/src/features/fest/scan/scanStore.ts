/** What this device keeps for the gate: public keys, passes seen, and scans waiting to sync. */
import type { VerifyKeyOut } from "@/lib/api";

export interface QueuedScan {
  token: string;
  scanned_at: string;
}

function read<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

function write(key: string, value: unknown): void {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Storage full or blocked: the result on screen still stands.
  }
}

export function scanStore(slug: string) {
  const k = (name: string) => `cd-fest-${name}:${slug}`;
  const queue = () => read<QueuedScan[]>(k("queue"), []);
  return {
    keys: () => read<VerifyKeyOut[]>(k("keys"), []),
    saveKeys: (keys: VerifyKeyOut[]) => write(k("keys"), keys),
    hasSeen: (passId: string) => read<string[]>(k("seen"), []).includes(passId),
    markSeen(passId: string) {
      const seen = read<string[]>(k("seen"), []);
      if (!seen.includes(passId)) write(k("seen"), [...seen, passId]);
    },
    queue,
    enqueue: (scan: QueuedScan) => write(k("queue"), [...queue(), scan]),
    dequeue: (scan: QueuedScan) =>
      write(
        k("queue"),
        queue().filter((q) => q.token !== scan.token || q.scanned_at !== scan.scanned_at),
      ),
  };
}
