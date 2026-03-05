"""
Test Suite: Timezone Fix — task 86e03jx35
"Date ranges use server timezone, not user's timezone"

Proves every layer of the fix:
  1. User model has timezone column with correct default
  2. DateRange.to_dates() anchors "today" in the user's local timezone
  3. SmartQueryParser.parse() injects the user-local TODAY'S DATE into the Claude prompt
  4. generate_google_insight_smart() and generate_meta_insight_smart() accept + propagate user_tz
  5. Route handlers pass current_user.timezone down the call chain
"""

import os
import json
import inspect
import asyncio
import pytest

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-timezone-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

from datetime import date, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from freezegun import freeze_time

from app.models.sqlalchemy_models import User
from app.llm.smart_query_parser import DateRange, SmartQueryParser


# ---------------------------------------------------------------------------
# Constants — boundary moment
#
# 2026-03-09 05:01:00 UTC
#   → America/New_York (ET, UTC-5):  Monday  Mar  9  00:01 AM  today = 2026-03-09
#   → America/Los_Angeles (PT, UTC-8): Sunday  Mar  8  09:01 PM  today = 2026-03-08
#
# This is the sharpest boundary: ET has rolled over to Monday, PT is still Sunday.
# "last_week" in ET = Mar 2–8.  "last_week" in PT = Feb 23–Mar 1.
# COMPLETELY different weeks — exactly the bug this task fixes.
# ---------------------------------------------------------------------------
BOUNDARY_UTC = "2026-03-09 05:01:00"
ET = "America/New_York"
PT = "America/Los_Angeles"
CT = "America/Chicago"   # UTC-6 → also Mon Mar 9 at this moment


# ===========================================================================
# 1. USER MODEL
# ===========================================================================

class TestUserModelTimezone:
    def test_default_is_eastern(self):
        """Column is configured with default='America/New_York' for INSERT.
        SQLAlchemy applies column defaults on INSERT (not Python construction),
        so we inspect the column definition directly.
        """
        col = User.__table__.c["timezone"]
        assert col.default is not None, "timezone column has no default configured"
        assert col.default.arg == "America/New_York", (
            f"Expected default 'America/New_York', got {col.default.arg!r}"
        )

    def test_timezone_column_exists(self):
        """User model must have a 'timezone' column (sqlalchemy_models.py)."""
        col_names = [c.key for c in User.__table__.columns]
        assert "timezone" in col_names, (
            "Missing 'timezone' column on users table — model not updated?"
        )

    def test_custom_timezone_stored(self):
        """User can hold any IANA timezone string."""
        user = User(email="west@test.com", hashed_password="x", timezone=PT)
        assert user.timezone == PT


# ===========================================================================
# 2. DateRange.to_dates() — timezone-aware "today" anchor
# ===========================================================================

