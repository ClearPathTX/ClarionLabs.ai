"""GA4 demo data seeder.

Generates 90 days of realistic GA4 traffic data for the demo organization.

The 19 GA4 daily tables have NO SQLAlchemy models in this repo — they're
created and populated by the CPTS Backend sync workers (separate repo,
shared `clarion_postgres` DB). This module writes to them via raw SQL.

Failure isolation: each per-table seed is wrapped in try/except so an
unexpected required column (we only know the schema from the fetcher's
SELECT statements, not from a local migration) doesn't abort the entire
seed. In production both repos share the DB so all columns are present;
in local dev / tests the entire seeder no-ops if the tables don't exist.
"""
import random
from datetime import date, datetime, timedelta
from typing import Dict, List

from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session


# ─────────────────────────────────────────────────────────────────────────────
# Dimension dictionaries — behavioral-health-realistic content
# ─────────────────────────────────────────────────────────────────────────────

# Channel mix sums to 1.0
_CHANNELS = [
    # (channel, source, medium, campaign_template, weight)
    ("Paid Search",       "google",       "cpc",      "gads_brand",            0.18),
    ("Paid Search",       "google",       "cpc",      "gads_detox",            0.20),
    ("Paid Search",       "google",       "cpc",      "gads_residential",      0.17),
    ("Paid Social",       "facebook",     "paid",     "meta_lead_gen",         0.18),
    ("Paid Social",       "instagram",    "paid",     "meta_awareness",        0.12),
    ("Direct",            "(direct)",     "(none)",   "(direct)",              0.08),
    ("Organic Search",    "google",       "organic",  "(organic)",             0.05),
    ("Referral",          "psychology-today.com", "referral", "(referral)",    0.02),
]

# Landing pages — entry pages users hit
_LANDING_PAGES = [
    # (path, title, conversion_factor, weight)
    ("/admissions",         "Admissions | Serenity Springs",       1.4, 0.10),
    ("/detox",              "Medical Detox Program | Serenity Springs", 1.6, 0.18),
    ("/residential",        "Residential Treatment | Serenity Springs", 1.3, 0.14),
    ("/iop",                "Intensive Outpatient | Serenity Springs",  1.1, 0.08),
    ("/insurance-vob",      "Verify Your Insurance | Serenity Springs", 2.2, 0.15),
    ("/locations/florida",  "Florida Treatment Center | Serenity Springs", 1.0, 0.08),
    ("/locations/arizona",  "Arizona Treatment Center | Serenity Springs", 1.0, 0.07),
    ("/locations/tennessee","Tennessee Treatment Center | Serenity Springs", 1.0, 0.06),
    ("/",                   "Serenity Springs Recovery — Behavioral Health", 0.8, 0.08),
    ("/about",              "About Us | Serenity Springs",           0.4, 0.03),
    ("/contact",            "Contact Us | Serenity Springs",         1.2, 0.03),
]

# Inner/secondary pages (page-views without landing). Sum ≈ 1.0 of inner views.
_INNER_PAGES = [
    ("/program/medication-assisted-treatment", "MAT Program | Serenity Springs",  0.08),
    ("/program/dual-diagnosis",                "Dual Diagnosis Care | Serenity Springs", 0.07),
    ("/program/family-program",                "Family Program | Serenity Springs", 0.05),
    ("/insurance/aetna",                       "Aetna Coverage | Serenity Springs", 0.06),
    ("/insurance/bcbs",                        "Blue Cross Blue Shield Coverage | Serenity Springs", 0.06),
    ("/insurance/cigna",                       "Cigna Coverage | Serenity Springs", 0.05),
    ("/insurance/uhc",                         "UnitedHealthcare Coverage | Serenity Springs", 0.05),
    ("/blog/what-to-expect-in-detox",          "What to Expect in Detox | Blog", 0.04),
    ("/blog/family-support-during-recovery",   "Family Support During Recovery | Blog", 0.04),
    ("/staff",                                 "Our Clinical Team | Serenity Springs", 0.03),
    ("/admissions/forms",                      "Admissions Forms | Serenity Springs", 0.02),
    ("/thank-you",                             "Thank You | Serenity Springs", 0.05),
]

_DEVICES = [
    # (device_category, weight)
    ("mobile",  0.65),
    ("desktop", 0.30),
    ("tablet",  0.05),
]

_BROWSERS = ["Chrome", "Safari", "Edge", "Firefox", "Samsung Internet"]
_OS_BY_DEVICE = {
    "mobile":  [("iOS", 0.48), ("Android", 0.52)],
    "desktop": [("Windows", 0.65), ("Macintosh", 0.28), ("Linux", 0.05), ("Chrome OS", 0.02)],
    "tablet":  [("iPadOS", 0.70), ("Android", 0.30)],
}

# Geo distribution skewed to facility states (FL/AZ/TN)
_GEO = [
    # (country, region, city, weight, is_local_facility)
    ("United States", "Florida",   "Miami",        0.07, True),
    ("United States", "Florida",   "Tampa",        0.06, True),
    ("United States", "Florida",   "Orlando",      0.05, True),
    ("United States", "Florida",   "Jacksonville", 0.04, True),
    ("United States", "Florida",   "Fort Lauderdale", 0.03, True),
    ("United States", "Arizona",   "Phoenix",      0.08, True),
    ("United States", "Arizona",   "Tucson",       0.05, True),
    ("United States", "Arizona",   "Mesa",         0.03, True),
    ("United States", "Arizona",   "Scottsdale",   0.02, True),
    ("United States", "Tennessee", "Nashville",    0.06, True),
    ("United States", "Tennessee", "Memphis",      0.04, True),
    ("United States", "Tennessee", "Knoxville",    0.03, True),
    ("United States", "Tennessee", "Chattanooga",  0.02, True),
    ("United States", "California","Los Angeles",  0.04, False),
    ("United States", "California","San Diego",    0.02, False),
    ("United States", "Texas",     "Houston",      0.03, False),
    ("United States", "Texas",     "Dallas",       0.03, False),
    ("United States", "Texas",     "Austin",       0.02, False),
    ("United States", "Georgia",   "Atlanta",      0.04, False),
    ("United States", "New York",  "New York",     0.03, False),
    ("United States", "Illinois",  "Chicago",      0.02, False),
    ("United States", "Ohio",      "Columbus",     0.02, False),
    ("United States", "Pennsylvania","Philadelphia", 0.02, False),
    ("United States", "Massachusetts","Boston",    0.02, False),
    ("United States", "Other",     "(not set)",    0.10, False),
    ("Canada",        "Ontario",   "Toronto",      0.02, False),
    ("Canada",        "Other",     "(not set)",    0.01, False),
    ("Mexico",        "Other",     "(not set)",    0.01, False),
]

