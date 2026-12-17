import { ArrowLeft } from "lucide-react";
import { Link, useParams } from "react-router";
import { EmptyState } from "@/components/EmptyState";
import { ErrorState } from "@/components/ErrorState";
import { PoweredBySwiggy } from "@/components/PoweredBySwiggy";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { linkButtonClass } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { isApiError } from "@/lib/api";
import { useOrder, useRoomState, useSplit } from "../api";
import { CartBreakdown } from "../CartBreakdown";
import { ORDER_STATUS_COPY, PAYMENT_COPY, PLACED_OR_LATER } from "../domain";
import { CheckingNotice } from "./CheckingNotice";
import { HostVpaForm } from "./HostVpaForm";
import { PaymentBridge } from "./PaymentBridge";
import { PickupCodeCard } from "./PickupCodeCard";
import { SplitLedger } from "./SplitLedger";
import { TrackingCard } from "./TrackingCard";

export function OrderPage() {
  const { id = "" } = useParams();
  const order = useOrder(id);
  const data = order.data;
  // For the caller's member id (split ledger). Polling has stopped by PLACED; this is one fetch.
  const room = useRoomState(data?.room_code ?? "", Boolean(data?.room_code));

  const split = useSplit(
    data?.id ?? "",
    Boolean(data && PLACED_OR_LATER.includes(data.room_status)),
  );

  if (order.isPending)
    return (
      <LoadingRegion label="Loading your order">
        <div className="space-y-3 p-4">
          <Skeleton className="h-8 w-2/3" />
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-40 w-full" />
        </div>
      </LoadingRegion>
    );
  if (order.isError) {
    if (isApiError(order.error) && order.error.slug === "not-found")
      return (
        <EmptyState
          title="Order not found"
          description="It may belong to another account."
          action={
            <Link to="/drop" className={linkButtonClass("secondary")}>
              Back to Drop
            </Link>
          }
        />
      );
    return (
      <div>
        <ErrorState error={order.error} onRetry={() => void order.refetch()} />
        <p className="px-4">
          <Link to="/drop" className={linkButtonClass("secondary")}>
            Back to Drop
          </Link>
        </p>
      </div>
    );
  }

  const o = order.data;
  const status = o.room_status;
  const copy = ORDER_STATUS_COPY[status];
  const placed = PLACED_OR_LATER.includes(status);
  const sideExit = status === "FAILED" || status === "CANCELLED" || status === "CART_CHANGED";

  return (
    <div className="space-y-4 p-4 pb-8">
      <Link
        to={`/r/${o.room_code}`}
        className="inline-flex min-h-11 items-center gap-1 text-sm font-semibold text-ink"
      >
        <ArrowLeft aria-hidden="true" className="size-4" />
        Back to room
      </Link>
      <div className="space-y-1">
        <h1 className="text-2xl text-ink" data-testid="order-title">
          {o.checking ? "Checking your order" : placed ? "Order placed with Swiggy" : copy.title}
        </h1>
        <p className="text-sm text-ink-2">
          {o.restaurant_name} · {o.payment_method === "COD" ? "Cash on delivery" : "UPI"}
        </p>
      </div>

      {o.checking || status === "PLACING" ? <CheckingNotice /> : null}
      {status === "PENDING_PAYMENT" ? <PaymentBridge order={o} /> : null}
      {sideExit ? (
        <div role="status" className="space-y-2 border border-line bg-card p-4">
          <p className="text-lg font-semibold text-ink">{copy.title}</p>
          <p className="text-sm text-ink-2">
            {o.payment && o.payment.state !== "pending"
              ? o.payment.message || PAYMENT_COPY[o.payment.state]
              : copy.body}
          </p>
          {o.is_host && status !== "CANCELLED" ? (
            <Link to={`/r/${o.room_code}/checkout`} className={linkButtonClass("primary")}>
              Sync and review again
            </Link>
          ) : null}
        </div>
      ) : null}
      {placed ? (
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-2 border border-success-text/40 bg-success/10 p-3"
        >
          <p className="font-semibold text-ink">
            {copy.title}. {copy.body}
          </p>
          <PoweredBySwiggy compact />
        </div>
      ) : null}

      {placed ? <PickupCodeCard order={o} /> : null}
      {placed && status !== "HANDED_OVER" ? <TrackingCard order={o} /> : null}

      {placed ? (
        <SplitLedger
          orderId={o.id}
          isHost={o.is_host}
          myMemberId={room.data?.me.member_id ?? null}
        />
      ) : null}
      {placed && o.is_host ? (
        <Card>
          <HostVpaForm orderId={o.id} isSet={split.data?.host_vpa_set ?? false} />
        </Card>
      ) : null}

      <Card className="space-y-2" role="region" aria-label="Order summary">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg text-ink">Order summary</h2>
          <PoweredBySwiggy compact />
        </div>
        <CartBreakdown
          items={o.pricing_snapshot.items}
          pricing={o.pricing_snapshot.pricing}
          coupon={o.pricing_snapshot.coupon}
        />
        {o.swiggy_order_ref ? (
          <p className="text-xs text-ink-2">Swiggy order ref ending {o.swiggy_order_ref}</p>
        ) : null}
        {status !== "CANCELLED" ? (
          <p className="text-sm text-ink-2">To cancel after placing, use the Swiggy app.</p>
        ) : null}
      </Card>
    </div>
  );
}