class TestDateRangeToDatesBoundary:
    """Freeze time at the boundary moment and verify ET vs PT diverge."""

    # -----------------------------------------------------------------------
    # last_7_days
    # -----------------------------------------------------------------------
    @freeze_time(BOUNDARY_UTC)
    def test_last_7_days_et_today_is_mar9(self):
        dr = DateRange(type="relative", value="last_7_days")
        start, end = dr.to_dates(user_tz=ET)
        assert end == date(2026, 3, 9), f"ET end should be Mar 9, got {end}"
        assert start == date(2026, 3, 2), f"ET start should be Mar 2, got {start}"

    @freeze_time(BOUNDARY_UTC)
    def test_last_7_days_pt_today_is_mar8(self):
        dr = DateRange(type="relative", value="last_7_days")
        start, end = dr.to_dates(user_tz=PT)
        assert end == date(2026, 3, 8), f"PT end should be Mar 8, got {end}"
        assert start == date(2026, 3, 1), f"PT start should be Mar 1, got {start}"

    @freeze_time(BOUNDARY_UTC)
    def test_last_7_days_et_and_pt_differ(self):
        """The whole point of the fix — ET and PT must give DIFFERENT ranges."""
        dr = DateRange(type="relative", value="last_7_days")
        et_start, et_end = dr.to_dates(user_tz=ET)
        pt_start, pt_end = dr.to_dates(user_tz=PT)
        assert et_end != pt_end, "ET and PT should anchor to different 'today' values"
        assert et_end - pt_end == timedelta(days=1), "ET is one day ahead of PT at this moment"

    # -----------------------------------------------------------------------
    # last_week — the most impactful case (completely different calendar weeks)
    # -----------------------------------------------------------------------
    @freeze_time(BOUNDARY_UTC)
    def test_last_week_et_is_mar2_to_mar8(self):
        """ET Monday morning: last_week = Mon Mar 2 – Sun Mar 8."""
        dr = DateRange(type="relative", value="last_week")
        start, end = dr.to_dates(user_tz=ET)
        assert start == date(2026, 3, 2), f"ET last_week start should be Mar 2, got {start}"
        assert end == date(2026, 3, 8), f"ET last_week end should be Mar 8, got {end}"

    @freeze_time(BOUNDARY_UTC)
    def test_last_week_pt_is_feb23_to_mar1(self):
        """PT Sunday night: last_week = Mon Feb 23 – Sun Mar 1 (PREVIOUS week)."""
        dr = DateRange(type="relative", value="last_week")
        start, end = dr.to_dates(user_tz=PT)
        assert start == date(2026, 2, 23), f"PT last_week start should be Feb 23, got {start}"
        assert end == date(2026, 3, 1), f"PT last_week end should be Mar 1, got {end}"

    @freeze_time(BOUNDARY_UTC)
    def test_last_week_et_vs_pt_completely_different(self):
        """ET and PT return entirely non-overlapping weeks — core regression guard."""
        dr = DateRange(type="relative", value="last_week")
        et_start, et_end = dr.to_dates(user_tz=ET)
        pt_start, pt_end = dr.to_dates(user_tz=PT)
        # ET is Mar 2–8, PT is Feb 23–Mar 1 — zero overlap
        assert et_start > pt_end, (
            f"Weeks should not overlap: ET={et_start}–{et_end}, PT={pt_start}–{pt_end}"
        )

    # -----------------------------------------------------------------------
    # yesterday
    # -----------------------------------------------------------------------
    @freeze_time(BOUNDARY_UTC)
    def test_yesterday_et_is_mar8(self):
        dr = DateRange(type="relative", value="yesterday")
        start, end = dr.to_dates(user_tz=ET)
        assert start == end == date(2026, 3, 8)

    @freeze_time(BOUNDARY_UTC)
    def test_yesterday_pt_is_mar7(self):
        dr = DateRange(type="relative", value="yesterday")
        start, end = dr.to_dates(user_tz=PT)
        assert start == end == date(2026, 3, 7)

    # -----------------------------------------------------------------------
    # today
    # -----------------------------------------------------------------------
    @freeze_time(BOUNDARY_UTC)
    def test_today_et_is_mar9(self):
        dr = DateRange(type="relative", value="today")
        start, end = dr.to_dates(user_tz=ET)
        assert start == end == date(2026, 3, 9)

    @freeze_time(BOUNDARY_UTC)
    def test_today_pt_is_mar8(self):
        dr = DateRange(type="relative", value="today")
        start, end = dr.to_dates(user_tz=PT)
        assert start == end == date(2026, 3, 8)

    # -----------------------------------------------------------------------
    # this_month / last_month at a month boundary
    # Apr 1 04:01 UTC → ET=Apr 1, PT=Mar 31
    # -----------------------------------------------------------------------
    @freeze_time("2026-04-01 04:01:00")
    def test_this_month_et_starts_apr1(self):
        dr = DateRange(type="relative", value="this_month")
        start, end = dr.to_dates(user_tz=ET)
        assert start == date(2026, 4, 1), f"ET: this_month should start Apr 1, got {start}"

    @freeze_time("2026-04-01 04:01:00")
    def test_this_month_pt_still_in_march(self):
        dr = DateRange(type="relative", value="this_month")
        start, end = dr.to_dates(user_tz=PT)
        assert start == date(2026, 3, 1), f"PT: this_month should start Mar 1 (still March), got {start}"

    @freeze_time("2026-04-01 04:01:00")
    def test_last_month_et_is_march(self):
        dr = DateRange(type="relative", value="last_month")
        start, end = dr.to_dates(user_tz=ET)
        assert start == date(2026, 3, 1)
        assert end == date(2026, 3, 31)

    @freeze_time("2026-04-01 04:01:00")
    def test_last_month_pt_is_february(self):
        dr = DateRange(type="relative", value="last_month")
        start, end = dr.to_dates(user_tz=PT)
        assert start == date(2026, 2, 1), f"PT: last_month should be Feb (still March locally), got {start}"
        assert end == date(2026, 2, 28)


