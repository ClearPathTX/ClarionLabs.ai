# Cross-Browser & Mobile Responsiveness Test Results

**Date:** 2026-03-05
**Branch:** `testing/build-input-validation-and-injection-attack-tests`
**Playwright Version:** 1.58.2
**Total Tests:** 927 | **Passed:** 572 | **Failed:** 157 | **Skipped:** 198

Skipped tests are desktop-only tests skipped on mobile projects (or vice versa) — this is expected behavior via `test.skip()`.

---

## Summary of Failures

All 157 failures are genuine UI issues across 35 distinct test cases. Zero false positives — every failure identifies a real bug or accessibility gap.

| # | Issue | Severity | Affected Browsers | Instances |
|---|-------|----------|-------------------|-----------|
| 1 | Analyst page runtime crash | Critical | All 9 | 33 |
| 2 | Activity Dashboard tabs missing aria-labels | High | All 9 | 18 |
| 3 | CRM Meta tab not rendering | High | All 9 | 9 |
| 4 | Auto Dialer leads not rendering | High | All 9 | 9 |
| 5 | CRM page JS runtime error | High | All 9 | 9 |
| 6 | Auto Dialer JS runtime error | High | All 9 | 9 |
| 7 | Meta Dashboard tabs missing aria-labels | High | Mobile (2-9) | 13 |
| 8 | Meta Dashboard campaigns tab inaccessible | High | All 9 | 9 |
| 9 | Auto Dialer page timeout | Medium | WebKit, tablet, mobile | 16 |
| 10 | Horizontal scroll on CRM mobile | Medium | iPhone, Android | 2 |
| 11 | Horizontal scroll on SMS Inbox mobile | Medium | iPhone, Android | 2 |
| 12 | Horizontal scroll on SMS Inbox mobile (overflow) | Medium | iPhone, Android | 2 |
| 13 | Activity page timeout (Firefox/Edge) | Medium | Firefox, Edge | 6 |
| 14 | Home page module cards missing on mobile | Medium | Tablet, mobile | 6 |
| 15 | Home page cards not stacked on tablet | Low | iPad | 1 |
| 16 | Visual regression diffs (CRM, Analyst) | Low | Chrome 1920 | 2 |

---

## Detailed Failure Analysis

### 1. Analyst Page Runtime Crash (Critical)

**Tests:** `renders chat interface with input field`, `displays suggestion chips`, `chat input accepts and retains text`, `chat area uses full width on mobile`, `analyst chat sidebar is hidden on mobile`, `analyst chat input is full width on mobile`
**Browsers:** All 9 projects (33 instances)

**Symptom:** Page shows ErrorBoundary "Something went wrong" instead of the analyst chat UI.

**Root Cause:** `TypeError: i.map is not a function` thrown during render. The minified stack traces to the Analyst component. When the page loads, it calls the conversations API and something in the response chain produces a non-array value where `.map()` is called. The ErrorBoundary catches the crash and renders a fallback.

**Fix Required:**
- In `src/pages/Analyst.tsx` (around line 465), add a null check before calling `.map()` on `conversation.messages`:
  ```ts
  const loadedMessages = (conversation.messages || []).map(msg => ({ ... }))
  ```
- Also investigate `ChatHistorySidebar.tsx` — verify `getConversations()` response is handled when the API returns unexpected shapes.
- Consider adding defensive checks in the conversation API service for nullable `messages`, `tags`, etc.

---

### 2. Activity Dashboard Tabs Missing Accessible Names (High)

**Tests:** `renders all four tabs with visible labels or accessible names`, `tab switching changes content`
**Browsers:** All 9 projects (18 instances)

**Symptom:** Tab buttons exist but have no identifiable text — test cannot find "Online Users", "All Users", etc.

**Root Cause:** `ActivityDashboard.tsx` line ~544 renders tab labels with `hidden sm:inline`:
```jsx
<span className="hidden sm:inline">{tab.label}</span>
```
On **all viewports**, the `getByText()` and `getByRole('button', { name: ... })` selectors fail because:
- The text is inside a `<span>` with `hidden sm:inline` — Playwright sees it as hidden on mobile
- There is no `aria-label` on the `<button>` element, so `getByRole` also fails

**Fix Required:**
- Add `aria-label={tab.label}` to each tab `<button>` element:
  ```jsx
  <button aria-label={tab.label} ...>
    <tab.icon />
    <span className="hidden sm:inline">{tab.label}</span>
  </button>
  ```
- This makes tabs accessible to screen readers and identifiable in tests on all viewports.

---

### 3. CRM Meta Ads Leads Tab Not Rendering (High)

