# Handoff: Meta Ads Dashboard

## Overview

A dark-themed, executive-level Meta Ads reporting dashboard for ClearPath / ClarionLabs. It covers the full reporting surface for a behavioral-health org running Facebook / Instagram / Messenger / Audience Network ads: an executive overview with account health, campaign manager, ad set manager, ad gallery, audience insights, and a leads pipeline that bridges Meta → CRM.

The design emphasizes *analysis at a glance* for senior operators: a hero "Account Health" banner, a ranked "Needs Attention" insight rail, a six-up KPI strip, a performance chart with budget pacing, and tabular drill-downs styled as premium data surfaces (not stock admin tables).

## About the Design Files

The files in `design/` are **design references created in HTML / JSX / CSS** — in-browser prototypes showing intended look, layout, interactions, and data shape. They are **not production code to copy directly**.

The React + Babel standalone + Lucide CDN setup is for preview only. The task is to **recreate these designs inside the ClearPath production codebase** using its existing framework (React + TypeScript + whatever styling/component system already exists there — CSS modules, Tailwind, a design-system package, etc.) and its real data fetching layer (Meta Marketing API + CRM). If no target environment exists yet, use React + TypeScript with Tailwind CSS and a component library that can be themed to match the dark, glass, gradient aesthetic (shadcn/ui on top of Tailwind is a reasonable default).

**Do not ship the HTML.** Rebuild each screen as proper components.

## Fidelity

**High-fidelity.** Colors, typography, spacing, radii, shadows, and interactions are all intentional. Match them pixel-perfectly where the target codebase allows. Where a production component library (charts, tables, select menus) diverges, prefer the production component and style it to match — don't fork a new UI primitive just to mimic the mock.

Areas that are intentionally *schematic* rather than pixel-perfect:
- Creative thumbnails in `ads` tab are SVG placeholders (gradient + shapes). In production, render the real ad creative from the Meta API.
- Chart data is stubbed; connect to the real metrics pipeline.
- Leads kanban is visual-only; wire to CRM stage updates.

## Screens / Views

The dashboard is a single-route app with a persistent top bar + filter bar, and **six tabs** switched via state (persisted to `localStorage` key `metaAdsTab`).

### 1. Top bar (persistent)
- Left: 40×40 ClearPath gradient logo mark → brand title "Meta Ads" (20px/700), subtitle "FACEBOOK · INSTAGRAM · MESSENGER · AUDIENCE NETWORK" (11px, letter-spacing 0.04em, `#8b95a5`).
- Right: "Ask Clarion AI" pill (sparkles icon, cyan accent) + account switcher pill (avatar tile + "Serenity Springs" + "Meta Business · 4 ad accounts").
- Bottom of top bar: **pill tab row** — Overview, Campaigns, Ad sets, Ads, Audiences, Leads. Active tab has gradient fill (`rgba(0,128,255,0.25) → rgba(0,230,230,0.2)`), cyan border, and a soft cyan glow.

### 2. Filter bar (persistent)
Under the top bar. Row of `.ma-pill-select` dropdowns:
- Ad Account (All / per-account)
- Date range (7 / 30 / 90 days)
- Placements (All / Feed / Reels / Stories)
- Compare mode (vs. Previous / vs. Last year)
- Right side: Export + Refresh buttons (Refresh uses the cyan gradient treatment).

### 3. Overview tab
Order, top to bottom:
1. **Account Health hero banner** — gradient-washed card with a 60×60 gradient icon, eyebrow text ("ACCOUNT HEALTH"), bold title with inline status chips, supporting subline, and two CTAs on the right (Ghost + Primary gradient). `styles.css → .ma-hero`.
2. **Insights rail** — 4-up grid of colored insight cards (alert / warn / win / info). Each has a left-border accent stripe, icon badge, title, description, and a text CTA. Classes: `.ma-insight`, `.ma-insight-alert | -warn | -win | -info`.
3. **Executive snapshot** — 6-column KPI grid (Spend, Impressions, Reach, CTR, Leads, Cost/Lead). Each KPI: label (uppercase 10.5px letter-spacing 0.14em), 28px tabular-mono value, delta chip (green up / red down / yellow warn), accent icon tile top-right, sparkline absolutely positioned bottom-right at 0.5 opacity.
4. **Performance chart** (2/3 width) + **Budget pacing panel** (1/3 width). Chart supports filled / line style based on the `chartStyle` tweak.
5. **Top campaigns** — premium table (5 of 24). `.ma-table` styling: uppercase column headers (10.5px, letter-spacing 0.1em, cyan bottom border), row primary text white 13px, secondary meta 10.5px `#8b95a5`, inline sparklines per row.
6. **Audience breakdown** + **Creative leaderboard** — side-by-side cards. Creative leaderboard uses numbered rank chips (gold/silver/bronze gradients for 1–3).
7. **Lead pipeline** — 4-step funnel with distinct gradient colors per step (blue / cyan / purple / green).

