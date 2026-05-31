"""
Salesforce Org Mapping Context — shared service for loading org-specific
stage mappings, lead source mappings, and field configurations.

Used by both the synth report API and the AI analyst to normalize
Salesforce data through the org's configured mappings.
"""

from dataclasses import dataclass
from typing import Dict, List, Optional, Set

from sqlalchemy import func, text
from sqlalchemy.orm import Session
from sqlalchemy.sql import ColumnElement

from app.constants.salesforce_mapping import SYNTH_FUNNEL_STAGES, STAGE_TO_FUNNEL
from app.models.sqlalchemy_models import (
    LeadStageTransition,
    OppStageTransition,
    OrganizationLeadSourceCampaignMapping,
    OrganizationLeadSourceMapping,
    OrganizationPipelineStage,
    OrganizationSalesforceLead,
    OrganizationSalesforceField,
    OrganizationSalesforceOpportunity,
    OrganizationStageMapping,
)
from app.services.sf_mapping_seed import ensure_pipeline_stages_seeded


@dataclass
class PipelineStageDef:
    """Org-resolved pipeline bucket — one row from organization_pipeline_stages
    plus a couple of computed convenience fields."""
    key: str
    label: str
    color: str
    display_order: int
    is_funnel_stage: bool
    parent_stage_key: Optional[str]
    is_enabled: bool
    is_predefined: bool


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

        # Load full field metadata for the four value-mapping concepts. We
        # need api_name + is_custom here (not just id) so the column-expression
        # helpers can resolve to either the standard top-level column on
        # Lead/Opportunity or the JSONB key path inside `custom_fields`.
        # This is what makes the synth report dynamic w.r.t. user mappings:
        # whatever field they pick, the queries follow.
        field_rows = db.query(
            OrganizationSalesforceField.id,
            OrganizationSalesforceField.mapped_to_standard,
            OrganizationSalesforceField.field_api_name,
            OrganizationSalesforceField.is_custom,
        ).filter(
            OrganizationSalesforceField.organization_id == org_id,
            OrganizationSalesforceField.mapped_to_standard.in_([
                "lead_status", "opp_stage", "lead_source", "opp_lead_source",
            ]),
        ).all()
        self.lead_field_id: Optional[int] = None
        self.opp_field_id: Optional[int] = None
        # Per-concept (api_name, is_custom). Empty when the concept isn't mapped.
        self._concept_field_meta: Dict[str, tuple] = {}
        for row in field_rows:
            self._concept_field_meta[row.mapped_to_standard] = (
                row.field_api_name, bool(row.is_custom)
            )
            if row.mapped_to_standard == "lead_status":
                self.lead_field_id = row.id
            elif row.mapped_to_standard == "opp_stage":
                self.opp_field_id = row.id

        # Seed predefined pipeline stages on first read (idempotent).
        # Run for both scopes so downstream consumers always see the 5 defaults.
        ensure_pipeline_stages_seeded(db, str(org_id), "Lead")
        ensure_pipeline_stages_seeded(db, str(org_id), "Opportunity")

        # Load all pipeline stages for this org (both scopes, 1 query).
        pipeline_rows = db.query(OrganizationPipelineStage).filter(
            OrganizationPipelineStage.organization_id == org_id,
        ).order_by(OrganizationPipelineStage.display_order.asc()).all()

        self.lead_pipeline_stages: List[PipelineStageDef] = []
        self.opp_pipeline_stages: List[PipelineStageDef] = []
        for r in pipeline_rows:
            stage_def = PipelineStageDef(
                key=r.stage_key,
                label=r.label,
                color=r.color,
                display_order=r.display_order,
                is_funnel_stage=r.is_funnel_stage,
                parent_stage_key=r.parent_stage_key,
                is_enabled=r.is_enabled,
                is_predefined=r.is_predefined,
            )
            if r.object_scope == "Lead":
                self.lead_pipeline_stages.append(stage_def)
            elif r.object_scope == "Opportunity":
                self.opp_pipeline_stages.append(stage_def)

        # Load ALL stage mappings for this org (1 query)
        all_stage_maps = db.query(
            OrganizationStageMapping.source_value,
            OrganizationStageMapping.standard_stage,
            OrganizationStageMapping.source_field_id,
        ).filter(
            OrganizationStageMapping.organization_id == org_id,
            OrganizationStageMapping.is_active == True,  # noqa: E712
        ).all()

        # Build lookup dicts: raw SF picklist value → literal pipeline
        # stage_key (predefined OR custom). The synth report's tree-aware
        # cumulative function (apply_cumulative_funnel_tree) reads these
        # directly and walks the parent_stage_key tree to roll up sibling
        # branches into their shared parent — no bubble-up alias needed.
        #
        # Why we used to bubble up: the old linear-cascade math (legacy
        # apply_cumulative_funnel) only knew the 5 predefined stage keys,
        # so custom stages had to be aliased onto a predefined ancestor to
        # contribute to the cascade. That hack inflated parent counts and
        # produced impossible rates like "Viable VOB 121% of Pending VOB"
        # because layout-neighbor rate computation read the inflated
        # parent's count differently than expected. Tree-subtree math fixes
        # it without aliasing.
        self.lead_value_to_funnel: Dict[str, str] = {}
        self.opp_value_to_funnel: Dict[str, str] = {}
        self.all_value_to_funnel: Dict[str, str] = {}
        # Backwards-compat alias of the same data — kept because some
        # callers reference `*_to_stage_key` explicitly to make the intent
        # ("literal mapped key, not bubble-up") obvious at the read site.
        self.lead_value_to_stage_key: Dict[str, str] = {}
        self.opp_value_to_stage_key: Dict[str, str] = {}
        for m in all_stage_maps:
            stage_key = m.standard_stage
            self.all_value_to_funnel[m.source_value] = stage_key
            if self.lead_field_id and m.source_field_id == self.lead_field_id:
                self.lead_value_to_funnel[m.source_value] = stage_key
                self.lead_value_to_stage_key[m.source_value] = stage_key
            if self.opp_field_id and m.source_field_id == self.opp_field_id:
                self.opp_value_to_funnel[m.source_value] = stage_key
                self.opp_value_to_stage_key[m.source_value] = stage_key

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

    def get_field_coverage(self) -> Dict[str, bool]:
        """Return which mapping concepts have a SF field assigned.

        Keys: lead_status, lead_source, opp_stage, opp_lead_source.
        Value is True when the org has mapped a SF field to that concept.

        Consumed by the analyst's org_config so Claude can warn when a
        breakdown is built on an UNMAPPED field (e.g. opp_lead_source not
        mapped → opportunity source-breakdown silently buckets everything
        as "Other"; that's a config gap, not a real finding).
        """
        return {
            concept: concept in self._concept_field_meta
            for concept in ("lead_status", "lead_source", "opp_stage", "opp_lead_source")
        }

    # ------------------------------------------------------------------
    # Field-aware column expressions
    # ------------------------------------------------------------------
    # Every synth-report query on Lead/Opportunity that references a
    # mapped concept should go through one of these so the SQL respects
    # the user's mapping. When the mapped field is *standard* (e.g.
    # `Status` on Lead) the helper returns the top-level column. When
    # the mapped field is *custom* (e.g. `Tracking_Source__c`) the
    # helper returns `custom_fields ->> 'Tracking_Source__c'` so the
    # query reads the value out of the JSONB blob the CPTS sync writes.
    #
    # The column returned is a labelled SQLAlchemy expression so it
    # plays nicely with .filter(), .group_by(), .label(), and
    # SELECT clauses.

    def _resolve_concept_col(
        self,
        concept: str,
        standard_col,
        custom_fields_col,
    ) -> ColumnElement:
        """Internal: pick standard column vs JSONB key path based on
        the org's field mapping for `concept`. Falls back to the
        standard column if the concept isn't mapped or the metadata
        is missing — preserves legacy behavior so orgs that haven't
        completed mapping still see the same query as before.

        Returns an *unlabelled* ColumnElement so callers can `.in_()`,
        `.is_(None)`, `.label("...")`, etc. without surprises."""
        meta = self._concept_field_meta.get(concept)
        if not meta:
            return standard_col
        api_name, is_custom = meta
        if not is_custom or not api_name:
            return standard_col
        # Custom field: read from custom_fields JSONB. Use ->> to get text
        # so equality/IN comparisons line up with the str values stored in
        # organization_lead_source_mappings / organization_stage_mappings.
        return custom_fields_col.op("->>")(api_name)

    def lead_status_col(self) -> ColumnElement:
        """Field-aware column expression for the Lead status concept."""
        return self._resolve_concept_col(
            "lead_status",
            OrganizationSalesforceLead.status,
            OrganizationSalesforceLead.custom_fields,
        )

    def lead_source_col(self) -> ColumnElement:
        """Field-aware column expression for the Lead lead_source concept."""
        return self._resolve_concept_col(
            "lead_source",
            OrganizationSalesforceLead.lead_source,
            OrganizationSalesforceLead.custom_fields,
        )

    def opp_stage_col(self) -> ColumnElement:
        """Field-aware column expression for the Opportunity stage concept."""
        return self._resolve_concept_col(
            "opp_stage",
            OrganizationSalesforceOpportunity.stage_name,
            OrganizationSalesforceOpportunity.custom_fields,
        )

    def opp_lead_source_col(self) -> ColumnElement:
        """Field-aware column expression for the Opportunity lead_source concept."""
        return self._resolve_concept_col(
            "opp_lead_source",
            OrganizationSalesforceOpportunity.lead_source,
            OrganizationSalesforceOpportunity.custom_fields,
        )

    # ------------------------------------------------------------------
    # Stage-transition column expressions
    # ------------------------------------------------------------------
    # The audit triggers (track_opp_stage_transition / track_lead_stage_transition)
    # capture both the standard column AND the full custom_fields JSONB on
    # every transition row. These helpers pick the right path based on the
    # org's current field mapping so consumers (e.g. /sf-opps/admits) read
    # the user-mapped value regardless of where SF stores it.
    #
    # IMPORTANT: rows pre-dating migration 168 have NULL custom_fields
    # snapshots. The expressions below fall back to the standard column via
    # COALESCE so historical transitions still surface for orgs whose
    # opp_stage / lead_status concept is mapped to a custom field today —
    # otherwise /sf-opps/admits silently returns 0 for those orgs.

    def opp_stage_transition_to_col(self) -> ColumnElement:
        meta = self._concept_field_meta.get("opp_stage")
        if not meta:
            return OppStageTransition.to_stage_name
        api_name, is_custom = meta
        if is_custom and api_name:
            return func.coalesce(
                OppStageTransition.to_custom_fields.op("->>")(api_name),
                OppStageTransition.to_stage_name,
            )
        return OppStageTransition.to_stage_name

    def opp_stage_transition_from_col(self) -> ColumnElement:
        meta = self._concept_field_meta.get("opp_stage")
        if not meta:
            return OppStageTransition.from_stage_name
        api_name, is_custom = meta
        if is_custom and api_name:
            return func.coalesce(
                OppStageTransition.from_custom_fields.op("->>")(api_name),
                OppStageTransition.from_stage_name,
            )
        return OppStageTransition.from_stage_name

    def lead_status_transition_to_col(self) -> ColumnElement:
        # When the user maps lead_status to the standard `Status` column,
        # the transition table preserves it on `to_status`. When they map
        # to `stage_status`, it's on `to_stage_status`. When they map to
        # a custom field, `to_custom_fields` carries the value (with a
        # fallback to to_stage_status for pre-168 rows).
        meta = self._concept_field_meta.get("lead_status")
        if not meta:
            # No mapping — default to the conventional stage_status column
            # (matches legacy synth-report behavior).
            return LeadStageTransition.to_stage_status
        api_name, is_custom = meta
        if is_custom and api_name:
            return func.coalesce(
                LeadStageTransition.to_custom_fields.op("->>")(api_name),
                LeadStageTransition.to_stage_status,
            )
        # Standard field: which top-level column? Two valid options
        # ("Status" -> to_status, "stage_status" -> to_stage_status).
        if api_name and api_name.lower() in ("status",):
            return LeadStageTransition.to_status
        return LeadStageTransition.to_stage_status

    def lead_status_transition_from_col(self) -> ColumnElement:
        meta = self._concept_field_meta.get("lead_status")
        if not meta:
            return LeadStageTransition.from_stage_status
        api_name, is_custom = meta
        if is_custom and api_name:
            return func.coalesce(
                LeadStageTransition.from_custom_fields.op("->>")(api_name),
                LeadStageTransition.from_stage_status,
            )
        if api_name and api_name.lower() in ("status",):
            return LeadStageTransition.from_status
        return LeadStageTransition.from_stage_status

    # ------------------------------------------------------------------
    # Row-level resolvers (mirror the SQL helpers above for in-Python use)
    # ------------------------------------------------------------------

    def _resolve_concept_value(
        self,
        concept: str,
        row,
        standard_attr: str,
    ):
        """Pick the right value off a row based on the org's mapping —
        either the standard column attribute or the JSONB custom_fields
        key. Falls back to standard if mapping is missing."""
        meta = self._concept_field_meta.get(concept)
        if not meta:
            return getattr(row, standard_attr, None)
        api_name, is_custom = meta
        if not is_custom or not api_name:
            return getattr(row, standard_attr, None)
        cf = getattr(row, "custom_fields", None) or {}
        if isinstance(cf, str):
            import json as _json
            try:
                cf = _json.loads(cf)
            except (ValueError, TypeError):
                cf = {}
        if isinstance(cf, dict):
            return cf.get(api_name)
        return None

    def resolve_lead_status(self, row):
        return self._resolve_concept_value("lead_status", row, "status")

    def resolve_lead_source(self, row):
        return self._resolve_concept_value("lead_source", row, "lead_source")

    def resolve_opp_stage(self, row):
        return self._resolve_concept_value("opp_stage", row, "stage_name")

    def resolve_opp_lead_source(self, row):
        return self._resolve_concept_value("opp_lead_source", row, "lead_source")

    def lead_stage_filter(self, stage: str):
        """Return SQLAlchemy filter clause for lead stage, or None."""
        if not stage or stage not in SYNTH_FUNNEL_STAGES or stage == "new":
            return None
        stage_info = SYNTH_FUNNEL_STAGES[stage]
        vals = [sv for sv, f in self.lead_value_to_funnel.items()
                if STAGE_TO_FUNNEL.get(f) in stage_info["includes"] or f in stage_info["includes"]]
        if vals:
            return self.lead_status_col().in_(vals)
        return None

    def opp_stage_filter(self, stage: str):
        """Return SQLAlchemy filter clause for opp stage, or None."""
        if not stage or stage not in SYNTH_FUNNEL_STAGES or stage == "new":
            return None
        stage_info = SYNTH_FUNNEL_STAGES[stage]
        vals = [sv for sv, f in self.opp_value_to_funnel.items()
                if f in stage_info["includes"]]
        if vals:
            return self.opp_stage_col().in_(vals)
        return None

    def get_admitted_lead_stage_values(self) -> List[str]:
        """Get raw SF stage_status values that map to the 'admitted' funnel stage."""
        return [sv for sv, fs in self.lead_value_to_funnel.items() if fs == "admitted"]

    def get_admitted_opp_stage_values(self) -> List[str]:
        """Get raw SF stage_name values that map to the 'admitted' funnel stage."""
        return [sv for sv, fs in self.opp_value_to_funnel.items() if fs == "admitted"]

    # ------------------------------------------------------------------
    # Pipeline stage tree helpers (per-org, per-object-scope)
    # ------------------------------------------------------------------

    def _stages_for(self, scope: str) -> List[PipelineStageDef]:
        if scope == "Lead":
            return self.lead_pipeline_stages
        if scope == "Opportunity":
            return self.opp_pipeline_stages
        raise ValueError(f"unknown object_scope: {scope!r}")

    def display_stages_for(self, scope: str) -> List[PipelineStageDef]:
        """All enabled buckets ordered by display_order (left-to-right card row)."""
        return [s for s in self._stages_for(scope) if s.is_enabled]

    def funnel_stages_for(self, scope: str) -> List[PipelineStageDef]:
        """Enabled funnel-stage buckets only, ordered by display_order.

        Use descendants_of() to compute cumulative roll-ups; ordering here is
        only for stable iteration.
        """
        return [s for s in self._stages_for(scope) if s.is_enabled and s.is_funnel_stage]

    def non_funnel_stages_for(self, scope: str) -> List[PipelineStageDef]:
        """Enabled non-funnel buckets — render as a separate row below the funnel."""
        return [s for s in self._stages_for(scope) if s.is_enabled and not s.is_funnel_stage]

    def descendants_of(self, stage_key: str, scope: str) -> Set[str]:
        """Set of funnel stage keys in the subtree rooted at stage_key (inclusive).

        Walks the parent_stage_key tree. Skips disabled stages (their children
        re-attach to the nearest enabled ancestor via effective_parent_of).
        """
        funnel = self.funnel_stages_for(scope)
        if not any(s.key == stage_key for s in funnel):
            return set()

        # Build child index using *effective* parents so disabled middle nodes
        # don't break the chain.
        children_by_parent: Dict[Optional[str], List[str]] = {}
        for s in funnel:
            eff = self._effective_parent_of(s.key, scope)
            children_by_parent.setdefault(eff, []).append(s.key)

        out: Set[str] = set()
        stack = [stage_key]
        while stack:
            k = stack.pop()
            if k in out:
                continue
            out.add(k)
            stack.extend(children_by_parent.get(k, []))
        return out

    def _effective_parent_of(self, stage_key: str, scope: str) -> Optional[str]:
        """Walk up parent_stage_key skipping any disabled ancestors.

        Lets the user disable a middle predefined stage (e.g. Pitched) without
        orphaning its descendants — children effectively re-attach to the
        nearest enabled ancestor.
        """
        all_stages = {s.key: s for s in self._stages_for(scope)}
        cur = all_stages.get(stage_key)
        if not cur:
            return None
        parent_key = cur.parent_stage_key
        while parent_key is not None:
            parent = all_stages.get(parent_key)
            if parent is None:
                return None
            if parent.is_enabled:
                return parent.key
            parent_key = parent.parent_stage_key
        return None

    def stage_filter_dynamic(self, stage_key: str, scope: str):
        """SQLAlchemy filter clause for "leads/opps in this stage's subtree".

        Returns None if the stage isn't a funnel stage or has no mapped values.
        Replaces lead_stage_filter / opp_stage_filter when callers know about
        custom buckets.
        """
        descendants = self.descendants_of(stage_key, scope)
        if not descendants:
            return None
        value_map = self.lead_value_to_funnel if scope == "Lead" else self.opp_value_to_funnel
        vals = [sv for sv, fs in value_map.items() if fs in descendants]
        if not vals:
            return None
        if scope == "Lead":
            return OrganizationSalesforceLead.status.in_(vals)
        return OrganizationSalesforceOpportunity.stage_name.in_(vals)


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


