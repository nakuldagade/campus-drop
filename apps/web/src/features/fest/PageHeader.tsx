import { ArrowLeft } from "lucide-react";
import { Link } from "react-router";

export function PageHeader({ title, back = "/fest" }: { title: string; back?: string }) {
  return (
    <header className="space-y-1">
      <Link
        to={back}
        className="inline-flex min-h-11 items-center gap-1 text-sm font-semibold text-brand-text"
      >
        <ArrowLeft aria-hidden="true" className="size-4" />
        Back
      </Link>
      <h1 className="text-2xl text-ink">{title}</h1>
    </header>
  );
}
