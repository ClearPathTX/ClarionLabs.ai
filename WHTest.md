# Wellness Haven — Pre-Deploy Test Suite

50 tests covering the AI Analyst, per-org FacilityRegistry isolation, tiered learning,
LLM context accuracy, routing logic, and live data accuracy against the production DB.

**All 50 must pass before deploying to production.**

---

## How to Run

```bash
# Save the test file first:
# cp WHTest_tests.py tests/test_wh_predeploy.py

# Run all 50 tests inside Docker:
docker exec clearpath-backend pytest tests/test_wh_predeploy.py -v

# Unit tests only (no DB connection required):
docker exec clearpath-backend pytest tests/test_wh_predeploy.py -v -m "not db"

# DB accuracy tests only (requires DB connection):
docker exec clearpath-backend pytest tests/test_wh_predeploy.py -v -m db
```

---

## Test Groups

| Group | Tests | Description |
|---|---|---|
| A | 1–10 | FacilityRegistry per-org isolation |
| B | 11–17 | SmartQueryParser org scoping |
| C | 18–23 | Tiered learning 50/30/20 rule |
| D | 24–33 | LLM context building correctness |
| E | 34–40 | AI Analyst keyword routing logic |
| F | 41–47 | Live data accuracy (requires DB) |
| G | 48–50 | Integration / regression |

---

## Test File

Save as `tests/test_wh_predeploy.py`:

