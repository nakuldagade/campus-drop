/** M1 names used by the web app, derived from the generated OpenAPI schema. */
import type { components } from "@campus-drop/api-client";

type S = components["schemas"];

export type PickupPointOut = S["PickupPointOut"];
export type DropSection = S["DropSectionOut"];
export type DropSummary = S["DropSummary"];
export type DropPhase = DropSummary["phase"];
export type CampusToday = S["TodayOut"];

export type SwiggyAddress = S["AddressOut"];
export type AddressesOut = S["AddressesOut"];
export type RestaurantOut = S["RestaurantOut"];
export type RestaurantsOut = S["RestaurantsOut"];
export type MenuItemOut = S["MenuItemOut"];
export type MenuOut = S["MenuOut"];

export type SyncedCartItem = S["SyncedItemOut"];
export type CartPricing = S["PricingOut"];
export type CartCoupon = S["SyncedCouponOut"];
export type SyncedCartOut = S["SyncedCartOut"];
export type RoomMemberOut = S["RoomMemberOut"];
export type CartLineOut = S["CartLineOut"];
export type RoomState = S["RoomState"];
export type RoomStatus = RoomState["status"];
export type CapState = RoomState["estimate"]["cap_state"];
export type RoomPreview = S["RoomPreview"];
export type RoomGetOut = S["RoomGetOut"];
export type RoomMineItem = S["MineRoomOut"];
export type RoomCreateIn = S["RoomCreateIn"];
export type LinesPutIn = S["LinesPutIn"];
export type Coupon = S["CouponOut"];
export type CouponsOut = S["CouponsOut"];
export type PaymentOptionsOut = S["PaymentOptionsOut"];
export type PaymentMethod = PaymentOptionsOut["default"];
export type ConfirmationOut = S["ConfirmationOut"];
export type PaymentOut = S["PaymentOut"];
export type PaymentUiState = PaymentOut["state"];
export type PlaceOut = S["PlaceOut"];
export type OrderOut = S["OrderOut"];
export type PaymentStatusOut = S["PaymentStatusOut"];
export type TrackOut = S["TrackOut"];
export type SplitEntry = S["SplitEntryOut"];
export type SplitEntryStatus = SplitEntry["status"];
export type SplitOut = S["SplitOut"];
export type MarshalOrder = S["MarshalOrderOut"];
export type MarshalQueueOut = S["MarshalQueueOut"];
export type HandoverOut = S["HandoverOut"];
