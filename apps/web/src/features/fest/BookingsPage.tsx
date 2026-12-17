import { CalendarCheck } from "lucide-react";
import { Link } from "react-router";
import { EmptyState } from "@/components/EmptyState";
import { PoweredBySwiggy } from "@/components/PoweredBySwiggy";
import { linkButtonClass } from "@/components/ui/button";
import { formatDateIST } from "@/lib/format";
import { useBookings } from "./api";
import { BOOKING_STATUS } from "./domain";
import { PageHeader } from "./PageHeader";
import { QueryView } from "./QueryView";

export function BookingsPage() {
  const bookings = useBookings();
  return (
    <div className="space-y-4 p-4">
      <PageHeader title="My bookings" />
      <QueryView query={bookings} label="Loading your bookings">
        {({ dineout, scenes }) =>
          dineout.length + scenes.length === 0 ? (
            <EmptyState
              icon={CalendarCheck}
              title="No bookings yet"
              action={
                <Link className={linkButtonClass("primary")} to="/fest/around">
                  Explore around campus
                </Link>
              }
            />
          ) : (
            <div className="space-y-4">
              <PoweredBySwiggy compact />
              {dineout.length > 0 ? (
                <section aria-labelledby="tables-title" className="space-y-2">
                  <h2 id="tables-title" className="text-lg text-ink">
                    Tables
                  </h2>
                  <ul className="space-y-2">
                    {dineout.map((b) => (
                      <li key={b.booking_ref} className="border border-line bg-card p-3">
                        <p className="font-semibold text-ink">{b.restaurant_name}</p>
                        <p className="text-sm text-ink-2">
                          {formatDateIST(`${b.date}T12:00:00+05:30`)}, {b.display_time} ·{" "}
                          {b.guest_count} {b.guest_count === 1 ? "guest" : "guests"} ·{" "}
                          {BOOKING_STATUS[b.status]}
                        </p>
                      </li>
                    ))}
                  </ul>
                </section>
              ) : null}
              {scenes.length > 0 ? (
                <section aria-labelledby="events-title" className="space-y-2">
                  <h2 id="events-title" className="text-lg text-ink">
                    Events
                  </h2>
                  <ul className="space-y-2">
                    {scenes.map((b) => (
                      <li key={b.order_ref}>
                        <Link
                          to={`/fest/events/orders/${b.order_ref}`}
                          className="block border border-line bg-card p-3"
                        >
                          <span className="block font-semibold text-ink">{b.event_title}</span>
                          <span className="block text-sm text-ink-2">
                            {b.show_time_ist} · {b.guest_count}{" "}
                            {b.guest_count === 1 ? "ticket" : "tickets"} ·{" "}
                            {BOOKING_STATUS[b.status]}
                          </span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                </section>
              ) : null}
            </div>
          )
        }
      </QueryView>
    </div>
  );
}
