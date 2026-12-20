import { zodResolver } from "@hookform/resolvers/zod";
import { useForm, useWatch } from "react-hook-form";
import { z } from "@/lib/zod";
import { InlineError } from "@/components/InlineError";
import { Money } from "@/components/Money";
import { LoadingRegion, Skeleton } from "@/components/Skeleton";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Field } from "@/components/ui/field";
import { isApiError } from "@/lib/api";
import type { BaseDiet, DietPreference, PlanIn } from "@/lib/api";
import { useOnline } from "@/lib/hooks";
import { AddressPicker } from "../drop/CreateRoom/AddressPicker";
import { BASE_DIETS, fromPreferences, toPreferences } from "../profile/diet";
import { useCreatePlan } from "./api";
import {
  budgetToPaise,
  DAY_NAMES,
  errorCopy,
  MAX_BUDGET_RUPEES,
  MIN_BUDGET_RUPEES,
  parseCuisines,
} from "./domain";

const cuisines = z
  .string()
  .refine((v) => parseCuisines(v) !== null, "Up to 5, letters only, separated by commas");

const schema = z
  .object({
    budget: z
      .string()
      .refine(
        (v) => budgetToPaise(v) !== null,
        `Enter a weekly budget from ₹${MIN_BUDGET_RUPEES} to ₹${MAX_BUDGET_RUPEES.toLocaleString("en-IN")}`,
      ),
    base: z.enum(["", "veg", "jain", "eggetarian", "non_veg"]),
    highProtein: z.boolean(),
    lunchDays: z.array(z.number()),
    dinnerDays: z.array(z.number()),
    lunchAddress: z.string(),
    dinnerAddress: z.string(),
    like: cuisines,
    avoid: cuisines,
    notes: z.string().max(300, "Keep notes under 300 characters"),
  })
  .superRefine((v, ctx) => {
    const issue = (path: string, message: string) =>
      ctx.addIssue({ code: "custom", path: [path], message });
    if (!v.lunchDays.length && !v.dinnerDays.length)
      issue("lunchDays", "Choose at least one lunch or dinner day");
    if (v.lunchDays.length && !v.lunchAddress) issue("lunchAddress", "Pick a campus address");
    if (v.dinnerDays.length && !v.dinnerAddress) issue("dinnerAddress", "Pick a dinner address");
  });

type Values = z.infer<typeof schema>;

interface Props {
  initialDiet: DietPreference[];
  disabled: boolean;
  onCreated: () => void;
  onError: (e: unknown) => void;
}

