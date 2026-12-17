import { Minus, Plus, Store } from "lucide-react";
import { useRef, useState } from "react";
import { EmptyState } from "@/components/EmptyState";
import { InlineError } from "@/components/InlineError";
import { Money } from "@/components/Money";
import { VegMarker } from "@/components/VegMarker";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button, buttonVariants } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { isApiError } from "@/lib/api";
import type { PreorderIn, PreorderOut, VendorOut, VendorsOut } from "@/lib/api";
import { formatDateTimeIST, formatTimeIST } from "@/lib/format";
import { useNow, useOnline } from "@/lib/hooks";
import { newIdempotencyKey } from "../../drop/domain";
import { useCancelPreorder, usePlacePreorder, usePreorders, useVendors } from "../api";
import { festErrorCopy, PREORDER_CAP_PAISE } from "../domain";
import { PageHeader } from "../PageHeader";
import { QueryView } from "../QueryView";

export const FOOD_LABEL = "Fest food court. Not a Swiggy order. Pay the vendor at pickup.";

/** Our own pre-orders. Deliberately no Swiggy badge anywhere on this screen (ADR 0021). */
export function FoodCourtPage() {
  const vendors = useVendors();
  const mine = usePreorders();
  return (
    <div className="space-y-5 p-4">
      <PageHeader title="Food court" />
      <p data-testid="food-label" className="border border-ink/40 bg-brand-50 p-2 text-sm text-ink">
        {FOOD_LABEL}
      </p>
      <section aria-labelledby="mine-title" className="space-y-2">
        <h2 id="mine-title" className="text-lg text-ink">
          My pre-orders
        </h2>
        <QueryView query={mine} label="Loading your pre-orders">
          {({ preorders }) =>
            preorders.length === 0 ? (
              <p className="text-sm text-ink-2">No pre-orders yet.</p>
            ) : (
              <ul className="space-y-2">
                {preorders.map((p) => (
                  <li key={p.id}>
                    <PreorderCard order={p} />
                  </li>
                ))}
              </ul>
            )
          }
        </QueryView>
      </section>
      <QueryView query={vendors} label="Loading vendors">
        {(data) => <Ordering data={data} />}
      </QueryView>
    </div>
  );
}

const STATUS = { placed: "Placed", collected: "Collected", cancelled: "Cancelled" };

function PreorderCard({ order }: { order: PreorderOut }) {
  const cancel = useCancelPreorder();
  const online = useOnline();
  return (
    <article className="space-y-2 border border-line bg-card p-3" data-testid="preorder">
      <div className="flex justify-between gap-2">
        <h3 className="font-semibold text-ink">{order.vendor.name}</h3>
        <span className="text-sm font-semibold text-ink-2">{STATUS[order.status]}</span>
      </div>
      <p className="text-sm text-ink-2">
        {order.lines.map((l) => `${l.quantity} x ${l.name}`).join(", ")} ·{" "}
        <Money paise={order.total_paise} />
      </p>
      <p className="text-sm text-ink-2">
        {order.slot.pickup_point.name}, {formatDateTimeIST(order.slot.starts_at)}
      </p>
      {order.pickup_code ? (
        <p className="text-sm text-ink">
          Pickup code{" "}
          <span data-testid="pickup-code" className="font-mono text-3xl font-bold tracking-widest">
            {order.pickup_code}
          </span>
        </p>
      ) : null}
      {order.status === "placed" ? (
        <AlertDialog>
          <AlertDialogTrigger
            className={buttonVariants({ variant: "secondary" })}
            disabled={!online || cancel.isPending}
          >
            {cancel.isPending ? "Cancelling..." : "Cancel pre-order"}
          </AlertDialogTrigger>
          <AlertDialogContent>
            <AlertDialogTitle>Cancel this pre-order?</AlertDialogTitle>
            <AlertDialogDescription>
              {order.vendor.name}. Your place in the slot is released.
            </AlertDialogDescription>
            <div className="mt-3 flex justify-end gap-2">
              <AlertDialogCancel className={buttonVariants({ variant: "secondary" })}>
                Keep it
              </AlertDialogCancel>
              <AlertDialogAction
                className={buttonVariants({ variant: "danger" })}
                onClick={() => cancel.mutate(order.id)}
              >
                Yes, cancel
              </AlertDialogAction>
            </div>
          </AlertDialogContent>
        </AlertDialog>
      ) : null}
      <InlineError error={cancel.error} override={festErrorCopy(cancel.error)} />
    </article>
  );
}

