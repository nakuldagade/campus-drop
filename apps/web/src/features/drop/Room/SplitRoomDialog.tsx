import { useNavigate } from "react-router";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { buttonVariants } from "@/components/ui/button";
import type { RoomState } from "@/lib/api";

/** Moves the caller's items into a second room with a second host (same restaurant). */
export function SplitRoomDialog({
  room,
  open,
  onOpenChange,
}: {
  room: RoomState;
  open: boolean;
  onOpenChange: (o: boolean) => void;
}) {
  const nav = useNavigate();
  const go = () => {
    const q = new URLSearchParams({
      split_from: room.code,
      restaurant: room.restaurant.id,
      name: room.restaurant.name,
    });
    void nav(`/drop/new?${q.toString()}`);
  };
  return (
    <AlertDialog open={open} onOpenChange={onOpenChange}>
      <AlertDialogContent>
        <AlertDialogTitle>Split into a second room?</AlertDialogTitle>
        <AlertDialogDescription>
          This room is at the ₹1,000 limit. You will pick a saved Swiggy address and become the host
          of a new room at {room.restaurant.name}. Your items move there.
        </AlertDialogDescription>
        <div className="mt-4 flex flex-wrap justify-end gap-2">
          <AlertDialogCancel className={buttonVariants({ variant: "secondary" })}>
            Not now
          </AlertDialogCancel>
          <AlertDialogAction className={buttonVariants({ variant: "primary" })} onClick={go}>
            Start second room
          </AlertDialogAction>
        </div>
      </AlertDialogContent>
    </AlertDialog>
  );
}
