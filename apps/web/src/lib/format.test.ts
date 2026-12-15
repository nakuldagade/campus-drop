import {
  formatClock,
  formatDateIST,
  formatDateTimeIST,
  formatPaise,
  formatTimeIST,
  weekdayIST,
} from "./format";

describe("formatPaise", () => {
  it("uses Indian grouping", () => {
    expect(formatPaise(12_500_000)).toBe("₹1,25,000");
    expect(formatPaise(100_000)).toBe("₹1,000");
    expect(formatPaise(0)).toBe("₹0");
  });
  it("shows paise only when needed", () => {
    expect(formatPaise(12_550)).toBe("₹125.50");
    expect(formatPaise(5)).toBe("₹0.05");
  });
  it("handles negatives", () => {
    expect(formatPaise(-25_000)).toBe("-₹250");
  });
  it("rejects non-integer money", () => {
    expect(() => formatPaise(10.5)).toThrow(TypeError);
  });
});

describe("IST helpers", () => {
  it("converts UTC to IST (UTC+5:30)", () => {
    expect(formatTimeIST("2026-12-15T07:15:00Z")).toBe("12:45 pm");
    expect(formatTimeIST("2026-12-15T18:30:00Z")).toBe("12:00 am");
  });
  it("rolls the date over in IST", () => {
    expect(formatDateIST("2026-12-15T20:00:00Z")).toBe("16 Dec 2026");
  });
  it("combines date and time", () => {
    expect(formatDateTimeIST("2026-12-15T06:30:00Z")).toBe("15 Dec 2026, 12:00 pm IST");
  });
  it("throws on invalid input", () => {
    expect(() => formatTimeIST("nope")).toThrow(RangeError);
  });
  it("formats campus HH:MM", () => {
    expect(formatClock("12:45")).toBe("12:45 pm");
    expect(formatClock("00:05")).toBe("12:05 am");
    expect(formatClock("09:30:00")).toBe("9:30 am");
  });
  it("numbers weekdays from Monday = 0 in IST", () => {
    expect(weekdayIST("2026-12-14T05:00:00Z")).toBe(0); // Monday
    expect(weekdayIST("2026-12-20T20:00:00Z")).toBe(0); // Sunday 20:00Z is Monday in IST
    expect(weekdayIST("2026-12-20T05:00:00Z")).toBe(6);
  });
});
