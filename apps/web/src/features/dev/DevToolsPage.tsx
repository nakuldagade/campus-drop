import { useQuery } from "@tanstack/react-query";
import { RefreshCw, Search } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { Link } from "react-router";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/EmptyState";
import { ErrorState } from "@/components/ErrorState";
import { PoweredBySwiggy } from "@/components/PoweredBySwiggy";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { api, isApiError } from "@/lib/api";
import type { DevServerTools } from "@/lib/api";
import { formatDateTimeIST } from "@/lib/format";

const SERVER_LABEL: Record<string, string> = {
  food: "Food",
  im: "Instamart",
  dineout: "Dineout",
  scenes: "Scenes",
};

function filterServer(server: DevServerTools, q: string): DevServerTools {
  if (!q) return server;
  const needle = q.toLowerCase();
  return {
    ...server,
    tools: server.tools.filter(
      (t) =>
        t.name.toLowerCase().includes(needle) ||
        (t.description ?? "").toLowerCase().includes(needle) ||
        (t.title ?? "").toLowerCase().includes(needle),
    ),
  };
}

/** Dev-only explorer of each Swiggy server's tools/list. Never routed in production builds. */
export function DevToolsPage() {
  const [q, setQ] = useState("");
  const refreshRef = useRef(false);
  const query = useQuery({
    queryKey: ["dev", "swiggy-tools"],
    queryFn: () => api.devTools({ refresh: refreshRef.current }),
    retry: false,
  });

  const servers = useMemo(
    () => (query.data?.servers ?? []).map((s) => filterServer(s, q.trim())),
    [query.data, q],
  );
  const matches = servers.reduce((n, s) => n + s.tools.length, 0);

  const refresh = async () => {
    refreshRef.current = true;
    try {
      await query.refetch();
    } finally {
      refreshRef.current = false;
    }
  };

  const err = query.error;
  return (
    <div className="space-y-4 p-4 pb-8">
      <div className="flex items-start justify-between gap-2 pt-2">
        <div>
          <h1 className="text-2xl text-ink">Swiggy tools (dev)</h1>
          <p className="text-sm text-ink-2">Read-only view of each server&apos;s tools/list.</p>
        </div>
        {query.data ? (
          <span className="rounded-pill bg-brand-50 px-3 py-1 text-xs font-bold uppercase text-brand-text">
            {query.data.mode} mode
          </span>
        ) : null}
      </div>

      <div className="flex gap-2">
        <div className="relative flex-1">
          <Search
            aria-hidden="true"
            className="pointer-events-none absolute left-3 top-3.5 size-4 text-ink-2"
          />
          <input
            type="search"
            aria-label="Search tools"
            placeholder="Search by name or description"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            className="min-h-11 w-full rounded-input border border-ink-2/50 bg-card pl-9 pr-3 text-base"
          />
        </div>
        <Button variant="secondary" onClick={() => void refresh()} disabled={query.isFetching}>
          <RefreshCw aria-hidden="true" className="size-4" />
          Refresh
        </Button>
      </div>

      <PoweredBySwiggy />

      {query.isPending ? (
        <LoadingRegion label="Loading tools">
          <div className="space-y-3">
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-24 w-full" />
          </div>
        </LoadingRegion>
      ) : isApiError(err) && err.slug === "swiggy-not-connected" ? (
        <EmptyState
          title="Connect Swiggy first"
          description="The explorer needs an active Swiggy connection."
          action={
            <Link
              to="/profile"
              className="inline-flex min-h-11 items-center font-semibold text-brand-text underline"
            >
              Go to Profile
            </Link>
          }
        />
      ) : isApiError(err) && err.slug === "swiggy-reauth-required" ? (
        <EmptyState
          title="Reconnect Swiggy"
          description="Your Swiggy session ended. Reconnect from Profile."
          action={
            <Link
              to="/profile"
              className="inline-flex min-h-11 items-center font-semibold text-brand-text underline"
            >
              Go to Profile
            </Link>
          }
        />
      ) : isApiError(err) && err.slug === "not-found" ? (
        <EmptyState
          title="Not available here"
          description="This API is not running in debug mode, so the explorer is switched off."
        />
      ) : query.isError ? (
        <ErrorState error={err} onRetry={() => void query.refetch()} />
      ) : (
        <>
          <p className="text-sm text-ink-2" aria-live="polite">
            {matches} tool{matches === 1 ? "" : "s"} shown · generated{" "}
            {formatDateTimeIST(query.data.generated_at)}
          </p>
          {q.trim() !== "" && matches === 0 ? (
            <EmptyState title="No tools match" description="Try a different search." />
          ) : null}
          {servers.map((s) => (
            <Card
              key={s.server}
              className="space-y-2"
              role="region"
              aria-label={`${SERVER_LABEL[s.server] ?? s.server} tools`}
            >
              <h2 className="flex items-center justify-between text-lg text-ink">
                {SERVER_LABEL[s.server] ?? s.server}
                <span className="text-sm font-semibold text-ink-2">{s.tool_count} tools</span>
              </h2>
              {s.status === "error" ? (
                <p role="alert" className="text-sm font-medium text-danger-text">
                  {s.error?.title ?? "This server failed to respond."}
                </p>
              ) : s.fetched_at ? (
                <p className="text-xs text-ink-2">
                  {s.cached ? "Cached" : "Fresh"} · {formatDateTimeIST(s.fetched_at)}
                </p>
              ) : null}
              <ul className="divide-y divide-line">
                {s.tools.map((t) => (
                  <li key={t.name} className="py-2">
                    <details>
                      <summary className="min-h-11 cursor-pointer py-2 font-mono text-sm font-semibold text-ink">
                        {t.name}
                      </summary>
                      {t.description ? (
                        <p className="mb-2 text-sm text-ink-2">{t.description}</p>
                      ) : null}
                      <p className="text-xs font-bold uppercase text-ink-2">Input schema</p>
                      {/* Scrollable region must be keyboard reachable (WCAG 2.1.1). */}
                      <pre
                        // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                        tabIndex={0}
                        aria-label={`Input schema for ${t.name}`}
                        className="max-h-64 overflow-auto rounded-input bg-bg p-2 text-xs text-ink"
                      >
                        {JSON.stringify(t.input_schema, null, 2)}
                      </pre>
                    </details>
                  </li>
                ))}
              </ul>
            </Card>
          ))}
        </>
      )}
    </div>
  );
}