### 4. Campaigns tab
Full-bleed campaign manager:
- Toolbar row: search input (260px, magnifier icon inside), filter chips (Status / Objective / Date), bulk-action chips that appear when rows are selected.
- Premium table with checkbox column, ON/OFF toggle per row, campaign name + objective, status pill, KPIs (Spend, Impressions, CTR, CPL, ROAS) with inline sparklines, hover-revealed row actions (edit, duplicate, archive).
- Row click → campaign detail slide-over (not fully designed; wire to a future `/campaigns/:id` route).

### 5. Ad sets tab
Same table pattern, scoped to the selected campaign (breadcrumb: Campaign › Ad sets). Columns: Name, Status, Audience, Placement, Spend, Results, CPR, Frequency.

### 6. Ads tab
**Grid layout** (not a table): `auto-fill, minmax(260px, 1fr)` grid of `.ma-adcreative` cards. Each card has:
- 4:5 media area with the creative thumbnail (video overlay play button for video ads).
- Badge top-left with format + placement (`IG / REEL`, `FB / FEED`, mono font, 10px).
- Body: title (12.5px 500), 3-stat strip (Impressions / CTR / CPL — tabular mono 13px).

### 7. Audiences tab
- Venn / overlap box (2-column grid).
- Geographic bar list: left label (140px), middle bar (blue→cyan gradient fill), right value (60px, tabular mono).
- Audience segment cards with name, description, size, performance.

### 8. Leads tab
Two views toggled by a chip:
- **List**: `.ma-leadcard` grid — 36×36 avatar tile, name + meta, stage pill (New / Contacted / Scheduled / Admitted / Disqualified, each with its own color), CTA.
- **Kanban**: 5-column board (`.ma-kan`) with draggable `.ma-kan-card`. Each column has an uppercase header + count pill.

### 9. Tweak panel (design-time only)
Fixed bottom-right floating panel (`.ma-tweaks`) visible only when the parent toggles edit mode via postMessage. Controls: density (compact / comfortable), chart style (filled / line), accent color (cyan / blue / purple). **Do not ship this to production** — it's a design-review aid.

## Interactions & Behavior

- **Tab switching**: state-driven, persisted to `localStorage.metaAdsTab`. Animate with `@keyframes ma-tabin` — 320ms, opacity + 6px translateY, `cubic-bezier(.2,.7,.2,1)`.
- **Tweak persistence**: `localStorage.metaAdsTweaks` merges with `TWEAK_DEFAULTS`. Accent value updates `--ma-accent` CSS variable on `:root`. Density toggles `.ma-compact` on `<body>`.
- **Table row hover**: background shifts to `rgba(30,58,95,0.22)`; row action icons fade in (opacity 0 → 1, 150ms).
- **KPI hover**: border → `rgba(0,128,255,0.45)`, adds `0 0 24px rgba(0,128,255,0.12)` glow.
- **Ad creative hover**: translateY(-2px) + `0 12px 32px rgba(0,0,0,0.4)` shadow, border shift to cyan.
- **"Live" indicator**: 8px green dot with pulsing opacity animation (`@keyframes ma-pulse`, 2s infinite).
- **Refresh button**: on click, run the API refresh; spinner state uses the refresh-cw icon with a rotate animation.

## State Management

Minimum state surface:
- `activeTab`: string — persisted.
- `filters`: `{ accountId, dateRange, placement, compareMode }` — URL query string preferred over local state (shareable links).
- `tweaks`: design-tweak panel only — do not ship.
- `selection`: Set of row IDs for bulk actions (campaigns / ad sets / ads / leads).
- `editMode`: boolean — design-review postMessage protocol, not for production.

Data fetching (production):
- Use React Query / TanStack Query. One query per tab, invalidated by filter changes.
- KPIs, chart series, and table rows should come from a single `getMetaAdsOverview(filters)` endpoint that aggregates Meta Marketing API + CRM joins server-side.
- Leads tab joins Meta Lead Gen Forms with CRM stage data.

## Design Tokens

Add these to your existing theme (or merge with it). Token names shown in Tailwind-style / CSS-var form; map to whatever your system uses.

### Colors

**Surfaces / neutrals**
- `--bg-deep`: `#0a0e14` (page)
- `--bg-surface`: `rgba(21,27,35,0.7)` (panel top)
- `--bg-surface-low`: `rgba(15,20,25,0.9)` (panel bottom / gradient end)
- `--border-subtle`: `rgba(30,58,95,0.3)`
- `--border`: `rgba(30,58,95,0.5)`
- `--border-strong`: `rgba(30,58,95,0.7)`

**Text**
- `--text`: `#e6edf3`
- `--text-primary`: `#fff`
- `--text-mute`: `#b8c1cc`
- `--text-dim`: `#8b95a5`

