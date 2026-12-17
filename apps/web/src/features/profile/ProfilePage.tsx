import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { ErrorState } from "@/components/ErrorState";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { ME_KEY, useMe } from "../auth/hooks";
import { reasonCopy, SWIGGY_STATUS_KEY } from "../swiggy/hooks";
import { SwiggyConnectionCard } from "../swiggy/SwiggyConnectionCard";
import { DataControls } from "./DataControls";
import { ProfileForm } from "./ProfileForm";

type Outcome = { kind: "connected" } | { kind: "error"; reason: string | null };

/** Reads the OAuth callback return (?swiggy=connected | error&reason=…), then cleans the URL. */
function useSwiggyReturn(): Outcome | null {
  const [params, setParams] = useSearchParams();
  const qc = useQueryClient();
  const [outcome] = useState<Outcome | null>(() => {
    const s = params.get("swiggy");
    if (s === "connected") return { kind: "connected" };
    if (s === "error") return { kind: "error", reason: params.get("reason") };
    return null;
  });
  useEffect(() => {
    if (!outcome) return;
    if (outcome.kind === "connected") {
      void qc.invalidateQueries({ queryKey: SWIGGY_STATUS_KEY });
      void qc.invalidateQueries({ queryKey: ME_KEY });
    }
    setParams({}, { replace: true });
  }, [outcome, qc, setParams]);
  return outcome;
}

export function ProfilePage() {
  const me = useMe();
  const outcome = useSwiggyReturn();

  return (
    <div className="space-y-4 p-4 pb-8">
      <h1 className="pt-2 text-2xl text-ink">Profile</h1>

      {outcome?.kind === "connected" ? (
        <p
          role="status"
          className="rounded-input bg-success/10 p-3 text-sm font-semibold text-success-text"
        >
          Swiggy connected.
        </p>
      ) : null}
      {outcome?.kind === "error" ? (
        <p
          role="alert"
          className="rounded-input bg-danger/10 p-3 text-sm font-medium text-danger-text"
        >
          {reasonCopy(outcome.reason)}
        </p>
      ) : null}

      {me.isPending ? (
        <LoadingRegion label="Loading your profile">
          <div className="space-y-3">
            <Skeleton className="h-48 w-full" />
            <Skeleton className="h-40 w-full" />
          </div>
        </LoadingRegion>
      ) : me.isError ? (
        <ErrorState error={me.error} onRetry={() => void me.refetch()} />
      ) : me.data ? (
        <>
          <ProfileForm me={me.data} key={me.data.id} />
          <SwiggyConnectionCard />
          <DataControls email={me.data.email} />
        </>
      ) : null}
    </div>
  );
}