# Events
_EVENTS = [
    # (event_name, is_key_event, mult_factor)
    ("page_view",         False, 2.4),   # ~2.4 per session
    ("session_start",     False, 1.0),
    ("first_visit",       False, 0.55),
    ("scroll",            False, 1.6),
    ("click",             False, 1.1),
    ("user_engagement",   False, 0.92),
    ("form_start",        False, 0.06),
    ("form_submit",       True,  0.022),  # key conversion
    ("phone_call_click",  True,  0.018),  # key conversion
    ("verify_insurance",  True,  0.015),  # key conversion
    ("file_download",     False, 0.012),
    ("outbound_click",    False, 0.020),
    ("video_start",       False, 0.030),
    ("video_complete",    False, 0.010),
    ("admissions_chat_open", True, 0.008),
]

# Languages
_LANGUAGES = [
    ("English (United States)", "en-us", 0.92),
    ("Spanish (Mexico)",        "es-mx", 0.06),
    ("English (United Kingdom)","en-gb", 0.008),
    ("Spanish (Spain)",         "es-es", 0.004),
    ("Portuguese (Brazil)",     "pt-br", 0.004),
    ("French (Canada)",         "fr-ca", 0.004),
]

# Content groups
_CONTENT_GROUPS = [
    # (content_group, content_type, weight)
    ("Services",   "Program Page",   0.40),
    ("Insurance",  "Information",    0.22),
    ("Locations",  "Location Page",  0.18),
    ("Blog",       "Article",        0.10),
    ("About",      "Information",    0.06),
    ("Contact",    "Form",           0.04),
]

# Site search terms
_SITE_SEARCH_TERMS = [
    ("insurance",   0.22),
    ("detox",       0.16),
    ("payment",     0.10),
    ("admissions",  0.09),
    ("hours",       0.07),
    ("phone",       0.06),
    ("aetna",       0.06),
    ("dual diagnosis", 0.05),
    ("medication", 0.05),
    ("family",      0.04),
    ("careers",     0.03),
    ("address",     0.03),
    ("blue cross",  0.02),
    ("MAT",         0.02),
]

# Files commonly downloaded
_FILES = [
    # (file_name, file_extension, page_path, weight)
    ("admissions-packet.pdf",       "pdf", "/admissions/forms",  0.30),
    ("insurance-vob-form.pdf",      "pdf", "/insurance-vob",     0.24),
    ("family-program-guide.pdf",    "pdf", "/program/family-program", 0.18),
    ("treatment-overview.pdf",      "pdf", "/",                  0.10),
    ("aftercare-resources.pdf",     "pdf", "/blog/family-support-during-recovery", 0.08),
    ("hippa-notice.pdf",            "pdf", "/about",             0.06),
    ("medication-checklist.pdf",    "pdf", "/program/medication-assisted-treatment", 0.04),
]

# Outbound clicks
_OUTBOUND_LINKS = [
    ("samhsa.gov",  "https://findtreatment.samhsa.gov", "/blog/family-support-during-recovery", 0.22),
    ("nih.gov",     "https://www.nih.gov/about-nih/what-we-do/nih-almanac/national-institute-drug-abuse-nida", "/program/medication-assisted-treatment", 0.18),
    ("aetna.com",   "https://www.aetna.com/individuals-families/find-a-doctor.html", "/insurance/aetna", 0.14),
    ("bcbs.com",    "https://www.bcbs.com/find-a-doctor", "/insurance/bcbs", 0.12),
    ("cigna.com",   "https://www.cigna.com/individuals-families/health-wellness", "/insurance/cigna", 0.10),
    ("uhc.com",     "https://www.uhc.com/find-a-doctor", "/insurance/uhc", 0.10),
    ("psychologytoday.com", "https://www.psychologytoday.com/us/treatment-rehab", "/staff", 0.08),
    ("aa.org",      "https://www.aa.org/find-aa-resources", "/blog/family-support-during-recovery", 0.06),
]

# Videos embedded on the site
_VIDEOS = [
    # (video_title, page_path, duration_factor, weight)
    ("Welcome to Serenity Springs",          "/",                         1.0, 0.30),
    ("A Day in Treatment at Serenity Springs","/residential",             1.3, 0.20),
    ("What Insurance Verification Looks Like","/insurance-vob",           0.7, 0.20),
    ("Inside Our Medical Detox Program",     "/detox",                    1.1, 0.15),
    ("Family Program Overview",              "/program/family-program",    0.9, 0.10),
    ("Meet Dr. Hayes — Medical Director",    "/staff",                    0.6, 0.05),
]

# Referring sites
_REFERRERS = [
    ("psychology-today.com",        "https://www.psychologytoday.com/us/treatment-rehab/", 0.32),
    ("samhsa.gov",                  "https://findtreatment.samhsa.gov/",                   0.18),
    ("google.com",                  "https://www.google.com/",                              0.14),
    ("facebook.com",                "https://www.facebook.com/",                            0.10),
    ("reddit.com",                  "https://www.reddit.com/r/recovery/",                   0.06),
    ("rehabcenter-reviews.com",     "https://www.rehabcenter-reviews.com/",                 0.05),
    ("addictioncenter.com",         "https://www.addictioncenter.com/",                     0.05),
    ("treatmentadvocate.org",       "https://treatmentadvocate.org/directory",              0.04),
    ("aa.org",                      "https://www.aa.org/",                                  0.03),
    ("instagram.com",               "https://www.instagram.com/",                           0.03),
]


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _bulk_insert(db: Session, table: str, columns: List[str], rows: List[Dict]) -> int:
    """Bulk insert via raw SQL with named parameters. Returns rows inserted."""
    if not rows:
        return 0
    placeholders = ", ".join(f":{c}" for c in columns)
    col_list = ", ".join(columns)
    sql = text(f"INSERT INTO {table} ({col_list}) VALUES ({placeholders})")
    db.execute(sql, rows)
    return len(rows)


