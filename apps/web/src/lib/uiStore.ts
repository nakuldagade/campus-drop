import { create } from "zustand";

/** UI-only state. Server state lives in TanStack Query. */
interface DraftStore {
  /** Intended quantities per room code, per menu item, while edits are in flight. */
  drafts: Record<string, Record<string, number>>;
  setQty: (code: string, seed: Record<string, number>, itemId: string, qty: number) => void;
  clear: (code: string) => void;
}

export const useDraftStore = create<DraftStore>((set) => ({
  drafts: {},
  setQty: (code, seed, itemId, qty) =>
    set((s) => {
      const current = { ...(s.drafts[code] ?? seed) };
      if (qty <= 0) delete current[itemId];
      else current[itemId] = qty;
      return { drafts: { ...s.drafts, [code]: current } };
    }),
  clear: (code) =>
    set((s) => {
      const { [code]: _drop, ...rest } = s.drafts;
      void _drop;
      return { drafts: rest };
    }),
}));

const PANEL_KEY = "dev.callPanel.open";

function readPanelOpen(): boolean {
  try {
    return window.localStorage.getItem(PANEL_KEY) === "1";
  } catch {
    return false;
  }
}

/** DEV ONLY: whether the Swiggy call panel is expanded (kept across reloads while recording). */
interface DevPanelStore {
  open: boolean;
  toggle: () => void;
}

export const useDevPanelStore = create<DevPanelStore>((set) => ({
  open: readPanelOpen(),
  toggle: () =>
    set((s) => {
      const open = !s.open;
      try {
        window.localStorage.setItem(PANEL_KEY, open ? "1" : "0");
      } catch {
        // storage unavailable: the panel still toggles for this session
      }
      return { open };
    }),
}));
