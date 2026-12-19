import { CalendarClock, MapPin, Sparkles, Ticket, Truck, Users } from "lucide-react";
import { Suspense } from "react";
import { Link } from "react-router";
import { Wordmark } from "@/components/Wordmark";
import { linkButtonClass } from "@/components/ui/button";
import { lazyPage } from "@/lib/lazyPage";

// The animated road is decorative and pulls in framer-motion, so it loads after the first paint.
const ScooterRoad = lazyPage(() => import("@/components/ScooterRoad"), "ScooterRoad");

export const TEAM = [
  { name: "Paridhi Jain", role: "Team leader" },
  { name: "Nakul Dagade", role: "Member" },
  { name: "Dhruv Sanghavi", role: "Member" },
] as const;

// Campus facts as reported by the team (BUILD_PROMPT section 1). Do not add numbers here.
const FACTS = [
  { value: "About 5,000", label: "students on campus" },
  { value: "1 in 6", label: "students live in PGs (roughly)" },
  { value: "3 gates", label: "riders wait at gates 1 and 2" },
  { value: "1 hour", label: "break, at a different time for each section" },
];

const MODULES = [
  {
    id: "C1",
    name: "Campus Drop",
    icon: Truck,
    text: "Group orders timed to your section's break. One pickup point at gate 1, a 4-digit pickup code and an automatic bill split.",
  },
  {
    id: "C2",
    name: "Budget Copilot",
    icon: Sparkles,
    text: "Plans a week of meals within your budget and diet, from live menus. It never orders without your confirmation.",
  },
  {
    id: "C3",
    name: "Fest Mode",
    icon: Ticket,
    text: "Trinity pass registration with a QR pass, food-court pre-orders and post-fest tables. Trinity runs 17 to 19 Mar 2027.",
  },
];

const STEPS = [
  "Sign in with your SVKM college email.",
  "Pick your section. That sets your break time.",
  "Join your section's drop and add your items before the cut-off.",
  "The bill splits automatically. Collect at gate 1 with your 4-digit code.",
];

const JOURNEY = [
  { icon: Truck, title: "Drop", text: "Order together, collect together." },
  { icon: Sparkles, title: "Copilot", text: "Plan the week within budget." },
  { icon: Ticket, title: "Fest", text: "Passes and food for Trinity." },
];

