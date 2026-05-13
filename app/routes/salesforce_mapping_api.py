"""
Salesforce Field & Stage Mapping API Routes

Endpoints for mapping org-specific Salesforce fields and picklist values
to ClarionLabs standard data model. This enables cross-enrichment (phone
matching, stage resolution) to work correctly for any Salesforce org
regardless of how their fields and picklists are configured.
"""

from datetime import datetime, timezone
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, field_validator
from loguru import logger
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import and_, text

from app.db.session import get_db, activate_rls
from app.models.sqlalchemy_models import (
    User,
    Organization,
    OrganizationMember,
    OrganizationPipelineStage,
    OrganizationSalesforceObject,
    OrganizationSalesforceField,
    OrganizationStageMapping,
    OrganizationLeadSourceMapping,
    OrganizationLeadSourceCampaignMapping,
    GoogleAdsCampaign,
    MetaAdsCampaign,
)
from app.services.sf_mapping_seed import (
    ensure_pipeline_stages_seeded,
    VALID_OBJECT_SCOPES,
)
from app.core.saas_security import get_current_saas_user
from app.services.audit_service import log_audit, ACTION_UPDATE
from app.constants.salesforce_mapping import (
    STANDARD_FIELD_CONCEPTS,
    REQUIRED_FIELD_CONCEPTS,
    ALL_FIELD_CONCEPTS,
    STANDARD_STAGES,
    ALL_STANDARD_STAGES,
    STANDARD_LEAD_SOURCE_GROUPS,
)


def _get_user_org_id(user_id: int, db: Session) -> str:
    """Get the primary organization_id for a user via OrganizationMember.

    Also activates RLS on the db session so subsequent queries on
    tenant-isolated tables return the correct rows.
    """
    member = db.query(OrganizationMember).filter(
        OrganizationMember.user_id == user_id,
        OrganizationMember.status == 'active'
    ).first()
    if not member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No organization membership found"
        )
    _activate_rls_for_sf(db, member.organization_id)
    return member.organization_id


def _activate_rls_for_sf(db: Session, org_id: str):
    """Activate RLS and set both config vars needed for SF tables.

    CPTS-created SF tables use 'app.organization_id' in their RLS policies,
    while our activate_rls() sets 'app.current_org_id'. Set both.
    """
    activate_rls(db, org_id)
    db.execute(text("SELECT set_config('app.organization_id', :org_id, true)"), {"org_id": str(org_id)})


router = APIRouter(prefix="/saas/salesforce-mapping", tags=["Salesforce Mapping"])


# Concept → (synced table, top-level standard column).
# When the field mapped to the concept is a *custom* SF field, the data lives
# in the table's `custom_fields` JSONB instead — see _resolve_concept_data_source.
_CONCEPT_TABLE_MAP = {
    "lead_status":     ("organization_salesforce_leads",          "status"),
    "lead_source":     ("organization_salesforce_leads",          "lead_source"),
    "opp_stage":       ("organization_salesforce_opportunities",  "stage_name"),
    "opp_lead_source": ("organization_salesforce_opportunities",  "lead_source"),
}

# Concepts subject to the cross-org SF-Lead-Transfer allowlist filter. The
# transfer worker (meta_lead_transfer_tasks) only copies Lead rows, so only
# Lead-side lead_source can carry drift from another org — opp_lead_source
# is filled exclusively from the org's own Opportunity sync.
_LEAD_SOURCE_FILTERED_CONCEPTS = {"lead_source"}

# Tables on which the per-org `source_lead_sources` allowlist applies in the
# wizard. Mirrors _LEAD_SOURCE_FILTERED_CONCEPTS — the transfer worker only
# deposits rows into organization_salesforce_leads, so that's the only table
# where allowlist filtering is meaningful.
_PER_ORG_ALLOWLIST_TABLES = {
    "organization_salesforce_leads",
}

# Subset of _PER_ORG_ALLOWLIST_TABLES that carry a source_salesforce_id
# discriminator distinguishing native rows (NULL) from rows copied in by
# meta_lead_transfer_tasks (NOT NULL).
_TRANSFER_DISCRIMINATOR_TABLES = {"organization_salesforce_leads"}


def _get_transfer_allowed_lead_sources(db: Session, org_id: str) -> List[str]:
    """Return Organization.settings.sf_lead_transfer.source_lead_sources for
    this org, or [] if no transfer config. The transfer worker only copies
    leads whose lead_source is in this list, so any *other* lead_source value
    seen on a transferred row is drift and shouldn't surface in the tenant's
    mapping wizard."""
    raw = db.execute(
        text(
            "SELECT settings -> 'sf_lead_transfer' -> 'source_lead_sources' "
            "FROM organizations WHERE id = :org_id"
        ),
        {"org_id": str(org_id)},
    ).scalar()
    if not isinstance(raw, list):
        return []
    return [str(s) for s in raw if s]


def _value_passes_transfer_filter(
    value: str, has_native_row: bool, allowed_sources: List[str]
) -> bool:
    """Allow values that exist on at least one native (non-transferred) row,
    or values explicitly configured as transfer sources for this org. Values
    seen ONLY on transferred rows that aren't in the allowlist are dropped."""
    if has_native_row or not allowed_sources:
        return True
    return value in allowed_sources


def _resolve_concept_data_source(field: OrganizationSalesforceField) -> Optional[tuple[str, str]]:
    """Return ``(table_name, sql_expr)`` to SELECT distinct values for the field's
    mapped concept, or None if the concept isn't one we merge from synced rows.

    For standard SF fields we read the dedicated top-level column (e.g.
    ``leads.lead_source``). For custom fields we read the JSONB
    ``custom_fields ->> '<field_api_name>'`` — that's how the CPTS sync writes
    them. The two sources are mutually exclusive on any given field.
    """
    concept = field.mapped_to_standard
    if not concept or concept not in _CONCEPT_TABLE_MAP:
        return None
    table, std_column = _CONCEPT_TABLE_MAP[concept]
    if field.is_custom:
        # Quote the field_api_name as a JSON path key. Per SF, field_api_name
        # is alphanumeric+underscore (and __c suffix), so it's safe to embed,
        # but escape any single-quotes defensively.
        safe_key = (field.field_api_name or "").replace("'", "''")
        return table, f"NULLIF(custom_fields ->> '{safe_key}', '')"
    return table, std_column


def _picklist_values_for_field(
    db: Session,
    org_id: str,
    field: OrganizationSalesforceField,
) -> set[str]:
    """Return the set of source values usable on this field — declared
    picklist values (from describe metadata) merged with values present in
    actual synced data. Mirrors the merge logic in GET /picklist-values so
    the migration matches what the wizard would have shown the user."""
    seen: set[str] = set()

    raw = field.picklist_values
    if isinstance(raw, str):
        import json as _json
        try:
            raw = _json.loads(raw)
        except (ValueError, TypeError):
            raw = None
    if isinstance(raw, list):
        for pv in raw:
            val = (
                pv.get("value") if isinstance(pv, dict)
                else pv if isinstance(pv, str)
                else None
            )
            if val:
                seen.add(val)

    # Merge in values present in the synced table (custom fields included)
    source = _resolve_concept_data_source(field)
    if source is not None:
        table, expr = source
        try:
            allowed_sources: List[str] = []
            if (
                field.mapped_to_standard in _LEAD_SOURCE_FILTERED_CONCEPTS
                and table in _PER_ORG_ALLOWLIST_TABLES
            ):
                allowed_sources = _get_transfer_allowed_lead_sources(db, str(org_id))

            if allowed_sources:
                if table in _TRANSFER_DISCRIMINATOR_TABLES:
                    rows = db.execute(
                        text(
                            f"SELECT {expr} AS value, "
                            f"BOOL_OR(source_salesforce_id IS NULL) AS has_native "
                            f"FROM {table} "
                            f"WHERE organization_id = :org_id AND {expr} IS NOT NULL "
                            f"GROUP BY {expr}"
                        ),
                        {"org_id": str(org_id)},
                    ).fetchall()
                    pairs = [(r[0], bool(r[1])) for r in rows]
                else:
                    # No source_salesforce_id column on this table → can't tell
                    # native from drift. Filter degrades to allowlist-only.
                    rows = db.execute(
                        text(f"SELECT DISTINCT {expr} FROM {table} WHERE organization_id = :org_id AND {expr} IS NOT NULL"),
                        {"org_id": str(org_id)},
                    ).fetchall()
                    pairs = [(r[0], False) for r in rows]
                for value, has_native in pairs:
                    if value and _value_passes_transfer_filter(value, has_native, allowed_sources):
                        seen.add(value)
            else:
                rows = db.execute(
                    text(
                        f"SELECT DISTINCT {expr} FROM {table} "
                        f"WHERE organization_id = :org_id AND {expr} IS NOT NULL"
                    ),
                    {"org_id": str(org_id)},
                ).fetchall()
                for r in rows:
                    if r[0]:
                        seen.add(r[0])
        except Exception as e:
            logger.warning(
                f"[SF-MAPPING] Could not query {table} for picklist values "
                f"during migration: {e}"
            )
    return seen


