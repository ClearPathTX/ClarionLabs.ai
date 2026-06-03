"""Smoke tests for Epic 13 Phase 2.9c batch 1 column drops.

Verifies that:
  1. The `CRMEnhancement` SQLAlchemy model still loads cleanly after the
     `subscriber_ssn_encrypted` column was removed.
  2. The dropped column attribute is no longer present on the model.
  3. A simple read query against `crm_enhancement` still works under the
     SQLite test fixture (Base.metadata.create_all + a SELECT).

The `live_vob_*` columns dropped in migration 220 were never declared
on the `CRMEnhancement` model — they lived only in the database — so there is
nothing to assert at the ORM layer for them.
"""
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import CRMEnhancement


def test_crm_lead_model_loads():
    """The CRMEnhancement class should import and instantiate cleanly."""
    lead = CRMEnhancement()
    assert lead is not None


def test_subscriber_ssn_encrypted_attribute_removed():
    """The dropped column should no longer be a mapped attribute."""
    # The model class should not expose the dropped column.
    assert not hasattr(CRMEnhancement, "subscriber_ssn_encrypted"), (
        "subscriber_ssn_encrypted was dropped in migration 220 and should "
        "no longer be declared on the CRMEnhancement model."
    )


def test_crm_lead_query_still_works(db_session: Session):
    """A simple ORM query against the post-drop schema should not raise."""
    # No data in fresh SQLite — just verify the query compiles and runs.
    result = db_session.query(CRMEnhancement).filter(CRMEnhancement.id == 0).all()
    assert result == []


def test_crm_lead_insert_and_read(db_session: Session):
    """Insert a CRMEnhancement row using only surviving columns and read it back."""
    lead = CRMEnhancement(
        organization_id="00000000-0000-4000-a000-000000000001",
        lead_id="test-drop-batch-1",
        status="new",
    )
    db_session.add(lead)
    db_session.commit()

    fetched = (
        db_session.query(CRMEnhancement)
        .filter(CRMEnhancement.lead_id == "test-drop-batch-1")
        .first()
    )
    assert fetched is not None
    assert fetched.status == "new"