def _weighted_split(total: int, weights: List[float]) -> List[int]:
    """Split an integer total across weights, preserving sum (last bucket absorbs rounding)."""
    out = [int(total * w) for w in weights]
    delta = total - sum(out)
    if out:
        out[-1] += delta
    return out


def _ensure_property_mapping(
    db: Session,
    demo_org_id: str,
    ga4_property_id: str,
    google_customer_id: int,
) -> int:
    """Get or insert the ga4_property_mapping row for the demo org, return its id."""
    existing = db.execute(
        text("SELECT id FROM ga4_property_mapping WHERE ga4_property_id = :pid"),
        {"pid": ga4_property_id},
    ).fetchone()
    if existing:
        # Make sure it's linked to the demo org (post-059 migration column)
        db.execute(
            text("""
                UPDATE ga4_property_mapping
                SET organization_id = :org_id, is_active = TRUE
                WHERE id = :id AND (organization_id IS NULL OR organization_id != :org_id)
            """),
            {"org_id": demo_org_id, "id": existing[0]},
        )
        db.commit()
        return existing[0]

    db.execute(
        text("""
            INSERT INTO ga4_property_mapping
                (ga4_property_id, google_ads_customer_id, property_name,
                 website_url, is_active, organization_id)
            VALUES
                (:pid, :cid, :name, :url, TRUE, :org_id)
        """),
        {
            "pid": ga4_property_id,
            "cid": str(google_customer_id),
            "name": "Serenity Springs Recovery",
            "url": "https://serenitysprings.example.com",
            "org_id": demo_org_id,
        },
    )
    db.commit()
    row = db.execute(
        text("SELECT id FROM ga4_property_mapping WHERE ga4_property_id = :pid"),
        {"pid": ga4_property_id},
    ).fetchone()
    return row[0]


# ─────────────────────────────────────────────────────────────────────────────
# Daily envelope — drives totals for every table on a given day
# ─────────────────────────────────────────────────────────────────────────────

