import type {
  CartPricing,
  DropSummary,
  OrderOut,
  PaymentOut,
  RoomState,
  SplitOut,
  SyncedCartOut,
} from "@/lib/api";

export const HOST_ID = "aaaaaaaa-0000-4000-8000-000000000001";
export const MEMBER_ID = "bbbbbbbb-0000-4000-8000-000000000002";

export function makeDrop(over: Partial<DropSummary> = {}): DropSummary {
  return {
    id: "d0000000-0000-4000-8000-000000000001",
    date: "2026-12-16",
    break_start: "12:45",
    delivery_target: "2026-12-16T07:20:00Z",
    cutoff_at: "2026-12-16T06:45:00Z",
    phase: "open",
    sections: [{ id: "s1", code: "DEMO-A", name: "Demo Section A", is_demo: true }],
    pickup_point: { id: "p1", name: "Gate 1", gate_number: 1 },
    open_room_count: 2,
    placed_order_count: 0,
    batching: { available: false, label: "Requires Swiggy dispatch integration" },
    ...over,
  };
}

export const PRICING: CartPricing = {
  item_total_paise: 45000,
  item_total_basis: "post_discount",
  fees: [
    { key: "delivery_fee", label: "Delivery fee", amount_paise: 3000 },
    { key: "gst", label: "GST and charges", amount_paise: 2250 },
  ],
  to_pay_paise: 50250,
};

export function makeSynced(over: Partial<SyncedCartOut> = {}): SyncedCartOut {
  return {
    synced_at: "2026-12-16T06:00:00Z",
    items: [{ menu_item_id: "m1", name: "Paneer wrap", quantity: 3, subtotal_paise: 45000 }],
    pricing: PRICING,
    coupon: null,
    cap: { cap_paise: 100000, state: "ok" },
    powered_by_swiggy: true,
    ...over,
  };
}

export function makeRoom(over: Partial<RoomState> = {}): RoomState {
  return {
    id: "r0000000-0000-4000-8000-000000000001",
    code: "7K3QMD",
    invite_path: "/r/7K3QMD",
    version: 3,
    status: "DRAFT",
    drop: makeDrop(),
    seconds_to_cutoff: 1800,
    restaurant: { id: "rest1", name: "Fictional Wraps" },
    host: { member_id: HOST_ID, display_name: "Asha" },
    me: { member_id: HOST_ID, is_host: true },
    members: [
      {
        member_id: HOST_ID,
        display_name: "Asha",
        is_host: true,
        items_subtotal_paise: 30000,
        line_count: 1,
      },
      {
        member_id: MEMBER_ID,
        display_name: "Ravi",
        is_host: false,
        items_subtotal_paise: 15000,
        line_count: 1,
      },
    ],
    lines: [
      {
        member_id: HOST_ID,
        menu_item_id: "m1",
        name: "Paneer wrap",
        is_veg: true,
        unit_price_paise: 15000,
        quantity: 2,
        line_total_paise: 30000,
      },
      {
        member_id: MEMBER_ID,
        menu_item_id: "m1",
        name: "Paneer wrap",
        is_veg: true,
        unit_price_paise: 15000,
        quantity: 1,
        line_total_paise: 15000,
      },
    ],
    estimate: {
      items_total_paise: 45000,
      cap_paise: 100000,
      cap_ratio_bp: 4500,
      cap_state: "ok",
      basis: "menu_prices",
    },
    synced_cart: null,
    payment_method: null,
    current_order_id: null,
    split_from_code: null,
    cart_replace_notice: "Syncing replaces everything in your Swiggy cart.",
    updated_at: "2026-12-16T06:00:00Z",
    ...over,
  };
}

export function makePayment(over: Partial<PaymentOut> = {}): PaymentOut {
  return {
    state: "pending",
    bridge_url: "https://pay.example.test/bridge/abc",
    next_poll_after_ms: 5000,
    deadline_at: "2026-12-16T06:10:00Z",
    message: "Waiting for your UPI payment.",
    ...over,
  };
}

export function makeOrder(over: Partial<OrderOut> = {}): OrderOut {
  return {
    id: "o0000000-0000-4000-8000-000000000001",
    room_code: "7K3QMD",
    room_status: "PLACED",
    is_host: true,
    restaurant_name: "Fictional Wraps",
    payment_method: "COD",
    placed_at: "2026-12-16T06:05:00Z",
    pricing_snapshot: { items: makeSynced().items, pricing: PRICING, coupon: null },
    pickup: { code: "4729", point: makeDrop().pickup_point, drop: makeDrop() },
    eta_text: "25-30 mins",
    swiggy_status_text: "Preparing",
    handed_over_at: null,
    swiggy_order_ref: "A1B2C3",
    payment: null,
    checking: false,
    powered_by_swiggy: true,
    ...over,
  };
}

export function makeSplit(over: Partial<SplitOut> = {}): SplitOut {
  return {
    order_id: "o0000000-0000-4000-8000-000000000001",
    to_pay_paise: 50250,
    items_total_paise: 45000,
    extras_signed_paise: 5250,
    rule: "items_plus_equal_extras",
    host_vpa_set: true,
    entries: [
      {
        member_id: HOST_ID,
        display_name: "Asha",
        is_host: true,
        items_subtotal_paise: 30000,
        extras_share_signed_paise: 2625,
        amount_due_paise: 32625,
        status: "confirmed",
        marked_paid_at: null,
        confirmed_at: "2026-12-16T06:05:00Z",
        upi_link: null,
      },
      {
        member_id: MEMBER_ID,
        display_name: "Ravi",
        is_host: false,
        items_subtotal_paise: 15000,
        extras_share_signed_paise: 2625,
        amount_due_paise: 17625,
        status: "due",
        marked_paid_at: null,
        confirmed_at: null,
        upi_link: "upi://pay?pa=asha%40okbank&pn=Asha&am=176.25&cu=INR&tn=Campus%20Drop%20ABCD",
      },
    ],
    note: "Campus Drop never moves money. Settle with your host directly.",
    ...over,
  };
}
