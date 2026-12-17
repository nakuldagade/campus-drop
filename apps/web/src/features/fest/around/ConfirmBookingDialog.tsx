import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRef, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { InlineError } from "@/components/InlineError";
import { PoweredBySwiggy } from "@/components/PoweredBySwiggy";
import {
  AlertDialog,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button, linkButtonClass } from "@/components/ui/button";
import { isApiError } from "@/lib/api";
import { formatTimeIST } from "@/lib/format";
import { useNow, useOnline } from "@/lib/hooks";
import { newIdempotencyKey } from "../../drop/domain";
import { festKeys } from "../api";
import { festErrorCopy, UNKNOWN_BOOKING_COPY } from "../domain";

/**
 * The only place a table or event is booked from. The signed token is sent at most once: the
 * button disables on the first tap and there is no resend, whatever the outcome.
 */
export function ConfirmBookingDialog<T>({
  title,
  description,
  details,
  expiresAt,
  confirmLabel,
  send,
  onDone,
  result,
  statusLink,
  onClose,
}: {
  title: string;
  description: string;
  details: ReactNode;
  expiresAt: string;
  confirmLabel: string;
  send: (idempotencyKey: string) => Promise<T>;
  onDone?: (out: T) => void;
  /** What to show instead of the review once the server has answered. */
  result?: (out: T) => ReactNode;
  statusLink: string;
  onClose: () => void;
}) {
  const [key] = useState(newIdempotencyKey);
  const sent = useRef(false);
  const [submitted, setSubmitted] = useState(false);
  const qc = useQueryClient();
  const book = useMutation({
    networkMode: "always", // never paused and replayed later
    retry: false,
    mutationFn: () => send(key),
    onSettled: () => void qc.invalidateQueries({ queryKey: festKeys.bookings }),
  });
  const online = useOnline();
  const now = useNow(1000);
  const expired = Date.parse(expiresAt) <= now;
  const err = isApiError(book.error) ? book.error : null;
  const definite = err !== null && err.status >= 400 && err.status < 500;
  const ambiguous = book.isError && !definite;
  const answered = book.data !== undefined;
  const checkStatus = ambiguous || Boolean(err?.is("already-booked", "booking-in-progress"));

  function confirm() {
    if (sent.current) return;
    sent.current = true;
    setSubmitted(true);
    book.mutate(undefined, { onSuccess: (out) => onDone?.(out) });
  }

  return (
    <AlertDialog open onOpenChange={(o) => (!o && !book.isPending ? onClose() : undefined)}>
      <AlertDialogContent className="max-h-[88dvh] overflow-y-auto">
        <AlertDialogTitle>{title}</AlertDialogTitle>
        <AlertDialogDescription>{description}</AlertDialogDescription>
        <div className="mt-3 space-y-3">
          <PoweredBySwiggy compact />
          {answered && result ? result(book.data as T) : details}
          {!submitted ? (
            <p className="text-xs text-ink-2">
              {expired
                ? "This review has expired."
                : `Review valid until ${formatTimeIST(expiresAt)}.`}
            </p>
          ) : null}
          <InlineError error={definite ? err : null} override={festErrorCopy(err)} />
          {ambiguous ? (
            <div role="alert" className="space-y-2 border border-ink/30 bg-brand-50 p-3 text-sm">
              <p className="font-semibold text-ink">We couldn't confirm your booking.</p>
              <p className="text-ink-2">{UNKNOWN_BOOKING_COPY}</p>
            </div>
          ) : null}
          <div className="flex flex-wrap justify-end gap-2">
            <Button variant="secondary" disabled={book.isPending} onClick={onClose}>
              {submitted || expired ? "Close" : "Back"}
            </Button>
            {checkStatus ? (
              <Link className={linkButtonClass("primary")} to={statusLink}>
                Check status
              </Link>
            ) : !answered && !definite ? (
              <Button disabled={submitted || expired || !online} onClick={confirm}>
                {book.isPending ? "Booking..." : confirmLabel}
              </Button>
            ) : null}
          </div>
          {!online && !submitted ? (
            <p className="text-sm text-danger-text">You're offline. Reconnect to book.</p>
          ) : null}
        </div>
      </AlertDialogContent>
    </AlertDialog>
  );
}
