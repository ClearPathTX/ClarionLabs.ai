"""
BAA template service — versioned Business Associate Agreement text used by
the Settings → BAA click-through flow.

This module is the SOURCE OF TRUTH for the legal language presented to org
admins in the in-page agreement. The version field is bumped whenever the
text changes; the accept endpoint records the version on the BAADocument row
so we have a durable audit trail of "this org agreed to v1.0 on date X".

────────────────────────────────────────────────────────────────────────────
LEGAL DISCLAIMER
────────────────────────────────────────────────────────────────────────────
The sections below are a STARTER TEMPLATE adapted from the HHS sample BAA
language for a SaaS Business Associate. They have NOT been reviewed by
counsel. Before binding production customers via click-through, this text
must be reviewed and approved by ClarionLabs legal counsel. The UI surfaces
a counsel-review notice to make this clear to anyone seeing the page in a
non-production environment.

The text below intentionally:
  - Uses plain language where possible without sacrificing the substantive
    HIPAA obligations (Permitted Uses, Safeguards, Breach Notification,
    Subcontractor Flow-Down, Return/Destruction, Term & Termination).
  - Avoids state-specific provisions; Governing Law is set to the state of
    Clarion's incorporation (Texas) and is overridable via amendment.
  - Names "ClarionLabs, Inc." as Business Associate and "Customer" as the
    Covered Entity (or Business Associate where Customer is itself a BA
    contracting Clarion as a subcontractor).
"""
from __future__ import annotations

import hashlib
from typing import TypedDict


class BAATemplateSection(TypedDict):
    heading: str
    body_markdown: str


class BAATemplate(TypedDict):
    version: str
    effective_date_label: str
    counsel_review_notice: str
    checkbox_text: str
    sections: list[BAATemplateSection]


_CHECKBOX_TEXT_V1 = (
    "I represent and warrant that I have authority to bind my organization "
    "to this Business Associate Agreement, and I have read and agree to its "
    "terms."
)


