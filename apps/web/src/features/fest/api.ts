import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { festApi } from "@/lib/api";
import type { PreorderIn } from "@/lib/api";
import { EVENT_SLUG, RECONCILE_POLL_MS, scenesPollInterval } from "./domain";

export const festKeys = {
  event: ["fest", "event", EVENT_SLUG] as const,
  passes: ["fest", "passes"] as const,
  vendors: ["fest", "vendors"] as const,
  preorders: ["fest", "preorders"] as const,
  queue: (slot: string) => ["fest", "queue", slot] as const,
  nearby: (query: string, collection: string) => ["scenes", "nearby", query, collection] as const,
  sceneEvent: (id: string) => ["scenes", "event", id] as const,
  sceneOrder: (id: string) => ["scenes", "order", id] as const,
  scenePayment: (id: string) => ["scenes", "payment", id] as const,
  dineSearch: (q: string, offset: number) => ["dineout", "search", q, offset] as const,
  dineSlots: (id: string, date: string) => ["dineout", "slots", id, date] as const,
  bookings: ["bookings"] as const,
};

export const useFestEvent = () =>
  useQuery({ queryKey: festKeys.event, queryFn: () => festApi.event(EVENT_SLUG) });

export const usePasses = () => useQuery({ queryKey: festKeys.passes, queryFn: festApi.passes });

export function useRegisterPass() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => festApi.register(EVENT_SLUG),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: festKeys.event });
      void qc.invalidateQueries({ queryKey: festKeys.passes });
    },
  });
}

/* ---------------------------------------------------------------- food court */
export const useVendors = () =>
  useQuery({ queryKey: festKeys.vendors, queryFn: () => festApi.vendors(EVENT_SLUG) });

export const usePreorders = () =>
  useQuery({ queryKey: festKeys.preorders, queryFn: festApi.preorders });

function usePreorderMutation<V, R>(fn: (v: V) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({
    networkMode: "always", // fail at once when offline; never queue a send for later
    mutationFn: fn,
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: festKeys.preorders });
      void qc.invalidateQueries({ queryKey: festKeys.vendors });
    },
  });
}

export const usePlacePreorder = () =>
  usePreorderMutation((v: { body: PreorderIn; key: string }) => festApi.preorder(v.body, v.key));
export const useCancelPreorder = () =>
  usePreorderMutation((id: string) => festApi.cancelPreorder(id));

export const useFestQueue = (slotId: string) =>
  useQuery({
    queryKey: festKeys.queue(slotId),
    queryFn: () => festApi.queue(slotId),
    enabled: Boolean(slotId),
    refetchInterval: 10_000, // our own database only
  });

export function useFestHandover(slotId: string) {
  const qc = useQueryClient();
  return useMutation({
    networkMode: "always",
    mutationFn: (code: string) => festApi.handover(slotId, code),
    onSuccess: () => void qc.invalidateQueries({ queryKey: festKeys.queue(slotId) }),
  });
}

/* ---------------------------------------------------------------- around campus */
export const useNearby = (query: string, collection: string) =>
  useQuery({
    queryKey: festKeys.nearby(query, collection),
    queryFn: () =>
      festApi.nearby({ query: query || undefined, collection: collection || undefined }),
    staleTime: 60_000,
  });

export const useSceneEvent = (id: string) =>
  useQuery({
    queryKey: festKeys.sceneEvent(id),
    queryFn: () => festApi.sceneEvent(id),
    staleTime: 60_000,
  });

/** While the outcome is open the server reconciles at most once per 10 s. */
export const useSceneOrder = (id: string) =>
  useQuery({
    queryKey: festKeys.sceneOrder(id),
    queryFn: () => festApi.sceneOrder(id),
    staleTime: 0,
    refetchInterval: (q) => {
      const s = q.state.data?.status;
      return s === "unknown" || s === "placing" ? RECONCILE_POLL_MS : false;
    },
  });

/** Polls exactly when the server says; stops when it says null. */
export function useScenePayment(id: string, enabled: boolean) {
  const qc = useQueryClient();
  return useQuery({
    queryKey: festKeys.scenePayment(id),
    enabled,
    staleTime: 0,
    queryFn: async () => {
      const out = await festApi.scenePayment(id);
      if (out.status !== "pending_payment")
        void qc.invalidateQueries({ queryKey: festKeys.sceneOrder(id) });
      return out;
    },
    refetchInterval: (q) => scenesPollInterval(q.state.data?.payment),
  });
}

export const useDineSearch = (q: string, offset: number) =>
  useQuery({
    queryKey: festKeys.dineSearch(q, offset),
    queryFn: () => festApi.dineSearch(q, offset),
    enabled: q.length > 0,
    staleTime: 60_000,
  });

export const useDineSlots = (id: string, date: string) =>
  useQuery({
    queryKey: festKeys.dineSlots(id, date),
    queryFn: () => festApi.dineSlots(id, date),
    staleTime: 0,
  });

export const useBookings = () =>
  useQuery({ queryKey: festKeys.bookings, queryFn: festApi.bookings, staleTime: 0 });
