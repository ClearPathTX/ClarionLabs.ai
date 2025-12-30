# ClearPath UI – Front‑End Product Description (Markdown Only)

> **Scope:** Front‑end/UI specification only (no backend, no data layer, no auth mechanics).
> **Version:** 0.2 (UI‑only)
> **Goal:** Define the screens, components, states, and interactions for the ClearPath web app.

---

## Brand & Visual System (UI)

* **App Name:** ClearPath
* **Wordmark:** Prominent on the Landing/Login screen.
* **Color Palette (to confirm with brand):**

  * Primary: `#0A84FF` (CTA buttons, active states)
  * Gray/Ink: `#1E1E1E` (headings)
  * Accent‑Success: `#10B981` (positive KPIs)
  * Accent‑Warning: `#F59E0B` (alerts)
  * Background: `#F7FAFC` (page background)
* **Typography:** Inter/Roboto with system fallbacks.
* **Radius & Shadows:** 12–16px corners; soft, low‑elevation shadows.
* **Dark Mode:** Optional; mirror tokens.

---

## Information Architecture (UI)

```
Landing / Login
  └─ App Home (Module Picker)
      ├─ Database (read‑only table explorer; mock data)
      ├─ Customer Dashboard (campaign KPIs/charts; mock data)
      └─ Marketing Analyst (chat UI; mock conversation)
```

> **Note:** All data in this spec is front‑end placeholder/mock data. No backend wiring.

---

## Global UI Patterns

* **Navigation:** Left sidebar (modules) + top bar (context: customer selector, date range, profile avatar).
* **Page Width:** Max‑width 1440px with responsive breakpoints (≥1280, ≥1024, ≥768, <768).
* **Controls:** Buttons (primary/secondary/tertiary), Dropdowns, Datepicker (UI only), Selects, Tabs, Chips.
* **Feedback:** Toasts/snackbars; inline helpers; non‑blocking loaders; skeletons for tables/cards.
* **Accessibility:** Keyboard focus rings, ARIA labels, color‑contrast AA+, skip‑to‑content link.
* **Theming:** CSS variables/Tailwind tokens for color, radius, spacing, shadows, typography.

---

## Screen 1: Landing & Login (UI)

**Purpose:** Introduce brand and collect login inputs (UI only).

**Layout:**

* **Header:** ClearPath wordmark; optional tagline.
* **Login Card:** Email field, Password field, Remember me (checkbox), **Log In** button; links: “Forgot password?”, “Create account”.
* **State Examples:** Empty, focus, validation (basic front‑end rules), disabled/Loading on submit.
* **No backend:** Button transitions to App Home on success (mock). Error state is simulated.

---

## Screen 2: App Home – Module Picker

**Purpose:** Choose one of three workspaces via cards.

**Cards:**

1. **Database** – read‑only table explorer (mock tables & columns).
2. **Customer Dashboard** – KPIs & charts for campaigns (mock).
3. **Marketing Analyst** – chat interface (mock thread & canned replies).

**Top Bar:** Profile avatar (menu), theme toggle, optional global date range (UI only).

---

## Module: Database (UI‑only)

**Goal:** Provide a familiar data‑table browsing experience with filters and column controls using placeholder data.

**Layout:**

* **Left Sidebar:** “Schemas” → “Tables” (static list populated from a local mock JSON).
* **Main Panel:**

  * **Toolbar:** Search input, Column visibility menu, Density switch, Export (disabled or exports mock CSV).
  * **Table:** Paginated, sticky header, resizable columns, sortable headers, selectable rows.
  * **Row Drawer:** Clicking a row opens a right‑side drawer with key/value fields and related mock records.

**States:** Loading skeleton, empty, filtered‑empty, error banner (simulated).
**Interactions:** Client‑side filtering/sorting; multi‑select with bulk actions (disabled or mock).
**No backend:** All interactions run on in‑memory mock data.

---

## Module: Customer Dashboard (UI‑only)

**Goal:** Visualize campaign KPIs and trends per selected customer using mock data.

**Header Controls:**

* **Customer Selector:** Searchable select (chips for recent).
* **Date Range:** Presets (Last 7/30/90d, Custom) – UI only.

**Content:**

