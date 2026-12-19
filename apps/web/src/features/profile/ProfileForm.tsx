import { zodResolver } from "@hookform/resolvers/zod";
import { Controller, useForm, useWatch } from "react-hook-form";
import { z } from "@/lib/zod";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Field } from "@/components/ui/field";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Switch } from "@/components/ui/switch";
import { Skeleton, LoadingRegion } from "@/components/Skeleton";
import { EmptyState } from "@/components/EmptyState";
import { ErrorState } from "@/components/ErrorState";
import { isApiError } from "@/lib/api";
import type { BaseDiet, MeOut, MeUpdateIn, SectionOut } from "@/lib/api";
import { formatClock, weekdayIST } from "@/lib/format";
import { BASE_DIETS, fromPreferences, toPreferences } from "./diet";
import { useSections, useUpdateMe } from "./hooks";

// eslint-disable-next-line no-control-regex
const CONTROL = /[\u0000-\u001f\u007f]/;
const schema = z.object({
  display_name: z
    .string()
    .trim()
    .min(1, "Enter your name")
    .max(60, "Use 60 characters or fewer")
    .refine((v) => !CONTROL.test(v), "Remove special control characters"),
  section_id: z.string(),
  base_diet: z.enum(["", "veg", "jain", "eggetarian", "non_veg"]),
  high_protein: z.boolean(),
  analytics: z.boolean(),
});
type Values = z.infer<typeof schema>;

function groupByCampus(sections: SectionOut[]): Map<string, SectionOut[]> {
  const map = new Map<string, SectionOut[]>();
  for (const s of sections) map.set(s.campus.name, [...(map.get(s.campus.name) ?? []), s]);
  return map;
}

function breakToday(section: SectionOut | undefined): string | null {
  if (!section) return null;
  const slot = section.break_slots.find((b) => b.weekday === weekdayIST());
  return slot ? `${formatClock(slot.start_time)} to ${formatClock(slot.end_time)}` : null;
}

