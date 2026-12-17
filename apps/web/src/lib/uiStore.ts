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
