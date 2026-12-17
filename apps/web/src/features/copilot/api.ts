import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { copilotApi } from "@/lib/api";
import type {
  CurrentPlanOut,
  PlanIn,
  PlanItemOut,
  PlanOut,
  ScheduleIn,
  SwapPreference,
} from "@/lib/api";
import { keys as dropKeys } from "../drop/api";

export const PLAN_KEY = ["copilot", "plan"] as const;

const putPlan = (qc: QueryClient, plan: PlanOut) =>
  qc.setQueryData<CurrentPlanOut>(PLAN_KEY, { plan });

export function useCurrentPlan() {
  return useQuery({
    queryKey: PLAN_KEY,
    queryFn: ({ signal }) => copilotApi.currentPlan(signal),
  });
}

export function useCreatePlan() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: PlanIn) => copilotApi.createPlan(body),
    onSuccess: (plan) => putPlan(qc, plan),
  });
}

export function useSwap(planId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { itemId: string; preference: SwapPreference }) =>
      copilotApi.swap(planId, v.itemId, v.preference),
    onSuccess: (plan) => putPlan(qc, plan),
  });
}

export function useChat() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { message: string; planId: string | undefined }) =>
      copilotApi.chat({ message: v.message, ...(v.planId ? { plan_id: v.planId } : {}) }),
    onSuccess: (out) => {
      if (out.plan) putPlan(qc, out.plan);
      else
        qc.setQueryData<CurrentPlanOut>(PLAN_KEY, (prev) =>
          prev?.plan ? { plan: { ...prev.plan, turns_left_today: out.turns_left_today } } : prev,
        );
    },
  });
}

const withItem = (plan: PlanOut, item: PlanItemOut): PlanOut => ({
  ...plan,
  days: plan.days.map((d) => ({
    ...d,
    slots: d.slots.map((s) => (s.item?.id === item.id ? { ...s, item } : s)),
  })),
});

export function useScheduleLunch(planId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { body: ScheduleIn; key: string }) =>
      copilotApi.scheduleLunch(planId, v.body, v.key),
    onSuccess: (out) => {
      qc.setQueryData<CurrentPlanOut>(PLAN_KEY, (prev) =>
        prev?.plan ? { plan: withItem(prev.plan, out.item) } : prev,
      );
      void qc.invalidateQueries({ queryKey: dropKeys.mine });
      void qc.invalidateQueries({ queryKey: dropKeys.today });
    },
  });
}
