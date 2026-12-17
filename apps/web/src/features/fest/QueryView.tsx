import { WifiOff } from "lucide-react";
import { Link } from "react-router";
import type { UseQueryResult } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { EmptyState } from "@/components/EmptyState";
import { ErrorState } from "@/components/ErrorState";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { linkButtonClass } from "@/components/ui/button";
import { isApiError } from "@/lib/api";
import { festErrorCopy } from "./domain";

/** Loading skeleton, offline and error-with-retry for one query; children get the data. */
export function QueryView<T>({
  query,
  label,
  children,
}: {
  query: UseQueryResult<T>;
  label: string;
  children: (data: T) => ReactNode;
}) {
  if (query.data !== undefined) return <>{children(query.data)}</>;
  if (query.isError) {
    const needsSwiggy =
      isApiError(query.error) &&
      query.error.is("swiggy-not-connected", "swiggy-reauth-required", "swiggy-scope-insufficient");
    const copy = festErrorCopy(query.error);
    return (
      <>
        <ErrorState
          error={query.error}
          {...(copy ? { message: copy } : {})}
          onRetry={() => void query.refetch()}
        />
        {needsSwiggy ? (
          <p className="text-center">
            <Link className={linkButtonClass("primary")} to="/profile">
              Connect Swiggy
            </Link>
          </p>
        ) : null}
      </>
    );
  }
  if (query.fetchStatus === "paused")
    return (
      <EmptyState
        icon={WifiOff}
        title="You're offline"
        description="This loads when you reconnect."
      />
    );
  return (
    <LoadingRegion label={label}>
      <div className="space-y-3">
        <Skeleton className="h-20 w-full" />
        <Skeleton className="h-20 w-full" />
      </div>
    </LoadingRegion>
  );
}
