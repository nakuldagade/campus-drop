import type { LucideIcon } from "lucide-react";
import { Inbox } from "lucide-react";
import type { ReactNode } from "react";

interface EmptyStateProps {
  title: string;
  description?: string;
  icon?: LucideIcon;
  action?: ReactNode;
}

export function EmptyState({ title, description, icon: Icon = Inbox, action }: EmptyStateProps) {
  return (
    <div className="flex flex-col items-center gap-3 px-4 py-10 text-center">
      <span className="flex size-12 items-center justify-center rounded-pill bg-brand-50 text-brand-text">
        <Icon aria-hidden="true" className="size-6" />
      </span>
      <h2 className="text-lg text-ink">{title}</h2>
      {description ? <p className="max-w-xs text-sm text-ink-2">{description}</p> : null}
      {action}
    </div>
  );
}
