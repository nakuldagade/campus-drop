import type { BaseDiet, DietPreference } from "@/lib/api";

export const BASE_DIETS: { value: BaseDiet; label: string }[] = [
  { value: "veg", label: "Vegetarian" },
  { value: "jain", label: "Jain" },
  { value: "eggetarian", label: "Eggetarian" },
  { value: "non_veg", label: "Non-vegetarian" },
];

/** At most one base diet; high-protein combines with any. */
export function toPreferences(base: BaseDiet | "", highProtein: boolean): DietPreference[] {
  const out: DietPreference[] = [];
  if (base) out.push(base);
  if (highProtein) out.push("high_protein");
  return out;
}

export function fromPreferences(prefs: DietPreference[]): {
  base: BaseDiet | "";
  highProtein: boolean;
} {
  const base = prefs.find((p): p is BaseDiet => p !== "high_protein") ?? "";
  return { base, highProtein: prefs.includes("high_protein") };
}
