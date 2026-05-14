"""
Tests for Ad Creative Grading endpoints in app/routes/visual_patterns_api.py.

  GET /visual-patterns/account-grades
  GET /visual-patterns/ad-grade-detail/{ad_id}

The tests are hermetic — a fresh in-memory SQLite engine is created for the
module, the three raw tables (`ad_grades`, `ml_image_features`,
`ml_visual_patterns`) are created via `CREATE TABLE` SQL, and the FastAPI
auth + tenant + db dependencies are overridden so no real auth machinery
runs. Crucially the tests do not touch the global conftest's `_TEST_TABLES`,
which is shared by ~40 other test modules.
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-grade-endpoints-tests-minimum-32-chars!!")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import json
from datetime import date, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.tenant import TenantContext
from app.core.security import get_current_user
from app.core.tenant import get_tenant_context
from app.db.session import get_db
from app.routes import visual_patterns_api


# ---------------------------------------------------------------------------
# Hermetic SQLite engine + raw schema
# ---------------------------------------------------------------------------
ORG_ID = "00000000-0000-4000-a000-grade-test001"
ACCOUNT_ALLOWED = "1111111111111111"
ACCOUNT_NOT_IN_ORG = "9999999999999999"


def _make_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE ad_grades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id TEXT NOT NULL,
                ad_id TEXT NOT NULL,
                image_hash TEXT,
                overall_grade TEXT NOT NULL,
                overall_score REAL NOT NULL,
                visual_score REAL,
                performance_score REAL,
                positive_patterns TEXT,
                negative_patterns TEXT,
                strengths TEXT,
                weaknesses TEXT,
                recommendations TEXT,
                current_ctr REAL,
                current_cpl REAL,
                current_spend REAL,
                current_leads INTEGER,
                current_impressions INTEGER,
                ctr_vs_avg REAL,
                cpl_vs_avg REAL,
                grade_date DATE
            )
        """))
        conn.execute(text("""
            CREATE TABLE ml_image_features (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id TEXT NOT NULL,
                image_hash TEXT NOT NULL,
                has_faces BOOLEAN,
                face_count INTEGER,
                has_people BOOLEAN,
                mood TEXT,
                image_quality TEXT,
                text_amount TEXT,
                text_readability TEXT,
                has_logo BOOLEAN,
                color_temperature TEXT,
                brightness TEXT,
                layout_type TEXT,
                dominant_colors TEXT,
                main_subject TEXT,
                scene_type TEXT,
                focal_point TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE ml_visual_patterns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id TEXT NOT NULL,
                pattern_type TEXT NOT NULL,
                pattern_name TEXT NOT NULL,
                top_performer_percentage REAL,
                bottom_performer_percentage REAL,
                lift_percentage REAL,
                avg_cpl_with_pattern REAL,
                avg_cpl_without_pattern REAL,
                sample_size INTEGER,
                confidence_score REAL,
                insight_text TEXT,
                recommendation TEXT
            )
        """))
        # OrganizationMetaAdsAccount — minimal columns the endpoint reads.
        conn.execute(text("""
            CREATE TABLE organization_meta_ads_accounts (
                id TEXT PRIMARY KEY,
                organization_id TEXT NOT NULL,
                account_id TEXT NOT NULL,
                is_active BOOLEAN DEFAULT 1
            )
        """))
        conn.execute(text("""
            INSERT INTO organization_meta_ads_accounts (id, organization_id, account_id, is_active)
            VALUES ('row-1', :org, :acct, 1)
        """), {"org": ORG_ID, "acct": f"act_{ACCOUNT_ALLOWED}"})
    return engine


@pytest.fixture(scope="module")
def engine():
    return _make_engine()


@pytest.fixture(scope="module")
def app(engine):
    """Build a minimal FastAPI app with the visual_patterns router + overrides."""
    TestSession = sessionmaker(bind=engine)

    def _override_db():
        s = TestSession()
        try:
            yield s
        finally:
            s.close()

    def _override_user():
        class _U:
            id = "user-1"
            email = "kevin@clearpathtx.com"
        return _U()

    def _override_tenant():
        # Tests only need `org_id`. Other fields are unused by the new endpoints.
        return TenantContext(
            organization=None,
            membership=None,
            user=None,
            org_id=ORG_ID,
            is_platform_admin=False,
        )

    fast = FastAPI()
    fast.include_router(visual_patterns_api.router)
    fast.dependency_overrides[get_db] = _override_db
    fast.dependency_overrides[get_current_user] = _override_user
    fast.dependency_overrides[get_tenant_context] = _override_tenant
    return fast


@pytest.fixture
def client(app):
    return TestClient(app)


