/**
 * A stateful mock of the M1 contract (docs/api-contract-m1.md), shared by several browser
 * contexts so a host, a member and a marshal see the same room and order. It plays the server,
 * so it is the only place in these tests that does money arithmetic.
 */
export interface WorldUser {
  id: string;
  name: string;
}
export interface Reply {
  status: number;
  body?: unknown;
  problem?: { slug: string; extra?: Record<string, unknown> };
}
type Qty = Record<string, number>;

const CODE = "7K3QMD";
const ORDER_ID = "0d000000-0000-4000-8000-000000000001";
const PICKUP = "4729";
const CAP = 100_000;
const ROOM = `rooms/${CODE}`;
const ORDER = `orders/${ORDER_ID}`;

const MENU_ITEMS = [
  { id: "m1", name: "Paneer wrap", price_paise: 15000 },
  { id: "m2", name: "Cheese dosa", price_paise: 12000 },
  {
    id: "m3",
    name: "Veg thali",
    price_paise: 22000,
    customisable: true,
    default_variation_text: "Ghee Tawa Paratha (3) · Dal Makhani · Gulab Jamun",
  },
  { id: "m4", name: "Sold out roll", price_paise: 9000, sold_out: true },
];

const ok = (body: unknown, status = 200): Reply => ({ status, body });
const fail = (slug: string, status: number, extra: Record<string, unknown> = {}): Reply => ({
  status,
  problem: { slug, extra },
});
const now = () => new Date().toISOString();

export class DropWorld {
  status = "DRAFT";
  version = 1;
  exists = false;
  hostId = "";
  members: WorldUser[] = [];
  lines: Record<string, Qty> = {};
  coupon: null | { code: string; title: string; discount_paise: number; state: string } = null;
  synced = false;
  method: "COD" | "UPI" = "COD";
  split: Record<string, "due" | "marked_paid" | "confirmed"> = {};
  placeKeys = new Map<string, Reply>();
  placeCalls = 0;
  paymentChecks = 0;
  handedOver = false;
  private readonly cutoff = new Date(Date.now() + 30 * 60_000).toISOString();
  private readonly target = new Date(Date.now() + 65 * 60_000).toISOString();

  /** Start with a room that the host has already filled and locked. */
  seedLockedRoom(host: WorldUser) {
    this.exists = true;
    this.hostId = host.id;
    this.members = [host];
    this.lines = { [host.id]: { m1: 2 } };
    this.status = "LOCKED";
  }

  private placed() {
    return ["PLACED", "TRACKING", "HANDED_OVER"].includes(this.status);
  }

  private drop() {
    return {
      id: "d0000000-0000-4000-8000-000000000001",
      date: this.target.slice(0, 10),
      break_start: "12:45",
      delivery_target: this.target,
      cutoff_at: this.cutoff,
      phase: "open",
      sections: [{ id: "s1", code: "DEMO-A", name: "Demo Section A", is_demo: true }],
      pickup_point: { id: "p1", name: "Gate 1", gate_number: 1 },
      open_room_count: this.exists ? 1 : 0,
      placed_order_count: this.placed() ? 1 : 0,
      batching: { available: false, label: "Requires Swiggy dispatch integration" },
    };
  }

