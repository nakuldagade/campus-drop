import { apiJson, apiRequest, setCsrfToken } from "./client";
import type {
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
