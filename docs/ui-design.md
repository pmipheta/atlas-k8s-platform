# Operator console redesign

Redesigned the authenticated /ui console using a documented design system. **Final direction is light-only** after learner explicitly rejected dark theme; see the light override in the persisted page file. The design system is persisted in [design-system/atlas-incident-console/MASTER.md](../design-system/atlas-incident-console/MASTER.md) with a page override in [pages/console.md](../design-system/atlas-incident-console/pages/console.md).

## Queries and decisions

1. Design system: "operations incident response dashboard internal tool dark" with variance 6, motion 4, density 8. Selected App Shell (sidebar + data table + detail panel), dark OLED-style operational palette, dense spacing, KPI strip.
2. Targeted style query "professional operations dashboard dense dark data" returned active `data-dense-dashboard` — adopted compact grid, KPI widgets, table, filter sidebar, responsive overflow.
3. Targeted typography "dashboard data dense technical readable" returned "Dashboard Data" (Fira Code + Fira Sans). Adopted with system fallbacks and **no external Google Fonts fetch**, because CSP is same-origin and deployment may be private/offline.
4. UX "form validation error summary inline feedback" returned focusable error summary, inline errors with aria-describedby, preserve input after failed submit. Implemented in service/incident dialogs and timeline update form; reset only on success.
5. UX "visible focus keyboard touch target size" returned visible focus rings and web target sizing. Implemented :focus-visible ring, 44px mobile rail actions, keyboard-selectable table rows, native dialog, reduced-motion support.

## Implemented interface

- Light operations App Shell: sticky sidebar brand/status/actions/anchors, sticky topbar, version from API root.
- KPI strip: Open incidents, Resolved, Registered services.
- Incident queue: live search across title/ID/service, status and severity filters, result count, accessible table with selected row state.
- Detail panel: severity/status badges, durable timeline, inline update form for non-resolved incidents.
- Native dialogs: Register service / Open incident with client validation, focusable error summary linking to invalid fields, inline messages, values preserved on failure.
- Public read-only view: anonymous loads show Read-only demo and hide write controls until Admin sign in; the admin token is kept in tab-scoped sessionStorage.
- Service registry chips and empty/loading/error states.
- Strict CSP remains no inline scripts/styles; same-origin JS/CSS only, DOM built with textContent, no untrusted HTML injection.
- Responsive breakpoints 1120/760/420px; table simplifies on mobile, stack detail below queue; skip link, visible labels, aria-live notices, text + shape badges never color alone.

## Validation

- Node syntax check app/atlas_incident/static/app.js passed.
- Auth/UI tests assert CSP/title/assets, no unsafe-inline, textContent-only DOM behavior, plus design markers: skip link, aria-live, dialog, caption, aria-describedby, reduced motion, focus-visible, Fira fallback tokens, no external https assets.
- Rendered isolated localhost memory-mode preview with sample incidents at1440×1000 and500×1000 headless Chrome. Desktop shows populated dense table,badges,KPIs,service registry and empty detail prompt; compact view reflows top rail,stacked controls and hides last-updated column without horizontal clipping. Screenshots: [desktop](evidence/ui/console-desktop-1440.png), [compact](evidence/ui/console-compact-500.png). Preview seed data is illustrative local-only and not live AWS evidence.
- Initial preview using credentials embedded in URL was blocked by Chrome fetch credentials restriction; switched local preview harness to no-auth memory mode solely for screenshots. Authenticated HTTPS behavior remains covered by earlier live ingress record and auth tests.
- Live v0.8.0 published and retested successfully on2026-12-25: real Multi-AZ failover with authenticated load, zero original Pod restarts, light UI/API persisted data afterward. See [verified live record](resilience-verified.md).
## Light-only revision

Follow-up targeted queries: `"light professional operations dashboard data dense" --domain style` returned active `data-dense-dashboard` with light mode supported; `"light operations dashboard professional green amber slate" --domain color` returned industrial slate + stock green palette (#334155/#475569/#059669 on #F8FAFC,#FFFFFF cards,#0F172A text); `"light mode contrast accessible text semantic colors" --domain ux` required dark text on light backgrounds, 4.5:1 normal contrast, aria labels. Implemented light-only CSS tokens, meta color-scheme=light, white panels, subtle slate shadows, dark green buttons with white text, semantic light badge backgrounds. Removed dark-mode dependency; authenticated test asserts light meta and light background token. New local screenshots replace dark captures.
