import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { navigation } from "@/lib/navigation";
import { ME_KEY } from "../auth/hooks";

export const SWIGGY_STATUS_KEY = ["swiggy", "status"] as const;

export function useSwiggyStatus() {
  return useQuery({ queryKey: SWIGGY_STATUS_KEY, queryFn: api.swiggyStatus });
}

/** GET swiggy/connect, then a full-page navigation to the returned URL. */
export function useConnectSwiggy() {
  return useMutation({
    mutationFn: () => api.swiggyConnect("/profile"),
    onSuccess: (out) => navigation.assign(out.authorize_url),
  });
}

export function useDisconnectSwiggy() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: api.swiggyDisconnect,
    onSuccess: async () => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: SWIGGY_STATUS_KEY }),
        qc.invalidateQueries({ queryKey: ME_KEY }),
      ]);
    },
  });
}

export type SwiggyReturnReason =
  | "access_denied"
  | "state_invalid"
  | "state_expired"
  | "exchange_failed"
  | "upstream_unavailable"
  | "not_signed_in";

export const SWIGGY_REASON_COPY: Record<SwiggyReturnReason, string> = {
  access_denied: "You chose not to allow access, so Swiggy was not connected.",
  state_invalid: "That connection link was not valid. Please start again.",
  state_expired: "The connection link expired. Please start again.",
  exchange_failed: "Swiggy did not accept the connection. Please try again.",
  upstream_unavailable: "Swiggy is not reachable right now. Please try again in a few minutes.",
  not_signed_in: "Your session ended before Swiggy could connect. Sign in and try again.",
};

export function reasonCopy(reason: string | null): string {
  return (
    (reason && SWIGGY_REASON_COPY[reason as SwiggyReturnReason]) ||
    "We could not connect Swiggy. Please try again."
  );
}
