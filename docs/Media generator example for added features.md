# Des Moines Wellness — Claude Code Launch Prompt

Copy the prompt in section 3 below into Claude Code (after you've done the setup in sections 1 and 2). It's fully self-contained — Claude Code will have everything it needs to verify credentials and build the campaign via the Meta Marketing API.

---

## 1. Install Claude Code (skip if already installed)

Open Terminal (Mac) or PowerShell (Windows). Run:

```
npm install -g @anthropic-ai/claude-code
```

You'll need Node.js installed first. If you don't have it: `brew install node` on Mac, or download from [nodejs.org](https://nodejs.org) on Windows.

Sign in the first time by running `claude` and following the login flow.

---

## 2. Set your Meta credentials as environment variables

In the same terminal, before running `claude`:

**Mac / Linux:**
```
export META_ACCESS_TOKEN='EAAXw20J2o6ABRQIx9X0b3JqZCbZAJzfu72387FkrzZBGjSJTvTIfXaqYcWX5JpsxCAAQx4KLdsl8kalxUenYQOoydrT2vaFlXHbFkm9L51qmr3icHZABjBS8nVkpl4vlD0tUW52eRvfgabGZC45MHgfqwAN2dEaA4ZBH3ShtMxUZAgZBdDto11rFX6LpIbJ9UGpEBcAWCoPHXItw1zNHmpUZCSWJuwNIc8ZCmsw8dwU2Yj'
export META_AD_ACCOUNT_ID='act_3754261931380230'
export META_PAGE_ID='960868560442586'
```

**Windows PowerShell:**
```
$env:META_ACCESS_TOKEN='EAAXw20J2o6ABRQIx9X0b3JqZCbZAJzfu72387FkrzZBGjSJTvTIfXaqYcWX5JpsxCAAQx4KLdsl8kalxUenYQOoydrT2vaFlXHbFkm9L51qmr3icHZABjBS8nVkpl4vlD0tUW52eRvfgabGZC45MHgfqwAN2dEaA4ZBH3ShtMxUZAgZBdDto11rFX6LpIbJ9UGpEBcAWCoPHXItw1zNHmpUZCSWJuwNIc8ZCmsw8dwU2Yj'
$env:META_AD_ACCOUNT_ID='act_3754261931380230'
$env:META_PAGE_ID='960868560442586'
```

Then `cd` into any folder you want Claude Code to work in (e.g., `cd ~/Desktop/dmw-ads`) and run:

```
claude
```

---

## 3. Paste this into Claude Code

Everything below this line, paste as a single message into Claude Code.

---

I need you to create a Meta (Facebook) ad campaign for a rehab client using the Meta Marketing API. Build it end to end — verify credentials, create the campaign, create two ad sets, create two instant forms, and create 10 ads. Everything must start PAUSED.

## Credentials

Read from these environment variables:
- `META_ACCESS_TOKEN` — long-lived System User token
- `META_AD_ACCOUNT_ID` — format `act_3754261931380230`
- `META_PAGE_ID` — `960868560442586`

API base URL: `https://graph.facebook.com/v19.0`

## Execution order

**Step 1 — Verify credentials.** Before doing anything destructive:
- `GET /me` — confirm the token resolves
- `GET /{ad_account_id}?fields=name,account_status,currency,timezone_name,special_ad_categories` — confirm ad account is active (status=1). Note the `special_ad_categories` returned — the campaign payload must match exactly.
- `GET /{page_id}?fields=name,category` — confirm page access

If anything fails, stop and tell me which step and the error code/message.

**Step 2 — Create the campaign.** If credentials pass:

```
POST /{ad_account_id}/campaigns
{
  "name": "DMW_Leads_Launch_2026-04",
  "objective": "OUTCOME_LEADS",
  "status": "PAUSED",
  "special_ad_categories": <match what the account returned in Step 1 — usually []>,
  "buying_type": "AUCTION"
}
```

Save the returned campaign ID.

**Step 3 — Create Instant Form 1 (Inpatient).**

```
POST /{page_id}/leadgen_forms
```

- `name`: `DMW_Inpatient_IF_v1`
- `locale`: `en_US`
- `privacy_policy`: `{"url": "https://desmoinesrecovery.com/privacy-policy", "link_text": "Privacy Policy"}`
- `follow_up_action_url`: `https://desmoinesrecovery.com`
- `question_page_custom_headline`: `Help is closer than you think.`
- `questions`: JSON array with:
  1. `{"type": "FULL_NAME"}`
  2. `{"type": "PHONE"}`
  3. `{"type": "EMAIL"}`
  4. Custom multiple choice: `{"type": "CUSTOM", "key": "seeking_help_for", "label": "Who are you seeking help for?", "options": [{"value": "Myself"}, {"value": "A spouse or partner"}, {"value": "An adult child"}, {"value": "A parent"}, {"value": "Another family member or friend"}]}`
  5. Custom multiple choice: `{"type": "CUSTOM", "key": "insurance", "label": "Do you have health insurance?", "options": [{"value": "Yes — through an employer"}, {"value": "Yes — Medicaid or Medicare"}, {"value": "Yes — other / self-purchased"}, {"value": "No / I'm not sure"}]}`
- `thank_you_page`: `{"title": "Thanks — we'll call you shortly.", "body": "A specialist will reach out within 15 minutes during business hours. If you'd like to speak to someone right now, tap below to call us directly.", "button_type": "CALL_BUSINESS", "business_phone_number": "<we need the main DMW phone number — if not provided, omit the button_type and button_text fields>", "button_text": "Call Now"}`

Save the returned form ID.

**Step 4 — Create Instant Form 2 (Outpatient).** Same pattern as Step 3, but:

- `name`: `DMW_Outpatient_IF_v1`
- `question_page_custom_headline`: `Treatment that fits around your life.`
- Questions 1-3 same (FULL_NAME, PHONE, EMAIL)
- Question 4: Custom MC: `{"type": "CUSTOM", "key": "support_type", "label": "What kind of support are you looking for?", "options": [{"value": "Virtual / online treatment"}, {"value": "In-person outpatient in Iowa"}, {"value": "Not sure yet — want to talk to someone"}]}`
- Question 5: Insurance question same as Form 1
- Thank-you page same as Form 1

**Step 5 — Create Ad Set 1 (Inpatient).**

```
POST /{ad_account_id}/adsets
{
  "name": "DMW_Inpatient_MW_25-65",
  "campaign_id": "<from Step 2>",
  "status": "PAUSED",
  "daily_budget": 30000,
  "billing_event": "IMPRESSIONS",
  "optimization_goal": "LEAD_GENERATION",
  "bid_strategy": "LOWEST_COST_WITHOUT_CAP",
  "destination_type": "ON_AD",
  "promoted_object": {"page_id": "<META_PAGE_ID>"},
  "targeting": {
    "geo_locations": {
      "regions": [
        {"key": "<Iowa region key>"},
        {"key": "<Wisconsin region key>"}
      ],
      "cities": [
        {"key": "<Omaha NE key>", "radius": 40, "distance_unit": "mile"},
        {"key": "<Lincoln NE key>", "radius": 25, "distance_unit": "mile"},
        {"key": "<Minneapolis MN key>", "radius": 40, "distance_unit": "mile"},
        {"key": "<Rochester MN key>", "radius": 25, "distance_unit": "mile"},
        {"key": "<Sioux Falls SD key>", "radius": 40, "distance_unit": "mile"}
      ],
      "location_types": ["home"]
    },
    "age_min": 25,
    "age_max": 65,
    "genders": [1, 2],
    "locales": [6],
    "publisher_platforms": ["facebook", "instagram"],
    "facebook_positions": ["feed", "story", "video_feeds"],
    "instagram_positions": ["stream", "story", "reels", "explore"],
    "targeting_automation": {"advantage_audience": 1}
  },
  "start_time": "<tomorrow at 00:00 Central Time in ISO 8601, e.g. 2026-04-25T00:00:00-0500>"
}
```

Region and city keys need to be looked up first with:
```
GET /search?type=adgeolocation&location_types=["region"]&q=Iowa
GET /search?type=adgeolocation&location_types=["city"]&q=Omaha
```
...etc. Use the exact key strings returned.

Daily budget `30000` = $300 (Meta takes budgets in cents).

Save the returned ad set ID.

**Step 6 — Create Ad Set 2 (Outpatient).**

Same pattern, but:
- `name`: `DMW_Outpatient_IAWI_28-60`
- `daily_budget`: `20000` ($200)
- Targeting: only regions Iowa and Wisconsin (no cities), `age_min`: 28, `age_max`: 60

**Step 7 — Create the 10 ads.** For each ad, POST to `/{ad_account_id}/ads`:

```
{
  "name": "<ad name>",
  "adset_id": "<from Step 5 or 6>",
  "status": "PAUSED",
  "creative": {
    "object_story_spec": {
      "page_id": "<META_PAGE_ID>",
      "link_data": {
        "message": "<primary text>",
        "name": "<headline>",
        "description": "<link description>",
        "link": "https://desmoinesrecovery.com",
        "call_to_action": {
          "type": "LEARN_MORE",
          "value": {
            "lead_gen_form_id": "<Form 1 ID for Ad Set 1, Form 2 ID for Ad Set 2>"
          }
        }
      }
    },
    "degrees_of_freedom_spec": {
      "creative_features_spec": {"standard_enhancements": {"enroll_status": "OPT_OUT"}}
    }
  }
}
```

Note: I don't have images uploaded yet, so for now create the ads without `image_hash`. Meta will accept this for a DRAFT/PAUSED ad but you'll need to add images before going ACTIVE. Let me know when Step 7 completes and I'll handle image uploads separately.

### The 10 ads

**Ad Set 1 — Inpatient (uses Form 1):**

1. Name: `DMW_IP_Pickup_v1`
   - Primary text:
     ```
     Getting to treatment shouldn't be the hardest part.

     If you're somewhere in Iowa, Wisconsin, Nebraska, or the surrounding Midwest — and you've been trying to figure out how to actually get there — we can come to you.

     Free transportation up to 8 hours away. No cost, no catch. We send someone to pick you up and bring you to our Des Moines facility.

     Tap below to see if you qualify. Confidential, no pressure.
     ```
   - Headline: `Free Pickup — Iowa & the Midwest`
   - Description: `Transportation included, 100% private`

2. Name: `DMW_IP_Insurance_v1`
   - Primary text:
     ```
     Your insurance may cover treatment at 100%.

     We work with most major Midwest plans — including regional options that cover the full cost of inpatient care for Iowa and Wisconsin residents.

     Most people don't realize what their plan actually covers until they check. It takes about 60 seconds, stays private, and you'll know exactly what's included before you make any decision.

     Tap below to verify your coverage confidentially.
     ```
   - Headline: `Verify Your Insurance in 60 Seconds`
   - Description: `Free, confidential coverage check`

3. Name: `DMW_IP_Family_v1`
   - Primary text:
     ```
     Watching someone you love try to stop, and slip back into it — over and over — is one of the hardest things you'll go through.

     You don't have to figure this out alone.

     Our Iowa team works with families every day: what to say, what not to say, and how to get a loved one into care without it becoming another fight.

     If you're searching tonight, we're here. Tap below to speak with a specialist — no pressure, no judgment.
     ```
   - Headline: `Help for a Loved One Struggling`
   - Description: `Talk to a family specialist today`

4. Name: `DMW_IP_Detox_v1`
   - Primary text:
     ```
     If you've tried to stop drinking on your own and kept ending up back where you started — that's not a failure. That's how dependence works.

     Detoxing from alcohol without medical supervision can be dangerous, and going it alone rarely sticks.

     Our Des Moines facility offers medically supervised detox with 24/7 doctors and nurses on staff. Private rooms. Real care. Then a direct path into the next stage of treatment, so you're not starting over a week later.

     Tap below to learn what admission looks like.
     ```
   - Headline: `Medically Supervised Alcohol Detox`
   - Description: `24/7 doctors, private rooms`

5. Name: `DMW_IP_NewFacility_v1`
   - Primary text:
     ```
     A brand new, private recovery facility — right here in Iowa.

     For years, getting real treatment in Iowa meant driving to another state or settling for whatever was nearby. Not anymore.

     We're newly opened, intentionally small, and built around discretion. No shared waiting rooms with half your hometown. No one at work has to know.

     If you've been putting this off because of who might find out — we built this place for you.

     Tap below to speak with someone privately.
     ```
   - Headline: `Iowa's New Private Recovery Home`
   - Description: `Discreet care close to home`

**Ad Set 2 — Outpatient (uses Form 2):**

6. Name: `DMW_OP_Virtual_v1`
   - Primary text:
     ```
     Treatment you can actually fit into your life — from your living room.

     Our virtual outpatient program gives you the same clinical care as an in-person IOP, with licensed Iowa therapists, group and individual sessions, and structured accountability.

     You don't have to take time off work. You don't have to explain where you are. You just need a phone or laptop and a private space to connect.

     Tap below to see if virtual treatment is a fit.
     ```
   - Headline: `Virtual Treatment from Home`
   - Description: `Licensed Iowa therapists, private`

7. Name: `DMW_OP_Professional_v1`
   - Primary text:
     ```
     You don't look like what people picture when they hear "someone who needs help with drinking." That's exactly why so many high-functioning professionals wait too long.

     If the drinking has started to feel like it's running the show — even quietly — you're not alone. Our evening and flexible outpatient programs are built for people who still need their job, their privacy, and their schedule.

     No leave of absence. No uncomfortable conversations with HR.

     Tap below to learn about flexible programs.
     ```
   - Headline: `Help That Works Around Your Job`
   - Description: `Evening & flexible schedules`

8. Name: `DMW_OP_DualDx_v1`
   - Primary text:
     ```
     Anxiety. Depression. Drinking to sleep. It's rarely just one thing.

     Most programs treat mental health and substance use separately — which is why so many people cycle through therapy, then a meeting, then therapy again, and never really move forward.

     Our Iowa facility is dual-licensed to treat both together. Same team. Same treatment plan. Evidence-based, insurance covered.

     If you've felt like you're being sent in circles, tap below. We'll help you figure out where to start.
     ```
   - Headline: `Mental Health & Recovery, Together`
   - Description: `Dual-diagnosis specialists in Iowa`

9. Name: `DMW_OP_IOP_v1`
   - Primary text:
     ```
     Weekly therapy isn't always enough. A weekend meeting isn't always enough. For people who've tried the "I'll handle it" route and know where it goes, there's a middle path.

     Intensive outpatient gives you more structure than therapy and more freedom than inpatient. Three days a week, day or evening groups, plus individual sessions.

     You keep your life. You get the structure that actually holds.

     Tap below to see if IOP is the right fit.
     ```
   - Headline: `Structured IOP — Day or Evening`
   - Description: `More structured than weekly therapy`

10. Name: `DMW_OP_Early_v1`
    - Primary text:
      ```
      You don't have to lose the job, the marriage, or the license before you get help.

      Early treatment works better, costs less, and takes less time away from your life than waiting until things break.

      Our outpatient programs are built for people who know something's off and want to address it now — quietly, professionally, without a crisis making the choice for them.

      Tap below to speak with a specialist. Takes a few minutes. Stays between us.
      ```
    - Headline: `You Don't Have to Wait for a Crisis`
    - Description: `Private, when you're ready`

## Final output

After all 10 ads are created, return a clean summary:

```
Campaign ID: <id>
Ad Set 1 ID: <id>  (Inpatient, $300/day)
Ad Set 2 ID: <id>  (Outpatient, $200/day)
Form 1 ID: <id>    (Inpatient)
Form 2 ID: <id>    (Outpatient)

Ads created (all PAUSED):
  DMW_IP_Pickup_v1       → <ad id>
  DMW_IP_Insurance_v1    → <ad id>
  DMW_IP_Family_v1       → <ad id>
  DMW_IP_Detox_v1        → <ad id>
  DMW_IP_NewFacility_v1  → <ad id>
  DMW_OP_Virtual_v1      → <ad id>
  DMW_OP_Professional_v1 → <ad id>
  DMW_OP_DualDx_v1       → <ad id>
  DMW_OP_IOP_v1          → <ad id>
  DMW_OP_Early_v1        → <ad id>

Next: upload images and attach via image_hash, then set ads to ACTIVE after final QA.

Ads Manager link: https://adsmanager.facebook.com/adsmanager/manage/campaigns?act=<account_number>
```

## Important rules

- Every object created must have `status: "PAUSED"`. Never ACTIVE.
- Space API requests ~500ms apart to avoid rate limits.
- If any request fails, stop and print the full error body — don't retry blindly. Read the Meta Marketing API reference if you need to debug specific error codes (190 = bad token, 100 = missing permission, 2635 = creative rejected, 1487749 = special_ad_category mismatch).
- Do not invent phone numbers, URLs, or image hashes. If something's missing, ask me.
- Do not skip the credential verification in Step 1 — if anything is off, it's much easier to catch before we've created 13 objects.

Go.

---

## 4. When Claude Code finishes

It'll return a summary with all the IDs. Save those — you'll want them for image uploads and for when you eventually flip to ACTIVE.

To upload images and attach them to the ads, you can come back to me here (or continue in Claude Code) with the image files. The upload flow is: `POST /{ad_account_id}/adimages`, get the `image_hash` back, then PATCH each ad's creative to include `image_hash` in the `link_data`.

## 5. Security reminder

Once this is done, rotate the API token in Business Manager → System Users → your System User → **Revoke Token** → generate a fresh one. That token has now been typed into at least two conversation transcripts and your terminal history.

We are creating a meta ad campaign. It's a high volume lead campaign with a focus on instant form leads.

This is their website: https://desmoinesrecovery.com/ 

This is their facebook page: https://www.facebook.com/desmoineswellness

Below is a summary of our conversation from the fireflies account with Quadrant Health Group about their new facility, "Des Moines Wellness Center",

Iowa Facility Launch: Virtual outpatient services to start mid-June; initial marketing spend is $10,000 to $15,000 monthly, focusing on regional targets.
Market Positioning: Iowa opening targets underserved markets; plans include multi-level care services and unique insurance offerings to enhance patient access.
Iowa Facility Launch and Marketing Strategy
The upcoming Iowa facility launch is a key strategic priority, with plans to start virtual outpatient services ahead of inpatient openings to build payer profiles and cash flow.
The Iowa facility is scheduled to open virtual outpatient services in mid-June, around June 15, with inpatient opening planned roughly 35 days later (03:40)
Initial ad spend for Iowa marketing will start lightly at $10,000 to $15,000 per month, building gradually based on lead quality and volume (16:13)
Existing Instagram and Facebook pages will be activated immediately, with Chelsea tasked to set up ad accounts and campaigns aiming for a live launch by Friday (06:55, 15:57)
The marketing will focus on regional targeting within Iowa and surrounding Midwest states, emphasizing the unique Dean Health insurance plan that covers 100% of costs but is limited to that geography (07:56)
A pickup service offering 4-8 hour travel for patients to the facility is planned as a marketing asset to boost reach and conversion (09:22)
The Iowa program will offer all levels of care including detox, residential, partial hospitalization, intensive outpatient, and virtual outpatient with plans for outpatient housing and night programs in the future (10:23)
The facility has 48 inpatient beds and group space to manage an additional 30 outpatient clients, with escrow funds available for clinical expansion or additional inpatient capacity (12:24)
Catherine highlighted a dual license for mental health and substance abuse services, enabling billing for therapy separately and expanding outpatient treatment options (11:48)
Kyle sees this as a highly creative and flexible program with strong ROI potential due to unmet market demand and insurance coverage advantages (13:34)
Horacio and Kyle will co-manage the Iowa account launch to ensure focused execution and monitoring (14:17)
Focus on geographic segmentation within the Midwest for targeted spend will maximize returns by concentrating resources on high-value insurance plans and patient populations (08:41)
Separate campaigns planned for Wisconsin cities and broader Iowa markets leverage local insights and insurance coverage availability
Opening Iowa is viewed as a strategic move to enter a less crowded but growing market, leveraging unique insurance plans and regional outreach to gain a foothold (13:20)
Kyle emphasized that no competitors in his six years have targeted Iowa, highlighting a competitive advantage from early entry (25:24)
The team aims to build a multi-level care continuum from detox to outpatient, supported by flexible billing and virtual services, to maximize patient retention and payer mix
The pickup service and broad geographic reach across Midwest cities are key differentiators intended to enhance patient access and marketing appeal (09:31)

Please give me 2 ad sets to target their different areas of service. Within each ad set, we will have 4 to 5 different ads. First give me your idea of the two ad sets and the ads within each ad set.