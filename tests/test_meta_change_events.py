"""
Tests for the Meta Ads change-events feature.

Three layers:
- Renderer service: pure unit tests (no DB).
- API endpoints: TestClient against a fresh SQLite app with just the
  tables we need. Doesn't touch the shared conftest fixtures so it's
  insulated from other suites.
- Celery freshness task: in-process exercise of the notification rule.

The Postgres-only SQLA types (JSONB, BigInteger, TIMESTAMPTZ) are aliased
to SQLite-compatible compilations via the shims already wired in conftest
(JSONB → TEXT, BigInteger → INTEGER for autoincrement).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import sessionmaker

from app.db.session import Base, get_db
from app.models.sqlalchemy_models import (
    Facility,
    MetaAdsAd,
    MetaAdsAdSet,
    MetaAdsCampaign,
    MetaAdsChangeEvent,
    MetaAdsCreative,
    MetaAdsInsightsDaily,
    Notification,
    Organization,
    OrganizationMember,
    OrganizationMetaAdsAccount,
    OrganizationMetaLead,
    OrganizationOAuthConnection,
    User,
)
from app.routes import meta_change_events_api
from app.services.meta_change_event_renderer import (
    SIGNIFICANCE_HIGH,
    SIGNIFICANCE_LOW,
    SIGNIFICANCE_MEDIUM,
    classify_significance,
    render_event,
    render_event_compact,
    translate_object_type,
)


# =============================================================================
# Renderer service — pure unit tests
# =============================================================================


class TestTranslateObjectType:
    """Meta's legacy `object_type` strings → canonical UI labels."""

    def test_campaign_group_becomes_campaign(self):
        # Meta's CAMPAIGN_GROUP is what users call a "campaign" in the UI.
        # Leaking the raw value is THE bug this translator exists to prevent.
        assert translate_object_type("CAMPAIGN_GROUP") == "campaign"

    def test_campaign_becomes_ad_set(self):
        # Meta's CAMPAIGN is what users call an "ad set" — the most confusing
        # off-by-one in the entire Marketing API. Lock this with a test.
        assert translate_object_type("CAMPAIGN") == "ad set"

    def test_adgroup_becomes_ad(self):
        assert translate_object_type("ADGROUP") == "ad"

    def test_account_stays_account(self):
        assert translate_object_type("ACCOUNT") == "account"

    def test_case_insensitive(self):
        assert translate_object_type("campaign_group") == "campaign"
        assert translate_object_type("AdGroup") == "ad"

    def test_unknown_falls_back_lowercased(self):
        # A future Meta type we don't know about — render something readable.
        assert translate_object_type("PIXEL_EVENT") == "pixel_event"

    def test_none_is_safe(self):
        assert translate_object_type(None) == "unknown"
        assert translate_object_type("") == "unknown"


class TestClassifySignificance:
    def test_budget_is_high(self):
        assert classify_significance("daily_budget_updated") == SIGNIFICANCE_HIGH
        assert classify_significance("ad_set_budget_changed") == SIGNIFICANCE_HIGH

    def test_status_is_high(self):
        assert classify_significance("status_updated") == SIGNIFICANCE_HIGH

    def test_targeting_is_high(self):
        assert classify_significance("targeting_updated") == SIGNIFICANCE_HIGH

    def test_creative_thumbnail_is_low(self):
        # Creative thumbnail noise — we want this hidden behind the toggle.
        assert classify_significance("creative_thumbnail_regenerated") == SIGNIFICANCE_LOW

    def test_unknown_is_medium(self):
        assert classify_significance("some_weird_event") == SIGNIFICANCE_MEDIUM


class TestRenderEvent:
    def test_budget_update_renders_money(self):
        rendered = render_event(
            "daily_budget_updated",
            {"old_value": "10000", "new_value": "15000"},
            None,
        )
        # 10000 / 15000 are treated as cents → $100.00 / $150.00.
        assert "$100.00" in rendered["headline"]
        assert "$150.00" in rendered["headline"]
        assert rendered["icon"] == "dollar-sign"
        assert len(rendered["diff"]) == 1
        assert rendered["diff"][0]["before"] == "$100.00"

    def test_status_update_renders_old_new(self):
        rendered = render_event(
            "status_updated",
            {"old_value": "PAUSED", "new_value": "ACTIVE"},
            None,
        )
        assert "PAUSED" in rendered["headline"]
        assert "ACTIVE" in rendered["headline"]
        assert rendered["icon"] == "power"

    def test_targeting_summarizes_changed_keys(self):
        rendered = render_event(
            "targeting_updated",
            {
                "old_value": {"geo_locations": "old", "interests": "old", "age_min": 25},
                "new_value": {"geo_locations": "new", "interests": "new", "age_min": 25},
            },
            None,
        )
        # age_min is unchanged so it shouldn't appear in the summary.
        assert "geo_locations" in rendered["headline"]
        assert "interests" in rendered["headline"]
        assert "age_min" not in rendered["headline"]

    def test_unknown_event_falls_back_to_translated_string(self):
        rendered = render_event(
            "weird_proprietary_event",
            None,
            "Pixel match-rate threshold crossed",
        )
        assert rendered["headline"] == "Pixel match-rate threshold crossed"

    def test_unknown_event_no_translation_humanizes_type(self):
        rendered = render_event("ad_account_audit_thing", None, None)
        # Underscores → spaces; first letter capitalized.
        assert rendered["headline"].startswith("Ad account audit thing")

    def test_malformed_payload_doesnt_crash(self):
        # Payload that would explode a typed renderer should still produce
        # a row — the feed must never break on one bad event.
        rendered = render_event("daily_budget_updated", "not-a-dict", None)
        assert rendered["headline"]
        assert "icon" in rendered

    def test_compact_truncates(self):
        long_string = "x" * 500
        out = render_event_compact("unknown_event", None, long_string, max_len=50)
        assert len(out) <= 50
        assert out.endswith("…")


# =============================================================================
# API endpoint tests — focused, no shared conftest
# =============================================================================


@pytest.fixture(scope="module")
def api_engine():
    """Module-scoped SQLite engine with only the tables we need."""
    # Reuse the existing JSONB / BigInteger SQLite shims from conftest.
    # Just importing conftest registers them on the global compiler registry.
    from tests import conftest  # noqa: F401

    from sqlalchemy import create_engine
    from sqlalchemy.pool import StaticPool

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _pragma(conn, _record):
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    tables = [
        Organization.__table__,
        # Epic 12 added User.default_facility_id FK → facilities. Even with a
        # nullable FK SQLite requires the table to exist under PRAGMA
        # foreign_keys=ON.
        Facility.__table__,
        User.__table__,
        OrganizationMember.__table__,
        OrganizationOAuthConnection.__table__,
        OrganizationMetaAdsAccount.__table__,
        # Campaign/AdSet/Ad/Creative needed by /context endpoint tests.
        MetaAdsCampaign.__table__,
        MetaAdsAdSet.__table__,
        MetaAdsCreative.__table__,
        MetaAdsAd.__table__,
        # Insights table — Tier 2 impact compute queries it on every event.
        MetaAdsInsightsDaily.__table__,
        # Tier 3 lead attribution queries this table for every impact compute.
        OrganizationMetaLead.__table__,
        MetaAdsChangeEvent.__table__,
        Notification.__table__,
    ]
    Base.metadata.create_all(bind=engine, tables=tables)
    yield engine


@pytest.fixture
def api_session(api_engine):
    """One per-test session over the module engine."""
    from sqlalchemy import text as sa_text

    Session = sessionmaker(bind=api_engine)
    s = Session()
    yield s
    # Disable FK enforcement during cleanup — the models declare cascade
    # relationships to tables we deliberately don't include here (e.g.
    # CampaignAlert.notification_id), and SQLite would otherwise try to
    # cascade into nonexistent tables.
    s.rollback()
    s.execute(sa_text("PRAGMA foreign_keys=OFF"))
    for t in [
        Notification.__table__,
        MetaAdsChangeEvent.__table__,
        OrganizationMetaLead.__table__,
        MetaAdsInsightsDaily.__table__,
        MetaAdsAd.__table__,
        MetaAdsCreative.__table__,
        MetaAdsAdSet.__table__,
        MetaAdsCampaign.__table__,
        OrganizationMetaAdsAccount.__table__,
        OrganizationOAuthConnection.__table__,
        OrganizationMember.__table__,
        User.__table__,
        Facility.__table__,
        Organization.__table__,
    ]:
        s.execute(t.delete())
    s.execute(sa_text("PRAGMA foreign_keys=ON"))
    s.commit()
    s.close()


@pytest.fixture
def app_with_overrides(api_session):
    """FastAPI app with the change events router and tenant overrides.

    We bypass the real auth path — tests don't exercise it. Same pattern
    as the connection_health task tests.
    """
    from app.core.tenant import TenantContext, get_tenant_context

    app = FastAPI()
    app.include_router(meta_change_events_api.router)

    # Seed an org + admin user so tenant context resolves.
    org_id = "00000000-0000-4000-a000-aaaaaaaa0001"
    org = Organization(id=org_id, name="Test Org", slug="test-org", status="active")
    user = User(
        email="admin@example.com",
        hashed_password="x",
        is_active=True,
        is_superuser=True,
    )
    api_session.add(org)
    api_session.add(user)
    api_session.commit()
    api_session.refresh(user)
    api_session.add(
        OrganizationMember(
            organization_id=org_id,
            user_id=user.id,
            role="owner",
            status="active",
        )
    )
    api_session.commit()
    membership = (
        api_session.query(OrganizationMember)
        .filter_by(organization_id=org_id, user_id=user.id)
        .first()
    )

    def _override_db():
        try:
            yield api_session
        finally:
            pass  # session cleanup handled by api_session fixture

    def _override_tenant():
        return TenantContext(
            organization=org,
            membership=membership,
            user=user,
            org_id=org_id,
            is_platform_admin=False,
        )

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_tenant_context] = _override_tenant

    return app, org_id


