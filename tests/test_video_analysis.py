"""
Test Suite: Video Analysis in Creative Analyzer (ai_analytics_api.py)
Task: 86e00zheq — Complete Video Analysis in Creative Analyzer

Covers:
  1. analyze_single_video — cache hit, 404 thumbnail, fresh analysis, force_refresh
  2. analyze_account_images — all-done response, queuing images+videos
  3. get_visual_insights — video_insights key, empty data, seeded data with averages
  4. Router config — prefix, expected endpoints registered
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-video-analysis-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import json
from unittest.mock import patch, MagicMock, AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.security import get_current_user
from app.db.session import get_db
from app.core.tenant import TenantContext, get_tenant_context
from app.routes.ai_analytics_api import router

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
ORG_ID = "org-video-test-000000000001"
ACCOUNT_ID = "act_video_test_123"
VIDEO_ID = "vid_test_abc123"
IMAGE_HASH = "img_hash_abc123"

FAKE_VIDEO_ANALYSIS_RESULT = {
    "success": True,
    "analysis": {
        "mood": "professional",
        "has_faces": True,
        "face_count": 1,
        "has_text_overlay": True,
        "thumbnail_style": "documentary",
        "video_thumbnail_effectiveness": {
            "hook_score": 0.75,
            "visual_clarity": "high",
        },
    },
}

FAKE_VIDEO_FEATURES = {
    "dominant_colors": '["#ffffff","#000000"]',
    "color_temperature": "warm",
    "contrast_level": "high",
    "brightness": "medium",
    "has_people": True,
    "people_count": 1,
    "has_faces": True,
    "face_count": 1,
    "emotions": '["confident"]',
    "demographics": "{}",
    "has_text_overlay": True,
    "text_amount": "moderate",
    "text_readability": "high",
    "text_content": "Call Now",
    "main_subject": "person",
    "objects_detected": '["phone"]',
    "scene_type": "indoor",
    "thumbnail_style": "documentary",
    "thumbnail_quality": "high",
    "mood": "professional",
    "visual_complexity": "low",
    "layout_type": "centered",
    "focal_point": "center",
    "whitespace_amount": "moderate",
    "has_logo": False,
    "logo_position": None,
    "brand_colors_present": False,
    "hook_rate": 0.35,
    "midpoint_rate": 0.22,
    "completion_rate": 0.15,
    "thruplay_rate": 0.18,
    "avg_watch_seconds": 12.5,
    "raw_analysis": '{"test": true}',
    "analysis_model": "claude-sonnet-4-5",
    "analysis_confidence": 0.9,
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _make_user():
    user = MagicMock()
    user.id = 1
    user.email = "admin@test.com"
    return user


def _make_tenant(org_id=ORG_ID):
    ctx = MagicMock(spec=TenantContext)
    ctx.org_id = org_id
    return ctx


def _make_mock_db():
    db = MagicMock()
    db.commit.return_value = None
    db.rollback.return_value = None
    db.close.return_value = None
    return db


def _build_app(mock_db):
    """Build a minimal FastAPI app with mocked dependencies."""
    app = FastAPI()
    app.include_router(router)

    mock_user = _make_user()
    mock_tenant = _make_tenant()

    app.dependency_overrides[get_current_user] = lambda: mock_user
    app.dependency_overrides[get_tenant_context] = lambda: mock_tenant
    app.dependency_overrides[get_db] = lambda: mock_db

    return app


# Mock Redis so rate limiting always passes (graceful degradation path)
@pytest.fixture(autouse=True)
def bypass_rate_limit():
    with patch("app.services.rate_limit_service.get_redis_client", return_value=None):
        yield


# ---------------------------------------------------------------------------
# 1. analyze_single_video
# ---------------------------------------------------------------------------
class TestAnalyzeSingleVideo:
    """GET /ai/analyze-video/{account_id}/{video_id}"""

    def test_cache_hit_returns_cached_status(self):
        """When ml_video_features already has a row, return status=cached."""
        mock_db = _make_mock_db()

        cached_row = MagicMock()
        cached_row.hook_rate = 0.40
        cached_row.midpoint_rate = 0.25
        cached_row.completion_rate = 0.18
        cached_row.thruplay_rate = 0.20
        cached_row.avg_watch_seconds = 15.0
        cached_row.total_impressions = 5000
        cached_row.avg_cpl = 55.0
        cached_row.avg_ctr = 3.5
        cached_row.total_leads = 10
        cached_row.total_spend = 550.0
        cached_row.ads_using_video = 2
        cached_row.analyzed_at = MagicMock()
        cached_row.analyzed_at.isoformat.return_value = "2026-03-13T00:00:00"
        cached_row.raw_analysis = '{"video_thumbnail_effectiveness": {"hook_score": 0.8}}'

        cache_result = MagicMock()
        cache_result.fetchone.return_value = cached_row
        mock_db.execute.return_value = cache_result

        app = _build_app(mock_db)
        with TestClient(app) as client:
            resp = client.get(f"/ai/analyze-video/{ACCOUNT_ID}/{VIDEO_ID}")

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "cached"
        assert data["video_id"] == VIDEO_ID
        assert data["video_engagement"]["hook_rate"] == 0.40
        assert data["video_engagement"]["thruplay_rate"] == 0.20
        assert "thumbnail_effectiveness" in data
        assert "performance" in data

    def test_thumbnail_not_found_returns_404(self):
        """When S3 thumbnail doesn't exist, return 404."""
        mock_db = _make_mock_db()

        # Cache miss
        cache_result = MagicMock()
        cache_result.fetchone.return_value = None
        mock_db.execute.return_value = cache_result

        app = _build_app(mock_db)
        with patch("app.routes.ai_analytics_api.get_thumbnail_url_cached", return_value=None):
            with TestClient(app) as client:
                resp = client.get(f"/ai/analyze-video/{ACCOUNT_ID}/{VIDEO_ID}")

        assert resp.status_code == 404
        assert "thumbnail" in resp.json()["detail"].lower()

    def test_fresh_analysis_success(self):
        """When no cache, runs Claude Vision and persists to ml_video_features."""
        mock_db = _make_mock_db()

        # 1st execute: cache check → miss
        cache_result = MagicMock()
        cache_result.fetchone.return_value = None

        # 2nd execute: engagement metrics query
        eng_row = MagicMock()
        eng_row.impressions = 10000
        eng_row.spend = 500.0
        eng_row.clicks = 350
        eng_row.actions = '[{"action_type": "lead", "value": "5"}]'
        eng_row.video_p25_watched = "3500"
        eng_row.video_p50_watched = "2200"
        eng_row.video_p100_watched = "1500"
        eng_row.video_thruplay = "1800"
        eng_row.video_avg_time_watched = "12.5"
        eng_result = MagicMock()
        eng_result.fetchall.return_value = [eng_row]

        # 3rd execute: ads count
        ads_result = MagicMock()
        ads_result.fetchone.return_value = MagicMock(ads_using_video=3)

        # 4th execute: upsert
        upsert_result = MagicMock()

        mock_db.execute.side_effect = [
            cache_result,
            eng_result,
            ads_result,
            upsert_result,
        ]

        app = _build_app(mock_db)

        with patch("app.routes.ai_analytics_api.get_thumbnail_url_cached", return_value="https://fake.s3.url/thumb.jpg"):
            with patch("app.routes.ai_analytics_api.extract_leads_from_actions", return_value=5):
                with patch("app.routes.ai_analytics_api.extract_video_metric_value", return_value=1000.0):
                    with patch("app.routes.ai_analytics_api.analyze_video_creative", new_callable=AsyncMock, return_value=FAKE_VIDEO_ANALYSIS_RESULT):
                        with patch("app.routes.ai_analytics_api.flatten_video_analysis_to_features", return_value=dict(FAKE_VIDEO_FEATURES)):
                            with TestClient(app) as client:
                                resp = client.get(f"/ai/analyze-video/{ACCOUNT_ID}/{VIDEO_ID}")

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "analyzed"
        assert data["video_id"] == VIDEO_ID
        assert "video_engagement" in data
        assert "thumbnail_effectiveness" in data
        assert "performance" in data
        assert "features" in data
        # Verify upsert was called
        assert mock_db.commit.called

    def test_force_refresh_bypasses_cache(self):
        """force_refresh=True skips cache lookup entirely."""
        mock_db = _make_mock_db()

        # Only engagement + ads count + upsert calls (no cache check)
        eng_result = MagicMock()
        eng_result.fetchall.return_value = []
        ads_result = MagicMock()
        ads_result.fetchone.return_value = MagicMock(ads_using_video=0)
        upsert_result = MagicMock()
        mock_db.execute.side_effect = [eng_result, ads_result, upsert_result]

        app = _build_app(mock_db)

        with patch("app.routes.ai_analytics_api.get_thumbnail_url_cached", return_value="https://fake.s3.url/thumb.jpg"):
            with patch("app.routes.ai_analytics_api.extract_leads_from_actions", return_value=0):
                with patch("app.routes.ai_analytics_api.extract_video_metric_value", return_value=0.0):
                    with patch("app.routes.ai_analytics_api.analyze_video_creative", new_callable=AsyncMock, return_value=FAKE_VIDEO_ANALYSIS_RESULT):
                        with patch("app.routes.ai_analytics_api.flatten_video_analysis_to_features", return_value=dict(FAKE_VIDEO_FEATURES)):
                            with TestClient(app) as client:
                                resp = client.get(
                                    f"/ai/analyze-video/{ACCOUNT_ID}/{VIDEO_ID}",
                                    params={"force_refresh": "true"},
                                )

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "analyzed"
        # Cache check was NOT called (only 3 execute calls for fresh analysis)
        assert mock_db.execute.call_count == 3

    def test_zero_impressions_rates_are_zero(self):
        """With no engagement data, hook/completion rates default to 0.0."""
        mock_db = _make_mock_db()

        cache_result = MagicMock()
        cache_result.fetchone.return_value = None
        eng_result = MagicMock()
        eng_result.fetchall.return_value = []  # No rows → zero impressions
        ads_result = MagicMock()
        ads_result.fetchone.return_value = MagicMock(ads_using_video=0)
        upsert_result = MagicMock()

        mock_db.execute.side_effect = [cache_result, eng_result, ads_result, upsert_result]

        app = _build_app(mock_db)

        with patch("app.routes.ai_analytics_api.get_thumbnail_url_cached", return_value="https://fake.url/thumb.jpg"):
            with patch("app.routes.ai_analytics_api.extract_leads_from_actions", return_value=0):
                with patch("app.routes.ai_analytics_api.extract_video_metric_value", return_value=0.0):
                    with patch("app.routes.ai_analytics_api.analyze_video_creative", new_callable=AsyncMock, return_value=FAKE_VIDEO_ANALYSIS_RESULT):
                        with patch("app.routes.ai_analytics_api.flatten_video_analysis_to_features", return_value=dict(FAKE_VIDEO_FEATURES)):
                            with TestClient(app) as client:
                                resp = client.get(f"/ai/analyze-video/{ACCOUNT_ID}/{VIDEO_ID}")

        assert resp.status_code == 200
        data = resp.json()
        eng = data["video_engagement"]
        assert eng["hook_rate"] == 0.0
        assert eng["completion_rate"] == 0.0
        assert eng["thruplay_rate"] == 0.0
        perf = data["performance"]
        assert perf["avg_cpl"] is None   # no leads → None
        assert perf["avg_ctr"] is None   # no impressions → None