interface Cart {
  vendorId: string;
  qty: Record<string, number>;
}

function Ordering({ data }: { data: VendorsOut }) {
  const [cart, setCart] = useState<Cart>({ vendorId: "", qty: {} });
  const [slotId, setSlotId] = useState("");
  const [review, setReview] = useState(false);
  const [placed, setPlaced] = useState<PreorderOut | null>(null);
  const now = useNow(30_000);
  const slots = data.slots.filter((s) => s.remaining > 0 && Date.parse(s.cutoff_at) > now);
  const vendor = data.vendors.find((v) => v.id === cart.vendorId);
  const lines = vendor
    ? vendor.items.flatMap((i) => (cart.qty[i.id] ? [{ item: i, quantity: cart.qty[i.id]! }] : []))
    : [];
  // A preview from the listed prices; the server prices the pre-order itself.
  const total = lines.reduce((sum, l) => sum + l.item.price_paise * l.quantity, 0);
  const slot = slots.find((s) => s.id === slotId);
  const over = total > PREORDER_CAP_PAISE;

  function setQty(v: VendorOut, itemId: string, n: number) {
    setPlaced(null);
    setCart((c) => {
      const qty = { ...(c.vendorId === v.id ? c.qty : {}) };
      if (n <= 0) delete qty[itemId];
      else qty[itemId] = Math.min(10, n);
      return { vendorId: v.id, qty };
    });
  }

  if (data.vendors.length === 0)
    return (
      <EmptyState icon={Store} title="No vendors yet" description="Check back nearer Trinity." />
    );
  return (
    <section aria-labelledby="order-title" className="space-y-3">
      <h2 id="order-title" className="text-lg text-ink">
        Order ahead
      </h2>
      <p className="text-sm text-ink-2">One vendor per pre-order.</p>
      {data.vendors.map((v) => (
        <article key={v.id} aria-label={v.name} className="border border-line bg-card p-3">
          <h3 className="font-semibold text-ink">{v.name}</h3>
          <p className="text-sm text-ink-2">
            {v.description}
            {v.is_open ? "" : " · Closed"}
          </p>
          <ul className="mt-2 divide-y divide-line">
            {v.items.map((i) => {
              const n = cart.vendorId === v.id ? (cart.qty[i.id] ?? 0) : 0;
              return (
                <li key={i.id} className="flex items-center justify-between gap-2 py-2">
                  <div>
                    <p className="flex items-center gap-2 text-ink">
                      <VegMarker isVeg={i.is_veg} />
                      {i.name}
                    </p>
                    <p className="text-sm text-ink-2">
                      <Money paise={i.price_paise} />
                      {i.available ? "" : " · Sold out"}
                    </p>
                  </div>
                  <div className="flex items-center gap-1">
                    {n > 0 ? (
                      <>
                        <Button
                          variant="secondary"
                          className="px-0"
                          aria-label={`Remove one ${i.name}`}
                          onClick={() => setQty(v, i.id, n - 1)}
                        >
                          <Minus aria-hidden="true" className="size-4" />
                        </Button>
                        <span className="w-6 text-center font-bold text-ink">{n}</span>
                      </>
                    ) : null}
                    <Button
                      variant={n > 0 ? "secondary" : "primary"}
                      className="px-0"
                      aria-label={`Add ${i.name}`}
                      disabled={!i.available || n >= 10}
                      onClick={() => setQty(v, i.id, n + 1)}
                    >
                      <Plus aria-hidden="true" className="size-4" />
                    </Button>
                  </div>
                </li>
              );
            })}
          </ul>
        </article>
      ))}
      <div className="space-y-1.5">
        <Label htmlFor="slot">Pickup slot</Label>
        <select
          id="slot"
          className="min-h-11 w-full border border-ink/50 bg-card px-3 text-ink"
          value={slot ? slotId : ""}
          onChange={(e) => setSlotId(e.target.value)}
        >
          <option value="">{slots.length ? "Choose a slot" : "No open slots right now"}</option>
          {slots.map((s) => (
            <option key={s.id} value={s.id}>
              {formatDateTimeIST(s.starts_at)} · {s.pickup_point.name}
            </option>
          ))}
        </select>
      </div>
      {over ? (
        <p role="alert" className="text-sm font-medium text-danger-text">
          Pre-orders are limited to ₹1,000.
        </p>
      ) : null}
      {placed ? (
        <p role="status" className="border border-success-text/40 bg-success/10 p-3 text-ink">
          Pre-order placed. Your pickup code is{" "}
          <strong data-testid="placed-code">{placed.pickup_code}</strong>. Pay the vendor at pickup.
        </p>
      ) : null}
      <Button block disabled={!lines.length || !slot || over} onClick={() => setReview(true)}>
        Review pre-order
        {total > 0 ? (
          <>
            {" · "}
            <Money paise={total} />
          </>
        ) : null}
      </Button>
      {review && vendor && slot ? (
        <ReviewDialog
          body={{
            vendor_id: vendor.id,
            slot_id: slot.id,
            lines: lines.map((l) => ({ item_id: l.item.id, quantity: l.quantity })),
          }}
          title={vendor.name}
          rows={lines.map((l) => ({
            id: l.item.id,
            text: `${l.quantity} x ${l.item.name}`,
            paise: l.item.price_paise * l.quantity,
          }))}
          total={total}
          when={`${formatDateTimeIST(slot.starts_at)} to ${formatTimeIST(slot.ends_at)}, ${slot.pickup_point.name}`}
          onClose={() => setReview(false)}
          onPlaced={(order) => {
            setPlaced(order);
            setReview(false);
            setCart({ vendorId: "", qty: {} });
          }}
        />
      ) : null}
    </section>
  );
}

