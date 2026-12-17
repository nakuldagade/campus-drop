import { generateKeyPairSync, sign } from "node:crypto";
import type { Reply, WorldUser } from "./drop-world";

/**
 * A stateful mock of the M3 API (docs/api-contract-m3.md and fest/schemas.py). Passes are signed
 * with a throwaway Ed25519 key so the browser's offline check runs for real.
 */
const ok = (body: unknown, status = 200): Reply => ({ status, body });
const fail = (slug: string, status: number): Reply => ({ status, problem: { slug } });

const PASS_ID = "f0000000-0000-4000-8000-000000000001";
const POINT = { id: "p1", name: "Gate 1", gate_number: 1 };
const SLOT = {
  id: "5a000000-0000-4000-8000-000000000001",
  starts_at: "2027-03-17T06:30:00Z",
  ends_at: "2027-03-17T07:00:00Z",
  pickup_point: POINT,
};
const { publicKey, privateKey } = generateKeyPairSync("ed25519");
const b64 = (v: Buffer | string) => Buffer.from(v).toString("base64url");

function token(): string {
  const now = Math.floor(Date.now() / 1000);
  const body = b64(
    JSON.stringify({
      c: "ABCD2345",
      e: "trinity-2027",
      k: "e2e",
      n: "Asha",
      p: PASS_ID,
      v: 1,
      vf: now - 3600,
      vu: now + 86_400,
    }),
  );
  return `CDP1.${body}.${b64(sign(null, Buffer.from(`CDP1.${body}`), privateKey))}`;
}

export class FestWorld {
  qr = token();
  registered = false;
  checkedIn = false;
  verifications: Record<string, unknown>[] = [];
  preorder: Record<string, unknown> | null = null;
  collected = false;
  tableBooks: string[] = [];
  eventOrders: string[] = [];
  paymentChecks = 0;
  booked = { table: false, event: false };

  private pass() {
    return {
      id: PASS_ID,
      event_slug: "trinity-2027",
      event_name: "Trinity 2027",
      holder_name: "Asha Rao",
      short_code: "ABCD-2345",
      qr_payload: this.qr,
      valid_from: "2027-03-16T12:30:00Z",
      valid_until: "2027-03-19T23:59:00Z",
      issued_at: "2026-12-17T06:30:00Z",
      checked_in_at: null,
      revoked: false,
    };
  }

  private sceneStatus() {
    return this.paymentChecks > 0 ? "confirmed" : "pending_payment";
  }

  private payment() {
    const paid = this.paymentChecks > 0;
    return {
      state: paid ? "paid" : "pending",
      bridge_url: null,
      upi_qr_value: paid ? null : "upi://pay?pa=demo@fictional&am=299",
      next_poll_after_ms: paid ? null : 5000,
      deadline_at: null,
      message: paid ? "Payment received." : "Waiting for your UPI payment.",
    };
  }

  private order() {
    return {
      order_ref: "o1",
      status: this.sceneStatus(),
      event_title: "Demo Indie Night",
      show_time_ist: "18 Mar, 7:00 pm",
      guest_count: 1,
      amount_paise: 29900,
      payment: this.payment(),
      powered_by_swiggy: true,
    };
  }