def _daily_envelope(rng: random.Random, d: date, day_idx: int) -> Dict[str, float]:
    """Per-day baseline that all the per-table seeders draw from.

    Returns a dict with sessions, users, conversions etc. for THIS day, so
    cross-table totals stay broadly consistent (e.g. sum of channels ≈ summary).
    """
    weekday_factor = 1.0
    wd = d.weekday()  # 0=Mon
    if wd == 5:
        weekday_factor = 0.72
    elif wd == 6:
        weekday_factor = 0.62

    # Gentle 90-day upward trend, +30% by end of window
    trend_factor = 1.0 + (day_idx / 90.0) * 0.30
    noise = rng.uniform(0.85, 1.15)

    base_sessions = 360
    sessions = int(base_sessions * weekday_factor * trend_factor * noise)
    active_users = int(sessions * rng.uniform(0.70, 0.78))
    new_users = int(sessions * rng.uniform(0.50, 0.60))
    engaged_sessions = int(sessions * rng.uniform(0.58, 0.66))
    page_views = int(sessions * rng.uniform(2.2, 2.6))
    avg_duration = round(rng.uniform(170.0, 290.0), 1)
    engagement_rate = round(engaged_sessions / sessions if sessions else 0, 4)
    bounce_rate = round(1.0 - engagement_rate, 4)
    conversions = int(sessions * rng.uniform(0.022, 0.030))

    return {
        "sessions": sessions,
        "active_users": active_users,
        "new_users": new_users,
        "engaged_sessions": engaged_sessions,
        "page_views": page_views,
        "avg_session_duration": avg_duration,
        "engagement_rate": engagement_rate,
        "bounce_rate": bounce_rate,
        "conversions": conversions,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Per-table seeders
# ─────────────────────────────────────────────────────────────────────────────

def _seed_summary(db, mapping_id, org_id, days, envelopes, rng=None):
    rows = []
    for d, env in zip(days, envelopes):
        rows.append({
            "property_mapping_id": mapping_id,
            "organization_id": org_id,
            "date": d,
            "total_sessions": env["sessions"],
            "active_users": env["active_users"],
            "new_users": env["new_users"],
            "total_page_views": env["page_views"],
            "avg_session_duration": env["avg_session_duration"],
            "engagement_rate": env["engagement_rate"],
            "bounce_rate": env["bounce_rate"],
            "total_conversions": env["conversions"],
        })
    return _bulk_insert(
        db, "ga4_summary_daily",
        ["property_mapping_id", "organization_id", "date",
         "total_sessions", "active_users", "new_users", "total_page_views",
         "avg_session_duration", "engagement_rate", "bounce_rate", "total_conversions"],
        rows,
    )


def _seed_traffic(db, mapping_id, org_id, days, envelopes, rng):
    rows = []
    weights = [c[4] for c in _CHANNELS]
    for d, env in zip(days, envelopes):
        sess_split = _weighted_split(env["sessions"], weights)
        conv_split = _weighted_split(env["conversions"], weights)
        for (channel, source, medium, campaign, _w), s, c in zip(_CHANNELS, sess_split, conv_split):
            au = int(s * rng.uniform(0.70, 0.78))
            es = int(s * rng.uniform(0.55, 0.68))
            er = round(es / s, 4) if s else 0
            br = round(1.0 - er, 4)
            rows.append({
                "property_mapping_id": mapping_id,
                "organization_id": org_id,
                "date": d,
                "session_default_channel": channel,
                "session_source": source,
                "session_medium": medium,
                "session_campaign": campaign,
                "sessions": s,
                "active_users": au,
                "engaged_sessions": es,
                "engagement_rate": er,
                "bounce_rate": br,
                "conversions": c,
            })
    return _bulk_insert(
        db, "ga4_traffic_daily",
        ["property_mapping_id", "organization_id", "date",
         "session_default_channel", "session_source", "session_medium", "session_campaign",
         "sessions", "active_users", "engaged_sessions", "engagement_rate", "bounce_rate", "conversions"],
        rows,
    )


def _seed_landing_pages(db, mapping_id, org_id, days, envelopes, rng):
    rows = []
    weights = [p[3] for p in _LANDING_PAGES]
    for d, env in zip(days, envelopes):
        sess_split = _weighted_split(env["sessions"], weights)
        for (path, _title, conv_factor, _w), s in zip(_LANDING_PAGES, sess_split):
            au = int(s * rng.uniform(0.70, 0.78))
            nu = int(s * rng.uniform(0.50, 0.60))
            es = int(s * rng.uniform(0.55, 0.68))
            er = round(es / s, 4) if s else 0
            br = round(1.0 - er, 4)
            convs = int(env["conversions"] * (s / env["sessions"] if env["sessions"] else 0) * conv_factor)
            rows.append({
                "property_mapping_id": mapping_id,
                "organization_id": org_id,
                "date": d,
                "landing_page": path,
                "page_referrer": "(not set)",
                "sessions": s,
                "active_users": au,
                "new_users": nu,
                "engaged_sessions": es,
                "engagement_rate": er,
                "bounce_rate": br,
                "avg_session_duration": round(rng.uniform(150.0, 320.0), 1),
                "conversions": convs,
            })
    return _bulk_insert(
        db, "ga4_landing_pages_extended_daily",
        ["property_mapping_id", "organization_id", "date",
         "landing_page", "page_referrer",
         "sessions", "active_users", "new_users", "engaged_sessions",
         "engagement_rate", "bounce_rate", "avg_session_duration", "conversions"],
        rows,
    )


def _seed_pages(db, mapping_id, org_id, days, envelopes, rng):
    rows = []
    # Pages = landing pages (as entry) + inner pages
    page_universe = (
        [(p[0], p[1], p[3], True) for p in _LANDING_PAGES] +
        [(p[0], p[1], p[2], False) for p in _INNER_PAGES]
    )
    # Normalize weights
    total_w = sum(p[2] for p in page_universe)
    weights = [p[2] / total_w for p in page_universe]
    for d, env in zip(days, envelopes):
        pv_split = _weighted_split(env["page_views"], weights)
        for (path, title, _w, is_landing), pv in zip(page_universe, pv_split):
            sess = int(pv * rng.uniform(0.40, 0.55))
            au = int(sess * rng.uniform(0.70, 0.78))
            entrances = int(sess * (0.85 if is_landing else 0.10))
            exits = int(sess * rng.uniform(0.35, 0.55))
            br = round(rng.uniform(0.30, 0.55), 4)
            rows.append({
                "property_mapping_id": mapping_id,
                "organization_id": org_id,
                "date": d,
                "page_path": path,
                "page_title": title,
                "screen_page_views": pv,
                "sessions": sess,
                "active_users": au,
                "bounce_rate": br,
                "entrances": entrances,
                "exits": exits,
            })
    return _bulk_insert(
        db, "ga4_pages_daily",
        ["property_mapping_id", "organization_id", "date",
         "page_path", "page_title", "screen_page_views", "sessions",
         "active_users", "bounce_rate", "entrances", "exits"],
        rows,
    )


def _seed_geo(db, mapping_id, org_id, days, envelopes, rng):
    rows = []
    weights = [g[3] for g in _GEO]
    for d, env in zip(days, envelopes):
        sess_split = _weighted_split(env["sessions"], weights)
        conv_split = _weighted_split(env["conversions"], weights)
        for (country, region, city, _w, is_local), s, c in zip(_GEO, sess_split, conv_split):
            au = int(s * rng.uniform(0.70, 0.78))
            es = int(s * rng.uniform(0.55, 0.68))
            rows.append({
                "property_mapping_id": mapping_id,
                "organization_id": org_id,
                "date": d,
                "country": country,
                "region": region,
                "city": city,
                "sessions": s,
                "active_users": au,
                "engaged_sessions": es,
                "conversions": c,
            })
    return _bulk_insert(
        db, "ga4_geo_daily",
        ["property_mapping_id", "organization_id", "date",
         "country", "region", "city",
         "sessions", "active_users", "engaged_sessions", "conversions"],
        rows,
    )


def _seed_devices(db, mapping_id, org_id, days, envelopes, rng):
    rows = []
    # Build device × browser × OS combinations with weights
    combos = []  # (device, browser, os, weight)
    for device, dw in _DEVICES:
        os_list = _OS_BY_DEVICE[device]
        for browser in _BROWSERS:
            for os_name, ow in os_list:
                # Browser weighting roughly per device family
                if device == "mobile":
                    bw = {"Chrome": 0.45, "Safari": 0.42, "Samsung Internet": 0.08,
                          "Edge": 0.03, "Firefox": 0.02}.get(browser, 0.05)
                elif device == "desktop":
                    bw = {"Chrome": 0.62, "Edge": 0.16, "Safari": 0.10,
                          "Firefox": 0.10, "Samsung Internet": 0.02}.get(browser, 0.05)
                else:  # tablet
                    bw = {"Safari": 0.60, "Chrome": 0.30, "Samsung Internet": 0.05,
                          "Edge": 0.03, "Firefox": 0.02}.get(browser, 0.05)
                w = dw * bw * ow
                if w > 0.001:  # prune tiny combos
                    combos.append((device, browser, os_name, w))
    # Normalize
    total = sum(c[3] for c in combos)
    weights = [c[3] / total for c in combos]
    for d, env in zip(days, envelopes):
        sess_split = _weighted_split(env["sessions"], weights)
        conv_split = _weighted_split(env["conversions"], weights)
        for (device, browser, os_name, _w), s, c in zip(combos, sess_split, conv_split):
            au = int(s * rng.uniform(0.70, 0.78))
            es = int(s * rng.uniform(0.55, 0.68))
            er = round(es / s, 4) if s else 0
            br = round(1.0 - er, 4)
            rows.append({
                "property_mapping_id": mapping_id,
                "organization_id": org_id,
                "date": d,
                "device_category": device,
                "browser": browser,
                "operating_system": os_name,
                "sessions": s,
                "active_users": au,
                "engaged_sessions": es,
                "engagement_rate": er,
                "avg_session_duration": round(rng.uniform(150.0, 320.0), 1),
                "bounce_rate": br,
                "conversions": c,
            })
    return _bulk_insert(
        db, "ga4_devices_daily",
        ["property_mapping_id", "organization_id", "date",
         "device_category", "browser", "operating_system",
         "sessions", "active_users", "engaged_sessions", "engagement_rate",
         "avg_session_duration", "bounce_rate", "conversions"],
        rows,
    )


def _seed_events(db, mapping_id, org_id, days, envelopes, rng):
    rows = []
    for d, env in zip(days, envelopes):
        for event_name, is_key, mult in _EVENTS:
            count = int(env["sessions"] * mult * rng.uniform(0.85, 1.15))
            users = int(count * rng.uniform(0.45, 0.70))
            convs = count if is_key else 0
            rows.append({
                "property_mapping_id": mapping_id,
                "organization_id": org_id,
                "date": d,
                "event_name": event_name,
                "is_key_event": is_key,
                "event_count": count,
                "total_users": users,
                "conversions": convs,
            })
    return _bulk_insert(
        db, "ga4_events_daily",
        ["property_mapping_id", "organization_id", "date",
         "event_name", "is_key_event", "event_count", "total_users", "conversions"],
        rows,
    )


def _seed_acquisition(db, mapping_id, org_id, days, envelopes, rng):
    rows = []
    weights = [c[4] for c in _CHANNELS]
    for d, env in zip(days, envelopes):
        new_user_split = _weighted_split(env["new_users"], weights)
        conv_split = _weighted_split(env["conversions"], weights)
        for (channel, source, medium, campaign, _w), nu, c in zip(_CHANNELS, new_user_split, conv_split):
            es = int(nu * rng.uniform(0.55, 0.70))
            er = round(es / nu, 4) if nu else 0
            rows.append({
                "property_mapping_id": mapping_id,
                "organization_id": org_id,
                "date": d,
                "first_user_source": source,
                "first_user_medium": medium,
                "first_user_campaign": campaign,
                "first_user_channel_group": channel,
                "new_users": nu,
                "engaged_sessions": es,
                "engagement_rate": er,
                "conversions": c,
            })
    return _bulk_insert(
        db, "ga4_acquisition_daily",
        ["property_mapping_id", "organization_id", "date",
         "first_user_source", "first_user_medium", "first_user_campaign", "first_user_channel_group",
         "new_users", "engaged_sessions", "engagement_rate", "conversions"],
        rows,
    )


def _seed_user_types(db, mapping_id, org_id, days, envelopes, rng):
    rows = []
    for d, env in zip(days, envelopes):
        sessions = env["sessions"]
        new_sess = int(sessions * 0.55)
        ret_sess = sessions - new_sess
        for label, s in [("new", new_sess), ("returning", ret_sess)]:
            au = int(s * rng.uniform(0.85 if label == "new" else 0.55, 0.95 if label == "new" else 0.75))
            es = int(s * rng.uniform(0.50, 0.70))
            er = round(es / s, 4) if s else 0
            br = round(1.0 - er, 4)
            convs = int(env["conversions"] * (0.65 if label == "new" else 0.35))
            rows.append({
                "property_mapping_id": mapping_id,
                "organization_id": org_id,
                "date": d,
                "new_vs_returning": label,
                "sessions": s,
                "active_users": au,
                "engaged_sessions": es,
                "engagement_rate": er,
                "bounce_rate": br,
                "conversions": convs,
            })
    return _bulk_insert(
        db, "ga4_user_types_daily",
        ["property_mapping_id", "organization_id", "date",
         "new_vs_returning", "sessions", "active_users", "engaged_sessions",
         "engagement_rate", "bounce_rate", "conversions"],
        rows,
    )


def _seed_hourly_patterns(db, mapping_id, org_id, days, envelopes, rng):
    rows = []
    # Hour-of-day weighting: low overnight, peak weekday daytime + secondary evening
    hour_weights = [
        0.012, 0.008, 0.006, 0.005, 0.006, 0.010,  # 00-05
        0.018, 0.030, 0.045, 0.062, 0.075, 0.078,  # 06-11
        0.075, 0.072, 0.070, 0.065, 0.060, 0.055,  # 12-17
        0.055, 0.060, 0.058, 0.045, 0.030, 0.020,  # 18-23
    ]
    day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    for d, env in zip(days, envelopes):
        sess_split = _weighted_split(env["sessions"], hour_weights)
        conv_split = _weighted_split(env["conversions"], hour_weights)
        for hour, (s, c) in enumerate(zip(sess_split, conv_split)):
            au = int(s * rng.uniform(0.70, 0.78))
            rows.append({
                "property_mapping_id": mapping_id,
                "organization_id": org_id,
                "date": d,
                "hour": hour,
                "day_of_week_name": day_names[d.weekday()],
                "sessions": s,
                "active_users": au,
                "conversions": c,
            })
    return _bulk_insert(
        db, "ga4_hourly_patterns_daily",
        ["property_mapping_id", "organization_id", "date",
         "hour", "day_of_week_name", "sessions", "active_users", "conversions"],
        rows,
    )


def _seed_site_search(db, mapping_id, org_id, days, envelopes, rng):
    rows = []
    weights = [t[1] for t in _SITE_SEARCH_TERMS]
    for d, env in zip(days, envelopes):
        # site search is sparse: about 3% of sessions trigger one
        total_searches = max(1, int(env["sessions"] * rng.uniform(0.025, 0.040)))
        split = _weighted_split(total_searches, weights)
        for (term, _w), c in zip(_SITE_SEARCH_TERMS, split):
            if c == 0:
                continue
            users = int(c * rng.uniform(0.70, 0.95))
            rows.append({
                "property_mapping_id": mapping_id,
                "organization_id": org_id,
                "date": d,
                "search_term": term,
                "event_count": c,
                "total_users": users,
            })
    return _bulk_insert(
        db, "ga4_site_search_daily",
        ["property_mapping_id", "organization_id", "date",
         "search_term", "event_count", "total_users"],
        rows,
    )


def _seed_scroll_depth(db, mapping_id, org_id, days, envelopes, rng):
    rows = []
    # Long-content pages where scroll matters
    scroll_pages = ["/detox", "/residential", "/iop", "/insurance-vob",
                    "/blog/what-to-expect-in-detox", "/blog/family-support-during-recovery"]
    depths = [25, 50, 75, 90]
    # Decay: 25% reach more, 90% reach less
    depth_weights = [1.0, 0.72, 0.45, 0.22]
    for d, env in zip(days, envelopes):
        for page in scroll_pages:
            base = int(env["sessions"] * 0.012 * rng.uniform(0.85, 1.15))  # ~12% of daily sessions per long page
            for depth, dw in zip(depths, depth_weights):
                count = int(base * dw)
                users = int(count * rng.uniform(0.85, 0.95))
                rows.append({
                    "property_mapping_id": mapping_id,
                    "organization_id": org_id,
                    "date": d,
                    "page_path": page,
                    "percent_scrolled": depth,
                    "event_count": count,
                    "total_users": users,
                })
    return _bulk_insert(
        db, "ga4_scroll_depth_daily",
        ["property_mapping_id", "organization_id", "date",
         "page_path", "percent_scrolled", "event_count", "total_users"],
        rows,
    )


def _seed_file_downloads(db, mapping_id, org_id, days, envelopes, rng):
    rows = []
    weights = [f[3] for f in _FILES]
    for d, env in zip(days, envelopes):
        # ~1.2% of sessions download something
        total = max(0, int(env["sessions"] * rng.uniform(0.008, 0.015)))
        if total == 0:
            continue
        split = _weighted_split(total, weights)
        for (file_name, ext, page_path, _w), c in zip(_FILES, split):
            if c == 0:
                continue
            users = int(c * rng.uniform(0.85, 0.95))
            rows.append({
                "property_mapping_id": mapping_id,
                "organization_id": org_id,
                "date": d,
                "file_name": file_name,
                "file_extension": ext,
                "page_path": page_path,
                "event_count": c,
                "total_users": users,
            })
    return _bulk_insert(
        db, "ga4_file_downloads_daily",
        ["property_mapping_id", "organization_id", "date",
         "file_name", "file_extension", "page_path", "event_count", "total_users"],
        rows,
    )


def _seed_outbound_clicks(db, mapping_id, org_id, days, envelopes, rng):
    rows = []
    weights = [l[3] for l in _OUTBOUND_LINKS]
    for d, env in zip(days, envelopes):
        total = max(0, int(env["sessions"] * rng.uniform(0.015, 0.025)))
        if total == 0:
            continue
        split = _weighted_split(total, weights)
        for (domain, url, page_path, _w), c in zip(_OUTBOUND_LINKS, split):
            if c == 0:
                continue
            users = int(c * rng.uniform(0.85, 0.95))
            rows.append({
                "property_mapping_id": mapping_id,
                "organization_id": org_id,
                "date": d,
                "link_domain": domain,
                "link_url": url,
                "page_path": page_path,
                "event_count": c,
                "total_users": users,
            })
    return _bulk_insert(
        db, "ga4_outbound_clicks_daily",
        ["property_mapping_id", "organization_id", "date",
         "link_domain", "link_url", "page_path", "event_count", "total_users"],
        rows,
    )


def _seed_video_engagement(db, mapping_id, org_id, days, envelopes, rng):
    rows = []
    weights = [v[3] for v in _VIDEOS]
    for d, env in zip(days, envelopes):
        total = max(0, int(env["sessions"] * rng.uniform(0.025, 0.040)))
        if total == 0:
            continue
        split = _weighted_split(total, weights)
        for (title, page_path, dur_factor, _w), starts in zip(_VIDEOS, split):
            if starts == 0:
                continue
            completes = int(starts * rng.uniform(0.20, 0.45))
            users = int(starts * rng.uniform(0.85, 0.95))
            avg_pct = round(rng.uniform(38.0, 72.0), 1)
            rows.append({
                "property_mapping_id": mapping_id,
                "organization_id": org_id,
                "date": d,
                "video_title": title,
                "page_path": page_path,
                "video_starts": starts,
                "video_completions": completes,
                "total_users": users,
                "avg_video_percent": avg_pct,
            })
    return _bulk_insert(
        db, "ga4_video_engagement_daily",
        ["property_mapping_id", "organization_id", "date",
         "video_title", "page_path", "video_starts", "video_completions",
         "total_users", "avg_video_percent"],
        rows,
    )


def _seed_content_groups(db, mapping_id, org_id, days, envelopes, rng):
    rows = []
    weights = [g[2] for g in _CONTENT_GROUPS]
    for d, env in zip(days, envelopes):
        pv_split = _weighted_split(env["page_views"], weights)
        sess_split = _weighted_split(env["sessions"], weights)
        conv_split = _weighted_split(env["conversions"], weights)
        for (group, ctype, _w), pv, s, c in zip(_CONTENT_GROUPS, pv_split, sess_split, conv_split):
            rows.append({
                "property_mapping_id": mapping_id,
                "organization_id": org_id,
                "date": d,
                "content_group": group,
                "content_type": ctype,
                "screen_page_views": pv,
                "sessions": s,
                "conversions": c,
            })
    return _bulk_insert(
        db, "ga4_content_groups_daily",
        ["property_mapping_id", "organization_id", "date",
         "content_group", "content_type",
         "screen_page_views", "sessions", "conversions"],
        rows,
    )


def _seed_languages(db, mapping_id, org_id, days, envelopes, rng):
    rows = []
    weights = [l[2] for l in _LANGUAGES]
    for d, env in zip(days, envelopes):
        sess_split = _weighted_split(env["sessions"], weights)
        au_split = _weighted_split(env["active_users"], weights)
        conv_split = _weighted_split(env["conversions"], weights)
        for (lang, code, _w), s, au, c in zip(_LANGUAGES, sess_split, au_split, conv_split):
            rows.append({
                "property_mapping_id": mapping_id,
                "organization_id": org_id,
                "date": d,
                "language": lang,
                "language_code": code,
                "sessions": s,
                "active_users": au,
                "conversions": c,
            })
    return _bulk_insert(
        db, "ga4_languages_daily",
        ["property_mapping_id", "organization_id", "date",
         "language", "language_code",
         "sessions", "active_users", "conversions"],
        rows,
    )


def _seed_referrers(db, mapping_id, org_id, days, envelopes, rng):
    rows = []
    weights = [r[2] for r in _REFERRERS]
    for d, env in zip(days, envelopes):
        # Only a fraction of total sessions come from referrers (the 2% channel)
        total = max(0, int(env["sessions"] * rng.uniform(0.04, 0.07)))
        if total == 0:
            continue
        split = _weighted_split(total, weights)
        for (domain, ref_url, _w), s in zip(_REFERRERS, split):
            if s == 0:
                continue
            au = int(s * rng.uniform(0.70, 0.85))
            convs = int(s * rng.uniform(0.015, 0.030))
            rows.append({
                "property_mapping_id": mapping_id,
                "organization_id": org_id,
                "date": d,
                "referrer_domain": domain,
                "page_referrer": ref_url,
                "sessions": s,
                "active_users": au,
                "conversions": convs,
            })
    return _bulk_insert(
        db, "ga4_referrers_daily",
        ["property_mapping_id", "organization_id", "date",
         "referrer_domain", "page_referrer",
         "sessions", "active_users", "conversions"],
        rows,
    )


def _seed_google_ads_bridge(db, mapping_id, org_id, customer_id, days, envelopes, rng):
    """Bridge to Google Ads campaigns. Reuses the same 15 campaigns the
    Google Ads seeder creates so attribution joins work end-to-end."""
    rows = []
    # 15 campaigns: facility (3) × suffix (5) — mirrors demo_service.py FACILITIES + CAMPAIGN_TEMPLATES
    campaign_idx = 0
    campaigns = []
    for facility in ["Serenity Springs", "New Horizons", "Pathway Recovery"]:
        for suffix in ["Detox", "Residential", "Insurance VOB", "Brand", "Remarketing"]:
            campaign_idx += 1
            cid = customer_id * 100 + campaign_idx
            campaigns.append((cid, f"{facility} - {suffix}"))

    ad_groups_per_campaign = 2
    keywords_per_ad_group = 3

    # Roughly 55% of paid search comes via these campaigns — that's the Paid Search chunk
    for d, env in zip(days, envelopes):
        paid_sessions = int(env["sessions"] * 0.55)
        paid_convs = int(env["conversions"] * 0.55)
        per_campaign_sess = paid_sessions // len(campaigns) if campaigns else 0
        per_campaign_conv = paid_convs // len(campaigns) if campaigns else 0
        for cid, cname in campaigns:
            for ag_idx in range(ad_groups_per_campaign):
                ag_id = cid * 10 + ag_idx
                ag_name = f"{cname} - AG{ag_idx + 1}"
                for kw_idx in range(keywords_per_ad_group):
                    kw = _keyword_for(cname, kw_idx)
                    s = max(0, int(per_campaign_sess / (ad_groups_per_campaign * keywords_per_ad_group)
                                    * rng.uniform(0.7, 1.3)))
                    c = max(0, int(per_campaign_conv / (ad_groups_per_campaign * keywords_per_ad_group)))
                    au = int(s * rng.uniform(0.70, 0.78))
                    es = int(s * rng.uniform(0.55, 0.68))
                    clicks = int(s * rng.uniform(0.85, 1.10))
                    impressions = int(clicks * rng.uniform(8, 18))
                    cost = round(clicks * rng.uniform(2.50, 6.50), 2)
                    br = round(rng.uniform(0.32, 0.55), 4)
                    rows.append({
                        "property_mapping_id": mapping_id,
                        "organization_id": org_id,
                        "date": d,
                        "google_ads_campaign_id": str(cid),
                        "google_ads_campaign_name": cname,
                        "google_ads_ad_group_id": str(ag_id),
                        "google_ads_ad_group_name": ag_name,
                        "google_ads_keyword_text": kw,
                        "sessions": s,
                        "active_users": au,
                        "engaged_sessions": es,
                        "conversions": c,
                        "google_ads_clicks": clicks,
                        "google_ads_impressions": impressions,
                        "google_ads_cost": cost,
                        "bounce_rate": br,
                    })
    return _bulk_insert(
        db, "ga4_google_ads_daily",
        ["property_mapping_id", "organization_id", "date",
         "google_ads_campaign_id", "google_ads_campaign_name",
         "google_ads_ad_group_id", "google_ads_ad_group_name",
         "google_ads_keyword_text",
         "sessions", "active_users", "engaged_sessions", "conversions",
         "google_ads_clicks", "google_ads_impressions", "google_ads_cost", "bounce_rate"],
        rows,
    )


def _keyword_for(campaign_name: str, idx: int) -> str:
    """Pick a realistic search keyword that matches the campaign theme."""
    name_lower = campaign_name.lower()
    if "detox" in name_lower:
        return ["alcohol detox near me", "drug detox center", "medical detox florida"][idx % 3]
    if "residential" in name_lower:
        return ["inpatient drug rehab", "residential treatment center", "30 day rehab program"][idx % 3]
    if "insurance" in name_lower or "vob" in name_lower:
        return ["aetna rehab coverage", "blue cross addiction treatment", "verify insurance rehab"][idx % 3]
    if "brand" in name_lower:
        return ["serenity springs recovery", "serenity springs detox", "serenity springs reviews"][idx % 3]
    return ["addiction treatment", "drug rehab", "alcohol rehab"][idx % 3]


# ─────────────────────────────────────────────────────────────────────────────
# Public entry point
# ─────────────────────────────────────────────────────────────────────────────

def seed_demo_ga4(
    db: Session,
    demo_org_id: str,
    ga4_property_id: str,
    google_customer_id: int,
) -> None:
    """Seed 90 days of GA4 demo data across 19 daily tables.

    No-ops gracefully if the GA4 tables don't exist (local dev) or if the
    demo data has already been seeded.
    """
    # Probe table existence with a cheap query. ga4_summary_daily is the canonical one.
    try:
        db.execute(text("SELECT 1 FROM ga4_summary_daily LIMIT 1")).fetchone()
    except Exception as exc:
        logger.warning(
            f"GA4 tables not available in this database, skipping GA4 demo seed: {exc}"
        )
        db.rollback()
        return

    mapping_id = _ensure_property_mapping(
        db, demo_org_id, ga4_property_id, google_customer_id
    )

    rng = random.Random(42)
    end_date = date.today()
    days = [end_date - timedelta(days=89 - i) for i in range(90)]
    envelopes = [_daily_envelope(rng, d, i) for i, d in enumerate(days)]

    # (seeder_name, table_name, fn) — table_name follows the ga4_<name>_daily convention
    seeders = [
        ("summary",          "ga4_summary_daily",          _seed_summary),
        ("traffic",          "ga4_traffic_daily",          _seed_traffic),
        ("landing_pages",    "ga4_landing_pages_extended_daily", _seed_landing_pages),
        ("pages",            "ga4_pages_daily",            _seed_pages),
        ("geo",              "ga4_geo_daily",              _seed_geo),
        ("devices",          "ga4_devices_daily",          _seed_devices),
        ("events",           "ga4_events_daily",           _seed_events),
        ("acquisition",      "ga4_acquisition_daily",      _seed_acquisition),
        ("user_types",       "ga4_user_types_daily",       _seed_user_types),
        ("hourly_patterns",  "ga4_hourly_patterns_daily",  _seed_hourly_patterns),
        ("site_search",      "ga4_site_search_daily",      _seed_site_search),
        ("scroll_depth",     "ga4_scroll_depth_daily",     _seed_scroll_depth),
        ("file_downloads",   "ga4_file_downloads_daily",   _seed_file_downloads),
        ("outbound_clicks",  "ga4_outbound_clicks_daily",  _seed_outbound_clicks),
        ("video_engagement", "ga4_video_engagement_daily", _seed_video_engagement),
        ("content_groups",   "ga4_content_groups_daily",   _seed_content_groups),
        ("languages",        "ga4_languages_daily",        _seed_languages),
        ("referrers",        "ga4_referrers_daily",        _seed_referrers),
    ]

    inserted: Dict[str, int] = {}
    skipped: List[str] = []
    failed: List[str] = []
    for name, table, fn in seeders:
        # Per-table idempotency: skip only this seeder if its table is already populated.
        # Single-table probes against ga4_summary_daily used to lock out repair runs after
        # a partial failure — every later table would silently never seed.
        try:
            existing = db.execute(
                text(f"SELECT 1 FROM {table} WHERE organization_id = :org_id LIMIT 1"),
                {"org_id": demo_org_id},
            ).fetchone()
        except Exception as exc:
            db.rollback()
            failed.append(name)
            logger.warning(f"GA4 seed step '{name}' existence probe failed: {exc}")
            continue
        if existing is not None:
            skipped.append(name)
            continue
        try:
            n = fn(db, mapping_id, demo_org_id, days, envelopes, rng)
            db.commit()  # makes this seeder's rows durable
            inserted[name] = n
        except Exception as exc:
            db.rollback()  # discards in-flight inserts for this seeder only
            failed.append(name)
            logger.warning(f"GA4 seed step '{name}' failed: {exc}")

    # google_ads_bridge has a different signature (needs customer_id), runs last
    bridge_state = "unknown"  # "missing" | "present" | "probe_failed"
    try:
        row = db.execute(
            text("SELECT 1 FROM ga4_google_ads_daily WHERE organization_id = :org_id LIMIT 1"),
            {"org_id": demo_org_id},
        ).fetchone()
        bridge_state = "present" if row is not None else "missing"
    except Exception as exc:
        db.rollback()
        bridge_state = "probe_failed"
        failed.append("google_ads_bridge")
        logger.warning(f"GA4 seed step 'google_ads_bridge' existence probe failed: {exc}")

    if bridge_state == "missing":
        try:
            n = _seed_google_ads_bridge(
                db, mapping_id, demo_org_id, google_customer_id, days, envelopes, rng
            )
            db.commit()
            inserted["google_ads_bridge"] = n
        except Exception as exc:
            db.rollback()
            failed.append("google_ads_bridge")
            logger.warning(f"GA4 seed step 'google_ads_bridge' failed: {exc}")
    elif bridge_state == "present":
        skipped.append("google_ads_bridge")

    total = sum(inserted.values())
    if failed:
        logger.warning(
            f"GA4 demo seed complete with {len(failed)} failures: {failed}. "
            f"Inserted {total} rows across {len(inserted)} tables. Skipped (already seeded): {skipped}."
        )
    else:
        logger.info(
            f"GA4 demo seed complete: {total} rows across {len(inserted)} tables seeded, "
            f"{len(skipped)} already present. Counts: {inserted}"
        )


# ─────────────────────────────────────────────────────────────────────────────
# Cleanup (called from demo_service._delete_demo_data)
# ─────────────────────────────────────────────────────────────────────────────

_GA4_DAILY_TABLES = [
    "ga4_summary_daily",
    "ga4_traffic_daily",
    "ga4_pages_daily",
    "ga4_landing_pages_extended_daily",
    "ga4_geo_daily",
    "ga4_devices_daily",
    "ga4_events_daily",
    "ga4_acquisition_daily",
    "ga4_user_types_daily",
    "ga4_hourly_patterns_daily",
    "ga4_site_search_daily",
    "ga4_scroll_depth_daily",
    "ga4_file_downloads_daily",
    "ga4_outbound_clicks_daily",
    "ga4_video_engagement_daily",
    "ga4_content_groups_daily",
    "ga4_languages_daily",
    "ga4_referrers_daily",
    "ga4_google_ads_daily",
]


def delete_demo_ga4(db: Session, demo_org_id: str) -> None:
    """Delete all demo GA4 rows + the property_mapping row.

    Each table is deleted in its own statement and failures are logged but
    don't abort the cleanup — same defensive posture as the seeder, since
    the tables might not exist locally.
    """
    deleted_any = False
    for table in _GA4_DAILY_TABLES:
        try:
            result = db.execute(
                text(f"DELETE FROM {table} WHERE organization_id = :org_id"),
                {"org_id": demo_org_id},
            )
            if result.rowcount:
                logger.debug(f"Deleted {result.rowcount} rows from {table}")
                deleted_any = True
        except Exception as exc:
            db.rollback()
            logger.debug(f"GA4 delete from {table} skipped: {exc}")

    try:
        db.execute(
            text("DELETE FROM ga4_property_mapping WHERE organization_id = :org_id"),
            {"org_id": demo_org_id},
        )
    except Exception as exc:
        db.rollback()
        logger.debug(f"GA4 property_mapping delete skipped: {exc}")

    if deleted_any:
        db.commit()
        logger.info("Demo GA4 data deleted")
