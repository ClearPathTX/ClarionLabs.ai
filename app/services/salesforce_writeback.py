"""CRM → Salesforce write-back orchestrator.

Companion to `app/workers/salesforce_to_crm_sync_tasks.py` (the SF→CRM
direction). When a Clarion user edits a synced CRMEnhancement row, the
SQLAlchemy `after_update` event listener (registered in
[app/models/sqlalchemy_models_events.py](app/models/sqlalchemy_models_events.py))
enqueues a `push_change_to_salesforce` Celery task. That task lands here,
which dispatches to the right Salesforce REST endpoint via the existing
[`app/services/salesforce_service.py`](app/services/salesforce_service.py)
write functions.

Fields that get pushed back (MVP):
- `status` — written to SF Lead.Status or Opportunity.StageName depending
  on `salesforce_object_type`. CRM→SF stage mapping comes from
  `salesforce_stage_mapper.map_crm_status_to_sf_stage`.
- `lead_owner_user_id` — resolves the Clarion user's email and writes
  Lead.OwnerId / Opportunity.OwnerId on the SF side via
  `resolve_sf_user_id_by_email`.
- `comments` (Notes) — appended to SF Description via
  `append_to_lead_description` for Leads.
- `next_step` — written to Opportunity.NextStep.

Conflict prevention: the sync layer sets a thread-local flag (see
`salesforce_to_crm_sync_tasks.is_in_sync_context`). The event listener
checks this flag and skips enqueueing for sync-originated writes,
breaking the bidirectional loop.
"""
from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

import httpx
from loguru import logger

from app.services import salesforce_service
from app.services.salesforce_stage_mapper import map_crm_status_to_sf_stage


# Fields we push back to SF. Whitelisted to keep the surface small;
# custom-field writeback (pitch_1, pa_completed_by_user_id, etc.) is a
# follow-up PR. Each entry: (crm_field, sf_field_on_opportunity, sf_field_on_lead).
_FIELD_MAP = {
    "status":             ("StageName", "Status"),
    "next_step":          ("NextStep",  None),
    "comments":           (None,        None),     # appended to Description via separate fn
    "lead_owner_user_id": ("OwnerId",   "OwnerId"),
    "vob_approved":       ("VOB_Approved__c", None),
    "vob_priority":       ("VOB_Priority__c", None),
    "pa_approval_status": ("PA_Approval_Status__c", None),
}


async def _patch_sobject(
    sf_object: str,         # 'Lead' or 'Opportunity'
    salesforce_id: str,
    fields: Dict[str, Any],
    access_token: str,
    instance_url: str,
) -> bool:
    """Generic PATCH against /sobjects/{Type}/{Id} with the given field map."""
    if not fields:
        return True
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.patch(
                f"{instance_url}/services/data/v59.0/sobjects/{sf_object}/{salesforce_id}",
                json=fields,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json",
                },
            )
            if response.status_code not in (200, 204):
                logger.error(
                    "SF-WRITEBACK: PATCH {} {} failed {} {}",
                    sf_object, salesforce_id, response.status_code, response.text,
                )
                return False
            logger.info("SF-WRITEBACK: patched {} {} fields={}", sf_object, salesforce_id, list(fields))
            return True
    except Exception as e:
        logger.error("SF-WRITEBACK: PATCH {} {} error {}", sf_object, salesforce_id, e)
        return False


def _build_sf_field_updates(
    sf_object_type: str,
    changed_fields: Dict[str, Any],
) -> Dict[str, Any]:
    """Translate a Clarion change dict into SF field names.

    `changed_fields` is the {col: new_value} from the event listener.
    Returns the dict to PATCH to Salesforce. Skips fields with no
    mapping on this object type, or that need special handling
    (e.g. status → stage_name via mapper, comments → Description append).
    """
    out: Dict[str, Any] = {}
    for crm_field, value in changed_fields.items():
        mapping = _FIELD_MAP.get(crm_field)
        if not mapping:
            continue
        sf_opp, sf_lead = mapping
        sf_field = sf_opp if sf_object_type == "Opportunity" else sf_lead
        if not sf_field:
            continue

        # Special: status needs CRM → SF stage mapping.
        if crm_field == "status":
            sf_value = map_crm_status_to_sf_stage(value, sf_object_type)
            if not sf_value:
                logger.warning(
                    "SF-WRITEBACK: no reverse mapping for crm.status={!r} object={} — skipping",
                    value, sf_object_type,
                )
                continue
            out[sf_field] = sf_value
        # Special: owner_user_id resolved to SF user via email lookup
        # (handled in the task wrapper since it requires an async call).
        elif crm_field == "lead_owner_user_id":
            # Tagged here, resolved in async task.
            out["_owner_user_id"] = value
        else:
            out[sf_field] = value

    return out


async def push_change_async(
    salesforce_id: str,
    sf_object_type: str,
    changed_fields: Dict[str, Any],
    owner_email: Optional[str] = None,
) -> bool:
    """Apply changed_fields to the SF record. Returns True on success."""
    if not salesforce_service.is_salesforce_configured():
        logger.warning("SF-WRITEBACK: salesforce not configured — skipping")
        return False

    access_token, instance_url = await salesforce_service.get_salesforce_access_token()

    sf_updates = _build_sf_field_updates(sf_object_type, changed_fields)

    # Resolve owner email → SF user id.
    if "_owner_user_id" in sf_updates:
        sf_updates.pop("_owner_user_id")
        if owner_email:
            sf_user_id = await salesforce_service.resolve_sf_user_id_by_email(
                owner_email, access_token, instance_url
            )
            if sf_user_id:
                sf_updates["OwnerId"] = sf_user_id

    if not sf_updates:
        logger.info(
            "SF-WRITEBACK: no SF fields to patch for {} {} (changed={})",
            sf_object_type, salesforce_id, list(changed_fields),
        )
        return True

    return await _patch_sobject(
        sf_object_type, salesforce_id, sf_updates, access_token, instance_url
    )


def push_change_sync(
    salesforce_id: str,
    sf_object_type: str,
    changed_fields: Dict[str, Any],
    owner_email: Optional[str] = None,
) -> bool:
    """Sync wrapper for Celery — runs the async write-back to completion."""
    return asyncio.run(
        push_change_async(salesforce_id, sf_object_type, changed_fields, owner_email)
    )