def apply_cumulative_funnel_tree(
    raw_counts: Dict[str, int],
    ctx: "OrgSFContext",
    scope: str,
) -> Dict[str, int]:
    """Tree-aware cumulative roll-up.

    For each enabled funnel stage, the cumulative count is the sum of raw
    counts in the subtree rooted at that stage. Sibling stages (same parent)
    are mutually-exclusive branches and do NOT roll into each other — they
    only roll into their common parent.

    Non-funnel buckets pass through with their raw counts (no cumulative).

    When the org's tree is the default linear chain (no custom branches),
    the output is identical to the legacy apply_cumulative_funnel().
    """
    out: Dict[str, int] = {}
    for stage in ctx.funnel_stages_for(scope):
        subtree = ctx.descendants_of(stage.key, scope)
        out[stage.key] = sum(raw_counts.get(k, 0) for k in subtree)
    for stage in ctx.non_funnel_stages_for(scope):
        out[stage.key] = raw_counts.get(stage.key, 0)
    return out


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


def apply_cumulative_funnel_tree_with_amounts(
    raw_counts: Dict[str, int],
    raw_amounts: Dict[str, float],
    ctx: "OrgSFContext",
    scope: str,
) -> "tuple[Dict[str, int], Dict[str, float]]":
    """Tree-aware cumulative roll-up for both counts and amounts.

    Mirrors apply_cumulative_funnel_tree() but walks the same subtree once
    to sum both metrics. Returns (counts_out, amounts_out) — fresh dicts,
    NOT mutated views of the inputs (the legacy linear function above
    mutates in place; the tree variants are pure for clarity).
    """
    counts_out: Dict[str, int] = {}
    amounts_out: Dict[str, float] = {}
    for stage in ctx.funnel_stages_for(scope):
        subtree = ctx.descendants_of(stage.key, scope)
        counts_out[stage.key] = sum(raw_counts.get(k, 0) for k in subtree)
        amounts_out[stage.key] = sum(raw_amounts.get(k, 0.0) for k in subtree)
    for stage in ctx.non_funnel_stages_for(scope):
        counts_out[stage.key] = raw_counts.get(stage.key, 0)
        amounts_out[stage.key] = raw_amounts.get(stage.key, 0.0)
    return counts_out, amounts_out