BAA_TEMPLATE_V1: BAATemplate = {
    "version": "1.0",
    "effective_date_label": "On execution",
    "counsel_review_notice": (
        "This is a starter HIPAA BAA template. Review with your counsel "
        "before binding production use."
    ),
    "checkbox_text": _CHECKBOX_TEXT_V1,
    "sections": [
        {
            "heading": "1. Definitions",
            "body_markdown": (
                "Terms used but not otherwise defined in this Business Associate "
                "Agreement (\"BAA\") have the meaning given to them in the HIPAA "
                "Privacy, Security, Breach Notification, and Enforcement Rules "
                "at 45 CFR Parts 160 and 164. \"Covered Entity\" and \"Business "
                "Associate\" have the meanings given in 45 CFR § 160.103. "
                "\"Protected Health Information\" (\"PHI\") has the meaning "
                "given in 45 CFR § 160.103, limited to PHI that Business "
                "Associate creates, receives, maintains, or transmits on behalf "
                "of Customer in connection with the Services."
            ),
        },
        {
            "heading": "2. Permitted Uses and Disclosures of PHI",
            "body_markdown": (
                "Business Associate may use or disclose PHI only as necessary "
                "to perform the Services described in the underlying agreement "
                "between the parties, as Required by Law, or for the proper "
                "management and administration of Business Associate. "
                "Business Associate will not use or disclose PHI in a manner "
                "that would violate Subpart E of 45 CFR Part 164 if done by "
                "Customer, except as expressly permitted under this BAA. "
                "Business Associate may de-identify PHI in accordance with "
                "45 CFR § 164.514(a)-(c) and use the resulting de-identified "
                "data for service improvement and analytics."
            ),
        },
        {
            "heading": "3. Safeguards",
            "body_markdown": (
                "Business Associate will implement administrative, physical, "
                "and technical safeguards that reasonably and appropriately "
                "protect the confidentiality, integrity, and availability of "
                "PHI as required by Subpart C of 45 CFR Part 164 (the Security "
                "Rule). These safeguards include, at minimum: encryption of "
                "PHI at rest (AES-256) and in transit (TLS 1.3); role-based "
                "access controls with least-privilege defaults; immutable "
                "audit logging retained for at least seven (7) years; "
                "workforce training; and documented incident response "
                "procedures. The current technical posture is published on "
                "the Settings → BAA page within the Services."
            ),
        },
        {
            "heading": "4. Breach Notification",
            "body_markdown": (
                "Following discovery of a Breach of Unsecured PHI, Business "
                "Associate will notify Customer without unreasonable delay "
                "and in no event later than sixty (60) calendar days after "
                "discovery, in accordance with 45 CFR § 164.410. Notice will "
                "include, to the extent known: the identification of each "
                "individual whose Unsecured PHI was, or is reasonably believed "
                "to have been, accessed, acquired, used, or disclosed; a "
                "description of the nature and timing of the Breach; the "
                "types of Unsecured PHI involved; the steps individuals should "
                "take to protect themselves; and the steps Business Associate "
                "is taking to investigate, mitigate, and prevent recurrence."
            ),
        },
        {
            "heading": "5. Subcontractor Flow-Down",
            "body_markdown": (
                "Business Associate will enter into a written agreement with "
                "each Subcontractor that creates, receives, maintains, or "
                "transmits PHI on behalf of Business Associate, requiring the "
                "Subcontractor to agree to substantially the same restrictions "
                "and conditions that apply to Business Associate under this "
                "BAA. The current list of Subcontractors (\"Sub-processors\") "
                "is published on the Settings → BAA page and is updated with "
                "thirty (30) days' advance notice of any material change."
            ),
        },
        {
            "heading": "6. Access, Amendment, and Accounting",
            "body_markdown": (
                "To the extent Business Associate maintains PHI in a "
                "Designated Record Set, Business Associate will: (a) provide "
                "access to such PHI in the time and manner designated by "
                "Customer to enable Customer to meet its obligations under "
                "45 CFR § 164.524; (b) make amendments to PHI as directed by "
                "Customer pursuant to 45 CFR § 164.526; and (c) document and "
                "make available the information required for Customer to "
                "provide an accounting of disclosures under 45 CFR § 164.528."
            ),
        },
        {
            "heading": "7. Term and Termination",
            "body_markdown": (
                "This BAA is effective on the date of acceptance recorded by "
                "the Services and continues until the underlying services "
                "agreement terminates, at which point this BAA terminates "
                "automatically. Either party may terminate this BAA for "
                "cause upon written notice if the other party has materially "
                "breached its obligations and fails to cure the breach within "
                "thirty (30) days of receiving notice. Customer may terminate "
                "the underlying services agreement immediately if Business "
                "Associate's material breach is not curable."
            ),
        },
        {
            "heading": "8. Return or Destruction of PHI",
            "body_markdown": (
                "Upon termination of this BAA, Business Associate will, if "
                "feasible, return or destroy all PHI received from Customer, "
                "or created or received by Business Associate on behalf of "
                "Customer, and retain no copies. If return or destruction is "
                "infeasible (for example, where PHI exists in immutable "
                "backups), Business Associate will extend the protections of "
                "this BAA to the retained PHI and limit further use and "
                "disclosure to the purposes that make return or destruction "
                "infeasible, for as long as such PHI is maintained."
            ),
        },
        {
            "heading": "9. Indemnification",
            "body_markdown": (
                "Each party will indemnify, defend, and hold the other "
                "harmless from and against any third-party claims, "
                "liabilities, damages, and reasonable costs (including "
                "attorneys' fees) arising out of or relating to that party's "
                "breach of this BAA or violation of HIPAA, to the extent "
                "caused by that party's negligent or willful acts or "
                "omissions. The aggregate liability of each party under this "
                "BAA is subject to any limitation of liability set forth in "
                "the underlying services agreement, except that nothing in "
                "this BAA limits a party's liability for indemnification of "
                "third-party claims arising from a HIPAA Breach."
            ),
        },
        {
            "heading": "10. Amendments and Governing Law",
            "body_markdown": (
                "The parties will amend this BAA from time to time as "
                "necessary to comply with changes in HIPAA or other "
                "applicable law. Business Associate may publish updated "
                "versions of this BAA through the Services with thirty "
                "(30) days' advance notice; continued use of the Services "
                "after the notice period constitutes acceptance of the "
                "updated version. This BAA is governed by the laws of the "
                "State of Texas, without regard to its conflicts-of-law "
                "principles, and venue lies exclusively in the state or "
                "federal courts located in Travis County, Texas."
            ),
        },
    ],
}


def get_current_template() -> BAATemplate:
    """Return the active BAA template. Single source of truth for the
    accept-endpoint version check and the frontend agreement-text card."""
    return BAA_TEMPLATE_V1


def compute_checkbox_text_hash(text: str) -> str:
    """SHA-256 of the warranty checkbox text the user attested to. Stored in
    the audit-log row so a future dispute over "what did the user actually
    agree to" has a deterministic fingerprint."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
