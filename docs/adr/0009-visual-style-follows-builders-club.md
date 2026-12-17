# ADR 0009: Visual style follows the Builders Club site

- Status: Accepted
- Date: 2026-12-15
- Milestone: M0

## Context
- BUILD_PROMPT and the `swiggy-brand-ui` skill specified the Swiggy consumer-app look: `#FC8019` orange, `#3D4152` charcoal, a `#F8F8F8` background and rounded 16 px cards.
- The team then asked us to "go according to https://mcp.swiggy.com/builders/".
- Computed styles measured on that page:
  - Primary button: `#FF5200` background, `#10100F` text, weight 700 to 800, square corners.
  - Secondary button: transparent, 0.8 px border `rgba(23,21,16,0.34)`, square.
  - Ink `#10100F`, cream backgrounds `#F7F2EA` and `#F1EDE6` (hero with a faint grid), dark sections `#10100F` and `#191917`.
  - H1 large at weight 500 with one `#FF5200` accent word.
- Constraints that still apply:
  - The Swiggy brand rules: no imitation of Swiggy's own logo, no proprietary fonts or illustrations, no "official" claims.
  - WCAG 2.2 AA. `#FF5200` on cream is about 2.9:1.

## Decision
- Adopt the Builders Club palette and shape language: brand `#FF5200` (it also matches the official logo artwork), ink `#10100F`, cream backgrounds, dark sections, square buttons and inputs, 2 px cards.
- Keep dark text on orange (about 5.9:1).
- Add darker AA companions for orange used as text or focus: `--brand-text #B83A00` and `--focus #E04A00`.
- Keep Plus Jakarta Sans, self-hosted. Builders uses Gilroy, a commercial font, which we do not bundle.
- Do not copy Builders images, illustrations or the "Builders Club" wordmark. Our wordmark stays "Campus Drop by INNOVENTORS".
- The faint hero grid is our own CSS.
- Use shadcn/ui on Radix for UI primitives (Button, Input, Label, Checkbox, RadioGroup, Switch, AlertDialog). The section picker stays a native `<select>`.

## Alternatives considered
- **Keep the Swiggy consumer-app palette.** Rejected: the team asked for the Builders look.
- **Use `#FF5200` for all orange, including text.** Rejected: it fails AA on cream.
- **Bundle a Gilroy-like font.** Rejected: licensing.
- **Radix Select for the section picker.** Rejected: the native control is better on mobile and with assistive tech.

## Consequences
- `BUILD_PROMPT`'s `#FC8019` and `#3D4152` are superseded. The skill table and `docs/design-system.md` are updated.
- Tokens live in `apps/web/src/design/tokens.css`. Future components must use `--brand-text` for orange text.
- New dependencies: `@radix-ui/react-alert-dialog`, `-checkbox`, `-label`, `-radio-group`, `-slot` and `-switch`.
- Radix form controls need a `ResizeObserver` stub in jsdom tests.
