/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL: string;
  /** Dev build only: "true" shows the Swiggy calls panel. Anything else hides it. */
  readonly VITE_SHOW_CALL_PANEL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
