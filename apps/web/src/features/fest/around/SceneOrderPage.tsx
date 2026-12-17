import { ExternalLink } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { useParams } from "react-router";
import { InlineError } from "@/components/InlineError";
import { Money } from "@/components/Money";
import { PoweredBySwiggy } from "@/components/PoweredBySwiggy";
import { Button, linkButtonClass } from "@/components/ui/button";
import type { ScenesOrderOut } from "@/lib/api";
import { useCountdown } from "@/lib/hooks";
import { safeHttpUrl } from "../../drop/domain";
import { useSceneOrder, useScenePayment } from "../api";
import { BOOKING_STATUS, UNKNOWN_BOOKING_COPY } from "../domain";
import { PageHeader } from "../PageHeader";
import { QueryView } from "../QueryView";

export function SceneOrderPage() {
  const { id = "" } = useParams();
  const order = useSceneOrder(id);
  return (
    <div className="space-y-4 p-4">
      <PageHeader title="Event booking" back="/fest/bookings" />
      <QueryView query={order} label="Loading your booking">
        {(data) => <Booking order={data} />}
      </QueryView>
    </div>
  );
}

function Booking({ order }: { order: ScenesOrderOut }) {
  const live = order.status === "pending_payment";
  const status = useScenePayment(order.order_ref, live);
  const [cooldown, startCooldown] = useCountdown(0);
  const payment = live ? (status.data?.payment ?? order.payment) : order.payment;
  const pending = live && payment?.state === "pending";
  const url = safeHttpUrl(payment?.bridge_url ?? null);
  const qr = payment?.upi_qr_value?.startsWith("upi://") ? payment.upi_qr_value : null;
  return (
    <section className="space-y-3 border border-line bg-card p-4">
      <PoweredBySwiggy compact />
      <h2 className="text-lg text-ink">{order.event_title}</h2>
      <p className="text-sm text-ink-2">
        {order.show_time_ist} · {order.guest_count} {order.guest_count === 1 ? "ticket" : "tickets"}{" "}
        · {order.amount_paise ? <Money paise={order.amount_paise} /> : "Free"}
      </p>
      <p role="status" data-testid="booking-status" className="text-xl font-bold text-ink">
        {BOOKING_STATUS[order.status]}
      </p>
      {order.status === "unknown" ? (
        <p className="text-sm text-ink">{UNKNOWN_BOOKING_COPY}</p>
      ) : null}
      {payment && order.status !== "confirmed" ? (
        <p className="text-sm text-ink">{payment.message}</p>
      ) : null}
      {pending && qr ? (
        <div className="space-y-2 text-center">
          <div className="flex justify-center bg-white">
            <QRCodeSVG value={qr} size={224} marginSize={4} title="UPI payment QR code" />
          </div>
          <p className="text-sm text-ink">Scan with any UPI app</p>
          <a className={linkButtonClass("secondary", true)} href={qr}>
            Open a UPI app on this phone
          </a>
        </div>
      ) : null}
      {pending && url ? (
        <a
          href={url}
          target="_blank"
          rel="noopener noreferrer"
          className={linkButtonClass("primary", true)}
        >
          Open the payment page
          <ExternalLink aria-hidden="true" className="size-4" />
          <span className="sr-only">(opens in a new tab)</span>
        </a>
      ) : null}
      {pending && !qr && !url ? (
        <p className="font-medium text-ink">Open the Swiggy app to pay.</p>
      ) : null}
      {pending ? (
        <p className="text-sm text-ink-2">We check every few seconds. Don't pay twice.</p>
      ) : null}
      {live && payment?.state === "unresolved" ? (
        <Button
          variant="secondary"
          disabled={cooldown > 0 || status.isFetching}
          onClick={() => {
            startCooldown(30);
            void status.refetch();
          }}
        >
          {cooldown > 0 ? `Check again in ${cooldown}s` : "Check again"}
        </Button>
      ) : null}
      {status.isError ? (
        <InlineError error={status.error} override="Can't check the payment right now." />
      ) : null}
    </section>
  );
}