export function ProfileForm({ me }: { me: MeOut }) {
  const sections = useSections();
  const update = useUpdateMe();
  const { base, highProtein } = fromPreferences(me.diet_preferences);

  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      display_name: me.display_name ?? "",
      section_id: me.section?.id ?? "",
      base_diet: base,
      high_protein: highProtein,
      analytics: me.consents.analytics.granted,
    },
  });
  const { register, handleSubmit, control, formState, setError, reset } = form;
  const selectedId = useWatch({ control, name: "section_id" });
  const selected = sections.data?.sections.find((s) => s.id === selectedId);

  const onSubmit = handleSubmit(async (v) => {
    const body: MeUpdateIn = {};
    if (v.display_name !== (me.display_name ?? "")) body.display_name = v.display_name;
    if (v.section_id !== (me.section?.id ?? "")) body.section_id = v.section_id || null;
    const prefs = toPreferences(v.base_diet as BaseDiet | "", v.high_protein);
    if (prefs.join() !== me.diet_preferences.join()) body.diet_preferences = prefs;
    if (v.analytics !== me.consents.analytics.granted) body.consents = { analytics: v.analytics };
    try {
      const out = await update.mutateAsync(body);
      const next = fromPreferences(out.diet_preferences);
      reset({
        display_name: out.display_name ?? "",
        section_id: out.section?.id ?? "",
        base_diet: next.base,
        high_protein: next.highProtein,
        analytics: out.consents.analytics.granted,
      });
    } catch (e) {
      if (!isApiError(e)) throw e;
      if (e.slug === "validation-error") {
        for (const fe of e.fieldErrors) {
          const key = fe.loc[fe.loc.length - 1];
          if (key === "display_name") setError("display_name", { message: fe.msg });
          else if (key === "section_id") setError("section_id", { message: fe.msg });
        }
      }
    }
  });

  const saveError = update.error;
  const saved = update.isSuccess && !formState.isDirty;

  return (
    <form onSubmit={onSubmit} noValidate aria-label="Profile" className="space-y-4">
      <Card className="space-y-4">
        <h2 className="text-lg text-ink">About you</h2>
        <p className="text-sm text-ink-2">Signed in as {me.email}</p>
        <Field
          label="Display name"
          autoComplete="name"
          maxLength={60}
          error={formState.errors.display_name?.message}
          {...register("display_name")}
        />

        <div className="space-y-1.5">
          <Label htmlFor="section">Section</Label>
          {sections.isPending ? (
            <LoadingRegion label="Loading sections">
              <Skeleton className="h-11 w-full" />
            </LoadingRegion>
          ) : sections.isError ? (
            <ErrorState
              error={sections.error}
              title="Could not load sections"
              onRetry={() => void sections.refetch()}
            />
          ) : sections.data.sections.length === 0 ? (
            <EmptyState
              title="No sections yet"
              description="Sections are added by the Campus Drop team. Check back soon."
            />
          ) : (
            <>
              <select
                id="section"
                aria-describedby="section-hint"
                className="min-h-11 w-full rounded-input border border-ink/50 bg-card px-3 text-base text-ink"
                {...register("section_id")}
              >
                <option value="">Choose your section</option>
                {[...groupByCampus(sections.data.sections)].map(([campus, items]) => (
                  <optgroup key={campus} label={campus}>
                    {items.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name} ({s.code}){s.is_demo ? " · Demo data" : ""}
                      </option>
                    ))}
                  </optgroup>
                ))}
              </select>
              <p id="section-hint" className="text-sm text-ink-2">
                Your section sets your break time.
                {breakToday(selected) ? ` Today's break: ${breakToday(selected)}.` : ""}
                {selected?.is_demo ? " This section is demo data." : ""}
              </p>
              {formState.errors.section_id ? (
                <p role="alert" className="text-sm font-medium text-danger-text">
                  {formState.errors.section_id.message}
                </p>
              ) : null}
            </>
          )}
        </div>
      </Card>

      <Card>
        <fieldset className="space-y-1">
          <legend className="mb-1 text-lg font-extrabold text-ink">Diet preferences</legend>
          <p className="text-sm text-ink-2">
            Choose at most one base diet. High-protein can be added to any.
          </p>
          <Controller
            control={control}
            name="base_diet"
            render={({ field }) => (
              <RadioGroup
                aria-label="Base diet"
                value={field.value}
                onValueChange={(v) => field.onChange(v)}
              >
                {[{ value: "none", label: "No preference" }, ...BASE_DIETS].map((d) => (
                  <div key={d.value} className="flex min-h-11 items-center gap-3">
                    <RadioGroupItem
                      id={`diet-${d.value}`}
                      value={d.value === "none" ? "" : d.value}
                    />
                    <Label htmlFor={`diet-${d.value}`} className="flex-1 text-base font-normal">
                      {d.label}
                    </Label>
                  </div>
                ))}
              </RadioGroup>
            )}
          />
          <div className="flex min-h-11 items-center gap-3 border-t border-line pt-2">
            <Controller
              control={control}
              name="high_protein"
              render={({ field }) => (
                <Checkbox
                  id="high-protein"
                  checked={field.value}
                  onCheckedChange={(v) => field.onChange(v === true)}
                />
              )}
            />
            <Label htmlFor="high-protein" className="flex-1 text-base font-normal">
              High-protein
            </Label>
          </div>
        </fieldset>
      </Card>

      <Card>
        <fieldset className="space-y-3">
          <legend className="mb-1 text-lg font-extrabold text-ink">Consents</legend>
          <div className="flex min-h-11 items-start gap-3">
            <Checkbox id="consent-essential" checked disabled className="mt-0.5" />
            <Label htmlFor="consent-essential" className="flex-1 text-base font-normal">
              Essential
              <span className="block text-sm text-ink-2">
                Needed to run your account and orders. Always on.
              </span>
            </Label>
          </div>
          <div className="flex min-h-11 items-start gap-3">
            <Controller
              control={control}
              name="analytics"
              render={({ field }) => (
                <Switch
                  id="consent-analytics"
                  checked={field.value}
                  onCheckedChange={field.onChange}
                />
              )}
            />
            <Label htmlFor="consent-analytics" className="flex-1 text-base font-normal">
              Analytics (optional)
              <span className="block text-sm text-ink-2">
                Anonymous usage stats to improve the pilot. Off unless you opt in.
              </span>
            </Label>
          </div>
        </fieldset>
      </Card>

      {saveError ? (
        <p role="alert" className="text-sm font-medium text-danger-text">
          {isApiError(saveError) && saveError.slug === "validation-error"
            ? "Please fix the highlighted fields."
            : isApiError(saveError) && saveError.slug === "network"
              ? "You appear to be offline. Your changes were not saved."
              : "We could not save your profile. Please try again."}
        </p>
      ) : null}
      {saved ? (
        <p role="status" className="text-sm font-semibold text-success-text">
          Saved.
        </p>
      ) : null}
      <Button type="submit" block disabled={update.isPending}>
        {update.isPending ? "Saving…" : "Save profile"}
      </Button>
    </form>
  );
}
