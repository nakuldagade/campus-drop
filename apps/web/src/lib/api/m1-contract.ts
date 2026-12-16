/**
 * TEMPORARY. Hand-typed from docs/api-contract-m1.md because packages/api-client has not been
 * regenerated with the M1 OpenAPI yet. Delete this file, and re-point the aliases in
 * `generated.ts`, as soon as `pnpm -C packages/api-client generate` includes the M1 schemas.
 */
export type RoomStatus =
  | "DRAFT"
  | "LOCKED"
  | "SYNCED"
  | "AWAITING_CONFIRM"
  | "PLACING"
  | "PENDING_PAYMENT"
  | "PLACED"
  | "TRACKING"
  | "AT_POINT"
  | "HANDED_OVER"
  | "CART_CHANGED"
  | "FAILED"
  | "CANCELLED";
export type PaymentMethod = "COD" | "UPI";
export type DropPhase = "open" | "locked" | "delivering" | "closed" | "cancelled";
export type CapState = "ok" | "warn" | "blocked";

export interface PickupPointOut {
  id: string;
  name: string;
  gate_number: number;
}
export interface DropSection {
  id: string;
  code: string;
  name: string;
  is_demo: boolean;
}
export interface DropSummary {
  id: string;
  date: string;
  break_start: string;
  delivery_target: string;
  cutoff_at: string;
  phase: DropPhase;
  sections: DropSection[];
  pickup_point: PickupPointOut;
  open_room_count: number;
  placed_order_count: number;
  batching: { available: false; label: string };
}
export interface CampusToday {
  date: string;
  now: string;
  campus: { id: string; code: string; name: string } | null;
  section: { id: string; code: string; name: string; is_demo: boolean } | null;
  my_drop: DropSummary | null;
  drops: DropSummary[];
  has_breaks_today: boolean;
}

export interface SwiggyAddress {
  id: string;
  label: string | null;
  summary: string;
  is_default: boolean;
  distance_m: number | null;
  near_campus: boolean | null;
}
export interface AddressesOut {
  addresses: SwiggyAddress[];
  page: number;
  has_more: boolean;
  campus_hint: string;
}
export interface RestaurantOut {
  id: string;
  name: string;
  cuisines: string[];
  rating_text: string | null;
  eta_text: string | null;
  distance_text: string | null;
  cost_for_two_text: string | null;
  veg_only: boolean | null;
}
export interface RestaurantsOut {
  restaurants: RestaurantOut[];
  next_offset: number | null;
  radius_m: number;
  powered_by_swiggy: true;
}
export interface MenuItemOut {
  id: string;
  name: string;
  description: string | null;
  price_paise: number;
  is_veg: boolean | null;
  in_stock: boolean;
  customisable: boolean;
  orderable: boolean;
  /**
   * Not in the frozen contract. Live samples show items with default variations are orderable and
   * the backend sends the defaults; when it supplies their names (e.g. "Dal Makhani · Gulab Jamun")
   * we show them under the item. Optional, so it degrades to nothing.
   */
  default_variation_text?: string | null;
}
export interface MenuOut {
  restaurant: { id: string; name: string; is_open: boolean };
  categories: { name: string; items: MenuItemOut[] }[];
  page: number;
  has_more: boolean;
  powered_by_swiggy: true;
}

