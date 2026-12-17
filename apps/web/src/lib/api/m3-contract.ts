/** M3 (Fest Mode) names, derived from the generated OpenAPI schema. */
import type { components } from "@campus-drop/api-client";

type S = components["schemas"];

export type FestEventOut = S["EventOut"];
export type PassOut = S["PassOut"];
export type PassesOut = S["PassesOut"];
export type VerifyKeyOut = S["VerifyKeyOut"];
export type VerifyIn = S["VerifyIn"];
export type VerifyOut = S["VerifyOut"];
export type VendorsOut = S["VendorsOut"];
export type VendorOut = S["VendorOut"];
export type PickupSlotOut = S["PickupSlotOut"];
export type PreorderIn = S["PreorderIn"];
export type PreorderOut = S["PreorderOut"];
export type PreordersOut = S["PreordersOut"];
export type FestQueueOut = S["FestQueueOut"];
export type FestQueueRowOut = S["FestQueueRowOut"];
export type NearbyOut = S["NearbyOut"];
export type ScenesEventOut = S["ScenesEventOut"];
export type CartIn = S["CartIn"];
export type CartOut = S["CartOut"];
export type ScenesConfirmOut = S["ScenesConfirmOut"];
export type ScenesPlaceOut = S["ScenesPlaceOut"];
export type ScenesOrderOut = S["ScenesOrderOut"];
export type ScenesPaymentStatusOut = S["ScenesPaymentStatusOut"];
export type ScenesPaymentOut = S["ScenesPaymentOut"];
export type DineoutSearchOut = S["DineoutSearchOut"];
export type DineoutSlotsOut = S["DineoutSlotsOut"];
export type DineoutConfirmIn = S["DineoutConfirmIn"];
export type DineoutConfirmOut = S["DineoutConfirmOut"];
export type DineoutBookOut = S["DineoutBookOut"];
export type BookingsOut = S["BookingsOut"];