def stage_definitions_payload(ctx: "OrgSFContext", scope: str) -> Dict[str, list]:
    """Build the `stage_definitions` payload returned by every funnel-bearing
    synth-report endpoint. Frontend consumers use this to lay out cards,
    build dynamic conversion grids, render source-breakdown columns, and
    decide which KPI tiles to show — replacing all hardcoded references to
    the predefined 5-stage funnel.
    """
    def _to_dict(s) -> dict:
        return {
            "key": s.key,
            "label": s.label,
            "color": s.color,
            "display_order": s.display_order,
            "parent_stage_key": s.parent_stage_key,
            "is_predefined": s.is_predefined,
            "is_funnel_stage": s.is_funnel_stage,
        }
    funnel = sorted(
        ctx.funnel_stages_for(scope),
        key=lambda s: (s.display_order, s.key),
    )
    standalone = sorted(
        ctx.non_funnel_stages_for(scope),
        key=lambda s: (s.display_order, s.key),
    )
    return {
        "funnel": [_to_dict(s) for s in funnel],
        "standalone": [_to_dict(s) for s in standalone],
    }


def stage_to_stage_rates_payload(
    cumulative_counts: Dict[str, int],
    ctx: "OrgSFContext",
    scope: str,
) -> List[dict]:
    """One row per parent → child edge in the funnel tree, with the
    cumulative-count-based conversion rate. Branch splits emit one row per
    sibling so the user sees how their parent's volume distributes across
    the alternative outcomes.

    Replaces the hardcoded 4-cell `convSteps` array on the frontend.
    """
    funnel_stages = ctx.funnel_stages_for(scope)
    by_parent: Dict[str, list] = {}
    for s in funnel_stages:
        if s.parent_stage_key is None:
            continue
        by_parent.setdefault(s.parent_stage_key, []).append(s)

    rows: List[dict] = []
    by_key = {s.key: s for s in funnel_stages}
    # Walk in display_order so the rendered grid reads top-to-bottom in
    # the same order as the funnel cards.
    for parent in sorted(funnel_stages, key=lambda s: (s.display_order, s.key)):
        children = by_parent.get(parent.key, [])
        if not children:
            continue
        parent_count = cumulative_counts.get(parent.key, 0) or 0
        for child in sorted(children, key=lambda s: (s.display_order, s.key)):
            if child.key not in by_key:
                continue
            child_count = cumulative_counts.get(child.key, 0) or 0
            rate = (child_count * 100.0 / parent_count) if parent_count > 0 else 0.0
            rows.append({
                "from_key": parent.key,
                "from_label": parent.label,
                "to_key": child.key,
                "to_label": child.label,
                "rate": round(rate, 1),
            })
    return rows
