import { useState } from "react";
import { Link } from "react-router";
import { Money } from "@/components/Money";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button, buttonVariants, linkButtonClass } from "@/components/ui/button";
import type { RoomState } from "@/lib/api";
import { useOnline } from "@/lib/hooks";
import { useLockRoom, useSavingLines } from "../api";
import { HOST_CHECKOUT } from "../domain";

/** Fixed bottom bar: the room total (server estimate) and the next step for this person. */
export function StickyCartBar({ room }: { room: RoomState }) {
  const online = useOnline();
  const lock = useLockRoom(room.code);
  // Locking while a change is still saving would get that change refused.
  const saving = useSavingLines(room.code);
  const [confirming, setConfirming] = useState(false);
  const mine = room.members.find((m) => m.member_id === room.me.member_id);
  const empty = room.lines.length === 0;

  let action: React.ReactNode = null;
  if (room.status === "DRAFT" && room.me.is_host) {
    action = (
      <Button
        disabled={empty || saving || !online || lock.isPending}
        onClick={() => setConfirming(true)}
      >
        Lock room
      </Button>
    );
  } else if (room.status === "DRAFT") {
    action = <p className="text-sm text-ink-2">The host locks the room.</p>;
  } else if (HOST_CHECKOUT.includes(room.status) && room.me.is_host) {
    action = (
      <Link to={`/r/${room.code}/checkout`} className={linkButtonClass("primary")}>
        Review and pay
      </Link>
    );
  } else if (room.current_order_id) {
    action = (
      <Link to={`/orders/${room.current_order_id}`} className={linkButtonClass("primary")}>
        View order
      </Link>
    );
  }

  return (
    <div
      data-testid="sticky-cart-bar"
      className="fixed inset-x-0 bottom-0 z-30 mx-auto flex w-full max-w-[var(--column)] items-center justify-between gap-3 border-t border-line bg-card px-4 pb-[max(0.75rem,env(safe-area-inset-bottom))] pt-3"
    >
      <div>
        <p className="text-xs text-ink-2">Room total (menu prices)</p>
        <p className="text-lg font-bold text-ink">
          <Money paise={room.estimate.items_total_paise} />
        </p>
        <p className="text-xs text-ink-2">
          You: <Money paise={mine?.items_subtotal_paise ?? 0} />
        </p>
      </div>
      {action}
      <AlertDialog open={confirming} onOpenChange={setConfirming}>
        <AlertDialogContent>
          <AlertDialogTitle>Lock this room?</AlertDialogTitle>
          <AlertDialogDescription>
            Nobody can change items after this. You will then sync the cart to your Swiggy account
            and pay.
          </AlertDialogDescription>
          <div className="mt-4 flex flex-wrap justify-end gap-2">
            <AlertDialogCancel className={buttonVariants({ variant: "secondary" })}>
              Keep open
            </AlertDialogCancel>
            <AlertDialogAction
              className={buttonVariants({ variant: "primary" })}
              onClick={() => lock.mutate()}
            >
              Lock room
            </AlertDialogAction>
          </div>
        </AlertDialogContent>
      </AlertDialog>
      {lock.isError ? (
        <p role="alert" className="absolute -top-8 left-4 bg-card px-2 text-sm text-danger-text">
          {lock.error instanceof Error ? lock.error.message : "Could not lock the room."}
        </p>
      ) : null}
    </div>
  );
}
