"""
Salesforce Field & Stage Mapping Constants

Standard field concepts and pipeline stages used for mapping org-specific
Salesforce fields to ClarionLabs standard data model.
"""

# ---------------------------------------------------------------------------
# Standard Field Concepts
# ---------------------------------------------------------------------------
# Keys are the `mapped_to_standard` values stored in organization_salesforce_fields.
# CPTS Backend reads these to know which SF field to use for each concept.

STANDARD_FIELD_CONCEPTS = {
    "caller_phone": {
        "label": "Caller Phone",
        "description": (
            "The phone number of the person who actually calls your tracking numbers. "
            "This is used to match calls to leads for attribution. "
            "This may NOT be the standard Phone field — it could be a custom field "
            "like 'Patient Phone', 'Caller Phone', 'Guest Phone', etc."
        ),
        "required": True,
        "expected_field_types": ["phone", "string"],
        "category": "required",
        "object_scope": "Lead",
    },
    "lead_status": {
        "label": "Lead Status (Lead object)",
        "description": (
            "The status/disposition picklist on the Lead object that tracks where a lead "
            "is in your intake pipeline. Usually the standard Status field, but may be a "
            "custom field like Stage_Status__c."
        ),
        "required": True,
        "expected_field_types": ["picklist"],
        "category": "required",
        "object_scope": "Lead",
    },
    "lead_source": {
        "label": "Lead Source (Lead object)",
        "description": (
            "The field on the Lead object that indicates where the lead originated "
            "(e.g., Google Ads, Facebook, Referral). Most orgs use the standard LeadSource "
            "field, but some use a custom tracking-source field. Used for channel attribution."
        ),
        "required": True,
        "expected_field_types": ["picklist", "string"],
        "category": "attribution",
        "object_scope": "Lead",
    },
    "opp_stage": {
        "label": "Opportunity Stage (Opportunity object)",
        "description": (
            "The stage picklist on the Opportunity object (usually StageName). "
            "Used to map opportunity stages to standardized pipeline stages for funnel reporting."
        ),
        "required": True,
        "expected_field_types": ["picklist"],
        "category": "opportunity",
        "object_scope": "Opportunity",
    },
    "opp_lead_source": {
        "label": "Lead Source (Opportunity object)",
        "description": (
            "The field on the Opportunity object that indicates where the opportunity originated. "
            "Often the standard LeadSource field is unused on Opportunity and the real attribution "
            "lives in a custom tracking-source field — pick whichever your team actually populates."
        ),
        "required": True,
        "expected_field_types": ["picklist", "string"],
        "category": "attribution",
        "object_scope": "Opportunity",
    },
}

# Convenience sets
REQUIRED_FIELD_CONCEPTS = {k for k, v in STANDARD_FIELD_CONCEPTS.items() if v["required"]}
OPTIONAL_FIELD_CONCEPTS = {k for k, v in STANDARD_FIELD_CONCEPTS.items() if not v["required"]}
ALL_FIELD_CONCEPTS = set(STANDARD_FIELD_CONCEPTS.keys())


# ---------------------------------------------------------------------------
# Standard Pipeline Stages
# ---------------------------------------------------------------------------
# Keys are the `standard_stage` values stored in organization_stage_mappings.
# These represent the behavioral health treatment center intake funnel.
#
# IMPORTANT: Not all SF lead statuses or stage statuses need to be mapped to
# a standard stage. Only map statuses that represent actual progression through
# the org's intake funnel. Statuses like "Referred Out", "Do Not Call",
# "Bad Number", etc. are operational statuses — they don't advance the lead
# through the funnel and should remain unmapped. Unmapped statuses are still
# visible in the status breakdown within each funnel stage.
#
# 5 active funnel stages + unmapped catch-all.

STANDARD_STAGES = {
    "new": {
        "label": "New",
        "description": "Leads whose status maps to the new stage.",
        "color": "#60a5fa",
        "order": 1,
    },
    "pending_vob": {
        "label": "Pending VOB",
        "description": "Verification of benefits submitted, waiting for results.",
        "color": "#fbbf24",
        "order": 2,
    },
    "viable_vob": {
        "label": "Viable VOB",
        "description": "VOB came back approved / viable insurance.",
        "color": "#22d3ee",
        "order": 3,
    },
    "pitched": {
        "label": "Pitched",
        "description": "Patient pitched for admission, arranging logistics.",
        "color": "#c084fc",
        "order": 4,
    },
    "admitted": {
        "label": "Admitted",
        "description": "Patient admitted to facility.",
        "color": "#4ade80",
        "order": 5,
    },
    "unmapped": {
        "label": "Unmapped / Other",
        "description": "Picklist value does not map to a standard stage.",
        "color": "#6b7280",
        "order": 99,
    },
}

