import { PoweredBySwiggy } from "@/components/PoweredBySwiggy";
import { Truck } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { EmptyState } from "@/components/EmptyState";
import { ErrorState } from "@/components/ErrorState";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { Button, linkButtonClass } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { formatClock, formatDateIST } from "@/lib/format";
import { useRoomsMine } from "./api";
import { STATUS_LABEL } from "./domain";

const CODE = /^[0-9A-HJKMNP-TV-Z]{6}$/;

function JoinByCode() {
  const nav = useNavigate();
  const [code, setCode] = useState("");
  const [err, setErr] = useState<string | undefined>();
  const go = (e: FormEvent) => {
    e.preventDefault();
    const c = code.trim().toUpperCase();
    if (!CODE.test(c)) return setErr("Room codes are 6 letters and numbers.");
    void nav(`/r/${c}`);
  };
  return (
    <form onSubmit={go} className="flex items-end gap-2" aria-label="Join a room">
      <div className="flex-1">
        <Field
          label="Have a room code?"
          value={code}
          onChange={(e) => {
            setCode(e.target.value);
            setErr(undefined);
          }}
          error={err}
          autoCapitalize="characters"
          autoComplete="off"
          maxLength={6}
        />
      </div>
      <Button type="submit" variant="secondary">
        Open
      </Button>
    </form>
  );
}

export function DropTab() {
  const mine = useRoomsMine();
  return (
    <div className="space-y-4 p-4">
      <h1 className="pt-2 text-2xl text-ink">Drop</h1>
      <Link to="/drop/new" className={linkButtonClass("primary", true)}>
        Start a room
      </Link>
      <JoinByCode />
      <h2 className="text-lg text-ink">My rooms</h2>
      {mine.isPending ? (
        <LoadingRegion label="Loading your rooms">
          <Skeleton className="h-20 w-full" />
          <Skeleton className="mt-2 h-20 w-full" />
        </LoadingRegion>
      ) : mine.isError ? (
        <ErrorState error={mine.error} onRetry={() => void mine.refetch()} />
      ) : mine.data.rooms.length === 0 ? (
        <EmptyState
          icon={Truck}
          title="No rooms yet"
          description="Start a room for your break, or open a friend's invite link."
        />
      ) : (
        <>
          <PoweredBySwiggy compact />
          <ul className="space-y-2" aria-label="My rooms">
            {mine.data.rooms.map((r) => (
              <li key={r.code}>
                <Card className="space-y-1">
                  <div className="flex items-start justify-between gap-2">
                    <h3 className="text-base text-ink">{r.restaurant_name}</h3>
                    <span className="border border-ink/40 px-2 py-0.5 text-xs font-semibold text-ink">
                      {STATUS_LABEL[r.status]}
                    </span>
                  </div>
                  <p className="text-sm text-ink-2">
                    {r.is_host ? "You host" : "You joined"} · break{" "}
                    {formatClock(r.drop.break_start)} ·{" "}
                    {formatDateIST(`${r.drop.date}T12:00:00+05:30`)}
                  </p>
                  <div className="flex flex-wrap gap-2 pt-1">
                    <Link to={`/r/${r.code}`} className={linkButtonClass("secondary")}>
                      Open room
                    </Link>
                    {r.current_order_id ? (
                      <Link
                        to={`/orders/${r.current_order_id}`}
                        className={linkButtonClass("ghost")}
                      >
                        View order
                      </Link>
                    ) : null}
                  </div>
                </Card>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
