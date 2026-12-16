import { Delete } from "lucide-react";
import { useState } from "react";
import { InlineError } from "@/components/InlineError";
import { Button } from "@/components/ui/button";
import { isApiError } from "@/lib/api";
import { useHandover } from "../drop/api";

const KEYS = ["1", "2", "3", "4", "5", "6", "7", "8", "9"] as const;

function errorCopy(e: unknown): string | undefined {
  if (!isApiError(e)) return undefined;
  switch (e.slug) {
    case "pickup-code-invalid": {
      const left = e.extraNumber("attempts_remaining");
      return `No active order matches that code.${left !== undefined ? ` ${left} attempts left.` : ""}`;
    }
    case "pickup-attempts-exceeded": {
      const s = e.extraNumber("retry_after_seconds") ?? e.retryAfterSeconds;
      return `Too many wrong codes. Try again${s ? ` in ${Math.ceil(s / 60)} min` : " later"}.`;
    }
    case "already-handed-over":
      return "That order was already handed over.";
    default:
      return undefined;
  }
}

/** Big-key number pad: 4 digits, then Hand over. Never shows or logs codes after submit. */
export function HandoverPad({ dropId }: { dropId: string | null }) {
  const [code, setCode] = useState("");
  const handover = useHandover();
  const press = (d: string) => {
    handover.reset();
    setCode((c) => (c.length < 4 ? c + d : c));
  };
  const submit = () => {
    if (!dropId || code.length !== 4) return;
    handover.mutate({ dropId, code }, { onSettled: () => setCode("") });
  };
  const key = "min-h-14 text-2xl";
  const done = handover.data;
  return (
    <section aria-labelledby="pad-title" className="space-y-3">
      <h2 id="pad-title" className="text-lg text-ink">
        Hand over
      </h2>
      <p
        role="status"
        aria-label={`Code entered: ${code.length} of 4 digits`}
        data-testid="pad-display"
        className="flex h-16 items-center justify-center border border-ink/50 bg-card text-4xl font-bold tracking-[0.4em] text-ink"
      >
        {code.padEnd(4, "•")}
      </p>
      <div className="grid grid-cols-3 gap-2" role="group" aria-label="Number pad">
        {KEYS.map((k) => (
          <Button key={k} variant="secondary" className={key} onClick={() => press(k)}>
            {k}
          </Button>
        ))}
        <Button variant="ghost" className={key} aria-label="Clear" onClick={() => setCode("")}>
          C
        </Button>
        <Button variant="secondary" className={key} onClick={() => press("0")}>
          0
        </Button>
        <Button
          variant="ghost"
          className={key}
          aria-label="Delete last digit"
          onClick={() => setCode((c) => c.slice(0, -1))}
        >
          <Delete aria-hidden="true" className="size-6" />
        </Button>
      </div>
      <Button
        block
        className="min-h-14 text-lg"
        disabled={!dropId || code.length !== 4 || handover.isPending}
        onClick={submit}
      >
        {handover.isPending ? "Checking..." : "Hand over"}
      </Button>
      {!dropId ? <p className="text-sm text-ink-2">No active drop to hand over for.</p> : null}
      <InlineError error={handover.error} override={errorCopy(handover.error)} />
      {done ? (
        <div
          role="status"
          data-testid="handover-ok"
          className="border border-success-text/40 bg-success/10 p-3"
        >
          <p className="font-semibold text-ink">Handed over to {done.host_first_name}'s group</p>
          <p className="text-sm text-ink-2">
            Order {done.short_ref} · {done.item_count} {done.item_count === 1 ? "item" : "items"}
          </p>
        </div>
      ) : null}
    </section>
  );
}
