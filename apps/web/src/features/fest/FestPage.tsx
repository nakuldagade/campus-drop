import { CalendarDays, ChevronRight } from "lucide-react";
import { Link } from "react-router";
import { EmptyState } from "@/components/EmptyState";
import { InlineError } from "@/components/InlineError";
import { NeedsSwiggyLabel } from "@/components/NeedsSwiggyLabel";
import { Button, linkButtonClass } from "@/components/ui/button";
import type { FestEventOut } from "@/lib/api";
import { formatDateIST, formatDateTimeIST, formatTimeIST } from "@/lib/format";
import { useOnline } from "@/lib/hooks";
import { useMe } from "../auth/hooks";
import { useFestEvent, useRegisterPass } from "./api";
import { festErrorCopy } from "./domain";
import { QueryView } from "./QueryView";

export function FestPage() {
  const event = useFestEvent();
  return (
    <div className="space-y-5 p-4">
      <QueryView query={event} label="Loading the fest">
        {(data) => <FestEventView event={data} />}
      </QueryView>
    </div>
  );
}

const LINKS = [
  { to: "/fest/food", title: "Food court", text: "Pre-order and pay the vendor at pickup." },
  { to: "/fest/around", title: "Around campus", text: "Events and free table deals." },
  { to: "/fest/bookings", title: "My bookings", text: "Tables and events you booked." },
];

function FestEventView({ event }: { event: FestEventOut }) {
  const me = useMe();
  const roles: string[] = me.data?.roles ?? [];
  const staff = roles.some((r) => r === "marshal" || r === "admin");
  const links = [
    ...LINKS,
    ...(staff || roles.includes("volunteer")
      ? [{ to: "/fest/scan", title: "Gate scanner", text: "Check passes at the gate." }]
      : []),
    ...(staff
      ? [{ to: "/fest/queue", title: "Fest pre-order queue", text: "Hand over by pickup code." }]
      : []),
  ];
  return (
    <>
      <header className="pt-2">
        <h1 className="text-2xl text-ink">{event.name}</h1>
        <p className="text-sm text-ink-2">
          {formatDateIST(`${event.starts_on}T12:00:00+05:30`)} to{" "}
          {formatDateIST(`${event.ends_on}T12:00:00+05:30`)} · {event.venue}
        </p>
      </header>
      <Registration event={event} />
      <nav aria-label="Fest sections">
        <ul className="space-y-2">
          {links.map((l) => (
            <li key={l.to}>
              <Link
                to={l.to}
                className="flex min-h-14 items-center justify-between gap-2 border border-line bg-card p-3"
              >
                <span>
                  <span className="block font-semibold text-ink">{l.title}</span>
                  <span className="block text-sm text-ink-2">{l.text}</span>
                </span>
                <ChevronRight aria-hidden="true" className="size-5 shrink-0 text-ink-2" />
              </Link>
            </li>
          ))}
        </ul>
      </nav>
      <section aria-labelledby="schedule-title" className="space-y-2">
        <h2 id="schedule-title" className="text-lg text-ink">
          Schedule
        </h2>
        {event.schedule.length === 0 ? (
          <EmptyState icon={CalendarDays} title="Schedule coming soon" />
        ) : (
          <ol className="space-y-2">
            {event.schedule.map((s) => (
              <li key={s.id} className="border border-line bg-card p-3">
                <p className="font-semibold text-ink">{s.title}</p>
                <p className="text-sm text-ink-2">
                  {formatDateTimeIST(s.starts_at)} to {formatTimeIST(s.ends_at)} · {s.location}
                </p>
              </li>
            ))}
          </ol>
        )}
      </section>
      <section aria-labelledby="listing-title" className="space-y-2 border border-line p-3">
        <h2 id="listing-title" className="text-base text-ink">
          List Trinity on Scenes
        </h2>
        <NeedsSwiggyLabel label={event.scenes_listing.label} />
        <p className="text-sm text-ink-2">{event.scenes_listing.detail}</p>
      </section>
    </>
  );
}

function Registration({ event }: { event: FestEventOut }) {
  const register = useRegisterPass();
  const online = useOnline();
  const reg = event.registration;
  const hasPass = Boolean(event.my_pass ?? register.data);
  return (
    <section aria-labelledby="pass-title" className="space-y-3 border border-line bg-card p-4">
      <h2 id="pass-title" className="text-lg text-ink">
        Fest pass
      </h2>
      {hasPass ? (
        <>
          <p role="status" className="text-sm text-ink">
            You have a pass.
          </p>
          <Link className={linkButtonClass("primary", true)} to="/fest/pass">
            View your QR pass
          </Link>
        </>
      ) : reg.open ? (
        <>
          <p className="text-sm text-ink-2">
            Free, one per student. {reg.remaining.toLocaleString("en-IN")} left.
          </p>
          <Button block disabled={!online || register.isPending} onClick={() => register.mutate()}>
            {register.isPending ? "Registering..." : "Register for a free pass"}
          </Button>
        </>
      ) : (
        <p role="status" className="text-sm text-ink">
          {reg.remaining === 0
            ? "All passes are taken."
            : `Registration is closed. It runs from ${formatDateTimeIST(reg.opens_at)} to ${formatDateTimeIST(reg.closes_at)}.`}
        </p>
      )}
      <InlineError error={register.error} override={festErrorCopy(register.error)} />
    </section>
  );
}
