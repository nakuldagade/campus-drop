# Design system (web)

Source of truth: `apps/web/src/design/tokens.css`, mapped into Tailwind v4 in `apps/web/src/index.css` (`@theme inline`). Skill: `swiggy-brand-ui`.

## Tokens
Brand `#FC8019`, brand-600 `#E5700F`, brand-50 `#FFF1E6`, ink `#3D4152`, ink-2 `#686B78`, line `#E9E9EB`, bg `#F8F8F8`, card `#FFFFFF`, success `#1BA672`, danger `#E43B4F`. Radius 16 (cards), 12 (inputs), 999 (pills). Type scale 12, 14, 16, 18, 22, 28, 36, 48. Font: Plus Jakarta Sans Variable, self-hosted via `@fontsource-variable` (no Google Fonts request).

### AA companions (a deliberate deviation from the skill table)
Brand orange on white is 2.4:1, so it cannot carry text or a focus indicator. The skill's values are kept, with darker companions where text or focus needs contrast:

| Token | Value | Use | Contrast |
|---|---|---|---|
| `--on-brand` | `#1B1E28` | Text on orange buttons | about 6.3:1 |
| `--brand-text` | `#A84400` | Orange-toned text, links, active tab | about 6:1 on white |
| `--focus` | `#D96A0B` | 2 px focus ring, 2 px offset | at least 3:1 on white and `--bg` |
| `--success-text`, `--danger-text` | `#0F7A53`, `#C42B3F` | Status text | above 4.5:1 |
| `--banner-bg` | `#2B2E3B` | Concept banner and footer, white text | above 9:1 |

## Layout
Mobile first at 390 px. From 1024 px the app routes sit in a centred 480 px column on a brand-tinted background; the landing page is full width. Bottom tabs: Home, Drop, Copilot, Fest, Profile. Touch targets are at least 44 px (`min-h-11`).

## Components
`ConceptBanner` (always rendered in `RootLayout`), `Wordmark`, `BottomTabs`, `OfflineBanner`, `EmptyState`, `ErrorState` (retry plus correlation id), `Skeleton` and `LoadingRegion`, `PoweredBySwiggy`, `ScooterRoad` (Framer Motion, static under reduced motion), `ui/button`, `ui/field`, `ui/card`, `ui/modal`.

## PoweredBySwiggy
Uses `apps/web/src/assets/brand/swiggy-square.svg` unmodified: 32 px logo and 16 px text (24 and 14 when `compact`), 8 px gap, 8 px clear space on a white surface. The logo is decorative (`alt=""`); the text is the label. Required near Swiggy-sourced results, cart, confirmation and tracking. In M0 it appears on the dev tools page and the Profile Swiggy card.

## Motion and a11y
`prefers-reduced-motion` is honoured globally in `tokens.css` and in `ScooterRoad`. Every async view has loading (skeleton), empty, error with retry, and offline states. Playwright runs axe (WCAG 2.2 AA tags) and fails on serious or critical violations at 390x844 and 1280x800.
