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
    but can't be granted "platform" capabilities. Editor is mutating
    business-data scope. Viewer is read-only.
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

    # Dialer
    Capability("dialer.session.start", "Dialer", "Start dialer session",
               "Place outbound calls from the auto-dialer."),
    Capability("dialer.session.supervise", "Dialer", "Supervise dialer",
               "Monitor live sessions, review recordings."),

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

    # Settings — workspace
    Capability("settings.org.view", "Settings", "View organization settings",
               "See workspace identity, timezone, and audit log."),
    Capability("settings.org.edit", "Settings", "Edit organization settings",
               "Change timezone and other workspace-level settings."),
    Capability("settings.org.transfer", "Settings", "Transfer ownership",
               "Hand ownership of the workspace to another member. Owner only."),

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
    Capability("settings.groups.manage", "Team", "Manage user groups",
               "Create, rename, and assign members to user groups."),
    Capability("settings.rbac.manage", "Team", "Manage RBAC",
               "Toggle capability flags on the role + group matrix."),

    # BAA / compliance
    Capability("settings.baa.view", "Compliance", "View BAA",
               "See current BAA document and signatories."),
    Capability("settings.baa.sign", "Compliance", "Sign BAA",
               "Acknowledge / sign the current Business Associate Agreement."),
]


CAPABILITY_KEYS = {c.key for c in CAPABILITIES}


# ---------------------------------------------------------------------------
# ROLE DEFAULTS — what each role can do when no group override applies.
# Owner is intentionally NOT listed: owner always has every capability and
# the UI locks the column.
# ---------------------------------------------------------------------------

# Admin: can run the workspace, manage team + RBAC + billing + settings.
# Cannot transfer ownership (only owner can).
_ADMIN_ALLOWED = {
    "crm.lead.view", "crm.lead.edit", "crm.lead.delete",
    "crm.opportunity.view", "crm.opportunity.edit",
    "dialer.session.start", "dialer.session.supervise",
    "salesforce.mapping.view", "salesforce.mapping.edit",
    "analytics.dashboard.view", "analytics.export.run",
    "settings.org.view", "settings.org.edit",
    "settings.billing.view", "settings.billing.manage",
    "settings.team.invite", "settings.team.remove",
    "settings.groups.manage", "settings.rbac.manage",
    "settings.baa.view", "settings.baa.sign",
    # explicitly NOT settings.org.transfer
}

# Editor: mutating CRM/dialer work, sees dashboards. Cannot manage team,
# RBAC, billing, or BAA. Cannot delete leads (recoverable scope only).
_EDITOR_ALLOWED = {
    "crm.lead.view", "crm.lead.edit",
    "crm.opportunity.view", "crm.opportunity.edit",
    "dialer.session.start",
    "salesforce.mapping.view",
    "analytics.dashboard.view", "analytics.export.run",
    "settings.org.view",
    "settings.billing.view",
    "settings.baa.view",
}

# Viewer: read-only across the board.
_VIEWER_ALLOWED = {
    "crm.lead.view",
    "crm.opportunity.view",
    "salesforce.mapping.view",
    "analytics.dashboard.view",
    "settings.org.view",
    "settings.billing.view",
    "settings.baa.view",
}


ROLE_DEFAULTS: dict[str, dict[str, bool]] = {
    "admin":  {c.key: (c.key in _ADMIN_ALLOWED)  for c in CAPABILITIES},
    "editor": {c.key: (c.key in _EDITOR_ALLOWED) for c in CAPABILITIES},
    "viewer": {c.key: (c.key in _VIEWER_ALLOWED) for c in CAPABILITIES},
}

# Roles that appear in the matrix. Owner is included for completeness but
# always renders locked (every capability true) in the UI.
EDITABLE_ROLES: list[str] = ["admin", "editor", "viewer"]
ALL_ROLES_IN_MATRIX: list[str] = ["owner", "admin", "editor", "viewer"]


def role_has_capability_default(role: str, capability_key: str) -> bool:
    """Default capability for a role before any DB override is applied."""
    if role == "owner":
        return True
    return ROLE_DEFAULTS.get(role, {}).get(capability_key, False)
