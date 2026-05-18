"""Unit tests for app/services/sf_transfer_bootstrap.py."""

import pytest

from app.models.sqlalchemy_models import (
    Organization,
    OrganizationSalesforceField,
    OrganizationSalesforceObject,
)
from app.services.org_resolver import CLEARPATH_ORG_ID
from app.services.sf_transfer_bootstrap import (
    bootstrap_sf_mapping_schema_for_transfer,
)


# Tests build their own master/target orgs without using seed_orgs because we
# need CLEARPATH_ORG_ID specifically (the bootstrap reads the master schema by
# this id). seed_orgs hands out ORG_A_ID / ORG_B_ID.


def _make_org(db, org_id, name):
    org = Organization(id=org_id, name=name, slug=name.lower().replace(" ", "-"), status="active")
    db.add(org)
    db.flush()
    return org


def _make_master_schema(db):
    """Seed CLEARPATH_ORG_ID with a Lead object + 3 fields. Returns the org."""
    master = _make_org(db, CLEARPATH_ORG_ID, "ClearPath Master")

    lead_obj = OrganizationSalesforceObject(
        organization_id=CLEARPATH_ORG_ID,
        object_api_name="Lead",
        object_label="Lead",
        object_label_plural="Leads",
        is_custom=False,
        is_queryable=True,
        sync_enabled=True,
    )
    db.add(lead_obj)
    db.flush()

    fields = [
        # Name field — non-picklist, non-filtered
        OrganizationSalesforceField(
            organization_id=CLEARPATH_ORG_ID,
            object_id=lead_obj.id,
            field_api_name="LastName",
            field_label="Last Name",
            field_type="string",
            mapped_to_standard=None,
            picklist_values=None,
        ),
        # Status field — picklist, NOT in the lead-source-filtered set;
        # picklist should be preserved through clone.
        OrganizationSalesforceField(
            organization_id=CLEARPATH_ORG_ID,
            object_id=lead_obj.id,
            field_api_name="Status",
            field_label="Status",
            field_type="picklist",
            mapped_to_standard="lead_status",
            is_auto_mapped=True,
            mapping_confidence=0.9,
            picklist_values=[
                {"value": "Open", "label": "Open"},
                {"value": "Converted", "label": "Converted"},
            ],
        ),
        # LeadSource — IN the filtered set; picklist must be NULLed on clone.
        OrganizationSalesforceField(
            organization_id=CLEARPATH_ORG_ID,
            object_id=lead_obj.id,
            field_api_name="LeadSource",
            field_label="Lead Source",
            field_type="picklist",
            mapped_to_standard="lead_source",
            is_auto_mapped=True,
            mapping_confidence=0.95,
            picklist_values=[
                {"value": "Facility A - Meta", "label": "Facility A - Meta"},
                {"value": "Facility B - Google", "label": "Facility B - Google"},
            ],
        ),
    ]
    db.add_all(fields)
    db.commit()
    return master


def test_skip_when_target_already_has_schema(db_session):
    """C-1 guard — if target has any OrganizationSalesforceObject row, no-op."""
    _make_master_schema(db_session)
    target_id = "00000000-0000-4000-a000-aaaaaaaa1111"
    _make_org(db_session, target_id, "Target Hybrid")

    # Pretend target already has its own SF discovery
    existing = OrganizationSalesforceObject(
        organization_id=target_id,
        object_api_name="Lead",
        sync_enabled=True,
    )
    db_session.add(existing)
    db_session.commit()

    pre_field_count = (
        db_session.query(OrganizationSalesforceField)
        .filter(OrganizationSalesforceField.organization_id == target_id)
        .count()
    )

    result = bootstrap_sf_mapping_schema_for_transfer(db_session, target_id)
    db_session.commit()

    assert result == {"bootstrapped": False, "reason": "already_has_schema"}
    # No fields were added
    post_field_count = (
        db_session.query(OrganizationSalesforceField)
        .filter(OrganizationSalesforceField.organization_id == target_id)
        .count()
    )
    assert post_field_count == pre_field_count


def test_clone_path_seeds_target_and_nulls_lead_source_picklist(db_session):
    _make_master_schema(db_session)
    target_id = "00000000-0000-4000-a000-aaaaaaaa2222"
    _make_org(db_session, target_id, "Target Transfer Only")

    result = bootstrap_sf_mapping_schema_for_transfer(db_session, target_id)
    db_session.commit()

    assert result["bootstrapped"] is True
    assert result["objects_cloned"] == 1  # only Lead seeded on master
    assert result["fields_cloned"] == 3
    assert result["picklists_nulled"] == 1

    cloned_obj = (
        db_session.query(OrganizationSalesforceObject)
        .filter(OrganizationSalesforceObject.organization_id == target_id)
        .one()
    )
    assert cloned_obj.object_api_name == "Lead"
    assert cloned_obj.id is not None
    # New PK — not master's
    master_obj_id = (
        db_session.query(OrganizationSalesforceObject.id)
        .filter(OrganizationSalesforceObject.organization_id == CLEARPATH_ORG_ID)
        .scalar()
    )
    assert cloned_obj.id != master_obj_id

    cloned_fields = {
        f.field_api_name: f
        for f in db_session.query(OrganizationSalesforceField)
        .filter(OrganizationSalesforceField.organization_id == target_id)
        .all()
    }
    assert set(cloned_fields.keys()) == {"LastName", "Status", "LeadSource"}

    # User-curated columns are stripped on clone — fresh slate for the tenant.
    for f in cloned_fields.values():
        assert f.mapped_to_standard is None
        assert f.is_auto_mapped in (False, None)
        assert f.mapping_confidence is None
        assert f.object_id == cloned_obj.id

    # Status picklist preserved (it's NOT in the filtered set).
    assert cloned_fields["Status"].picklist_values == [
        {"value": "Open", "label": "Open"},
        {"value": "Converted", "label": "Converted"},
    ]

    # LeadSource picklist NULLed — the transfer filter is the sole source.
    assert cloned_fields["LeadSource"].picklist_values is None


def test_master_missing_schema_returns_reason(db_session):
    """If the master org has no SF schema, bootstrap fails gracefully."""
    target_id = "00000000-0000-4000-a000-aaaaaaaa3333"
    _make_org(db_session, target_id, "Target Without Master")
    # Note: no master schema seeded.

    result = bootstrap_sf_mapping_schema_for_transfer(db_session, target_id)
    db_session.commit()

    assert result == {"bootstrapped": False, "reason": "master_missing_schema"}
    assert (
        db_session.query(OrganizationSalesforceObject)
        .filter(OrganizationSalesforceObject.organization_id == target_id)
        .count()
        == 0
    )


def test_idempotency_double_call(db_session):
    _make_master_schema(db_session)
    target_id = "00000000-0000-4000-a000-aaaaaaaa4444"
    _make_org(db_session, target_id, "Target Idempotent")

    first = bootstrap_sf_mapping_schema_for_transfer(db_session, target_id)
    db_session.commit()
    assert first["bootstrapped"] is True
    field_count_after_first = (
        db_session.query(OrganizationSalesforceField)
        .filter(OrganizationSalesforceField.organization_id == target_id)
        .count()
    )

    second = bootstrap_sf_mapping_schema_for_transfer(db_session, target_id)
    db_session.commit()
    assert second == {"bootstrapped": False, "reason": "already_has_schema"}

    field_count_after_second = (
        db_session.query(OrganizationSalesforceField)
        .filter(OrganizationSalesforceField.organization_id == target_id)
        .count()
    )
    assert field_count_after_first == field_count_after_second
