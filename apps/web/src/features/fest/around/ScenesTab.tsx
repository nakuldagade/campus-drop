import { CalendarSearch } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import { EmptyState } from "@/components/EmptyState";
import { PoweredBySwiggy } from "@/components/PoweredBySwiggy";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { useNearby } from "../api";
import { QueryView } from "../QueryView";

export function ScenesTab() {
  const [text, setText] = useState("");
  const [by, setBy] = useState({ query: "", collection: "" });
  const nearby = useNearby(by.query, by.collection);
  // Chips come with the unfiltered listing, which stays cached.
  const chips = useNearby("", "").data?.collections ?? [];

  function submit(e: FormEvent) {
    e.preventDefault();
    setBy({ query: text.trim(), collection: "" });
  }
  return (
    <div className="space-y-3">
      <form onSubmit={submit} className="space-y-2">
        <Field
          label="Search events"
          value={text}
          maxLength={64}
          onChange={(e) => setText(e.target.value)}
        />
        <Button type="submit" variant="secondary" block>
          Search
        </Button>
      </form>
      {chips.length > 0 ? (
        <div role="group" aria-label="Collections" className="flex flex-wrap gap-2">
          {chips.map((c) => (
            <Button
              key={c.id}
              variant={by.collection === c.id ? "primary" : "secondary"}
              aria-pressed={by.collection === c.id}
              onClick={() => {
                setText("");
                setBy({ query: "", collection: by.collection === c.id ? "" : c.id });
              }}
            >
              {c.name}
            </Button>
          ))}
        </div>
      ) : null}
      <QueryView query={nearby} label="Loading events">
        {({ events }) => (
          <section aria-label="Events" className="space-y-2">
            <PoweredBySwiggy compact />
            {events.length === 0 ? (
              <EmptyState icon={CalendarSearch} title="No events found" />
            ) : (
              <ul className="space-y-2">
                {events.map((ev) => (
                  <li key={ev.id}>
                    <Link
                      to={`/fest/around/events/${encodeURIComponent(ev.id)}`}
                      className="block border border-line bg-card p-3"
                    >
                      <span className="block font-semibold text-ink">{ev.title}</span>
                      <span className="block text-sm text-ink-2">
                        {[ev.category, ev.venue_name, ev.date_text, ev.price_text]
                          .filter(Boolean)
                          .join(" · ")}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}
      </QueryView>
    </div>
  );
}
