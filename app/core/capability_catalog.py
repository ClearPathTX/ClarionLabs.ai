"""
Capability Catalog — the single source of truth for the RBAC matrix.

Capabilities are hardcoded in code (devs know which ones exist and where they
gate behavior), but their role-default and per-user-group assignments are
stored in the database and editable by admins/owner.

How this fits together:
  - `CAPABILITIES` is the catalog. Each capability has a stable `key`, a
    human-readable label, a description, and a category (used to group rows
    in the matrix UI).
  - `ROLE_DEFAULTS` is the seed matrix — what each role can do by default
    when no per-group override is in play. Owner can always do everything
    (locked column in the UI). Admin can do most operational + admin work
    but can't transfer or delete the workspace. Manager runs day-to-day
    operations + KPIs but can't manage team/billing/integrations. Rep is
    the daily operator surface. Biller is an external VOB-only scope.
  - The seed migration writes both tables. Subsequent additions to the
    catalog are picked up by an idempotent re-seed on next migration so
    the catalog can grow without manual DB edits.

If you add a capability here, add it to ROLE_DEFAULTS as well so the
matrix has a defined default for each role.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Capability:
    key: str
    category: str
    label: str
    description: str


# ---------------------------------------------------------------------------
# CATALOG — keep grouped by category for the UI
# ---------------------------------------------------------------------------

CAPABILITIES: list[Capability] = [
    # CRM
    Capability("crm.lead.view",   "CRM",      "View leads",
               "See leads in CRM list / detail / kanban views."),
    Capability("crm.lead.edit",   "CRM",      "Edit leads",
               "Update lead fields, owners, statuses."),
    Capability("crm.lead.delete", "CRM",      "Delete leads",
               "Permanently remove leads."),
    Capability("crm.opportunity.view", "CRM", "View opportunities",
               "See opportunity pipeline and detail records."),
    Capability("crm.opportunity.edit", "CRM", "Edit opportunities",
               "Update opportunity stages, amounts, owners."),
    Capability("crm.settings.edit", "CRM", "Edit CRM settings",
               "Modify CRM-scoped organization settings (skip-prospect, disable-delete, etc.)."),
    Capability("crm.notes.template.manage", "CRM", "Manage note templates",
               "Create, edit, and delete CRM note templates."),
    Capability("crm.picklist.manage", "CRM", "Manage CRM picklists",
               "Edit picklist values (stages, sources, dispositions)."),
    Capability("crm.team_group.manage", "CRM", "Manage CRM team groups",
               "Create and manage CRM team groups (separate from RBAC user groups)."),
    Capability("crm.workflow.manage", "CRM", "Manage CRM workflows",
               "Create, edit, and delete CRM automation workflows."),

    # Dialer
    Capability("dialer.session.start", "Dialer", "Start dialer session",
               "Place outbound calls from the auto-dialer."),
    Capability("dialer.session.supervise", "Dialer", "Supervise dialer",
               "Monitor live sessions, review recordings."),
    Capability("dialer.admin", "Dialer", "Administer dialer",
               "Manage dialer facilities, lead lists, and admin tooling."),
    Capability("dialer.kpi.view", "Dialer", "View dialer KPI / reports",
               "Access team-level dialer KPIs, Pulse, and reports."),
    Capability("dialer.rep.manage", "Dialer", "Manage rep accounts",
               "Create, edit, and remove rep user accounts."),

    # Salesforce mapping
    Capability("salesforce.mapping.view", "Salesforce", "View SF mappings",
               "See the Salesforce Mapping configuration."),
    Capability("salesforce.mapping.edit", "Salesforce", "Edit SF mappings",
               "Modify field / stage / source / campaign mappings."),

    # Analytics / dashboards
    Capability("analytics.dashboard.view", "Analytics", "View dashboards",
               "Access pipeline, attribution, and Pulse dashboards."),
    Capability("analytics.export.run", "Analytics", "Export data",
               "Export reports as CSV / Excel."),
    Capability("synth_report.view", "Analytics", "View SynthReport / Pulse",
               "Access SynthReport, Pulse, and State-of-Business / Insights widgets."),

    # B.E.N. / VOB
    Capability("ben.vob.run", "B.E.N.", "Run insurance VOB",
               "Run insurance verification (VOB) and eligibility checks."),
    Capability("ben.policy.rank", "B.E.N.", "Set B.E.N. policy ranking",
               "Apply internal placement-friendliness ranking to verifications."),

    # Connections / integrations
    Capability("integrations.connect", "Connections", "Connect integrations",
               "Add new OAuth or API-key connections (Google Ads, Meta, GA4, SF, CTM)."),
    Capability("integrations.disconnect", "Connections", "Disconnect integrations",
               "Remove or revoke existing third-party connections."),

    # Settings — workspace
    Capability("settings.org.view", "Settings", "View organization settings",
               "See workspace identity, timezone, and audit log."),
    Capability("settings.org.edit", "Settings", "Edit organization settings",
               "Change timezone and other workspace-level settings."),
    Capability("settings.org.transfer", "Settings", "Transfer ownership",
               "Hand ownership of the workspace to another member. Owner only."),
    Capability("settings.org.delete", "Settings", "Delete workspace",
               "Permanently delete the workspace and its data. Owner only."),

    # Settings — billing
    Capability("settings.billing.view", "Billing", "View billing",
               "See current plan, invoices, and payment method."),
    Capability("settings.billing.manage", "Billing", "Manage billing",
               "Open the Stripe customer portal and change subscription."),

    # Team & groups
    Capability("settings.team.invite", "Team", "Invite teammates",
               "Send invitations to add new members to the workspace."),
    Capability("settings.team.remove", "Team", "Remove teammates",
               "Deactivate members of the workspace."),
    Capability("settings.team.role.assign", "Team", "Assign member roles",
               "Change the role of an existing member."),
    Capability("settings.groups.manage", "Team", "Manage user groups",
               "Create, rename, and assign members to user groups."),
    Capability("settings.rbac.manage", "Team", "Manage RBAC",
               "Toggle capability flags on the role + group matrix."),

    # Schedule
    Capability("schedule.view", "Schedule", "View schedule",
               "View the team schedule, see open slots, claim open slots, release own claimed slots."),
    Capability("schedule.admin", "Schedule", "Administer schedule",
               "Create templates and shifts, publish, assign reps, cancel shifts."),

    # Compliance
    Capability("settings.baa.view", "Compliance", "View BAA",
               "See current BAA document and signatories."),
    Capability("settings.baa.sign", "Compliance", "Sign BAA",
               "Acknowledge / sign the current Business Associate Agreement."),
    Capability("audit.log.view", "Compliance", "View audit log",
               "Read the workspace audit log."),
]


CAPABILITY_KEYS = {c.key for c in CAPABILITIES}


# ---------------------------------------------------------------------------
# ROLE DEFAULTS — what each role can do when no group override applies.
# Owner is intentionally NOT listed: owner always has every capability and
# the UI locks the column.
#
# `settings.org.transfer` and `settings.org.delete` are owner-only structural
# concerns: they are kept out of every editable role's allowed set, and the
# matrix UI renders the rows as locked.
# ---------------------------------------------------------------------------

# Admin: can run the workspace, manage team + RBAC + billing + settings.
# Cannot transfer ownership or delete the workspace (owner only).
_ADMIN_ALLOWED = {
    "crm.lead.view", "crm.lead.edit", "crm.lead.delete",
    "crm.opportunity.view", "crm.opportunity.edit",
    "crm.settings.edit",
    "crm.notes.template.manage", "crm.picklist.manage",
    "crm.team_group.manage", "crm.workflow.manage",
    "dialer.session.start", "dialer.session.supervise",
    "dialer.admin", "dialer.kpi.view", "dialer.rep.manage",
    "salesforce.mapping.view", "salesforce.mapping.edit",
    "analytics.dashboard.view", "analytics.export.run",
    "synth_report.view",
    "ben.vob.run", "ben.policy.rank",
    "integrations.connect", "integrations.disconnect",
    "schedule.view", "schedule.admin",
    "settings.org.view", "settings.org.edit",
    "settings.billing.view", "settings.billing.manage",
    "settings.team.invite", "settings.team.remove",
    "settings.team.role.assign",
    "settings.groups.manage", "settings.rbac.manage",
    "settings.baa.view", "settings.baa.sign",
    "audit.log.view",
}

# Manager: supervises a team — dialer KPIs, CRM/SF, reports — but does NOT
# manage team membership, billing, integrations, or RBAC.
_MANAGER_ALLOWED = {
    "crm.lead.view", "crm.lead.edit", "crm.lead.delete",
    "crm.opportunity.view", "crm.opportunity.edit",
    "crm.settings.edit",
    "crm.notes.template.manage", "crm.picklist.manage",
    "crm.team_group.manage", "crm.workflow.manage",
    "dialer.session.start", "dialer.session.supervise",
    "dialer.admin", "dialer.kpi.view", "dialer.rep.manage",
    "salesforce.mapping.view",
    "analytics.dashboard.view", "analytics.export.run",
    "synth_report.view",
    "ben.vob.run", "ben.policy.rank",
    "schedule.view", "schedule.admin",
    "settings.org.view",
    "settings.baa.view",
    "audit.log.view",
}

# Rep: daily operator. Uses the dialer, edits their own + assigned leads,
# sees core dashboards. Cannot supervise, cannot manage anything.
_REP_ALLOWED = {
    "crm.lead.view", "crm.lead.edit",
    "crm.opportunity.view", "crm.opportunity.edit",
    "dialer.session.start",
    "ben.vob.run",
    "analytics.dashboard.view",
    "schedule.view",
    "settings.org.view",
    "settings.baa.view",
}

# Biller: external VOB-only scope. No CRM list access, no dashboards.
# Reaches lead context only through the VOB drawer (which scopes itself).
_BILLER_ALLOWED = {
    "ben.vob.run",
    "settings.org.view",
    "settings.billing.view",
}


ROLE_DEFAULTS: dict[str, dict[str, bool]] = {
    "admin":   {c.key: (c.key in _ADMIN_ALLOWED)   for c in CAPABILITIES},
    "manager": {c.key: (c.key in _MANAGER_ALLOWED) for c in CAPABILITIES},
    "rep":     {c.key: (c.key in _REP_ALLOWED)     for c in CAPABILITIES},
    "biller":  {c.key: (c.key in _BILLER_ALLOWED)  for c in CAPABILITIES},
}

# Roles that appear in the matrix. Owner is included for completeness but
# always renders locked (every capability true) in the UI.
#
# `editor` and `viewer` were carried transitionally during PRs 1–3 of the
# RBAC refactor; migration 193 backfilled all remaining rows to `rep`, so
# they're no longer part of the editable matrix. The `ROLE_DEFAULTS`
# entries for those legacy roles also live below in case any stale string
# slips through `role_has_capability_default()`.
EDITABLE_ROLES: list[str] = ["admin", "manager", "rep", "biller"]
ALL_ROLES_IN_MATRIX: list[str] = ["owner", "admin", "manager", "rep", "biller"]


def role_has_capability_default(role: str, capability_key: str) -> bool:
    """Default capability for a role before any DB override is applied."""
    if role == "owner":
        return True
    return ROLE_DEFAULTS.get(role, {}).get(capability_key, False)


# ---------------------------------------------------------------------------
# SEED HELPER — shared by migration 188 and 192+. INSERTs every capability
# in the catalog via ON CONFLICT DO NOTHING so adding new keys to the
# catalog is a no-op on existing rows.
# ---------------------------------------------------------------------------

def seed_capabilities(bind) -> None:
    """Idempotently insert every catalog capability into the `capabilities` table.

    Safe to call from any migration. Existing rows are left alone; new rows
    in the in-code catalog are inserted. Used by migration 188 (initial
    seed) and 192 (catalog v2 expansion).
    """
    import sqlalchemy as sa

    if not CAPABILITIES:
        return
    rows = [
        {
            "key": c.key,
            "category": c.category,
            "label": c.label,
            "description": c.description,
        }
        for c in CAPABILITIES
    ]
    bind.execute(
        sa.text(
            "INSERT INTO capabilities (key, category, label, description) "
            "VALUES (:key, :category, :label, :description) "
            "ON CONFLICT (key) DO NOTHING"
        ),
        rows,
    )
