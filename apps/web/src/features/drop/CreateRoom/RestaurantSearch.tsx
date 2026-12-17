import { Search, UtensilsCrossed } from "lucide-react";
import { useState, type FormEvent } from "react";
import { EmptyState } from "@/components/EmptyState";
import { ErrorState } from "@/components/ErrorState";
import { PoweredBySwiggy } from "@/components/PoweredBySwiggy";
import { RestaurantCard } from "@/components/RestaurantCard";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import type { RestaurantOut } from "@/lib/api";
import { useRestaurantSearch } from "../api";

interface Props {
  addressId: string | null;
  selectedId: string | null;
  onSelect: (r: RestaurantOut) => void;
}

/** Search through Swiggy. The server returns only OPEN restaurants within the campus radius. */
export function RestaurantSearch({ addressId, selectedId, onSelect }: Props) {
  const [draft, setDraft] = useState("");
  const [q, setQ] = useState("");
  const results = useRestaurantSearch(q, addressId);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setQ(draft.trim());
  };
  const all = results.data?.pages.flatMap((p) => p.restaurants) ?? [];
  const radiusKm = results.data ? results.data.pages[0]!.radius_m / 1000 : null;

  return (
    <section aria-labelledby="rs-title" className="space-y-3">
      <h2 id="rs-title" className="text-lg text-ink">
        Restaurant
      </h2>
      <form onSubmit={submit} role="search" className="flex items-end gap-2">
        <div className="flex-1">
          <Field
            label="Search restaurants"
            type="search"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="Pizza, wraps, biryani"
            disabled={!addressId}
            hint={addressId ? undefined : "Choose an address first."}
            minLength={2}
            maxLength={64}
          />
        </div>
        <Button type="submit" disabled={!addressId || draft.trim().length < 2} aria-label="Search">
          <Search aria-hidden="true" className="size-5" />
        </Button>
      </form>

      {q && results.isPending ? (
        <LoadingRegion label="Searching restaurants">
          <Skeleton className="h-24 w-full" />
          <Skeleton className="mt-2 h-24 w-full" />
        </LoadingRegion>
      ) : null}
      {results.isError ? (
        <ErrorState error={results.error} onRetry={() => void results.refetch()} />
      ) : null}
      {results.isSuccess ? (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm text-ink-2">
              Open now{radiusKm ? `, within ${radiusKm} km` : ""}. Closed restaurants are hidden.
            </p>
            <PoweredBySwiggy compact />
          </div>
          {all.length === 0 ? (
            <EmptyState
              icon={UtensilsCrossed}
              title="No open restaurants found"
              description="Try another dish or cuisine. Restaurants that are closed or too far away are not shown."
            />
          ) : (
            <ul className="space-y-2" aria-label="Restaurants">
              {all.map((r) => (
                <RestaurantCard
                  key={r.id}
                  restaurant={r}
                  selected={r.id === selectedId}
                  onSelect={() => onSelect(r)}
                />
              ))}
            </ul>
          )}
          {results.hasNextPage ? (
            <Button
              variant="secondary"
              block
              disabled={results.isFetchingNextPage}
              onClick={() => void results.fetchNextPage()}
            >
              {results.isFetchingNextPage ? "Loading..." : "Show more"}
            </Button>
          ) : null}
        </>
      ) : null}
    </section>
  );
}