def _seed_event(
    session,
    org_id: str,
    *,
    account_id: str = "1364220978822205",
    event_type: str = "daily_budget_updated",
    object_id: str = "111",
    object_type: str = "CAMPAIGN_GROUP",
    object_name: str = "Test Campaign",
    actor_id: str = "user_42",
    actor_name: str = "Alice",
    extra_data: dict | None = None,
    event_time: datetime | None = None,
    dedup_hash: str | None = None,
) -> MetaAdsChangeEvent:
    ev = MetaAdsChangeEvent(
        organization_id=org_id,
        account_id=account_id,
        event_time=event_time or datetime.now(timezone.utc),
        event_type=event_type,
        translated_event_type=None,
        object_id=object_id,
        object_type=object_type,
        object_name=object_name,
        actor_id=actor_id,
        actor_name=actor_name,
        extra_data=extra_data or {"old_value": "10000", "new_value": "15000"},
        dedup_hash=dedup_hash or f"hash_{object_id}_{event_type}_{event_time}",
    )
    session.add(ev)
    session.commit()
    return ev


class TestChangeEventsListEndpoint:
    def test_empty_returns_empty_feed(self, app_with_overrides):
        app, _ = app_with_overrides
        client = TestClient(app)
        r = client.get("/meta/dashboard/changes")
        assert r.status_code == 200
        data = r.json()
        assert data["events"] == []
        assert data["total_in_window"] == 0
        assert data["has_more"] is False
        assert data["facets"]["event_types"] == []

    def test_translates_object_type_in_response(self, app_with_overrides, api_session):
        """The raw CAMPAIGN_GROUP must NEVER leak past the API."""
        app, org_id = app_with_overrides
        _seed_event(api_session, org_id, object_type="CAMPAIGN_GROUP")
        client = TestClient(app)
        r = client.get("/meta/dashboard/changes")
        assert r.status_code == 200
        data = r.json()
        assert len(data["events"]) == 1
        ev = data["events"][0]
        assert ev["object_type"] == "campaign"
        assert ev["object_type_raw"] == "CAMPAIGN_GROUP"

    def test_filter_by_canonical_object_type_label(self, app_with_overrides, api_session):
        """Filtering by 'ad set' must hit Meta's CAMPAIGN rows."""
        app, org_id = app_with_overrides
        _seed_event(
            api_session,
            org_id,
            object_type="CAMPAIGN",
            object_id="adset_1",
            dedup_hash="h1",
        )
        _seed_event(
            api_session,
            org_id,
            object_type="CAMPAIGN_GROUP",
            object_id="campaign_1",
            dedup_hash="h2",
        )
        client = TestClient(app)
        r = client.get("/meta/dashboard/changes?object_type=ad+set")
        assert r.status_code == 200
        data = r.json()
        assert len(data["events"]) == 1
        assert data["events"][0]["object_type"] == "ad set"

    def test_pagination_cursor(self, app_with_overrides, api_session):
        app, org_id = app_with_overrides
        # Seed 5 events with deterministic timestamps so ordering is stable.
        base = datetime.now(timezone.utc) - timedelta(days=1)
        for i in range(5):
            _seed_event(
                api_session,
                org_id,
                event_time=base + timedelta(minutes=i),
                object_id=f"obj_{i}",
                dedup_hash=f"h_{i}",
            )

        client = TestClient(app)
        r = client.get("/meta/dashboard/changes?limit=2")
        page1 = r.json()
        assert len(page1["events"]) == 2
        assert page1["has_more"] is True
        assert page1["next_cursor"] is not None

        r2 = client.get(f"/meta/dashboard/changes?limit=2&cursor={page1['next_cursor']}")
        page2 = r2.json()
        assert len(page2["events"]) == 2
        # No overlap with page 1.
        page1_ids = {e["id"] for e in page1["events"]}
        page2_ids = {e["id"] for e in page2["events"]}
        assert page1_ids.isdisjoint(page2_ids)

    def test_significance_filter(self, app_with_overrides, api_session):
        app, org_id = app_with_overrides
        _seed_event(
            api_session,
            org_id,
            event_type="daily_budget_updated",  # high
            object_id="o1",
            dedup_hash="h1",
        )
        _seed_event(
            api_session,
            org_id,
            event_type="creative_thumbnail_regenerated",  # low
            object_id="o2",
            dedup_hash="h2",
        )
        client = TestClient(app)
        r = client.get("/meta/dashboard/changes?significance=high")
        assert r.status_code == 200
        data = r.json()
        # Only the high-significance event should survive the filter.
        assert len(data["events"]) == 1
        assert data["events"][0]["event_type"] == "daily_budget_updated"

    def test_search_matches_object_name(self, app_with_overrides, api_session):
        app, org_id = app_with_overrides
        _seed_event(
            api_session,
            org_id,
            object_name="Wellness Haven — Competitor Search",
            dedup_hash="h1",
        )
        _seed_event(
            api_session,
            org_id,
            object_id="o2",
            object_name="Forward Recovery — Brand",
            dedup_hash="h2",
        )
        client = TestClient(app)
        r = client.get("/meta/dashboard/changes?search=wellness")
        assert r.status_code == 200
        data = r.json()
        assert len(data["events"]) == 1
        assert "Wellness" in data["events"][0]["object_name"]


class TestChangeEventsSummary:
    def test_summary_buckets_by_day(self, app_with_overrides, api_session):
        app, org_id = app_with_overrides
        # 3 events across 2 days
        d1 = datetime.now(timezone.utc) - timedelta(days=2)
        d2 = datetime.now(timezone.utc) - timedelta(days=1)
        _seed_event(api_session, org_id, event_time=d1, object_id="o1", dedup_hash="h1")
        _seed_event(api_session, org_id, event_time=d1, object_id="o2", dedup_hash="h2")
        _seed_event(api_session, org_id, event_time=d2, object_id="o3", dedup_hash="h3")

        client = TestClient(app)
        r = client.get("/meta/dashboard/changes/summary?days=7")
        assert r.status_code == 200
        data = r.json()
        assert data["total"] == 3
        assert len(data["by_day"]) == 2
        # All three are budget_updated → high.
        total_high = sum(b["high_count"] for b in data["by_day"])
        assert total_high == 3


class TestChangeEventsHealth:
    def test_empty_install(self, app_with_overrides):
        app, _ = app_with_overrides
        client = TestClient(app)
        r = client.get("/meta/dashboard/changes/health")
        assert r.status_code == 200
        data = r.json()
        assert data["rows_total"] == 0
        # No accounts → not stale (nothing to be stale about).
        assert data["accounts_connected"] == 0
        assert data["is_stale"] is False

    def test_stale_when_no_recent_sync(self, app_with_overrides, api_session):
        app, org_id = app_with_overrides

        # Need a connected account + an OAuth connection it FKs to.
        oauth = OrganizationOAuthConnection(
            organization_id=org_id,
            service="meta_ads",
            account_id="act_123",
            is_connected=True,
            is_healthy=True,
        )
        api_session.add(oauth)
        api_session.commit()
        api_session.add(
            OrganizationMetaAdsAccount(
                organization_id=org_id,
                oauth_connection_id=oauth.id,
                account_id="123",
                account_name="Test Account",
                is_active=True,
                sync_enabled=True,
            )
        )
        # And a row with synced_at way in the past.
        _seed_event(
            api_session,
            org_id,
            event_time=datetime.now(timezone.utc) - timedelta(days=10),
            dedup_hash="stale_h",
        )
        # Backdate synced_at — _seed_event sets it to now() implicitly; override:
        ev = api_session.query(MetaAdsChangeEvent).first()
        ev.synced_at = datetime.now(timezone.utc) - timedelta(hours=20)
        api_session.commit()

        client = TestClient(app)
        r = client.get("/meta/dashboard/changes/health")
        assert r.status_code == 200
        data = r.json()
        assert data["rows_total"] == 1
        assert data["accounts_connected"] == 1
        # 20h old, threshold is 6h → stale.
        assert data["is_stale"] is True
        assert data["sync_lag_minutes"] is not None
        assert data["sync_lag_minutes"] > 60 * 6


class TestChangeEventDetail:
    def test_404_for_other_org(self, app_with_overrides, api_session):
        """An event owned by a different org must not leak through the FK lookup."""
        app, org_id = app_with_overrides
        # Create a SECOND org with one event.
        other_org_id = "00000000-0000-4000-a000-bbbbbbbb0002"
        api_session.add(
            Organization(id=other_org_id, name="Other", slug="other", status="active")
        )
        api_session.commit()
        ev = _seed_event(
            api_session,
            other_org_id,
            object_id="cross_tenant_leak",
            dedup_hash="leak_h",
        )

        client = TestClient(app)
        r = client.get(f"/meta/dashboard/changes/{ev.id}")
        # Our tenant override is for org_id, so the lookup must miss.
        assert r.status_code == 404

    def test_detail_returns_event_and_empty_slice_for_account_level(
        self, app_with_overrides, api_session
    ):
        app, org_id = app_with_overrides
        ev = _seed_event(
            api_session,
            org_id,
            object_type="ACCOUNT",
            object_id="acct_self",
            event_type="ad_account_settings_updated",
            dedup_hash="acct_h",
        )
        client = TestClient(app)
        r = client.get(f"/meta/dashboard/changes/{ev.id}")
        assert r.status_code == 200
        data = r.json()
        assert data["event"]["id"] == ev.id
        # ACCOUNT-level events get an unavailable slice marker.
        assert data["metric_slice_object_level"] == "unavailable"
        assert data["metric_slice"] == []


# =============================================================================
# Celery freshness task — notification rule + cooldown
# =============================================================================


class TestFreshnessTask:
    def test_task_runs_with_no_orgs(self, api_session, monkeypatch):
        """Smoke test: empty DB → returns summary, doesn't raise."""
        from app.workers import meta_change_events_health_tasks as mod

        # Patch SessionLocal so the task uses our test session.
        monkeypatch.setattr(mod, "SessionLocal", lambda: api_session)
        # Detach so the task's db.close() doesn't blow up the fixture's session.
        # We swap to a no-op close instead.
        original_close = api_session.close
        api_session.close = lambda: None
        try:
            result = mod.check_change_events_freshness()
            assert result["orgs_checked"] == 0
        finally:
            api_session.close = original_close


