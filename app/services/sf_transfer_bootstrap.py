"""
Bootstrap Salesforce mapping schema for transfer-only orgs.

When a platform admin enables ``Organization.settings.sf_lead_transfer`` for an
org that has never connected its own Salesforce, the mapping wizard has no
``OrganizationSalesforceObject`` / ``OrganizationSalesforceField`` rows to
render against (those rows are populated only by CPTS's OAuth-driven discovery
task). This module clones the schema rows from the ClearPath master org so the
wizard works for transfer-only orgs.

The C-1 guard short-circuits when the target already has schema rows, so
hybrid tenants (own SF + receiving transfers) are unaffected.

For fields whose master row was mapped to a concept in
``_LEAD_SOURCE_FILTERED_CONCEPTS``, ``picklist_values`` is set to NULL on the
clone so the existing transfer-aware filter in
``app/routes/salesforce_mapping_api.py`` is the only path lead-source values
can reach the wizard's picklist.
"""

from typing import Iterable

from loguru import logger
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import (
    OrganizationSalesforceField,
    OrganizationSalesforceObject,
)
from app.services.org_resolver import CLEARPATH_ORG_ID

# Mirrors _LEAD_SOURCE_FILTERED_CONCEPTS in app/routes/salesforce_mapping_api.py.
# Kept local to avoid a service → route import. If the route's set ever grows,
# update this set in lockstep.
_LEAD_SOURCE_FILTERED_CONCEPTS = {"lead_source"}

# Objects we clone from master. Lead is the only one the transfer worker
# writes to, but Opportunity is included so the wizard's Lead+Opportunity
# field view renders without an empty Opportunity panel.
_BOOTSTRAP_OBJECTS = ("Lead", "Opportunity")

# Columns deliberately NOT copied.
_OBJECT_SKIP_COLS = {"id", "organization_id", "discovered_at", "updated_at"}
# Field skip list also excludes user-curated mapping columns — the tenant maps
# from a clean slate, not inheriting master's choices.
_FIELD_SKIP_COLS = {
    "id",
    "organization_id",
    "object_id",
    "discovered_at",
    "updated_at",
    "mapped_to_standard",
    "is_auto_mapped",
    "mapping_confidence",
}


def bootstrap_sf_mapping_schema_for_transfer(
    db: Session, target_org_id: str
) -> dict:
    """Clone SF object + field schema rows from the ClearPath master org to
    ``target_org_id`` IFF the target has no such rows yet.

    Idempotent — running twice on the same org is a no-op. The caller is
    responsible for committing the session.

    Returns a dict with counts and a status reason for logging / audit / API
    response payload.
    """
    existing_count = (
        db.query(OrganizationSalesforceObject)
        .filter(OrganizationSalesforceObject.organization_id == target_org_id)
        .count()
    )
    if existing_count > 0:
        logger.info(
            f"[SF-TRANSFER-BOOTSTRAP] org {target_org_id} already has "
            f"{existing_count} SF object rows; skipping bootstrap"
        )
        return {"bootstrapped": False, "reason": "already_has_schema"}

    master_objects = (
        db.query(OrganizationSalesforceObject)
        .filter(
            OrganizationSalesforceObject.organization_id == CLEARPATH_ORG_ID,
            OrganizationSalesforceObject.object_api_name.in_(_BOOTSTRAP_OBJECTS),
        )
        .all()
    )
    if not master_objects:
        logger.error(
            f"[SF-TRANSFER-BOOTSTRAP] master org {CLEARPATH_ORG_ID} has no "
            f"SF objects for {_BOOTSTRAP_OBJECTS}; cannot bootstrap target "
            f"{target_org_id}"
        )
        return {"bootstrapped": False, "reason": "master_missing_schema"}

    objects_cloned = 0
    fields_cloned = 0
    picklists_nulled = 0

    for master_obj in master_objects:
        new_obj = _clone_row(
            master_obj,
            OrganizationSalesforceObject,
            skip=_OBJECT_SKIP_COLS,
            overrides={"organization_id": target_org_id},
        )
        db.add(new_obj)
        db.flush()  # need new_obj.id for child field rows
        objects_cloned += 1

        master_fields = (
            db.query(OrganizationSalesforceField)
            .filter(
                OrganizationSalesforceField.organization_id == CLEARPATH_ORG_ID,
                OrganizationSalesforceField.object_id == master_obj.id,
            )
            .all()
        )
        for master_field in master_fields:
            new_field = _clone_row(
                master_field,
                OrganizationSalesforceField,
                skip=_FIELD_SKIP_COLS,
                overrides={
                    "organization_id": target_org_id,
                    "object_id": new_obj.id,
                },
            )
            # The transfer filter is the sole source of lead-source values for
            # the cloned tenant — clear declared picklist so it can't leak the
            # master org's full LeadSource catalog.
            if master_field.mapped_to_standard in _LEAD_SOURCE_FILTERED_CONCEPTS:
                new_field.picklist_values = None
                picklists_nulled += 1
            db.add(new_field)
            fields_cloned += 1

    logger.info(
        f"[SF-TRANSFER-BOOTSTRAP] org {target_org_id}: cloned "
        f"{objects_cloned} objects, {fields_cloned} fields, "
        f"nulled {picklists_nulled} lead-source picklists from master"
    )
    return {
        "bootstrapped": True,
        "objects_cloned": objects_cloned,
        "fields_cloned": fields_cloned,
        "picklists_nulled": picklists_nulled,
    }


def _clone_row(source, model_cls, skip: Iterable[str], overrides: dict):
    """Build a new instance of ``model_cls`` copying columns from ``source``
    except those in ``skip``, then apply ``overrides``."""
    kwargs = {
        col.name: getattr(source, col.name)
        for col in model_cls.__table__.columns
        if col.name not in skip
    }
    kwargs.update(overrides)
    return model_cls(**kwargs)
