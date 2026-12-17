import { isApiError } from "@/lib/api";

export const DAY_NAMES = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
  "Sunday",
] as const;

export const DIET_LABEL_COPY = {
  likely_jain: "Likely Jain-friendly · confirm with restaurant",
  protein_rich: "Protein-rich (estimate)",
} as const;

export const MIN_BUDGET_RUPEES = 100;
export const MAX_BUDGET_RUPEES = 20_000;

/** "1,200.50" -> 120050 without floating point; null when not a valid budget. */
export function budgetToPaise(input: string): number | null {
  const m = /^(\d{1,6})(?:\.(\d{1,2}))?$/.exec(input.replace(/[,\s₹]/g, ""));
  if (!m) return null;
  const paise = Number(m[1]) * 100 + Number((m[2] ?? "").padEnd(2, "0"));
  if (paise < MIN_BUDGET_RUPEES * 100 || paise > MAX_BUDGET_RUPEES * 100) return null;
  return paise;
}

/** Comma-separated cuisines to the API shape; null when an entry would be rejected. */
export function parseCuisines(input: string): string[] | null {
  const parts = input
    .split(",")
    .map((p) => p.trim())
    .filter(Boolean);
  if (parts.length > 5 || parts.some((p) => !/^[A-Za-z ]{2,30}$/.test(p))) return null;
  return parts;
}

const COPY: Partial<Record<string, string>> = {
  "swiggy-not-connected": "Connect Swiggy in Profile to use the Copilot.",
  "swiggy-reauth-required": "Your Swiggy connection expired. Connect it again in Profile.",
  "no-candidates":
    "No open restaurant had an item matching your diet. Try other days or cuisines, or try later.",
  "swap-no-alternative": "No other item keeps your plan within budget and diet.",
  "address-not-found": "That address is not in your Swiggy saved addresses. Pick another one.",
  "profile-incomplete": "Add your name and section in Profile first.",
  "drop-not-open": "Orders for that drop are not open.",
  "already-hosting-in-drop": "You are already hosting a room in this drop.",
  "cart-cap-exceeded": "Adding this would take the room over the ₹1,000 limit.",
  "menu-item-unavailable": "That item is not available any more. Swap it and try again.",
  "plan-not-found": "That plan has changed. Reload to see the latest one.",
  "copilot-turn-limit": "You have used today's Copilot turns. They reset at midnight (IST).",
};

export function errorCopy(error: unknown): string | undefined {
  return isApiError(error) ? COPY[error.slug] : undefined;
}
