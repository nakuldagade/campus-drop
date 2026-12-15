---
name: swiggy-brand-ui
description: Design system and UI rules for the Campus Drop by INNOVENTORS web app - Swiggy-familiar look (orange, near-black ink, cream backgrounds, square buttons, bottom tabs) inspired by mcp.swiggy.com/builders and the Swiggy consumer app, while keeping a distinct identity and following Swiggy brand guidelines for the Powered by Swiggy badge. Use for any frontend screen, component, copy or landing-page work.
---

# Campus Drop UI and brand

## Intent
The app should feel familiar to anyone who uses the Swiggy app, and the landing page should feel close to the Builders Club site. It must still follow Swiggy's brand rules:
- Keep our product identity distinct.
- Show "Powered by Swiggy" next to Swiggy-sourced content.
- Do not recolour or distort the logo.
- Make no "official", "certified" or endorsement claims.

## Name and wordmark
- The app is **"Campus Drop by INNOVENTORS"**. The wordmark is "Campus Drop" in Plus Jakarta Sans 800, ink colour, with a brand-orange dot or scooter mark, and "by INNOVENTORS" in small caps, `--ink-2`.
- Never use "Swiggy" in our own name, logo or page titles. "Swiggy Campus" is only the pitch-deck concept name.
- Browser title: "Campus Drop · by INNOVENTORS". Favicon: our own mark, not Swiggy's.
- Sign-in hint: "Use your SVKM college email (@svkmmumbai.onmicrosoft.com)".

## Tokens (`apps/web/src/design/tokens.css`, mirrored in `tailwind.config.ts`)

> Updated 15 Dec per team decision to match Builders Club; BUILD_PROMPT's #FC8019/#3D4152 superseded. See `docs/adr/0009-visual-style-follows-builders-club.md`.

| Token | Value | Use |
|---|---|---|
| `--brand` | `#FF5200` | Primary actions, highlights, progress (decorative or on dark text only) |
| `--brand-600` | `#E04A00` | Hover and pressed; focus ring |
| `--brand-50` | `#FFEEE4` | Tinted backgrounds, icon badges |
| `--ink` | `#10100F` | Headings, body text, text on orange (about 5.9:1) |
| `--ink-2` | `#57534B` | Secondary text |
| `--brand-text` | `#B83A00` | Any orange used as text (AA: 5.2:1 on cream) |
| `--line` | `#D9D3C8` | Borders and dividers |
| `--bg` / `--bg-2` | `#F7F2EA` / `#F1EDE6` | Cream app and section backgrounds |
| `--dark` / `--dark-2` | `#10100F` / `#191917` | Dark sections, concept banner, footer |
| `--card` | `#FFFFFF` | Cards |
| `--success` / `--success-text` | `#1BA672` / `#0B6643` | Paid, delivered, veg marker / status text |
| `--danger` / `--danger-text` | `#E43B4F` / `#B3213A` | Errors, non-veg marker / status text |
| `--radius` | cards 2px, buttons and inputs 0 (square), pills 999px for icon badges only | |
| `--shadow` | `0 1px 2px rgba(16,16,15,.05), 0 4px 16px rgba(16,16,15,.06)` | |

- **Buttons:** primary is `#FF5200` with `#10100F` text, weight 700, square. Secondary is transparent with a 0.8px ink border at about 35% opacity. The nav CTA is uppercase.
- **Landing H1:** weight 500, ink, with one accent word (use `--brand-text`, not `--brand`, so it meets AA).
- **Primitives:** shadcn/ui on Radix (Button, Input, Label, Checkbox, RadioGroup, Switch, AlertDialog). Native `<select>` for the section picker.

- **Font:** Plus Jakarta Sans (headings 700/800, body 400/500), falling back to Inter and system-ui. **Do not bundle Swiggy's proprietary fonts, or Gilroy (Builders' commercial font).**
- **Type scale:** 12, 14, 16, 18, 22, 28, 36, 48. Body is 14–16 on mobile.
- **Spacing:** a 4 px base. Screen padding is 16 px on mobile and 24 px on desktop.

## Components (shadcn/ui primitives, restyled)
- `RestaurantCard`:
  - Image or placeholder, name, cuisine.
  - Rating pill (green when ≥4), ETA and price-for-one, all exactly as returned by tools.
  - Open/closed state.
- `MenuItemRow`:
  - Veg or non-veg marker (square with a dot, green or red), name, price and description.
  - Add/stepper button in brand orange.
  - Shown greyed out when out of stock.
- `StickyCartBar`: "N items · ₹X | View cart", in brand orange, fixed at the bottom above the tab bar.
- `DropTimeline`:
  - Today's drop windows for my section.
  - **Scooter-on-road progress** to the cut-off, using Framer Motion and respecting reduced motion.
  - A countdown.
- `CapMeter`: progress toward the ₹1,000 cap. Amber at 80%, red and blocking at 100%, with a "Split into two orders" CTA.
- `ConfirmSheet`: an itemised bottom sheet showing per-member shares, fees and `to_pay`. The primary button reads "Confirm and place".
- `PickupCodeCard`: a large 4-digit code, gate 1 map hint and ETA.
- `PoweredBySwiggy`: the square logo plus the text "Powered by Swiggy", exactly.
  - Required near results, cart, confirmation and tracking.
  - Use the full-colour logo as supplied in Swiggy's brand assets, with a backing surface for contrast only.
- `ConceptBanner`: a slim persistent bar reading "Concept by Team INNOVENTORS for Swiggy Food for Thought 2.0. Not an official Swiggy app."
- `BottomTabs`: Home · Drop · Copilot · Fest · Profile, with the active tab in brand orange.
- `EmptyState`, `ErrorState` and `Skeleton` for every async view. `OfflineBanner`.

## Landing page (`/`), in the Builders Club style
1. Hero: headline "Lunch at the gate, on time.", a sub-line, two CTAs ("Open the app", "See how it works") and a stats strip with the team's campus facts.
2. Three steps: Drop → Copilot → Fest.
3. Module cards with icons.
4. How it works (a numbered flow).
5. Team INNOVENTORS.
6. Footer with the concept disclaimer.

## Layout
- Mobile-first at 360–430 px. At 1024 px and above, use a centred 480 px app column on a soft brand-tinted background. The landing page is full width.
- Touch targets are at least 44 px. The focus ring is 2 px brand orange with an offset.

## Copy
- Plain English and short.
- Money is "₹1,25,000" (Indian grouping via `Intl.NumberFormat('en-IN')`). Times are shown in IST as "12:45 pm".
- Never invent discounts, ratings or ETAs. Show only values returned by tools.
- Swiggy-internal concepts (rider batching, Scenes listing) carry the label "Needs Swiggy integration".

## Review checklist (`design-reviewer` agent)
- Badge present on every screen showing Swiggy data.
- Concept banner visible.
- Contrast is at least 4.5:1.
- Every async state is designed.
- No layout shift on load.
- Screenshots at 390 and 1280 px are attached to the review.