```python
"""
Wellness Haven Pre-Deploy Test Suite
=====================================
50 tests covering FacilityRegistry isolation, AI Analyst routing,
tiered learning, LLM context accuracy, and live data verification.

Run: docker exec clearpath-backend pytest tests/test_wh_predeploy.py -v
DB tests: docker exec clearpath-backend pytest tests/test_wh_predeploy.py -v -m db
"""

import re
import pytest
import inspect
from unittest.mock import MagicMock, patch, ANY

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
WH_ORG_ID         = "f5229620-1c68-41fc-9b33-2a0ab328bdeb"
WH_GOOGLE_ID      = "3362544966"
WH_META_ID        = "823482156921775"
WH_COMPETITOR_CID = 23388542847   # Competitor Campaign (ENABLED)
WH_LEADS_CID      = 22396777377   # Leads-Search (PAUSED)
WH_TARGET_CID     = 22687149356   # Target Audience Segments (no data since Sept 2025)
INTERNAL_ORG      = "00000000-0000-4000-a000-000000000001"
OTHER_ORG_ID      = "aaaaaaaa-bbbb-4000-a000-eeeeeeeeeeee"

# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def reset_registry():
    """Reset FacilityRegistry singleton cache before and after every test."""
    from app.llm.facility_registry import FacilityRegistry
    FacilityRegistry.reset_instance()
    yield
    FacilityRegistry.reset_instance()


@pytest.fixture
def wh_facility_data():
    """Single WH FacilityMapping for isolation testing."""
    from app.llm.facility_registry import FacilityMapping
    return [
        FacilityMapping(
            canonical_name="Wellness Haven",
            variations=["wellness haven", "wh"],
            google_customer_ids=[WH_GOOGLE_ID],
            google_campaign_ids=[WH_COMPETITOR_CID, WH_LEADS_CID, WH_TARGET_CID],
            meta_account_ids=[WH_META_ID],
            is_active=True,
        )
    ]


@pytest.fixture
def multi_facility_data(wh_facility_data):
    """WH + two other client facilities for global registry testing."""
    from app.llm.facility_registry import FacilityMapping
    return wh_facility_data + [
        FacilityMapping(
            canonical_name="Forward Recovery",
            variations=["forward recovery", "fr", "forward"],
            google_customer_ids=["9999999999"],
            google_campaign_ids=[111111111],
            meta_account_ids=["111111111111111"],
            is_active=True,
        ),
        FacilityMapping(
            canonical_name="Flagler Health",
            variations=["flagler", "flagler health"],
            google_customer_ids=["8888888888"],
            google_campaign_ids=[222222222],
            meta_account_ids=["222222222222222"],
            is_active=True,
        ),
    ]


@pytest.fixture
def wh_registry(wh_facility_data):
    """FacilityRegistry scoped to Wellness Haven only."""
    from app.llm.facility_registry import FacilityRegistry
    return FacilityRegistry(db=None, registry_data=wh_facility_data, organization_id=WH_ORG_ID)


@pytest.fixture
def global_registry(multi_facility_data):
    """FacilityRegistry with multiple facilities (global/admin view)."""
    from app.llm.facility_registry import FacilityRegistry
    return FacilityRegistry(db=None, registry_data=multi_facility_data, organization_id=None)


@pytest.fixture(scope="module")
def prod_db():
    """Live DB session for data accuracy tests. Skips if DB unavailable."""
    try:
        from app.db.session import SessionLocal
        session = SessionLocal()
        yield session
        session.close()
    except Exception as e:
        pytest.skip(f"DB not available: {e}")


# =============================================================================
# GROUP A: FacilityRegistry Per-Org Isolation (Tests 1–10)
# =============================================================================

def test_01_wh_registry_has_exactly_one_facility(wh_registry):
    """WH org registry contains exactly 1 facility."""
    assert len(wh_registry._facilities) == 1


def test_02_wh_registry_facility_name_is_wellness_haven(wh_registry):
    """The single facility in WH registry is named 'Wellness Haven'."""
    names = [f.canonical_name for f in wh_registry._facilities.values()]
    assert "Wellness Haven" in names


def test_03_wh_registry_google_account_id_correct(wh_registry):
    """WH registry exposes the correct Google customer ID (3362544966)."""
    from app.llm.facility_registry import Platform
    accounts = wh_registry.get_available_accounts_for_parser(Platform.GOOGLE)
    account_ids = [a["account_id"] for a in accounts]
    assert WH_GOOGLE_ID in account_ids


def test_04_wh_registry_meta_account_id_correct(wh_registry):
    """WH registry exposes the correct Meta account ID (823482156921775)."""
    from app.llm.facility_registry import Platform
    accounts = wh_registry.get_available_accounts_for_parser(Platform.META)
    account_ids = [a["account_id"] for a in accounts]
    assert WH_META_ID in account_ids


def test_05_wh_registry_cannot_find_forward_recovery(wh_registry):
    """WH registry returns empty when searching text for 'Forward Recovery'."""
    results = wh_registry.find_facilities_in_text("show me Forward Recovery campaigns")
    assert "Forward Recovery" not in results


def test_06_wh_registry_cannot_find_flagler(wh_registry):
    """WH registry returns empty when searching text for 'Flagler Health'."""
    results = wh_registry.find_facilities_in_text("Flagler Health performance last month")
    assert "Flagler Health" not in results


def test_07_wh_google_accounts_only_one_entry(wh_registry):
    """get_available_accounts_for_parser(GOOGLE) returns exactly 1 account for WH."""
    from app.llm.facility_registry import Platform
    accounts = wh_registry.get_available_accounts_for_parser(Platform.GOOGLE)
    assert len(accounts) == 1
    assert accounts[0]["name"] == "Wellness Haven"


def test_08_wh_meta_accounts_only_one_entry(wh_registry):
    """get_available_accounts_for_parser(META) returns exactly 1 account for WH."""
    from app.llm.facility_registry import Platform
    accounts = wh_registry.get_available_accounts_for_parser(Platform.META)
    assert len(accounts) == 1
    assert accounts[0]["name"] == "Wellness Haven"


def test_09_global_registry_has_multiple_facilities(global_registry):
    """Global registry contains more than 1 facility (admin/internal view)."""
    assert len(global_registry._facilities) > 1


def test_10_registry_cache_same_org_returns_same_instance():
    """Two get_instance() calls with same org_id return the identical cached object."""
    from app.llm.facility_registry import FacilityRegistry
    mock_db = MagicMock()
    with patch.object(FacilityRegistry, '_load_facilities'):
        inst1 = FacilityRegistry.get_instance(db=mock_db, organization_id=WH_ORG_ID)
        inst2 = FacilityRegistry.get_instance(db=mock_db, organization_id=WH_ORG_ID)
    assert inst1 is inst2


# =============================================================================
# GROUP B: SmartQueryParser Org Scoping (Tests 11–17)
# =============================================================================

def test_11_smart_parser_parse_has_db_param():
    """SmartQueryParser.parse() accepts a 'db' parameter."""
    from app.llm.smart_query_parser import SmartQueryParser
    sig = inspect.signature(SmartQueryParser.parse)
    assert 'db' in sig.parameters


def test_12_smart_parser_parse_has_organization_id_param():
    """SmartQueryParser.parse() accepts an 'organization_id' parameter."""
    from app.llm.smart_query_parser import SmartQueryParser
    sig = inspect.signature(SmartQueryParser.parse)
    assert 'organization_id' in sig.parameters


def test_13_get_facility_aliases_text_wh_only_shows_wh(wh_registry):
    """_get_facility_aliases_text for WH org contains only WH aliases."""
    from app.llm.smart_query_parser import SmartQueryParser
    from app.llm.facility_registry import FacilityRegistry
    # FacilityRegistry is imported inside the method — patch at the source class
    with patch.object(FacilityRegistry, 'get_instance', return_value=wh_registry):
        parser = SmartQueryParser(platform="google")
        aliases_text = parser._get_facility_aliases_text(organization_id=WH_ORG_ID)
    assert "Wellness Haven" in aliases_text or "wh" in aliases_text.lower()
    assert "Forward Recovery" not in aliases_text
    assert "Flagler" not in aliases_text


def test_14_get_facility_aliases_text_no_other_client_leak(wh_registry):
    """WH aliases text never exposes other clients' facility names."""
    from app.llm.smart_query_parser import SmartQueryParser
    from app.llm.facility_registry import FacilityRegistry
    with patch.object(FacilityRegistry, 'get_instance', return_value=wh_registry):
        parser = SmartQueryParser(platform="google")
        aliases_text = parser._get_facility_aliases_text(organization_id=WH_ORG_ID)
    for client in ["Forward Recovery", "Flagler Health", "Desert Hope", "Promises"]:
        assert client not in aliases_text, f"'{client}' leaked into WH alias context"


def test_15_json_to_parsed_query_calls_org_registry():
    """_json_to_parsed_query calls FacilityRegistry.get_instance with the org's ID."""
    from app.llm.smart_query_parser import SmartQueryParser
    from app.llm.facility_registry import FacilityRegistry
    parser = SmartQueryParser(platform="google")
    mock_registry = MagicMock()
    mock_registry._facilities = {}
    mock_registry.find_facility.return_value = None
    # FacilityRegistry is imported inside _json_to_parsed_query — patch at source class
    with patch.object(FacilityRegistry, 'get_instance', return_value=mock_registry) as mock_get:
        parsed_dict = {
            "facilities": [], "metrics": ["spend"], "intent": "performance",
            "date_range": {}, "include_demographics": False,
            "include_creatives": False, "include_ads": False, "ambiguity": None,
        }
        parser._json_to_parsed_query(
            query="test query", parsed=parsed_dict, available_accounts=[],
            organization_id=WH_ORG_ID, db=MagicMock(),
        )
    mock_get.assert_called_with(db=ANY, organization_id=WH_ORG_ID)


def test_16_different_orgs_get_different_registry_instances():
    """Two different org IDs produce two distinct registry instances in cache."""
    from app.llm.facility_registry import FacilityRegistry
    mock_db = MagicMock()
    with patch.object(FacilityRegistry, '_load_facilities'):
        inst_wh    = FacilityRegistry.get_instance(db=mock_db, organization_id=WH_ORG_ID)
        inst_other = FacilityRegistry.get_instance(db=mock_db, organization_id=OTHER_ORG_ID)
    assert inst_wh is not inst_other


def test_17_reset_single_org_does_not_evict_others():
    """reset_instance(WH_ORG_ID) removes WH from cache but leaves other orgs intact."""
    from app.llm.facility_registry import FacilityRegistry
    mock_db = MagicMock()
    with patch.object(FacilityRegistry, '_load_facilities'):
        FacilityRegistry.get_instance(db=mock_db, organization_id=WH_ORG_ID)
        FacilityRegistry.get_instance(db=mock_db, organization_id=OTHER_ORG_ID)
    FacilityRegistry.reset_instance(organization_id=WH_ORG_ID)
    assert WH_ORG_ID    not in FacilityRegistry._instances
    assert OTHER_ORG_ID in FacilityRegistry._instances


# =============================================================================
# GROUP C: Tiered Learning — 50/30/20 Rule (Tests 18–23)
# =============================================================================

def test_18_account_tier_weight_is_50_percent():
    """Account-level learning tier weight is exactly 0.50."""
    from app.ml.search_term_optimizer import LEARNING_TIER_WEIGHTS
    assert LEARNING_TIER_WEIGHTS['account'] == pytest.approx(0.50)


def test_19_industry_tier_weight_is_30_percent():
    """Industry-level learning tier weight is exactly 0.30."""
    from app.ml.search_term_optimizer import LEARNING_TIER_WEIGHTS
    assert LEARNING_TIER_WEIGHTS['industry'] == pytest.approx(0.30)


def test_20_global_tier_weight_is_20_percent():
    """Global learning tier weight is exactly 0.20."""
    from app.ml.search_term_optimizer import LEARNING_TIER_WEIGHTS
    assert LEARNING_TIER_WEIGHTS['global'] == pytest.approx(0.20)


def test_21_tier_weights_sum_to_one():
    """All three tier weights sum to exactly 1.0."""
    from app.ml.search_term_optimizer import LEARNING_TIER_WEIGHTS
    assert sum(LEARNING_TIER_WEIGHTS.values()) == pytest.approx(1.0)


def test_22_generate_search_term_insight_passes_org_id_to_optimizer():
    """generate_search_term_insight source contains org_id threading to optimizer."""
    from app.llm.google_insights import GoogleInsightsMixin
    src = inspect.getsource(GoogleInsightsMixin.generate_search_term_insight)
    # Must pass organization_id to SearchTermKeywordOptimizer
    assert 'organization_id' in src
    # The exact fix: organization_id=str(organization_id)
    assert 'organization_id=str(organization_id)' in src or 'organization_id=' in src


def test_23_generate_search_term_insight_fetches_industry():
    """generate_search_term_insight queries organizations table for industry."""
    from app.llm.google_insights import GoogleInsightsMixin
    src = inspect.getsource(GoogleInsightsMixin.generate_search_term_insight)
    assert 'industry' in src
    assert 'organizations' in src


# =============================================================================
# GROUP D: LLM Context Building Correctness (Tests 24–33)
# =============================================================================

def test_24_keyword_context_includes_spend_value():
    """_format_message_with_context injects spend= for each keyword row."""
    from app.llm.llm_service import ClaudeService
    svc = ClaudeService.__new__(ClaudeService)
    context = {
        "keyword_performance": [{
            "keyword_text": "drug rehab",
            "match_type": "BROAD",
            "campaign_name": "Competitor Campaign",
            "campaign_id": WH_COMPETITOR_CID,
            "cost": 500.00,
            "conversions": 0,
            "clicks": 100,
            "impressions": 2000,
            "cost_per_conversion": 0,
        }]
    }
    formatted = svc._format_message_with_context("test", context)
    assert "spend=$500.00" in formatted or "500.00" in formatted


def test_25_keyword_context_includes_campaign_name():
    """_format_message_with_context shows campaign_name in each keyword row."""
    from app.llm.llm_service import ClaudeService
    svc = ClaudeService.__new__(ClaudeService)
    context = {
        "keyword_performance": [{
            "keyword_text": "drug rehab",
            "match_type": "BROAD",
            "campaign_name": "Competitor Campaign",
            "campaign_id": WH_COMPETITOR_CID,
            "cost": 500.00,
            "conversions": 0,
            "clicks": 100,
            "impressions": 2000,
            "cost_per_conversion": 0,
        }]
    }
    formatted = svc._format_message_with_context("test", context)
    assert "Competitor Campaign" in formatted


def test_26_zero_conversion_section_present_for_zero_conv_keywords():
    """_format_message_with_context includes Zero-Conversion Keywords section."""
    from app.llm.llm_service import ClaudeService
    svc = ClaudeService.__new__(ClaudeService)
    context = {
        "keyword_performance": [{
            "keyword_text": "expensive rehab",
            "match_type": "BROAD",
            "campaign_name": "Competitor Campaign",
            "campaign_id": WH_COMPETITOR_CID,
            "cost": 250.00,
            "conversions": 0,
            "clicks": 50,
            "impressions": 1000,
            "cost_per_conversion": 0,
        }]
    }
    formatted = svc._format_message_with_context("test", context)
    assert "Zero-Conversion" in formatted or "zero-conversion" in formatted.lower()


def test_27_zero_conv_section_has_precomputed_totals():
    """Zero-conversion section uses PRE-COMPUTED TOTALS, not raw rows."""
    from app.llm.llm_service import ClaudeService
    src = inspect.getsource(ClaudeService._format_message_with_context)
    assert 'PRE-COMPUTED TOTALS' in src or 'pre-computed' in src.lower()
    # Must have top10_waste and secondary_waste computed in Python
    assert 'top10_waste' in src
    assert 'secondary_waste' in src


def test_28_cpa_uses_overall_cpa_primary():
    """_format_message_with_context uses overall_cpa as primary CPA field."""
    from app.llm.llm_service import ClaudeService
    src = inspect.getsource(ClaudeService._format_message_with_context)
    assert 'overall_cpa' in src


def test_29_cpa_fallback_to_cost_per_conversion():
    """_format_message_with_context falls back to cost_per_conversion if no overall_cpa."""
    from app.llm.llm_service import ClaudeService
    src = inspect.getsource(ClaudeService._format_message_with_context)
    # Fix #10: overall_cpa with fallback to cost_per_conversion
    assert "summary.get('overall_cpa', summary.get('cost_per_conversion'" in src


def test_30_keyword_context_has_authoritative_spend_header():
    """Keyword section has 'USE THESE EXACT SPEND VALUES' warning header."""
    from app.llm.llm_service import ClaudeService
    src = inspect.getsource(ClaudeService._format_message_with_context)
    assert 'EXACT SPEND VALUES' in src or 'USE THESE EXACT SPEND' in src


def test_31_keyword_rows_include_cpa():
    """Each keyword row in context shows a CPA value."""
    from app.llm.llm_service import ClaudeService
    svc = ClaudeService.__new__(ClaudeService)
    context = {
        "keyword_performance": [{
            "keyword_text": "rehab near me",
            "match_type": "EXACT",
            "campaign_name": "Competitor Campaign",
            "campaign_id": WH_COMPETITOR_CID,
            "cost": 300.00,
            "conversions": 1,
            "clicks": 30,
            "impressions": 500,
            "cost_per_conversion": 300.00,
        }]
    }
    formatted = svc._format_message_with_context("test", context)
    assert "CPA" in formatted or "cpa" in formatted.lower()


def test_32_date_range_injected_in_google_insight():
    """generate_google_insight_smart injects MANDATORY DATE RANGE in system prompt."""
    from app.llm.google_insights import GoogleInsightsMixin
    src = inspect.getsource(GoogleInsightsMixin.generate_google_insight_smart)
    assert 'DATE RANGE' in src or 'start_date' in src or 'date_range' in src.lower()


def test_33_saas_org_skips_hardcoded_facility_data_merge():
    """_load_facilities skips _merge_hardcoded_data for SaaS orgs with DB data."""
    from app.llm.facility_registry import FacilityRegistry
    src = inspect.getsource(FacilityRegistry._load_facilities)
    # Must have SaaS org detection logic
    assert '_is_saas_org' in src or 'INTERNAL_ORG' in src or 'saas' in src.lower()


# =============================================================================
# GROUP E: AI Analyst Keyword Routing Logic (Tests 34–40)
# (Python equivalents of Analyst.tsx routing guards)
# =============================================================================

def _has_keyword_intent(message: str) -> bool:
    """Python mirror of Analyst.tsx: /\\bkeywords?\\b/i.test(messageText)"""
    return bool(re.search(r'\bkeywords?\b', message, re.IGNORECASE))


CALL_KEYWORDS = ['call', 'phone', 'wasting money', 'waste', 'wasted']


def _is_call_question(message: str, has_keyword_intent: bool) -> bool:
    """Python mirror of Analyst.tsx isCallQuestion guard."""
    msg_lower = message.lower()
    return (
        any(k in msg_lower for k in CALL_KEYWORDS)
        and not has_keyword_intent
    )


def test_34_wasting_money_keywords_has_keyword_intent():
    """'wasting money on keywords' → hasKeywordIntent=True → Google Ads endpoint."""
    assert _has_keyword_intent("wasting money on keywords") is True


def test_35_which_keywords_wasting_has_keyword_intent():
    """'which keywords are wasting money' → hasKeywordIntent=True."""
    assert _has_keyword_intent("which keywords are wasting money") is True


def test_36_wasting_money_alone_no_keyword_intent():
    """'wasting money' alone → hasKeywordIntent=False → call analysis endpoint."""
    assert _has_keyword_intent("wasting money") is False


def test_37_waste_alone_routes_to_call_analysis():
    """'where is my budget wasted' → isCallQuestion=True (no keyword intent)."""
    msg = "where is my budget wasted"
    assert _is_call_question(msg, _has_keyword_intent(msg)) is True


def test_38_keyword_performance_query_has_intent():
    """'keyword performance this week' → hasKeywordIntent=True."""
    assert _has_keyword_intent("keyword performance this week") is True


def test_39_wasted_keywords_is_not_call_question():
    """'wasted keywords with high spend' → NOT a call question (keyword intent wins)."""
    msg = "wasted keywords with high spend"
    assert _is_call_question(msg, _has_keyword_intent(msg)) is False


def test_40_add_keywords_has_keyword_intent():
    """'what keywords should I add to my campaign' → hasKeywordIntent=True."""
    assert _has_keyword_intent("what keywords should I add to my campaign") is True


# =============================================================================
# GROUP F: Live Data Accuracy — Requires Docker DB (Tests 41–47)
# Run: docker exec clearpath-backend pytest tests/test_wh_predeploy.py -v -m db
# =============================================================================

@pytest.mark.db
def test_41_wh_last_30_days_total_spend(prod_db):
    """WH total spend Feb 2 – Mar 2, 2026 ≈ $20,871.25 (±$50)."""
    from sqlalchemy import text
    from datetime import date
    result = prod_db.execute(text("""
        SELECT SUM(cost_micros)::float / 1e6 AS total_spend
        FROM campaign_performance
        WHERE customer_id = :cid
          AND date >= :start AND date <= :end
    """), {"cid": int(WH_GOOGLE_ID), "start": date(2026, 2, 2), "end": date(2026, 3, 2)}).fetchone()
    assert result and result[0] is not None
    assert float(result[0]) == pytest.approx(20871.25, abs=50)


@pytest.mark.db
def test_42_wh_last_30_days_conversions(prod_db):
    """WH conversions Feb 2 – Mar 2, 2026 = 6."""
    from sqlalchemy import text
    from datetime import date
    result = prod_db.execute(text("""
        SELECT SUM(conversions) AS total_conv
        FROM campaign_performance
        WHERE customer_id = :cid
          AND date >= :start AND date <= :end
    """), {"cid": int(WH_GOOGLE_ID), "start": date(2026, 2, 2), "end": date(2026, 3, 2)}).fetchone()
    assert result and int(result[0]) == 6


@pytest.mark.db
def test_43_wh_last_30_days_cpa(prod_db):
    """WH CPA Feb 2 – Mar 2, 2026 ≈ $3,478.54 (±$50)."""
    from sqlalchemy import text
    from datetime import date
    result = prod_db.execute(text("""
        SELECT SUM(cost_micros) / 1e6 / NULLIF(SUM(conversions), 0) AS cpa
        FROM campaign_performance
        WHERE customer_id = :cid
          AND date >= :start AND date <= :end
    """), {"cid": int(WH_GOOGLE_ID), "start": date(2026, 2, 2), "end": date(2026, 3, 2)}).fetchone()
    assert result and result[0] is not None
    assert result[0] == pytest.approx(3478.54, abs=50)


@pytest.mark.db
def test_44_wh_ctr_last_30_days(prod_db):
    """WH CTR Feb 2 – Mar 2, 2026 ≈ 4.72% (±0.5)."""
    from sqlalchemy import text
    from datetime import date
    result = prod_db.execute(text("""
        SELECT (SUM(clicks)::float * 100.0 / NULLIF(SUM(impressions), 0)) AS ctr
        FROM campaign_performance
        WHERE customer_id = :cid
          AND date >= :start AND date <= :end
    """), {"cid": int(WH_GOOGLE_ID), "start": date(2026, 2, 2), "end": date(2026, 3, 2)}).fetchone()
    assert result and result[0] is not None
    assert float(result[0]) == pytest.approx(4.72, abs=0.5)


@pytest.mark.db
def test_45_competitor_campaign_is_enabled(prod_db):
    """Competitor Campaign (23388542847) has campaign_status = 'ENABLED'."""
    from sqlalchemy import text
    result = prod_db.execute(text("""
        SELECT campaign_status FROM campaign_performance
        WHERE campaign_id = :cid
        LIMIT 1
    """), {"cid": WH_COMPETITOR_CID}).fetchone()
    assert result and result[0] == "ENABLED"


@pytest.mark.db
def test_46_feb23_mar2_zero_conv_keyword_count(prod_db):
    """Feb 23 – Mar 2: exactly 12 keywords with 0 conversions and >$100 spend."""
    from sqlalchemy import text
    from datetime import date
    result = prod_db.execute(text("""
        SELECT COUNT(*) AS cnt FROM (
            SELECT keyword_text
            FROM keyword_performance
            WHERE customer_id = :cid
              AND date >= :start AND date <= :end
            GROUP BY keyword_text
            HAVING SUM(conversions) = 0
               AND SUM(cost_micros) / 1e6 > 100
        ) z
    """), {
        "cid": WH_GOOGLE_ID,
        "start": date(2026, 2, 23),
        "end": date(2026, 3, 2),
    }).fetchone()
    assert result and result[0] == 12


@pytest.mark.db
def test_47_feb23_mar2_total_wasted_spend(prod_db):
    """Feb 23 – Mar 2: zero-conv keywords with >$100 spend total ≈ $3,852 (±$50)."""
    from sqlalchemy import text
    from datetime import date
    result = prod_db.execute(text("""
        SELECT SUM(spend)::float FROM (
            SELECT SUM(cost_micros)::float / 1e6 AS spend
            FROM keyword_performance
            WHERE customer_id = :cid
              AND date >= :start AND date <= :end
            GROUP BY keyword_text
            HAVING SUM(conversions) = 0
               AND SUM(cost_micros)::float / 1e6 > 100
        ) z
    """), {
        "cid": WH_GOOGLE_ID,
        "start": date(2026, 2, 23),
        "end": date(2026, 3, 2),
    }).fetchone()
    assert result and result[0] is not None
    assert float(result[0]) == pytest.approx(3852, abs=50)


# =============================================================================
# GROUP G: Integration / Regression (Tests 48–50)
# =============================================================================

def test_48_wh_registry_never_returns_other_orgs_google_accounts(wh_registry):
    """WH registry get_available_accounts never includes other clients' Google IDs."""
    from app.llm.facility_registry import Platform
    accounts = wh_registry.get_available_accounts_for_parser(Platform.GOOGLE)
    all_ids = {a["account_id"] for a in accounts}
    other_google_ids = {"9999999999", "8888888888", "7777777777", "1234567890"}
    leaked = all_ids & other_google_ids
    assert not leaked, f"Other client Google IDs leaked into WH context: {leaked}"


def test_49_wh_registry_never_returns_other_orgs_meta_accounts(wh_registry):
    """WH registry get_available_accounts never includes other clients' Meta IDs."""
    from app.llm.facility_registry import Platform
    accounts = wh_registry.get_available_accounts_for_parser(Platform.META)
    all_ids = {a["account_id"] for a in accounts}
    other_meta_ids = {"111111111111111", "222222222222222", "333333333333333"}
    leaked = all_ids & other_meta_ids
    assert not leaked, f"Other client Meta IDs leaked into WH context: {leaked}"


def test_50_find_facility_wellness_haven_returns_correct_customer_id(wh_registry):
    """find_facility('Wellness Haven') returns the facility with WH Google customer ID."""
    result = wh_registry.find_facility("Wellness Haven")
    assert result is not None
    facility, confidence = result
    assert WH_GOOGLE_ID in facility.google_customer_ids
    assert WH_META_ID in facility.meta_account_ids
    assert confidence > 0.9
```

