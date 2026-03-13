# Meta Ads Data Architecture

## Overview

The Meta Ads system stores Facebook and Instagram advertising data across two storage systems:
- **PostgreSQL** (`clarion_postgres`) - Structured metadata, performance metrics, and relationships
- **AWS S3** (`clarion-meta-ads-media`) - Binary media files (images, videos, thumbnails)

---

## Database Schema

### Entity Relationship Diagram

```
┌─────────────────────┐
│  meta_ads_accounts  │ (Root entity - Ad Account)
└──────────┬──────────┘
           │
           │ 1:N
           ▼
┌─────────────────────┐       ┌─────────────────────┐
│  meta_ads_campaigns │       │   meta_ads_images   │
└──────────┬──────────┘       └─────────────────────┘
           │                            ▲
           │ 1:N                        │ FK (image_hash)
           ▼                            │
┌─────────────────────┐       ┌─────────────────────┐
│  meta_ads_ad_sets   │       │  meta_ads_creatives │
└──────────┬──────────┘       └─────────────────────┘
           │                            ▲
           │ 1:N                        │ FK (video_id)
           ▼                            │
┌─────────────────────┐       ┌─────────────────────┐
│    meta_ads_ads     │───────│   meta_ads_videos   │
└──────────┬──────────┘       └─────────────────────┘
           │
           │ 1:N
           ▼
┌─────────────────────────────┐
│   meta_ads_insights_daily   │
│ meta_ads_insights_demographics│
└─────────────────────────────┘
```

---

## Table Descriptions

### Core Hierarchy Tables

| Table | Primary Key | Purpose |
|-------|-------------|---------|
| `meta_ads_accounts` | `account_id` | Ad accounts with currency, timezone, status |
| `meta_ads_campaigns` | `campaign_id` | Campaigns with objective, budgets, status |
| `meta_ads_ad_sets` | `adset_id` | Ad sets with targeting rules (JSONB) |
| `meta_ads_ads` | `ad_id` | Individual ads linking to creatives |
| `meta_ads_creatives` | `creative_id` | Ad creative content (copy, CTA, media refs) |

### Media Storage Tables

| Table | Primary Key | Purpose |
|-------|-------------|---------|
| `meta_ads_images` | `image_hash` | Image metadata + S3 path reference |
| `meta_ads_videos` | `video_id` | Video metadata + S3 path reference |

### Performance Data Tables

| Table | Primary Key | Purpose |
|-------|-------------|---------|
| `meta_ads_insights_daily` | `id` | Daily metrics per ad (spend, clicks, CTR, etc.) |
| `meta_ads_insights_demographics` | `id` | Metrics broken down by age/gender |

### Supporting Tables

| Table | Primary Key | Purpose |
|-------|-------------|---------|
| `meta_ads_sync_log` | `id` | Tracks sync operations and errors |
| `meta_targeting_options` | `id` | Cached targeting interests/behaviors |
| `meta_leads` | `id` | Lead form submissions from ads |

### Legacy Tables (Deprecated)

| Table | Status |
|-------|--------|
| `meta_ads` | Replaced by `meta_ads_ads` |
| `meta_campaigns` | Replaced by `meta_ads_campaigns` |
| `meta_ad_insights` | Replaced by `meta_ads_insights_daily` |
| `meta_demographics` | Replaced by `meta_ads_insights_demographics` |

---

## Foreign Key Relationships

```
meta_ads_campaigns.account_id      → meta_ads_accounts.account_id
meta_ads_ad_sets.account_id        → meta_ads_accounts.account_id
meta_ads_ad_sets.campaign_id       → meta_ads_campaigns.campaign_id
meta_ads_ads.account_id            → meta_ads_accounts.account_id
meta_ads_ads.campaign_id           → meta_ads_campaigns.campaign_id
meta_ads_ads.adset_id              → meta_ads_ad_sets.adset_id
meta_ads_ads.creative_id           → meta_ads_creatives.creative_id
meta_ads_creatives.account_id      → meta_ads_accounts.account_id
meta_ads_creatives.image_hash      → meta_ads_images.image_hash
meta_ads_creatives.video_id        → meta_ads_videos.video_id
meta_ads_images.account_id         → meta_ads_accounts.account_id
meta_ads_videos.account_id         → meta_ads_accounts.account_id
meta_ads_insights_daily.ad_id      → meta_ads_ads.ad_id
meta_ads_insights_demographics.ad_id → meta_ads_ads.ad_id
```

