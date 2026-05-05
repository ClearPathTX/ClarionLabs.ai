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
    OrganizationSalesforceObject,
    OrganizationSalesforceField,
    OrganizationStageMapping,
    OrganizationLeadSourceMapping,
    OrganizationLeadSourceCampaignMapping,
    GoogleAdsCampaign,
    MetaAdsCampaign,
)
from app.core.saas_security import get_current_saas_user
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
        if v not in ALL_STANDARD_STAGES:
            raise ValueError(f"Invalid standard stage: {v}. Must be one of: {', '.join(sorted(ALL_STANDARD_STAGES))}")
        return v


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

    if concepts_being_set:
        conflicts = db.query(OrganizationSalesforceField).filter(
            OrganizationSalesforceField.organization_id == org_id,
            OrganizationSalesforceField.mapped_to_standard.in_(list(concepts_being_set)),
        ).all()
        for f in conflicts:
            if new_field_ids_per_concept.get(f.mapped_to_standard) != f.id:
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

    db.commit()

    logger.info(
        f"Saved {len(request.mappings)} field mappings for org {org_id} "
        f"(same_as_phone={request.same_as_phone})"
    )

    return {"status": "ok", "mappings_saved": len(request.mappings)}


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
    source = _resolve_concept_data_source(field)
    if source is not None:
        table, expr = source
        try:
            data_values = db.execute(
                text(f"SELECT DISTINCT {expr} FROM {table} WHERE organization_id = :org_id AND {expr} IS NOT NULL"),
                {"org_id": str(org_id)},
            ).fetchall()
            for row in data_values:
                val = row[0]
                if val and val not in seen_values:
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

    # Build standard stages dict for the UI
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
    user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Get the lead_source picklist values from the mapped lead_source field.

    Returns distinct values from both Lead and Opportunity objects if available.
    """
    org_id = _get_user_org_id(user.id, db)

    # Pull values from BOTH the Lead-side and Opportunity-side mappings. This
    # is what surfaces in the lead-source-grouping screen — it should reflect
    # every value the user actually attributes opportunities and leads to,
    # regardless of which object that value lives on.
    source_fields = (
        db.query(OrganizationSalesforceField)
        .filter(
            OrganizationSalesforceField.organization_id == org_id,
            OrganizationSalesforceField.mapped_to_standard.in_(["lead_source", "opp_lead_source"]),
        )
        .all()
    )

    if not source_fields:
        return {
            "values": [],
            "message": (
                "No field mapped to 'lead_source' or 'opp_lead_source'. "
                "Complete field mapping for both Lead and Opportunity first."
            ),
        }

    all_values: list[str] = []
    seen: set[str] = set()

    def _add(val: Optional[str]):
        if val and val not in seen:
            seen.add(val)
            all_values.append(val)

    for field in source_fields:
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
                    _add(v.get("value") or v.get("label"))
                elif isinstance(v, str):
                    _add(v)

        # 2) Distinct values present in synced rows — covers retired picklist
        # entries plus any values our user can map even though SF didn't list
        # them in describe (common for non-restricted picklists).
        source = _resolve_concept_data_source(field)
        if source is None:
            continue
        table, expr = source
        try:
            data_vals = db.execute(
                text(f"SELECT DISTINCT {expr} FROM {table} WHERE organization_id = :org_id AND {expr} IS NOT NULL"),
                {"org_id": str(org_id)},
            ).fetchall()
            for row in data_vals:
                _add(row[0])
        except Exception as e:
            logger.warning(f"[SF-MAPPING] lead-source-values: could not query {table} for {field.field_api_name}: {e}")

    unique_values = sorted(all_values)

    # Get current mappings
    current_mappings = (
        db.query(OrganizationLeadSourceMapping)
        .filter(
            OrganizationLeadSourceMapping.organization_id == org_id,
            OrganizationLeadSourceMapping.is_active == True,
        )
        .all()
    )
    mapped = {m.source_value: {"group_name": m.group_name, "group_label": m.group_label} for m in current_mappings}

    return {
        "values": [
            {
                "value": v,
                "mapped_to": mapped.get(v),
            }
            for v in unique_values
        ],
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
