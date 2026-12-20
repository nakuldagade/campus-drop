import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { z } from "@/lib/zod";
import { InlineError } from "@/components/InlineError";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { useHostVpa } from "../api";

const schema = z.object({
  vpa: z
    .string()
    .trim()
    .regex(/^[A-Za-z0-9._-]{2,256}@[A-Za-z]{2,64}$/, "Enter an ID like name@bank"),
});
type Values = z.infer<typeof schema>;

export const VPA_COPY =
  "Optional. Lets friends pay you back from their UPI app. We never use it to charge anyone.";

/** Host-only. The ID is stored encrypted and used only to build friends' pay-back links. */
export function HostVpaForm({ orderId, isSet }: { orderId: string; isSet: boolean }) {
  const save = useHostVpa(orderId);
  const form = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { vpa: "" } });
  return (
    <form
      aria-label="Pay-back UPI ID"
      className="space-y-2"
      onSubmit={form.handleSubmit((v) =>
        save.mutate(v.vpa, { onSuccess: () => form.reset({ vpa: "" }) }),
      )}
    >
      <Field
        label="Your UPI ID for pay-backs (optional)"
        hint={VPA_COPY}
        autoComplete="off"
        autoCapitalize="none"
        spellCheck={false}
        error={form.formState.errors.vpa?.message}
        {...form.register("vpa")}
      />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="secondary" disabled={save.isPending}>
          {isSet ? "Replace UPI ID" : "Save UPI ID"}
        </Button>
        {isSet ? (
          <Button variant="ghost" disabled={save.isPending} onClick={() => save.mutate(null)}>
            Remove UPI ID
          </Button>
        ) : null}
      </div>
      {save.isSuccess ? (
        <p role="status" className="text-sm text-success-text">
          Saved.
        </p>
      ) : null}
      <InlineError error={save.error} />
    </form>
  );
}
