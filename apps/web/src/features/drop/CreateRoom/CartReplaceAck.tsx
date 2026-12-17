import { Checkbox } from "@/components/ui/checkbox";

export const CART_REPLACE_COPY =
  "Syncing replaces everything in your Swiggy cart. Anything you saved there for yourself will be removed.";

/** The host must acknowledge this at creation and on every sync (ADR 0015). */
export function CartReplaceAck({
  checked,
  onChange,
  id = "cart-replace-ack",
  notice = CART_REPLACE_COPY,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  id?: string;
  notice?: string;
}) {
  return (
    <label
      htmlFor={id}
      className="flex min-h-11 cursor-pointer items-start gap-3 border border-line bg-brand-50 p-3"
    >
      <Checkbox
        id={id}
        checked={checked}
        onCheckedChange={(v) => onChange(v === true)}
        className="mt-0.5"
      />
      <span className="text-sm text-ink">
        <span className="block font-semibold">I understand</span>
        {notice}
      </span>
    </label>
  );
}