# =============================================================================
# Object-context endpoint (Tier 1)
# =============================================================================


class TestChangeEventContext:
    """The /context endpoint returns the snapshot of the object an event
    modified. Critical that:
      - it never leaks across tenants (same RLS guarantee as the row fetch)
      - it gracefully degrades when the object isn't in our mirror
      - it produces a parent-lineage breadcrumb for ADGROUP / CAMPAIGN events
    """

    def test_campaign_context_returns_metadata(self, app_with_overrides, api_session):
        app, org_id = app_with_overrides
        # Seed the campaign first so the context endpoint can find it.
        api_session.add(
            MetaAdsCampaign(
                campaign_id="11111",
                account_id="acct1",
                organization_id=org_id,
                name="Competitor Campaign",
                status="ACTIVE",
                effective_status="ACTIVE",
                objective="OUTCOME_LEADS",
                daily_budget=15000,  # $150 stored as cents
            )
        )
        api_session.commit()
        ev = _seed_event(
            api_session,
            org_id,
            object_type="CAMPAIGN_GROUP",
            object_id="11111",
            object_name="Competitor Campaign",
            dedup_hash="ctx_camp_h",
        )

        client = TestClient(app)
        r = client.get(f"/meta/dashboard/changes/{ev.id}/context")
        assert r.status_code == 200
        data = r.json()
        assert data["found"] is True
        assert data["object_type"] == "campaign"
        # Fields are returned as a list of {label, value, kind} — assert by
        # presence rather than position, since the field order can shift as
        # we add new attributes (status, objective, budgets, ad-set count).
        labels = {f["label"] for f in data["fields"]}
        assert "Status" in labels
        assert "Objective" in labels
        assert "Daily budget" in labels
        # Budget value formatted as dollars (cents → dollars heuristic).
        daily = next(f for f in data["fields"] if f["label"] == "Daily budget")
        assert daily["value"] == "$150.00"
        assert daily["kind"] == "money"

    def test_ad_context_returns_lineage(self, app_with_overrides, api_session):
        """ADGROUP events get a campaign + ad-set breadcrumb so the user sees
        the hierarchy this ad lives in."""
        app, org_id = app_with_overrides
        api_session.add(
            MetaAdsCampaign(
                campaign_id="C1",
                account_id="acct1",
                organization_id=org_id,
                name="Parent Campaign",
                status="ACTIVE",
            )
        )
        api_session.add(
            MetaAdsAdSet(
                adset_id="AS1",
                campaign_id="C1",
                account_id="acct1",
                organization_id=org_id,
                name="Parent Ad Set",
                status="ACTIVE",
            )
        )
        api_session.add(
            MetaAdsAd(
                ad_id="AD1",
                adset_id="AS1",
                campaign_id="C1",
                account_id="acct1",
                organization_id=org_id,
                name="Test Ad",
                status="ACTIVE",
                effective_status="ACTIVE",
                media_type="image",
            )
        )
        api_session.commit()
        ev = _seed_event(
            api_session,
            org_id,
            object_type="ADGROUP",
            object_id="AD1",
            object_name="Test Ad",
            dedup_hash="ctx_ad_h",
        )

        client = TestClient(app)
        r = client.get(f"/meta/dashboard/changes/{ev.id}/context")
        assert r.status_code == 200
        data = r.json()
        assert data["found"] is True
        assert data["object_type"] == "ad"
        assert data["parent_campaign_id"] == "C1"
        assert data["parent_campaign_name"] == "Parent Campaign"
        assert data["parent_adset_id"] == "AS1"
        assert data["parent_adset_name"] == "Parent Ad Set"

    def test_missing_object_returns_graceful_fallback(self, app_with_overrides, api_session):
        """When the referenced campaign is gone (deleted from Meta or never
        synced to our mirror) the endpoint returns found=False with a hint —
        does NOT 500."""
        app, org_id = app_with_overrides
        # Seed event but NO matching MetaAdsCampaign row.
        ev = _seed_event(
            api_session,
            org_id,
            object_type="CAMPAIGN_GROUP",
            object_id="orphan_campaign",
            object_name="Ghost Campaign",
            dedup_hash="ctx_orphan_h",
        )

        client = TestClient(app)
        r = client.get(f"/meta/dashboard/changes/{ev.id}/context")
        assert r.status_code == 200
        data = r.json()
        assert data["found"] is False
        assert data["not_found_reason"]  # non-empty hint
        # The card still gets the basic identifying info from the event row itself.
        assert data["object_name"] == "Ghost Campaign"
        assert data["object_id"] == "orphan_campaign"

    def test_context_blocks_other_org(self, app_with_overrides, api_session):
        """Cross-tenant guard — same as the existing event-detail endpoint."""
        app, _org_id = app_with_overrides
        other_org_id = "00000000-0000-4000-a000-bbbbbbbb0002"
        api_session.add(
            Organization(id=other_org_id, name="Other", slug="other", status="active")
        )
        api_session.commit()
        ev = _seed_event(
            api_session,
            other_org_id,
            object_type="CAMPAIGN_GROUP",
            object_id="leakable_campaign",
            dedup_hash="ctx_leak_h",
        )

        client = TestClient(app)
        r = client.get(f"/meta/dashboard/changes/{ev.id}/context")
        assert r.status_code == 404

    def test_context_includes_account_name(self, app_with_overrides, api_session):
        """The context payload echoes account_name so the UI's strip header
        doesn't need a second roundtrip just for that one field."""
        app, org_id = app_with_overrides
        api_session.add(
            OrganizationMetaAdsAccount(
                organization_id=org_id,
                account_id="acct1",
                account_name="My Test Account",
                is_active=True,
                sync_enabled=True,
            )
        )
        api_session.commit()
        ev = _seed_event(
            api_session,
            org_id,
            account_id="acct1",
            object_type="CAMPAIGN_GROUP",
            object_id="some_campaign",
            dedup_hash="ctx_acct_h",
        )

        client = TestClient(app)
        r = client.get(f"/meta/dashboard/changes/{ev.id}/context")
        assert r.status_code == 200
        data = r.json()
        assert data["account_id"] == "acct1"
        assert data["account_name"] == "My Test Account"


# =============================================================================
# Impact attribution (Tier 2 + 3)
# =============================================================================


class TestImpactService:
    """Pure-function tests for the impact service — no network, no HTTP."""

    def test_account_level_event_returns_unavailable(self, api_session, app_with_overrides):
        from app.services.meta_change_impact import compute_event_impact, CONFIDENCE_UNAVAILABLE
        _, org_id = app_with_overrides
        ev = _seed_event(
            api_session,
            org_id,
            object_type="ACCOUNT",
            object_id="acct1",
            dedup_hash="impact_acct_h",
        )
        report = compute_event_impact(api_session, ev)
        # ACCOUNT events have no row-level join → unavailable, applicable=False.
        assert report.applicable is False
        assert report.confidence == CONFIDENCE_UNAVAILABLE

    def test_insufficient_data_when_no_insights(self, api_session, app_with_overrides):
        from app.services.meta_change_impact import compute_event_impact, CONFIDENCE_INSUFFICIENT
        _, org_id = app_with_overrides
        ev = _seed_event(
            api_session,
            org_id,
            object_type="CAMPAIGN_GROUP",
            object_id="camp_no_data",
            dedup_hash="impact_insuff_h",
        )
        report = compute_event_impact(api_session, ev)
        # No insights rows exist for camp_no_data → 0 days both sides → insufficient.
        assert report.applicable is True
        assert report.confidence == CONFIDENCE_INSUFFICIENT


class TestImpactEndpoint:
    def test_impact_endpoint_404_for_other_org(self, app_with_overrides, api_session):
        app, _ = app_with_overrides
        other_org_id = "00000000-0000-4000-a000-bbbbbbbb0002"
        api_session.add(Organization(id=other_org_id, name="Other2", slug="other2", status="active"))
        api_session.commit()
        ev = _seed_event(
            api_session,
            other_org_id,
            object_type="CAMPAIGN_GROUP",
            object_id="cross_event",
            dedup_hash="impact_x_h",
        )
        client = TestClient(app)
        r = client.get(f"/meta/dashboard/changes/{ev.id}/impact")
        assert r.status_code == 404

    def test_impact_for_account_event_is_not_applicable(self, app_with_overrides, api_session):
        app, org_id = app_with_overrides
        ev = _seed_event(
            api_session,
            org_id,
            object_type="ACCOUNT",
            object_id="acct1",
            dedup_hash="impact_acct_resp_h",
        )
        client = TestClient(app)
        r = client.get(f"/meta/dashboard/changes/{ev.id}/impact")
        assert r.status_code == 200
        data = r.json()
        assert data["applicable"] is False


class TestRankedEndpoint:
    def test_ranked_endpoint_routes_before_event_id(self, app_with_overrides):
        """Critical: /ranked must be matched before /{event_id} (FastAPI
        registration-order rule) so 'ranked' doesn't get parsed as an int
        and return 422."""
        app, _ = app_with_overrides
        client = TestClient(app)
        r = client.get("/meta/dashboard/changes/ranked")
        # 200 even with no events — empty list response, not a routing failure.
        assert r.status_code == 200
        data = r.json()
        assert "events" in data
        assert isinstance(data["events"], list)


class TestActorsEndpoint:
    def test_actors_endpoint_returns_scorecards(self, app_with_overrides, api_session):
        app, org_id = app_with_overrides
        # Two events from Alice, one from Marcus.
        for i in range(3):
            _seed_event(
                api_session,
                org_id,
                actor_name="Alice Chen",
                actor_id="user_42",
                object_id=f"camp_{i}",
                event_type="daily_budget_updated",
                dedup_hash=f"actor_alice_{i}",
            )
        _seed_event(
            api_session,
            org_id,
            actor_name="Marcus Hill",
            actor_id="user_19",
            object_id="camp_x",
            event_type="status_updated",
            dedup_hash="actor_marcus",
        )
        client = TestClient(app)
        r = client.get("/meta/dashboard/changes/actors?days=30")
        assert r.status_code == 200
        data = r.json()
        names = {a["actor_name"] for a in data["actors"]}
        assert "Alice Chen" in names
        assert "Marcus Hill" in names
        alice = next(a for a in data["actors"] if a["actor_name"] == "Alice Chen")
        assert alice["total_changes"] == 3


