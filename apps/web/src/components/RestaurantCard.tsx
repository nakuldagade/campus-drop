import { Clock, Star } from "lucide-react";
import type { RestaurantOut } from "@/lib/api";
import { Button } from "./ui/button";
import { VegMarker } from "./VegMarker";

/** Rating, ETA and cost are shown exactly as Swiggy returned them (strings). */
export function RestaurantCard({
  restaurant: r,
  selected,
  onSelect,
}: {
  restaurant: RestaurantOut;
  selected: boolean;
  onSelect: () => void;
}) {
  return (
    <li className="space-y-1 border border-line bg-card p-3" data-testid="restaurant-card">
      <div className="flex items-start justify-between gap-2">
        <h3 className="flex items-center gap-2 text-base text-ink">
          {r.veg_only ? <VegMarker isVeg /> : null}
          {r.name}
        </h3>
        <Button
          variant={selected ? "primary" : "secondary"}
          aria-pressed={selected}
          aria-label={`${selected ? "Selected" : "Select"} ${r.name}`}
          onClick={onSelect}
        >
          {selected ? "Selected" : "Select"}
        </Button>
      </div>
      {r.cuisines.length > 0 ? <p className="text-sm text-ink-2">{r.cuisines.join(", ")}</p> : null}
      <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink">
        {r.rating_text ? (
          <span className="inline-flex items-center gap-1">
            <Star aria-hidden="true" className="size-4" />
            {r.rating_text}
          </span>
        ) : null}
        {r.eta_text ? (
          <span className="inline-flex items-center gap-1">
            <Clock aria-hidden="true" className="size-4" />
            {r.eta_text}
          </span>
        ) : null}
        {r.distance_text ? <span>{r.distance_text}</span> : null}
        {r.cost_for_two_text ? <span>{r.cost_for_two_text}</span> : null}
      </p>
    </li>
  );
}