* **KPI Cards (5):** Leads, VOB, Admissions/Conversions, Cost/Conv, ROAS.

  * Each shows value, delta vs previous period (▲/▼), and a tiny sparkline (front‑end chart lib).
* **Campaigns Table:** Columns (example): Name, Status, Impressions, Clicks, CTR, Cost, Conversions, Cost/Conv, Conv Rate, Revenue, ROAS.

  * Sort, filter, sticky header, pagination.
* **Detail Panel:** On row click, open panel with time‑series charts (Clicks, Cost, Conversions) and a notes section.

**Actions:**

* Export CSV (mock), Copy chart image (client‑side), Share (disabled or copies mock link).

**States:** Loading skeletons; empty for no campaigns; empty‑chart placeholder.

**No backend:** All numbers and charts render from local mocks; no live queries.

---

## Module: Marketing Analyst (Chat UI – front‑end only)

**Goal:** Chat‑style interface to ask questions and display formatted answers without connecting to data.

**Chat Layout:**

* **Message List:** Bubbles with timestamps; role badges (User, Analyst).
* **Composer:** Multiline input, Send button, and quick‑suggestion chips (e.g., “Top campaigns by ROAS last 30 days”).
* **Context Panel (right):** Read‑only badges for Active Customer and Date Range (set from dashboard controls when present).
* **Answer Blocks:**

  * Text paragraphs
  * Bulleted lists
  * Inline tables (mock) with “Copy CSV” button (client‑side)
  * Simple bar/line charts with mock data

**States & Behaviors:** Typing indicator, streaming text effect, retry last answer (replays mock payload), clear chat.

**No backend:** Predefined mock intents map to canned responses; out‑of‑scope prompts return a graceful “I can’t do that in demo mode.”

---

## Component Inventory

* **Buttons:** Primary, Secondary, Tertiary, IconButton (sizes: sm/md/lg).
* **Inputs:** Text, Password, Search, Select, Combobox, Datepicker (UI only), Checkbox, Switch, Slider.
* **Data Display:** Card, Badge, Tooltip, Tabs, Accordion, Drawer/Sheet, Modal, Toast, EmptyState.
* **Tables:** Virtualized grid, column manager, row selection, sticky header, pagination.
* **Charts:** Area/Line/Bar/Sparkline (front‑end library only; static/mock datasets).

---

## Routing & State (UI‑only)

* **Routing:** Client‑side routes per screen/module.
* **State:** Local component state + lightweight global store for: selected customer, date range, theme, and chat history.
* **Persistence:** Optional localStorage for theme and last‑opened module (no sensitive data).

---

## Responsiveness & Breakpoints

* **Desktop (≥1280):** Full layout with sidebar + context panel.
* **Laptop (≥1024):** Sidebar collapsible; charts stack in 2‑col.
* **Tablet (≥768):** Single‑column charts; table horizontal scroll.
* **Mobile (<768):** Compact nav, stacked cards; table becomes card list.

---

## Accessibility (UI)

* Keyboard navigable controls; focus outline visible.
* ARIA roles for landmark, dialog, tablist, table.
* Alt text for icons where needed; semantic headings.

---

## Visual States Library

* **Buttons:** default, hover, active, disabled, loading.
* **Inputs:** default, focus, error (helper text), disabled.
* **Cards:** default, selected, error.
* **Tables:** loading skeleton rows; empty state; error banner.
* **Charts:** placeholder grid when no data.

---

## Deliverables (Front‑End Only)

* **Figma (or equivalent) UI kit & screens:** Landing, Module Picker, Database, Customer Dashboard, Marketing Analyst.
* **Prototype flows:** Login → Module Picker → each module.
* **Mock data JSONs:** customers, campaigns, metrics_daily (for charts/tables), chat_canned_responses.
* **Interaction notes:** Hover/focus, animations (200–250ms ease), drawer/modal behaviors.

---

## Front‑End Acceptance Criteria (MVP)

1. Navigating from Landing to Module Picker works with mock success & error states.
2. Database module shows schemas/tables with client‑side sort/filter, row drawer, and CSV export of mock data.
3. Customer Dashboard renders KPI cards, a campaigns table, and time‑series charts from mock data.
4. Marketing Analyst chat supports sending messages, quick chips, typing indicator, canned answers, tables/charts in responses, and clear chat.
5. All screens are responsive and meet accessibility and theming guidelines.
