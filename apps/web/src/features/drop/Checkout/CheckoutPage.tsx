import { ArrowLeft } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { EmptyState } from "@/components/EmptyState";
import { ErrorState } from "@/components/ErrorState";
import { InlineError } from "@/components/InlineError";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { Button, linkButtonClass } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { isApiError } from "@/lib/api";
import type { ConfirmationOut, PaymentMethod } from "@/lib/api";
import { useOnline } from "@/lib/hooks";
import { keys, useConfirmation, usePaymentOptions, useRoomState } from "../api";
import { HOST_CHECKOUT } from "../domain";
import { ConfirmSheet } from "./ConfirmSheet";
import { CouponPicker } from "./CouponPicker";
import { PaymentMethodPicker } from "./PaymentMethodPicker";
import { SyncStep } from "./SyncStep";
import { useQueryClient } from "@tanstack/react-query";

export function CheckoutPage() {
  const { code = "" } = useParams();
  const c = code.trim().toUpperCase();
  const state = useRoomState(c);
  const room = state.data;
  const online = useOnline();
  const qc = useQueryClient();
  const confirm = useConfirmation(c);
  const [picked, setPicked] = useState<PaymentMethod | null>(null);
  const [sheet, setSheet] = useState<ConfirmationOut | null>(null);
  const synced = Boolean(room?.synced_cart) && room?.status !== "CART_CHANGED";
  const options = usePaymentOptions(c, synced);
  const method =
    picked ??
    (options.data &&
      (options.data.default === "UPI"
        ? options.data.upi
          ? "UPI"
          : null
        : options.data.cod
          ? "COD"
          : null)) ??
    null;

  if (state.isPending)
    return (
      <LoadingRegion label="Loading checkout">
        <div className="space-y-3 p-4">
          <Skeleton className="h-8 w-1/2" />
          <Skeleton className="h-40 w-full" />
        </div>
      </LoadingRegion>
    );
  if (state.isError || !room)
    return (
      <div>
        <ErrorState error={state.error} onRetry={() => void state.refetch()} />
        <p className="px-4">
          <Link to="/drop" className={linkButtonClass("secondary")}>
            Back to Drop
          </Link>
        </p>
      </div>
    );

  const back = (
    <Link
      to={`/r/${c}`}
      className="inline-flex min-h-11 items-center gap-1 text-sm font-semibold text-ink"
    >
      <ArrowLeft aria-hidden="true" className="size-4" />
      Back to room
    </Link>
  );
  if (!room.me.is_host)
    return (
      <div className="p-4">
        {back}
        <EmptyState
          title="Only the host can check out"
          description="Ask the host to review and pay."
        />
      </div>
    );
  if (room.status === "DRAFT")
    return (
      <div className="p-4">
        {back}
        <EmptyState
          title="Lock the room first"
          description="Items can be added until you lock the room."
        />
      </div>
    );
  // An open sheet stays mounted: polling can see the order before the place call returns,
  // and the sheet is what then opens the order page.
  if (!HOST_CHECKOUT.includes(room.status) && !sheet)
    return (
      <div className="p-4">
        {back}
        <EmptyState
          title="Checkout is finished"
          description="This room is no longer at the checkout step."
          action={
            room.current_order_id ? (
              <Link to={`/orders/${room.current_order_id}`} className={linkButtonClass("primary")}>
                View order
              </Link>
            ) : undefined
          }
        />
      </div>
    );

  const cart = room.synced_cart;
  const blocked = cart?.cap.state === "blocked";
  const err = isApiError(confirm.error) ? confirm.error : null;

  function review() {
    if (!cart || !method || !room) return;
    confirm.mutate(
      { method, toPay: cart.pricing.to_pay_paise, version: room.version },
      { onSuccess: setSheet },
    );
  }

  return (
    <div className="space-y-4 p-4 pb-8">
      {back}
      <h1 className="text-2xl text-ink">Checkout</h1>
      <p className="text-sm text-ink-2">
        {room.restaurant.name} · {room.members.length}{" "}
        {room.members.length === 1 ? "person" : "people"}
      </p>
      <SyncStep key={room.status === "CART_CHANGED" ? "stale" : "fresh"} room={room} />

      {synced ? (
        <>
          <Card className="space-y-3">
            <h2 className="text-lg text-ink">2. Payment method</h2>
            <PaymentMethodPicker code={c} enabled value={method} onChange={setPicked} />
          </Card>
          {method ? (
            <Card>
              <CouponPicker room={room} method={method} />
            </Card>
          ) : null}
          <Card className="space-y-3">
            <h2 className="text-lg text-ink">3. Review and place</h2>
            <InlineError
              error={confirm.error}
              override={
                err?.slug === "price-changed"
                  ? "Swiggy's price changed. We've updated the cart above. Check it and review again."
                  : err?.slug === "version-conflict"
                    ? "The room changed. Review again."
                    : undefined
              }
            />
            <Button
              block
              disabled={!method || blocked || confirm.isPending || !online}
              onClick={review}
            >
              {confirm.isPending ? "Checking with Swiggy..." : "Review order"}
            </Button>
            {blocked ? (
              <p className="text-sm text-danger-text">Over the ₹1,000 limit: can't be placed.</p>
            ) : null}
          </Card>
        </>
      ) : null}

      {sheet ? (
        <ConfirmSheet
          key={sheet.confirmation_token}
          code={c}
          confirmation={sheet}
          onClose={() => {
            setSheet(null);
            void qc.invalidateQueries({ queryKey: keys.roomState(c), exact: true });
          }}
        />
      ) : null}
    </div>
  );
}
