import { apiJson, apiRequest, setCsrfToken } from "./client";
import type {
  AddressesOut,
  CampusToday,
  ConfirmationOut,
  CouponsOut,
  DropSummary,
  HandoverOut,
  LinesPutIn,
  MarshalQueueOut,
  MenuOut,
  OrderOut,
  PaymentMethod,
  PaymentOptionsOut,
  PaymentStatusOut,
  PlaceOut,
  RestaurantsOut,
  RoomCreateIn,
  RoomGetOut,
  RoomMineItem,
  RoomState,
  SplitOut,
  TrackOut,
  DevToolsOut,
  EmailStartOut,
  EmailVerifyOut,
  McpServerName,
  MeOut,
  MeUpdateIn,
  SectionsOut,
  SwiggyConnectOut,
  SwiggyDisconnectOut,
  SwiggyStatusOut,
} from "./generated";
import type {
  ChatIn,
  ChatOut,
  CurrentPlanOut,
  PlanIn,
  PlanOut,
  ScheduleIn,
  ScheduleOut,
  SwapPreference,
} from "./m2-contract";

export const api = {
  emailStart: (email: string) =>
    apiJson<EmailStartOut>("auth/email/start", { method: "POST", body: { email } }),

  async emailVerify(email: string, code: string): Promise<EmailVerifyOut> {
    const out = await apiJson<EmailVerifyOut>("auth/email/verify", {
      method: "POST",
      body: { email, code },
    });
    setCsrfToken(out.csrf_token); // the token rotates on login
    return out;
  },

  async logout(): Promise<void> {
    await apiJson<void>("auth/logout", { method: "POST" });
    setCsrfToken(null);
  },

  me: (signal?: AbortSignal) => apiJson<MeOut>("me", { signal }),
  updateMe: (body: MeUpdateIn) => apiJson<MeOut>("me", { method: "PATCH", body }),

  async exportMe(): Promise<{ blob: Blob; filename: string }> {
    const res = await apiRequest("me/export");
    const disposition = res.headers.get("Content-Disposition") ?? "";
    const filename = /filename="?([^";]+)"?/.exec(disposition)?.[1] ?? "campus-drop-export.json";
    return { blob: await res.blob(), filename };
  },

  async deleteMe(): Promise<void> {
    await apiJson<void>("me", { method: "DELETE" });
    setCsrfToken(null);
  },

  sections: () => apiJson<SectionsOut>("campus/sections"),

  swiggyConnect: (returnTo = "/profile") =>
    apiJson<SwiggyConnectOut>("swiggy/connect", { query: { return_to: returnTo } }),
  swiggyStatus: () => apiJson<SwiggyStatusOut>("swiggy/status"),
  swiggyDisconnect: () => apiJson<SwiggyDisconnectOut>("swiggy/disconnect", { method: "POST" }),

  devTools: (opts: { server?: McpServerName; refresh?: boolean } = {}) =>
    apiJson<DevToolsOut>("dev/swiggy/tools", {
      query: { server: opts.server, refresh: opts.refresh ? true : undefined },
    }),
};

/* ---------------------------------------------------------------- M1: Campus Drop */
const enc = encodeURIComponent;

