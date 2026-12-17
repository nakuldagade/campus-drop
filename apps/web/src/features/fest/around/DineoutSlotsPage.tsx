import { useMutation } from "@tanstack/react-query";
import { CalendarX } from "lucide-react";
import { useState } from "react";
import { useParams } from "react-router";
import { EmptyState } from "@/components/EmptyState";
import { InlineError } from "@/components/InlineError";
import { Money } from "@/components/Money";
import { PoweredBySwiggy } from "@/components/PoweredBySwiggy";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Label } from "@/components/ui/label";
import { festApi } from "@/lib/api";
import type { DineoutConfirmIn, DineoutConfirmOut } from "@/lib/api";
import { formatDateIST } from "@/lib/format";
import { useOnline } from "@/lib/hooks";
import { useDineSlots } from "../api";
import { festErrorCopy, istDate, MAX_GUESTS, UNKNOWN_BOOKING_COPY } from "../domain";
import { PageHeader } from "../PageHeader";
import { QueryView } from "../QueryView";
import { ConfirmBookingDialog } from "./ConfirmBookingDialog";

const day = (iso: string) => formatDateIST(`${iso}T12:00:00+05:30`);

export function DineoutSlotsPage() {
  const { id = "" } = useParams();
  const [date, setDate] = useState(() => istDate(0));
  const [guests, setGuests] = useState(2);
  const [review, setReview] = useState<DineoutConfirmOut | null>(null);
  const online = useOnline();
  const slots = useDineSlots(id, date);
  const prepare = useMutation({
    networkMode: "always",
    mutationFn: (body: DineoutConfirmIn) => festApi.dineConfirm(body),
    onSuccess: setReview,
    onError: () => void slots.refetch(),
  });
  const s = review?.summary;

  return (
    <div className="space-y-4 p-4">
      <PageHeader title={slots.data?.restaurant.name ?? "Tables"} back="/fest/around?tab=dineout" />
      <Field
        label="Date"
        type="date"
        value={date}
        min={istDate(0)}
        max={istDate(30)}
        onChange={(e) => e.target.value && setDate(e.target.value)}
      />
      <div className="space-y-1.5">
        <Label htmlFor="party">Guests</Label>
        <select
          id="party"
          className="min-h-11 w-full border border-ink/50 bg-card px-3 text-ink"
          value={guests}
          onChange={(e) => setGuests(Number(e.target.value))}
        >
          {Array.from({ length: MAX_GUESTS }, (_, i) => i + 1).map((n) => (
            <option key={n} value={n}>
              {n}
            </option>
          ))}
        </select>
      </div>
      <InlineError error={prepare.error} override={festErrorCopy(prepare.error)} />
      <QueryView query={slots} label="Loading tables">
        {(data) => (
          <section aria-label="Table slots" className="space-y-3">
            <PoweredBySwiggy compact />
            {data.days.every((d) => d.slots.length === 0) ? (
              <EmptyState icon={CalendarX} title="No tables for these dates" />
            ) : null}
            {data.days.map((d) => (
              <div key={d.date} className="space-y-2">
                <h2 className="text-base text-ink">{day(d.date)}</h2>
                <ul className="space-y-2">
                  {d.slots.map((slot) => (
                    <li
                      key={`${slot.slot_id}-${slot.reservation_time}`}
                      className="border border-line bg-card p-3"
                    >
                      <p className="font-semibold text-ink">
                        {slot.display_time}
                        {slot.group ? ` · ${slot.group}` : ""}
                      </p>
                      <ul className="space-y-2 pt-1">
                        {slot.deals.map((deal) => (
                          <li
                            key={deal.item_id}
                            className="flex items-center justify-between gap-2"
                          >
                            <span className="text-sm text-ink">
                              {deal.title}
                              <span className="block text-ink-2">
                                {deal.is_free ? (
                                  "Free booking"
                                ) : (
                                  <Money paise={deal.booking_price_paise} />
                                )}
                              </span>
                            </span>
                            {deal.bookable_here ? (
                              <Button
                                disabled={!online || prepare.isPending}
                                aria-label={`Book ${deal.title}, ${slot.display_time}, ${day(d.date)}`}
                                onClick={() =>
                                  prepare.mutate({
                                    restaurant_id: data.restaurant.id,
                                    slot_id: slot.slot_id,
                                    item_id: deal.item_id,
                                    reservation_time: slot.reservation_time,
                                    guest_count: guests,
                                  })
                                }
                              >
                                Book
                              </Button>
                            ) : (
                              <span className="text-xs text-ink-2">In the Swiggy app</span>
                            )}
                          </li>
                        ))}
                      </ul>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
            <p className="text-sm text-ink-2">{data.paid_deal_note}</p>
          </section>
        )}
      </QueryView>
      {review && s ? (
        <ConfirmBookingDialog
          title="Review your table"
          description={s.restaurant_name}
          expiresAt={review.expires_at}
          confirmLabel="Confirm booking"
          statusLink="/fest/bookings"
          send={(key) => festApi.dineBook(review.booking_ref, review.confirmation_token, key)}
          onClose={() => {
            setReview(null);
            void slots.refetch();
          }}
          details={
            <div className="text-sm text-ink">
              <p>{s.deal_title}</p>
              <p>
                {day(s.date)}, {s.display_time} · {s.guest_count}{" "}
                {s.guest_count === 1 ? "guest" : "guests"}
              </p>
              <p>Nothing to pay.</p>
            </div>
          }
          result={(out) => (
            <div role="status" data-testid="table-result" className="space-y-1 text-ink">
              <p className="text-lg font-bold">
                {out.status === "confirmed" ? "Table booked" : "Not confirmed yet"}
              </p>
              <p className="text-sm">
                {out.status === "confirmed" ? out.message : UNKNOWN_BOOKING_COPY}
              </p>
            </div>
          )}
        />
      ) : null}
    </div>
  );
}