export function LandingPage() {
  return (
    <div className="bg-bg text-ink">
      <header className="mx-auto flex max-w-5xl items-center justify-between px-4 py-4 lg:px-6">
        <Link to="/" className="min-h-11">
          <Wordmark />
        </Link>
        <Link to="/signin" className={`${linkButtonClass("secondary")} uppercase tracking-wide`}>
          Sign in
        </Link>
      </header>

      <main id="main">
        <section className="hero-grid">
          <div className="mx-auto max-w-5xl space-y-6 px-4 pb-10 pt-6 lg:px-6 lg:pt-14">
            <p className="inline-block rounded-pill bg-brand-50 px-3 py-1 text-sm font-bold text-brand-text">
              For SVKM DJSCE, Mumbai students
            </p>
            <h1 className="max-w-2xl text-4xl font-medium leading-tight text-ink lg:text-5xl">
              Lunch at the gate, <span className="text-brand-text">on time.</span>
            </h1>
            <p className="max-w-xl text-lg text-ink-2">
              Order with your section for your own break. One pickup point, one code, one fair
              split.
            </p>
            <div className="flex flex-wrap gap-3">
              <Link to="/app" className={linkButtonClass("primary")}>
                Open the app
              </Link>
              <a href="#how" className={linkButtonClass("secondary")}>
                See how it works
              </a>
            </div>
            <Suspense fallback={<div aria-hidden="true" className="h-20 rounded-card bg-dark" />}>
              <ScooterRoad />
            </Suspense>
            <dl
              className="grid grid-cols-2 gap-3 lg:grid-cols-4"
              aria-label="Campus facts, as reported by the team"
            >
              {FACTS.map((f) => (
                <div
                  key={f.label}
                  className="rounded-card border border-line bg-card p-4 shadow-card"
                >
                  <dt className="order-2 text-sm text-ink-2">{f.label}</dt>
                  <dd className="text-xl font-extrabold text-ink">{f.value}</dd>
                </div>
              ))}
            </dl>
          </div>
        </section>

        <section
          aria-labelledby="journey-h"
          className="mx-auto max-w-5xl space-y-4 px-4 py-8 lg:px-6"
        >
          <h2 id="journey-h" className="text-2xl">
            Drop, then Copilot, then Fest
          </h2>
          <ol className="grid gap-3 md:grid-cols-3">
            {JOURNEY.map((j, i) => (
              <li key={j.title} className="flex items-center gap-3 rounded-card bg-brand-50 p-4">
                <span className="flex size-10 items-center justify-center rounded-pill bg-white text-brand-text">
                  <j.icon aria-hidden="true" className="size-5" />
                </span>
                <span>
                  <span className="block font-extrabold">
                    {i + 1}. {j.title}
                  </span>
                  <span className="text-sm text-ink-2">{j.text}</span>
                </span>
              </li>
            ))}
          </ol>
        </section>

        <section
          aria-labelledby="modules-h"
          className="mx-auto max-w-5xl space-y-4 px-4 py-8 lg:px-6"
        >
          <h2 id="modules-h" className="text-2xl">
            Three modules, one app
          </h2>
          <ul className="grid gap-4 md:grid-cols-3">
            {MODULES.map((m) => (
              <li key={m.id} className="rounded-card border border-line bg-card p-5 shadow-card">
                <span className="flex size-11 items-center justify-center rounded-input bg-brand-50 text-brand-text">
                  <m.icon aria-hidden="true" className="size-6" />
                </span>
                <p className="mt-3 text-sm font-bold text-brand-text">{m.id}</p>
                <h3 className="text-lg">{m.name}</h3>
                <p className="mt-1 text-sm text-ink-2">{m.text}</p>
              </li>
            ))}
          </ul>
        </section>

        <section id="how" aria-labelledby="how-h" className="bg-dark text-white">
          <div className="mx-auto max-w-5xl space-y-4 px-4 py-10 lg:px-6">
            <h2 id="how-h" className="text-2xl">
              How it works
            </h2>
            <ol className="grid gap-3 md:grid-cols-2">
              {STEPS.map((s, i) => (
                <li
                  key={s}
                  className="flex items-start gap-3 rounded-card border border-white/15 bg-dark-2 p-4"
                >
                  <span
                    aria-hidden="true"
                    className="flex size-8 shrink-0 items-center justify-center rounded-pill bg-brand font-extrabold text-on-brand"
                  >
                    {i + 1}
                  </span>
                  <span>{s}</span>
                </li>
              ))}
            </ol>
            <p className="flex items-center gap-2 text-sm text-white/80">
              <CalendarClock aria-hidden="true" className="size-4" />
              <MapPin aria-hidden="true" className="size-4" />
              Pickup at gate 1. Orders are placed only after you confirm.
            </p>
          </div>
        </section>

        <section aria-labelledby="team-h" className="mx-auto max-w-5xl space-y-4 px-4 py-8 lg:px-6">
          <h2 id="team-h" className="flex items-center gap-2 text-2xl">
            <Users aria-hidden="true" className="size-6 text-brand-text" />
            Team INNOVENTORS
          </h2>
          <p className="text-ink-2">B.Tech students at DJSCE, Mumbai.</p>
          <ul className="grid gap-3 md:grid-cols-3">
            {TEAM.map((t) => (
              <li key={t.name} className="rounded-card border border-line bg-card p-4">
                <p className="font-extrabold">{t.name}</p>
                <p className="text-sm text-ink-2">{t.role}</p>
              </li>
            ))}
          </ul>
        </section>
      </main>

      <footer className="mt-8 bg-banner px-4 py-8 text-white">
        <div className="mx-auto max-w-5xl space-y-2 lg:px-6">
          <p className="font-extrabold">Campus Drop by INNOVENTORS</p>
          <p className="max-w-2xl text-sm text-white/85">
            A concept by Team INNOVENTORS (SVKM DJSCE, Mumbai) for Swiggy Food for Thought 2.0. This
            is not an official Swiggy app and is not endorsed by Swiggy. Swiggy names and logos
            belong to their owners.
          </p>
        </div>
      </footer>
    </div>
  );
}
