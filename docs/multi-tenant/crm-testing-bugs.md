# CRM Testing — Bugs & Issues

## Critical Issues

### Authentication / JWT
- **Sliding JWT refresh is not implemented on CRM routes.** Token appears to expire mid-session, causing cascading failures across Tasks, Activity Notes, Internal Messenger, and Pre-screen creation.
  - Console error: `Failed to fetch unread counts: Error: Could not validate credentials`
  - Internal Messenger fails with: `Failed to get/create chat room`
  - **Action:** Extend sliding JWT refresh to CRM routes.

### Pre-Screen Creation Broken
- `POST https://api.clarionlabs.ai/crm/leads/{id}/pre-screens` returns **500 Internal Server Error**.
- Also blocked by CORS: `No 'Access-Control-Allow-Origin' header is present on the requested resource`.
- May be related to the JWT issue above — needs verification after auth fix.

### Travel Save Errors
- Departure Date/Time and Arrival Date/Time fields expect YYYY-mm-dd format but don't communicate that to users in any way.
- No user-facing error message; only console error: `Failed to save: Error: Failed to update prospect`.
- Booked Date works with format `2026-04-01` — this format needs to be communicated to users or fields should be converted to date inputs.

---

## Prospects Page

### Non-functional UI Elements
- Drop-down arrow on prospects rows does nothing — clicking just navigates to the prospect page.
- "Recently Viewed" drop-down arrow is non-functional.
- Tag icon next to "Recently Viewed" is non-functional.
- Filter icon on the far right is unclickable.
- "Actions" button lights up when a prospect is selected but cannot be clicked.

### Search Limitation
- Search only matches against the 50 prospects currently rendered on the page rather than the full dataset.
- Example: "Kim Burbank" exists in "My Prospects" but returns no results from the Prospects search.

### Filters
- "Mine" quick filter returns no results, but "My Prospects" shows 8 prospects. Unclear what the difference is between these two.
- Hotlist quick filter appears to only show "admitted" stage prospects — confirm if intended.

### UI / UX Suggestions
- Source column icon is unfamiliar — consider a legend or label.
- Hover tooltip showing phone number and "auto created by … today" is nice; consider whether to surface this more prominently or keep as-is.
- Pagination shows `← 1/7548 →` — clicking the far right moves to the next stack of 50 (works as expected).

### Kanban
- Drag-and-drop works well. ✅

---

## Prospect Creation

### Missing Data Validation
- No validation on phone number, address, city, or zip on creation.
- Was able to create a prospect with `@#$!@#` as address, `!@#$` as city, and `ASLDK` as zip.
- Email validates `@` symbol but not `.com` (e.g. `test@test` is accepted).

---

## Prospect Edit

### Prospect Information
- **Prospect Source** — should this be a dropdown of predetermined options instead of free-form input?
- **Facility** is open input; should likely be a dropdown.
- **Alumni F/U Stage** is open input on edit, but appears to be a dropdown on creation — inconsistent.
- **Status, Disposition, Email Opt-In** are predetermined dropdowns ✅.
- Labels cannot be edited — unclear if intended.

### Patient Information
- Should fields like gender, DOB, age be required on creation?
- No validation on phone number or email when editing (e.g. `@` can be removed from email).

### Address Information
- Needs validation.

### Emergency Contact
- Needs validation on phone and email when editing.

### VOB
- VOB Priority and VOB Status look like they should be picklists.

### VOB Check
- Not tested (no policy available).
- **Recommendation:** Add a check to ensure the policy matches the prospect's name to prevent running another patient's policy on the wrong prospect.
- **Question:** Do financials auto-populate from the Stedi response on the BEN eligibility check?

### Travel
- Phone number needs validation.
- Departure/Arrival Date/Time save issues — see Critical Issues above.

### Admit Alert
- Projected Admit Date/Time — same date format issue. Surface format example or use a native date input. Add user-facing error message if format is incorrect.

### Business Development
- **Insurance Type** should be a picklist.
- **Willing to Travel** should be a boolean.

### Marketing Data
- Some fields are read-only (appears intended).
- Phone input needs validation.

### System Information
- "Created By" shows `82` — appears to be a user ID. Should display the user's name.
- Purpose of the System Information tab is unclear.

---

## Tasks / Activity / Internal Messenger

### Tasks
- Could not create a task initially due to JWT/auth issue. Works after re-login.

### Activity / Comments
- Initial comments can be edited ✅.
- **Replies cannot be edited or deleted.**
- **Deleting a parent comment leaves its replies orphaned/persisting.**

### Internal Messenger
- Failed to get/create chat room (likely JWT-related).
- Users can be added via an "Add User" tab — **question:** do users need to be added to see Internal Messenger? Are there specific roles that auto-create messenger tabs?
- `@` mention dropdown is **cut off and unusable** (screenshot available).

