# ADR 0023: Content security policy allows inline styles

- Status: Accepted (team decision)
- Date: 2026-12-18

## Context
Under `style-src 'self'`, the browser blocked the `<style>` tag that the dialog library (Radix, through `react-remove-scroll`) injects to stop the page scrolling behind a dialog. All journeys still worked. A nonce would need a per-request server render, which the static nginx host does not do, and the tag's content varies, so a fixed hash does not fit.

## Decision
Set `style-src 'self' 'unsafe-inline'`. Every other directive is unchanged, including `script-src 'self'`.

## Consequences
An HTML injection could add CSS to a page. It still could not run script, and `img-src`, `font-src` and `connect-src` limit where CSS could send data. Revisit if the web app is ever served by something that can set a per-request nonce.
