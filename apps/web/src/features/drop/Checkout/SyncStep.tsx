import { RefreshCw } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { InlineError } from "@/components/InlineError";
import { PoweredBySwiggy } from "@/components/PoweredBySwiggy";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { isApiError } from "@/lib/api";
import type { RoomState } from "@/lib/api";
import { useOnline } from "@/lib/hooks";
import { useSyncRoom } from "../api";
import { CartBreakdown } from "../CartBreakdown";
import { CartReplaceAck } from "../CreateRoom/CartReplaceAck";

const SYNC_COPY: Partial<Record<string, string>> = {
  "restaurant-not-open": "The restaurant just closed. Cancel this room and start another.",
  "swiggy-cart-mismatch":
    "Swiggy's cart did not match the room. Nothing was ordered. Try syncing again.",
  "room-empty": "There is nothing in the room to sync.",
};

/** Flush-first sync to the host's Swiggy cart. The ack is required on every sync. */
export function SyncStep({ room }: { room: RoomState }) {
  const sync = useSyncRoom(room.code);
  const online = useOnline();
  const [ack, setAck] = useState(false);
  const cart = room.synced_cart;
  const err = isApiError(sync.error) ? sync.error : null;
  const stale = room.status === "CART_CHANGED";

  return (
    <Card className="space-y-3" role="region" aria-label="Swiggy cart">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg text-ink">1. Sync to your Swiggy cart</h2>
        <PoweredBySwiggy compact />
      </div>
      {cart && !stale ? (
        <>
          <CartBreakdown items={cart.items} pricing={cart.pricing} coupon={cart.coupon} />
          {cart.cap.state === "blocked" ? (
            <p role="alert" className="text-sm font-semibold text-danger-text">
              To pay is over the ₹1,000 limit, so this order can't be placed. Ask members to remove
              items, or cancel the room.
            </p>
          ) : null}
        </>
      ) : (
        <p className="text-sm text-ink-2">
          {stale
            ? "The cart changed, so nothing was ordered. Sync again to get fresh prices."
            : "This copies everyone's items into your Swiggy cart so Swiggy can price the order."}
        </p>
      )}
      <CartReplaceAck
        checked={ack}
        onChange={setAck}
        notice={
          room.cart_replace_notice + " Anything you saved there for yourself will be removed."
        }
      />
      <Button
        block
        variant={cart && !stale ? "secondary" : "primary"}
        disabled={!ack || !online || sync.isPending}
        onClick={() => sync.mutate(undefined, { onSettled: () => setAck(false) })}
      >
        <RefreshCw aria-hidden="true" className="size-4" />
        {sync.isPending ? "Syncing..." : cart && !stale ? "Sync again" : "Sync cart"}
      </Button>
      <InlineError error={sync.error} override={err ? SYNC_COPY[err.slug] : undefined}>
        {err?.slug === "host-cart-busy" && err.extraString("room_code") ? (
          <Link
            className="font-semibold text-brand-text underline"
            to={`/r/${err.extraString("room_code")}`}
          >
            Open the other room holding your cart
          </Link>
        ) : null}
        {err?.is("swiggy-not-connected", "swiggy-reauth-required") ? (
          <Link className="font-semibold text-brand-text underline" to="/profile">
            Reconnect Swiggy
          </Link>
        ) : null}
      </InlineError>
    </Card>
  );
}