---

## Pre-Screens

### Input Type Suggestions
- **Alcohol Use**
  - Last use → date input
  - Length of use → picklist
  - Random input field allows negative numbers — needs constraint
- **Substances**
  - DOLU → date input
  - Length of use → picklist
- **Overdose/Withdrawal**
  - "Ever Overdosed?" → boolean, with a separate date column for date of overdose
  - (Or leave open-ended if intended as notes)
- **Risk Assessment** — most fields could be booleans
- **ADLs/Social** — many fields could be booleans
- **Pregnancy/Hospitalization** — some fields could be booleans

### Creation
- Pre-screen creation is broken — see Critical Issues.

---

## My Prospects

- **Change Status, Send Email, Assign Label** are unclickable without a selected prospect, but there is no indication why. Add tooltip or helper text.
- **Change Status** modal:
  - Triggers a generic "website warning" input field — should be a proper select component.
  - Shows example statuses, but accepts arbitrary user-entered statuses. Confirm if intended.
- Created-by filter only offers "me" or "all users" — should users be able to filter on specific users?

---

## To-Do List

- Tasks populate but cannot be clicked or marked complete.
- Users need a way to interact with tasks — complete, edit, or open.

---

## History Tab

- Shows a list of prospects with status, but doesn't indicate **what happened**.
- Recommend adding event types like `CREATED`, `UPDATED`, `STATUS CHANGE` (with from → to values), and a timestamp.

---

## Notes Tab

- Clicking a prospect from the Notes tab takes you to the detail page but **not** to the notes section. Should deep-link to notes.

---

## Contacts

### Pagination
- Page shows 53,773 total contacts, but only ~50 render. **No pagination — cannot access additional contacts.**
- Search returns counts across all contacts (e.g. "David" → 655 results) but **only the first 50 are accessible.**

### Search
- Search appears to **only match on first name** — adding a last name returns no results.
- Clearing the search bar does not auto-restore the full list. User has to hit Enter on an empty search or change tabs.

### Contact Detail
- Stage selector (Cold, Warm, etc.) is hard to find — "Cold" doesn't look clickable or stand out.
- Button labeled **"Convert to Opportunity"** should be **"Convert to Prospect"**.
- Save and Delete button placement is awkward and inconsistent with other forms in the CRM.
- Idle/Overdue/Due Today/Upcoming status — unclear where/how this gets set.

### Create Contact
- **No data validation.** Was able to create a contact with `Test` as phone, email, address, zip, state, and country.
- Inconsistent with other address forms (which have state abbreviation picklists, etc.).
- New contacts don't always appear at the top of the list — user has to search to find them after creation.

### Convert to Prospect
- Converting a contact to a prospect does not remove it from the Contacts list. Confirm if intended.
- In Prospects, the converted record can be moved to any status except `Admitted` — confirm if intended.

---

## VOB Queue

- Tabs (Sent, In Progress, Pending Approval, Approved, Approved w/ Funds, Denied, Expired) return inconsistent results.
- Reproduction: clicking left → right shows the two Pending Approval records; clicking right → left back to Pending Approval causes them to disappear.
- Unclear how records make it into the VOB Queue — needs documentation or UI indication.

---

## Calendar

- Cannot schedule or add events directly on the calendar.
- Tasks are pinned to their slated day ✅.
- **Clicking a task auto-marks it as done** — should not be the default behavior.
- Clicking a task navigates to the prospect's detail page but not to the specific task location.
- **Suggestion:** Add a task-type picklist (Pre-screen, VOB, Update details, etc.) so clicking a task can deep-link to the relevant section.
- **Suggestion:** Persistent task window/widget for quick reference across pages.

---

## Dashboard

### My Tasks Widget
- Shows `My tasks: 0` with `2 open total` underneath. The `0` is unclear.
- Recommend clarifying as: `My tasks: 0 Due today. 2 Open total.`

### Prospects by Source
- Conversion funnel shows 2,579 total prospects.
- Prospects by Source shows 8 CTM / 6 Manual / 3 Meta Ads.
- Numbers don't reconcile — is this filtered by a different date range? Needs clarification or label.

### Forecast Widget
- `Loading forecast data…` spins indefinitely.

---

## Summary of Recurring Themes

1. **Validation is missing across nearly every form** (phone, email, address, zip, dates).
2. **JWT/auth handling** needs sliding refresh on CRM routes — root cause of several broken features.
3. **Pagination and search** are limited to the current 50-record page on both Prospects and Contacts.
4. **Date inputs** should be native date pickers or have format hints + error messaging.
5. **Several fields should be picklists or booleans** rather than free-form text.
6. **Many UI elements are visible but non-functional** (drop-downs, filter icons, action buttons) — either wire them up or hide them.
7. **Inconsistent form layouts and button placement** across the app.