def _migrate_value_mappings_on_field_change(
    db: Session,
    org_id: str,
    old_field: OrganizationSalesforceField,
    new_field: OrganizationSalesforceField,
) -> dict:
    """When a concept's underlying field changes, copy any value-level
    mappings (stage mappings + lead-source mappings) from the old field to
    the new one. Skips values that don't exist on the new field's picklist
    or actual data, since they could never fire there. Soft-deletes the
    old rows (`is_active=False`) so historical queries can still resolve
    them but new attribution queries ignore them.

    Idempotent: skips inserts that would duplicate an existing row on the
    new field (matched by source_value).

    Returns a small report dict for logging.
    """
    if old_field.id == new_field.id:
        return {"copied_stage": 0, "copied_source": 0, "skipped": 0}

    new_values = _picklist_values_for_field(db, org_id, new_field)
    report = {"copied_stage": 0, "copied_source": 0, "skipped": 0}

    # ---- organization_stage_mappings ----
    existing_new_keys = {
        r[0] for r in db.execute(text(
            "SELECT source_value FROM organization_stage_mappings "
            "WHERE organization_id = :o AND source_field_id = :fid"
        ), {"o": org_id, "fid": new_field.id}).fetchall()
    }
    old_stage_rows = db.query(OrganizationStageMapping).filter(
        OrganizationStageMapping.organization_id == org_id,
        OrganizationStageMapping.source_field_id == old_field.id,
        OrganizationStageMapping.is_active == True,  # noqa: E712
    ).all()
    for row in old_stage_rows:
        if row.source_value not in new_values:
            report["skipped"] += 1
            continue
        if row.source_value in existing_new_keys:
            continue
        db.add(OrganizationStageMapping(
            organization_id=org_id,
            source_field_id=new_field.id,
            source_value=row.source_value,
            standard_stage=row.standard_stage,
            display_order=row.display_order,
            is_active=True,
        ))
        existing_new_keys.add(row.source_value)
        report["copied_stage"] += 1
    # Soft-delete old rows so attribution queries stop using them
    if old_stage_rows:
        for row in old_stage_rows:
            row.is_active = False
            row.updated_at = datetime.now(timezone.utc)

    # ---- organization_lead_source_mappings ----
    existing_new_keys = {
        r[0] for r in db.execute(text(
            "SELECT source_value FROM organization_lead_source_mappings "
            "WHERE organization_id = :o AND source_field_id = :fid"
        ), {"o": org_id, "fid": new_field.id}).fetchall()
    }
    old_source_rows = db.query(OrganizationLeadSourceMapping).filter(
        OrganizationLeadSourceMapping.organization_id == org_id,
        OrganizationLeadSourceMapping.source_field_id == old_field.id,
        OrganizationLeadSourceMapping.is_active == True,  # noqa: E712
    ).all()
    for row in old_source_rows:
        if row.source_value not in new_values:
            report["skipped"] += 1
            continue
        if row.source_value in existing_new_keys:
            continue
        db.add(OrganizationLeadSourceMapping(
            organization_id=org_id,
            source_field_id=new_field.id,
            source_value=row.source_value,
            group_name=row.group_name,
            group_label=row.group_label,
            is_default_group=row.is_default_group,
            display_order=row.display_order,
            is_active=True,
        ))
        existing_new_keys.add(row.source_value)
        report["copied_source"] += 1
    if old_source_rows:
        for row in old_source_rows:
            row.is_active = False
            row.updated_at = datetime.now(timezone.utc)

    return report


# =============================================================================
# Pydantic Schemas
# =============================================================================

class StandardConceptOut(BaseModel):
    key: str
    label: str
    description: str
    required: bool
    expected_field_types: List[str]
    category: str
    object_scope: Optional[str] = None


class SalesforceFieldOut(BaseModel):
    id: int
    field_api_name: str
    field_label: Optional[str] = None
    field_type: Optional[str] = None
    field_length: Optional[int] = None
    is_custom: bool = False
    is_required: bool = False
    picklist_values: Optional[list] = None
    mapped_to_standard: Optional[str] = None
    is_auto_mapped: bool = False
    mapping_confidence: Optional[float] = None
    object_api_name: Optional[str] = None  # parent SF object — used by the UI to group fields per concept's object_scope

    class Config:
        from_attributes = True

    @classmethod
    def model_validate(cls, obj, **kwargs):
        """Handle picklist_values stored as JSON string (TEXT) vs native list (JSONB)."""
        if hasattr(obj, "picklist_values") and isinstance(obj.picklist_values, str):
            import json as _json
            try:
                obj.__dict__["picklist_values"] = _json.loads(obj.picklist_values)
            except (ValueError, TypeError):
                obj.__dict__["picklist_values"] = None
        return super().model_validate(obj, **kwargs)


class CurrentMappingOut(BaseModel):
    concept: str
    field_id: int
    field_api_name: str
    field_label: Optional[str] = None
    is_auto_mapped: bool = False
    mapping_confidence: Optional[float] = None


class FieldsResponse(BaseModel):
    object_name: str
    fields: List[SalesforceFieldOut]
    standard_concepts: List[StandardConceptOut]
    current_mappings: List[CurrentMappingOut]
    mapping_complete: bool
    missing_required: List[str]


class FieldMappingItem(BaseModel):
    field_id: int
    mapped_to_standard: str

    @field_validator('mapped_to_standard')
    @classmethod
    def validate_concept(cls, v):
        if v not in ALL_FIELD_CONCEPTS:
            raise ValueError(f"Invalid standard concept: {v}. Must be one of: {', '.join(sorted(ALL_FIELD_CONCEPTS))}")
        return v


class SaveFieldMappingsRequest(BaseModel):
    mappings: List[FieldMappingItem]
    same_as_phone: bool = False


class PicklistValueOut(BaseModel):
    value: str
    label: Optional[str] = None
    is_active: bool = True
    mapped_to: Optional[str] = None


class PicklistValuesResponse(BaseModel):
    field_id: int
    field_api_name: str
    field_label: Optional[str] = None
    values: List[PicklistValueOut]
    standard_stages: dict


class StageMappingItem(BaseModel):
    source_value: str
    standard_stage: str

    @field_validator('standard_stage')
    @classmethod
    def validate_stage(cls, v):
        # Per-org validation against organization_pipeline_stages happens in
        # the route handler now (orgs can define custom buckets). This base
        # validator just enforces the value is non-empty and slug-shaped.
        if not v or not v.strip():
            raise ValueError("standard_stage cannot be empty")
        return v.strip()


class SaveStageMappingsRequest(BaseModel):
    source_field_id: int
    mappings: List[StageMappingItem]


class MappingStatusResponse(BaseModel):
    field_mapping_complete: bool
    stage_mapping_complete: bool
    completed_at: Optional[datetime] = None
    missing_required_fields: List[str]
    total_picklist_values: int
    mapped_picklist_values: int
    has_opportunity_object: bool = False
    opp_stage_field_id: Optional[int] = None
    opp_stage_mapping_complete: bool = True
    opp_total_picklist_values: int = 0
    opp_mapped_picklist_values: int = 0
    lead_source_mapping_complete: bool = True
    lead_source_total_values: int = 0
    lead_source_mapped_values: int = 0


# =============================================================================
# Endpoints
# =============================================================================

@router.get("/fields", response_model=FieldsResponse)
async def get_salesforce_fields(
    object_name: str = "Lead",
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """
    Return all discovered SF fields for mapping UI.

    `object_name` accepts a single object (``Lead``) or a comma-separated list
    (``Lead,Opportunity``). When multiple objects are requested, fields from
    all of them are returned with ``object_api_name`` set so the UI can group
    them per concept's ``object_scope``. Standard concepts are filtered to
    those whose ``object_scope`` is in the requested set.
    """
    org_id = _get_user_org_id(current_user.id, db)

    requested_objects = [n.strip() for n in object_name.split(",") if n.strip()]
    if not requested_objects:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="object_name must specify at least one Salesforce object",
        )

    sf_objects = db.query(OrganizationSalesforceObject).filter(
        OrganizationSalesforceObject.organization_id == org_id,
        OrganizationSalesforceObject.object_api_name.in_(requested_objects),
    ).all()
    found = {o.object_api_name: o for o in sf_objects}

    missing = [n for n in requested_objects if n not in found]
    if missing:
        # Only error if NONE of the requested objects exist — discovery may
        # have run for some but not others (e.g. tenant has no Opportunity).
        if len(missing) == len(requested_objects):
            logger.warning(f"[SF-MAPPING] No SF objects in {requested_objects!r} for org_id={org_id}")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Salesforce objects {missing} not found. Has Salesforce field discovery completed?",
            )
        logger.info(f"[SF-MAPPING] org_id={org_id} missing SF objects {missing}; returning fields for {list(found)}")

    # Get all fields across the resolved objects
    object_ids = [o.id for o in sf_objects]
    fields = db.query(OrganizationSalesforceField).filter(
        OrganizationSalesforceField.organization_id == org_id,
        OrganizationSalesforceField.object_id.in_(object_ids),
    ).order_by(
        OrganizationSalesforceField.is_custom,  # standard fields first
        OrganizationSalesforceField.field_label,
    ).all()

    obj_id_to_name = {o.id: o.object_api_name for o in sf_objects}

    # Build current mappings list
    current_mappings = []
    mapped_concepts = set()
    for f in fields:
        if f.mapped_to_standard and f.mapped_to_standard in ALL_FIELD_CONCEPTS:
            current_mappings.append(CurrentMappingOut(
                concept=f.mapped_to_standard,
                field_id=f.id,
                field_api_name=f.field_api_name,
                field_label=f.field_label,
                is_auto_mapped=f.is_auto_mapped or False,
                mapping_confidence=f.mapping_confidence,
            ))
            mapped_concepts.add(f.mapped_to_standard)

    # Concepts in scope = those whose object_scope matches a requested object.
    # Concepts without a scope default to Lead (caller_phone).
    requested_set = set(requested_objects)
    def _concept_in_scope(_key: str, defn: dict) -> bool:
        scope = defn.get("object_scope") or "Lead"
        return scope in requested_set

    concepts = [
        StandardConceptOut(
            key=k,
            **{kk: vv for kk, vv in v.items() if kk != "required"},
            required=v["required"],
        )
        for k, v in STANDARD_FIELD_CONCEPTS.items()
        if _concept_in_scope(k, v)
    ]

    # Required concepts in scope only — don't flag opp_* missing if Opportunity
    # wasn't requested (or doesn't exist).
    required_in_scope = {c.key for c in concepts if c.required}
    missing_required = [c for c in required_in_scope if c not in mapped_concepts]

    field_dtos: List[SalesforceFieldOut] = []
    for f in fields:
        dto = SalesforceFieldOut.model_validate(f)
        dto.object_api_name = obj_id_to_name.get(f.object_id)
        field_dtos.append(dto)

    return FieldsResponse(
        object_name=object_name,
        fields=field_dtos,
        standard_concepts=concepts,
        current_mappings=current_mappings,
        mapping_complete=len(missing_required) == 0,
        missing_required=missing_required,
    )