export function PlanForm({ initialDiet, disabled, onCreated, onError }: Props) {
  const create = useCreatePlan();
  const online = useOnline();
  const diet = fromPreferences(initialDiet);
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      budget: "",
      base: diet.base,
      highProtein: diet.highProtein,
      lunchDays: [0, 1, 2, 3, 4],
      dinnerDays: [],
      lunchAddress: "",
      dinnerAddress: "",
      like: "",
      avoid: "",
      notes: "",
    },
  });
  const { errors, isSubmitted } = form.formState;
  const values = useWatch({ control: form.control }) as Values;
  const set = <K extends keyof Values>(k: K, v: Values[K]) =>
    form.setValue(k, v as never, { shouldValidate: isSubmitted });

  const submit = form.handleSubmit((v) => {
    const body: PlanIn = {
      budget_paise: budgetToPaise(v.budget)!,
      diet: toPreferences(v.base as BaseDiet | "", v.highProtein),
      lunch_days: v.lunchDays,
      dinner_days: v.dinnerDays,
      ...(v.lunchDays.length ? { lunch_address_id: v.lunchAddress } : {}),
      ...(v.dinnerDays.length ? { dinner_address_id: v.dinnerAddress } : {}),
      cuisines_like: parseCuisines(v.like)!,
      cuisines_avoid: parseCuisines(v.avoid)!,
      ...(v.notes.trim() ? { notes: v.notes.trim() } : {}),
    };
    create.mutate(body, { onSuccess: onCreated, onError });
  });

  const err = create.error;
  const minBudget =
    isApiError(err) && err.slug === "budget-infeasible"
      ? err.extraNumber("min_budget_paise")
      : undefined;

  const days = (name: "lunchDays" | "dinnerDays", legend: string, count: number) => (
    <fieldset className="space-y-1">
      <legend className="text-sm font-bold text-ink">{legend}</legend>
      <div className="grid grid-cols-2 gap-x-3">
        {DAY_NAMES.slice(0, count).map((d, i) => (
          <label key={d} htmlFor={`${name}-${i}`} className="flex min-h-11 items-center gap-2">
            <Checkbox
              id={`${name}-${i}`}
              aria-label={`${legend}: ${d}`}
              checked={values[name].includes(i)}
              onCheckedChange={(on) =>
                set(
                  name,
                  on === true
                    ? [...values[name], i].sort((a, b) => a - b)
                    : values[name].filter((x) => x !== i),
                )
              }
            />
            <span className="text-sm text-ink">{d}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
  const fieldError = (msg: string | undefined) =>
    msg ? (
      <p role="alert" className="text-sm font-medium text-danger-text">
        {msg}
      </p>
    ) : null;

  return (
    <form
      className="space-y-4"
      noValidate
      aria-label="Plan your week"
      onSubmit={(e) => void submit(e)}
    >
      <Field
        label="Weekly budget (₹)"
        inputMode="decimal"
        autoComplete="off"
        hint="Covers item prices for every meal you pick."
        error={errors.budget?.message}
        {...form.register("budget")}
      />
      <div className="space-y-1.5">
        <label htmlFor="copilot-diet" className="block text-sm font-bold text-ink">
          Diet
        </label>
        <select
          id="copilot-diet"
          className="min-h-11 w-full rounded-input border border-ink/50 bg-card px-3 text-base text-ink"
          {...form.register("base")}
        >
          <option value="">No preference</option>
          {BASE_DIETS.map((d) => (
            <option key={d.value} value={d.value}>
              {d.label}
            </option>
          ))}
        </select>
        <label htmlFor="copilot-protein" className="flex min-h-11 items-center gap-2">
          <Checkbox
            id="copilot-protein"
            checked={values.highProtein}
            onCheckedChange={(on) => set("highProtein", on === true)}
          />
          <span className="text-sm text-ink">Prefer protein-rich (estimate)</span>
        </label>
      </div>
      {days("lunchDays", "Lunch days", 5)}
      {fieldError(errors.lunchDays?.message)}
      {values.lunchDays.length ? (
        <>
          <AddressPicker
            label="Campus address for lunch"
            idPrefix="lunch-addr"
            value={values.lunchAddress || null}
            onChange={(id) => set("lunchAddress", id)}
          />
          {fieldError(errors.lunchAddress?.message)}
        </>
      ) : null}
      {days("dinnerDays", "Dinner days", 7)}
      {values.dinnerDays.length ? (
        <>
          <AddressPicker
            label="Address for dinner"
            idPrefix="dinner-addr"
            value={values.dinnerAddress || null}
            onChange={(id) => set("dinnerAddress", id)}
          />
          {fieldError(errors.dinnerAddress?.message)}
        </>
      ) : null}
      <Field
        label="Cuisines you like (optional)"
        error={errors.like?.message}
        {...form.register("like")}
      />
      <Field
        label="Cuisines to avoid (optional)"
        error={errors.avoid?.message}
        {...form.register("avoid")}
      />
      <Field
        label="Anything else? (optional)"
        maxLength={300}
        hint="Please leave out names, phone numbers and addresses."
        error={errors.notes?.message}
        {...form.register("notes")}
      />
      <InlineError error={err} override={errorCopy(err)}>
        {minBudget !== undefined ? (
          <div className="space-y-2">
            <p>
              The cheapest matching week needs at least <Money paise={minBudget} />.
            </p>
            <Button
              variant="secondary"
              onClick={() => {
                set("budget", String(Math.ceil(minBudget / 100)));
                create.reset();
              }}
            >
              Use this budget
            </Button>
          </div>
        ) : null}
      </InlineError>
      <Button type="submit" block disabled={disabled || !online || create.isPending}>
        {create.isPending ? "Building your week..." : "Build my week"}
      </Button>
      {create.isPending ? (
        <LoadingRegion label="Building your plan">
          <p className="mb-2 text-sm text-ink-2">
            Reading Swiggy menus, then fitting meals to your budget. This can take a little while.
          </p>
          <Skeleton className="h-24 w-full" />
          <Skeleton className="mt-2 h-24 w-full" />
        </LoadingRegion>
      ) : null}
    </form>
  );
}