---

## S3 Storage Structure

### Bucket Configuration

| Property | Value |
|----------|-------|
| Bucket Name | `clarion-meta-ads-media` |
| Region | `us-east-2` |
| Access | Private (IAM credentials required) |

### Folder Organization

```
clarion-meta-ads-media/
├── images/
│   └── {account_id}/
│       └── {image_hash}.jpg
├── videos/
│   └── {account_id}/
│       └── {video_id}.mp4
├── thumbnails/
│   └── {account_id}/
│       └── {video_id}.jpg
└── deploy/
    └── (deployment artifacts)
```

### Database ↔ S3 Connection

The `s3_path` column in media tables stores the S3 key:

```sql
-- meta_ads_images
image_hash: "abc123def456"
s3_path: "images/1364220978822205/abc123def456.jpg"

-- meta_ads_videos
video_id: "789xyz"
s3_path: "videos/1364220978822205/789xyz.mp4"
thumbnail_s3_path: "thumbnails/1364220978822205/789xyz.jpg"
```

---

## Key Indexes

### Performance-Critical Indexes

| Table | Index | Purpose |
|-------|-------|---------|
| `meta_ads_insights_daily` | `idx_meta_ads_insights_ad_date` | Fast daily lookups |
| `meta_ads_insights_daily` | `idx_meta_ads_insights_date` | Date range queries |
| `meta_ads_insights_demographics` | `idx_meta_ads_demo_ad_date` | Demographic analysis |
| `meta_ads_ads` | `idx_meta_ads_ads_status` | Filter active ads |
| `meta_ads_campaigns` | `idx_meta_ads_campaigns_status` | Filter active campaigns |

### Unique Constraints

| Table | Constraint | Columns |
|-------|------------|---------|
| `meta_ads_insights_daily` | `uq_meta_ads_insights_ad_date` | `(ad_id, date)` |
| `meta_ads_insights_demographics` | `uq_meta_ads_demo_ad_date_age_gender` | `(ad_id, date, age, gender)` |

---

## Data Flow

```
┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│   Meta API   │────▶│  Sync Jobs   │────▶│  PostgreSQL  │
└──────────────┘     └──────┬───────┘     └──────────────┘
                           │
                           │ (media files)
                           ▼
                    ┌──────────────┐
                    │   AWS S3     │
                    └──────────────┘
```

1. **Sync jobs** fetch data from Meta Marketing API
2. **Structured data** (campaigns, ads, metrics) → PostgreSQL
3. **Media files** (images, videos) → S3 with path stored in PostgreSQL
4. **Sync log** tracks each operation for debugging/retry

---

## JSONB Fields

Several tables use JSONB for flexible nested data:

| Table | Column | Contains |
|-------|--------|----------|
| `meta_ads_ad_sets` | `targeting` | Targeting rules (locations, interests, demographics) |
| `meta_ads_campaigns` | `special_ad_categories` | Housing, credit, employment restrictions |
| `meta_ads_creatives` | `object_story_spec` | Full creative specification from Meta |
| `meta_ads_creatives` | `asset_feed_spec` | Dynamic creative assets |
| `meta_ads_insights_daily` | `actions` | Conversion actions breakdown |
| `meta_ads_insights_daily` | `video_p*_watched` | Video completion metrics |
| `meta_targeting_options` | `path` | Targeting hierarchy path |

---

## Common Query Patterns

### Get campaign performance
```sql
SELECT c.name, SUM(i.spend), SUM(i.clicks)
FROM meta_ads_campaigns c
JOIN meta_ads_ads a ON a.campaign_id = c.campaign_id
JOIN meta_ads_insights_daily i ON i.ad_id = a.ad_id
WHERE i.date BETWEEN '2024-01-01' AND '2024-01-31'
GROUP BY c.name;
```

### Get ad with media
```sql
SELECT a.name, cr.headline, cr.body,
       img.s3_path as image_path,
       vid.s3_path as video_path
FROM meta_ads_ads a
JOIN meta_ads_creatives cr ON a.creative_id = cr.creative_id
LEFT JOIN meta_ads_images img ON cr.image_hash = img.image_hash
LEFT JOIN meta_ads_videos vid ON cr.video_id = vid.video_id;
```

### Check sync status
```sql
SELECT account_id, sync_type, status, started_at, error_message
FROM meta_ads_sync_log
WHERE started_at > NOW() - INTERVAL '24 hours'
ORDER BY started_at DESC;
```
