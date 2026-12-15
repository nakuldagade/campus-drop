import { WifiOff } from "lucide-react";
import { useOnline } from "@/lib/hooks";

export function OfflineBanner() {
  const online = useOnline();
  if (online) return null;
  return (
    <div
      role="status"
      className="flex items-center justify-center gap-2 bg-danger-text px-4 py-2 text-sm font-medium text-white"
    >
      <WifiOff aria-hidden="true" className="size-4" />
      You are offline. Changes will not save until you reconnect.
    </div>
  );
}