class TestCampaignPulseEndpoint:
    def test_pulse_returns_per_campaign_counts(self, app_with_overrides, api_session):
        app, org_id = app_with_overrides
        # 4 events on one campaign, 1 on another.
        for i in range(4):
            _seed_event(
                api_session,
                org_id,
                object_type="CAMPAIGN_GROUP",
                object_id="camp_a",
                object_name="Campaign A",
                event_type="daily_budget_updated",
                dedup_hash=f"pulse_a_{i}",
            )
        _seed_event(
            api_session,
            org_id,
            object_type="CAMPAIGN_GROUP",
            object_id="camp_b",
            object_name="Campaign B",
            event_type="status_updated",
            dedup_hash="pulse_b_0",
        )
        client = TestClient(app)
        r = client.get("/meta/dashboard/changes/pulse/campaigns?days=30")
        assert r.status_code == 200
        data = r.json()
        camp_ids = {c["campaign_id"] for c in data["campaigns"]}
        assert "camp_a" in camp_ids
        assert "camp_b" in camp_ids
        camp_a = next(c for c in data["campaigns"] if c["campaign_id"] == "camp_a")
        assert camp_a["total_changes"] == 4
        # Daily counts array length should equal the window (30 days).
        assert len(camp_a["daily_counts"]) == 30


class TestSessionsEndpoint:
    def test_clusters_consecutive_events_from_same_actor(self, app_with_overrides, api_session):
        app, org_id = app_with_overrides
        # 5 events from Alice on acct1 within 15 minutes — qualifies as a
        # session (min cluster size = 4).
        base = datetime.now(timezone.utc) - timedelta(hours=2)
        for i in range(5):
            _seed_event(
                api_session,
                org_id,
                actor_name="Alice Chen",
                actor_id="user_42",
                account_id="acct1",
                object_id=f"camp_{i}",
                event_time=base + timedelta(minutes=i * 3),
                dedup_hash=f"sess_a_{i}",
            )
        client = TestClient(app)
        r = client.get("/meta/dashboard/changes/sessions?days=7")
        assert r.status_code == 200
        data = r.json()
        assert len(data["sessions"]) == 1
        s = data["sessions"][0]
        assert s["event_count"] == 5
        assert s["distinct_object_count"] == 5

    def test_skips_clusters_smaller_than_min(self, app_with_overrides, api_session):
        app, org_id = app_with_overrides
        # Only 2 events — below min_cluster_size=4 default.
        base = datetime.now(timezone.utc) - timedelta(hours=2)
        for i in range(2):
            _seed_event(
                api_session,
                org_id,
                actor_name="Bob Solo",
                account_id="acct1",
                object_id=f"o_{i}",
                event_time=base + timedelta(minutes=i * 2),
                dedup_hash=f"sess_short_{i}",
            )
        client = TestClient(app)
        r = client.get("/meta/dashboard/changes/sessions?days=7")
        assert r.status_code == 200
        assert r.json()["sessions"] == []


class TestCreativeDiffEndpoint:
    def test_non_adgroup_event_returns_not_applicable(self, app_with_overrides, api_session):
        app, org_id = app_with_overrides
        ev = _seed_event(
            api_session,
            org_id,
            object_type="CAMPAIGN_GROUP",
            object_id="camp_creative_x",
            dedup_hash="cdiff_notapp",
        )
        client = TestClient(app)
        r = client.get(f"/meta/dashboard/changes/{ev.id}/creative-diff")
        assert r.status_code == 200
        data = r.json()
        assert data["applicable"] is False

    def test_creative_event_returns_diff(self, app_with_overrides, api_session):
        app, org_id = app_with_overrides
        # Need an ad row + creative for the new-creative lookup.
        api_session.add(
            MetaAdsCreative(
                creative_id="creative_new",
                account_id="acct1",
                organization_id=org_id,
                headline="Brand New Headline",
                body="The new copy body.",
                cta_type="LEARN_MORE",
            )
        )
        # Seed parent campaign first — MetaAdsAd has NOT NULL campaign_id.
        api_session.add(
            MetaAdsCampaign(
                campaign_id="C_CD",
                account_id="acct1",
                organization_id=org_id,
                name="Parent",
                status="ACTIVE",
            )
        )
        api_session.add(
            MetaAdsAdSet(
                adset_id="AS_CD",
                campaign_id="C_CD",
                account_id="acct1",
                organization_id=org_id,
                name="Parent AS",
                status="ACTIVE",
            )
        )
        api_session.add(
            MetaAdsAd(
                ad_id="ad_creative_x",
                creative_id="creative_new",
                campaign_id="C_CD",
                adset_id="AS_CD",
                organization_id=org_id,
                account_id="acct1",
                name="Test Ad",
                status="ACTIVE",
            )
        )
        api_session.commit()
        ev = _seed_event(
            api_session,
            org_id,
            object_type="ADGROUP",
            object_id="ad_creative_x",
            event_type="ad_creative_updated",
            extra_data={"old_value": "creative_old_id", "new_value": "creative_new"},
            dedup_hash="cdiff_app",
        )
        client = TestClient(app)
        r = client.get(f"/meta/dashboard/changes/{ev.id}/creative-diff")
        assert r.status_code == 200
        data = r.json()
        assert data["applicable"] is True
        # NEW creative resolved from the local mirror.
        assert data["new"]["headline"] == "Brand New Headline"
        # OLD creative not in our mirror → unavailable with a reason.
        assert data["old"]["available"] is False


class TestAnalystChangeEventFetcher:
    """The mixin is the Tier 7 integration point — Claude sees this output."""

    def test_returns_empty_when_no_events(self, api_session, app_with_overrides):
        _, org_id = app_with_overrides
        from app.llm.fetchers.meta_change_event_fetcher import MetaChangeEventFetcherMixin

        class _T(MetaChangeEventFetcherMixin):
            def __init__(self, db, org):
                self.db = db
                self.organization_id = org

        fetcher = _T(api_session, org_id)
        out = fetcher.fetch_change_events()
        assert out["events"] == []
        assert out["prompt_section"] == ""

    def test_renders_high_impact_into_prompt_section(self, api_session, app_with_overrides):
        _, org_id = app_with_overrides
        # Seed one high-significance event.
        _seed_event(
            api_session,
            org_id,
            actor_name="Alice Chen",
            object_type="CAMPAIGN_GROUP",
            object_id="prompt_camp",
            object_name="Prompt Test Campaign",
            event_type="daily_budget_updated",
            extra_data={"old_value": "10000", "new_value": "15000"},
            dedup_hash="prompt_h",
        )
        from app.llm.fetchers.meta_change_event_fetcher import MetaChangeEventFetcherMixin

        class _T(MetaChangeEventFetcherMixin):
            def __init__(self, db, org):
                self.db = db
                self.organization_id = org

        fetcher = _T(api_session, org_id)
        out = fetcher.fetch_change_events()
        assert out["summary"]["total_events"] == 1
        assert out["summary"]["by_significance"]["high"] == 1
        # Prompt section includes the headline + actor + impact chip layout.
        assert "RECENT META ADS CHANGES" in out["prompt_section"]
        assert "Alice Chen" in out["prompt_section"]
        assert "Prompt Test Campaign" in out["prompt_section"]


# =============================================================================
# Deep tier — multi-window impact + admit funnel + causal baseline + cohorts
# + trajectory
# =============================================================================


class TestMultiWindowImpact:
    def test_returns_window_per_horizon(self, api_session, app_with_overrides):
        from app.services.meta_change_impact import compute_multi_window_impact
        _, org_id = app_with_overrides
        ev = _seed_event(
            api_session,
            org_id,
            object_type="CAMPAIGN_GROUP",
            object_id="multi_camp",
            dedup_hash="multi_h",
        )
        reports = compute_multi_window_impact(api_session, ev, windows=(7, 30, 60))
        assert len(reports) == 3
        assert [r.window_days for r in reports] == [7, 30, 60]
        # Funnel + baseline objects are computed (even if data is sparse).
        # `funnel` may be None when insights/leads tables are empty in the
        # test DB; we don't assert it here. What matters is no crash.

    def test_account_event_returns_empty(self, api_session, app_with_overrides):
        from app.services.meta_change_impact import compute_multi_window_impact
        _, org_id = app_with_overrides
        ev = _seed_event(
            api_session,
            org_id,
            object_type="ACCOUNT",
            object_id="acct1",
            dedup_hash="multi_acct_h",
        )
        reports = compute_multi_window_impact(api_session, ev)
        assert reports == []


class TestFunnelEndpoint:
    def test_funnel_endpoint_404_for_other_org(self, app_with_overrides, api_session):
        app, _ = app_with_overrides
        other_org_id = "00000000-0000-4000-a000-bbbbbbbb0002"
        api_session.add(Organization(id=other_org_id, name="Other-F", slug="otherf", status="active"))
        api_session.commit()
        ev = _seed_event(
            api_session,
            other_org_id,
            object_type="CAMPAIGN_GROUP",
            object_id="cross_funnel",
            dedup_hash="funnel_x_h",
        )
        client = TestClient(app)
        r = client.get(f"/meta/dashboard/changes/{ev.id}/funnel")
        assert r.status_code == 404

    def test_funnel_returns_multi_window(self, app_with_overrides, api_session):
        app, org_id = app_with_overrides
        ev = _seed_event(
            api_session,
            org_id,
            object_type="CAMPAIGN_GROUP",
            object_id="funnel_camp",
            dedup_hash="funnel_mw_h",
        )
        client = TestClient(app)
        r = client.get(f"/meta/dashboard/changes/{ev.id}/funnel")
        assert r.status_code == 200
        data = r.json()
        assert data["applicable"] is True
        # Default window list yields 4 horizons.
        assert len(data["windows"]) == 4
        # Each window has a confidence label.
        for w in data["windows"]:
            assert w["confidence"] in ("high", "medium", "low", "insufficient_data", "unavailable")

    def test_funnel_respects_custom_window_param(self, app_with_overrides, api_session):
        app, org_id = app_with_overrides
        ev = _seed_event(
            api_session,
            org_id,
            object_type="CAMPAIGN_GROUP",
            object_id="funnel_custom",
            dedup_hash="funnel_custom_h",
        )
        client = TestClient(app)
        r = client.get(f"/meta/dashboard/changes/{ev.id}/funnel?windows=14,28")
        assert r.status_code == 200
        data = r.json()
        # Sub-set list returns only the requested horizons.
        days = [w["window_days"] for w in data["windows"]]
        assert days == [14, 28]


