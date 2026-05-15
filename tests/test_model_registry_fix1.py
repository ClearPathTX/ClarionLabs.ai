"""
Tests for ML Registry Fix #1 (Epic 11 — Production Readiness).

Covers:
  1. load_version() raises FileNotFoundError when version_dir is missing.
  2. load_version() raises FileNotFoundError when version_dir is empty.
  3. register_version() raises FileNotFoundError when models dict is empty
     (and does NOT commit a row pointing at an empty directory).
  4. register_version() + load_version() round-trip works when artifacts
     are real (regression guard for the happy path).
"""
from __future__ import annotations

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-tenant-isolation-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"


from app.models.sqlalchemy_models import Base, MLModelVersion
from app.ml import model_registry as registry_mod
from app.ml.model_registry import UnifiedModelVersionManager


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    # FKs intentionally OFF: we only test ml_model_versions in isolation;
    # the users + organizations FK targets aren't created in this fixture.
    @event.listens_for(engine, "connect")
    def _fk_off(dbapi_conn, _):
        dbapi_conn.execute("PRAGMA foreign_keys=OFF")

    MLModelVersion.__table__.create(bind=engine)
    Session = sessionmaker(bind=engine)
    sess = Session()
    try:
        yield sess
    finally:
        sess.close()


@pytest.fixture
def tmp_models_dir(tmp_path, monkeypatch):
    """Point MODELS_BASE_DIR at a tmp dir so we never touch the real ./models."""
    monkeypatch.setattr(registry_mod, "MODELS_BASE_DIR", tmp_path)
    return tmp_path


# ---------------------------------------------------------------------------
# load_version() — the loud-failure half of the fix
# ---------------------------------------------------------------------------

def test_load_version_raises_when_dir_missing(db_session, tmp_models_dir):
    """A registered row pointing at a path that doesn't exist on disk
    must raise FileNotFoundError, not silently return ({}, row)."""
    row = MLModelVersion(
        model_type="creative",
        version_string="1.8.0",
        status="active",
        is_active=True,
        model_file_path=str(tmp_models_dir / "creative" / "1.8.0"),  # never created
    )
    db_session.add(row)
    db_session.commit()

    mgr = UnifiedModelVersionManager("creative", db_session)
    with pytest.raises(FileNotFoundError, match="does not exist"):
        mgr.load_version(version_string="1.8.0")


def test_load_version_raises_when_dir_empty(db_session, tmp_models_dir):
    """The original production bug: dir exists but has zero .pkl files.
    Must raise instead of returning ({}, row)."""
    empty_dir = tmp_models_dir / "creative" / "1.8.0"
    empty_dir.mkdir(parents=True)
    # Drop a non-pkl file to prove we only count *.pkl
    (empty_dir / "README.txt").write_text("oops")

    row = MLModelVersion(
        model_type="creative",
        version_string="1.8.0",
        status="active",
        is_active=True,
        model_file_path=str(empty_dir),
    )
    db_session.add(row)
    db_session.commit()

    mgr = UnifiedModelVersionManager("creative", db_session)
    with pytest.raises(FileNotFoundError, match="no .pkl files"):
        mgr.load_version(version_string="1.8.0")


# ---------------------------------------------------------------------------
# register_version() — belt-and-suspenders: refuse to commit an empty row
# ---------------------------------------------------------------------------

def test_register_version_refuses_empty_models_dict(db_session, tmp_models_dir):
    """If the caller hands us an empty models dict, register_version must
    NOT silently create a row pointing at an empty directory."""
    mgr = UnifiedModelVersionManager("creative", db_session)
    with pytest.raises(FileNotFoundError, match="zero .pkl files"):
        mgr.register_version(models={}, version_string="1.9.0")

    # And critically: no row was committed.
    rows = db_session.query(MLModelVersion).filter_by(
        model_type="creative", version_string="1.9.0"
    ).all()
    assert rows == []


# ---------------------------------------------------------------------------
# Round-trip — make sure the happy path still works
# ---------------------------------------------------------------------------

def test_register_and_load_round_trip(db_session, tmp_models_dir):
    """Sanity: a real register + load cycle still works."""
    mgr = UnifiedModelVersionManager("creative", db_session)
    row = mgr.register_version(
        models={"feature_columns": ["a", "b", "c"], "label_encoders": {"x": 1}},
        version_string="1.0.0",
        feature_columns=["a", "b", "c"],
        set_as_active=True,
    )
    assert row.is_active is True
    assert Path(row.model_file_path).exists()

    loaded, loaded_row = mgr.load_version()  # active version
    assert loaded_row.id == row.id
    assert loaded["feature_columns"] == ["a", "b", "c"]
    assert loaded["label_encoders"] == {"x": 1}