  private item(id: string) {
    return MENU_ITEMS.find((i) => i.id === id)!;
  }
  private subtotal(q: Qty = {}) {
    return Object.entries(q).reduce((n, [id, c]) => n + this.item(id).price_paise * c, 0);
  }
  itemsTotal() {
    return this.members.reduce((n, m) => n + this.subtotal(this.lines[m.id]), 0);
  }
  private fees() {
    return [
      { key: "delivery_fee", label: "Delivery fee", amount_paise: 3000 },
      { key: "gst", label: "GST and charges", amount_paise: Math.round(this.itemsTotal() / 20) },
    ];
  }
  toPay() {
    const fees = this.fees().reduce((n, f) => n + f.amount_paise, 0);
    return this.itemsTotal() + fees - (this.coupon?.discount_paise ?? 0);
  }
  private cartItems() {
    const merged: Qty = {};
    for (const q of Object.values(this.lines))
      for (const [id, c] of Object.entries(q)) merged[id] = (merged[id] ?? 0) + c;
    return Object.entries(merged).map(([id, quantity]) => ({
      menu_item_id: id,
      name: this.item(id).name,
      quantity,
      subtotal_paise: this.item(id).price_paise * quantity,
    }));
  }
  private itemCount() {
    return this.cartItems().reduce((n, i) => n + i.quantity, 0);
  }
  private pricing() {
    return {
      item_total_paise: this.itemsTotal(),
      item_total_basis: "post_discount",
      fees: this.fees(),
      to_pay_paise: this.toPay(),
    };
  }
  /** Items plus an equal share of the extras; the host takes the remainder. */
  shares() {
    const extras = this.toPay() - this.itemsTotal();
    const each = Math.floor(extras / this.members.length);
    return this.members.map((m) => {
      const extra = m.id === this.hostId ? extras - each * (this.members.length - 1) : each;
      const items = this.subtotal(this.lines[m.id]);
      return { member: m, items, extra, due: items + extra };
    });
  }

  private state(user: WorldUser) {
    const total = this.itemsTotal();
    return {
      id: "r0000000-0000-4000-8000-000000000001",
      code: CODE,
      invite_path: `/r/${CODE}`,
      version: this.version,
      status: this.status,
      drop: this.drop(),
      seconds_to_cutoff: 1800,
      restaurant: { id: "rest1", name: "Fictional Wraps" },
      host: {
        member_id: this.hostId,
        display_name: this.members.find((m) => m.id === this.hostId)!.name,
      },
      me: { member_id: user.id, is_host: user.id === this.hostId },
      members: this.members.map((m) => ({
        member_id: m.id,
        display_name: m.name,
        is_host: m.id === this.hostId,
        items_subtotal_paise: this.subtotal(this.lines[m.id]),
        line_count: Object.keys(this.lines[m.id] ?? {}).length,
      })),
      lines: this.members.flatMap((m) =>
        Object.entries(this.lines[m.id] ?? {}).map(([id, quantity]) => ({
          member_id: m.id,
          menu_item_id: id,
          name: this.item(id).name,
          is_veg: true,
          unit_price_paise: this.item(id).price_paise,
          quantity,
          line_total_paise: this.item(id).price_paise * quantity,
        })),
      ),
      estimate: {
        items_total_paise: total,
        cap_paise: CAP,
        cap_ratio_bp: Math.round((total * 10_000) / CAP),
        cap_state: total * 10 >= CAP * 8 ? "warn" : "ok",
        basis: "menu_prices",
      },
      synced_cart: this.synced
        ? {
            synced_at: now(),
            items: this.cartItems(),
            pricing: this.pricing(),
            coupon: this.coupon,
            cap: { cap_paise: CAP, state: "ok" },
            powered_by_swiggy: true,
          }
        : null,
      payment_method: null,
      current_order_id: this.placed() || this.status === "PENDING_PAYMENT" ? ORDER_ID : null,
      split_from_code: null,
      cart_replace_notice: "Syncing replaces everything in your Swiggy cart.",
      updated_at: now(),
    };
  }

  private bump(status = this.status) {
    this.status = status;
    this.version += 1;
  }

  private payment(state: "pending" | "paid") {
    const pending = state === "pending";
    return {
      state,
      bridge_url: pending ? "https://pay.example.test/bridge/e2e" : null,
      next_poll_after_ms: pending ? 5000 : null,
      deadline_at: new Date(Date.now() + 300_000).toISOString(),
      message: pending ? "Waiting for your UPI payment." : "Payment received. Order placed.",
    };
  }

