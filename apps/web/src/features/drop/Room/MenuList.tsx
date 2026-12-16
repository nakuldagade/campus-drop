import { Search, UtensilsCrossed } from "lucide-react";
import { useState, type FormEvent } from "react";
import { EmptyState } from "@/components/EmptyState";
import { ErrorState } from "@/components/ErrorState";
import { PoweredBySwiggy } from "@/components/PoweredBySwiggy";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { useRoomMenu } from "../api";
import { MenuItemRow } from "./MenuItemRow";

interface Props {
  code: string;
  qtyOf: (itemId: string) => number;
  onChange: (itemId: string, qty: number) => void;
  /** Disabled while the room is not editable or the caller is offline. */
  disabled: boolean;
}

/** Menu from the host's Swiggy connection, via the room (members need no Swiggy account). */
export function MenuList({ code, qtyOf, onChange, disabled }: Props) {
  const [draft, setDraft] = useState("");
  const [q, setQ] = useState("");
  const menu = useRoomMenu(code, q);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setQ(draft.trim());
  };
  const categories = menu.data?.pages.flatMap((p) => p.categories) ?? [];

  return (
    <section aria-labelledby="menu-title" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="menu-title" className="text-lg text-ink">
          Menu
        </h2>
        <PoweredBySwiggy compact />
      </div>
      <form onSubmit={submit} role="search" className="flex items-end gap-2">
        <div className="flex-1">
          <Field
            label="Search this menu"
            type="search"
            value={draft}
            onChange={(e) => {
              setDraft(e.target.value);
              if (e.target.value === "") setQ("");
            }}
            maxLength={64}
          />
        </div>
        <Button type="submit" aria-label="Search menu" disabled={draft.trim().length < 1}>
          <Search aria-hidden="true" className="size-5" />
        </Button>
      </form>

      {menu.isPending ? (
        <LoadingRegion label="Loading the menu">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="mb-3 h-14 w-full" />
          ))}
        </LoadingRegion>
      ) : menu.isError ? (
        <ErrorState error={menu.error} onRetry={() => void menu.refetch()} />
      ) : categories.every((c) => c.items.length === 0) ? (
        <EmptyState
          icon={UtensilsCrossed}
          title={q ? "No dishes match" : "The menu is empty"}
          description={
            q ? "Try a different word." : "This restaurant has no orderable items right now."
          }
        />
      ) : (
        <>
          {categories.map((cat, i) => (
            <div key={`${cat.name}-${i}`}>
              <h3 className="pb-1 pt-2 text-base text-ink">{cat.name}</h3>
              <ul aria-label={cat.name}>
                {cat.items.map((item) => (
                  <MenuItemRow
                    key={item.id}
                    item={item}
                    qty={qtyOf(item.id)}
                    disabled={disabled}
                    onChange={(n) => onChange(item.id, n)}
                  />
                ))}
              </ul>
            </div>
          ))}
          {menu.hasNextPage ? (
            <Button
              variant="secondary"
              block
              disabled={menu.isFetchingNextPage}
              onClick={() => void menu.fetchNextPage()}
            >
              {menu.isFetchingNextPage ? "Loading..." : "Show more"}
            </Button>
          ) : null}
        </>
      )}
    </section>
  );
}
