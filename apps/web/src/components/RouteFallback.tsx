import { LoadingRegion, Skeleton } from "@/components/Skeleton";

/** Shown inside the page frame while a route's code loads; the tabs and banner stay on screen. */
export function RouteFallback() {
  return (
    <LoadingRegion label="Loading the page">
      <div className="space-y-3 p-4">
        <Skeleton className="h-8 w-1/2" />
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-32 w-full" />
      </div>
    </LoadingRegion>
  );
}