  handle(
    user: WorldUser,
    method: string,
    path: string,
    _query: URLSearchParams,
    body: Record<string, unknown>,
    headers: Record<string, string>,
  ): Reply | null {
    const route = `${method} ${path}`;
    switch (route) {
      case "GET fest/events/trinity-2027":
        return ok({
          slug: "trinity-2027",
          name: "Trinity 2027",
          campus: { code: "DJSCE", name: "SVKM DJSCE, Mumbai" },
          starts_on: "2027-03-17",
          ends_on: "2027-03-19",
          venue: "DJSCE campus",
          schedule: [
            {
              id: "s1",
              starts_at: "2027-03-17T04:30:00Z",
              ends_at: "2027-03-17T05:30:00Z",
              title: "Opening ceremony (demo)",
              location: "Quadrangle",
            },
          ],
          registration: {
            open: true,
            opens_at: "2026-12-01T00:00:00Z",
            closes_at: "2027-03-19T12:30:00Z",
            capacity: 1000,
            issued: 10,
            remaining: 990,
          },
          my_pass: this.registered ? this.pass() : null,
          verify_keys: [
            {
              kid: "e2e",
              alg: "Ed25519",
              public_key_b64url: publicKey.export({ format: "jwk" }).x,
            },
          ],
          scenes_listing: {
            available: false,
            label: "Needs Swiggy integration",
            detail: "Listing Trinity on Swiggy Scenes needs Swiggy's partner onboarding.",
          },
        });
      case "POST fest/events/trinity-2027/pass":
        this.registered = true;
        return ok(this.pass(), 201);
      case "GET fest/passes/me":
        return ok({ passes: this.registered ? [this.pass()] : [] });
      case "POST fest/passes/verify": {
        this.verifications.push(body);
        const first = !this.checkedIn;
        this.checkedIn = true;
        return ok({
          valid: true,
          reason: first ? "ok" : "already_checked_in",
          holder_first_name: "Asha",
          event_slug: "trinity-2027",
          checked_in_at: new Date().toISOString(),
          first_check_in: first,
        });
      }
      case "GET fest/vendors":
        return ok({
          label: "Fest food court. Not a Swiggy order. Pay the vendor at pickup.",
          vendors: [
            {
              id: "v1",
              name: "Demo Dosa Stall",
              description: "Demo vendor",
              is_open: true,
              items: [
                {
                  id: "i1",
                  name: "Masala dosa",
                  price_paise: 9000,
                  is_veg: true,
                  available: true,
                },
              ],
            },
          ],
          slots: [{ ...SLOT, cutoff_at: "2027-03-17T06:15:00Z", remaining: 40 }],
        });
      case "GET fest/preorders/me":
        return ok({ preorders: this.preorder ? [this.preorder] : [] });
      case "POST fest/preorders":
        if (!headers["idempotency-key"]) return fail("precondition-required", 428);
        this.preorder = {
          id: "po1",
          vendor: { id: "v1", name: "Demo Dosa Stall" },
          slot: SLOT,
          lines: [
            {
              item_id: "i1",
              name: "Masala dosa",
              unit_price_paise: 9000,
              quantity: 1,
              line_total_paise: 9000,
            },
          ],
          total_paise: 9000,
          status: "placed",
          pickup_code: "4821",
          pay_note: "Pay the vendor at pickup.",
          label: "Fest food court. Not a Swiggy order. Pay the vendor at pickup.",
          collected_at: null,
        };
        return ok(this.preorder, 201);
      case "GET fest/marshal/queue":
        return ok({
          slot: SLOT,
          generated_at: new Date().toISOString(),
          preorders: this.preorder
            ? [
                {
                  preorder_id: "po1",
                  vendor_name: "Demo Dosa Stall",
                  first_name: user.name.split(" ")[0],
                  item_count: 1,
                  total_paise: 9000,
                  status: this.collected ? "collected" : "placed",
                  collected_at: null,
                },
              ]
            : [],
          counts: { placed: this.collected ? 0 : 1, collected: this.collected ? 1 : 0 },
        });
      case "POST fest/marshal/handover":
        if (body.code !== "4821" || body.slot_id !== SLOT.id)
          return fail("pickup-code-invalid", 400);
        this.collected = true;
        return ok({
          preorder_id: "po1",
          vendor_name: "Demo Dosa Stall",
          first_name: "Asha",
          item_count: 1,
          total_paise: 9000,
          status: "collected",
          collected_at: new Date().toISOString(),
        });
      case "GET dineout/search":
        return ok({
          restaurants: [
            {
              id: "d1",
              name: "Demo Bistro",
              cuisines: ["Italian"],
              rating_text: "4.3",
              cost_for_two_text: "₹800 for two",
              distance_text: "1.2 km",
              offers: ["Free table booking"],
            },
          ],
          next_offset: null,
          powered_by_swiggy: true,
        });
      case "GET dineout/d1/slots":
        return ok({
          restaurant: { id: "d1", name: "Demo Bistro" },
          days: [
            {
              date: "2027-03-18",
              slots: [
                {
                  slot_id: "11",
                  reservation_time: 1805376600,
                  display_time: "7:00 pm",
                  group: "Dinner",
                  deals: [
                    {
                      item_id: "free",
                      title: "Free table",
                      is_free: true,
                      booking_price_paise: 0,
                      bookable_here: true,
                    },
                    {
                      item_id: "paid",
                      title: "Chef's menu",
                      is_free: false,
                      booking_price_paise: 49900,
                      bookable_here: false,
                    },
                  ],
                },
              ],
            },
          ],
          paid_deal_note: "Paid deals can be booked in the Swiggy app.",
          powered_by_swiggy: true,
        });
      case "POST dineout/confirmation":
        return ok(
          {
            confirmation_token: "table-token",
            expires_at: new Date(Date.now() + 300_000).toISOString(),
            booking_ref: "b1",
            summary: {
              restaurant_name: "Demo Bistro",
              date: "2027-03-18",
              display_time: "7:00 pm",
              guest_count: body.guest_count,
              deal_title: "Free table",
              price_paise: 0,
            },
          },
          201,
        );
      case "POST dineout/book":
        if (body.confirmation_token !== "table-token") return fail("confirmation-invalid", 409);
        this.tableBooks.push(headers["idempotency-key"] ?? "");
        this.booked.table = true;
        return ok(
          {
            booking_ref: "b1",
            status: "confirmed",
            restaurant_name: "Demo Bistro",
            display_time: "7:00 pm",
            guest_count: 2,
            message: "Table booked. Show your booking in the Swiggy app at the restaurant.",
            powered_by_swiggy: true,
          },
          201,
        );
      case "GET scenes/nearby":
        return ok({
          source: "discover",
          events: [
            {
              id: "ev1",
              title: "Demo Indie Night",
              category: "Music",
              venue_name: "Demo Hall",
              date_text: "18 Mar",
              price_text: "₹299",
            },
          ],
          collections: [{ id: "weekend", name: "This weekend" }],
          powered_by_swiggy: true,
        });
      case "GET scenes/events/ev1":
        return ok({
          event: {
            id: "ev1",
            title: "Demo Indie Night",
            venue_name: "Demo Hall",
            description: "<b>Shown as text</b>",
          },
          venue_id: "ve1",
          shows: [
            {
              show_id: "7",
              show_time_ist: "18 Mar, 7:00 pm",
              show_time: "1805376600",
              tickets: [{ ticket_id: "t1", name: "General", price_paise: 29900, available: true }],
            },
          ],
          powered_by_swiggy: true,
        });
      case "POST scenes/cart":
        return ok(
          {
            order_ref: "o1",
            checkout_mode: "UPI",
            amount_paise: 29900,
            summary: {
              event_title: "Demo Indie Night",
              show_time_ist: "18 Mar, 7:00 pm",
              ticket_name: "General",
              guest_count: 1,
            },
            payment_options: { upi: true },
            powered_by_swiggy: true,
          },
          201,
        );
      case "POST scenes/confirmation":
        return ok(
          {
            confirmation_token: "event-token",
            expires_at: new Date(Date.now() + 300_000).toISOString(),
            summary: {
              event_title: "Demo Indie Night",
              show_time_ist: "18 Mar, 7:00 pm",
              ticket_name: "General",
              guest_count: 1,
              amount_paise: 29900,
              payment_method: "UPI",
            },
          },
          201,
        );
      case "POST scenes/order":
        if (body.confirmation_token !== "event-token") return fail("confirmation-invalid", 409);
        this.eventOrders.push(headers["idempotency-key"] ?? "");
        this.booked.event = true;
        return ok(
          {
            order_ref: "o1",
            status: "pending_payment",
            payment: this.payment(),
            message: "Pay to confirm.",
          },
          202,
        );
      case "GET scenes/orders/o1":
        return ok(this.order());
      case "GET scenes/orders/o1/payment-status": {
        // Pending on the first check, paid from the second.
        const before = this.order();
        if (!this.seenPending) {
          this.seenPending = true;
          return ok({ order_ref: "o1", status: before.status, payment: before.payment });
        }
        this.paymentChecks += 1;
        return ok({ order_ref: "o1", status: this.sceneStatus(), payment: this.payment() });
      }
      case "GET bookings/me":
        return ok({
          dineout: this.booked.table
            ? [
                {
                  booking_ref: "b1",
                  status: "confirmed",
                  restaurant_name: "Demo Bistro",
                  date: "2027-03-18",
                  display_time: "7:00 pm",
                  guest_count: 2,
                },
              ]
            : [],
          scenes: this.booked.event ? [this.order()] : [],
        });
      default:
        return null;
    }
  }

  private seenPending = false;
}
