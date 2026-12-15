import { RefreshCw, TriangleAlert, WifiOff } from "lucide-react";
import { isApiError } from "@/lib/api";
import { Button } from "./ui/button";

interface ErrorStateProps {
  error?: unknown;
  title?: string;
  message?: string;
  onRetry?: () => void;
}

/** Error with retry. Shows the correlation ID (never a payload) so support can trace it. */
export function ErrorState({ error, title, message, onRetry }: ErrorStateProps) {
  const api = isApiError(error) ? error : null;
  const offline = api?.slug === "network";
  const Icon = offline ? WifiOff : TriangleAlert;
  return (
    <div role="alert" className="flex flex-col items-center gap-3 px-4 py-10 text-center">
      <span className="flex size-12 items-center justify-center rounded-pill bg-danger/10 text-danger-text">
        <Icon aria-hidden="true" className="size-6" />
      </span>
      <h2 className="text-lg text-ink">{title ?? api?.title ?? "Something went wrong"}</h2>
      <p className="max-w-xs text-sm text-ink-2">
        {message ?? api?.detail ?? "Please try again in a moment."}
      </p>
      {api?.correlationId ? (
        <p className="text-xs text-ink-2">Reference: {api.correlationId}</p>
      ) : null}
      {onRetry ? (
        <Button variant="secondary" onClick={onRetry}>
          <RefreshCw aria-hidden="true" className="size-4" />
          Try again
        </Button>
      ) : null}
    </div>
  );
}