# ---------------------------------------------------------------------------
# 2. analyze_account_images (batch endpoint)
# ---------------------------------------------------------------------------
class TestAnalyzeAccountImages:
    """POST /ai/analyze-account/{account_id}"""

    def test_all_analyzed_returns_complete(self):
        """When no pending images or videos, return status=complete."""
        mock_db = _make_mock_db()

        # Both queries return empty
        img_result = MagicMock()
        img_result.fetchall.return_value = []
        vid_result = MagicMock()
        vid_result.fetchall.return_value = []
        mock_db.execute.side_effect = [img_result, vid_result]

        app = _build_app(mock_db)
        with TestClient(app) as client:
            resp = client.post(f"/ai/analyze-account/{ACCOUNT_ID}")

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "complete"
        assert "already analyzed" in data["message"].lower()

    def test_queues_pending_videos(self):
        """When pending videos exist, return status=queued with correct counts."""
        mock_db = _make_mock_db()

        img_result = MagicMock()
        img_result.fetchall.return_value = []

        vid_row = MagicMock()
        vid_row.video_id = VIDEO_ID
        vid_result = MagicMock()
        vid_result.fetchall.return_value = [vid_row]
        mock_db.execute.side_effect = [img_result, vid_result]

        app = _build_app(mock_db)

        # Mock the entire background task to avoid calling real SessionLocal / Claude
        with patch("app.routes.ai_analytics_api.SessionLocal") as mock_sl:
            bg_db = MagicMock()
            bg_db.execute.return_value = MagicMock(fetchall=MagicMock(return_value=[]), fetchone=MagicMock(return_value=MagicMock(cnt=0)))
            mock_sl.return_value = bg_db
            with patch("app.routes.ai_analytics_api.activate_rls"):
                with patch("app.routes.ai_analytics_api.get_thumbnail_url_cached", return_value=None):
                    with TestClient(app) as client:
                        resp = client.post(f"/ai/analyze-account/{ACCOUNT_ID}")

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "queued"
        assert data["videos_to_analyze"] == 1
        assert data["images_to_analyze"] == 0

    def test_queues_pending_images_and_videos(self):
        """When both images and videos are pending, both counts appear in response."""
        mock_db = _make_mock_db()

        img_row = MagicMock()
        img_row.image_hash = IMAGE_HASH
        img_result = MagicMock()
        img_result.fetchall.return_value = [img_row]

        vid_row = MagicMock()
        vid_row.video_id = VIDEO_ID
        vid_result = MagicMock()
        vid_result.fetchall.return_value = [vid_row]
        mock_db.execute.side_effect = [img_result, vid_result]

        app = _build_app(mock_db)

        with patch("app.routes.ai_analytics_api.SessionLocal") as mock_sl:
            bg_db = MagicMock()
            bg_db.execute.return_value = MagicMock(fetchall=MagicMock(return_value=[]), fetchone=MagicMock(return_value=MagicMock(cnt=0, ads_using_image=0)))
            mock_sl.return_value = bg_db
            with patch("app.routes.ai_analytics_api.activate_rls"):
                with patch("app.routes.ai_analytics_api.get_image_url", return_value=None):
                    with patch("app.routes.ai_analytics_api.get_thumbnail_url_cached", return_value=None):
                        with TestClient(app) as client:
                            resp = client.post(f"/ai/analyze-account/{ACCOUNT_ID}")

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "queued"
        assert data["images_to_analyze"] == 1
        assert data["videos_to_analyze"] == 1
        assert str(ACCOUNT_ID) in data["account_id"]

    def test_limit_param_respected(self):
        """limit query param is wired into the pending queries."""
        mock_db = _make_mock_db()
        img_result = MagicMock()
        img_result.fetchall.return_value = []
        vid_result = MagicMock()
        vid_result.fetchall.return_value = []
        mock_db.execute.side_effect = [img_result, vid_result]

        app = _build_app(mock_db)
        with TestClient(app) as client:
            resp = client.post(f"/ai/analyze-account/{ACCOUNT_ID}?limit=5")

        # Verify the query params included limit=5 by inspecting the call args
        calls = mock_db.execute.call_args_list
        assert len(calls) == 2
        # Both SQL calls should have limit=5 in their params
        for call in calls:
            params = call[0][1] if len(call[0]) > 1 else call[1].get("params", {})
            assert params.get("limit") == 5