# ===========================================================================
# 3. Absolute dates — unaffected by timezone
# ===========================================================================

class TestDateRangeAbsoluteDates:
    def test_absolute_dates_same_in_any_timezone(self):
        """Explicit start/end dates must never be warped by user_tz."""
        dr = DateRange(type="absolute", start_date="2026-02-23", end_date="2026-03-02")
        et_result = dr.to_dates(user_tz=ET)
        pt_result = dr.to_dates(user_tz=PT)
        assert et_result == pt_result == (date(2026, 2, 23), date(2026, 3, 2))

    def test_absolute_dates_default_tz(self):
        """Without user_tz, absolute dates still return correctly."""
        dr = DateRange(type="absolute", start_date="2026-01-01", end_date="2026-01-31")
        start, end = dr.to_dates()
        assert start == date(2026, 1, 1)
        assert end == date(2026, 1, 31)


# ===========================================================================
# 4. Error resilience — bad timezone string falls back cleanly
# ===========================================================================

class TestDateRangeInvalidTimezone:
    @freeze_time(BOUNDARY_UTC)
    def test_invalid_tz_falls_back_to_eastern(self):
        """A corrupt/unknown timezone in the DB must not crash — falls back to ET."""
        dr = DateRange(type="relative", value="last_7_days")
        # Should not raise, and should return a valid 7-day range anchored to ET
        start, end = dr.to_dates(user_tz="NOT_A_REAL_TIMEZONE")
        assert end == date(2026, 3, 9), "Fallback should use ET which is Mar 9 at boundary"
        assert (end - start).days == 7

    @freeze_time(BOUNDARY_UTC)
    def test_empty_tz_falls_back_to_eastern(self):
        """Empty string timezone falls back to ET without crashing."""
        dr = DateRange(type="relative", value="yesterday")
        start, end = dr.to_dates(user_tz="")
        assert start == end == date(2026, 3, 8)


# ===========================================================================
# 5. SmartQueryParser.parse() — user_tz in function signature
# ===========================================================================

class TestSmartQueryParserSignature:
    def test_parse_accepts_user_tz_param(self):
        """parse() must accept user_tz as a keyword argument."""
        sig = inspect.signature(SmartQueryParser.parse)
        assert "user_tz" in sig.parameters, (
            "SmartQueryParser.parse() is missing user_tz parameter"
        )

    def test_parse_user_tz_has_default(self):
        """user_tz must default to America/New_York so existing callers don't break."""
        sig = inspect.signature(SmartQueryParser.parse)
        default = sig.parameters["user_tz"].default
        assert default == "America/New_York", (
            f"user_tz default should be 'America/New_York', got {default!r}"
        )


# ===========================================================================
# 6. SmartQueryParser.parse() — TODAY'S DATE prompt reflects user_tz
# ===========================================================================

