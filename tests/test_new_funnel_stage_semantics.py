"""
Test Suite: "New" Funnel Stage Semantics (bug 9 / Workstream B2)

Verifies that after the B2 fix:
  - funnel["new"] reflects the count of leads whose status maps to the
    "new" funnel stage (NOT total leads created).
  - The cumulative funnel logic (pending_vob, viable_vob, pitched, admitted)
    is untouched — apply_cumulative_funnel still rolls up later stages.
  - Source-breakdown funnel counts respect the same semantics per source group.
  - conversion_metrics denominators remain total (len(leads)).

See: PR #183 §3.3, /Users/krod/.claude/plans/we-need-to-fix-velvety-wind.md.
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-minimum-32-chars-long-for-testing")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import asyncio
import pytest
from datetime import date, datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import create_engine, event, BigInteger
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy.ext.compiler import compiles


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"


from app.models.sqlalchemy_models import (
    Base,
    Organization,
    OrganizationSalesforceLead,
)
from app.llm.fetchers.salesforce_fetcher import SalesforceFetcherMixin


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


class SFHelper(SalesforceFetcherMixin):
    def __init__(self, db, organization_id):
        self.db = db
        self.organization_id = organization_id


ORG_ID = "org-b2-test-0001"


# ---------------------------------------------------------------------------
# Minimal fake SF mapping context
# ---------------------------------------------------------------------------

def _make_context():
    """Build an OrgSFContext-like object with deterministic mappings.

    Raw SF status → funnel stage:
        "New"              → "new"
        "Pending VOB"      → "pending_vob"
        "Viable VOB"       → "viable_vob"
        "Pitched"          → "pitched"
        "Admitted"         → "admitted"

    Source mappings bucket "Google Ads" / "Facebook" / else → "other".
    """
    return SimpleNamespace(
        lead_value_to_funnel={
            "New": "new",
            "Pending VOB": "pending_vob",
            "Viable VOB": "viable_vob",
            "Pitched": "pitched",
            "Admitted": "admitted",
        },
        source_value_to_group={
            "Google Ads": "google_ads",
            "Facebook": "meta_ads",
        },
        source_group_labels={
            "google_ads": "Google Ads",
            "meta_ads": "Meta Ads",
            "other": "Other",
        },
        source_groups=[
            {"value": "google_ads", "label": "Google Ads"},
            {"value": "meta_ads", "label": "Meta Ads"},
            {"value": "other", "label": "Other"},
        ],
        get_source_values_for_group=lambda g: (
            ["Google Ads"] if g == "google_ads"
            else ["Facebook"] if g == "meta_ads"
            else []
        ),
    )


# ---------------------------------------------------------------------------
# SQLite fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def engine():
    eng = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(eng, "connect")
    def _set_sqlite_pragma(dbapi_conn, connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=OFF")
        cursor.close()

    Base.metadata.create_all(eng)
    return eng


@pytest.fixture(scope="module")
def session_factory(engine):
    return sessionmaker(bind=engine)


@pytest.fixture()
def db_session(session_factory):
    session = session_factory()
    yield session
    session.rollback()
    session.close()


@pytest.fixture(autouse=True)
def seed_10_leads(db_session):
    """Seed 10 leads with a deterministic stage distribution:
        3 × "New"          → maps to new
        2 × "Pending VOB"  → maps to pending_vob
        2 × "Viable VOB"   → maps to viable_vob
        2 × "Pitched"      → maps to pitched
        1 × "Admitted"     → maps to admitted

    Source mix: 5 Google Ads, 4 Facebook, 1 Other.
    """
    db_session.query(OrganizationSalesforceLead).delete()
    db_session.query(Organization).filter(Organization.id == ORG_ID).delete(synchronize_session=False)
    db_session.flush()

    db_session.add(Organization(id=ORG_ID, name="B2 Test Org", slug="b2-test"))
    db_session.flush()

    base_date = datetime(2026, 1, 15)
    dist = [
        ("New", 3),
        ("Pending VOB", 2),
        ("Viable VOB", 2),
        ("Pitched", 2),
        ("Admitted", 1),
    ]
    # source mix — deterministic
    sources = (["Google Ads"] * 5) + (["Facebook"] * 4) + ["Other Channel"]
    i = 0
    for status, n in dist:
        for _ in range(n):
            db_session.add(OrganizationSalesforceLead(
                organization_id=ORG_ID,
                salesforce_id=f"00Q-b2-{i:03d}",
                status=status,
                stage_status=status,
                lead_source=sources[i],
                is_converted=False,
                created_date=base_date,
            ))
            i += 1

    db_session.flush()
    yield


# ---------------------------------------------------------------------------
# fetch_salesforce_leads — new-stage semantics
# ---------------------------------------------------------------------------

class TestFetchSalesforceLeadsNewStageSemantics:

    def test_total_leads_is_10(self, db_session):
        helper = SFHelper(db_session, ORG_ID)
        ctx = _make_context()
        result = _run(helper.fetch_salesforce_leads(
            date(2026, 1, 1), date(2026, 1, 31), sf_context=ctx,
        ))
        assert result["total_leads"] == 10

    def test_funnel_new_is_3_not_10(self, db_session):
        """funnel["new"] should reflect actual new-stage mappings (3),
        NOT total leads created (10)."""
        helper = SFHelper(db_session, ORG_ID)
        ctx = _make_context()
        result = _run(helper.fetch_salesforce_leads(
            date(2026, 1, 1), date(2026, 1, 31), sf_context=ctx,
        ))
        assert result["funnel_distribution"]["new"]["count"] == 3

    def test_funnel_pending_vob_is_cumulative(self, db_session):
        """Cumulative pending_vob = raw pending_vob(2) + viable_vob(2) + pitched(2) + admitted(1) = 7."""
        helper = SFHelper(db_session, ORG_ID)
        ctx = _make_context()
        result = _run(helper.fetch_salesforce_leads(
            date(2026, 1, 1), date(2026, 1, 31), sf_context=ctx,
        ))
        assert result["funnel_distribution"]["pending_vob"]["count"] == 7

    def test_funnel_viable_vob_is_cumulative(self, db_session):
        """Cumulative viable_vob = raw viable_vob(2) + pitched(2) + admitted(1) = 5."""
        helper = SFHelper(db_session, ORG_ID)
        ctx = _make_context()
        result = _run(helper.fetch_salesforce_leads(
            date(2026, 1, 1), date(2026, 1, 31), sf_context=ctx,
        ))
        assert result["funnel_distribution"]["viable_vob"]["count"] == 5

    def test_funnel_pitched_is_cumulative(self, db_session):
        """Cumulative pitched = raw pitched(2) + admitted(1) = 3."""
        helper = SFHelper(db_session, ORG_ID)
        ctx = _make_context()
        result = _run(helper.fetch_salesforce_leads(
            date(2026, 1, 1), date(2026, 1, 31), sf_context=ctx,
        ))
        assert result["funnel_distribution"]["pitched"]["count"] == 3

    def test_funnel_admitted_is_raw(self, db_session):
        """admitted stays at raw count (1)."""
        helper = SFHelper(db_session, ORG_ID)
        ctx = _make_context()
        result = _run(helper.fetch_salesforce_leads(
            date(2026, 1, 1), date(2026, 1, 31), sf_context=ctx,
        ))
        assert result["funnel_distribution"]["admitted"]["count"] == 1

    def test_conversion_metrics_denominator_is_total(self, db_session):
        """admit_rate denominator is total_leads (10), not funnel["new"] (3)."""
        helper = SFHelper(db_session, ORG_ID)
        ctx = _make_context()
        result = _run(helper.fetch_salesforce_leads(
            date(2026, 1, 1), date(2026, 1, 31), sf_context=ctx,
        ))
        # 1 admitted / 10 total = 10.0%
        assert result["conversion_metrics"]["admit_rate"] == 10.0
        # cumulative pending_vob (7) / 10 total = 70.0%
        assert result["conversion_metrics"]["vob_rate"] == 70.0
        # cumulative viable_vob (5) / 10 total = 50.0%
        assert result["conversion_metrics"]["viable_rate"] == 50.0


# ---------------------------------------------------------------------------
# fetch_salesforce_source_breakdown — new-stage semantics per group
# ---------------------------------------------------------------------------

class TestFetchSourceBreakdownNewStageSemantics:

    def _find_group(self, breakdown, name):
        for g in breakdown["source_groups"]:
            if g["group_name"] == name:
                return g
        return None

    def test_google_ads_group_new_is_mapped_count(self, db_session):
        """Of the 5 Google Ads leads (indices 0..4):
          - indices 0,1,2 have status='New'        → new
          - indices 3,4   have status='Pending VOB' → pending_vob
        So google_ads group has:
          - raw new=3, raw pending_vob=2, rest=0
          - cumulative pending_vob = 2, cumulative viable_vob = 0, etc.
        """
        helper = SFHelper(db_session, ORG_ID)
        ctx = _make_context()
        result = _run(helper.fetch_salesforce_source_breakdown(
            sf_context=ctx, start_date=date(2026, 1, 1), end_date=date(2026, 1, 31),
        ))

        google = self._find_group(result, "google_ads")
        assert google is not None
        assert google["total"] == 5
        # "new" reflects actual mapped count, NOT group_total
        assert google["funnel"]["new"]["count"] == 3
        # cumulative pending_vob = raw pending_vob (2) + later stages (0) = 2
        assert google["funnel"]["pending_vob"]["count"] == 2
        assert google["funnel"]["admitted"]["count"] == 0

    def test_facebook_group_new_is_zero(self, db_session):
        """Of the 4 Facebook leads (indices 5..8):
          - index 5   → "Viable VOB"
          - index 6   → "Viable VOB"
          - index 7,8 → "Pitched"
        So meta_ads group has:
          - raw new=0, raw viable_vob=2, raw pitched=2, admitted=0
          - cumulative pitched = 2, cumulative viable_vob = 4, cumulative pending_vob = 4.
        """
        helper = SFHelper(db_session, ORG_ID)
        ctx = _make_context()
        result = _run(helper.fetch_salesforce_source_breakdown(
            sf_context=ctx, start_date=date(2026, 1, 1), end_date=date(2026, 1, 31),
        ))

        fb = self._find_group(result, "meta_ads")
        assert fb is not None
        assert fb["total"] == 4
        # No Facebook leads are in "New" stage → funnel["new"] must be 0
        # (previously it would have been group_totals[gn] == 4).
        assert fb["funnel"]["new"]["count"] == 0
        assert fb["funnel"]["viable_vob"]["count"] == 4
        assert fb["funnel"]["pitched"]["count"] == 2

    def test_other_group_new_is_zero(self, db_session):
        """Index 9 is the lone "Other Channel" lead with status="Admitted".
        So "other" group has raw admitted=1, everything else 0."""
        helper = SFHelper(db_session, ORG_ID)
        ctx = _make_context()
        result = _run(helper.fetch_salesforce_source_breakdown(
            sf_context=ctx, start_date=date(2026, 1, 1), end_date=date(2026, 1, 31),
        ))

        other = self._find_group(result, "other")
        assert other is not None
        assert other["total"] == 1
        assert other["funnel"]["new"]["count"] == 0
        assert other["funnel"]["admitted"]["count"] == 1

    def test_admit_rate_uses_group_total(self, db_session):
        """admit_rate for "other" = 1 admitted / 1 group_total = 100.0%."""
        helper = SFHelper(db_session, ORG_ID)
        ctx = _make_context()
        result = _run(helper.fetch_salesforce_source_breakdown(
            sf_context=ctx, start_date=date(2026, 1, 1), end_date=date(2026, 1, 31),
        ))

        other = self._find_group(result, "other")
        assert other["admit_rate"] == 100.0


# ---------------------------------------------------------------------------
# Constants — verify auto:True was removed and description updated
# ---------------------------------------------------------------------------

class TestStandardStagesNewDefinition:

    def test_new_stage_no_longer_auto(self):
        from app.constants.salesforce_mapping import STANDARD_STAGES
        new_stage = STANDARD_STAGES["new"]
        assert "auto" not in new_stage, (
            "STANDARD_STAGES['new'] should no longer have the `auto` flag — "
            "the stage is now driven by actual status→new mappings."
        )

    def test_new_stage_description_updated(self):
        from app.constants.salesforce_mapping import STANDARD_STAGES, SYNTH_FUNNEL_STAGES
        expected = "Leads whose status maps to the new stage."
        assert STANDARD_STAGES["new"]["description"] == expected
        assert SYNTH_FUNNEL_STAGES["new"]["description"] == expected
