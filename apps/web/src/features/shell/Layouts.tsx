import { Suspense } from "react";
import { Outlet } from "react-router";
import { BottomTabs } from "@/components/BottomTabs";
import { ConceptBanner } from "@/components/ConceptBanner";
import { OfflineBanner } from "@/components/OfflineBanner";
import { CallPanel } from "@/features/dev/CallPanel";
import { RouteFallback } from "@/components/RouteFallback";

/** Always-on chrome: concept banner and offline notice, then the page. */
export function RootLayout() {
  return (
    <div className="min-h-dvh">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded-input focus:bg-white focus:px-3 focus:py-2"
      >
        Skip to content
      </a>
      <ConceptBanner />
      <OfflineBanner />
      <Outlet />
      {import.meta.env.DEV ? <CallPanel /> : null}
    </div>
  );
}

/** Centred 480 px column at 1024 px and above, on a soft brand-tinted background. */
export function ColumnLayout({ tabs = true }: { tabs?: boolean }) {
  return (
    <div className="bg-brand-50/60 lg:py-4">
      <main
        id="main"
        className={`mx-auto min-h-[calc(100dvh-2rem)] w-full max-w-[var(--column)] bg-bg lg:rounded-card lg:shadow-card ${tabs ? "pb-20" : ""}`}
      >
        <Suspense fallback={<RouteFallback />}>
          <Outlet />
        </Suspense>
      </main>
      {tabs ? <BottomTabs /> : null}
    </div>
  );
}