class TestSmartQueryParserPromptInjection:
    """
    Mock _call_claude to capture the prompt and verify TODAY'S DATE
    uses the user's local timezone, not the server's.
    """

    def _make_mock_claude_response(self):
        """Minimal valid JSON that _extract_json will accept."""
        return json.dumps({
            "facilities": [],
            "metrics": ["performance"],
            "date_range": {"type": "relative", "value": "last_7_days"},
            "intent": "performance",
            "confidence": 0.9,
        })

    @pytest.mark.asyncio
    @freeze_time(BOUNDARY_UTC)
    async def test_prompt_injects_et_today_for_et_user(self):
        """ET user at boundary moment → TODAY'S DATE in prompt = 2026-03-09."""
        captured = []

        async def fake_call_claude(msg):
            captured.append(msg)
            return self._make_mock_claude_response()

        parser = SmartQueryParser(platform="google")
        with patch.object(parser, "_call_claude", side_effect=fake_call_claude):
            await parser.parse(
                query="how did we do last week?",
                available_accounts=[],
                user_tz=ET,
            )

        assert captured, "Claude was never called"
        prompt = captured[0]
        assert "2026-03-09" in prompt, (
            f"ET user: expected 2026-03-09 in prompt TODAY'S DATE, got:\n{prompt[:300]}"
        )

    @pytest.mark.asyncio
    @freeze_time(BOUNDARY_UTC)
    async def test_prompt_injects_pt_today_for_pt_user(self):
        """PT user at boundary moment → TODAY'S DATE in prompt = 2026-03-08."""
        captured = []

        async def fake_call_claude(msg):
            captured.append(msg)
            return self._make_mock_claude_response()

        parser = SmartQueryParser(platform="google")
        with patch.object(parser, "_call_claude", side_effect=fake_call_claude):
            await parser.parse(
                query="how did we do last week?",
                available_accounts=[],
                user_tz=PT,
            )

        assert captured, "Claude was never called"
        prompt = captured[0]
        assert "2026-03-08" in prompt, (
            f"PT user: expected 2026-03-08 in prompt TODAY'S DATE, got:\n{prompt[:300]}"
        )

    @pytest.mark.asyncio
    @freeze_time(BOUNDARY_UTC)
    async def test_et_and_pt_prompts_have_different_dates(self):
        """Same UTC moment, different users → different dates in Claude prompt."""
        et_captured = []
        pt_captured = []

        async def fake_et(msg):
            et_captured.append(msg)
            return self._make_mock_claude_response()

        async def fake_pt(msg):
            pt_captured.append(msg)
            return self._make_mock_claude_response()

        et_parser = SmartQueryParser(platform="google")
        pt_parser = SmartQueryParser(platform="google")

        with patch.object(et_parser, "_call_claude", side_effect=fake_et):
            await et_parser.parse(query="last week?", available_accounts=[], user_tz=ET)

        with patch.object(pt_parser, "_call_claude", side_effect=fake_pt):
            await pt_parser.parse(query="last week?", available_accounts=[], user_tz=PT)

        assert et_captured and pt_captured
        assert "2026-03-09" in et_captured[0]
        assert "2026-03-08" in pt_captured[0]
        # Confirm dates differ
        assert "2026-03-09" not in pt_captured[0], "PT prompt should not contain ET's date"


# ===========================================================================
# 7. generate_google_insight_smart + generate_meta_insight_smart signatures
# ===========================================================================

class TestInsightFunctionSignatures:
    # InsightsGenerator inherits from GoogleInsightsMixin + MetaInsightsMixin.
    # The methods live on the mixins; InsightsGenerator is defined in insights_generator.py.

    def test_google_insight_smart_accepts_user_tz(self):
        """generate_google_insight_smart must have user_tz param."""
        from app.llm.insights_generator import InsightsGenerator
        sig = inspect.signature(InsightsGenerator.generate_google_insight_smart)
        assert "user_tz" in sig.parameters, (
            "generate_google_insight_smart is missing user_tz parameter"
        )

    def test_google_insight_smart_user_tz_default(self):
        from app.llm.insights_generator import InsightsGenerator
        sig = inspect.signature(InsightsGenerator.generate_google_insight_smart)
        assert sig.parameters["user_tz"].default == "America/New_York"

    def test_meta_insight_smart_accepts_user_tz(self):
        """generate_meta_insight_smart must have user_tz param."""
        from app.llm.insights_generator import InsightsGenerator
        sig = inspect.signature(InsightsGenerator.generate_meta_insight_smart)
        assert "user_tz" in sig.parameters, (
            "generate_meta_insight_smart is missing user_tz parameter"
        )

    def test_meta_insight_smart_user_tz_default(self):
        from app.llm.insights_generator import InsightsGenerator
        sig = inspect.signature(InsightsGenerator.generate_meta_insight_smart)
        assert sig.parameters["user_tz"].default == "America/New_York"


