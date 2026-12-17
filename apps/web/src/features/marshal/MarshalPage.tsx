import { linkButtonClass } from "@/components/ui/button";
import { ShieldAlert } from "lucide-react";
import { Link } from "react-router";
import { EmptyState } from "@/components/EmptyState";
import { ErrorState } from "@/components/ErrorState";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { useMe } from "../auth/hooks";
import { useMarshalQueue } from "../drop/api";
import { HandoverPad } from "./HandoverPad";
import { QueueList } from "./QueueList";

/** Role-gated in the UI for clarity; the API enforces the role. */
export function MarshalPage() {
  const me = useMe();
  const allowed = me.data?.roles.some((r) => r === "marshal" || r === "admin") ?? false;
  const queue = useMarshalQueue();
  if (me.isPending)
    return (
      <LoadingRegion label="Loading">
        <Skeleton className="m-4 h-24" />
      </LoadingRegion>
    );
  if (me.isError) return <ErrorState error={me.error} onRetry={() => void me.refetch()} />;
  if (!allowed)
    return (
      <EmptyState
        icon={ShieldAlert}
        title="Marshals only"
        description="This console is for pickup-point marshals. Ask an admin to give you the role."
        action={
          <Link to="/drop" className={linkButtonClass("secondary")}>
            Back to Drop
          </Link>
        }
      />
    );
  return (
    <div className="space-y-5 p-4">
      <h1 className="pt-2 text-2xl text-ink">Marshal console</h1>
      <Link
        className="inline-flex min-h-11 items-center font-semibold text-brand-text underline"
        to="/fest/queue"
      >
        Fest pre-order queue
      </Link>
      <HandoverPad dropId={queue.data?.drop?.id ?? null} />
      <QueueList />
    </div>
  );
}
