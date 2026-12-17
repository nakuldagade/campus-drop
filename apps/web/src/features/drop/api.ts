import {
  type QueryClient,
  useInfiniteQuery,
  useIsMutating,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { dropApi, isApiError } from "@/lib/api";
import type { PaymentMethod, RoomCreateIn, RoomGetOut, RoomState, SplitOut } from "@/lib/api";
import { useDraftStore } from "@/lib/uiStore";
import {
  ORDER_CHECKING_POLL_MS,
  paymentPollInterval,
  roomPollInterval,
  trackPollInterval,
} from "./domain";

/* ---------------------------------------------------------------- keys */
export const keys = {
  today: ["drop", "today"] as const,
  mine: ["drop", "rooms", "mine"] as const,
  addresses: ["swiggy", "addresses"] as const,
  restaurants: (q: string, addressId: string) => ["swiggy", "restaurants", addressId, q] as const,
  room: (code: string) => ["drop", "room", code] as const,
  roomState: (code: string) => ["drop", "room", code, "state"] as const,
  menu: (code: string, q: string) => ["drop", "room", code, "menu", q] as const,
  coupons: (code: string, method: PaymentMethod) =>
    ["drop", "room", code, "coupons", method] as const,
  paymentOptions: (code: string) => ["drop", "room", code, "payment-options"] as const,
  order: (id: string) => ["drop", "order", id] as const,
  payment: (id: string) => ["drop", "order", id, "payment"] as const,
  track: (id: string) => ["drop", "order", id, "track"] as const,
  split: (id: string) => ["drop", "order", id, "split"] as const,
  marshal: ["marshal", "queue"] as const,
};

/** Write a fresh RoomState into every cache that mirrors it. */
export function putRoomState(qc: QueryClient, state: RoomState): void {
  qc.setQueryData(keys.roomState(state.code), state);
  qc.setQueryData<RoomGetOut>(keys.room(state.code), (prev) => (prev ? { ...prev, state } : prev));
  void qc.invalidateQueries({ queryKey: keys.mine });
}

/* ---------------------------------------------------------------- home and discovery */
export function useCampusToday() {
  return useQuery({
    queryKey: keys.today,
    queryFn: ({ signal }) => dropApi.campusToday(signal),
    staleTime: 20_000,
    refetchInterval: 30_000, // pooling counts: our own API, no Swiggy call
  });
}

export function useRoomsMine() {
  return useQuery({ queryKey: keys.mine, queryFn: dropApi.roomsMine, staleTime: 10_000 });
}

export function useAddresses(enabled = true) {
  return useQuery({
    queryKey: keys.addresses,
    queryFn: () => dropApi.addresses(1),
    enabled,
    staleTime: 60_000,
  });
}

export function useRestaurantSearch(q: string, addressId: string | null) {
  return useInfiniteQuery({
    queryKey: keys.restaurants(q, addressId ?? ""),
    queryFn: ({ pageParam }) => dropApi.restaurants(q, addressId ?? "", pageParam),
    initialPageParam: 0,
    getNextPageParam: (last) => last.next_offset ?? undefined,
    enabled: q.trim().length >= 2 && Boolean(addressId),
    staleTime: 60_000,
  });
}

/* ---------------------------------------------------------------- rooms */
export function useCreateRoom() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ body, key }: { body: RoomCreateIn; key: string }) =>
      dropApi.createRoom(body, key),
    onSuccess: (state) => {
      qc.setQueryData(keys.roomState(state.code), state);
      void qc.invalidateQueries({ queryKey: keys.mine });
      void qc.invalidateQueries({ queryKey: keys.today });
    },
  });
}

/** The share-link landing: a preview for anyone, plus state for members. */
export function useRoomPreview(code: string) {
  const qc = useQueryClient();
  return useQuery({
    queryKey: keys.room(code),
    queryFn: async () => {
      const out = await dropApi.room(code);
      if (out.state) qc.setQueryData(keys.roomState(code), out.state);
      return out;
    },
    staleTime: 0,
  });
}

export function useJoinRoom(code: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => dropApi.join(code),
    onSuccess: (state) => putRoomState(qc, state),
  });
}

/**
 * Room state by short polling with `since` (ADR 0014): 204 keeps the cached data, the interval is
 * 2500 ms, polling pauses in a hidden tab (TanStack default) and offline, and stops at
 * PENDING_PAYMENT or later.
 */