function ReviewDialog({
  body,
  title,
  rows,
  total,
  when,
  onClose,
  onPlaced,
}: {
  body: PreorderIn;
  title: string;
  rows: { id: string; text: string; paise: number }[];
  total: number;
  when: string;
  onClose: () => void;
  onPlaced: (order: PreorderOut) => void;
}) {
  const [key] = useState(newIdempotencyKey); // one per review, so pressing again replays
  const sending = useRef(false);
  const place = usePlacePreorder();
  const online = useOnline();
  const err = isApiError(place.error) ? place.error : null;
  const definite = err !== null && err.status >= 400 && err.status < 500;
  function send() {
    if (sending.current) return;
    sending.current = true;
    place.mutate(
      { body, key },
      { onSuccess: onPlaced, onSettled: () => (sending.current = false) },
    );
  }
  return (
    <AlertDialog open onOpenChange={(o) => (!o && !place.isPending ? onClose() : undefined)}>
      <AlertDialogContent className="max-h-[85dvh] overflow-y-auto">
        <AlertDialogTitle>Review your pre-order</AlertDialogTitle>
        <AlertDialogDescription>
          {title} · {when}
        </AlertDialogDescription>
        <div className="mt-3 space-y-3">
          <ul className="text-sm text-ink">
            {rows.map((r) => (
              <li key={r.id} className="flex justify-between gap-2">
                <span>{r.text}</span>
                <Money paise={r.paise} />
              </li>
            ))}
            <li className="mt-1 flex justify-between gap-2 border-t border-line pt-1 font-bold">
              <span>Total, paid to the vendor</span>
              <Money paise={total} />
            </li>
          </ul>
          <p className="text-sm text-ink-2">{FOOD_LABEL}</p>
          <InlineError
            error={place.error}
            override={
              place.error && !definite
                ? "We couldn't confirm it. Check My pre-orders; pressing again can't order twice."
                : festErrorCopy(place.error)
            }
          />
          <div className="flex flex-wrap justify-end gap-2">
            <AlertDialogCancel className={buttonVariants({ variant: "secondary" })}>
              Back
            </AlertDialogCancel>
            <Button disabled={!online || place.isPending || definite} onClick={send}>
              {place.isPending ? "Placing..." : "Place pre-order"}
            </Button>
          </div>
        </div>
      </AlertDialogContent>
    </AlertDialog>
  );
}