class TestCohortsEndpoint:
    def test_empty_window_returns_no_cohorts(self, app_with_overrides):
        app, _ = app_with_overrides
        client = TestClient(app)
        r = client.get("/meta/dashboard/changes/cohorts")
        assert r.status_code == 200
        data = r.json()
        assert data["cohorts"] == []

    def test_min_cohort_size_drops_singletons(self, app_with_overrides, api_session):
        app, org_id = app_with_overrides
        # 2 events of same type — below min_cohort_size=3 default.
        for i in range(2):
            _seed_event(
                api_session,
                org_id,
                event_type="targeting_updated",
                object_id=f"camp_{i}",
                dedup_hash=f"cohort_small_{i}",
            )
        client = TestClient(app)
        r = client.get("/meta/dashboard/changes/cohorts")
        assert r.status_code == 200
        # The singleton cohort gets dropped — even though there are events,
        # they're below the statistical floor.
        assert r.json()["cohorts"] == []


class TestTrajectoryEndpoint:
    def test_trajectory_returns_series_and_changes(self, app_with_overrides, api_session):
        app, org_id = app_with_overrides
        # Seed a few events on account "acct1".
        base = datetime.now(timezone.utc) - timedelta(days=2)
        for i in range(3):
            _seed_event(
                api_session,
                org_id,
                account_id="acct1",
                event_time=base + timedelta(hours=i),
                object_id=f"camp_{i}",
                dedup_hash=f"traj_h_{i}",
            )
        client = TestClient(app)
        r = client.get("/meta/dashboard/changes/accounts/acct1/trajectory?days=30")
        assert r.status_code == 200
        data = r.json()
        # series may be empty in tests (no insights rows) but the shape
        # must include the changes + cumulative state.
        assert "series" in data
        assert "changes" in data
        assert len(data["changes"]) == 3
        assert data["cumulative"]["total_changes"] == 3


# =============================================================================
# Facility-scoping RLS — Epic 12 inheritance check
# =============================================================================
#
# Change-events queries pass through `_facility_meta_scope` in meta_api.py to
# narrow rows to the current facility's accounts. The route applies the scope
# BEFORE the user's `account_id` filter so a facility-scoped user cannot
# escape by passing a different account_id in the URL.
#
# These tests exercise the scope-narrowing without needing to provision the
# full UserFacilityAssignment infrastructure — we monkeypatch
# `_facility_meta_scope` directly with a known (account_ids, overrides) tuple
# and verify that rows on out-of-scope accounts are filtered out.


class TestFacilityScopingRLS:
    """The single most expensive regression we'd catch here is a facility-
    scoped user seeing events from a sibling facility's accounts. The
    underlying mechanism (`_facility_meta_scope` + `_apply_meta_facility_scope`)
    is shared with the rest of meta_api.py, so a regression here would surface
    here first."""

    def test_feed_excludes_out_of_scope_accounts(
        self, app_with_overrides, api_session, monkeypatch
    ):
        app, org_id = app_with_overrides
        # Two accounts under the same org — only acct_in_scope is visible.
        _seed_event(
            api_session, org_id,
            account_id="acct_in_scope",
            object_id="camp_in", dedup_hash="fac_in",
        )
        _seed_event(
            api_session, org_id,
            account_id="acct_out_of_scope",
            object_id="camp_out", dedup_hash="fac_out",
        )

        # Pretend the user's facility owns only acct_in_scope.
        monkeypatch.setattr(
            meta_change_events_api,
            "_facility_meta_scope",
            lambda db, oid, fid: (["acct_in_scope"], []),
        )

        client = TestClient(app)
        r = client.get("/meta/dashboard/changes?days=30")
        assert r.status_code == 200
        data = r.json()
        # Only acct_in_scope's events should come back. acct_out_of_scope's
        # row is invisible — never appears in the feed.
        account_ids = {ev["account_id"] for ev in data["events"]}
        assert account_ids == {"acct_in_scope"}, (
            "Cross-facility leak: out-of-scope account_id should not appear"
        )

    def test_account_id_param_cannot_escape_facility_scope(
        self, app_with_overrides, api_session, monkeypatch
    ):
        """A scoped user passing ?account_id=<out-of-scope> must get zero rows,
        not a leak. This is the exact attack vector Phase A of Epic 12 closed."""
        app, org_id = app_with_overrides
        _seed_event(
            api_session, org_id,
            account_id="acct_out_of_scope",
            object_id="camp_out", dedup_hash="fac_param_out",
        )
        monkeypatch.setattr(
            meta_change_events_api,
            "_facility_meta_scope",
            lambda db, oid, fid: (["acct_in_scope"], []),
        )

        client = TestClient(app)
        r = client.get(
            "/meta/dashboard/changes?days=30&account_id=acct_out_of_scope"
        )
        assert r.status_code == 200
        # AND of (facility_accounts) AND (user-supplied account_id) = empty.
        assert r.json()["events"] == []

    def test_detail_endpoint_404s_out_of_scope_event(
        self, app_with_overrides, api_session, monkeypatch
    ):
        """A scoped user probing a sibling facility's event_id directly must
        get 404 (same shape as cross-tenant) — never 200 with the row."""
        app, org_id = app_with_overrides
        ev = _seed_event(
            api_session, org_id,
            account_id="acct_out_of_scope",
            object_id="camp_x", dedup_hash="fac_detail_out",
        )
        monkeypatch.setattr(
            meta_change_events_api,
            "_facility_meta_scope",
            lambda db, oid, fid: (["acct_in_scope"], []),
        )

        client = TestClient(app)
        r = client.get(f"/meta/dashboard/changes/{ev.id}")
        assert r.status_code == 404

    def test_trajectory_404s_out_of_scope_account(
        self, app_with_overrides, api_session, monkeypatch
    ):
        """Account-trajectory endpoint hard-rejects an out-of-scope account_id
        (the API does this explicitly, not via row-count silence)."""
        app, org_id = app_with_overrides
        _seed_event(
            api_session, org_id,
            account_id="acct_out_of_scope",
            object_id="camp_traj", dedup_hash="fac_traj_out",
        )
        monkeypatch.setattr(
            meta_change_events_api,
            "_facility_meta_scope",
            lambda db, oid, fid: (["acct_in_scope"], []),
        )

        client = TestClient(app)
        r = client.get(
            "/meta/dashboard/changes/accounts/acct_out_of_scope/trajectory?days=30"
        )
        assert r.status_code == 404


# =============================================================================
# Service-layer algorithm tests — exercise the math directly
# =============================================================================
#
# These tests target pure functions in the services package rather than the
# API layer, so they catch regressions in algorithm logic that wouldn't show
# up as an HTTP failure. Specifically:
#
#   - Confidence band classification (sample size + co-event count).
#   - Headline metric picker (CPL → leads → CTR → spend priority).
#   - Difference-in-differences causal baseline subtraction.
#   - Trajectory cumulative state (first-half vs second-half compare).
#   - Significance SQL pushdown (renderer prefix patterns match the same set
#     of event_types in Python and SQL).


class TestImpactConfidence:
    """The `_confidence` band is the single thing that decides whether a
    delta chip shows on the UI. Lock its behavior."""

    def test_high_confidence_zero_co_events(self):
        from app.services.meta_change_impact import _confidence
        assert _confidence(pre_days=5, post_days=5, co_events=0) == "high"

    def test_medium_confidence_with_co_events(self):
        from app.services.meta_change_impact import _confidence
        assert _confidence(pre_days=5, post_days=5, co_events=2) == "medium"

    def test_low_confidence_many_co_events(self):
        from app.services.meta_change_impact import _confidence
        assert _confidence(pre_days=5, post_days=5, co_events=4) == "low"

    def test_insufficient_below_min_sample(self):
        from app.services.meta_change_impact import _confidence
        # <3 days on either side → insufficient regardless of co-events.
        assert _confidence(pre_days=2, post_days=5, co_events=0) == "insufficient_data"
        assert _confidence(pre_days=5, post_days=1, co_events=0) == "insufficient_data"

    def test_insufficient_when_co_events_explode(self):
        from app.services.meta_change_impact import _confidence
        # 6+ co-events → can't isolate even with full sample.
        assert _confidence(pre_days=7, post_days=7, co_events=8) == "insufficient_data"