  private order(user: WorldUser) {
    const placed = this.placed();
    return {
      id: ORDER_ID,
      room_code: CODE,
      room_status: this.status,
      is_host: user.id === this.hostId,
      restaurant_name: "Fictional Wraps",
      payment_method: this.method,
      placed_at: placed ? now() : null,
      pricing_snapshot: { items: this.cartItems(), pricing: this.pricing(), coupon: this.coupon },
      pickup: {
        code: placed && !this.handedOver ? PICKUP : null,
        point: this.drop().pickup_point,
        drop: this.drop(),
      },
      eta_text: placed ? "25-30 mins" : null,
      swiggy_status_text: placed ? "Preparing" : null,
      handed_over_at: this.handedOver ? now() : null,
      swiggy_order_ref: user.id === this.hostId ? "A1B2C3" : null,
      payment: this.status === "PENDING_PAYMENT" ? this.payment("pending") : null,
      checking: false,
      powered_by_swiggy: true,
    };
  }

  private splitOut() {
    return {
      order_id: ORDER_ID,
      to_pay_paise: this.toPay(),
      items_total_paise: this.itemsTotal(),
      extras_signed_paise: this.toPay() - this.itemsTotal(),
      rule: "items_plus_equal_extras",
      host_vpa_set: false,
      entries: this.shares().map((s) => ({
        member_id: s.member.id,
        display_name: s.member.name,
        is_host: s.member.id === this.hostId,
        items_subtotal_paise: s.items,
        extras_share_signed_paise: s.extra,
        amount_due_paise: s.due,
        status: s.member.id === this.hostId ? "confirmed" : (this.split[s.member.id] ?? "due"),
        marked_paid_at: null,
        confirmed_at: null,
        upi_link: null,
      })),
      note: "Campus Drop never moves money. Settle with your host directly.",
    };
  }

  handle(
    user: WorldUser,
    method: string,
    path: string,
    query: URLSearchParams,
    body: Record<string, unknown>,
    headers: Record<string, string>,
  ): Reply | null {
    const route = `${method} ${path}`;
    const general = this.general(user, route);
    if (general) return general;
    if (path.startsWith("rooms/") && !this.exists) return fail("not-found", 404);
    return (
      this.roomRoutes(user, route, query, body, headers) ??
      this.orderRoutes(user, route) ??
      this.marshalRoutes(route, body)
    );
  }

  private general(user: WorldUser, route: string): Reply | null {
    switch (route) {
      case "GET campus/today":
        return ok({
          date: this.target.slice(0, 10),
          now: now(),
          campus: { id: "c1", code: "DJSCE", name: "SVKM DJSCE, Mumbai" },
          section: null,
          my_drop: this.drop(),
          drops: [this.drop()],
          has_breaks_today: true,
        });
      case "GET swiggy/addresses":
        return ok({
          addresses: [
            {
              id: "addr1",
              label: "College",
              summary: "Gate 1, SVKM campus",
              is_default: true,
              distance_m: 40,
              near_campus: true,
            },
          ],
          page: 1,
          has_more: false,
          campus_hint: "Pick the saved Swiggy address at SVKM DJSCE Gate 1.",
        });
      case "GET restaurants":
        return ok({
          restaurants: [
            {
              id: "rest1",
              name: "Fictional Wraps",
              cuisines: ["Rolls", "South Indian"],
              rating_text: "4.7",
              eta_text: "20-30 MINS",
              distance_text: "1.7 km",
              cost_for_two_text: "₹200 for two",
              veg_only: null,
            },
          ],
          next_offset: null,
          radius_m: 3000,
          powered_by_swiggy: true,
        });
      case "GET rooms/mine":
        return ok({ rooms: [] });
      case "POST rooms":
        this.exists = true;
        this.hostId = user.id;
        this.members = [user];
        return ok(this.state(user), 201);
      default:
        return null;
    }
  }