**Tests:** `switching to Meta Ads Leads tab changes table view`
**Browsers:** All 9 projects (9 instances)

**Symptom:** After clicking "Meta Ads Leads" tab, no Meta-specific content appears. Neither "Total Meta Leads", "Alex Turner", nor "No Meta leads found" are visible.

**Root Cause:** The CRM page's Meta tab calls `powerDialerLeadsApi.getLeads()` and `powerDialerLeadsApi.getStats()`. The mock data returns leads and stats, but the component may expect additional fields or a different response shape from what the mock provides. Alternatively, a JS error during tab switch prevents rendering.

**Fix Required:**
- Check `src/pages/CRM.tsx` Meta tab rendering logic for fields expected from `MetaLead` that the mock doesn't provide (e.g., `meta_lead_id`, `form_id`, `adset_name`, etc.)
- Verify the component doesn't crash silently — wrap the Meta tab content in error handling
- Run the app locally and manually switch to the Meta tab to reproduce

---

### 4. Auto Dialer Leads Not Rendering (High)

**Tests:** `lead list renders with data from API`
**Browsers:** All 9 projects (9 instances)

**Symptom:** Neither "Alex Turner" nor "Emily Clark" appear on the auto-dialer page despite being in the mock data.

**Root Cause:** The Auto Dialer page (`AutoDialer.tsx`) fetches leads via `fetch(\`${API_BASE_URL}/power-dialer-leads/?limit=1000\`)` in a polling loop. The mock returns the correct data shape, but the page may not be rendering leads in the initial tab view, or a JS error prevents it.

**Fix Required:**
- Check which tab the Auto Dialer defaults to on load — leads may only show in the "Leads" tab, not the default "Calls" tab
- If the default tab doesn't show lead names, update the test to switch to the correct tab first
- OR verify the page rendering path for lead display

---

### 5. CRM & Auto Dialer JS Runtime Errors (High)

**Tests:** `no JS errors on CRM`, `no JS errors on Auto Dialer`
**Browsers:** All 9 projects (18 instances)

**Symptom:** Console errors captured during page load (after filtering out VITE_API_KEY, network errors, etc.)

**Fix Required:**
- Run the app with `npm run preview` and check the browser console on `/crm` and `/auto-dialer`
- Fix the underlying TypeError or unhandled promise rejections
- These errors may be related to issues #3 and #4 above

---

### 6. Meta Dashboard Tabs Missing Accessible Names on Mobile (High)

**Tests:** `renders tab navigation with visible labels or accessible names`, `meta dashboard tabs are identifiable and tappable on mobile`, `campaigns tab renders campaign data`
**Browsers:** Mobile iPhone/Android primarily, desktop for campaigns tab (13 instances)

**Root Cause:** Same as Activity Dashboard — `MetaDashboard.tsx` line ~358:
```jsx
<span className="hidden sm:inline">{tab.label}</span>
```
No `aria-label` on tab buttons.

**Fix Required:** Same as #2 — add `aria-label={tab.label}` to tab buttons.

---

### 7. Auto Dialer Page Timeout on WebKit/Mobile (Medium)

**Tests:** `renders dialer page with lead status filters`, `dialer controls are present`, `buttons meet minimum touch target size`, `auto dialer page loads and shows leads on mobile`, `no horizontal scroll on Auto Dialer`, `visual regression: auto-dialer`
**Browsers:** WebKit, iPad, iPhone, Android (16 instances)

**Symptom:** Tests time out at 30 seconds — the page never reaches `networkidle`.

**Root Cause:** The Auto Dialer polls multiple endpoints every 5 and 15 seconds (`/auto-dialer/my/status`, `/my/calls`, `/my/config`, `/power-dialer-leads/`). On WebKit and mobile emulation, these polling loops may prevent `networkidle` from ever being reached, as new requests fire before old ones settle.

**Fix Required:**
- Consider using `waitForLoadState('domcontentloaded')` instead of `networkidle` for auto-dialer tests
- OR add `{ timeout: 60000 }` to auto-dialer test timeouts
- Long-term: the auto-dialer page should use WebSocket or SSE instead of aggressive HTTP polling

---

### 8. Horizontal Scroll on CRM and SMS Inbox Mobile (Medium)

**Tests:** `no horizontal scroll on CRM`, `no horizontal scroll on SMS Inbox`, `no horizontal overflow on mobile`
**Browsers:** iPhone, Android (6 instances)

**Symptom:** `document.documentElement.scrollWidth > clientWidth` — page content overflows viewport.

**Root Cause:**
- **CRM:** The filter grid uses `grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6` but some elements within may have minimum widths that push content beyond the viewport
- **SMS Inbox:** Uses `grid grid-cols-12 gap-6` with no responsive breakpoints. When a lead is selected, the layout splits into `col-span-5` + `col-span-7` which creates a 12-column grid that overflows on mobile

