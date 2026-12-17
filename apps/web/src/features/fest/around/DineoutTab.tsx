import { UtensilsCrossed } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router";
import { EmptyState } from "@/components/EmptyState";
import { PoweredBySwiggy } from "@/components/PoweredBySwiggy";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { useDineSearch } from "../api";
import { QueryView } from "../QueryView";

export function DineoutTab() {
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const offset = Number(params.get("offset") ?? 0) || 0;
  const [text, setText] = useState(q);
  const search = useDineSearch(q, offset);
  function submit(e: FormEvent) {
    e.preventDefault();
    if (text.trim()) setParams({ tab: "dineout", q: text.trim() });
  }
  return (
    <div className="space-y-3">
      <form onSubmit={submit} className="space-y-2">
        <Field
          label="Restaurant, cuisine or dish"
          value={text}
          maxLength={40}
          onChange={(e) => setText(e.target.value)}
        />
        <Button type="submit" block disabled={!text.trim()}>
          Find tables
        </Button>
      </form>
      {!q ? (
        <EmptyState
          icon={UtensilsCrossed}
          title="Where to after the fest?"
          description="Search to see restaurants near campus with table booking."
        />
      ) : (
        <QueryView query={search} label="Searching restaurants">
          {(data) => (
            <section aria-label="Restaurants" className="space-y-2">
              <PoweredBySwiggy compact />
              {data.restaurants.length === 0 ? (
                <EmptyState icon={UtensilsCrossed} title="No restaurants found" />
              ) : (
                <ul className="space-y-2">
                  {data.restaurants.map((r) => (
                    <li key={r.id}>
                      <Link
                        to={`/fest/around/tables/${encodeURIComponent(r.id)}`}
                        className="block border border-line bg-card p-3"
                      >
                        <span className="block font-semibold text-ink">{r.name}</span>
                        <span className="block text-sm text-ink-2">
                          {[
                            r.cuisines.join(", "),
                            r.rating_text,
                            r.cost_for_two_text,
                            r.distance_text,
                          ]
                            .filter(Boolean)
                            .join(" · ")}
                        </span>
                        {r.offers.map((o) => (
                          <span key={o} className="block text-sm text-success-text">
                            {o}
                          </span>
                        ))}
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
              {data.next_offset !== null ? (
                <Button
                  variant="secondary"
                  block
                  onClick={() => setParams({ tab: "dineout", q, offset: String(data.next_offset) })}
                >
                  More results
                </Button>
              ) : null}
            </section>
          )}
        </QueryView>
      )}
    </div>
  );
}
