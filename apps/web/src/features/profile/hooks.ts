import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { MeUpdateIn } from "@/lib/api";
import { ME_KEY } from "../auth/hooks";

export function useSections() {
  return useQuery({
    queryKey: ["campus", "sections"],
    queryFn: api.sections,
    staleTime: 5 * 60_000,
  });
}

export function useUpdateMe() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: MeUpdateIn) => api.updateMe(body),
    onSuccess: (me) => qc.setQueryData(ME_KEY, me),
  });
}

export function useDeleteAccount() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: api.deleteMe,
    onSuccess: () => {
      qc.clear();
      qc.setQueryData(ME_KEY, null);
    },
  });
}