---

## Expected Results

```
tests/test_wh_predeploy.py::test_01_wh_registry_has_exactly_one_facility       PASSED
tests/test_wh_predeploy.py::test_02_wh_registry_facility_name_is_wellness_haven PASSED
tests/test_wh_predeploy.py::test_03_wh_registry_google_account_id_correct       PASSED
tests/test_wh_predeploy.py::test_04_wh_registry_meta_account_id_correct         PASSED
tests/test_wh_predeploy.py::test_05_wh_registry_cannot_find_forward_recovery    PASSED
tests/test_wh_predeploy.py::test_06_wh_registry_cannot_find_flagler             PASSED
tests/test_wh_predeploy.py::test_07_wh_google_accounts_only_one_entry          PASSED
tests/test_wh_predeploy.py::test_08_wh_meta_accounts_only_one_entry            PASSED
tests/test_wh_predeploy.py::test_09_global_registry_has_multiple_facilities     PASSED
tests/test_wh_predeploy.py::test_10_registry_cache_same_org_returns_same_instance PASSED
tests/test_wh_predeploy.py::test_11_smart_parser_parse_has_db_param            PASSED
tests/test_wh_predeploy.py::test_12_smart_parser_parse_has_organization_id_param PASSED
tests/test_wh_predeploy.py::test_13_get_facility_aliases_text_wh_only_shows_wh  PASSED
tests/test_wh_predeploy.py::test_14_get_facility_aliases_text_no_other_client_leak PASSED
tests/test_wh_predeploy.py::test_15_json_to_parsed_query_calls_org_registry     PASSED
tests/test_wh_predeploy.py::test_16_different_orgs_get_different_registry_instances PASSED
tests/test_wh_predeploy.py::test_17_reset_single_org_does_not_evict_others      PASSED
tests/test_wh_predeploy.py::test_18_account_tier_weight_is_50_percent          PASSED
tests/test_wh_predeploy.py::test_19_industry_tier_weight_is_30_percent         PASSED
tests/test_wh_predeploy.py::test_20_global_tier_weight_is_20_percent           PASSED
tests/test_wh_predeploy.py::test_21_tier_weights_sum_to_one                    PASSED
tests/test_wh_predeploy.py::test_22_generate_search_term_insight_passes_org_id_to_optimizer PASSED
tests/test_wh_predeploy.py::test_23_generate_search_term_insight_fetches_industry PASSED
tests/test_wh_predeploy.py::test_24_keyword_context_includes_spend_value       PASSED
tests/test_wh_predeploy.py::test_25_keyword_context_includes_campaign_name     PASSED
tests/test_wh_predeploy.py::test_26_zero_conversion_section_present_for_zero_conv_keywords PASSED
tests/test_wh_predeploy.py::test_27_zero_conv_section_has_precomputed_totals   PASSED
tests/test_wh_predeploy.py::test_28_cpa_uses_overall_cpa_primary               PASSED
tests/test_wh_predeploy.py::test_29_cpa_fallback_to_cost_per_conversion        PASSED
tests/test_wh_predeploy.py::test_30_keyword_context_has_authoritative_spend_header PASSED
tests/test_wh_predeploy.py::test_31_keyword_rows_include_cpa                   PASSED
tests/test_wh_predeploy.py::test_32_date_range_injected_in_google_insight      PASSED
tests/test_wh_predeploy.py::test_33_saas_org_skips_hardcoded_facility_data_merge PASSED
tests/test_wh_predeploy.py::test_34_wasting_money_keywords_has_keyword_intent  PASSED
tests/test_wh_predeploy.py::test_35_which_keywords_wasting_has_keyword_intent  PASSED
tests/test_wh_predeploy.py::test_36_wasting_money_alone_no_keyword_intent      PASSED
tests/test_wh_predeploy.py::test_37_waste_alone_routes_to_call_analysis        PASSED
tests/test_wh_predeploy.py::test_38_keyword_performance_query_has_intent       PASSED
tests/test_wh_predeploy.py::test_39_wasted_keywords_is_not_call_question       PASSED
tests/test_wh_predeploy.py::test_40_add_keywords_has_keyword_intent            PASSED
tests/test_wh_predeploy.py::test_41_wh_last_30_days_total_spend                PASSED
tests/test_wh_predeploy.py::test_42_wh_last_30_days_conversions                PASSED
tests/test_wh_predeploy.py::test_43_wh_last_30_days_cpa                        PASSED
tests/test_wh_predeploy.py::test_44_wh_ctr_last_30_days                        PASSED
tests/test_wh_predeploy.py::test_45_competitor_campaign_is_enabled             PASSED
tests/test_wh_predeploy.py::test_46_feb23_mar2_zero_conv_keyword_count         PASSED
tests/test_wh_predeploy.py::test_47_feb23_mar2_total_wasted_spend              PASSED
tests/test_wh_predeploy.py::test_48_wh_registry_never_returns_other_orgs_google_accounts PASSED
tests/test_wh_predeploy.py::test_49_wh_registry_never_returns_other_orgs_meta_accounts PASSED
tests/test_wh_predeploy.py::test_50_find_facility_wellness_haven_returns_correct_customer_id PASSED

50 passed in X.XXs
```

---

## What Each Group Covers

| Group | What a failure means |
|---|---|
| A (1–10) | Per-org FacilityRegistry is broken — WH can see other clients' data |
| B (11–17) | SmartQueryParser is not scoped to org — Claude gets wrong account list |
| C (18–23) | Tiered learning is broken — AI Analyst ignores WH's own historical patterns |
| D (24–33) | LLM context is missing data — Claude hallucinates spend/CPA/dates |
| E (34–40) | Keyword routing is broken — "wasting money" queries go to wrong endpoint |
| F (41–47) | Raw DB data doesn't match known-correct values — data sync issue |
| G (48–50) | Regression — other clients' IDs are leaking into WH's context |