@router.put("/field-mappings")
async def save_field_mappings(
    request: SaveFieldMappingsRequest,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """
    Save user's field → standard concept mappings.
    Updates organization_salesforce_fields.mapped_to_standard.
    """
    org_id = _get_user_org_id(current_user.id, db)

    # Validate no duplicate concepts
    concepts_in_request = [m.mapped_to_standard for m in request.mappings]
    if len(concepts_in_request) != len(set(concepts_in_request)):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Duplicate standard concept in mappings. Each concept can only be mapped to one field."
        )

    # Validate all field_ids belong to this org
    field_ids = [m.field_id for m in request.mappings]
    fields = db.query(OrganizationSalesforceField).filter(
        OrganizationSalesforceField.organization_id == org_id,
        OrganizationSalesforceField.id.in_(field_ids),
    ).all()

    field_map = {f.id: f for f in fields}
    for m in request.mappings:
        if m.field_id not in field_map:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Field ID {m.field_id} not found for this organization."
            )

    # Handle same_as_phone: if caller_phone not separately mapped, map Phone field
    if request.same_as_phone:
        caller_phone_mapped = any(m.mapped_to_standard == "caller_phone" for m in request.mappings)
        if not caller_phone_mapped:
            # Find the standard Phone field for this org's Lead object
            phone_field = db.query(OrganizationSalesforceField).join(
                OrganizationSalesforceObject
            ).filter(
                OrganizationSalesforceField.organization_id == org_id,
                OrganizationSalesforceObject.object_api_name == "Lead",
                OrganizationSalesforceField.field_api_name == "Phone",
            ).first()
            if phone_field:
                field_ids.append(phone_field.id)
                field_map[phone_field.id] = phone_field
                request.mappings.append(FieldMappingItem(
                    field_id=phone_field.id,
                    mapped_to_standard="caller_phone",
                ))

    # Each concept should resolve to exactly one field. Clear any prior
    # mapping (auto or user-set) on a *different* field for every concept
    # in this request — otherwise an old auto-mapped row co-exists with the
    # user's new pick and downstream queries return both.
    concepts_being_set = {m.mapped_to_standard for m in request.mappings}
    new_field_ids_per_concept = {m.mapped_to_standard: m.field_id for m in request.mappings}

    # Track concept → old field so we can migrate value mappings after the
    # new field is applied. This is essential UX: when a user remaps
    # `lead_source` (or any value-mapping concept) from old → new field,
    # without auto-migration their previously-saved picklist value mappings
    # (Google Ads / Meta Ads / Affiliates / pipeline stages) become orphans
    # tied to the now-unmapped old field, and the synth report silently goes
    # to zero. See _migrate_value_mappings_on_field_change for the rules.
    concept_to_old_field: dict[str, OrganizationSalesforceField] = {}

    if concepts_being_set:
        conflicts = db.query(OrganizationSalesforceField).filter(
            OrganizationSalesforceField.organization_id == org_id,
            OrganizationSalesforceField.mapped_to_standard.in_(list(concepts_being_set)),
        ).all()
        for f in conflicts:
            if new_field_ids_per_concept.get(f.mapped_to_standard) != f.id:
                # Field is losing its concept — remember it for the migration.
                concept_to_old_field[f.mapped_to_standard] = f
                f.mapped_to_standard = None
                f.mapping_confidence = None
                f.is_auto_mapped = False

    # Also clear any user-set (non-auto) mappings on concepts NOT in this
    # request — the user removed them via the wizard. Auto-mapped fields on
    # concepts the user is omitting are left alone so onboarding defaults
    # remain in place when a section hasn't been touched yet.
    previously_user_mapped_other_concepts = db.query(OrganizationSalesforceField).filter(
        OrganizationSalesforceField.organization_id == org_id,
        OrganizationSalesforceField.mapped_to_standard.in_(list(ALL_FIELD_CONCEPTS)),
        OrganizationSalesforceField.is_auto_mapped == False,  # noqa: E712
        ~OrganizationSalesforceField.mapped_to_standard.in_(list(concepts_being_set)),
    ).all()
    for f in previously_user_mapped_other_concepts:
        f.mapped_to_standard = None
        f.mapping_confidence = None

    # Apply new mappings
    for m in request.mappings:
        field = field_map[m.field_id]
        field.mapped_to_standard = m.mapped_to_standard
        field.is_auto_mapped = False
        field.mapping_confidence = 1.0
        field.updated_at = datetime.now(timezone.utc)

    # Migrate value-level mappings (stage + lead source) from any old field
    # that just lost its concept to the new field that took its place.
    # Done in the same transaction so a partial migration can never persist.
    migration_summary: dict = {}
    for m in request.mappings:
        old_field = concept_to_old_field.get(m.mapped_to_standard)
        if old_field is None:
            continue
        new_field = field_map[m.field_id]
        report = _migrate_value_mappings_on_field_change(
            db, str(org_id), old_field, new_field
        )
        if any(report.values()):
            migration_summary[m.mapped_to_standard] = {
                "old_field_id": old_field.id,
                "new_field_id": new_field.id,
                **report,
            }

    log_audit(
        db, org_id, current_user.id, ACTION_UPDATE,
        resource_type="salesforce_mapping_fields",
        resource_id=None,
        changes={
            "concept_count": len(request.mappings),
            "concepts": [m.mapped_to_standard for m in request.mappings],
            "same_as_phone": request.same_as_phone,
            "value_mapping_migration": migration_summary or None,
        },
    )

    db.commit()

    if migration_summary:
        logger.info(
            f"[SF-MAPPING] Auto-migrated value mappings for org {org_id}: "
            f"{migration_summary}"
        )

    logger.info(
        f"Saved {len(request.mappings)} field mappings for org {org_id} "
        f"(same_as_phone={request.same_as_phone})"
    )

    return {
        "status": "ok",
        "mappings_saved": len(request.mappings),
        "value_mapping_migration": migration_summary or None,
    }


