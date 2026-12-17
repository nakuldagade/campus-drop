import { useSearchParams } from "react-router";
import { cn } from "@/lib/utils";
import { PageHeader } from "../PageHeader";
import { DineoutTab } from "./DineoutTab";
import { ScenesTab } from "./ScenesTab";

const TABS = [
  { id: "scenes", label: "Events" },
  { id: "dineout", label: "Tables" },
];

export function AroundPage() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "dineout" ? "dineout" : "scenes";
  return (
    <div className="space-y-4 p-4">
      <PageHeader title="Around campus" />
      <p className="text-sm text-ink-2">Searched around your campus, not your location.</p>
      <div className="grid grid-cols-2 border border-ink/35" role="group" aria-label="Show">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            aria-pressed={tab === t.id}
            onClick={() => setParams({ tab: t.id }, { replace: true })}
            className={cn("min-h-11 font-bold", tab === t.id ? "bg-dark text-white" : "text-ink")}
          >
            {t.label}
          </button>
        ))}
      </div>
      {tab === "scenes" ? <ScenesTab /> : <DineoutTab />}
    </div>
  );
}
