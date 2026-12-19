import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, ChevronDown, ChevronUp } from "lucide-react";
import { useRef } from "react";
import { useMe } from "@/features/auth/hooks";
import { api } from "@/lib/api";
import type { DevCall } from "@/lib/api";
import { useDevPanelStore } from "@/lib/uiStore";

const POLL_MS = 1500; // our own backend only, never Swiggy
const MAX_ROWS = 60;
const SERVER_LABEL: Record<DevCall["server"], string> = {
  food: "Food",
  im: "Instamart",
  dineout: "Dineout",
  scenes: "Scenes",
};
const CLOCK = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: false,
});

/**
 * DEV ONLY, never rendered in production builds (see RootLayout). Shows this user's recent Swiggy
 * MCP calls as the backend makes them: server, tool, status, time. Never arguments or results.
 */
const KEY = ["dev", "swiggy-calls"] as const;
interface CallsView {
  mode: "fake" | "live";
  calls: DevCall[];
}

export function CallPanel() {
  const me = useMe();
  const qc = useQueryClient();
  const open = useDevPanelStore((s) => s.open);
  const toggle = useDevPanelStore((s) => s.toggle);
  const buffer = useRef<DevCall[]>([]);
  const since = useRef(0);

  // Each poll asks only for calls newer than the last one seen and folds them into the list.
  const query = useQuery({
    queryKey: KEY,
    queryFn: async (): Promise<CallsView> => {
      const out = await api.devCalls(since.current);
      if (out.last_seq < since.current) buffer.current = []; // the API process restarted
      since.current = out.last_seq;
      buffer.current = [...buffer.current, ...out.calls].slice(-MAX_ROWS);
      return { mode: out.mode, calls: buffer.current };
    },
    enabled: Boolean(me.data),
    refetchInterval: (q) => (q.state.status === "error" ? false : POLL_MS),
    retry: false,
    staleTime: 0,
    gcTime: 0,
  });

  const clear = () => {
    buffer.current = [];
    qc.setQueryData<CallsView>(KEY, (d) => (d ? { ...d, calls: [] } : d));
  };

  // 401 (signed out), 404 (API not in DEBUG) or any error: nothing to show, polling has stopped.
  if (!me.data || query.isError) return null;

  const rows = query.data?.calls ?? [];
  const mode = query.data?.mode;
  const failed = rows.filter((c) => c.status === "error").length;
  return (
    <aside
      aria-label="Swiggy MCP calls (dev only)"
      className="fixed bottom-24 right-3 z-40 w-[min(32rem,calc(100vw-1.5rem))] border border-line bg-white shadow-card"
    >
      <button
        type="button"
        onClick={toggle}
        aria-expanded={open}
        className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm font-semibold text-ink"
      >
        <Activity aria-hidden="true" className="size-4 text-brand-text" />
        <span className="flex-1">Swiggy calls</span>
        <span className="rounded-pill bg-brand-50 px-2 py-0.5 text-xs text-brand-text">
          {rows.length}
        </span>
        {open ? (
          <ChevronDown aria-hidden="true" className="size-4" />
        ) : (
          <ChevronUp aria-hidden="true" className="size-4" />
        )}
      </button>
      {open ? (
        <div className="border-t border-line">
          <div className="flex items-center justify-between gap-2 px-3 py-1.5 text-xs text-ink-2">
            <span>
              Dev only
              {mode === "fake"
                ? " · Swiggy MCP test double"
                : mode === "live"
                  ? " · live Swiggy"
                  : ""}
            </span>
            <button
              type="button"
              onClick={clear}
              className="underline underline-offset-2"
              disabled={rows.length === 0}
            >
              Clear
            </button>
          </div>
          {rows.length === 0 ? (
            <p className="px-3 pb-3 text-sm text-ink-2">No Swiggy calls yet. Use the app.</p>
          ) : (
            <ol
              role="log"
              aria-live="polite"
              aria-label="Recent Swiggy calls, newest first"
              className="max-h-[45dvh] overflow-y-auto"
            >
              {[...rows].reverse().map((c) => (
                <li
                  key={c.seq}
                  className="flex items-baseline gap-2 border-t border-line px-3 py-1.5 text-xs"
                >
                  <span className="tabular-nums text-ink-2">{CLOCK.format(new Date(c.at))}</span>
                  <span className="w-[4.5rem] shrink-0 text-ink-2">{SERVER_LABEL[c.server]}</span>
                  <code className="min-w-0 flex-1 truncate font-mono text-ink">{c.tool}</code>
                  {c.attempts > 1 ? <span className="text-ink-2">{c.attempts} tries</span> : null}
                  <span className="tabular-nums text-ink-2">{c.duration_ms} ms</span>
                  <span className={c.status === "ok" ? "text-success" : "text-danger"}>
                    <span aria-hidden="true">{c.status === "ok" ? "●" : "✕"}</span>
                    <span className="sr-only">{c.status === "ok" ? "ok" : "failed"}</span>
                  </span>
                </li>
              ))}
            </ol>
          )}
          {failed > 0 ? (
            <p className="border-t border-line px-3 py-1.5 text-xs text-danger">
              {failed} failed call{failed === 1 ? "" : "s"} in view
            </p>
          ) : null}
        </div>
      ) : null}
    </aside>
  );
}
