import { Navigate, Outlet, useLocation } from "react-router";
import { ErrorState } from "@/components/ErrorState";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { useMe } from "./hooks";

export function RequireAuth() {
  const me = useMe();
  const location = useLocation();

  if (me.isPending) {
    return (
      <LoadingRegion label="Loading your account">
        <div className="space-y-3 p-4">
          <Skeleton className="h-8 w-1/2" />
          <Skeleton className="h-32 w-full" />
          <Skeleton className="h-32 w-full" />
        </div>
      </LoadingRegion>
    );
  }
  if (me.isError) return <ErrorState error={me.error} onRetry={() => void me.refetch()} />;
  if (me.data === null) {
    const next = encodeURIComponent(`${location.pathname}${location.search}`);
    return <Navigate to={`/signin?next=${next}`} replace />;
  }
  return <Outlet />;
}
