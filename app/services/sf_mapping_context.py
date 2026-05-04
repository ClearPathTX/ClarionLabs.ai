"""
Salesforce Org Mapping Context — shared service for loading org-specific
stage mappings, lead source mappings, and field configurations.

Used by both the synth report API and the AI analyst to normalize
Salesforce data through the org's configured mappings.
"""

from typing import Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.constants.salesforce_mapping import SYNTH_FUNNEL_STAGES, STAGE_TO_FUNNEL
from app.models.sqlalchemy_models import (
    OrganizationLeadSourceCampaignMapping,
    OrganizationLeadSourceMapping,
    OrganizationSalesforceLead,
    OrganizationSalesforceField,
    OrganizationSalesforceOpportunity,
    OrganizationStageMapping,
)


class OrgSFContext:
    """Cached org context — loads all SF mapping data once per request.

    Loads in 5 queries:
    1. RLS config
    2. lead_status + opp_stage field IDs
    3. All stage mappings for org
    4. All lead source mappings for org
    5. All lead source → campaign mappings for org

    Then builds lookup dicts for fast in-memory mapping.
    """

    def __init__(self, db: Session, org_id: str):
        self.org_id = org_id
        self.db = db

        # Set RLS once
        db.execute(text("SELECT set_config('app.organization_id', :org_id, true)"), {"org_id": str(org_id)})

        # Load lead_status + opp_stage field IDs (1 query)
        field_rows = db.query(
            OrganizationSalesforceField.id,
            OrganizationSalesforceField.mapped_to_standard,
        ).filter(
            OrganizationSalesforceField.organization_id == org_id,
            OrganizationSalesforceField.mapped_to_standard.in_(["lead_status", "opp_stage"]),
        ).all()
        self.lead_field_id: Optional[int] = None
        self.opp_field_id: Optional[int] = None
        for row in field_rows:
            if row.mapped_to_standard == "lead_status":
                self.lead_field_id = row.id
            elif row.mapped_to_standard == "opp_stage":
                self.opp_field_id = row.id

        # Load ALL stage mappings for this org (1 query)
        all_stage_maps = db.query(
            OrganizationStageMapping.source_value,
            OrganizationStageMapping.standard_stage,
            OrganizationStageMapping.source_field_id,
        ).filter(
            OrganizationStageMapping.organization_id == org_id,
            OrganizationStageMapping.is_active == True,  # noqa: E712
        ).all()

        # Build lookup dicts scoped by field
        self.lead_value_to_funnel: Dict[str, str] = {}
        self.opp_value_to_funnel: Dict[str, str] = {}
        self.all_value_to_funnel: Dict[str, str] = {}
        for m in all_stage_maps:
            f = STAGE_TO_FUNNEL.get(m.standard_stage)
            if not f:
                continue
            self.all_value_to_funnel[m.source_value] = f
            if self.lead_field_id and m.source_field_id == self.lead_field_id:
                self.lead_value_to_funnel[m.source_value] = f
            if self.opp_field_id and m.source_field_id == self.opp_field_id:
                self.opp_value_to_funnel[m.source_value] = f

        # Defaults if no mappings
        if not self.lead_value_to_funnel:
            self.lead_value_to_funnel = {
                "Pending VOB": "pending_vob",
                "Viable VOB": "viable_vob", "Viable_VOB": "viable_vob", "VOB Approved": "viable_vob",
                "Pitched": "pitched", "Pending Admit": "pitched",
                "Admitted": "admitted",
            }
        if not self.opp_value_to_funnel:
            self.opp_value_to_funnel = {
                "Pending VOB": "pending_vob",
                "Viable VOB": "viable_vob",
                "Negotiation/Review": "pitched", "Proposal/Price Quote": "pitched",
                "Closed Won": "admitted",
            }

        # Load ALL lead source mappings (1 query)
        source_maps = db.query(OrganizationLeadSourceMapping).filter(
            OrganizationLeadSourceMapping.organization_id == org_id,
            OrganizationLeadSourceMapping.is_active == True,  # noqa: E712
        ).all()
        self.source_value_to_group: Dict[str, str] = {m.source_value: m.group_name for m in source_maps}
        self.source_group_labels: Dict[str, str] = {m.group_name: m.group_label for m in source_maps}
        self.source_groups: List[Dict[str, str]] = list({
            m.group_name: {"value": m.group_name, "label": m.group_label}
            for m in source_maps
        }.values())

        # Load ALL lead source → campaign mappings (1 query, many-to-many)
        campaign_maps = db.query(OrganizationLeadSourceCampaignMapping).filter(
            OrganizationLeadSourceCampaignMapping.organization_id == org_id,
        ).all()
        self.source_value_to_campaigns: Dict[str, List[Dict]] = {}
        for m in campaign_maps:
            if m.source_value not in self.source_value_to_campaigns:
                self.source_value_to_campaigns[m.source_value] = []
            self.source_value_to_campaigns[m.source_value].append({
                "campaign_id": m.campaign_id,
                "platform": m.platform,
                "campaign_name": m.campaign_name,
            })

    def get_source_values_for_group(self, group_name: str) -> List[str]:
        """Get raw SF lead_source values that belong to a source group."""
        return [sv for sv, gn in self.source_value_to_group.items() if gn == group_name]

    def lead_stage_filter(self, stage: str):
        """Return SQLAlchemy filter clause for lead stage, or None."""
        if not stage or stage not in SYNTH_FUNNEL_STAGES or stage == "new":
            return None
        stage_info = SYNTH_FUNNEL_STAGES[stage]
        vals = [sv for sv, f in self.lead_value_to_funnel.items()
                if STAGE_TO_FUNNEL.get(f) in stage_info["includes"] or f in stage_info["includes"]]
        if vals:
            return OrganizationSalesforceLead.status.in_(vals)
        return None

    def opp_stage_filter(self, stage: str):
        """Return SQLAlchemy filter clause for opp stage, or None."""
        if not stage or stage not in SYNTH_FUNNEL_STAGES or stage == "new":
            return None
        stage_info = SYNTH_FUNNEL_STAGES[stage]
        vals = [sv for sv, f in self.opp_value_to_funnel.items()
                if f in stage_info["includes"]]
        if vals:
            return OrganizationSalesforceOpportunity.stage_name.in_(vals)
        return None

    def get_admitted_lead_stage_values(self) -> List[str]:
        """Get raw SF stage_status values that map to the 'admitted' funnel stage."""
        return [sv for sv, fs in self.lead_value_to_funnel.items() if fs == "admitted"]

    def get_admitted_opp_stage_values(self) -> List[str]:
        """Get raw SF stage_name values that map to the 'admitted' funnel stage."""
        return [sv for sv, fs in self.opp_value_to_funnel.items() if fs == "admitted"]


