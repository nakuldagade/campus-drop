import { PoweredBySwiggy } from "@/components/PoweredBySwiggy";
import { ArrowLeft } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { EmptyState } from "@/components/EmptyState";
import { ErrorState } from "@/components/ErrorState";
import { InlineError } from "@/components/InlineError";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button, buttonVariants, linkButtonClass } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { isApiError } from "@/lib/api";
import type { RoomPreview, RoomState } from "@/lib/api";
import { formatClock, formatTimeIST } from "@/lib/format";
import { useOnline } from "@/lib/hooks";
import { useCancelRoom, useJoinRoom, useLineEditor, useRoomPreview, useRoomState } from "../api";
import { STATUS_LABEL } from "../domain";
import { CapMeter } from "./CapMeter";
import { InvitePanel } from "./InvitePanel";
import { LockedBanner } from "./LockedBanner";
import { MemberLines } from "./MemberLines";
import { MenuList } from "./MenuList";
import { SplitRoomDialog } from "./SplitRoomDialog";
import { StickyCartBar } from "./StickyCartBar";

function Skel() {
  return (
    <LoadingRegion label="Loading the room">
      <div className="space-y-3 p-4">
        <Skeleton className="h-8 w-2/3" />
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-40 w-full" />
      </div>
    </LoadingRegion>
  );
}

function JoinCard({ preview, code }: { preview: RoomPreview; code: string }) {
  const join = useJoinRoom(code);
  const err = isApiError(join.error) ? join.error : null;
  return (
    <div className="space-y-4 p-4">
      <h1 className="pt-2 text-2xl text-ink">Join {preview.host_display_name}'s room</h1>
      <Card className="space-y-1">
        <p className="text-lg font-semibold text-ink">{preview.restaurant.name}</p>
        <p className="text-sm text-ink-2">
          Break {formatClock(preview.drop.break_start)} · pickup at {preview.drop.pickup_point.name}
        </p>
        <p className="text-sm text-ink-2">
          {preview.member_count} {preview.member_count === 1 ? "person" : "people"} so far ·{" "}
          {STATUS_LABEL[preview.status]}
        </p>
        <p className="text-sm text-ink-2">
          You do not need a Swiggy account to join and add items.
        </p>
        <PoweredBySwiggy compact />
      </Card>
      {preview.joinable ? (
        <Button block disabled={join.isPending} onClick={() => join.mutate()}>
          {join.isPending ? "Joining..." : "Join room"}
        </Button>
      ) : (
        <EmptyState
          title="This room is not taking new people"
          description="It was locked, cancelled, or the cut-off has passed."
        />
      )}
      <InlineError error={join.error}>
        {err?.slug === "profile-incomplete" ? (
          <Link to="/profile" className="font-semibold text-brand-text underline">
            Go to Profile
          </Link>
        ) : null}
      </InlineError>
    </div>
  );
}