@router.get("/picklist-values", response_model=PicklistValuesResponse)
async def get_picklist_values(
    field_id: int,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """
    Return picklist values for a specific field, along with any existing stage mappings.
    Used after the user selects their lead_status field to populate the stage mapping UI.
    """
    org_id = _get_user_org_id(current_user.id, db)

    field = db.query(OrganizationSalesforceField).filter(
        OrganizationSalesforceField.organization_id == org_id,
        OrganizationSalesforceField.id == field_id,
    ).first()

    if not field:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Field ID {field_id} not found for this organization."
        )

    # Get existing stage mappings for this field
    existing_mappings = db.query(OrganizationStageMapping).filter(
        OrganizationStageMapping.organization_id == org_id,
        OrganizationStageMapping.source_field_id == field_id,
    ).all()
    mapping_lookup = {m.source_value: m.standard_stage for m in existing_mappings}

    # Resolve where this concept's data lives (synced table + column expression)
    # up-front so we can also use it to compute the cross-org-transfer allowlist
    # before walking declared SF picklist values.
    source = _resolve_concept_data_source(field)

    # Cross-org SF Lead Transfer filter context. When this org receives leads
    # from another org via meta_lead_transfer_tasks, the only legit Lead Source
    # values on its leads are (a) the source_lead_sources it picked in the
    # transfer config, or (b) values present on its own (native, non-transferred)
    # data rows. Everything else — declared SF picklist drift OR transferred
    # data drift — is hidden so the mapping wizard isn't drowned in the source
    # org's picklist.
    allowed_sources: List[str] = []
    allowed_set: set[str] = set()
    native_value_set: set[str] = set()
    filter_active = False
    if (
        field.mapped_to_standard in _LEAD_SOURCE_FILTERED_CONCEPTS
        and source is not None
        and source[0] in _PER_ORG_ALLOWLIST_TABLES
    ):
        allowed_sources = _get_transfer_allowed_lead_sources(db, str(org_id))
        if allowed_sources:
            allowed_set = set(allowed_sources)
            filter_active = True
            table, expr = source
            # Only tables with a transfer discriminator can identify "native"
            # rows. Today that's just organization_salesforce_leads — the only
            # table the transfer worker writes to.
            if table in _TRANSFER_DISCRIMINATOR_TABLES:
                try:
                    native_rows = db.execute(
                        text(
                            f"SELECT DISTINCT {expr} FROM {table} "
                            f"WHERE organization_id = :org_id "
                            f"AND {expr} IS NOT NULL "
                            f"AND source_salesforce_id IS NULL"
                        ),
                        {"org_id": str(org_id)},
                    ).fetchall()
                    native_value_set = {r[0] for r in native_rows if r[0]}
                except Exception as e:
                    logger.warning(
                        f"[SF-MAPPING] Could not query native values for "
                        f"{field.mapped_to_standard} (org={org_id}): {e}"
                    )

    def _is_value_allowed(val: str) -> bool:
        if not filter_active:
            return True
        return val in allowed_set or val in native_value_set

    # Parse picklist values from JSONB (may be a JSON string if stored as TEXT)
    raw_values = field.picklist_values or []
    if isinstance(raw_values, str):
        import json as _json
        try:
            raw_values = _json.loads(raw_values)
        except (ValueError, TypeError):
            raw_values = []
    values = []
    seen_values = set()
    for pv in raw_values:
        if isinstance(pv, dict):
            val = pv.get("value", "")
            label = pv.get("label", val)
            active = pv.get("active", True)
        else:
            val = str(pv)
            label = val
            active = True

        if not _is_value_allowed(val):
            logger.debug(
                f"[SF-MAPPING] Hiding declared picklist value '{val}' for "
                f"{field.mapped_to_standard} (org={org_id}, allowlist={allowed_sources})"
            )
            continue

        seen_values.add(val)
        values.append(PicklistValueOut(
            value=val,
            label=label,
            is_active=active,
            mapped_to=mapping_lookup.get(val),
        ))

    # Merge in values from actual data that aren't in picklist metadata.
    # SF describe doesn't return retired/hidden picklist values, but leads/opps
    # can still have those values. Without this, users can't map them.
    # Custom fields live in the synced table's `custom_fields` JSONB rather
    # than a top-level column — _resolve_concept_data_source handles both.
    if source is not None:
        table, expr = source
        try:
            data_rows = db.execute(
                text(f"SELECT DISTINCT {expr} FROM {table} WHERE organization_id = :org_id AND {expr} IS NOT NULL"),
                {"org_id": str(org_id)},
            ).fetchall()
            for row in data_rows:
                val = row[0]
                if not val or val in seen_values:
                    continue
                if not _is_value_allowed(val):
                    logger.debug(
                        f"[SF-MAPPING] Hiding transferred-only value '{val}' for "
                        f"{field.mapped_to_standard} (org={org_id}, allowlist={allowed_sources})"
                    )
                    continue
                seen_values.add(val)
                values.append(PicklistValueOut(
                    value=val,
                    label=val,
                    is_active=True,
                    mapped_to=mapping_lookup.get(val),
                ))
                logger.debug(f"[SF-MAPPING] Added data-only value '{val}' for {field.mapped_to_standard} (org={org_id})")
        except Exception as e:
            logger.warning(f"[SF-MAPPING] Could not query {table} for data values: {e}")

    # Build the stage dict for the UI — prefer the org's pipeline_stages
    # configuration (which includes any custom buckets they created) and
    # fall back to the predefined STANDARD_STAGES constants if the field
    # isn't tied to a known scope.
    scope = _scope_for_field(field)
    if scope is not None:
        ensure_pipeline_stages_seeded(db, str(org_id), scope)
        db.commit()
        rows = db.query(OrganizationPipelineStage).filter(
            OrganizationPipelineStage.organization_id == org_id,
            OrganizationPipelineStage.object_scope == scope,
            OrganizationPipelineStage.is_enabled == True,  # noqa: E712
        ).order_by(OrganizationPipelineStage.display_order.asc()).all()
        stages_out = {
            r.stage_key: {"label": r.label, "color": r.color, "order": r.display_order}
            for r in rows
        }
    else:
        stages_out = {
            k: {"label": v["label"], "color": v["color"], "order": v["order"]}
            for k, v in STANDARD_STAGES.items()
        }

    return PicklistValuesResponse(
        field_id=field.id,
        field_api_name=field.field_api_name,
        field_label=field.field_label,
        values=values,
        standard_stages=stages_out,
    )


@router.put("/stage-mappings")
async def save_stage_mappings(
    request: SaveStageMappingsRequest,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """
    Save stage value → standard stage mappings.
    Upserts organization_stage_mappings for the given field.
    """
    org_id = _get_user_org_id(current_user.id, db)

    # Validate field belongs to org
    field = db.query(OrganizationSalesforceField).filter(
        OrganizationSalesforceField.organization_id == org_id,
        OrganizationSalesforceField.id == request.source_field_id,
    ).first()

    if not field:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Field ID {request.source_field_id} not found for this organization."
        )

    # Derive object scope from the field's mapped concept and validate each
    # target standard_stage against the org's pipeline stages for that scope.
    scope = _scope_for_field(field)
    if scope is not None:
        ensure_pipeline_stages_seeded(db, str(org_id), scope)
        valid_keys = {
            row.stage_key for row in db.query(OrganizationPipelineStage.stage_key).filter(
                OrganizationPipelineStage.organization_id == org_id,
                OrganizationPipelineStage.object_scope == scope,
            ).all()
        }
        bad = [m.standard_stage for m in request.mappings if m.standard_stage not in valid_keys]
        if bad:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Unknown standard_stage(s) for {scope} pipeline: {sorted(set(bad))}. "
                    f"Valid keys: {sorted(valid_keys)}"
                ),
            )

    # Delete existing mappings for this field that are not in the new request
    new_values = {m.source_value for m in request.mappings}
    db.query(OrganizationStageMapping).filter(
        OrganizationStageMapping.organization_id == org_id,
        OrganizationStageMapping.source_field_id == request.source_field_id,
        ~OrganizationStageMapping.source_value.in_(list(new_values)) if new_values else True,
    ).delete(synchronize_session=False)

    # Upsert new mappings
    for i, m in enumerate(request.mappings):
        existing = db.query(OrganizationStageMapping).filter(
            OrganizationStageMapping.organization_id == org_id,
            OrganizationStageMapping.source_field_id == request.source_field_id,
            OrganizationStageMapping.source_value == m.source_value,
        ).first()

        if existing:
            existing.standard_stage = m.standard_stage
            existing.display_order = i
            existing.is_active = True
            existing.updated_at = datetime.now(timezone.utc)
        else:
            db.add(OrganizationStageMapping(
                organization_id=org_id,
                source_field_id=request.source_field_id,
                source_value=m.source_value,
                standard_stage=m.standard_stage,
                display_order=i,
                is_active=True,
            ))

    log_audit(
        db, org_id, current_user.id, ACTION_UPDATE,
        resource_type="salesforce_mapping_stages",
        resource_id=str(request.source_field_id),
        changes={
            "source_field_id": request.source_field_id,
            "source_field_api_name": field.field_api_name,
            "scope": scope,
            "mappings": [
                {"source_value": m.source_value, "standard_stage": m.standard_stage}
                for m in request.mappings
            ],
        },
    )

    db.commit()

    logger.info(
        f"Saved {len(request.mappings)} stage mappings for org {org_id}, "
        f"field {field.field_api_name}"
    )

    return {"status": "ok", "mappings_saved": len(request.mappings)}