@pytest.fixture(autouse=True)
def _reset_data(engine):
    """Wipe data tables between tests (org_meta_ads_accounts row is kept)."""
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM ad_grades"))
        conn.execute(text("DELETE FROM ml_image_features"))
        conn.execute(text("DELETE FROM ml_visual_patterns"))
    yield


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _insert_grade(engine, *, account_id, ad_id, grade, score, grade_date_=None,
                  image_hash=None, **extra):
    with engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO ad_grades
                    (account_id, ad_id, image_hash, overall_grade, overall_score,
                     visual_score, performance_score,
                     positive_patterns, negative_patterns,
                     strengths, weaknesses, recommendations,
                     current_ctr, current_cpl, current_spend,
                     current_leads, current_impressions,
                     ctr_vs_avg, cpl_vs_avg, grade_date)
                VALUES
                    (:account_id, :ad_id, :image_hash, :grade, :score,
                     :vs, :ps, :pp, :np, :st, :wk, :rc,
                     :ctr, :cpl, :spend, :leads, :imp,
                     :ctr_vs, :cpl_vs, :grade_date)
            """),
            {
                "account_id": account_id,
                "ad_id": ad_id,
                "image_hash": image_hash,
                "grade": grade,
                "score": score,
                "vs": extra.get("visual_score"),
                "ps": extra.get("performance_score"),
                "pp": json.dumps(extra.get("positive_patterns")) if extra.get("positive_patterns") is not None else None,
                "np": json.dumps(extra.get("negative_patterns")) if extra.get("negative_patterns") is not None else None,
                "st": json.dumps(extra.get("strengths")) if extra.get("strengths") is not None else None,
                "wk": json.dumps(extra.get("weaknesses")) if extra.get("weaknesses") is not None else None,
                "rc": json.dumps(extra.get("recommendations")) if extra.get("recommendations") is not None else None,
                "ctr": extra.get("current_ctr"),
                "cpl": extra.get("current_cpl"),
                "spend": extra.get("current_spend"),
                "leads": extra.get("current_leads"),
                "imp": extra.get("current_impressions"),
                "ctr_vs": extra.get("ctr_vs_avg"),
                "cpl_vs": extra.get("cpl_vs_avg"),
                "grade_date": (grade_date_ or date.today()).isoformat(),
            },
        )


def _insert_features(engine, *, account_id, image_hash, **cols):
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO ml_image_features
                (account_id, image_hash, has_faces, face_count, has_people,
                 mood, image_quality, text_amount, text_readability,
                 has_logo, color_temperature, brightness, layout_type,
                 dominant_colors, main_subject, scene_type, focal_point)
            VALUES
                (:account_id, :image_hash, :has_faces, :face_count, :has_people,
                 :mood, :image_quality, :text_amount, :text_readability,
                 :has_logo, :color_temperature, :brightness, :layout_type,
                 :dominant_colors, :main_subject, :scene_type, :focal_point)
        """), {
            "account_id": account_id,
            "image_hash": image_hash,
            "has_faces": cols.get("has_faces"),
            "face_count": cols.get("face_count"),
            "has_people": cols.get("has_people"),
            "mood": cols.get("mood"),
            "image_quality": cols.get("image_quality"),
            "text_amount": cols.get("text_amount"),
            "text_readability": cols.get("text_readability"),
            "has_logo": cols.get("has_logo"),
            "color_temperature": cols.get("color_temperature"),
            "brightness": cols.get("brightness"),
            "layout_type": cols.get("layout_type"),
            "dominant_colors": json.dumps(cols.get("dominant_colors")) if cols.get("dominant_colors") is not None else None,
            "main_subject": cols.get("main_subject"),
            "scene_type": cols.get("scene_type"),
            "focal_point": cols.get("focal_point"),
        })


