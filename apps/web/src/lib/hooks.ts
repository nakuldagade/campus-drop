import { useEffect, useState, useSyncExternalStore } from "react";

function subscribe(cb: () => void) {
  window.addEventListener("online", cb);
  window.addEventListener("offline", cb);
  return () => {
    window.removeEventListener("online", cb);
    window.removeEventListener("offline", cb);
  };
}

export function useOnline(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => navigator.onLine,
    () => true,
  );
}

/** Whole seconds remaining, ticking once a second. `restart(n)` begins a new countdown. */
export function useCountdown(initial = 0): [number, (seconds: number) => void] {
  const [endsAt, setEndsAt] = useState(() => Date.now() + initial * 1000);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (Date.now() >= endsAt) return;
    const id = setInterval(() => {
      setNow(Date.now());
      if (Date.now() >= endsAt) clearInterval(id);
    }, 250);
    return () => clearInterval(id);
  }, [endsAt]);
  const remaining = Math.max(0, Math.ceil((endsAt - now) / 1000));
  return [
    remaining,
    (seconds) => {
      const t = Date.now();
      setNow(t);
      setEndsAt(t + seconds * 1000);
    },
  ];
}

/** Current time in ms, refreshed every `everyMs` (default 1 s). */
export function useNow(everyMs = 1000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), everyMs);
    return () => clearInterval(id);
  }, [everyMs]);
  return now;
}