export interface SyncedCartItem {
  menu_item_id: string;
  name: string;
  quantity: number;
  subtotal_paise: number;
}
export interface CartPricing {
  item_total_paise: number;
  item_total_basis: "post_discount" | "pre_discount" | "unknown";
  fees: { key: string; label: string; amount_paise: number }[];
  to_pay_paise: number;
}
export interface CartCoupon {
  code: string;
  title: string | null;
  discount_paise: number;
  state: "applied" | "suggested";
}
export interface SyncedCartOut {
  synced_at: string;
  items: SyncedCartItem[];
  pricing: CartPricing;
  coupon: CartCoupon | null;
  cap: { cap_paise: number; state: CapState };
  powered_by_swiggy: true;
}
export interface RoomMemberOut {
  member_id: string;
  display_name: string;
  is_host: boolean;
  items_subtotal_paise: number;
  line_count: number;
}
export interface CartLineOut {
  member_id: string;
  menu_item_id: string;
  name: string;
  is_veg: boolean | null;
  unit_price_paise: number;
  quantity: number;
  line_total_paise: number;
}
export interface RoomState {
  id: string;
  code: string;
  invite_path: string;
  version: number;
  status: RoomStatus;
  drop: DropSummary;
  seconds_to_cutoff: number;
  restaurant: { id: string; name: string };
  host: { member_id: string | null; display_name: string };
  me: { member_id: string; is_host: boolean };
  members: RoomMemberOut[];
  lines: CartLineOut[];
  estimate: {
    items_total_paise: number;
    cap_paise: number;
    cap_ratio_bp: number;
    cap_state: CapState;
    basis: "menu_prices";
  };
  synced_cart: SyncedCartOut | null;
  payment_method: PaymentMethod | null;
  current_order_id: string | null;
  split_from_code: string | null;
  cart_replace_notice: string;
  updated_at: string;
}
export interface RoomPreview {
  code: string;
  status: RoomStatus;
  restaurant: { id: string; name: string };
  host_display_name: string;
  member_count: number;
  drop: DropSummary;
  joinable: boolean;
}
export interface RoomGetOut {
  preview: RoomPreview;
  state: RoomState | null;
}
export interface RoomMineItem {
  code: string;
  status: RoomStatus;
  is_host: boolean;
  restaurant_name: string;
  drop: DropSummary;
  current_order_id: string | null;
  updated_at: string;
}
export interface RoomCreateIn {
  drop_id: string;
  restaurant_id: string;
  address_id: string;
  replace_swiggy_cart_ack: true;
  split_from_code?: string;
  move_my_lines?: boolean;
}
export interface LinesPutIn {
  member_id?: string;
  lines: { menu_item_id: string; quantity: number }[];
}
export interface Coupon {
  code: string;
  title: string;
  description: string | null;
  discount_paise: number | null;
  applicable: boolean;
  valid_for: PaymentMethod[] | null;
}
export interface CouponsOut {
  payment_method: PaymentMethod;
  best: Coupon | null;
  coupons: Coupon[];
  hidden_for_cod: number;
  powered_by_swiggy: true;
}
export interface PaymentOptionsOut {
  cod: boolean;
  upi: boolean;
  upi_flow: "bridge_qr" | null;
  default: PaymentMethod;
}
export interface ConfirmationOut {
  confirmation_token: string;
  expires_at: string;
  room_version: number;
  summary: {
    restaurant_name: string;
    payment_method: PaymentMethod;
    drop: DropSummary;
    items: SyncedCartItem[];
    pricing: CartPricing;
    coupon: CartCoupon | null;
    shares_preview: { member_id: string; display_name: string; amount_due_paise: number }[];
    late_warning: boolean;
    cancel_note: string;
  };
}
export type PaymentUiState =
  "pending" | "paid" | "failed" | "cancelled" | "refund_initiated" | "cart_changed" | "unresolved";
export interface PaymentOut {
  state: PaymentUiState;
  bridge_url: string | null;
  next_poll_after_ms: number | null;
  deadline_at: string | null;
  message: string;
}
export interface PlaceOut {
  order_id: string;
  room_status: RoomStatus;
  payment: PaymentOut | null;
  message: string;
}
export interface OrderOut {
  id: string;
  room_code: string;
  room_status: RoomStatus;
  is_host: boolean;
  restaurant_name: string;
  payment_method: PaymentMethod;
  placed_at: string | null;
  pricing_snapshot: { items: SyncedCartItem[]; pricing: CartPricing; coupon: CartCoupon | null };
  pickup: { code: string | null; point: PickupPointOut; drop: DropSummary };
  eta_text: string | null;
  swiggy_status_text: string | null;
  handed_over_at: string | null;
  swiggy_order_ref: string | null;
  payment: PaymentOut | null;
  checking: boolean;
  powered_by_swiggy: true;
}
export interface PaymentStatusOut {
  order_id: string;
  room_status: RoomStatus;
  payment: PaymentOut;
}
export interface TrackOut {
  order_id: string;
  room_status: RoomStatus;
  swiggy_status_text: string | null;
  eta_text: string | null;
  track_url: string | null;
  fetched_at: string;
  cached: boolean;
  next_poll_after_ms: number;
  powered_by_swiggy: true;
}
export type SplitEntryStatus = "due" | "marked_paid" | "confirmed";
export interface SplitEntry {
  member_id: string;
  display_name: string;
  is_host: boolean;
  items_subtotal_paise: number;
  extras_share_signed_paise: number;
  amount_due_paise: number;
  status: SplitEntryStatus;
  marked_paid_at: string | null;
  confirmed_at: string | null;
  upi_link: string | null;
}
export interface SplitOut {
  order_id: string;
  to_pay_paise: number;
  items_total_paise: number;
  extras_signed_paise: number;
  rule: "items_plus_equal_extras" | "proportional_fallback";
  host_vpa_set: boolean;
  entries: SplitEntry[];
  note: string;
}
export interface MarshalOrder {
  order_id: string;
  short_ref: string;
  host_first_name: string;
  member_count: number;
  item_count: number;
  room_status: RoomStatus;
  eta_text: string | null;
  placed_at: string;
  handed_over_at: string | null;
}
export interface MarshalQueueOut {
  drop: DropSummary | null;
  generated_at: string;
  orders: MarshalOrder[];
  counts: { placed: number; at_point: number; handed_over: number };
  batching: { available: false; label: string };
}
export interface HandoverOut {
  order_id: string;
  short_ref: string;
  host_first_name: string;
  item_count: number;
  handed_over_at: string;
}