ALL_STANDARD_STAGES = set(STANDARD_STAGES.keys())

# Stage groups used by synth_report_api for funnel metrics
# These define which standard_stages count toward each metric.
# Funnel: new → pending_vob → viable_vob → pitched → admitted
VOB_STARTED_STAGES = {"pending_vob", "viable_vob", "pitched", "admitted"}
VIABLE_VOB_STAGES = {"viable_vob", "pitched", "admitted"}
PITCHED_STAGES = {"pitched", "admitted"}
ADMIT_STAGES = {"admitted"}


# ---------------------------------------------------------------------------
# Synth Report Funnel Stages (5-stage funnel)
# ---------------------------------------------------------------------------
# Standard stages map 1:1 to funnel stages. Only stages that represent
# actual forward progression through the intake funnel belong here.
# Statuses like "Referred Out" are just lead statuses, not funnel stages.

SYNTH_FUNNEL_STAGES = {
    "new": {
        "label": "New",
        "description": "Leads whose status maps to the new stage.",
        "color": "#60a5fa",
        "order": 1,
        "includes": {"new"},
    },
    "pending_vob": {
        "label": "Pending VOB",
        "description": "Verification of benefits submitted, waiting for results.",
        "color": "#fbbf24",
        "order": 2,
        "includes": {"pending_vob"},
    },
    "viable_vob": {
        "label": "Viable VOB",
        "description": "VOB approved — patient has usable insurance coverage.",
        "color": "#22d3ee",
        "order": 3,
        "includes": {"viable_vob"},
    },
    "pitched": {
        "label": "Pitched",
        "description": "Patient pitched for admission, arranging logistics.",
        "color": "#c084fc",
        "order": 4,
        "includes": {"pitched"},
    },
    "admitted": {
        "label": "Admitted",
        "description": "Patient admitted to facility.",
        "color": "#4ade80",
        "order": 5,
        "includes": {"admitted"},
    },
}

# Quick lookup: standard_stage → funnel_stage
STAGE_TO_FUNNEL = {}
for _funnel_key, _funnel_val in SYNTH_FUNNEL_STAGES.items():
    for _std_stage in _funnel_val["includes"]:
        STAGE_TO_FUNNEL[_std_stage] = _funnel_key

# Stages that don't map into the funnel (shown separately or excluded)
NON_FUNNEL_STAGES = {"unmapped"}

# Cumulative stage includes — which raw funnel stages roll up into each cumulative stage.
# Matches the logic in apply_cumulative_funnel():
#   pending_vob = pending_vob + viable_vob + pitched + admitted
#   viable_vob  = viable_vob + pitched + admitted
#   pitched     = pitched + admitted
CUMULATIVE_STAGE_INCLUDES = {
    "new": {"pending_vob", "viable_vob", "pitched", "admitted"},
    "pending_vob": {"pending_vob", "viable_vob", "pitched", "admitted"},
    "viable_vob": {"viable_vob", "pitched", "admitted"},
    "pitched": {"pitched", "admitted"},
    "admitted": {"admitted"},
}


# ---------------------------------------------------------------------------
# Standard Lead Source Groups
# ---------------------------------------------------------------------------
# Used by OrganizationLeadSourceMapping to bucket SF lead_source values.
# Default groups are pre-created; orgs can add custom groups.

STANDARD_LEAD_SOURCE_GROUPS = {
    "google_ads": {
        "label": "Google Ads",
        "is_default": True,
        "display_order": 1,
        "auto_match_patterns": ["%google%", "%adwords%", "%gclid%"],
    },
    "meta_ads": {
        "label": "Meta Ads",
        "is_default": True,
        "display_order": 2,
        "auto_match_patterns": ["%facebook%", "%meta%", "%instagram%", "%fbclid%"],
    },
    "other": {
        "label": "Other",
        "is_default": True,
        "display_order": 99,
        "auto_match_patterns": [],
    },
}

ALL_DEFAULT_LEAD_SOURCE_GROUPS = {k for k, v in STANDARD_LEAD_SOURCE_GROUPS.items() if v["is_default"]}
