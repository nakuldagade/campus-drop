import { MapPin } from "lucide-react";
import { EmptyState } from "@/components/EmptyState";
import { ErrorState } from "@/components/ErrorState";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { Button } from "@/components/ui/button";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { isApiError } from "@/lib/api";
import { useAddresses } from "../api";

interface Props {
  value: string | null;
  onChange: (id: string) => void;
  /** Set both when a screen shows more than one picker. */
  label?: string;
  idPrefix?: string;
}

/** Saved Swiggy addresses only: we never create one. The host confirms the campus address. */
export function AddressPicker({
  value,
  onChange,
  label = "Delivery address",
  idPrefix = "addr",
}: Props) {
  const q = useAddresses();
  if (q.isPending)
    return (
      <LoadingRegion label="Loading your saved addresses">
        <Skeleton className="h-16 w-full" />
        <Skeleton className="mt-2 h-16 w-full" />
      </LoadingRegion>
    );
  if (q.isError) {
    const reauth =
      isApiError(q.error) && q.error.is("swiggy-not-connected", "swiggy-reauth-required");
    return (
      <ErrorState
        error={q.error}
        {...(reauth ? { message: "Connect Swiggy again in Profile to choose an address." } : {})}
        onRetry={() => void q.refetch()}
      />
    );
  }
  const { addresses, campus_hint } = q.data;
  if (addresses.length === 0)
    return (
      <EmptyState
        icon={MapPin}
        title="No saved Swiggy addresses"
        description="Save your campus address in the Swiggy app, then come back. Campus Drop cannot create addresses for you."
        action={
          <Button variant="secondary" disabled={q.isFetching} onClick={() => void q.refetch()}>
            Check again
          </Button>
        }
      />
    );
  return (
    <fieldset className="space-y-2">
      <legend className="text-sm font-bold text-ink">{label}</legend>
      <p className="text-sm text-ink-2">{campus_hint}</p>
      <RadioGroup
        value={value ?? ""}
        onValueChange={onChange}
        aria-label={idPrefix === "addr" ? "Saved Swiggy addresses" : label}
      >
        {addresses.map((a) => {
          const id = `${idPrefix}-${a.id}`;
          return (
            <label
              key={a.id}
              htmlFor={id}
              className="flex min-h-11 cursor-pointer items-start gap-3 border border-line bg-card p-3 has-[[data-state=checked]]:border-ink"
            >
              <RadioGroupItem id={id} value={a.id} className="mt-0.5" />
              <span className="space-y-0.5">
                <span className="block font-semibold text-ink">{a.label ?? "Saved address"}</span>
                <span className="block text-sm text-ink-2">{a.summary}</span>
                <span className="flex flex-wrap gap-2 text-xs font-semibold">
                  {a.near_campus ? (
                    <span className="bg-success/15 px-1.5 py-0.5 text-success-text">
                      Near campus
                    </span>
                  ) : null}
                  {a.is_default ? (
                    <span className="bg-ink/10 px-1.5 py-0.5 text-ink">Swiggy default</span>
                  ) : null}
                </span>
              </span>
            </label>
          );
        })}
      </RadioGroup>
      {q.data.has_more ? (
        <p className="text-sm text-ink-2">
          Only your first addresses are shown. Remove unused ones in the Swiggy app to see others.
        </p>
      ) : null}
    </fieldset>
  );
}