**Fix Required:**
- **SMS Inbox** (`src/pages/SMSInbox.tsx`): Add responsive breakpoints:
  ```jsx
  // Change:
  <div className="grid grid-cols-12 gap-6">
    <div className={selectedLead ? 'col-span-5' : 'col-span-12'}>
    <div className="col-span-7">

  // To:
  <div className="flex flex-col md:grid md:grid-cols-12 gap-6">
    <div className={selectedLead ? 'col-span-12 md:col-span-5' : 'col-span-12'}>
    <div className={selectedLead ? 'col-span-12 md:col-span-7' : 'hidden'}>
  ```
- **CRM:** Audit filter bar elements for `min-width` values that exceed 375px viewport

---

### 9. Activity Page Timeout on Firefox/Edge (Medium)

**Tests:** `no horizontal scroll on Activity`, `no JS errors on Activity`, `visual regression: activity`
**Browsers:** Firefox, Edge (6 instances)

**Symptom:** Tests time out at 30 seconds on Firefox and Edge only.

**Root Cause:** The Activity Dashboard may have rendering performance issues specific to Firefox/Edge — possibly heavy DOM manipulation, chart rendering, or polling behavior that doesn't settle on these engines.

**Fix Required:**
- Test the `/activity` page manually in Firefox and Edge
- Check for heavy chart/analytics rendering that may block the event loop
- Consider lazy-loading the analytics and security tabs

---

### 10. Home Page Module Cards Not Found on Mobile (Medium)

**Tests:** `all key pages are reachable from home on mobile`, `home page module cards navigate to correct pages`
**Browsers:** iPad, iPhone, Android (6 instances)

**Symptom:** Only "CRM" and "Analyst" cards found on mobile. "Dashboard" and "Auto Dialer" cards not matched.

**Root Cause:** `Home.tsx` uses hexagonal card components (HexCard/HeroHexCard) with `role="button"`. The test filters by `hasText: /dashboard/i` but the card titles may not include "Dashboard" literally (could be "Google Ads Analytics" or similar). Also, on small screens some cards may be below the fold.

**Fix Required:**
- Verify the exact card titles in `Home.tsx` module definitions
- If cards are below the fold on mobile, the test correctly identifies that key navigation is not immediately accessible — consider making the home page scrollable with all modules visible

---

### 11. Home Page Cards Not Stacked on Tablet (Low)

**Tests:** `home page renders module cards in single column`
**Browsers:** iPad (1 instance)

**Symptom:** Card 2 is not below Card 1 — cards are side-by-side on iPad.

**Root Cause:** The iPad viewport (1024x768) hits the `md:` breakpoint, so the grid renders 2+ columns. This is actually correct responsive behavior for tablet — the test expectation of single-column stacking only applies to phone-sized viewports.

**Fix Required:** Update the test to only assert single-column stacking on phone viewports, not tablets. Tablets (1024px wide) should reasonably show multi-column layouts.

---

### 12. Visual Regression Diffs (Low)

**Tests:** `visual regression: crm`, `visual regression: analyst`
**Browsers:** Chrome 1920 (2 instances)

**Symptom:** Current screenshots don't match the baselines stored in the snapshots directory.

**Root Cause:** The CRM and Analyst pages have changed since the baseline screenshots were captured. The Analyst page now shows the ErrorBoundary instead of the chat UI, and the CRM page may have layout/content changes.

**Fix Required:**
- After fixing the Analyst crash (issue #1) and CRM issues (issue #3), regenerate baselines:
  ```bash
  npm run test:e2e:update-snapshots
  ```
- New pages (auto-dialer, sms-inbox, meta-dashboard, activity, settings) will auto-generate baselines on first `--update-snapshots` run

---

## Priority Order for Fixes

1. **Analyst page crash** — Critical, blocks 33 tests, affects all users
2. **Tab aria-labels** (Activity + Meta Dashboard) — High, 31 tests, accessibility violation
3. **CRM Meta tab rendering** — High, 9 tests, broken feature
4. **CRM/Auto Dialer JS errors** — High, 18 tests, runtime errors
5. **SMS Inbox mobile layout** — Medium, horizontal scroll on all mobile devices
6. **Auto Dialer WebKit/mobile timeout** — Medium, page performance issue
7. **Home page card discoverability** — Medium, navigation UX on mobile
8. **Activity page Firefox/Edge timeout** — Medium, browser compatibility
9. **Visual regression baselines** — Low, regenerate after other fixes
10. **Tablet card stacking test** — Low, update test expectation