export function useRoomState(code: string, enabled = true) {
  const qc = useQueryClient();
  return useQuery({
    queryKey: keys.roomState(code),
    enabled,
    staleTime: 0,
    queryFn: async ({ signal }) => {
      const prev = qc.getQueryData<RoomState>(keys.roomState(code));
      const next = await dropApi.roomState(code, prev?.version, signal);
      if (next) return next;
      if (prev) return prev;
      return (await dropApi.roomState(code, undefined, signal)) as RoomState;
    },
    refetchInterval: (q) => roomPollInterval(q.state.data?.status),
    refetchIntervalInBackground: false,
  });
}

export function useRoomMenu(code: string, q: string, enabled = true) {
  return useInfiniteQuery({
    queryKey: keys.menu(code, q),
    queryFn: ({ pageParam }) => dropApi.roomMenu(code, pageParam, q),
    initialPageParam: 1,
    getNextPageParam: (last) => (last.has_more ? last.page + 1 : undefined),
    enabled,
    staleTime: 5 * 60_000,
  });
}

/**
 * Edits the caller's own lines. Quantities live in a Zustand draft so taps feel instant; the
 * server owns names and prices. Mutations on one room run one at a time (scope), each reads the
 * latest draft and the latest version, and a 412 refetches the state and retries once (ADR 0014).
 */
/** True while this person's cart changes are still on their way to the server. */
export function useSavingLines(code: string) {
  return useIsMutating({ mutationKey: ["lines", code] }) > 0;
}

export function useLineEditor(code: string, state: RoomState) {
  const qc = useQueryClient();
  const draft = useDraftStore((s) => s.drafts[code]);
  const mine = state.lines.filter((l) => l.member_id === state.me.member_id);
  const serverQty: Record<string, number> = Object.fromEntries(
    mine.map((l) => [l.menu_item_id, l.quantity]),
  );
  const qtyMap = draft ?? serverQty;

  const mutation = useMutation({
    mutationKey: ["lines", code],
    scope: { id: `lines-${code}` },
    mutationFn: async () => {
      const desired = useDraftStore.getState().drafts[code];
      if (!desired) return null;
      const body = {
        lines: Object.entries(desired).map(([menu_item_id, quantity]) => ({
          menu_item_id,
          quantity,
        })),
      };
      const current = qc.getQueryData<RoomState>(keys.roomState(code));
      if (current && sameLines(current, desired)) return { state: current, desired };
      const send = () =>
        dropApi.putLines(
          code,
          qc.getQueryData<RoomState>(keys.roomState(code))?.version ?? 0,
          body,
        );
      try {
        return { state: await send(), desired };
      } catch (e) {
        if (isApiError(e) && e.slug === "version-conflict") {
          const fresh = await dropApi.roomState(code);
          if (fresh) qc.setQueryData(keys.roomState(code), fresh);
          return { state: await send(), desired };
        }
        throw e;
      }
    },
    onSuccess: (out) => {
      if (!out) return;
      putRoomState(qc, out.state);
      const now = useDraftStore.getState().drafts[code];
      if (!now || shallowEqual(now, out.desired)) useDraftStore.getState().clear(code);
    },
    onError: () => useDraftStore.getState().clear(code), // snap back to what the server has
  });

  return {
    qty: (itemId: string) => qtyMap[itemId] ?? 0,
    setQty(itemId: string, qty: number) {
      useDraftStore.getState().setQty(code, qtyMap, itemId, qty);
      mutation.mutate();
    },
    error: mutation.error,
    pending: mutation.isPending,
    reset: mutation.reset,
  };
}

function sameLines(state: RoomState, desired: Record<string, number>): boolean {
  const mine = state.lines.filter((l) => l.member_id === state.me.member_id);
  return shallowEqual(Object.fromEntries(mine.map((l) => [l.menu_item_id, l.quantity])), desired);
}
function shallowEqual(a: Record<string, number>, b: Record<string, number>): boolean {
  const ak = Object.keys(a);
  return ak.length === Object.keys(b).length && ak.every((k) => a[k] === b[k]);
}

function useRoomMutation<V = void>(fn: (v: V) => Promise<RoomState>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: fn, onSuccess: (state) => putRoomState(qc, state) });
}

