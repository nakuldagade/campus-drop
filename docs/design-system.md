# Design system (web)

Source of truth: `apps/web/src/design/tokens.css`, mapped into Tailwind v4 in `apps/web/src/index.css` (`@theme inline`). Skill: `swiggy-brand-ui`.

## Tokens
Updated 15 Dec 2026 to follow the Builders Club site (team decision, ADR 0009). The earlier `#FC8019` / `#3D4152` palette is superseded.

Brand `#FF5200` (matches the official logo artwork), brand-600 `#E04A00` (hover), brand-50 `#FFEEE4`, ink `#10100F`, ink-2 `#57534B`, line `#D9D3C8`, bg (cream) `#F7F2EA`, bg-2 `#F1EDE6`, card `#FFFFFF`, dark `#10100F` and dark-2 `#191917` for dark sections, success `#1BA672`, danger `#E43B4F`. Radius: cards 2 px, buttons and inputs square, pills only for icon badges. Type scale 12, 14, 16, 18, 22, 28, 36, 48. Font: Plus Jakarta Sans Variable, self-hosted via `@fontsource-variable` (Builders uses Gilroy, a commercial font, which we do not use).

Buttons: primary is `#FF5200` with `#10100F` text, weight 700, square. Secondary is transparent with a 0.8 px ink border at about 35% opacity. The nav CTA is uppercase. Landing H1 is weight 500 with one accent word.

### AA companions
Orange `#FF5200` on cream is about 2.9:1, so it never carries text on its own. Darker companions:

| Token | Value | Use | Contrast |
|---|---|---|---|
| `--on-brand` | `#10100F` | Text on orange buttons | about 5.9:1 |
| `--brand-text` | `#B83A00` | Orange-toned text, links, the H1 accent word, active tab | 5.2:1 on cream, 5.8:1 on white |
| `--focus` | `#E04A00` | 2 px focus ring, 2 px offset | 3.6:1 on cream, 4.1:1 on white |
| `--success-text`, `--danger-text` | `#0B6643`, `#B3213A` | Status text, also on 10% tinted banners | above 4.5:1 |
| `--ink-2` | `#57534B` | Secondary text | about 6:1 on cream |

## Layout
Mobile first at 390 px. From 1024 px the app routes sit in a centred 480 px column on a cream-tinted background; the landing page is full width. Bottom tabs: Home, Drop, Copilot, Fest, Profile. Touch targets are at least 44 px (`min-h-11`).

## Components
`ConceptBanner` (always rendered in `RootLayout`), `Wordmark`, `BottomTabs`, `OfflineBanner`, `EmptyState`, `ErrorState` (retry plus correlation id), `Skeleton` and `LoadingRegion`, `PoweredBySwiggy`, `ScooterRoad` (Framer Motion, static under reduced motion), shadcn/ui on Radix: `ui/button`, `ui/input`, `ui/label`, `ui/checkbox`, `ui/radio-group`, `ui/switch`, `ui/alert-dialog` (delete confirmation), plus `ui/field` (label, input, hint, error) and `ui/card`. The section picker stays a native `<select>`: it gives the best mobile UX and is reliable with assistive tech.

## PoweredBySwiggy
Uses `apps/web/src/assets/brand/swiggy-square.svg` unmodified: 32 px logo and 16 px text (24 and 14 when `compact`), 8 px gap, 8 px clear space on a white surface. The logo is decorative (`alt=""`); the text is the label. Required near Swiggy-sourced results, cart, confirmation and tracking. In M0 it appears on the dev tools page and the Profile Swiggy card.

## Motion and a11y
`prefers-reduced-motion` is honoured globally in `tokens.css` and in `ScooterRoad`. Every async view has loading (skeleton), empty, error with retry, and offline states. Playwright runs axe (WCAG 2.2 AA tags) and fails on serious or critical violations at 390x844 and 1280x800.