  private roomRoutes(
    user: WorldUser,
    route: string,
    query: URLSearchParams,
    body: Record<string, unknown>,
    headers: Record<string, string>,
  ): Reply | null {
    const isMember = this.members.some((m) => m.id === user.id);
    switch (route) {
      case `GET ${ROOM}`:
        return ok({
          preview: {
            code: CODE,
            status: this.status,
            restaurant: { id: "rest1", name: "Fictional Wraps" },
            host_display_name: this.members[0]!.name,
            member_count: this.members.length,
            drop: this.drop(),
            joinable: this.status === "DRAFT",
          },
          state: isMember ? this.state(user) : null,
        });
      case `POST ${ROOM}/join`:
        if (!isMember) {
          this.members.push(user);
          this.bump();
        }
        return ok(this.state(user));
      case `GET ${ROOM}/state`:
        return Number(query.get("since")) === this.version ? { status: 204 } : ok(this.state(user));
      case `GET ${ROOM}/menu`:
        return ok(this.menu());
      case `PUT ${ROOM}/lines`:
        return this.putLines(user, body, headers);
      case `POST ${ROOM}/lock`:
        this.bump("LOCKED");
        return ok(this.state(user));
      case `POST ${ROOM}/sync`:
        this.synced = true;
        this.coupon = null;
        this.bump("SYNCED");
        return ok(this.state(user));
      case `GET ${ROOM}/coupons`:
        return ok({
          payment_method: query.get("payment_method"),
          best: null,
          coupons: [
            {
              code: "SWIGGYIT",
              title: "Suggested offer",
              description: null,
              discount_paise: null,
              applicable: true,
              valid_for: ["COD", "UPI"],
            },
          ],
          hidden_for_cod: 1,
          powered_by_swiggy: true,
        });
      case `POST ${ROOM}/coupon`:
        this.coupon = body.code
          ? { code: String(body.code), title: "Offer", discount_paise: 0, state: "suggested" }
          : null;
        this.bump("SYNCED");
        return ok(this.state(user));
      case `GET ${ROOM}/payment-options`:
        return ok({ cod: true, upi: true, upi_flow: "bridge_qr", default: "COD" });
      case `POST ${ROOM}/confirmation`:
        return this.confirmation(body);
      case `POST ${ROOM}/place`:
        return this.place(headers);
      default:
        return null;
    }
  }

  private menu() {
    return {
      restaurant: { id: "rest1", name: "Fictional Wraps", is_open: true },
      categories: [
        {
          name: "Favourites",
          items: MENU_ITEMS.map((i) => ({
            id: i.id,
            name: i.name,
            description: null,
            price_paise: i.price_paise,
            is_veg: true,
            in_stock: !i.sold_out,
            customisable: Boolean(i.customisable),
            orderable: !i.sold_out,
            default_variation_text: i.default_variation_text ?? null,
          })),
        },
      ],
      page: 1,
      has_more: false,
      powered_by_swiggy: true,
    };
  }

