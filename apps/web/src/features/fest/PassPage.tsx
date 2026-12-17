import { Ticket } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { Link } from "react-router";
import { EmptyState } from "@/components/EmptyState";
import { linkButtonClass } from "@/components/ui/button";
import type { PassOut } from "@/lib/api";
import { formatDateTimeIST } from "@/lib/format";
import { usePasses } from "./api";
import { PageHeader } from "./PageHeader";
import { QueryView } from "./QueryView";

export function PassPage() {
  const passes = usePasses();
  return (
    <div className="space-y-4 p-4">
      <PageHeader title="Your pass" />
      <QueryView query={passes} label="Loading your pass">
        {({ passes: list }) =>
          list.length === 0 ? (
            <EmptyState
              icon={Ticket}
              title="No pass yet"
              description="Register on the fest page to get your QR pass."
              action={
                <Link className={linkButtonClass("primary")} to="/fest">
                  Go to the fest page
                </Link>
              }
            />
          ) : (
            list.map((p) => <PassCard key={p.id} pass={p} />)
          )
        }
      </QueryView>
    </div>
  );
}

export function PassCard({ pass }: { pass: PassOut }) {
  return (
    <article className="space-y-3 border border-line bg-card p-4 text-center">
      <h2 className="text-lg text-ink">{pass.event_name}</h2>
      {pass.revoked ? (
        <p role="alert" className="font-semibold text-danger-text">
          This pass has been revoked.
        </p>
      ) : (
        <div className="flex justify-center bg-white">
          <QRCodeSVG
            value={pass.qr_payload}
            level="M"
            size={264}
            marginSize={4}
            title="Your fest pass QR code"
          />
        </div>
      )}
      <p className="font-semibold text-ink">{pass.holder_name}</p>
      <p className="text-sm text-ink-2">Code if the camera can't read it</p>
      <p data-testid="short-code" className="font-mono text-2xl font-bold tracking-widest text-ink">
        {pass.short_code}
      </p>
      <p className="text-sm text-ink-2">
        Valid {formatDateTimeIST(pass.valid_from)} to {formatDateTimeIST(pass.valid_until)}
      </p>
      {pass.checked_in_at ? (
        <p className="text-sm font-semibold text-success-text">
          Checked in {formatDateTimeIST(pass.checked_in_at)}
        </p>
      ) : null}
    </article>
  );
}
