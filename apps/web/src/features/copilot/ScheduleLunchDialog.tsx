import { PoweredBySwiggy } from "@/components/PoweredBySwiggy";
import { useRef, useState } from "react";
import { Link } from "react-router";
import { InlineError } from "@/components/InlineError";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button, buttonVariants } from "@/components/ui/button";
import { isApiError } from "@/lib/api";
import type { PlanItemOut, ScheduleIn } from "@/lib/api";
import { useOnline } from "@/lib/hooks";
import { CartReplaceAck } from "../drop/CreateRoom/CartReplaceAck";
import { newIdempotencyKey } from "../drop/domain";
import { useScheduleLunch } from "./api";
import { DAY_NAMES, errorCopy } from "./domain";

/** Adds a lunch to a drop room. It never orders; the ack is asked only when a room is created. */
export function ScheduleLunchDialog({ planId, item }: { planId: string; item: PlanItemOut }) {
  const [open, setOpen] = useState(false);
  const [needsAck, setNeedsAck] = useState(false);
  const [ack, setAck] = useState(false);
  const schedule = useScheduleLunch(planId);
  const online = useOnline();
  const keyRef = useRef<{ sig: string; key: string } | null>(null);
  const day = DAY_NAMES[item.day]!;

  function submit() {
    const body: ScheduleIn = {
      item_id: item.id,
      mode: "auto",
      ...(needsAck ? { replace_swiggy_cart_ack: true } : {}),
    };
    const sig = JSON.stringify(body);
    // One Idempotency-Key per distinct request, so a retry of the same body replays.
    if (keyRef.current?.sig !== sig) keyRef.current = { sig, key: newIdempotencyKey() };
    schedule.mutate(
      { body, key: keyRef.current.key },
      {
        onError: (e) => {
          if (isApiError(e) && e.slug === "cart-replace-ack-required") setNeedsAck(true);
        },
      },
    );
  }

  const err =
    isApiError(schedule.error) && schedule.error.slug === "cart-replace-ack-required"
      ? null
      : schedule.error;
  const roomCode = isApiError(err) ? err.extraString("room_code") : undefined;

  return (
    <AlertDialog
      open={open}
      onOpenChange={(o) => {
        setOpen(o);
        if (!o) {
          schedule.reset();
          setNeedsAck(false);
          setAck(false);
        }
      }}
    >
      <AlertDialogTrigger className={buttonVariants({ variant: "primary", block: true })}>
        Add {day} lunch to my drop
      </AlertDialogTrigger>
      <AlertDialogContent className="max-h-[85dvh] overflow-y-auto">
        <AlertDialogTitle>Add {day} lunch to a drop?</AlertDialogTitle>
        <AlertDialogDescription>
          {item.name} from {item.restaurant.name} goes into your section&apos;s drop room. Nothing
          is ordered now. You confirm and pay at cut-off.
        </AlertDialogDescription>
        <div className="mt-3 space-y-3">
          <PoweredBySwiggy compact />
          {needsAck ? (
            <>
              <p className="text-sm text-ink">
                There is no room to join, so you will host a new one.
              </p>
              <CartReplaceAck id={`ack-${item.id}`} checked={ack} onChange={setAck} />
            </>
          ) : null}
          <InlineError error={err} override={errorCopy(err)}>
            {roomCode ? (
              <Link className="font-semibold text-brand-text underline" to={`/r/${roomCode}`}>
                Go to your room
              </Link>
            ) : null}
          </InlineError>
          <div className="flex flex-wrap justify-end gap-2">
            <AlertDialogCancel className={buttonVariants({ variant: "secondary" })}>
              Not now
            </AlertDialogCancel>
            <Button disabled={!online || schedule.isPending || (needsAck && !ack)} onClick={submit}>
              {schedule.isPending ? "Adding..." : needsAck ? "Create room and add" : "Add to drop"}
            </Button>
          </div>
        </div>
      </AlertDialogContent>
    </AlertDialog>
  );
}