class TestHeadlinePicker:
    """`_pick_headline` decides which delta the UI chip leads with. Priority:
    CPL (with pre-leads), leads, CTR, spend."""

    def test_cpl_wins_when_pre_had_leads(self):
        from app.services.meta_change_impact import _pick_headline
        metric, _, improvement = _pick_headline(
            spend_pct=10.0, leads_abs=3, cpl_pct=-15.0, ctr_pct=5.0,
            has_pre_leads=True,
        )
        assert metric == "cpl"
        # CPL DOWN is an improvement (lower cost per lead).
        assert improvement is True

    def test_leads_when_no_pre_leads(self):
        from app.services.meta_change_impact import _pick_headline
        metric, value, improvement = _pick_headline(
            spend_pct=10.0, leads_abs=4, cpl_pct=None, ctr_pct=None,
            has_pre_leads=False,
        )
        assert metric == "leads"
        assert value == 4.0
        assert improvement is True  # +4 leads is good

    def test_ctr_when_no_leads_data(self):
        from app.services.meta_change_impact import _pick_headline
        metric, _, improvement = _pick_headline(
            spend_pct=None, leads_abs=0, cpl_pct=None, ctr_pct=12.5,
            has_pre_leads=False,
        )
        assert metric == "ctr"
        assert improvement is True

    def test_spend_is_neutral_not_directional(self):
        from app.services.meta_change_impact import _pick_headline
        metric, _, improvement = _pick_headline(
            spend_pct=25.0, leads_abs=0, cpl_pct=None, ctr_pct=None,
            has_pre_leads=False,
        )
        assert metric == "spend"
        # Spend movement on its own isn't "improvement" — leave neutral.
        assert improvement is None


class TestPctDelta:
    def test_returns_none_on_zero_denominator(self):
        from app.services.meta_change_impact import _pct_delta
        assert _pct_delta(0, 100) is None

    def test_returns_none_on_none_inputs(self):
        from app.services.meta_change_impact import _pct_delta
        assert _pct_delta(None, 100) is None
        assert _pct_delta(100, None) is None

    def test_basic_math(self):
        from app.services.meta_change_impact import _pct_delta
        # 100 → 150 is +50%.
        assert _pct_delta(100, 150) == 50.0

    def test_negative_delta(self):
        from app.services.meta_change_impact import _pct_delta
        # 100 → 50 is -50%.
        assert _pct_delta(100, 50) == -50.0


class TestSignificancePushdown:
    """The SQL pushdown in `_apply_filters` uses the renderer's prefix tuples
    to decide HIGH-significance via ilike. Verify the tuples haven't drifted
    away from classify_significance — they MUST match exactly or the feed
    will silently disagree with the badge on each card."""

    def test_high_patterns_match_classifier(self):
        from app.services.meta_change_event_renderer import (
            significance_high_patterns,
            classify_significance,
            SIGNIFICANCE_HIGH,
        )
        low_prefixes, high_patterns = significance_high_patterns()
        # Spot-check that classify_significance and the prefix tuple agree
        # on representative event_types from each family.
        for et in (
            "daily_budget_updated",
            "ad_set_budget_changed",
            "status_updated",
            "targeting_updated",
            "campaign_created",
        ):
            assert classify_significance(et) == SIGNIFICANCE_HIGH, et
            # And the prefix tuple should be the gatekeeper:
            assert not any(et.lower().startswith(p) for p in low_prefixes), et
            assert any(p in et.lower() for p in high_patterns), et

    def test_low_prefixes_short_circuit_high_match(self):
        """`name_updated` would otherwise match the high-significance scan
        ('ad_name_updated' could contain 'campaign_created' substrings in
        theory) — the LOW prefix check runs FIRST and wins."""
        from app.services.meta_change_event_renderer import (
            classify_significance,
            SIGNIFICANCE_LOW,
        )
        assert classify_significance("name_updated") == SIGNIFICANCE_LOW
        assert classify_significance("creative_thumbnail_regenerated") == SIGNIFICANCE_LOW


class TestImpactAdmitWireThrough:
    """Single-window admit data must surface on ImpactReport so cohorts can
    aggregate without a multi-window pass. Default is admit_data_available=
    False when the CRM join returned nothing (typical for SQLite tests)."""

    def test_default_admit_fields_are_zero_unavailable(self):
        from app.services.meta_change_impact import ImpactReport, CONFIDENCE_UNAVAILABLE
        # Construct an ACCOUNT-level (unavailable) report and check the new
        # admit fields default to zero / not-available.
        r = ImpactReport(
            applicable=False, window_days=7, object_level="account",
            pre=None, post=None,
            spend_delta_pct=None, leads_delta_abs=None,
            cpl_delta_pct=None, ctr_delta_pct=None,
            headline_metric="spend", headline_delta_pct=None,
            headline_is_improvement=None,
            confidence=CONFIDENCE_UNAVAILABLE, co_event_count=0,
            leads_pre_count=0, leads_post_count=0, leads_attributed=[],
        )
        assert r.admits_pre_count == 0
        assert r.admits_post_count == 0
        assert r.admits_delta_abs == 0
        assert r.admit_data_available is False
        assert r.admit_lookback_days == 0


class TestSafePayload:
    """`safe_payload` is the boundary between the external Meta-Ads-Pipeline
    schema and our renderers. Anything that isn't a dict must become an
    empty dict — never raise, never propagate non-dict to a renderer's
    `payload.get(...)` calls."""

    def test_dict_passthrough(self):
        from app.services.meta_change_event_renderer import safe_payload
        d = {"a": 1}
        assert safe_payload(d) is d

    def test_none_becomes_empty(self):
        from app.services.meta_change_event_renderer import safe_payload
        assert safe_payload(None) == {}

    def test_string_becomes_empty(self):
        from app.services.meta_change_event_renderer import safe_payload
        # Legacy capture path that stringified the dict.
        assert safe_payload("not-a-dict") == {}

    def test_list_becomes_empty(self):
        from app.services.meta_change_event_renderer import safe_payload
        # Some `update_audience` rows root-list the change payload.
        assert safe_payload([{"a": 1}]) == {}


class TestTrajectoryCumulative:
    """Trajectory's first-half vs second-half cumulative math — the chart
    overlay reads `net_*_delta_*` to decide whether the account is trending
    up or down over the window."""

    def test_empty_series_has_none_spend_delta(self):
        from app.services.meta_change_trajectory import _compute_cumulative
        state = _compute_cumulative(series=[], changes=[], days=30, high_impact_count=0)
        assert state.total_changes == 0
        assert state.total_high_impact_changes == 0
        # Can't compute % off zero pre-spend — must be None, not 0.
        assert state.net_spend_delta_pct is None
        assert state.net_leads_delta_abs == 0

    def test_upward_trajectory_positive_deltas(self):
        """Spend rises 100→200, leads 5→10. Half/half compare should report
        +100% spend, +5 leads, and 0% CPL (since both halves spend $20/lead)."""
        from app.services.meta_change_trajectory import _compute_cumulative, TrajectoryDay
        series = [
            TrajectoryDay(date="2026-06-01", spend=50.0, impressions=0, clicks=0, leads=2),
            TrajectoryDay(date="2026-06-02", spend=50.0, impressions=0, clicks=0, leads=3),
            TrajectoryDay(date="2026-06-03", spend=100.0, impressions=0, clicks=0, leads=5),
            TrajectoryDay(date="2026-06-04", spend=100.0, impressions=0, clicks=0, leads=5),
        ]
        state = _compute_cumulative(series=series, changes=[], days=4, high_impact_count=0)
        assert state.net_spend_delta_pct == 100.0  # 100 → 200
        assert state.net_leads_delta_abs == 5      # 5 → 10
        # Same CPL ($20 / lead) both halves → 0% CPL delta.
        assert abs((state.net_cpl_delta_pct or 0)) < 0.01

    def test_zero_leads_in_first_half_means_no_cpl_delta(self):
        """When the first half had no leads, CPL pre is undefined → delta None
        rather than producing a misleading "Infinity% improvement"."""
        from app.services.meta_change_trajectory import _compute_cumulative, TrajectoryDay
        series = [
            TrajectoryDay(date="2026-06-01", spend=50.0, impressions=0, clicks=0, leads=0),
            TrajectoryDay(date="2026-06-02", spend=50.0, impressions=0, clicks=0, leads=0),
            TrajectoryDay(date="2026-06-03", spend=50.0, impressions=0, clicks=0, leads=5),
            TrajectoryDay(date="2026-06-04", spend=50.0, impressions=0, clicks=0, leads=5),
        ]
        state = _compute_cumulative(series=series, changes=[], days=4, high_impact_count=0)
        assert state.net_cpl_delta_pct is None  # pre-CPL undefined
        assert state.net_leads_delta_abs == 10  # +10 leads is still real


# =============================================================================
# Freshness worker — cooldown + notification triggering behaviour
# =============================================================================