# Ordering of funnel stages — higher value = more advanced. Matches
# SYNTH_FUNNEL_STAGES order (new → pending_vob → viable_vob → pitched → admitted).
# Used to break ties when a single lead has both a `status` and `stage_status`
# that each map to a different funnel stage (PR #183 §2.1).
_FUNNEL_STAGE_RANK = {
    "new": 0,
    "pending_vob": 1,
    "viable_vob": 2,
    "pitched": 3,
    "admitted": 4,
}


def resolve_lead_funnel_stage(
    lead_value_to_funnel: Dict[str, str],
    status: Optional[str],
    stage_status: Optional[str],
) -> Optional[str]:
    """Pick the more-advanced funnel stage between `status` and `stage_status`.

    Both SF fields can map to a funnel stage via the org's stage mappings. When
    both map, a short-circuit `status or stage_status` (the legacy pattern)
    would incorrectly drop a lead whose `status` maps to an early stage (e.g.
    "Open" → `new`) while `stage_status` maps to a later stage (e.g. "Closed"
    → `admitted`). Returns the stage with the higher rank; None if neither
    maps (or if both values are falsy).
    """
    fs_status = lead_value_to_funnel.get(status) if status else None
    fs_stage = lead_value_to_funnel.get(stage_status) if stage_status else None

    if fs_status and fs_stage:
        # Tie-break: take the more-advanced stage. Unknown stages (not in the
        # rank table) fall back to a rank of -1 so known stages win.
        if _FUNNEL_STAGE_RANK.get(fs_status, -1) >= _FUNNEL_STAGE_RANK.get(fs_stage, -1):
            return fs_status
        return fs_stage
    return fs_status or fs_stage


def apply_cumulative_funnel(funnel: dict) -> dict:
    """Apply cumulative funnel logic: new → pending_vob → viable_vob → pitched → admitted."""
    raw = {k: v for k, v in funnel.items()}
    funnel["pitched"] = raw["pitched"] + raw["admitted"]
    funnel["viable_vob"] = raw["viable_vob"] + funnel["pitched"]
    funnel["pending_vob"] = raw["pending_vob"] + funnel["viable_vob"]
    return funnel


def apply_cumulative_funnel_with_amounts(counts: dict, amounts: dict):
    """Same cumulative logic but for both counts and amounts dicts."""
    raw_c = {k: v for k, v in counts.items()}
    raw_a = {k: v for k, v in amounts.items()}
    counts["pitched"] = raw_c["pitched"] + raw_c["admitted"]
    amounts["pitched"] = raw_a["pitched"] + raw_a["admitted"]
    counts["viable_vob"] = raw_c["viable_vob"] + counts["pitched"]
    amounts["viable_vob"] = raw_a["viable_vob"] + amounts["pitched"]
    counts["pending_vob"] = raw_c["pending_vob"] + counts["viable_vob"]
    amounts["pending_vob"] = raw_a["pending_vob"] + amounts["viable_vob"]
    return counts, amounts
