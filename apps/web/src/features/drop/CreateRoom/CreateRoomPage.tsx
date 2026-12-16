import { ArrowLeft } from "lucide-react";
import { useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { EmptyState } from "@/components/EmptyState";
import { ErrorState } from "@/components/ErrorState";
import { InlineError } from "@/components/InlineError";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { Button, linkButtonClass } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { isApiError } from "@/lib/api";
import type { RestaurantOut, RoomCreateIn } from "@/lib/api";
import { formatClock } from "@/lib/format";
import { useMe } from "../../auth/hooks";
import { useCampusToday, useCreateRoom } from "../api";
import { newIdempotencyKey } from "../domain";
import { AddressPicker } from "./AddressPicker";
import { CartReplaceAck } from "./CartReplaceAck";
import { RestaurantSearch } from "./RestaurantSearch";

const ERROR_COPY: Partial<Record<string, string>> = {
  "restaurant-not-open": "That restaurant is closed right now. Pick another one.",
  "restaurant-out-of-radius": "That restaurant is too far from campus. Pick a closer one.",
  "address-not-found": "That address is not in your Swiggy saved addresses. Pick another one.",
  "drop-not-open": "Orders for this drop have closed.",
  "profile-incomplete": "Add your name and section in Profile first.",
};

/** Host flow: choose a saved Swiggy address and a restaurant, acknowledge the cart replace. */
export function CreateRoomPage() {
  const me = useMe();
  const today = useCampusToday();
  const create = useCreateRoom();
  const nav = useNavigate();
  const [params] = useSearchParams();
  const splitFrom = params.get("split_from");
  const presetRestaurant = params.get("restaurant");
  const presetName = params.get("name");

  const [addressId, setAddressId] = useState<string | null>(null);
  const [restaurant, setRestaurant] = useState<{ id: string; name: string } | null>(
    presetRestaurant ? { id: presetRestaurant, name: presetName ?? "Same restaurant" } : null,
  );
  const [ack, setAck] = useState(false);
  const keyRef = useRef<{ sig: string; key: string } | null>(null);

  const drop = today.data?.my_drop ?? null;
  const connected = me.data?.swiggy_connected ?? false;
  const ready = Boolean(drop && addressId && restaurant && ack && connected);

  function submit() {
    if (!drop || !addressId || !restaurant) return;
    const body: RoomCreateIn = {
      drop_id: drop.id,
      restaurant_id: restaurant.id,
      address_id: addressId,
      replace_swiggy_cart_ack: true,
      ...(splitFrom ? { split_from_code: splitFrom, move_my_lines: true } : {}),
    };
    const sig = JSON.stringify(body);
    // One Idempotency-Key per distinct request, so a retry of the same body replays.
    if (keyRef.current?.sig !== sig) keyRef.current = { sig, key: newIdempotencyKey() };
    create.mutate(
      { body, key: keyRef.current.key },
      { onSuccess: (room) => void nav(`/r/${room.code}`, { replace: true }) },
    );
  }

  const err = create.error;
  const apiErr = isApiError(err) ? err : null;

  return (
    <div className="space-y-4 p-4">
      <Link
        to="/drop"
        className="inline-flex min-h-11 items-center gap-1 text-sm font-semibold text-ink"
      >
        <ArrowLeft aria-hidden="true" className="size-4" />
        My rooms
      </Link>
      <h1 className="text-2xl text-ink">{splitFrom ? "Start a second room" : "Start a room"}</h1>

      {today.isPending || me.isPending ? (
        <LoadingRegion label="Loading your drop">
          <Skeleton className="h-16 w-full" />
          <Skeleton className="mt-3 h-40 w-full" />
        </LoadingRegion>
      ) : today.isError ? (
        <ErrorState error={today.error} onRetry={() => void today.refetch()} />
      ) : !drop ? (
        <EmptyState
          title="No drop to order for"
          description="Your section has no break today, or your profile has no section yet."
        />
      ) : drop.phase !== "open" ? (
        <EmptyState
          title="Orders have closed for this drop"
          description="Rooms must be started before the cut-off."
        />
      ) : !connected ? (
        <Card className="space-y-2">
          <h2 className="text-lg text-ink">Connect Swiggy to host</h2>
          <p className="text-sm text-ink-2">
            The host places the order from their own Swiggy account. Friends can join a room without
            connecting Swiggy.
          </p>
          <Link to="/profile" className={linkButtonClass("primary")}>
            Connect in Profile
          </Link>
        </Card>
      ) : (
        <>
          <p className="text-sm text-ink-2">
            For the {formatClock(drop.break_start)} break. Pickup at {drop.pickup_point.name}.
          </p>
          <AddressPicker value={addressId} onChange={setAddressId} />
          {splitFrom ? (
            <Card className="space-y-1">
              <h2 className="text-lg text-ink">Restaurant</h2>
              <p className="text-ink">{restaurant?.name}</p>
              <p className="text-sm text-ink-2">
                Same restaurant as room {splitFrom}. Your items move here and you become the host.
              </p>
            </Card>
          ) : (
            <RestaurantSearch
              addressId={addressId}
              selectedId={restaurant?.id ?? null}
              onSelect={(r: RestaurantOut) => setRestaurant({ id: r.id, name: r.name })}
            />
          )}
          {restaurant && !splitFrom ? (
            <p className="text-sm text-ink">
              Selected: <strong>{restaurant.name}</strong>
            </p>
          ) : null}
          <CartReplaceAck checked={ack} onChange={setAck} />
          <InlineError error={err} override={apiErr ? ERROR_COPY[apiErr.slug] : undefined}>
            {apiErr?.slug === "already-hosting-in-drop" && apiErr.extraString("room_code") ? (
              <Link
                className="font-semibold text-brand-text underline"
                to={`/r/${apiErr.extraString("room_code")}`}
              >
                Go to your room
              </Link>
            ) : null}
          </InlineError>
          <Button block disabled={!ready || create.isPending} onClick={submit}>
            {create.isPending ? "Creating..." : "Create room"}
          </Button>
        </>
      )}
    </div>
  );
}