def _insert_pattern(engine, *, account_id, pattern_type, pattern_name,
                    lift, confidence=0.9, sample_size=20):
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO ml_visual_patterns
                (account_id, pattern_type, pattern_name,
                 top_performer_percentage, bottom_performer_percentage,
                 lift_percentage, avg_cpl_with_pattern, avg_cpl_without_pattern,
                 sample_size, confidence_score, insight_text, recommendation)
            VALUES
                (:a, :pt, :pn, :t, :b, :l, :cw, :cwo, :n, :c, :i, :r)
        """), {
            "a": account_id, "pt": pattern_type, "pn": pattern_name,
            "t": 70.0, "b": 70.0 - lift, "l": lift,
            "cw": 50.0, "cwo": 80.0,
            "n": sample_size, "c": confidence,
            "i": f"{pattern_name} insight",
            "r": f"Use {pattern_name} more often" if lift > 0 else f"Avoid {pattern_name}",
        })


# ---------------------------------------------------------------------------
# /visual-patterns/account-grades
# ---------------------------------------------------------------------------
class TestAccountGrades:
    def test_returns_only_latest_grade_when_multiple_dates(self, client, engine):
        today = date.today()
        yesterday = today - timedelta(days=1)
        _insert_grade(engine, account_id=ACCOUNT_ALLOWED, ad_id="ad-1",
                      grade="A", score=92.0, grade_date_=today)
        _insert_grade(engine, account_id=ACCOUNT_ALLOWED, ad_id="ad-1",
                      grade="C", score=68.0, grade_date_=yesterday)
        _insert_grade(engine, account_id=ACCOUNT_ALLOWED, ad_id="ad-2",
                      grade="B", score=85.0, grade_date_=yesterday)
        # ad-2 was graded yesterday only; latest grade_date in the table is
        # today, so ad-2 must not appear in the result.

        resp = client.get(
            "/visual-patterns/account-grades",
            params={"account_id": ACCOUNT_ALLOWED},
        )
        assert resp.status_code == 200, resp.text
        rows = resp.json()
        ids = [r["ad_id"] for r in rows]
        assert ids == ["ad-1"]
        assert rows[0]["overall_grade"] == "A"
        assert rows[0]["overall_score"] == 92.0

    def test_min_grade_upper_bound(self, client, engine):
        today = date.today()
        for ad_id, g, s in [
            ("ad-A", "A", 95.0),
            ("ad-B", "B", 85.0),
            ("ad-C", "C", 72.0),
            ("ad-D", "D", 55.0),
            ("ad-F", "F", 35.0),
        ]:
            _insert_grade(engine, account_id=ACCOUNT_ALLOWED, ad_id=ad_id,
                          grade=g, score=s, grade_date_=today)
        resp = client.get(
            "/visual-patterns/account-grades",
            params={"account_id": ACCOUNT_ALLOWED, "min_grade": "C"},
        )
        assert resp.status_code == 200, resp.text
        ids = sorted(r["ad_id"] for r in resp.json())
        assert ids == ["ad-A", "ad-B", "ad-C"]

    def test_invalid_min_grade_returns_400(self, client):
        resp = client.get(
            "/visual-patterns/account-grades",
            params={"account_id": ACCOUNT_ALLOWED, "min_grade": "Z"},
        )
        assert resp.status_code == 400

    def test_tenant_scope_403_for_foreign_account(self, client, engine):
        _insert_grade(engine, account_id=ACCOUNT_NOT_IN_ORG, ad_id="ad-x",
                      grade="A", score=90.0)
        resp = client.get(
            "/visual-patterns/account-grades",
            params={"account_id": ACCOUNT_NOT_IN_ORG},
        )
        assert resp.status_code == 403

    def test_act_prefix_is_stripped(self, client, engine):
        """Request with act_ prefix must still find rows stored without it."""
        _insert_grade(engine, account_id=ACCOUNT_ALLOWED, ad_id="ad-1",
                      grade="A", score=90.0)
        resp = client.get(
            "/visual-patterns/account-grades",
            params={"account_id": f"act_{ACCOUNT_ALLOWED}"},
        )
        assert resp.status_code == 200, resp.text
        assert len(resp.json()) == 1


# ---------------------------------------------------------------------------
# /visual-patterns/ad-grade-detail/{ad_id}
# ---------------------------------------------------------------------------
class TestAdGradeDetail:
    def test_returns_404_when_ad_not_graded(self, client, engine):
        resp = client.get(
            "/visual-patterns/ad-grade-detail/missing-ad",
            params={"account_id": ACCOUNT_ALLOWED},
        )
        assert resp.status_code == 404

    def test_returns_full_payload_with_features_and_patterns(self, client, engine):
        _insert_grade(
            engine, account_id=ACCOUNT_ALLOWED, ad_id="ad-1",
            grade="A", score=92.0, visual_score=88.0, performance_score=96.0,
            image_hash="hash-1",
            positive_patterns=["Shows people", "Hopeful mood"],
            negative_patterns=["Heavy text overlay"],
            strengths=["Faces present", "Professional quality"],
            weaknesses=["Too much text"],
            recommendations=["Reduce text to <20% area"],
            current_ctr=2.5, current_cpl=45.5, current_spend=1200.0,
            current_leads=24, current_impressions=8500,
            ctr_vs_avg=0.6, cpl_vs_avg=-12.0,
        )
        _insert_features(
            engine, account_id=ACCOUNT_ALLOWED, image_hash="hash-1",
            has_faces=True, face_count=2, has_people=True,
            mood="hopeful", image_quality="professional",
            text_amount="moderate", text_readability="excellent",
            has_logo=True, color_temperature="warm", brightness="bright",
            layout_type="rule_of_thirds",
            dominant_colors=["#1a3b5f", "#f5c85d"],
            main_subject="person", scene_type="outdoor",
            focal_point="upper_left",
        )
        # patterns: 12 rows so we get top 5 + bottom 5
        for i, lift in enumerate([60, 50, 40, 30, 20, 10, 5, -10, -20, -30, -40, -50]):
            _insert_pattern(
                engine, account_id=ACCOUNT_ALLOWED,
                pattern_type="face" if lift > 0 else "text",
                pattern_name=f"pattern_{i}",
                lift=float(lift),
                confidence=0.95,
                sample_size=42,
            )

        resp = client.get(
            "/visual-patterns/ad-grade-detail/ad-1",
            params={"account_id": ACCOUNT_ALLOWED},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()

        # grade slice
        assert body["grade"]["overall_grade"] == "A"
        assert body["grade"]["overall_score"] == 92.0
        assert body["grade"]["visual_score"] == 88.0
        # JSONB arrays decoded to list[str]
        assert body["positive_patterns"] == ["Shows people", "Hopeful mood"]
        assert body["negative_patterns"] == ["Heavy text overlay"]
        assert body["strengths"] == ["Faces present", "Professional quality"]
        assert body["recommendations"] == ["Reduce text to <20% area"]

        # visual features
        f = body["visual_features"]
        assert f is not None
        assert f["has_faces"] is True
        assert f["face_count"] == 2
        assert f["mood"] == "hopeful"
        assert f["main_subject"] == "person"
        assert f["scene_type"] == "outdoor"

        # patterns — top sorted desc by lift, bottom sorted asc by lift
        top = body["account_patterns"]["top"]
        bot = body["account_patterns"]["bottom"]
        assert len(top) == 5
        assert len(bot) == 5
        assert [p["lift_percentage"] for p in top] == [60.0, 50.0, 40.0, 30.0, 20.0]
        assert [p["lift_percentage"] for p in bot] == [-50.0, -40.0, -30.0, -20.0, -10.0]
        assert body["account_patterns"]["has_sufficient_data"] is True
        assert body["account_patterns"]["sample_size"] == 42

    def test_missing_features_row_returns_visual_features_null(self, client, engine):
        """80% of prod rows have no ml_image_features join — must not 500."""
        _insert_grade(
            engine, account_id=ACCOUNT_ALLOWED, ad_id="ad-2",
            grade="C", score=70.0, image_hash="hash-no-features",
        )
        resp = client.get(
            "/visual-patterns/ad-grade-detail/ad-2",
            params={"account_id": ACCOUNT_ALLOWED},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["visual_features"] is None

    def test_has_sufficient_data_false_when_samples_small(self, client, engine):
        _insert_grade(engine, account_id=ACCOUNT_ALLOWED, ad_id="ad-3",
                      grade="B", score=82.0)
        # all samples < 10
        for i in range(3):
            _insert_pattern(
                engine, account_id=ACCOUNT_ALLOWED,
                pattern_type="face", pattern_name=f"sparse_{i}",
                lift=10.0, confidence=0.3, sample_size=4,
            )
        resp = client.get(
            "/visual-patterns/ad-grade-detail/ad-3",
            params={"account_id": ACCOUNT_ALLOWED},
        )
        assert resp.status_code == 200, resp.text
        ap = resp.json()["account_patterns"]
        assert ap["has_sufficient_data"] is False
        assert ap["sample_size"] == 4

    def test_no_patterns_at_all_returns_empty_lists(self, client, engine):
        """Brand-new tenant with one graded ad but zero ml_visual_patterns rows."""
        _insert_grade(engine, account_id=ACCOUNT_ALLOWED, ad_id="ad-4",
                      grade="A", score=91.0)
        resp = client.get(
            "/visual-patterns/ad-grade-detail/ad-4",
            params={"account_id": ACCOUNT_ALLOWED},
        )
        assert resp.status_code == 200, resp.text
        ap = resp.json()["account_patterns"]
        assert ap["top"] == []
        assert ap["bottom"] == []
        assert ap["has_sufficient_data"] is False
        assert ap["sample_size"] == 0

    def test_tenant_scope_403_for_foreign_account(self, client, engine):
        _insert_grade(engine, account_id=ACCOUNT_NOT_IN_ORG, ad_id="ad-foreign",
                      grade="A", score=90.0)
        resp = client.get(
            "/visual-patterns/ad-grade-detail/ad-foreign",
            params={"account_id": ACCOUNT_NOT_IN_ORG},
        )
        assert resp.status_code == 403
