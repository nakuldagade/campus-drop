import { makePayment } from "@/test/m1";
import { describe, expect, it } from "vitest";
import {
  BLOCK_BP,
  PAYMENT_MIN_POLL_MS,
  ROOM_POLL_MS,
  TRACK_MIN_POLL_MS,
  WARN_BP,
  capStateFromRatio,
  formatCountdown,
  paymentPollInterval,
  roomPollInterval,
  safeHttpUrl,
  safeUpiLink,
  trackPollInterval,
} from "./domain";

describe("cap thresholds", () => {
  it.each([
    [0, "ok"],
    [WARN_BP - 1, "ok"],
    [WARN_BP, "warn"],
    [BLOCK_BP, "warn"],
    [BLOCK_BP + 1, "blocked"],
  ])("%i bp is %s", (bp, state) => expect(capStateFromRatio(bp)).toBe(state));
});

describe("polling intervals", () => {
  it("polls the room every 2500 ms until payment takes over", () => {
    expect(ROOM_POLL_MS).toBe(2500);
    expect(roomPollInterval("DRAFT")).toBe(2500);
    expect(roomPollInterval(undefined)).toBe(2500);
    expect(roomPollInterval("PLACING")).toBe(2500);
    expect(roomPollInterval("CART_CHANGED")).toBe(2500);
    for (const s of ["PENDING_PAYMENT", "PLACED", "TRACKING", "AT_POINT", "HANDED_OVER"] as const)
      expect(roomPollInterval(s)).toBe(false);
  });

  it("follows the server for payment, never below 5000 ms", () => {
    expect(paymentPollInterval(makePayment({ next_poll_after_ms: 7000 }))).toBe(7000);
    expect(paymentPollInterval(makePayment({ next_poll_after_ms: 1000 }))).toBe(
      PAYMENT_MIN_POLL_MS,
    );
    expect(
      paymentPollInterval(makePayment({ next_poll_after_ms: null, state: "unresolved" })),
    ).toBe(false);
    expect(paymentPollInterval(undefined)).toBe(false);
  });

  it("tracks at 10000 ms or slower and stops at the pickup point", () => {
    const base = {
      order_id: "o",
      swiggy_status_text: null,
      eta_text: null,
      track_url: null,
      fetched_at: "2026-12-16T06:00:00Z",
      cached: false,
      powered_by_swiggy: true,
    } as const;
    expect(trackPollInterval(undefined)).toBe(TRACK_MIN_POLL_MS);
    expect(trackPollInterval({ ...base, room_status: "TRACKING", next_poll_after_ms: 2000 })).toBe(
      10000,
    );
    expect(trackPollInterval({ ...base, room_status: "TRACKING", next_poll_after_ms: 15000 })).toBe(
      15000,
    );
    expect(trackPollInterval({ ...base, room_status: "AT_POINT", next_poll_after_ms: 10000 })).toBe(
      false,
    );
  });
});

describe("helpers", () => {
  it("formats countdowns", () => {
    expect(formatCountdown(65)).toBe("01:05");
    expect(formatCountdown(3725)).toBe("1:02:05");
    expect(formatCountdown(-4)).toBe("00:00");
  });
  it("only renders http(s) and upi links from the server", () => {
    expect(safeHttpUrl("javascript:alert(1)")).toBeNull();
    expect(safeHttpUrl("https://pay.example.test/x")).toContain("https://pay.example.test/x");
    expect(safeHttpUrl(null)).toBeNull();
    expect(safeUpiLink("upi://pay?pa=a%40b")).not.toBeNull();
    expect(safeUpiLink("https://evil.test")).toBeNull();
  });
});
