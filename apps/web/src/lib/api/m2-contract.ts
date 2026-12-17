/** M2 (Budget Copilot) names, derived from the generated OpenAPI schema. */
import type { components } from "@campus-drop/api-client";

type S = components["schemas"];

export type PlanOut = S["PlanOut"];
export type PlanItemOut = S["PlanItemOut"];
export type PlanDietLabel = PlanItemOut["diet_labels"][number];
export type CurrentPlanOut = S["CurrentPlanOut"];
export type PlanIn = S["PlanIn"];
export type ChatIn = S["ChatIn"];
export type ChatOut = S["ChatOut"];
export type SwapPreference = S["SwapIn"]["preference"];
export type ScheduleIn = S["ScheduleIn"];
export type ScheduleOut = S["ScheduleOut"];
