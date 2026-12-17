import { useMutation } from "@tanstack/react-query";
import { CalendarX } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useNavigate, useParams } from "react-router";
import { EmptyState } from "@/components/EmptyState";
import { InlineError } from "@/components/InlineError";
import { Money } from "@/components/Money";
import { PoweredBySwiggy } from "@/components/PoweredBySwiggy";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { festApi } from "@/lib/api";
import type { CartIn, ScenesConfirmOut, ScenesEventOut } from "@/lib/api";
import { useOnline } from "@/lib/hooks";
import { useSceneEvent } from "../api";
import { festErrorCopy, MAX_GUESTS } from "../domain";
import { PageHeader } from "../PageHeader";
import { QueryView } from "../QueryView";
import { ConfirmBookingDialog } from "./ConfirmBookingDialog";

export function SceneEventPage() {
  const { id = "" } = useParams();
  const event = useSceneEvent(id);
  return (
    <div className="space-y-4 p-4">
      <PageHeader title={event.data?.event.title ?? "Event"} back="/fest/around" />
      <QueryView query={event} label="Loading shows">
        {(data) => <Shows data={data} />}
      </QueryView>
    </div>
  );
}

type Review = { orderRef: string; confirm: ScenesConfirmOut };

function Shows({ data }: { data: ScenesEventOut }) {
  const [picked, setPicked] = useState<Omit<CartIn, "guest_count"> | null>(null);
  const [guests, setGuests] = useState(1);
  const [review, setReview] = useState<Review | null>(null);
  const [unavailable, setUnavailable] = useState(false);
  const online = useOnline();
  const nav = useNavigate();

  const prepare = useMutation({
    networkMode: "always",
    mutationFn: async (body: CartIn): Promise<Review | null> => {
      const cart = await festApi.sceneCart(body);
      if (cart.checkout_mode === "UNAVAILABLE") return null;
      const confirm = await festApi.sceneConfirm(cart.order_ref, cart.amount_paise);
      return { orderRef: cart.order_ref, confirm };
    },
    onSuccess: (out) => {
      setUnavailable(out === null);
      setReview(out);
    },
  });
  const clear = () => {
    setUnavailable(false);
    prepare.reset();
  };
  const s = review?.confirm.summary;

  return (
    <div className="space-y-4">
      <PoweredBySwiggy compact />
      <p className="text-sm text-ink-2">{data.event.venue_name}</p>
      {data.event.description ? (
        <p className="whitespace-pre-line text-sm text-ink">{data.event.description}</p>
      ) : null}
      {data.shows.length === 0 ? (
        <EmptyState icon={CalendarX} title="No shows on sale" />
      ) : (
        <>
          {data.shows.map((show) => (
            <fieldset key={show.show_id} className="border border-line bg-card p-3">
              <legend className="px-1 font-semibold text-ink">{show.show_time_ist}</legend>
              {show.tickets.map((t) => (
                <label key={t.ticket_id} className="flex min-h-11 items-center gap-3 text-ink">
                  <input
                    type="radio"
                    name="ticket"
                    className="size-5 accent-brand-600"
                    disabled={!t.available}
                    checked={picked?.show_id === show.show_id && picked.ticket_id === t.ticket_id}
                    onChange={() => {
                      clear();
                      setPicked({
                        event_id: data.event.id,
                        venue_id: data.venue_id,
                        show_id: show.show_id,
                        ticket_id: t.ticket_id,
                        show_time: show.show_time,
                      });
                    }}
                  />
                  <span className="flex-1">
                    {t.name}
                    {t.available ? "" : " (sold out)"}
                  </span>
                  <Money paise={t.price_paise} />
                </label>
              ))}
            </fieldset>
          ))}
          <div className="space-y-1.5">
            <Label htmlFor="guests">Tickets</Label>
            <select
              id="guests"
              className="min-h-11 w-full border border-ink/50 bg-card px-3 text-ink"
              value={guests}
              onChange={(e) => {
                clear();
                setGuests(Number(e.target.value));
              }}
            >
              {Array.from({ length: MAX_GUESTS }, (_, i) => i + 1).map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </div>
          {unavailable ? (
            <p role="alert" className="border border-ink/30 bg-brand-50 p-3 text-sm text-ink">
              Not bookable here. Try the Swiggy app.
            </p>
          ) : null}
          <InlineError error={prepare.error} override={festErrorCopy(prepare.error)} />
          <Button
            block
            disabled={!picked || !online || prepare.isPending}
            onClick={() => picked && prepare.mutate({ ...picked, guest_count: guests })}
          >
            {prepare.isPending ? "Preparing..." : "Review booking"}
          </Button>
        </>
      )}
      {review && s ? (
        <ConfirmBookingDialog
          title="Review your booking"
          description={s.event_title}
          expiresAt={review.confirm.expires_at}
          confirmLabel={s.payment_method === "FREE" ? "Confirm booking" : "Confirm and pay by UPI"}
          statusLink={`/fest/events/orders/${review.orderRef}`}
          send={(key) =>
            festApi.sceneOrderPlace(review.orderRef, review.confirm.confirmation_token, key)
          }
          onDone={() => void nav(`/fest/events/orders/${review.orderRef}`)}
          onClose={() => setReview(null)}
          details={
            <dl className="text-sm text-ink">
              <Row term="Show">{s.show_time_ist}</Row>
              <Row term="Ticket">
                {s.ticket_name} x {s.guest_count}
              </Row>
              <Row term="Total">{s.amount_paise ? <Money paise={s.amount_paise} /> : "Free"}</Row>
              <Row term="Payment">
                {s.payment_method === "FREE" ? "Nothing to pay" : "UPI, paid now"}
              </Row>
            </dl>
          }
        />
      ) : null}
    </div>
  );
}

function Row({ term, children }: { term: string; children: ReactNode }) {
  return (
    <div className="flex justify-between gap-3 py-0.5">
      <dt className="text-ink-2">{term}</dt>
      <dd className="text-right font-semibold">{children}</dd>
    </div>
  );
}