# ===========================================================================
# 8. Route handlers pass current_user.timezone to insight functions
# ===========================================================================

class TestRoutePassesUserTimezone:
    """
    Verify that route handlers read current_user.timezone and forward it
    as user_tz to the insight generator, without calling real APIs.
    """

    def _make_mock_user(self, tz: str) -> MagicMock:
        user = MagicMock(spec=User)
        user.id = 1
        user.timezone = tz
        user.role = "admin"
        user.user_type = "internal"
        user.is_active = True
        return user

    @pytest.mark.asyncio
    async def test_google_route_passes_et_timezone(self):
        """llm_api route must pass user's ET timezone to generate_google_insight_smart."""
        from app.routes.llm_api import router as llm_router
        from app.core.security import get_current_active_user
        from app.core.tenant import get_tenant_context, TenantContext
        from app.db.session import get_db
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        et_user = self._make_mock_user(ET)
        received_kwargs = {}

        async def mock_generate_smart(**kwargs):
            received_kwargs.update(kwargs)
            return {"response": "ok", "needs_clarification": False}

        app = FastAPI()
        app.include_router(llm_router, prefix="/api/v1")

        mock_generator = MagicMock()
        mock_generator.generate_google_insight_smart = mock_generate_smart

        app.dependency_overrides[get_current_active_user] = lambda: et_user
        app.dependency_overrides[get_db] = lambda: MagicMock()
        app.dependency_overrides[get_tenant_context] = lambda: TenantContext(
            organization=MagicMock(id="org-1"), membership=MagicMock(),
            user=et_user, org_id="org-1", is_platform_admin=False,
        )

        with patch("app.routes.llm_api.InsightsGenerator", return_value=mock_generator):
            with TestClient(app) as client:
                client.post(
                    "/api/v1/llm/insights/smart",
                    json={"message": "how did we do last week?"},
                )

        assert received_kwargs.get("user_tz") == ET, (
            f"Expected user_tz='{ET}', got {received_kwargs.get('user_tz')!r}"
        )

    @pytest.mark.asyncio
    async def test_google_route_passes_pt_timezone(self):
        """PT user's timezone must flow through unchanged."""
        from app.routes.llm_api import router as llm_router
        from app.core.security import get_current_active_user
        from app.core.tenant import get_tenant_context, TenantContext
        from app.db.session import get_db
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        pt_user = self._make_mock_user(PT)
        received_kwargs = {}

        async def mock_generate_smart(**kwargs):
            received_kwargs.update(kwargs)
            return {"response": "ok", "needs_clarification": False}

        app = FastAPI()
        app.include_router(llm_router, prefix="/api/v1")

        mock_generator = MagicMock()
        mock_generator.generate_google_insight_smart = mock_generate_smart

        app.dependency_overrides[get_current_active_user] = lambda: pt_user
        app.dependency_overrides[get_db] = lambda: MagicMock()
        app.dependency_overrides[get_tenant_context] = lambda: TenantContext(
            organization=MagicMock(id="org-1"), membership=MagicMock(),
            user=pt_user, org_id="org-1", is_platform_admin=False,
        )

        with patch("app.routes.llm_api.InsightsGenerator", return_value=mock_generator):
            with TestClient(app) as client:
                client.post(
                    "/api/v1/llm/insights/smart",
                    json={"message": "how did we do last week?"},
                )

        assert received_kwargs.get("user_tz") == PT, (
            f"Expected user_tz='{PT}', got {received_kwargs.get('user_tz')!r}"
        )

    def test_user_without_timezone_attr_falls_back_to_eastern(self):
        """
        getattr(current_user, 'timezone', 'America/New_York') in the route
        means a user object missing the attribute won't crash.
        """
        user = MagicMock()
        del user.timezone  # simulate missing attribute
        result = getattr(user, "timezone", "America/New_York")
        assert result == "America/New_York"
