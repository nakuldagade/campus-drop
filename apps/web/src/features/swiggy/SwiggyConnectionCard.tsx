import { CheckCircle2, Link2, Unplug } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ErrorState } from "@/components/ErrorState";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { PoweredBySwiggy } from "@/components/PoweredBySwiggy";
import { isApiError } from "@/lib/api";
import { formatDateTimeIST } from "@/lib/format";
import { useConnectSwiggy, useDisconnectSwiggy, useSwiggyStatus } from "./hooks";

export function SwiggyConnectionCard() {
  const status = useSwiggyStatus();
  const connect = useConnectSwiggy();
  const disconnect = useDisconnectSwiggy();
  const [confirming, setConfirming] = useState(false);

  const mutationError = connect.error ?? disconnect.error;

  return (
    <Card aria-labelledby="swiggy-card-title" role="region" className="space-y-3">
      <div className="flex items-start justify-between gap-3">
        <h2 id="swiggy-card-title" className="text-lg text-ink">
          Swiggy connection
        </h2>
        <PoweredBySwiggy compact />
      </div>

      {status.isPending ? (
        <LoadingRegion label="Loading Swiggy connection">
          <Skeleton className="h-5 w-2/3" />
          <Skeleton className="mt-3 h-11 w-full" />
        </LoadingRegion>
      ) : status.isError ? (
        <ErrorState error={status.error} onRetry={() => void status.refetch()} />
      ) : status.data.connected ? (
        <>
          <p className="flex items-center gap-2 font-semibold text-success-text">
            <CheckCircle2 aria-hidden="true" className="size-5" />
            Connected
          </p>
          {status.data.expires_at ? (
            <p className="text-sm text-ink-2">
              Session expires {formatDateTimeIST(status.data.expires_at)}. It refreshes
              automatically when you use it.
            </p>
          ) : null}
          <p className="text-sm text-ink-2">
            Needed only to host an order, use Copilot on live menus, or book. Joining a room does
            not need it.
          </p>
          <div className="flex flex-wrap gap-2">
            <Button
              variant="secondary"
              onClick={() => connect.mutate()}
              disabled={connect.isPending}
            >
              <Link2 aria-hidden="true" className="size-4" />
              Reconnect
            </Button>
            <Button
              variant="ghost"
              onClick={() => setConfirming(true)}
              disabled={disconnect.isPending}
            >
              <Unplug aria-hidden="true" className="size-4" />
              Disconnect
            </Button>
          </div>
          {confirming ? (
            <div role="group" aria-label="Confirm disconnect" className="rounded-input bg-bg p-3">
              <p className="mb-2 text-sm text-ink">
                Disconnect Swiggy? We will revoke access and delete the stored tokens.
              </p>
              <div className="flex gap-2">
                <Button
                  variant="danger"
                  disabled={disconnect.isPending}
                  onClick={() =>
                    disconnect.mutate(undefined, { onSettled: () => setConfirming(false) })
                  }
                >
                  {disconnect.isPending ? "Disconnecting…" : "Yes, disconnect"}
                </Button>
                <Button variant="ghost" onClick={() => setConfirming(false)}>
                  Cancel
                </Button>
              </div>
            </div>
          ) : null}
        </>
      ) : (
        <>
          <p className="font-semibold text-ink">Not connected</p>
          <p className="text-sm text-ink-2">
            Connect to host an order, use Copilot on live menus, or book tables. You will sign in on
            Swiggy and come back here.
          </p>
          <Button onClick={() => connect.mutate()} disabled={connect.isPending}>
            <Link2 aria-hidden="true" className="size-4" />
            {connect.isPending ? "Opening Swiggy…" : "Connect Swiggy"}
          </Button>
        </>
      )}

      {disconnect.isSuccess && !disconnect.data.upstream_revoked ? (
        <p role="status" className="text-sm text-ink-2">
          Disconnected here. We could not confirm revocation with Swiggy; you can also remove access
          from the Swiggy app.
        </p>
      ) : null}

      {mutationError ? (
        <p role="alert" className="text-sm font-medium text-danger-text">
          {isApiError(mutationError) && mutationError.slug === "rate-limited"
            ? `Too many tries. Wait ${mutationError.retryAfterSeconds ?? 60} s and retry.`
            : isApiError(mutationError) && mutationError.slug === "swiggy-upstream-error"
              ? "Swiggy is not reachable right now. Please try again in a few minutes."
              : "That did not work. Please try again."}
        </p>
      ) : null}
    </Card>
  );
}
