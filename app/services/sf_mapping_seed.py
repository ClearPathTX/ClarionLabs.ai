"""Seeding for organization_pipeline_stages.

The 5 predefined buckets (new → pending_vob → viable_vob → pitched → admitted)
are seeded lazily on first read/write per (org, object_scope). This avoids a
backfill migration for existing orgs and keeps customers untouched until they
opt in to the bucket-management UI.
"""

from typing import List

from loguru import logger
from sqlalchemy.orm import Session

from app.constants.salesforce_mapping import STANDARD_STAGES
from app.models.sqlalchemy_models import OrganizationPipelineStage


VALID_OBJECT_SCOPES = {"Lead", "Opportunity"}

# The 5 predefined stages, in funnel order. Each row's parent is the
# previous one; the root (new) has parent_stage_key=NULL.
PREDEFINED_STAGE_KEYS_IN_ORDER: List[str] = [
    "new",
    "pending_vob",
    "viable_vob",
    "pitched",
    "admitted",
]


def ensure_pipeline_stages_seeded(
    db: Session,
    org_id: str,
    object_scope: str,
) -> None:
    """Seed the 5 predefined stages for an org+scope if no rows exist yet.

    Idempotent — safe to call on every read. Does not commit; the caller
    decides transaction boundaries.
    """
    if object_scope not in VALID_OBJECT_SCOPES:
        raise ValueError(f"object_scope must be one of {VALID_OBJECT_SCOPES}")

    existing = db.query(OrganizationPipelineStage.id).filter(
        OrganizationPipelineStage.organization_id == org_id,
        OrganizationPipelineStage.object_scope == object_scope,
    ).first()

    if existing:
        return

    logger.info(
        f"Seeding predefined pipeline stages for org={org_id} scope={object_scope}"
    )

    prev_key = None
    for idx, key in enumerate(PREDEFINED_STAGE_KEYS_IN_ORDER):
        meta = STANDARD_STAGES[key]
        row = OrganizationPipelineStage(
            organization_id=org_id,
            object_scope=object_scope,
            stage_key=key,
            label=meta["label"],
            color=meta["color"],
            description=meta.get("description"),
            is_predefined=True,
            is_enabled=True,
            display_order=meta["order"],
            is_funnel_stage=True,
            parent_stage_key=prev_key,
        )
        db.add(row)
        prev_key = key

    db.flush()
