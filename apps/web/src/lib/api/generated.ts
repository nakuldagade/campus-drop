/**
 * Single module that adapts the generated OpenAPI types (packages/api-client) to the names the
 * web app uses. Do not hand-write API shapes here: derive them from `components["schemas"]`.
 */
import type { components } from "@campus-drop/api-client";

type S = components["schemas"];

export type MeOut = S["MeOut"];
export type SectionSummary = S["SectionSummaryOut"];
export type ConsentState = S["ConsentStateOut"];
export type ConsentsOut = S["ConsentsOut"];
export type CsrfOut = S["CsrfOut"];
export type EmailStartOut = S["EmailStartOut"];
export type EmailVerifyOut = S["EmailVerifyOut"];
export type BreakSlot = S["BreakSlotOut"];
export type SectionOut = S["SectionOut"];
export type SectionsOut = S["SectionsOut"];
export type SwiggyConnectOut = S["ConnectOut"];
export type SwiggyStatusOut = S["StatusOut"];
export type SwiggyDisconnectOut = S["DisconnectOut"];
export type DevTool = S["DevToolOut"];
export type DevServerTools = S["DevServerOut"];
export type DevToolsOut = S["DevToolsOut"];
export type DevCall = S["DevCallOut"];
export type DevCallsOut = S["DevCallsOut"];

export type DietPreference = MeOut["diet_preferences"][number];
export type BaseDiet = Exclude<DietPreference, "high_protein">;
export type RoleName = MeOut["roles"][number];
export type McpServerName = DevServerTools["server"];

/**
 * PATCH /me is a partial update: the server treats absent fields as unchanged, but the generator
 * marks `display_name` required because it has a default. Make every field optional here.
 */
export type MeUpdateIn = Partial<S["MeUpdateIn"]>;

export interface ProblemFieldError {
  loc: (string | number)[];
  msg: string;
  type: string;
}
/**
 * ProblemOut narrowed for the client: `detail` is optional because the client also synthesises
 * problems for network failures, `errors` is the typed Pydantic list, and `report_id` is an
 * extra member sent by some Swiggy errors that the OpenAPI schema does not declare.
 */
export type Problem = Omit<S["ProblemOut"], "detail" | "errors"> & {
  detail?: string;
  errors?: ProblemFieldError[];
  report_id?: string;
};

export * from "./m1-contract";