class TestFreshnessTaskBehavior:
    """Beyond the smoke test, exercise the real notification flow:
       - org with no Meta accounts → no notifications
       - org with stale data → notification for each admin (one per cooldown
         window)
       - org with fresh data → no notifications
       - cooldown suppresses repeat sends within the cooldown window"""

    def _setup_org(self, api_session, *, org_idx: int = 1, with_account: bool = True):
        org_id = f"00000000-0000-4000-a000-aaaaaaaa{org_idx:04d}"
        org = Organization(id=org_id, name=f"Org {org_idx}", slug=f"org-{org_idx}", status="active")
        admin = User(
            email=f"admin{org_idx}@example.com", hashed_password="x",
            is_active=True, is_superuser=False,
        )
        api_session.add(org)
        api_session.add(admin)
        api_session.commit()
        api_session.refresh(admin)
        api_session.add(
            OrganizationMember(
                organization_id=org_id, user_id=admin.id,
                role="owner", status="active",
            )
        )
        if with_account:
            api_session.add(
                OrganizationMetaAdsAccount(
                    organization_id=org_id,
                    account_id=f"act_acct_{org_idx}",
                    account_name=f"Account {org_idx}",
                    is_active=True,
                )
            )
        api_session.commit()
        return org_id, admin.id

    def _run_task(self, api_session, monkeypatch):
        from app.workers import meta_change_events_health_tasks as mod
        monkeypatch.setattr(mod, "SessionLocal", lambda: api_session)
        original_close = api_session.close
        api_session.close = lambda: None
        try:
            return mod.check_change_events_freshness()
        finally:
            api_session.close = original_close

    def test_no_accounts_yields_no_notifications(self, api_session, monkeypatch):
        org_id, admin_id = self._setup_org(api_session, org_idx=11, with_account=False)
        summary = self._run_task(api_session, monkeypatch)
        assert summary["no_accounts"] >= 1
        # Nothing for admins on this org.
        unread = api_session.query(Notification).filter(
            Notification.user_id == admin_id,
            Notification.notification_type == "meta_change_events_stale",
        ).count()
        assert unread == 0

    def test_never_synced_creates_info_notification(self, api_session, monkeypatch):
        org_id, admin_id = self._setup_org(api_session, org_idx=12, with_account=True)
        # No MetaAdsChangeEvent rows → "never_synced" status.
        summary = self._run_task(api_session, monkeypatch)
        assert summary["never_synced"] >= 1
        assert summary["notified_users"] >= 1
        notifs = api_session.query(Notification).filter(
            Notification.user_id == admin_id,
            Notification.notification_type == "meta_change_events_stale",
        ).all()
        assert len(notifs) == 1
        assert notifs[0].severity == "info"

    def test_stale_creates_warning_notification(self, api_session, monkeypatch):
        org_id, admin_id = self._setup_org(api_session, org_idx=13, with_account=True)
        # Seed an event whose `synced_at` is 8h old → stale (>6h) but not critical (<12h).
        old = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=8)
        ev = _seed_event(
            api_session, org_id,
            account_id=f"act_acct_13",
            dedup_hash="fresh_stale_warning",
        )
        ev.synced_at = old
        api_session.commit()

        summary = self._run_task(api_session, monkeypatch)
        assert summary["stale"] >= 1
        notif = api_session.query(Notification).filter(
            Notification.user_id == admin_id,
            Notification.notification_type == "meta_change_events_stale",
        ).first()
        assert notif is not None
        assert notif.severity == "warning"

    def test_stale_beyond_critical_threshold_escalates(self, api_session, monkeypatch):
        org_id, admin_id = self._setup_org(api_session, org_idx=14, with_account=True)
        # 24h stale → above CRITICAL_HOURS=12.
        old = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=24)
        ev = _seed_event(
            api_session, org_id,
            account_id=f"act_acct_14",
            dedup_hash="fresh_stale_critical",
        )
        ev.synced_at = old
        api_session.commit()

        self._run_task(api_session, monkeypatch)
        notif = api_session.query(Notification).filter(
            Notification.user_id == admin_id,
            Notification.notification_type == "meta_change_events_stale",
        ).first()
        assert notif is not None
        assert notif.severity == "critical"

    def test_fresh_data_yields_no_notification(self, api_session, monkeypatch):
        org_id, admin_id = self._setup_org(api_session, org_idx=15, with_account=True)
        # 1h stale → fresh.
        recent = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)
        ev = _seed_event(
            api_session, org_id,
            account_id=f"act_acct_15",
            dedup_hash="fresh_ok",
        )
        ev.synced_at = recent
        api_session.commit()

        summary = self._run_task(api_session, monkeypatch)
        assert summary["ok"] >= 1
        assert summary["notified_users"] == 0
        count = api_session.query(Notification).filter(
            Notification.user_id == admin_id,
            Notification.notification_type == "meta_change_events_stale",
        ).count()
        assert count == 0

    def test_cooldown_suppresses_repeat_notifications(self, api_session, monkeypatch):
        """Second run within COOLDOWN_HOURS should NOT create a new
        Notification. The cooldown is the difference between a noisy bell
        and a useful one."""
        org_id, admin_id = self._setup_org(api_session, org_idx=16, with_account=True)
        old = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=8)
        ev = _seed_event(
            api_session, org_id,
            account_id=f"act_acct_16",
            dedup_hash="fresh_cooldown",
        )
        ev.synced_at = old
        api_session.commit()

        # First run — creates the notification.
        self._run_task(api_session, monkeypatch)
        first_count = api_session.query(Notification).filter(
            Notification.user_id == admin_id,
            Notification.notification_type == "meta_change_events_stale",
        ).count()
        assert first_count == 1

        # Second run, same conditions — cooldown should suppress.
        self._run_task(api_session, monkeypatch)
        second_count = api_session.query(Notification).filter(
            Notification.user_id == admin_id,
            Notification.notification_type == "meta_change_events_stale",
        ).count()
        assert second_count == 1, "cooldown failed: created a duplicate notification"

    def test_only_admins_and_owners_are_notified(self, api_session, monkeypatch):
        """Non-admin members should NOT receive freshness alerts — they aren't
        responsible for the integration; pinging them is noise."""
        org_id, _admin_id = self._setup_org(api_session, org_idx=17, with_account=True)
        # Add a non-admin member.
        rep = User(
            email="rep@example.com", hashed_password="x",
            is_active=True, is_superuser=False,
        )
        api_session.add(rep)
        api_session.commit()
        api_session.refresh(rep)
        api_session.add(
            OrganizationMember(
                organization_id=org_id, user_id=rep.id,
                role="member", status="active",
            )
        )
        old = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=8)
        ev = _seed_event(
            api_session, org_id,
            account_id=f"act_acct_17",
            dedup_hash="fresh_rep_test",
        )
        ev.synced_at = old
        api_session.commit()

        self._run_task(api_session, monkeypatch)
        # Rep user should not be notified.
        rep_count = api_session.query(Notification).filter(
            Notification.user_id == rep.id,
        ).count()
        assert rep_count == 0


# =============================================================================
# Production-accuracy verification
# =============================================================================
#
# These tests pin the numbers users will actually see — money, deltas, counts.
# The bugs we're guarding against are silent: an off-by-100, an off-by-percent,
# or a SQL filter that disagrees with the Python classifier. Each test names
# the user-visible string and asserts the exact backend output that produces it.


class TestMoneyFormatting:
    """`_money()` is what renders the budget chips ('Budget changed: $X → $Y').
    Off-by-100 in either direction here misleads users about their spend."""

    def test_integer_string_is_cents_meta_convention(self):
        from app.services.meta_change_event_renderer import _money
        # Meta API integer string of cents — most common production path.
        assert _money("10000") == "$100.00"  # $100/day daily budget
        assert _money("250000") == "$2,500.00"  # $2,500 lifetime budget

    def test_sub_ten_dollar_budget_is_not_off_by_100(self):
        """The pre-fix bug: a $5/day budget came in as "500" cents and the
        old heuristic ("if n >= 1000 divide by 100") would render it as
        "$500.00" — 100× too high. This is the regression test."""
        from app.services.meta_change_event_renderer import _money
        assert _money("500") == "$5.00"   # $5/day (rare but reachable)
        assert _money("999") == "$9.99"   # $9.99/day
        assert _money("100") == "$1.00"   # $1/day (lower bound of Meta minimum)

    def test_int_input_is_cents(self):
        from app.services.meta_change_event_renderer import _money
        # In-memory int from the writer side.
        assert _money(10000) == "$100.00"
        assert _money(500) == "$5.00"

    def test_decimal_string_is_already_dollars(self):
        """Legacy capture path that pre-converted cents to dollars before
        writing. Identified by the decimal point."""
        from app.services.meta_change_event_renderer import _money
        assert _money("9.99") == "$9.99"
        assert _money("100.00") == "$100.00"
        assert _money("2500.50") == "$2,500.50"

    def test_float_input_is_dollars(self):
        from app.services.meta_change_event_renderer import _money
        assert _money(9.99) == "$9.99"
        assert _money(100.0) == "$100.00"

    def test_none_or_empty_returns_em_dash(self):
        from app.services.meta_change_event_renderer import _money
        assert _money(None) == "—"
        assert _money("") == "—"

    def test_garbage_input_returns_raw_string_not_crash(self):
        from app.services.meta_change_event_renderer import _money
        # Defensive — if Meta ever writes "n/a" or similar, render literally.
        assert _money("n/a") == "n/a"

    def test_budget_renderer_uses_corrected_money(self):
        """End-to-end: a budget_updated event with sub-$10 values must
        render correctly in the headline + diff (not 100× too high)."""
        from app.services.meta_change_event_renderer import render_event
        rendered = render_event(
            "daily_budget_updated",
            {"old_value": "500", "new_value": "1000"},
            None,
        )
        # $5 → $10 — both must use the cents convention.
        assert "$5.00" in rendered["headline"]
        assert "$10.00" in rendered["headline"]
        assert rendered["diff"][0]["before"] == "$5.00"
        assert rendered["diff"][0]["after"] == "$10.00"


class TestSignificanceSQLPushdownParity:
    """The SQL filter for `significance=high` (built from
    `significance_high_patterns()`) must exclude the same event_types that
    Python's `classify_significance()` would label NOT-HIGH. A regression
    here would silently produce a feed where the badge on a card disagrees
    with whether it survives the filter."""

    # Canonical event types from production accounts. Add to this list as
    # we see new Meta event_type strings in the wild.
    CASES_HIGH = (
        "daily_budget_updated",
        "lifetime_budget_updated",
        "ad_set_budget_changed",
        "bid_amount_changed",
        "billing_event_changed",
        "campaign_created",
        "campaign_deleted",
        "ad_set_created",
        "ad_set_deleted",
        "ad_created",
        "ad_deleted",
        "targeting_updated",
        "schedule_changed",
        "objective_changed",
        "optimization_goal_changed",
        "status_updated",
        "delivery_changed",
        "review_completed",
    )
    CASES_LOW = (
        "ad_account_update",
        "creative_thumbnail_regenerated",
        "name_updated",  # rename
        "tracking_pixel_updated",
        "audience_create_thing",
    )
    CASES_MEDIUM = (
        "some_unknown_event",
        "ad_creative_updated",  # not in high tuple (creative isn't high)
    )

    def _sql_classifies_as_high(self, event_type: str) -> bool:
        """Apply the same logic that meta_change_events_api builds into SQL,
        in Python form so we can test it without a DB. Mirrors:
          NOT startswith(any LOW) AND contains(any HIGH)"""
        from app.services.meta_change_event_renderer import significance_high_patterns
        low_prefixes, high_patterns = significance_high_patterns()
        et = event_type.lower()
        if any(et.startswith(p.lower()) for p in low_prefixes):
            return False
        return any(p.lower() in et for p in high_patterns)

    def test_all_known_high_events_pass_sql_filter(self):
        from app.services.meta_change_event_renderer import (
            classify_significance, SIGNIFICANCE_HIGH,
        )
        for et in self.CASES_HIGH:
            assert classify_significance(et) == SIGNIFICANCE_HIGH, et
            assert self._sql_classifies_as_high(et), (
                f"SQL filter would EXCLUDE {et} but Python classifies as HIGH — "
                "feed would silently drop these on `significance=high`"
            )

    def test_all_known_low_events_excluded_by_sql_filter(self):
        from app.services.meta_change_event_renderer import (
            classify_significance, SIGNIFICANCE_LOW,
        )
        for et in self.CASES_LOW:
            assert classify_significance(et) == SIGNIFICANCE_LOW, et
            assert not self._sql_classifies_as_high(et), (
                f"SQL filter would INCLUDE {et} but Python classifies as LOW — "
                "feed would surface noise on `significance=high`"
            )

    def test_medium_events_excluded_by_sql_filter(self):
        from app.services.meta_change_event_renderer import (
            classify_significance, SIGNIFICANCE_MEDIUM,
        )
        for et in self.CASES_MEDIUM:
            assert classify_significance(et) == SIGNIFICANCE_MEDIUM, et
            assert not self._sql_classifies_as_high(et), (
                f"SQL filter would INCLUDE medium event {et}"
            )