# ---------------------------------------------------------------------------
# 3. get_visual_insights — video_insights section
# ---------------------------------------------------------------------------
class TestGetVisualInsights:
    """GET /ai/insights/{account_id}"""

    def test_video_insights_key_always_present(self):
        """Response always includes video_insights key, even with no data."""
        mock_db = _make_mock_db()

        # 3 queries: image features, patterns, video features — all empty
        for_result = MagicMock()
        for_result.fetchall.return_value = []
        mock_db.execute.return_value = for_result

        app = _build_app(mock_db)
        with TestClient(app) as client:
            resp = client.get(f"/ai/insights/{ACCOUNT_ID}")

        assert resp.status_code == 200
        data = resp.json()
        assert "video_insights" in data
        vi = data["video_insights"]
        assert "mood_engagement" in vi
        assert "face_engagement" in vi
        assert "text_overlay_engagement" in vi

    def test_empty_video_data_yields_empty_dicts(self):
        """With no ml_video_features rows, all video_insights dicts are empty."""
        mock_db = _make_mock_db()
        empty = MagicMock()
        empty.fetchall.return_value = []
        mock_db.execute.return_value = empty

        app = _build_app(mock_db)
        with TestClient(app) as client:
            resp = client.get(f"/ai/insights/{ACCOUNT_ID}")

        vi = resp.json()["video_insights"]
        assert vi["mood_engagement"] == {}
        assert vi["face_engagement"]["with_faces"]["avg_thruplay_rate"] is None
        assert vi["face_engagement"]["with_faces"]["count"] == 0
        assert vi["text_overlay_engagement"] == {}

    def test_video_insights_aggregates_mood_engagement(self):
        """Video rows with mood=professional are averaged into mood_engagement."""
        mock_db = _make_mock_db()

        # Image features: empty
        img_result = MagicMock()
        img_result.fetchall.return_value = []

        # Patterns: empty
        patterns_result = MagicMock()
        patterns_result.fetchall.return_value = []

        # Video features: 1 row with mood=professional
        vid_row = MagicMock()
        vid_row.mood = "professional"
        vid_row.has_faces = True
        vid_row.has_text_overlay = True
        vid_row.thumbnail_style = "documentary"
        vid_row.avg_thruplay_rate = 0.20
        vid_row.avg_hook_rate = 0.35
        vid_row.avg_completion_rate = 0.15
        vid_result = MagicMock()
        vid_result.fetchall.return_value = [vid_row]

        mock_db.execute.side_effect = [img_result, patterns_result, vid_result]

        app = _build_app(mock_db)
        with TestClient(app) as client:
            resp = client.get(f"/ai/insights/{ACCOUNT_ID}")

        assert resp.status_code == 200
        vi = resp.json()["video_insights"]

        # Mood aggregation
        assert "professional" in vi["mood_engagement"]
        mood = vi["mood_engagement"]["professional"]
        assert mood["avg_thruplay_rate"] == pytest.approx(0.20)
        assert mood["avg_hook_rate"] == pytest.approx(0.35)
        assert mood["count"] == 1

        # Face aggregation — row has has_faces=True
        assert vi["face_engagement"]["with_faces"]["count"] == 1
        assert vi["face_engagement"]["with_faces"]["avg_thruplay_rate"] == pytest.approx(0.20)
        assert vi["face_engagement"]["without_faces"]["count"] == 0

        # Text overlay — row has has_text_overlay=True
        assert "with_text" in vi["text_overlay_engagement"]
        assert vi["text_overlay_engagement"]["with_text"]["count"] == 1

    def test_insights_also_includes_image_section(self):
        """Existing image insights section is still present alongside video_insights."""
        mock_db = _make_mock_db()
        empty = MagicMock()
        empty.fetchall.return_value = []
        mock_db.execute.return_value = empty

        app = _build_app(mock_db)
        with TestClient(app) as client:
            resp = client.get(f"/ai/insights/{ACCOUNT_ID}")

        data = resp.json()
        assert "insights" in data          # image insights
        assert "video_insights" in data    # new video section
        assert "patterns" in data
        assert data["account_id"] == ACCOUNT_ID

    def test_images_analyzed_count_reflects_rows(self):
        """images_analyzed and videos_analyzed counts match DB row counts."""
        mock_db = _make_mock_db()

        # 2 image feature rows (HAVING COUNT(*) >= 2 — simulated as 2 rows returned)
        img_row1 = MagicMock()
        img_row1.mood = "happy"
        img_row1.has_faces = True
        img_row1.text_amount = "minimal"
        img_row1.image_style = "photo"
        img_row1.avg_cpl = 50.0

        img_row2 = MagicMock()
        img_row2.mood = "serious"
        img_row2.has_faces = False
        img_row2.text_amount = "heavy"
        img_row2.image_style = "graphic"
        img_row2.avg_cpl = 80.0

        img_result = MagicMock()
        img_result.fetchall.return_value = [img_row1, img_row2]

        # 0 patterns
        patterns_result = MagicMock()
        patterns_result.fetchall.return_value = []

        # 1 video row
        vid_row = MagicMock()
        vid_row.mood = "professional"
        vid_row.has_faces = False
        vid_row.has_text_overlay = None
        vid_row.thumbnail_style = "clean"
        vid_row.avg_thruplay_rate = 0.18
        vid_row.avg_hook_rate = 0.30
        vid_row.avg_completion_rate = 0.12
        vid_result = MagicMock()
        vid_result.fetchall.return_value = [vid_row]

        mock_db.execute.side_effect = [img_result, patterns_result, vid_result]

        app = _build_app(mock_db)
        with TestClient(app) as client:
            resp = client.get(f"/ai/insights/{ACCOUNT_ID}")

        data = resp.json()
        assert data["images_analyzed"] == 2
        assert data["videos_analyzed"] == 1


# ---------------------------------------------------------------------------
# 4. Router configuration
# ---------------------------------------------------------------------------
class TestRouterConfig:

    def test_router_prefix(self):
        assert router.prefix == "/ai"

    def test_tags_include_ai_analytics(self):
        assert "AI Analytics" in router.tags

    def test_analyze_video_endpoint_registered(self):
        paths = [r.path for r in router.routes if hasattr(r, "path")]
        assert any("analyze-video" in p for p in paths), "analyze-video route missing"

    def test_analyze_account_endpoint_registered(self):
        paths = [r.path for r in router.routes if hasattr(r, "path")]
        assert any("analyze-account" in p for p in paths), "analyze-account route missing"

    def test_insights_endpoint_registered(self):
        paths = [r.path for r in router.routes if hasattr(r, "path")]
        assert any("insights" in p for p in paths), "insights route missing"

    def test_analyze_image_endpoint_registered(self):
        paths = [r.path for r in router.routes if hasattr(r, "path")]
        assert any("analyze-image" in p for p in paths), "analyze-image route missing"

    def test_discover_patterns_endpoint_registered(self):
        paths = [r.path for r in router.routes if hasattr(r, "path")]
        assert any("discover-patterns" in p for p in paths), "discover-patterns route missing"
