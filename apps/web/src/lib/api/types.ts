/**
 * Thin typed mirror of docs/api-contract-m0.md.
 * TODO: switch to the generated types in packages/api-client once it contains these
 * endpoints (`pnpm -C packages/api-client generate`), then delete this file.
 */
export type UUID = string;
export type DateTime = string;

export type DietPreference = "veg" | "jain" | "eggetarian" | "non_veg" | "high_protein";
export type BaseDiet = Exclude<DietPreference, "high_protein">;
export type RoleName = "marshal" | "admin";

export interface SectionSummary {
  id: UUID;
  code: string;
  name: string;
  campus_code: string;
  is_demo: boolean;
}

export interface ConsentState {
  granted: boolean;
  version: string;
  updated_at: DateTime;
}
export interface ConsentsOut {
  essential: ConsentState;
  analytics: ConsentState;
}

export interface MeOut {
  id: UUID;
  email: string;
  display_name: string | null;
  section: SectionSummary | null;
  diet_preferences: DietPreference[];
  roles: RoleName[];
  consents: ConsentsOut;
  swiggy_connected: boolean;
  profile_complete: boolean;
  created_at: DateTime;
}

export interface CsrfOut {
  csrf_token: string;
}
export interface EmailStartOut {
  status: "sent";
  expires_in_seconds: number;
  resend_after_seconds: number;
}
export interface EmailVerifyOut {
  me: MeOut;
  csrf_token: string;
}

export interface MeUpdateIn {
  display_name?: string;
  section_id?: UUID | null;
  diet_preferences?: DietPreference[];
  consents?: { analytics: boolean };
}

export interface BreakSlot {
  weekday: 0 | 1 | 2 | 3 | 4 | 5 | 6;
  start_time: string;
  end_time: string;
}
export interface SectionOut {
  id: UUID;
  code: string;
  name: string;
  is_demo: boolean;
  campus: { id: UUID; code: string; name: string };
  break_slots: BreakSlot[];
}
export interface SectionsOut {
  sections: SectionOut[];
}

export interface SwiggyConnectOut {
  authorize_url: string;
  expires_at: DateTime;
}
export interface SwiggyStatusOut {
  connected: boolean;
  connected_at: DateTime | null;
  expires_at: DateTime | null;
  scope: string | null;
}
export interface SwiggyDisconnectOut {
  connected: false;
  upstream_revoked: boolean;
}

export type McpServerName = "food" | "im" | "dineout" | "scenes";
export interface DevTool {
  name: string;
  title: string | null;
  description: string | null;
  input_schema: Record<string, unknown>;
  output_schema: Record<string, unknown> | null;
  annotations: Record<string, unknown> | null;
}
export interface DevServerTools {
  server: McpServerName;
  status: "ok" | "error";
  cached: boolean;
  fetched_at: DateTime | null;
  tool_count: number;
  tools: DevTool[];
  error: { type: string; title: string } | null;
}
export interface DevToolsOut {
  mode: "fake" | "live";
  generated_at: DateTime;
  servers: DevServerTools[];
}

export interface ProblemFieldError {
  loc: (string | number)[];
  msg: string;
  type: string;
}
export interface Problem {
  type: string;
  title: string;
  status: number;
  detail?: string;
  correlation_id?: string;
  errors?: ProblemFieldError[];
  retry_after_seconds?: number;
  report_id?: string;
}
