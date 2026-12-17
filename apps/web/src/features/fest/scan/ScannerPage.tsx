import { CircleCheck, CircleX, ShieldAlert, TriangleAlert } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { EmptyState } from "@/components/EmptyState";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { useOnline } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import { useMe } from "../../auth/hooks";
import { useFestEvent } from "../api";
import { EVENT_SLUG } from "../domain";
import { PageHeader } from "../PageHeader";
import { scan, syncQueue, type SyncReport, type Verdict } from "./scan";
import { scanStore } from "./scanStore";
import { cameraScanSupported, useBarcodeDetector } from "./useBarcodeDetector";

const TONES = {
  ok: { icon: CircleCheck, box: "border-success-text bg-success/10", ink: "text-success-text" },
  warn: { icon: TriangleAlert, box: "border-ink bg-brand-50", ink: "text-brand-text" },
  bad: { icon: CircleX, box: "border-danger-text bg-danger/10", ink: "text-danger-text" },
};

/** Role-gated in the UI for clarity; the API enforces the role. */
export function ScannerPage() {
  const me = useMe();
  const roles: string[] = me.data?.roles ?? [];
  if (me.isPending)
    return (
      <LoadingRegion label="Loading">
        <Skeleton className="m-4 h-24" />
      </LoadingRegion>
    );
  if (!roles.some((r) => ["volunteer", "marshal", "admin"].includes(r)))
    return (
      <EmptyState
        icon={ShieldAlert}
        title="Volunteers only"
        description="The gate scanner is for fest volunteers. Ask an admin to give you the role."
      />
    );
  return <Scanner />;
}

function Scanner() {
  const [store] = useState(() => scanStore(EVENT_SLUG));
  const online = useOnline();
  const event = useFestEvent();
  const fresh = event.data?.verify_keys;
  const keys = fresh ?? store.keys();
  const [verdict, setVerdict] = useState<Verdict | null>(null);
  const [text, setText] = useState("");
  const [checking, setChecking] = useState(false);
  const [queued, setQueued] = useState(() => store.queue().length);
  const [report, setReport] = useState<SyncReport | null>(null);
  const busy = useRef(false);
  const syncing = useRef(false);

  useEffect(() => {
    if (fresh) store.saveKeys(fresh);
  }, [fresh, store]);

  const sync = useCallback(async () => {
    if (syncing.current || store.queue().length === 0) return;
    syncing.current = true;
    try {
      const out = await syncQueue(EVENT_SLUG);
      setReport(out);
      setQueued(out.left);
    } finally {
      syncing.current = false;
    }
  }, [store]);

  // One attempt per reconnect (and on opening); "Sync now" covers the rest.
  useEffect(() => {
    if (online) void sync();
  }, [online, sync]);

  async function check(value: string) {
    if (busy.current || !value.trim()) return;
    busy.current = true;
    setChecking(true);
    setVerdict(null);
    try {
      setVerdict(await scan(value, keys, EVENT_SLUG));
      setQueued(store.queue().length);
    } finally {
      busy.current = false;
      setChecking(false);
    }
  }

  const { videoRef, active, denied, toggle } = useBarcodeDetector((v) => void check(v));
  const supported = cameraScanSupported();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void check(text).then(() => setText(""));
  };
  const tone = verdict ? TONES[verdict.tone] : null;

  return (
    <div className="space-y-4 p-4">
      <PageHeader title="Gate scanner" />
      <p className="text-sm text-ink-2" data-testid="scan-mode">
        {online ? "Online: checked with the server." : "Offline: checking signatures only."} Offline
        checks can't see passes revoked after you loaded this page or scans on other devices.
      </p>
      {keys.length === 0 ? (
        <div role="status" className="border border-ink/30 bg-brand-50 p-2 text-sm text-ink">
          <p>Offline checking is not ready yet. Stay online to load the keys.</p>
          {event.isError ? (
            <Button variant="secondary" onClick={() => void event.refetch()}>
              Try again
            </Button>
          ) : null}
        </div>
      ) : null}

      <div role="status" aria-live="assertive" data-testid="verdict">
        {checking ? <p className="text-sm text-ink-2">Checking...</p> : null}
        {verdict && tone ? (
          <div className={cn("flex items-start gap-3 border-2 p-4", tone.box)}>
            <tone.icon aria-hidden="true" className={cn("size-8 shrink-0", tone.ink)} />
            <div>
              <p className="text-xl font-bold text-ink">{verdict.title}</p>
              <p className="text-sm text-ink">{verdict.detail}</p>
            </div>
          </div>
        ) : null}
      </div>

      {supported ? (
        <section aria-label="Camera" className="space-y-2">
          <video
            ref={videoRef}
            muted
            playsInline
            className={cn("aspect-square w-full bg-dark", !active && "hidden")}
          />
          <Button block onClick={toggle}>
            {active ? "Stop camera" : "Scan with camera"}
          </Button>
          {denied ? (
            <p role="alert" className="text-sm text-danger-text">
              Camera access was refused or is unavailable. Allow it in your browser, or type the
              code below.
            </p>
          ) : null}
        </section>
      ) : (
        <p className="text-sm text-ink-2">
          This browser can't scan with the camera. Type the code under the QR instead.
        </p>
      )}

      <form onSubmit={submit} className="space-y-2">
        <Field
          label="Pass code or QR text"
          value={text}
          onChange={(e) => setText(e.target.value)}
          autoComplete="off"
          spellCheck={false}
          hint="The 8-character code needs a connection."
        />
        <Button type="submit" variant="secondary" block disabled={checking || !text.trim()}>
          Check pass
        </Button>
      </form>

      <section aria-label="Offline scans" className="space-y-2 text-sm text-ink">
        {queued > 0 ? (
          <>
            <p data-testid="queued">
              {queued} offline {queued === 1 ? "scan" : "scans"} waiting to sync.
            </p>
            <Button variant="secondary" disabled={!online} onClick={() => void sync()}>
              Sync now
            </Button>
          </>
        ) : null}
        {report && report.sent > 0 ? (
          <p role="status">
            Synced {report.sent} offline {report.sent === 1 ? "scan" : "scans"}.
          </p>
        ) : null}
        {report?.rejected.length ? (
          <ul role="alert" className="border border-danger-text/40 bg-danger/10 p-2">
            {report.rejected.map((r, i) => (
              <li key={i}>{r}</li>
            ))}
          </ul>
        ) : null}
      </section>
    </div>
  );
}