**Brand / accent**
- `--primary`: `#0080ff` (ClearPath primary blue)
- `--cyan`: `#00e6e6` (ClearPath cyan accent)
- `--purple`: `#a855f7`
- `--pink`: `#ec4899`

**Semantic**
- `--success`: `#6B9D3E` (brand green); light: `#9ccc65`; icon-on-green: `#7cc95b`
- `--warn`: `#f5c85d`
- `--error`: `#ff6b6b`; light: `#ff8a8a`

**Signature gradient**
- `linear-gradient(135deg, #0080ff, #00e6e6)` — used on logo mark, primary CTAs, KPI accent underlines, and active elements.
- Hero banner: `linear-gradient(135deg, rgba(0,128,255,0.14), rgba(168,85,247,0.08) 55%, rgba(0,230,230,0.08))` with two radial accents.

### Typography
- Primary: **Inter** — 400 / 500 / 600 / 700 / 800.
- Mono / numerics: **JetBrains Mono** — 400 / 500 / 600, `font-variant-numeric: tabular-nums`.

Scale:
- Title H1 (top bar): 20/700, -0.01em.
- Section H2: 22/600, -0.015em.
- Panel H3: 15/600.
- KPI value: 28/600 mono, -0.02em.
- KPI label: 10.5/500, uppercase, letter-spacing 0.14em.
- Table col: 10.5/500, uppercase, letter-spacing 0.1em.
- Body: 13/400.
- Meta / caption: 11–12 / `--text-dim`.

### Radii
- Small: 6–8px (chips, heatmap cells, inputs)
- Medium: 10–12px (buttons, toolbar pills, select)
- Large: 14px (cards, list rows)
- Extra: 16px (ad creative cards)
- XXL: 20px (panels, hero)

### Shadows / glows
- Panel glow on hover: `0 0 24px rgba(0,128,255,0.12)`
- Primary CTA: `0 0 18px rgba(0,230,230,0.32)`
- Hero icon: `0 0 28px rgba(0,230,230,0.35), inset 0 1px 0 rgba(255,255,255,0.3)`
- Ad card hover: `0 12px 32px rgba(0,0,0,0.4)`
- Active tab: `0 0 16px rgba(0,230,230,0.2)`

### Spacing
- Page side padding: 28px (desktop); max-width 1400px centered.
- Panel padding: 22px (comfortable) / 16px (compact).
- Section margin-bottom: 28–36px.
- Grid gap: 14–20px.

### Motion
- Default ease: `cubic-bezier(.2,.7,.2,1)`.
- Hover transitions: 150–250ms.
- Tab in-animation: 320ms.
- Count-up: 500ms ease-out.

## Assets

- **ClearPath logo mark** — referenced as `../../assets/logo-icon.png` in the design. Replace with the production asset path.
- **Lucide icons** — every icon in the design is a Lucide icon name (see `MAIcon` in `primitives.jsx`). Use `lucide-react` in production instead of the CDN UMD build.
- **Ad creatives** — placeholder SVGs. Production should render real creatives pulled from the Meta API.
- **Fonts** — Inter + JetBrains Mono from Google Fonts. Self-host in production or use the ClearPath fonts pipeline if one exists.

## Files

All files are in the `design/` subfolder.

- `Meta Ads Dashboard.html` — entry + App shell. Top bar, filter bar, tab routing, tweak panel wiring.
- `styles.css` — complete visual system. Every token / class / animation referenced in this README.
- `primitives.jsx` — shared primitives: `MAIcon`, `MASpark`, `MABars`, `MADonut`, `MACreative`, `MATopbar`, `MAFilters`, `MASelect`, `MAKPI`.
- `tab-overview.jsx` — Overview tab (hero + insights + KPIs + chart + tables + funnel).
- `tab-campaigns.jsx` — Campaign manager table.
- `tab-adsets.jsx` — Ad set manager table.
- `tab-ads.jsx` — Ad creative grid.
- `tab-audiences.jsx` — Audience insights (venn, geo bars, segment cards).
- `tab-leads.jsx` — Leads list + kanban views.
- `variation-a.jsx`, `variation-b.jsx`, `variation-c.jsx` — earlier exploration variations; use as reference for alternate layouts if needed. **The shipping design is what's wired into `Meta Ads Dashboard.html`** (the overview/campaigns/etc. tabs above). The variations are supporting material.

## Implementation Recommendations

1. Start by porting `styles.css` tokens to your theme file and the `primitives.jsx` shared components to typed TSX.
2. Build the App shell (top bar + filter bar + tab routing) before any tab content.
3. Build Overview first — it exercises every primitive (hero, insights, KPIs, chart, table, funnel). Once it feels right, the other tabs reuse the same primitives.
4. Hook the filter bar to URL query params so state is shareable.
5. Replace the local React state for tabs with a real router route (`/meta-ads/:tab`) once routing exists in the codebase.
6. Drop the tweak panel and postMessage plumbing — that's design-time only.
