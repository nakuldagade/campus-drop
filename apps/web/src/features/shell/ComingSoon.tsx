import { Ticket, Truck, type LucideIcon } from "lucide-react";
import { EmptyState } from "@/components/EmptyState";

const COPY: Record<string, { title: string; milestone: string; blurb: string; icon: LucideIcon }> =
  {
    drop: {
      title: "Drop",
      milestone: "M1",
      icon: Truck,
      blurb: "Group orders timed to your section's break, with one pickup point at gate 1.",
    },
    fest: {
      title: "Fest",
      milestone: "M3",
      icon: Ticket,
      blurb: "Trinity passes, food-court pre-orders and post-fest tables.",
    },
  };

export function ComingSoon({ module }: { module: keyof typeof COPY }) {
  const c = COPY[module]!;
  return (
    <div className="p-4">
      <h1 className="pt-2 text-2xl text-ink">{c.title}</h1>
      <EmptyState icon={c.icon} title={`Coming in ${c.milestone}`} description={c.blurb} />
    </div>
  );
}
