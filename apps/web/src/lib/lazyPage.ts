import { lazy } from "react";
import type { ComponentType, LazyExoticComponent } from "react";

/** Seam for tests: jsdom cannot intercept `location.reload`. */
export const pageReload = { now: (): void => window.location.reload() };

const RELOAD_KEY = "chunk-reload-at";
const RELOAD_WINDOW_MS = 30_000;

/** True when `value` is a recent timestamp string: we already reloaded for a chunk error. */
function reloadedRecently(value: string | null, now: number): boolean {
  const at = Number(value);
  return Number.isFinite(at) && at > 0 && now - at < RELOAD_WINDOW_MS;
}

/**
 * Lazy-load a page that is a named export. After a redeploy a tab that is still open asks for a
 * chunk file that no longer exists, so the import fails. Reload once to pick up the new build; if
 * that fails again within 30 s, surface the error instead of looping.
 */
export function lazyPage<K extends string, M extends Record<K, ComponentType>>(
  load: () => Promise<M>,
  name: K,
): LazyExoticComponent<M[K]> {
  return lazy(async () => {
    try {
      const module = await load();
      window.sessionStorage.removeItem(RELOAD_KEY);
      return { default: module[name] };
    } catch (error) {
      const now = Date.now();
      if (!reloadedRecently(window.sessionStorage.getItem(RELOAD_KEY), now)) {
        window.sessionStorage.setItem(RELOAD_KEY, String(now));
        pageReload.now();
        return new Promise<never>(() => undefined); // the page is going away; show the fallback
      }
      throw error;
    }
  });
}