  private putLines(
    user: WorldUser,
    body: Record<string, unknown>,
    headers: Record<string, string>,
  ): Reply {
    if (headers["if-match"]?.replace(/"/g, "") !== String(this.version))
      return fail("version-conflict", 412, { version: this.version });
    const next: Qty = {};
    for (const l of body.lines as { menu_item_id: string; quantity: number }[])
      next[l.menu_item_id] = l.quantity;
    const total = this.itemsTotal() - this.subtotal(this.lines[user.id]) + this.subtotal(next);
    if (total > CAP)
      return fail("cart-cap-exceeded", 409, {
        cap_paise: CAP,
        total_paise: total,
        split_suggested: true,
      });
    this.lines[user.id] = next;
    this.bump();
    return ok(this.state(user));
  }

  private confirmation(body: Record<string, unknown>): Reply {
    this.method = body.payment_method as "COD" | "UPI";
    if (body.expected_to_pay_paise !== this.toPay()) return fail("price-changed", 409);
    this.bump("AWAITING_CONFIRM");
    return ok(
      {
        confirmation_token: `tok-${this.version}`,
        expires_at: new Date(Date.now() + 300_000).toISOString(),
        room_version: this.version,
        summary: {
          restaurant_name: "Fictional Wraps",
          payment_method: this.method,
          drop: this.drop(),
          items: this.cartItems(),
          pricing: this.pricing(),
          coupon: this.coupon,
          shares_preview: this.shares().map((s) => ({
            member_id: s.member.id,
            display_name: s.member.name,
            amount_due_paise: s.due,
          })),
          late_warning: false,
          cancel_note: "To cancel after placing, use the Swiggy app.",
        },
      },
      201,
    );
  }

  private place(headers: Record<string, string>): Reply {
    const key = headers["idempotency-key"];
    if (!key) return fail("precondition-required", 428);
    this.placeCalls += 1;
    const seen = this.placeKeys.get(key);
    if (seen) return seen;
    if (this.status !== "AWAITING_CONFIRM") return fail("already-placed", 409);
    const upi = this.method === "UPI";
    this.bump(upi ? "PENDING_PAYMENT" : "PLACED");
    const reply = ok(
      {
        order_id: ORDER_ID,
        room_status: this.status,
        payment: upi ? this.payment("pending") : null,
        message: upi ? "Complete the payment to place your order." : "Order placed with Swiggy.",
      },
      upi ? 202 : 201,
    );
    this.placeKeys.set(key, reply);
    return reply;
  }

  private orderRoutes(user: WorldUser, route: string): Reply | null {
    if (route.startsWith(`POST ${ORDER}/split/`) && route.endsWith("/mark-paid")) {
      const memberId = route.split("/")[3]!;
      this.split[memberId] = user.id === this.hostId ? "confirmed" : "marked_paid";
      return ok(this.splitOut());
    }
    switch (route) {
      case `GET ${ORDER}`:
        return ok(this.order(user));
      case `GET ${ORDER}/payment-status`: {
        this.paymentChecks += 1;
        const paid = this.paymentChecks >= 2;
        if (paid && this.status === "PENDING_PAYMENT") this.bump("PLACED");
        return ok({
          order_id: ORDER_ID,
          room_status: this.status,
          payment: this.payment(paid ? "paid" : "pending"),
        });
      }
      case `GET ${ORDER}/track`:
        if (this.status === "PLACED") this.bump("TRACKING");
        return ok({
          order_id: ORDER_ID,
          room_status: this.status,
          swiggy_status_text: "Out for delivery",
          eta_text: "10 mins",
          track_url: null,
          fetched_at: now(),
          cached: false,
          next_poll_after_ms: 10000,
          powered_by_swiggy: true,
        });
      case `GET ${ORDER}/split`:
        return ok(this.splitOut());
      default:
        return null;
    }
  }

  private marshalRoutes(route: string, body: Record<string, unknown>): Reply | null {
    const hostFirst = () => this.members[0]!.name.split(" ")[0];
    if (route === "GET marshal/queue") {
      return ok({
        drop: this.drop(),
        generated_at: now(),
        orders: this.placed()
          ? [
              {
                order_id: ORDER_ID,
                short_ref: "WRAP",
                host_first_name: hostFirst(),
                member_count: this.members.length,
                item_count: this.itemCount(),
                room_status: this.status,
                eta_text: "10 mins",
                placed_at: now(),
                handed_over_at: this.handedOver ? now() : null,
              },
            ]
          : [],
        counts: {
          placed: this.placed() && !this.handedOver ? 1 : 0,
          at_point: 0,
          handed_over: this.handedOver ? 1 : 0,
        },
        batching: { available: false, label: "Requires Swiggy dispatch integration" },
      });
    }
    if (route === "POST marshal/handover") {
      if (body.code !== PICKUP) return fail("pickup-code-invalid", 400, { attempts_remaining: 9 });
      this.handedOver = true;
      this.bump("HANDED_OVER");
      return ok({
        order_id: ORDER_ID,
        short_ref: "WRAP",
        host_first_name: hostFirst(),
        item_count: this.itemCount(),
        handed_over_at: now(),
      });
    }
    return null;
  }
}