class TestImpactNumberAccuracy:
    """End-to-end: seed change events + insights_daily rows whose totals are
    known exactly, then verify `compute_event_impact()` returns the same
    numbers the UI will display. Each test names the EXACT user-visible
    number the assertion is guarding."""

    def _seed_insights(
        self,
        session,
        org_id: str,
        *,
        campaign_id: str,
        date,
        spend: float,
        impressions: int,
        clicks: int,
        leads: int,
        account_id: str = "acct_impact",
    ):
        row = MetaAdsInsightsDaily(
            organization_id=org_id,
            account_id=account_id,
            campaign_id=campaign_id,
            date=date,
            spend=spend,
            impressions=impressions,
            clicks=clicks,
            actions={"lead": {"value": str(leads)}} if leads else None,
        )
        session.add(row)
        return row

    def test_cpl_pre_post_matches_division(self, api_session):
        """Pre window: spend=$100 + leads=10 → CPL=$10. Post window:
        spend=$120 + leads=20 → CPL=$6. Delta = -40%. UI shows '$10 → $6,
        CPL -40%'. Numbers MUST match exactly.

        Event-time anchored to midnight UTC so the pre/post window
        boundaries fall on day edges and the per-day Date rows align
        cleanly to one side or the other.
        """
        from datetime import date as _date
        from app.services.meta_change_impact import compute_event_impact

        org_id = "00000000-0000-4000-a000-aaaaaaaa9991"
        org = Organization(id=org_id, name="Impact", slug="impact", status="active")
        api_session.add(org)
        api_session.commit()

        # Event at midnight of day 4. window_days=6 → ±3 days → pre = days 1-3,
        # post = days 4-6 (event date is the first day OF post).
        event_time = datetime(2026, 6, 4, 0, 0, 0)
        # Pre window (days 1-3): spend $100 total over 3 days, leads=10
        for i, (spend, leads) in enumerate([(30.0, 4), (40.0, 3), (30.0, 3)]):
            self._seed_insights(
                api_session, org_id,
                campaign_id="camp_acc",
                date=_date(2026, 6, 1 + i),
                spend=spend, impressions=1000, clicks=50, leads=leads,
            )
        # Post window (days 4-6): spend $120 total over 3 days, leads=20
        for i, (spend, leads) in enumerate([(40.0, 6), (40.0, 7), (40.0, 7)]):
            self._seed_insights(
                api_session, org_id,
                campaign_id="camp_acc",
                date=_date(2026, 6, 4 + i),
                spend=spend, impressions=1000, clicks=50, leads=leads,
            )
        api_session.commit()

        event = _seed_event(
            api_session, org_id,
            event_type="daily_budget_updated",
            object_id="camp_acc",
            object_type="CAMPAIGN_GROUP",
            account_id="acct_impact",
            event_time=event_time,
            dedup_hash="impact_accuracy_h1",
        )

        report = compute_event_impact(api_session, event, window_days=6)

        # Spend: 100 → 120, +20%
        assert report.pre is not None
        assert report.post is not None
        assert report.pre.spend == 100.0, f"pre spend: {report.pre.spend}"
        assert report.post.spend == 120.0, f"post spend: {report.post.spend}"
        assert abs(report.spend_delta_pct - 20.0) < 0.001

        # Leads: 10 → 20, +10 absolute
        assert report.pre.leads == 10
        assert report.post.leads == 20
        assert report.leads_delta_abs == 10

        # CPL: $10 → $6, -40%
        assert report.pre.cpl == 10.0
        assert report.post.cpl == 6.0
        assert abs(report.cpl_delta_pct - (-40.0)) < 0.001

        # Headline: CPL with pre-leads > 0 wins; -40% is an improvement.
        assert report.headline_metric == "cpl"
        assert abs(report.headline_delta_pct - (-40.0)) < 0.001
        assert report.headline_is_improvement is True

    def test_ctr_is_already_percent_not_double_multiplied(self, api_session):
        """CTR is computed backend-side as `clicks * 100 / impressions` →
        already a percentage. The UI just appends '%'. Verify the backend
        output is the actual percentage value (e.g. 5.0 for 5%, not 0.05)."""
        from datetime import date as _date
        from app.services.meta_change_impact import compute_event_impact

        org_id = "00000000-0000-4000-a000-aaaaaaaa9992"
        api_session.add(Organization(id=org_id, name="Ctr", slug="ctr", status="active"))
        api_session.commit()

        event_time = datetime(2026, 6, 4, 12, 0, 0)
        # Pre (3 days): 33 clicks / 666 imp each = ~5% CTR.
        for i in range(3):
            self._seed_insights(
                api_session, org_id,
                campaign_id="camp_ctr",
                date=_date(2026, 6, 1 + i),
                spend=10.0, impressions=666, clicks=33, leads=1,
            )
        api_session.commit()

        event = _seed_event(
            api_session, org_id,
            event_type="status_updated",
            object_id="camp_ctr",
            object_type="CAMPAIGN_GROUP",
            account_id="acct_impact",
            event_time=event_time,
            dedup_hash="ctr_h1",
        )
        report = compute_event_impact(api_session, event, window_days=6)
        # 33+33+33=99 clicks / 666+666+666=1998 imp → 99*100/1998 = ~4.955%.
        assert report.pre is not None
        assert report.pre.ctr is not None
        # Must be percent-shaped (single digits), not 0.0X-shaped.
        assert 4.0 < report.pre.ctr < 6.0, (
            f"CTR={report.pre.ctr} — expected percent-shaped (~5%), got "
            f"something that may be a fraction (0.05) instead. Frontend "
            f"would double-multiply and show '500%'."
        )

    def test_pct_delta_rounds_consistently(self):
        """Frontend uses `.toFixed(1)` on `cpl_delta_pct`. Backend returns
        floats. Cross-check: -25% backend value → frontend '-25.0%'. Spot-
        verify the values land where the rounding is unambiguous so the UI
        never shows '$-24.9%' on what users expect as '-25.0%'."""
        from app.services.meta_change_impact import _pct_delta
        assert _pct_delta(100, 75) == -25.0  # exact
        assert _pct_delta(100, 150) == 50.0  # exact
        # Repeating-decimal case: 1/3 → 33.3333... ; toFixed(1) → "33.3"
        v = _pct_delta(3, 4)
        assert v is not None
        assert abs(v - 33.333333) < 0.001


class TestSummaryTotalsMatchFeed:
    """Hero strip shows `total_events`; the feed shows `total_in_window`.
    These must agree on the same window/filters or the UI looks self-
    contradictory ('30 changes' on a feed with 28 rows visible)."""

    def test_total_in_window_matches_returned_event_count_no_filters(
        self, app_with_overrides, api_session
    ):
        app, org_id = app_with_overrides
        # Seed exactly 5 events within the default 30-day window.
        for i in range(5):
            _seed_event(
                api_session, org_id,
                object_id=f"sum_{i}",
                dedup_hash=f"sum_h_{i}",
            )

        client = TestClient(app)
        r = client.get("/meta/dashboard/changes?days=30&limit=200")
        assert r.status_code == 200
        data = r.json()
        # total_in_window is the pre-pagination count; with limit=200 the
        # feed returns all 5 events so the two numbers must equal.
        assert data["total_in_window"] == 5
        assert len(data["events"]) == 5

    def test_significance_high_filter_count_is_consistent(
        self, app_with_overrides, api_session
    ):
        """Following the SQL pushdown change: when significance=high is set,
        every event in the returned feed has significance='high', AND the
        feed length matches what's left after the filter. (Pre-fix this
        could return short pages because the post-filter ran in Python.)"""
        app, org_id = app_with_overrides
        # Mix of significance levels.
        _seed_event(api_session, org_id, event_type="daily_budget_updated",
                    object_id="hi1", dedup_hash="sig_hi1")
        _seed_event(api_session, org_id, event_type="status_updated",
                    object_id="hi2", dedup_hash="sig_hi2")
        _seed_event(api_session, org_id, event_type="creative_thumbnail_regenerated",
                    object_id="lo1", dedup_hash="sig_lo1")
        _seed_event(api_session, org_id, event_type="name_updated",
                    object_id="lo2", dedup_hash="sig_lo2")
        _seed_event(api_session, org_id, event_type="some_obscure_event",
                    object_id="me1", dedup_hash="sig_me1")

        client = TestClient(app)
        r = client.get("/meta/dashboard/changes?days=30&significance=high&limit=200")
        assert r.status_code == 200
        data = r.json()
        # Only the 2 HIGH events come back.
        assert len(data["events"]) == 2, (
            f"Expected exactly 2 HIGH events, got {len(data['events'])}. "
            "Possible SQL/Python disagreement on significance classification."
        )
        for ev in data["events"]:
            assert ev["significance"] == "high"