function RoomView({ initial }: { initial: RoomState }) {
  const code = initial.code;
  const live = useRoomState(code);
  const room = live.data ?? initial;
  const editable = room.status === "DRAFT";
  const online = useOnline();
  const editor = useLineEditor(code, room);
  const cancel = useCancelRoom(code);
  const [splitOpen, setSplitOpen] = useState(false);
  const [cancelOpen, setCancelOpen] = useState(false);

  const capErr =
    isApiError(editor.error) && editor.error.slug === "cart-cap-exceeded" ? editor.error : null;
  const capTotal = capErr?.extraNumber("total_paise");
  const capPaise = capErr?.extraNumber("cap_paise") ?? room.estimate.cap_paise;
  const canSplit = !room.me.is_host && editable;
  const otherErr = capErr ? null : editor.error;

  return (
    <div className="space-y-4 p-4 pb-32">
      <Link
        to="/drop"
        className="inline-flex min-h-11 items-center gap-1 text-sm font-semibold text-ink"
      >
        <ArrowLeft aria-hidden="true" className="size-4" />
        My rooms
      </Link>
      <div>
        <h1 className="text-2xl text-ink">{room.restaurant.name}</h1>
        <p className="text-sm text-ink-2">
          Hosted by {room.host.display_name} · {STATUS_LABEL[room.status]} · break{" "}
          {formatClock(room.drop.break_start)} · pickup at {room.drop.pickup_point.name}
        </p>
        {editable ? (
          <p className="text-sm text-ink-2">Room locks at {formatTimeIST(room.drop.cutoff_at)}.</p>
        ) : null}
      </div>

      {live.isError ? (
        <InlineError
          error={live.error}
          override="Can't refresh the room right now. We'll keep trying."
        />
      ) : null}
      <LockedBanner status={room.status} />
      {room.current_order_id ? (
        <Link to={`/orders/${room.current_order_id}`} className={linkButtonClass("primary", true)}>
          View order
        </Link>
      ) : null}

      <Card className="space-y-3">
        <h2 className="text-lg text-ink">Cart limit</h2>
        <CapMeter
          itemsTotalPaise={room.estimate.items_total_paise}
          rejectedTotalPaise={capTotal}
          capPaise={capPaise}
          ratioBp={room.estimate.cap_ratio_bp}
          onSplit={canSplit ? () => setSplitOpen(true) : undefined}
        />
        {capErr && !canSplit ? (
          <p className="text-sm text-ink-2">The host can't split. Remove something to continue.</p>
        ) : null}
      </Card>
      <InlineError
        error={otherErr}
        override={
          isApiError(otherErr) && otherErr.slug === "version-conflict"
            ? "Someone just changed the room, please check your items."
            : undefined
        }
      />

      <MemberLines room={room} />

      {editable ? (
        <MenuList
          code={code}
          qtyOf={editor.qty}
          onChange={editor.setQty}
          disabled={!online || !editable}
        />
      ) : null}

      {editable ? <InvitePanel code={code} invitePath={room.invite_path} /> : null}

      {room.me.is_host &&
      ["DRAFT", "LOCKED", "SYNCED", "AWAITING_CONFIRM", "CART_CHANGED", "FAILED"].includes(
        room.status,
      ) ? (
        <div className="space-y-2">
          <Button variant="ghost" onClick={() => setCancelOpen(true)}>
            Cancel room
          </Button>
          <InlineError error={cancel.error} />
        </div>
      ) : null}

      <SplitRoomDialog room={room} open={splitOpen} onOpenChange={setSplitOpen} />
      <AlertDialog open={cancelOpen} onOpenChange={setCancelOpen}>
        <AlertDialogContent>
          <AlertDialogTitle>Cancel this room?</AlertDialogTitle>
          <AlertDialogDescription>
            Everyone's items are dropped and nothing is ordered.
          </AlertDialogDescription>
          <div className="mt-4 flex flex-wrap justify-end gap-2">
            <AlertDialogCancel className={buttonVariants({ variant: "secondary" })}>
              Keep room
            </AlertDialogCancel>
            <AlertDialogAction
              className={buttonVariants({ variant: "danger" })}
              onClick={() => cancel.mutate()}
            >
              Cancel room
            </AlertDialogAction>
          </div>
        </AlertDialogContent>
      </AlertDialog>
      <StickyCartBar room={room} />
    </div>
  );
}

export function RoomPage() {
  const { code = "" } = useParams();
  const preview = useRoomPreview(code.trim().toUpperCase());
  if (preview.isPending) return <Skel />;
  if (preview.isError) {
    if (isApiError(preview.error) && preview.error.slug === "not-found")
      return (
        <EmptyState
          title="Room not found"
          description="Check the code or ask your friend for a new link."
          action={
            <Link to="/drop" className={linkButtonClass("secondary")}>
              Back to Drop
            </Link>
          }
        />
      );
    return (
      <div>
        <ErrorState error={preview.error} onRetry={() => void preview.refetch()} />
        <p className="px-4">
          <Link to="/drop" className={linkButtonClass("secondary")}>
            Back to Drop
          </Link>
        </p>
      </div>
    );
  }
  const { preview: p, state } = preview.data;
  return state ? <RoomView initial={state} /> : <JoinCard preview={p} code={p.code} />;
}
