import { Sparkles, WifiOff } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link } from "react-router";
import { EmptyState } from "@/components/EmptyState";
import { ErrorState } from "@/components/ErrorState";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { Button, linkButtonClass } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { isApiError } from "@/lib/api";
import { useMe } from "../auth/hooks";
import { useCurrentPlan } from "./api";
import { ChatPanel } from "./ChatPanel";
import { PlanForm } from "./PlanForm";
import { PlanWeek } from "./PlanWeek";

function Shell({ children }: { children: ReactNode }) {
  return (
    <div className="space-y-4 p-4">
      <h1 className="pt-2 text-2xl text-ink">Budget Copilot</h1>
      <p className="text-sm text-ink-2">
        A week of meals within your budget and diet. It never orders for you.
      </p>
      {children}
    </div>
  );
}

export function CopilotPage() {
  const me = useMe();
  const current = useCurrentPlan();
  const [editing, setEditing] = useState(false);
  const [limitHit, setLimitHit] = useState(false);
  const [switchedOff, setSwitchedOff] = useState(false);

  const onError = (e: unknown) => {
    if (!isApiError(e)) return;
    if (e.slug === "copilot-turn-limit") setLimitHit(true);
    else if (e.slug === "not-found") setSwitchedOff(true);
    else if (e.slug === "plan-not-found") void current.refetch();
  };

  // With the feature flag off every copilot route is a plain 404.
  if (switchedOff || (isApiError(current.error) && current.error.status === 404))
    return (
      <Shell>
        <EmptyState
          icon={Sparkles}
          title="Copilot is not available"
          description="This feature is switched off for now. Campus Drop still works."
          action={
            <Link to="/drop" className={linkButtonClass("primary")}>
              Go to Drop
            </Link>
          }
        />
      </Shell>
    );
  if (current.isPending)
    return (
      <Shell>
        {current.fetchStatus === "paused" ? (
          <EmptyState
            icon={WifiOff}
            title="You are offline"
            description="Your plan will load when you reconnect."
          />
        ) : (
          <LoadingRegion label="Loading your plan">
            <Skeleton className="h-32 w-full" />
            <Skeleton className="mt-3 h-24 w-full" />
            <Skeleton className="mt-3 h-24 w-full" />
          </LoadingRegion>
        )}
      </Shell>
    );
  if (current.isError)
    return (
      <Shell>
        <ErrorState error={current.error} onRetry={() => void current.refetch()} />
      </Shell>
    );

  const plan = current.data.plan;
  const connected = me.data?.swiggy_connected ?? false;
  const turnsUsedUp = limitHit || plan?.turns_left_today === 0;
  const showForm = !plan || editing;

  return (
    <Shell>
      {turnsUsedUp ? (
        <p role="status" className="border border-line bg-brand-50 p-3 text-sm text-ink">
          You have used today&apos;s Copilot turns. They reset at midnight (IST).
        </p>
      ) : plan ? (
        <p className="text-sm text-ink-2">{plan.turns_left_today} Copilot turns left today.</p>
      ) : null}

      {!connected ? (
        <Card className="space-y-2">
          <h2 className="text-lg text-ink">Connect Swiggy to plan</h2>
          <p className="text-sm text-ink-2">
            The Copilot reads menus and your saved addresses from your Swiggy account.
          </p>
          <Link to="/profile" className={linkButtonClass("primary")}>
            Connect in Profile
          </Link>
        </Card>
      ) : showForm ? (
        <>
          {!plan ? (
            <p className="text-sm text-ink">No plan yet. Set a budget to build your first week.</p>
          ) : null}
          <PlanForm
            initialDiet={me.data?.diet_preferences ?? []}
            disabled={turnsUsedUp}
            onCreated={() => setEditing(false)}
            onError={onError}
          />
          {plan ? (
            <Button variant="ghost" block onClick={() => setEditing(false)}>
              Keep my current plan
            </Button>
          ) : null}
        </>
      ) : (
        <Button variant="secondary" block onClick={() => setEditing(true)}>
          Plan again
        </Button>
      )}

      {plan ? <PlanWeek plan={plan} turnsUsedUp={turnsUsedUp} onError={onError} /> : null}
      {connected ? (
        <ChatPanel
          planId={plan?.id}
          turnsUsedUp={turnsUsedUp}
          onUseForm={() => setEditing(true)}
          onError={onError}
        />
      ) : null}
    </Shell>
  );
}