@router.get("/status", response_model=MappingStatusResponse)
async def get_mapping_status(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """
    Return whether the org has completed the required field and stage mappings.
    """
    org_id = _get_user_org_id(current_user.id, db)

    # Check org completion timestamp
    org = db.query(Organization).filter(Organization.id == org_id).first()
    completed_at = org.sf_mapping_completed_at if org else None

    # Check field mappings
    mapped_fields = db.query(OrganizationSalesforceField).filter(
        OrganizationSalesforceField.organization_id == org_id,
        OrganizationSalesforceField.mapped_to_standard.in_(list(ALL_FIELD_CONCEPTS)),
    ).all()

    mapped_concepts = {f.mapped_to_standard for f in mapped_fields}
    missing_required = [c for c in REQUIRED_FIELD_CONCEPTS if c not in mapped_concepts]
    field_mapping_complete = len(missing_required) == 0

    # Check stage mappings — only required if lead_status is mapped
    stage_mapping_complete = True
    total_picklist = 0
    mapped_picklist = 0

    if "lead_status" in mapped_concepts:
        # Find the lead_status field
        lead_status_field = next((f for f in mapped_fields if f.mapped_to_standard == "lead_status"), None)
        if lead_status_field and lead_status_field.picklist_values:
            raw_values = lead_status_field.picklist_values or []
            total_picklist = len(raw_values)

            # Count mapped values
            mapped_picklist = db.query(OrganizationStageMapping).filter(
                OrganizationStageMapping.organization_id == org_id,
                OrganizationStageMapping.source_field_id == lead_status_field.id,
            ).count()

            # Stage mapping is complete if at least one mapping exists
            stage_mapping_complete = mapped_picklist > 0

    # Check opportunity object existence and opp stage mapping
    has_opp_object = False
    opp_stage_field = None
    opp_stage_complete = True
    opp_total = 0
    opp_mapped = 0

    opp_object = db.query(OrganizationSalesforceObject).filter(
        OrganizationSalesforceObject.organization_id == org_id,
        OrganizationSalesforceObject.object_api_name == "Opportunity",
    ).first()
    if opp_object:
        has_opp_object = True
        opp_stage_field = db.query(OrganizationSalesforceField).filter(
            OrganizationSalesforceField.organization_id == org_id,
            OrganizationSalesforceField.mapped_to_standard == "opp_stage",
        ).first()

        # Auto-map opp_stage to StageName if not yet mapped
        if not opp_stage_field:
            stage_name_field = db.query(OrganizationSalesforceField).filter(
                OrganizationSalesforceField.organization_id == org_id,
                OrganizationSalesforceField.object_id == opp_object.id,
                OrganizationSalesforceField.field_api_name == "StageName",
            ).first()
            if stage_name_field:
                stage_name_field.mapped_to_standard = "opp_stage"
                stage_name_field.is_auto_mapped = True
                db.commit()
                db.refresh(stage_name_field)
                opp_stage_field = stage_name_field
                logger.info(f"[SF-MAPPING] Auto-mapped opp_stage to StageName (field_id={stage_name_field.id}) for org_id={org_id}")

        if opp_stage_field and opp_stage_field.picklist_values:
            import json as _json
            raw = opp_stage_field.picklist_values or []
            if isinstance(raw, str):
                try:
                    raw = _json.loads(raw)
                except (ValueError, TypeError):
                    raw = []
            opp_total = len(raw)
            opp_mapped = db.query(OrganizationStageMapping).filter(
                OrganizationStageMapping.organization_id == org_id,
                OrganizationStageMapping.source_field_id == opp_stage_field.id,
            ).count()
            opp_stage_complete = opp_mapped > 0

    # Check lead source mapping. Counts include both Lead-side and Opp-side
    # mapped fields — the lead-source-grouping screen surfaces values from
    # both, so totals should reflect both.
    ls_complete = True
    ls_total = 0
    ls_mapped = 0

    if "lead_source" in mapped_concepts or "opp_lead_source" in mapped_concepts:
        lead_source_fields = [
            f for f in mapped_fields
            if f.mapped_to_standard in ("lead_source", "opp_lead_source")
        ]
        for ls_field in lead_source_fields:
            if ls_field.picklist_values:
                import json as _json2
                raw = ls_field.picklist_values or []
                if isinstance(raw, str):
                    try:
                        raw = _json2.loads(raw)
                    except (ValueError, TypeError):
                        raw = []
                if isinstance(raw, list):
                    ls_total += len(raw)
        ls_mapped = db.query(OrganizationLeadSourceMapping).filter(
            OrganizationLeadSourceMapping.organization_id == org_id,
            OrganizationLeadSourceMapping.is_active == True,  # noqa: E712
        ).count()
        ls_complete = ls_mapped > 0

    return MappingStatusResponse(
        field_mapping_complete=field_mapping_complete,
        stage_mapping_complete=stage_mapping_complete,
        completed_at=completed_at,
        missing_required_fields=missing_required,
        total_picklist_values=total_picklist,
        mapped_picklist_values=mapped_picklist,
        has_opportunity_object=has_opp_object,
        opp_stage_field_id=opp_stage_field.id if (has_opp_object and opp_stage_field) else None,
        opp_stage_mapping_complete=opp_stage_complete,
        opp_total_picklist_values=opp_total,
        opp_mapped_picklist_values=opp_mapped,
        lead_source_mapping_complete=ls_complete,
        lead_source_total_values=ls_total,
        lead_source_mapped_values=ls_mapped,
    )


@router.post("/complete")
async def complete_mapping(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """
    Mark mapping as complete. Sets sf_mapping_completed_at on the org
    and dispatches a Celery task for CPTS to re-process enrichment.
    """
    org_id = _get_user_org_id(current_user.id, db)

    # Verify required mappings exist
    mapped_fields = db.query(OrganizationSalesforceField).filter(
        OrganizationSalesforceField.organization_id == org_id,
        OrganizationSalesforceField.mapped_to_standard.in_(list(REQUIRED_FIELD_CONCEPTS)),
    ).all()

    mapped_concepts = {f.mapped_to_standard for f in mapped_fields}
    missing = [c for c in REQUIRED_FIELD_CONCEPTS if c not in mapped_concepts]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Required field mappings missing: {', '.join(missing)}"
        )

    # Set completion timestamp
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if org:
        org.sf_mapping_completed_at = datetime.now(timezone.utc)

    db.commit()

    # Dispatch CPTS re-enrichment task
    try:
        from app.workers.celery_app import celery_app
        celery_app.send_task(
            "saas.salesforce_apply_mappings",
            kwargs={"organization_id": org_id},
            queue="saas_tasks",
        )
        logger.info(f"Dispatched salesforce_apply_mappings task for org {org_id}")
    except Exception as e:
        # Don't fail the request if task dispatch fails — mapping is saved
        logger.warning(f"Failed to dispatch salesforce_apply_mappings for org {org_id}: {e}")

    return {
        "status": "ok",
        "completed_at": org.sf_mapping_completed_at.isoformat() if org else None,
        "message": "Mapping saved. Your existing Salesforce data will be re-processed with the new mappings.",
    }


# =============================================================================
# Lead Source Mapping Schemas
# =============================================================================

class LeadSourceGroupOut(BaseModel):
    group_name: str
    group_label: str
    is_default: bool
    display_order: int


class LeadSourceMappingOut(BaseModel):
    id: int
    source_value: str
    group_name: str
    group_label: str
    is_default_group: bool

    class Config:
        from_attributes = True


class LeadSourceMappingItem(BaseModel):
    source_value: str
    group_name: str
    group_label: str


class SaveLeadSourceMappingsRequest(BaseModel):
    source_field_id: int
    mappings: List[LeadSourceMappingItem]


class CreateLeadSourceGroupRequest(BaseModel):
    group_name: str
    group_label: str
    display_order: Optional[int] = None

    @field_validator('group_name')
    @classmethod
    def validate_group_name(cls, v):
        import re
        if not re.match(r'^[a-z][a-z0-9_]{1,98}$', v):
            raise ValueError("group_name must be lowercase alphanumeric with underscores, 2-99 chars")
        if v in STANDARD_LEAD_SOURCE_GROUPS:
            raise ValueError(f"Cannot create group with reserved name: {v}")
        return v


# =============================================================================
# Lead Source Mapping Endpoints
# =============================================================================

@router.get("/lead-source-groups")
async def get_lead_source_groups(
    user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """List all standard + custom lead source groups for this org."""
    org_id = _get_user_org_id(user.id, db)

    # Start with standard groups
    groups = []
    for name, info in STANDARD_LEAD_SOURCE_GROUPS.items():
        groups.append(LeadSourceGroupOut(
            group_name=name,
            group_label=info["label"],
            is_default=True,
            display_order=info["display_order"],
        ))

    # Add custom groups (distinct group_name values not in defaults)
    custom = (
        db.query(
            OrganizationLeadSourceMapping.group_name,
            OrganizationLeadSourceMapping.group_label,
            OrganizationLeadSourceMapping.display_order,
        )
        .filter(
            OrganizationLeadSourceMapping.organization_id == org_id,
            OrganizationLeadSourceMapping.is_default_group == False,
            OrganizationLeadSourceMapping.is_active == True,
        )
        .distinct(OrganizationLeadSourceMapping.group_name)
        .all()
    )
    for row in custom:
        if row.group_name not in STANDARD_LEAD_SOURCE_GROUPS:
            groups.append(LeadSourceGroupOut(
                group_name=row.group_name,
                group_label=row.group_label,
                is_default=False,
                display_order=row.display_order or 50,
            ))

    groups.sort(key=lambda g: g.display_order)
    return groups


@router.get("/lead-source-values")
async def get_lead_source_values(
    concept: Optional[str] = None,
    user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Get the lead_source picklist values from the mapped field(s).

    When `concept` is omitted, returns the union of values from both
    Lead-side (`lead_source`) and Opportunity-side (`opp_lead_source`)
    fields — the legacy behavior, kept for backward compatibility.

    When `concept` is `lead_source` or `opp_lead_source`, returns just
    that scope's values plus the source_field_id and the field's existing
    value-level mappings. The wizard uses this to render two separate
    sections (one per object) with independent value mappings."""
    org_id = _get_user_org_id(user.id, db)

    if concept is not None and concept not in ("lead_source", "opp_lead_source"):
        raise HTTPException(
            status_code=400,
            detail="concept must be 'lead_source' or 'opp_lead_source' (or omitted)",
        )

    if concept is not None:
        concepts_to_load = [concept]
    else:
        concepts_to_load = ["lead_source", "opp_lead_source"]

    # Pull values from the requested mapping(s). When concept is omitted we
    # merge both sides so the legacy single-section UI keeps working.
    source_fields = (
        db.query(OrganizationSalesforceField)
        .filter(
            OrganizationSalesforceField.organization_id == org_id,
            OrganizationSalesforceField.mapped_to_standard.in_(concepts_to_load),
        )
        .all()
    )

    if not source_fields:
        return {
            "values": [],
            "source_field_id": None,
            "message": (
                f"No field mapped to {concept!r}. Complete field mapping first."
                if concept is not None
                else "No field mapped to 'lead_source' or 'opp_lead_source'. "
                     "Complete field mapping for both Lead and Opportunity first."
            ),
        }

    all_values: list[str] = []
    seen: set[str] = set()

    def _add(val: Optional[str]):
        if val and val not in seen:
            seen.add(val)
            all_values.append(val)

    # Cross-org SF Lead Transfer allowlist. When this org receives leads from
    # another org, hide every Lead Source value that isn't either (a) in its
    # configured source_lead_sources allowlist, or (b) present on a native
    # (non-transferred) row. Same logic as get_picklist_values — kept in sync
    # because the wizard's Lead Source section calls THIS endpoint, not
    # /picklist-values.
    allowed_sources = _get_transfer_allowed_lead_sources(db, str(org_id))
    allowed_set = set(allowed_sources)

    for field in source_fields:
        source = _resolve_concept_data_source(field)
        field_filter_active = bool(
            allowed_sources
            and field.mapped_to_standard in _LEAD_SOURCE_FILTERED_CONCEPTS
            and source is not None
            and source[0] in _PER_ORG_ALLOWLIST_TABLES
        )

        native_value_set: set[str] = set()
        # Only tables with a source_salesforce_id discriminator can resolve a
        # native-row set. Today that's just organization_salesforce_leads —
        # the transfer worker only deposits Lead rows, so it's also the only
        # table where the filter activates at all.
        if (
            field_filter_active
            and source is not None
            and source[0] in _TRANSFER_DISCRIMINATOR_TABLES
        ):
            try:
                table, expr = source
                native_rows = db.execute(
                    text(
                        f"SELECT DISTINCT {expr} FROM {table} "
                        f"WHERE organization_id = :org_id "
                        f"AND {expr} IS NOT NULL "
                        f"AND source_salesforce_id IS NULL"
                    ),
                    {"org_id": str(org_id)},
                ).fetchall()
                native_value_set = {r[0] for r in native_rows if r[0]}
            except Exception as e:
                logger.warning(
                    f"[SF-MAPPING] lead-source-values: native-value lookup failed "
                    f"for {field.field_api_name}: {e}"
                )

        def _allowed(val: Optional[str]) -> bool:
            if not val:
                return False
            if not field_filter_active:
                return True
            return val in allowed_set or val in native_value_set

        # 1) Configured picklist values from SF describe (active + inactive).
        raw = field.picklist_values
        if isinstance(raw, str):
            import json as _json
            try:
                raw = _json.loads(raw)
            except (ValueError, TypeError):
                raw = []
        if isinstance(raw, list):
            for v in raw:
                if isinstance(v, dict):
                    candidate = v.get("value") or v.get("label")
                elif isinstance(v, str):
                    candidate = v
                else:
                    candidate = None
                if _allowed(candidate):
                    _add(candidate)

        # 2) Distinct values present in synced rows — covers retired picklist
        # entries plus any values our user can map even though SF didn't list
        # them in describe (common for non-restricted picklists).
        if source is None:
            continue
        table, expr = source
        try:
            data_vals = db.execute(
                text(f"SELECT DISTINCT {expr} FROM {table} WHERE organization_id = :org_id AND {expr} IS NOT NULL"),
                {"org_id": str(org_id)},
            ).fetchall()
            for row in data_vals:
                if _allowed(row[0]):
                    _add(row[0])
        except Exception as e:
            logger.warning(f"[SF-MAPPING] lead-source-values: could not query {table} for {field.field_api_name}: {e}")

    unique_values = sorted(all_values)

    # Restrict mapping lookup to the field(s) we're loading so per-object
    # responses don't leak Lead-side mappings into the Opp-side view.
    field_ids = [f.id for f in source_fields]
    current_mappings = (
        db.query(OrganizationLeadSourceMapping)
        .filter(
            OrganizationLeadSourceMapping.organization_id == org_id,
            OrganizationLeadSourceMapping.source_field_id.in_(field_ids),
            OrganizationLeadSourceMapping.is_active == True,  # noqa: E712
        )
        .all()
    )
    mapped = {m.source_value: {"group_name": m.group_name, "group_label": m.group_label} for m in current_mappings}

    # When the caller asks about a single concept we return the field id so
    # the wizard knows where to send the save. With both concepts merged
    # (legacy mode) field id is ambiguous, so omit it.
    source_field_id = source_fields[0].id if (concept is not None and len(source_fields) == 1) else None

    return {
        "values": [
            {
                "value": v,
                "mapped_to": mapped.get(v),
            }
            for v in unique_values
        ],
        "source_field_id": source_field_id,
    }


@router.post("/lead-source-mappings")
async def save_lead_source_mappings(
    request: SaveLeadSourceMappingsRequest,
    user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Save lead source → group mappings for a field."""
    org_id = _get_user_org_id(user.id, db)

    # Verify the source field belongs to this org
    field = db.query(OrganizationSalesforceField).filter(
        OrganizationSalesforceField.id == request.source_field_id,
        OrganizationSalesforceField.organization_id == org_id,
    ).first()
    if not field:
        raise HTTPException(status_code=404, detail="Field not found")

    # Delete existing mappings for this field
    db.query(OrganizationLeadSourceMapping).filter(
        OrganizationLeadSourceMapping.organization_id == org_id,
        OrganizationLeadSourceMapping.source_field_id == request.source_field_id,
    ).delete()

    # Create new mappings
    for item in request.mappings:
        is_default = item.group_name in STANDARD_LEAD_SOURCE_GROUPS
        group_info = STANDARD_LEAD_SOURCE_GROUPS.get(item.group_name)
        display_order = group_info["display_order"] if group_info else 50

        mapping = OrganizationLeadSourceMapping(
            organization_id=org_id,
            source_field_id=request.source_field_id,
            source_value=item.source_value,
            group_name=item.group_name,
            group_label=item.group_label,
            is_default_group=is_default,
            display_order=display_order,
        )
        db.add(mapping)

    log_audit(
        db, org_id, user.id, ACTION_UPDATE,
        resource_type="salesforce_mapping_lead_sources",
        resource_id=str(request.source_field_id),
        changes={
            "source_field_id": request.source_field_id,
            "source_field_api_name": field.field_api_name,
            "mappings": [
                {"source_value": m.source_value, "group_name": m.group_name}
                for m in request.mappings
            ],
        },
    )

    db.commit()
    logger.info(f"Saved {len(request.mappings)} lead source mappings for org {org_id}")

    return {"status": "ok", "count": len(request.mappings)}


@router.post("/lead-source-groups")
async def create_lead_source_group(
    request: CreateLeadSourceGroupRequest,
    user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Create a custom lead source group (e.g. 'referral', 'website')."""
    _get_user_org_id(user.id, db)

    return {
        "status": "ok",
        "group": {
            "group_name": request.group_name,
            "group_label": request.group_label,
            "is_default": False,
            "display_order": request.display_order or 50,
        },
    }


@router.delete("/lead-source-groups/{group_name}")
async def delete_lead_source_group(
    group_name: str,
    user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Delete a custom lead source group. Default groups cannot be deleted."""
    org_id = _get_user_org_id(user.id, db)

    if group_name in STANDARD_LEAD_SOURCE_GROUPS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot delete default group: {group_name}"
        )

    deleted = db.query(OrganizationLeadSourceMapping).filter(
        OrganizationLeadSourceMapping.organization_id == org_id,
        OrganizationLeadSourceMapping.group_name == group_name,
    ).delete(synchronize_session=False)
    db.commit()

    logger.info(f"[SF-MAPPING] Deleted custom group '{group_name}' ({deleted} mappings) for org_id={org_id}")
    return {"status": "ok", "deleted_mappings": deleted}


# ---------------------------------------------------------------------------
# Lead Source → Campaign Mapping
# ---------------------------------------------------------------------------

class CampaignMappingItem(BaseModel):
    source_value: str
    platform: str           # "google_ads" or "meta_ads"
    campaign_id: str
    campaign_name: str


class SaveCampaignMappingsRequest(BaseModel):
    mappings: List[CampaignMappingItem]


@router.get("/campaign-mappings")
async def get_campaign_mappings(
    user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Load existing lead source → campaign mappings for the org."""
    org_id = _get_user_org_id(user.id, db)
    mappings = db.query(OrganizationLeadSourceCampaignMapping).filter(
        OrganizationLeadSourceCampaignMapping.organization_id == org_id,
    ).all()
    return {
        "mappings": [
            {
                "id": m.id,
                "source_value": m.source_value,
                "platform": m.platform,
                "campaign_id": m.campaign_id,
                "campaign_name": m.campaign_name,
            }
            for m in mappings
        ]
    }


@router.post("/campaign-mappings")
async def save_campaign_mappings(
    request: SaveCampaignMappingsRequest,
    user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Save/replace lead source → campaign mappings for the org."""
    org_id = _get_user_org_id(user.id, db)

    # Delete existing campaign mappings for this org
    db.query(OrganizationLeadSourceCampaignMapping).filter(
        OrganizationLeadSourceCampaignMapping.organization_id == org_id,
    ).delete()

    # Create new mappings
    for item in request.mappings:
        if item.platform not in ("google_ads", "meta_ads"):
            raise HTTPException(status_code=400, detail=f"Invalid platform: {item.platform}")
        mapping = OrganizationLeadSourceCampaignMapping(
            organization_id=org_id,
            source_value=item.source_value,
            platform=item.platform,
            campaign_id=item.campaign_id,
            campaign_name=item.campaign_name,
        )
        db.add(mapping)

    log_audit(
        db, org_id, user.id, ACTION_UPDATE,
        resource_type="salesforce_mapping_campaigns",
        resource_id=None,
        changes={
            "mapping_count": len(request.mappings),
            "mappings": [
                {
                    "source_value": m.source_value,
                    "platform": m.platform,
                    "campaign_id": m.campaign_id,
                    "campaign_name": m.campaign_name,
                }
                for m in request.mappings
            ],
        },
    )

    db.commit()
    logger.info(f"[SF-MAPPING] Saved {len(request.mappings)} campaign mappings for org {org_id}")
    return {"status": "ok", "count": len(request.mappings)}


@router.get("/available-campaigns")
async def get_available_campaigns(
    user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """List all Google Ads + Meta Ads campaigns for this org with 30-day spend."""
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import func
    from app.models.sqlalchemy_models import CampaignPerformance, MetaAdsInsightsDaily

    org_id = _get_user_org_id(user.id, db)
    thirty_days_ago = datetime.now(timezone.utc) - timedelta(days=30)

    campaigns = []

    # Google Ads campaigns + 30-day spend
    google_campaigns = db.query(GoogleAdsCampaign).filter(
        GoogleAdsCampaign.organization_id == org_id,
    ).all()
    # Batch fetch spend
    g_spend_rows = db.query(
        CampaignPerformance.campaign_id,
        func.sum(CampaignPerformance.cost_micros).label("spend_micros"),
    ).filter(
        CampaignPerformance.organization_id == org_id,
        CampaignPerformance.date >= thirty_days_ago,
    ).group_by(CampaignPerformance.campaign_id).all()
    g_spend = {r.campaign_id: round(float(r.spend_micros or 0) / 1e6, 2) for r in g_spend_rows}

    for c in google_campaigns:
        campaigns.append({
            "campaign_id": str(c.campaign_id),
            "campaign_name": c.campaign_name or f"Campaign {c.campaign_id}",
            "platform": "google_ads",
            "status": c.campaign_status,
            "spend_30d": g_spend.get(c.campaign_id, 0.0),
        })

    # Meta Ads campaigns + 30-day spend
    meta_campaigns = db.query(MetaAdsCampaign).filter(
        MetaAdsCampaign.organization_id == org_id,
    ).all()
    m_spend_rows = db.query(
        MetaAdsInsightsDaily.campaign_id,
        func.sum(MetaAdsInsightsDaily.spend).label("spend"),
    ).filter(
        MetaAdsInsightsDaily.organization_id == org_id,
        MetaAdsInsightsDaily.date >= thirty_days_ago,
    ).group_by(MetaAdsInsightsDaily.campaign_id).all()
    m_spend = {r.campaign_id: round(float(r.spend or 0), 2) for r in m_spend_rows}

    for c in meta_campaigns:
        campaigns.append({
            "campaign_id": c.campaign_id,
            "campaign_name": c.name or f"Campaign {c.campaign_id}",
            "platform": "meta_ads",
            "status": c.status,
            "spend_30d": m_spend.get(c.campaign_id, 0.0),
        })

    return {"campaigns": campaigns}


# ---------------------------------------------------------------------------
# Pipeline Stage CRUD — per-org, per-object-scope custom funnel buckets
# ---------------------------------------------------------------------------

# Mapping from field-mapping concept → object scope used by pipeline stages.
_CONCEPT_TO_SCOPE = {
    "lead_status": "Lead",
    "lead_source": "Lead",
    "opp_stage": "Opportunity",
    "opp_lead_source": "Opportunity",
}


def _scope_for_field(field: OrganizationSalesforceField) -> Optional[str]:
    """Return 'Lead' / 'Opportunity' for a stage-mapping field, or None if the
    field's concept doesn't drive a funnel."""
    return _CONCEPT_TO_SCOPE.get(field.mapped_to_standard or "")


def _slugify(label: str) -> str:
    """Generate a stable machine slug from a user-supplied label."""
    slug = "".join(c.lower() if c.isalnum() else "_" for c in (label or "").strip())
    slug = "_".join(filter(None, slug.split("_")))  # collapse runs of _
    return slug or "stage"


def _validate_scope(scope: str) -> str:
    if scope not in VALID_OBJECT_SCOPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"object_scope must be one of {sorted(VALID_OBJECT_SCOPES)}",
        )
    return scope


def _stage_to_dict(s: OrganizationPipelineStage) -> dict:
    return {
        "id": s.id,
        "object_scope": s.object_scope,
        "stage_key": s.stage_key,
        "label": s.label,
        "color": s.color,
        "description": s.description,
        "is_predefined": s.is_predefined,
        "is_enabled": s.is_enabled,
        "display_order": s.display_order,
        "is_funnel_stage": s.is_funnel_stage,
        "parent_stage_key": s.parent_stage_key,
    }


def _detect_cycle(
    stages: List[OrganizationPipelineStage],
    child_key: str,
    new_parent_key: Optional[str],
) -> bool:
    """Return True if setting child_key.parent = new_parent_key would create a
    cycle in the funnel tree."""
    if new_parent_key is None or new_parent_key == child_key:
        return new_parent_key == child_key
    by_key = {s.stage_key: s for s in stages}
    cur: Optional[str] = new_parent_key
    seen: set = set()
    while cur is not None:
        if cur == child_key:
            return True
        if cur in seen:
            return True
        seen.add(cur)
        nxt = by_key.get(cur)
        cur = nxt.parent_stage_key if nxt else None
    return False


class PipelineStageOut(BaseModel):
    id: int
    object_scope: str
    stage_key: str
    label: str
    color: str
    description: Optional[str] = None
    is_predefined: bool
    is_enabled: bool
    display_order: int
    is_funnel_stage: bool
    parent_stage_key: Optional[str] = None


class CreatePipelineStageRequest(BaseModel):
    object_scope: str
    label: str
    color: str = "#6b7280"
    description: Optional[str] = None
    is_funnel_stage: bool = True
    parent_stage_key: Optional[str] = None
    # When True and parent_stage_key has existing children in this scope, the
    # server atomically re-parents those children to the new stage (linear
    # insert). When False, the new stage becomes a sibling branch.
    repoint_existing_children: bool = False


class UpdatePipelineStageRequest(BaseModel):
    label: Optional[str] = None
    color: Optional[str] = None
    description: Optional[str] = None
    is_enabled: Optional[bool] = None
    is_funnel_stage: Optional[bool] = None
    parent_stage_key: Optional[str] = None
    # Distinguish "field omitted" from "field set to null" for parent_stage_key.
    # Frontend sets this true when the user explicitly clears the parent.
    clear_parent: bool = False


class ReorderItem(BaseModel):
    id: int
    display_order: int
    parent_stage_key: Optional[str] = None
    clear_parent: bool = False


class ReorderPipelineStagesRequest(BaseModel):
    object_scope: str
    items: List[ReorderItem]


@router.get("/pipeline-stages", response_model=List[PipelineStageOut])
async def list_pipeline_stages(
    object_scope: str,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """List all pipeline stages (predefined + custom) for an org+scope.

    Seeds the 5 predefined defaults on first call. Returned ordered by
    display_order; the frontend reconstructs the funnel tree from
    parent_stage_key.
    """
    org_id = _get_user_org_id(current_user.id, db)
    _validate_scope(object_scope)

    ensure_pipeline_stages_seeded(db, str(org_id), object_scope)
    db.commit()

    rows = db.query(OrganizationPipelineStage).filter(
        OrganizationPipelineStage.organization_id == org_id,
        OrganizationPipelineStage.object_scope == object_scope,
    ).order_by(OrganizationPipelineStage.display_order.asc()).all()

    return [PipelineStageOut(**_stage_to_dict(r)) for r in rows]


@router.post("/pipeline-stages", response_model=PipelineStageOut)
async def create_pipeline_stage(
    request: CreatePipelineStageRequest,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Create a custom pipeline stage. The 5 predefined stages are seeded
    on first read and cannot be created via this endpoint.

    When is_funnel_stage=True and repoint_existing_children=True, every
    existing child of parent_stage_key is re-parented to the new stage in
    the same transaction (linear insert). When False, the new stage joins
    parent_stage_key's children as a sibling branch.
    """
    org_id = _get_user_org_id(current_user.id, db)
    scope = _validate_scope(request.object_scope)

    ensure_pipeline_stages_seeded(db, str(org_id), scope)

    # Load all stages in scope for validation + display_order computation
    all_in_scope = db.query(OrganizationPipelineStage).filter(
        OrganizationPipelineStage.organization_id == org_id,
        OrganizationPipelineStage.object_scope == scope,
    ).all()

    label = (request.label or "").strip()
    if not label:
        raise HTTPException(status_code=400, detail="label is required")

    # Generate unique slug
    base = _slugify(label)
    existing_keys = {s.stage_key for s in all_in_scope}
    stage_key = base
    suffix = 2
    while stage_key in existing_keys:
        stage_key = f"{base}_{suffix}"
        suffix += 1

    # Funnel/non-funnel rules
    parent_key: Optional[str] = None
    if request.is_funnel_stage:
        parent_key = request.parent_stage_key
        if parent_key is not None:
            parent = next((s for s in all_in_scope if s.stage_key == parent_key), None)
            if parent is None:
                raise HTTPException(
                    status_code=400,
                    detail=f"parent_stage_key {parent_key!r} does not exist in {scope} scope",
                )
            if not parent.is_funnel_stage:
                raise HTTPException(
                    status_code=400,
                    detail=f"parent_stage_key {parent_key!r} is not a funnel stage",
                )
        else:
            # Funnel stage with no parent = root. Reject if a root already exists.
            existing_root = next(
                (s for s in all_in_scope if s.is_funnel_stage and s.parent_stage_key is None),
                None,
            )
            if existing_root is not None:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"A root funnel stage already exists ({existing_root.stage_key!r}). "
                        f"Pick a parent_stage_key for the new bucket."
                    ),
                )
    # Non-funnel: parent_key stays None regardless of input.

    # Compute display_order — append at the end of the current display list
    next_order = (max((s.display_order for s in all_in_scope), default=0) + 1)

    new_row = OrganizationPipelineStage(
        organization_id=org_id,
        object_scope=scope,
        stage_key=stage_key,
        label=label,
        color=request.color or "#6b7280",
        description=request.description,
        is_predefined=False,
        is_enabled=True,
        display_order=next_order,
        is_funnel_stage=request.is_funnel_stage,
        parent_stage_key=parent_key,
    )
    db.add(new_row)
    db.flush()  # get new_row.id

    # Linear-insert mode: re-parent existing children of parent_key to new stage
    if (
        request.is_funnel_stage
        and request.repoint_existing_children
        and parent_key is not None
    ):
        for s in all_in_scope:
            if (
                s.is_funnel_stage
                and s.parent_stage_key == parent_key
                and s.stage_key != stage_key
            ):
                s.parent_stage_key = stage_key
                s.updated_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(new_row)
    logger.info(
        f"[pipeline-stages] Created stage {stage_key!r} (id={new_row.id}) "
        f"for org={org_id} scope={scope} parent={parent_key!r} "
        f"repoint={request.repoint_existing_children}"
    )
    return PipelineStageOut(**_stage_to_dict(new_row))


@router.put("/pipeline-stages/{stage_id}", response_model=PipelineStageOut)
async def update_pipeline_stage(
    stage_id: int,
    request: UpdatePipelineStageRequest,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Update a pipeline stage. Predefined stages cannot have their
    stage_key or is_predefined changed but everything else is editable.

    Server enforces no-cycles, single-root, and that funnel parents
    reference funnel stages."""
    org_id = _get_user_org_id(current_user.id, db)

    row = db.query(OrganizationPipelineStage).filter(
        OrganizationPipelineStage.organization_id == org_id,
        OrganizationPipelineStage.id == stage_id,
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail=f"pipeline stage {stage_id} not found")

    scope_rows = db.query(OrganizationPipelineStage).filter(
        OrganizationPipelineStage.organization_id == org_id,
        OrganizationPipelineStage.object_scope == row.object_scope,
    ).all()

    if request.label is not None:
        new_label = request.label.strip()
        if not new_label:
            raise HTTPException(status_code=400, detail="label cannot be empty")
        row.label = new_label
    if request.color is not None:
        row.color = request.color
    if request.description is not None:
        row.description = request.description
    if request.is_enabled is not None:
        row.is_enabled = request.is_enabled

    new_is_funnel = (
        request.is_funnel_stage if request.is_funnel_stage is not None
        else row.is_funnel_stage
    )

    # Determine new parent
    if request.clear_parent:
        new_parent: Optional[str] = None
    elif request.parent_stage_key is not None:
        new_parent = request.parent_stage_key
    else:
        new_parent = row.parent_stage_key

    if not new_is_funnel:
        # Non-funnel: parent must be null
        new_parent = None
    else:
        # Funnel parent validations
        if new_parent is not None:
            parent = next((s for s in scope_rows if s.stage_key == new_parent), None)
            if parent is None:
                raise HTTPException(
                    status_code=400,
                    detail=f"parent_stage_key {new_parent!r} does not exist in this scope",
                )
            if not parent.is_funnel_stage and not (
                request.is_funnel_stage is not None and request.is_funnel_stage is False
            ):
                raise HTTPException(
                    status_code=400,
                    detail=f"parent_stage_key {new_parent!r} is not a funnel stage",
                )
            # No cycles
            if _detect_cycle(scope_rows, row.stage_key, new_parent):
                raise HTTPException(
                    status_code=400,
                    detail="Setting that parent would create a cycle in the funnel tree",
                )
        else:
            # Funnel root — reject if a different root already exists
            existing_root = next(
                (s for s in scope_rows
                 if s.is_funnel_stage and s.parent_stage_key is None and s.id != row.id),
                None,
            )
            if existing_root is not None:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"A root funnel stage already exists ({existing_root.stage_key!r}). "
                        f"Funnel stages need a parent."
                    ),
                )

    row.is_funnel_stage = new_is_funnel
    row.parent_stage_key = new_parent
    row.updated_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(row)
    return PipelineStageOut(**_stage_to_dict(row))


@router.put("/pipeline-stages-reorder", response_model=List[PipelineStageOut])
async def reorder_pipeline_stages(
    request: ReorderPipelineStagesRequest,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Atomically apply display_order + (optional) parent_stage_key changes
    across many stages in one transaction. Used by the wizard's drag-to-reorder
    save."""
    org_id = _get_user_org_id(current_user.id, db)
    scope = _validate_scope(request.object_scope)

    rows = db.query(OrganizationPipelineStage).filter(
        OrganizationPipelineStage.organization_id == org_id,
        OrganizationPipelineStage.object_scope == scope,
    ).all()
    by_id = {r.id: r for r in rows}

    # Apply parent changes first (with cycle checks against the post-update state)
    pending_parent_changes: dict = {}
    for item in request.items:
        if item.id not in by_id:
            raise HTTPException(status_code=404, detail=f"stage {item.id} not in scope")
        if item.clear_parent:
            pending_parent_changes[by_id[item.id].stage_key] = None
        elif item.parent_stage_key is not None:
            pending_parent_changes[by_id[item.id].stage_key] = item.parent_stage_key

    # Build a virtual view of post-update parents for cycle detection
    virtual = {r.stage_key: r.parent_stage_key for r in rows}
    for k, v in pending_parent_changes.items():
        virtual[k] = v

    def _virtual_cycle(child_key: str, new_parent: Optional[str]) -> bool:
        if new_parent is None:
            return False
        if new_parent == child_key:
            return True
        cur: Optional[str] = new_parent
        seen: set = set()
        while cur is not None:
            if cur == child_key:
                return True
            if cur in seen:
                return True
            seen.add(cur)
            cur = virtual.get(cur)
        return False

    for k, v in pending_parent_changes.items():
        if _virtual_cycle(k, v):
            raise HTTPException(
                status_code=400,
                detail=f"Reorder would create a cycle at stage {k!r}",
            )

    # Apply
    now = datetime.now(timezone.utc)
    for item in request.items:
        row = by_id[item.id]
        row.display_order = item.display_order
        if item.clear_parent:
            row.parent_stage_key = None
        elif item.parent_stage_key is not None:
            row.parent_stage_key = item.parent_stage_key
        row.updated_at = now

    # Single-root invariant
    roots = [
        r for r in rows
        if r.is_funnel_stage and r.parent_stage_key is None
    ]
    if len(roots) > 1:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Reorder would leave more than one root funnel stage: "
                f"{[r.stage_key for r in roots]}"
            ),
        )

    db.commit()

    refreshed = db.query(OrganizationPipelineStage).filter(
        OrganizationPipelineStage.organization_id == org_id,
        OrganizationPipelineStage.object_scope == scope,
    ).order_by(OrganizationPipelineStage.display_order.asc()).all()
    return [PipelineStageOut(**_stage_to_dict(r)) for r in refreshed]


@router.delete("/pipeline-stages/{stage_id}")
async def delete_pipeline_stage(
    stage_id: int,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Delete a custom pipeline stage. Predefined stages cannot be deleted —
    disable them instead. Re-parents any funnel children of the deleted stage
    to the deleted stage's own parent so the tree stays connected."""
    org_id = _get_user_org_id(current_user.id, db)

    row = db.query(OrganizationPipelineStage).filter(
        OrganizationPipelineStage.organization_id == org_id,
        OrganizationPipelineStage.id == stage_id,
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail=f"pipeline stage {stage_id} not found")

    if row.is_predefined:
        raise HTTPException(
            status_code=400,
            detail="Predefined pipeline stages cannot be deleted. Disable them instead.",
        )

    # Re-parent children of this stage to its own parent
    children = db.query(OrganizationPipelineStage).filter(
        OrganizationPipelineStage.organization_id == org_id,
        OrganizationPipelineStage.object_scope == row.object_scope,
        OrganizationPipelineStage.parent_stage_key == row.stage_key,
    ).all()
    for c in children:
        c.parent_stage_key = row.parent_stage_key
        c.updated_at = datetime.now(timezone.utc)

    # Cascade-delete any organization_stage_mappings rows that point to this stage_key
    db.query(OrganizationStageMapping).filter(
        OrganizationStageMapping.organization_id == org_id,
        OrganizationStageMapping.standard_stage == row.stage_key,
    ).delete(synchronize_session=False)

    db.delete(row)
    db.commit()
    logger.info(
        f"[pipeline-stages] Deleted custom stage {row.stage_key!r} (id={stage_id}) "
        f"for org={org_id}, re-parented {len(children)} children"
    )
    return {"status": "ok", "deleted_id": stage_id, "children_reparented": len(children)}