export const useLockRoom = (code: string) => useRoomMutation(() => dropApi.lock(code));
export const useCancelRoom = (code: string) => useRoomMutation(() => dropApi.cancel(code));
export const useSyncRoom = (code: string) => useRoomMutation(() => dropApi.sync(code));
export const useApplyCoupon = (code: string) =>
  useRoomMutation((v: { coupon: string | null; method: PaymentMethod }) =>
    dropApi.applyCoupon(code, v.coupon, v.method),
  );

export function usePaymentOptions(code: string, enabled: boolean) {
  return useQuery({
    queryKey: keys.paymentOptions(code),
    queryFn: () => dropApi.paymentOptions(code),
    enabled,
    staleTime: 30_000,
  });
}

export function useCoupons(
  code: string,
  method: PaymentMethod | null,
  enabled: boolean,
  version: number,
) {
  return useQuery({
    queryKey: [...keys.coupons(code, method ?? "COD"), version],
    queryFn: () => dropApi.coupons(code, method ?? "COD"),
    enabled: enabled && method !== null,
    staleTime: 0,
  });
}

export function useConfirmation(code: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { method: PaymentMethod; toPay: number; version: number }) =>
      dropApi.confirmation(code, {
        payment_method: v.method,
        expected_to_pay_paise: v.toPay,
        expected_version: v.version,
      }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: keys.roomState(code) }),
  });
}

/** The idempotency key is supplied by the ConfirmSheet and never regenerated for one sheet. */
export function usePlaceOrder(code: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { token: string; key: string }) => dropApi.place(code, v.token, v.key),
    onSuccess: () => void qc.invalidateQueries({ queryKey: keys.roomState(code) }),
  });
}

/* ---------------------------------------------------------------- orders */
export function useOrder(id: string) {
  return useQuery({
    queryKey: keys.order(id),
    queryFn: () => dropApi.order(id),
    staleTime: 0,
    // Only while the outcome is unknown; the server throttles the lookup to once per 10 s.
    refetchInterval: (q) => (q.state.data?.checking ? ORDER_CHECKING_POLL_MS : false),
  });
}

/** Polls exactly when the server says (never below 5 s); stops when it says null. */
export function usePaymentStatus(id: string, enabled: boolean) {
  const qc = useQueryClient();
  return useQuery({
    queryKey: keys.payment(id),
    enabled,
    staleTime: 0,
    queryFn: async () => {
      const out = await dropApi.paymentStatus(id);
      if (out.payment.state !== "pending")
        void qc.invalidateQueries({ queryKey: keys.order(id), exact: true });
      return out;
    },
    refetchInterval: (q) => paymentPollInterval(q.state.data?.payment),
  });
}

/** At least 10 s between calls; the server may ask for longer. */
export function useTracking(id: string, enabled: boolean) {
  const qc = useQueryClient();
  return useQuery({
    queryKey: keys.track(id),
    enabled,
    staleTime: 0,
    queryFn: async () => {
      const out = await dropApi.track(id);
      const known = qc.getQueryData<{ room_status: string }>(keys.order(id))?.room_status;
      if (known && known !== out.room_status)
        void qc.invalidateQueries({ queryKey: keys.order(id), exact: true });
      return out;
    },
    refetchInterval: (q) => trackPollInterval(q.state.data),
  });
}

export function useSplit(id: string, enabled: boolean) {
  return useQuery({ queryKey: keys.split(id), queryFn: () => dropApi.split(id), enabled });
}

export function useMarkPaid(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (memberId: string) => dropApi.markPaid(id, memberId),
    onSuccess: (out: SplitOut) => qc.setQueryData(keys.split(id), out),
  });
}

export function useHostVpa(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (vpa: string | null) => dropApi.setHostVpa(id, vpa),
    onSuccess: () => void qc.invalidateQueries({ queryKey: keys.split(id) }),
  });
}

/* ---------------------------------------------------------------- marshal */
export function useMarshalQueue() {
  return useQuery({
    queryKey: keys.marshal,
    queryFn: dropApi.marshalQueue,
    refetchInterval: 10_000, // our own database only
  });
}

export function useHandover() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { dropId: string; code: string }) => dropApi.handover(v.dropId, v.code),
    onSuccess: () => void qc.invalidateQueries({ queryKey: keys.marshal }),
  });
}