export const dropApi = {
  campusToday: (signal?: AbortSignal) => apiJson<CampusToday>("campus/today", { signal }),
  drop: (id: string) => apiJson<DropSummary>(`drops/${enc(id)}`),

  addresses: (page = 1) => apiJson<AddressesOut>("swiggy/addresses", { query: { page } }),
  restaurants: (q: string, addressId: string, offset = 0) =>
    apiJson<RestaurantsOut>("restaurants", { query: { q, address_id: addressId, offset } }),

  roomsMine: () => apiJson<{ rooms: RoomMineItem[] }>("rooms/mine"),
  createRoom: (body: RoomCreateIn, idempotencyKey: string) =>
    apiJson<RoomState>("rooms", {
      method: "POST",
      body,
      headers: { "Idempotency-Key": idempotencyKey },
    }),
  room: (code: string) => apiJson<RoomGetOut>(`rooms/${enc(code)}`),
  join: (code: string) => apiJson<RoomState>(`rooms/${enc(code)}/join`, { method: "POST" }),
  roomMenu: (code: string, page: number, q?: string) =>
    apiJson<MenuOut>(`rooms/${enc(code)}/menu`, { query: { page, q: q || undefined } }),

  /** `undefined` means 204: nothing changed since `since`. */
  async roomState(code: string, since?: number, signal?: AbortSignal) {
    const res = await apiRequest(`rooms/${enc(code)}/state`, { query: { since }, signal });
    if (res.status === 204) return undefined;
    return (await res.json()) as RoomState;
  },
  putLines: (code: string, version: number, body: LinesPutIn) =>
    apiJson<RoomState>(`rooms/${enc(code)}/lines`, {
      method: "PUT",
      body,
      headers: { "If-Match": `"${version}"` },
    }),
  lock: (code: string) => apiJson<RoomState>(`rooms/${enc(code)}/lock`, { method: "POST" }),
  cancel: (code: string) => apiJson<RoomState>(`rooms/${enc(code)}/cancel`, { method: "POST" }),
  sync: (code: string) =>
    apiJson<RoomState>(`rooms/${enc(code)}/sync`, {
      method: "POST",
      body: { replace_swiggy_cart_ack: true },
    }),
  coupons: (code: string, method: PaymentMethod) =>
    apiJson<CouponsOut>(`rooms/${enc(code)}/coupons`, { query: { payment_method: method } }),
  applyCoupon: (code: string, couponCode: string | null, method: PaymentMethod) =>
    apiJson<RoomState>(`rooms/${enc(code)}/coupon`, {
      method: "POST",
      body: { code: couponCode, payment_method: method },
    }),
  paymentOptions: (code: string) =>
    apiJson<PaymentOptionsOut>(`rooms/${enc(code)}/payment-options`),
  confirmation: (
    code: string,
    body: {
      payment_method: PaymentMethod;
      expected_to_pay_paise: number;
      expected_version: number;
    },
  ) => apiJson<ConfirmationOut>(`rooms/${enc(code)}/confirmation`, { method: "POST", body }),
  place: (code: string, confirmationToken: string, idempotencyKey: string) =>
    apiJson<PlaceOut>(`rooms/${enc(code)}/place`, {
      method: "POST",
      body: { confirmation_token: confirmationToken },
      headers: { "Idempotency-Key": idempotencyKey },
    }),

  order: (id: string) => apiJson<OrderOut>(`orders/${enc(id)}`),
  paymentStatus: (id: string) => apiJson<PaymentStatusOut>(`orders/${enc(id)}/payment-status`),
  track: (id: string) => apiJson<TrackOut>(`orders/${enc(id)}/track`),
  split: (id: string) => apiJson<SplitOut>(`orders/${enc(id)}/split`),
  markPaid: (id: string, memberId: string) =>
    apiJson<SplitOut>(`orders/${enc(id)}/split/${enc(memberId)}/mark-paid`, { method: "POST" }),
  setHostVpa: (id: string, vpa: string | null) =>
    apiJson<void>(`orders/${enc(id)}/split/host-vpa`, { method: "PUT", body: { vpa } }),

  marshalQueue: () => apiJson<MarshalQueueOut>("marshal/queue"),
  handover: (dropId: string, code: string) =>
    apiJson<HandoverOut>("marshal/handover", {
      method: "POST",
      body: { kind: "drop_order", drop_id: dropId, code },
    }),
};

/* ---------------------------------------------------------------- M2: Budget Copilot */
export const copilotApi = {
  currentPlan: (signal?: AbortSignal) =>
    apiJson<CurrentPlanOut>("copilot/plans/current", { signal }),
  createPlan: (body: PlanIn) => apiJson<PlanOut>("copilot/plan", { method: "POST", body }),
  chat: (body: ChatIn) => apiJson<ChatOut>("copilot/chat", { method: "POST", body }),
  swap: (planId: string, itemId: string, preference: SwapPreference) =>
    apiJson<PlanOut>(`copilot/plans/${enc(planId)}/items/${enc(itemId)}/swap`, {
      method: "POST",
      body: { preference },
    }),
  scheduleLunch: (planId: string, body: ScheduleIn, idempotencyKey: string) =>
    apiJson<ScheduleOut>(`copilot/plans/${enc(planId)}/schedule-lunch`, {
      method: "POST",
      body,
      headers: { "Idempotency-Key": idempotencyKey },
    }),
};
