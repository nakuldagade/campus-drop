/** Indian formatting helpers. Money is integer paise; times are shown in IST. */

const IST = "Asia/Kolkata";

const rupeesWhole = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});
const rupeesFrac = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

/** 12500000 -> "₹1,25,000"; 12550 -> "₹125.50". */
export function formatPaise(paise: number): string {
  if (!Number.isInteger(paise)) throw new TypeError("Money must be integer paise");
  const negative = paise < 0;
  const abs = Math.abs(paise);
  const out = abs % 100 === 0 ? rupeesWhole.format(abs / 100) : rupeesFrac.format(abs / 100);
  return negative ? `-${out}` : out;
}

function toDate(value: string | Date): Date {
  const d = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(d.getTime())) throw new RangeError(`Invalid date: ${String(value)}`);
  return d;
}

/** "12:45 pm" in IST. */
export function formatTimeIST(value: string | Date): string {
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: IST,
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
  })
    .format(toDate(value))
    .toLowerCase()
    .replace(/\s+/g, " ");
}

/** "15 Dec 2026". */
export function formatDateIST(value: string | Date): string {
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: IST,
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(toDate(value));
}

/** "15 Dec 2026, 12:45 pm IST". */
export function formatDateTimeIST(value: string | Date): string {
  return `${formatDateIST(value)}, ${formatTimeIST(value)} IST`;
}

/** "HH:MM" (campus time of day) -> "12:45 pm". */
export function formatClock(hhmm: string): string {
  const m = /^(\d{2}):(\d{2})/.exec(hhmm);
  if (!m) return hhmm;
  const h = Number(m[1]);
  const suffix = h >= 12 ? "pm" : "am";
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return `${h12}:${m[2]} ${suffix}`;
}

/** Weekday in IST with 0 = Monday, matching the API's break_slots. */
export function weekdayIST(value: string | Date = new Date()): number {
  const name = new Intl.DateTimeFormat("en-US", { timeZone: IST, weekday: "short" }).format(
    toDate(value),
  );
  return ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].indexOf(name);
}
