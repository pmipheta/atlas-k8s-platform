# Atlas Incident Console — page override (light only)

**Latest user direction: no dark theme. This page is light-only and supersedes the dark palette/typography in `MASTER.md` for /ui.**

Inherits MASTER's data-dense app-shell pattern and density. Palette comes from targeted light query: industrial slate `#334155/#0F172A`, near-white `#F8FAFC`, white cards, stock green `#047857` with white text, red `#DC2626`, amber `#92400E` on `#FEF3C7`, blue `#1D4ED8` on `#DBEAFE`. No dark-mode toggle or prefers-color-scheme dark branch.

## Targeted guidance applied

- **Style:** `data-dense-dashboard` (active) — 12-column mental model, compact KPI widgets, sortable/filterable table, sticky command rail, space-efficient grid.
- **Typography:** "Dashboard Data" pairing — **Fira Sans** body/UI and **Fira Code** IDs, timestamps, counts. Use system fallbacks because the application CSP is same-origin and the disconnected/private cluster must not fetch Google Fonts.
- **UX form guidance:** focusable error summary at the top of each form, inline errors linked with aria-describedby, preserve entered values on failure, move focus to error summary, and never clear failed forms.
- **UX focus guidance:** visible focus ring on every interactive control, offset scroll-padding for sticky topbar, no focus traps outside native dialog behavior.
- **Density:** 8/10. 8–12px internal control gaps, 12–16px panel padding, table row minimum 44px touch target in mobile and comfortable density on desktop.
- **Motion:** 4/10. Hover/focus 150–200ms; row/detail reveal 180–240ms; reduced-motion media query makes transitions none.

## Concrete tokens

- Canvas `#F8FAFC`; rail `#FFFFFF`; card `#FFFFFF`; raised `#F1F5F9`; border `#94A3B8`; foreground `#0F172A`; secondary text `#475569`; quiet text `#64748B`.
- Operational green `#047857`; primary button uses white ink `#FFFFFF` for contrast. Accent/red `#DC2626` with white text. Warning amber `#D97706`; blue `#2563EB`; violet `#6D28D9`. Never encode severity or status by color alone: always include text and shape/border.
- Typography: body 14px/1.5; controls 14px; helper/eyebrow 12px; page heading 24–28px; metrics 28–32px; IDs in Fira Code 12–13px.

## Interaction contract

- Left rail: brand, connection/version, primary "Register service", "Open incident", section links, short system note.
- Main topbar: title, refresh button, connection pill.
- KPI strip: Open incidents (non-resolved), Resolved, Services, Selected severity scope (optional derived). Keep three primary KPIs.
- Filter toolbar: search title/ID/service, status select, severity select, result count.
- Incident table: severity, title + ID/service, status, last update. Row click/Enter/Space selects row; aria-selected and visible focus. Mobile stacks row metadata without horizontal scroll.
- Detail panel: empty-state prompt until a row is selected; displays title, IDs, service, statuses, timeline, inline update form with error summary + status/message fields.
- Native `<dialog>` for creating service/incident. Focusable error summary, inline errors, Escape/close, field values preserved on error and reset only after success.
- Loading text + aria-busy on refresh; failures visible in status region and error banner; no fake data.
