import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, isApiError } from "@/lib/api";
import type { MeOut } from "@/lib/api";

export const ME_KEY = ["me"] as const;

/** Resolves to the user, or null when signed out (401 is a normal state, not an error). */
export function useMe() {
  return useQuery<MeOut | null>({
    queryKey: ME_KEY,
    queryFn: async ({ signal }) => {
      try {
        return await api.me(signal);
      } catch (e) {
        if (isApiError(e) && e.slug === "unauthenticated") return null;
        throw e;
      }
    },
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: api.logout,
    onSuccess: () => {
      qc.clear();
      qc.setQueryData(ME_KEY, null);
    },
  });
}
