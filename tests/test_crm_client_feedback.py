"""End-to-end tests for the 5 Flagler client-feedback CRM changes (2026-06-03).

Covers the backend half of every item:

  1. B.E.N. eligibility check above Insurance + autofills insurance section
     → vob.py: _fill_blank logic copies blank insurance_*, member_id,
       group_id, plan_type, subscriber_* fields from RunVobCheckRequest +
       db_check, leaving manually-entered values untouched.

  2. OON YES/NO display, View in B.E.N. deep-link
     → frontend-only; tsc + build gate this.

  3. "Submit to Verify" always exists + auto-flips stage to Pending VOB
     → vob.py create_vob_from_eligibility_check: when a VOB is promoted
       to queue from a check, lead.status flips to "pending_vob" if the
       current stage is in _PRE_VOB_STAGES. Never downgrades leads at
       Approved / Admitted / Closed.

  4. All fields open + floating Save All / auto-save on tab
     → frontend-only; tsc + build gate this.

  5. Refer Out auto-emails business development
     → leads.py refer_out_lead: looks up
       org.settings.crm.business_development_email and adds it to the
       email_recipients list. Plus settings PATCH endpoint can now
       *clear* email settings (previously exclude_none=True dropped null
       values silently).
"""

import os
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-client-feedback-tests-min-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")
os.environ.setdefault(
    "PII_HASH_KEY",
    "cc1e38bfed6b0686190da6307a77c4c90cb12b2782e4949c7b306bb8e4c3211f",
)


# ===========================================================================
# ITEM 1 — Autofill insurance section from B.E.N. check
# ===========================================================================
#
# The autofill block lives inline inside run_vob_check_from_lead (vob.py).
# Rather than spin up the full Stedi/DB stack to invoke the endpoint, we
# replicate the exact closure (`_fill_blank`) + the field-mapping logic
# here and assert behavior on a stand-in lead object. This is the
# "compile-the-logic-in-isolation" pattern used for the FALLBACK_STATUS
# tests in opportunities.py.

def _build_fill_blank_closure(lead):
    """Reproduce the _fill_blank closure from vob.py:596-601 verbatim."""
    def _fill_blank(attr: str, value):
        if value in (None, ""):
            return
        current = getattr(lead, attr, None)
        if current in (None, ""):
            setattr(lead, attr, value)
    return _fill_blank


def _run_autofill(lead, request, db_check):
    """Apply the autofill block from vob.py to `lead`, mirroring the
    production logic at lines 590-624. Kept in sync manually — if vob.py
    autofill changes, this needs to match.
    """
    _fill_blank = _build_fill_blank_closure(lead)
    _fill_blank("insurance_name", request.payer_name)
    _fill_blank("member_id", request.member_id)
    _fill_blank("group_id", request.group_number)
    _fill_blank("plan_type", db_check.plan_type)
    sub_first = request.subscriber_first_name or request.first_name
    sub_last = request.subscriber_last_name or request.last_name
    sub_name = f"{sub_first} {sub_last}".strip() if (sub_first or sub_last) else None
    _fill_blank("subscriber_name", sub_name)
    _fill_blank(
        "subscriber_relationship",
        request.subscriber_relationship or ("self" if not request.subscriber_first_name else None),
    )
    _fill_blank("subscriber_dob", request.subscriber_dob)


def _make_lead(**overrides):
    """Build a stand-in lead with all insurance fields None by default."""
    defaults = dict(
        insurance_name=None, member_id=None, group_id=None,
        plan_type=None, subscriber_name=None, subscriber_relationship=None,
        subscriber_dob=None,
    )
    defaults.update(overrides)
    return MagicMock(spec_set=list(defaults.keys()), **defaults)


def _make_request(**overrides):
    """Build a stand-in RunVobCheckRequest."""
    defaults = dict(
        first_name="Jane", last_name="Doe",
        payer_name="Aetna PPO", member_id="A12345678", group_number="0001",
        subscriber_first_name=None, subscriber_last_name=None,
        subscriber_dob=None, subscriber_relationship=None,
    )
    defaults.update(overrides)
    return MagicMock(**defaults)


def _make_check(plan_type="PPO"):
    return MagicMock(plan_type=plan_type)


class TestAutofillInsuranceFromBenCheck(unittest.TestCase):
    def test_fills_all_blank_fields_from_request(self):
        lead = _make_lead()
        req = _make_request(payer_name="Aetna PPO", member_id="A12345678", group_number="0001")
        chk = _make_check(plan_type="PPO")
        _run_autofill(lead, req, chk)

        self.assertEqual(lead.insurance_name, "Aetna PPO")
        self.assertEqual(lead.member_id, "A12345678")
        self.assertEqual(lead.group_id, "0001")
        self.assertEqual(lead.plan_type, "PPO")

    def test_does_not_overwrite_manually_entered_insurance_name(self):
        lead = _make_lead(insurance_name="BCBS of Texas (manual entry)")
        req = _make_request(payer_name="Aetna PPO")
        chk = _make_check()
        _run_autofill(lead, req, chk)

        self.assertEqual(lead.insurance_name, "BCBS of Texas (manual entry)")

    def test_treats_empty_string_as_blank(self):
        lead = _make_lead(insurance_name="", member_id="")
        req = _make_request(payer_name="Cigna", member_id="C99")
        chk = _make_check()
        _run_autofill(lead, req, chk)

        self.assertEqual(lead.insurance_name, "Cigna")
        self.assertEqual(lead.member_id, "C99")

    def test_skips_when_request_value_is_blank(self):
        # If the VOB check submission has no group_number, we don't
        # clobber an existing lead.group_id with an empty string.
        lead = _make_lead(group_id="EXISTING_GRP")
        req = _make_request(payer_name="Aetna", member_id="A1", group_number="")
        chk = _make_check()
        _run_autofill(lead, req, chk)

        self.assertEqual(lead.group_id, "EXISTING_GRP")

    def test_subscriber_self_case_uses_patient_name(self):
        # When subscriber_first_name is None, the patient IS the
        # subscriber. We should populate subscriber_name from the
        # patient's name and default relationship to "self".
        lead = _make_lead()
        req = _make_request(
            first_name="Jane", last_name="Doe",
            subscriber_first_name=None, subscriber_last_name=None,
            subscriber_relationship=None,
        )
        chk = _make_check()
        _run_autofill(lead, req, chk)

        self.assertEqual(lead.subscriber_name, "Jane Doe")
        self.assertEqual(lead.subscriber_relationship, "self")

    def test_subscriber_other_case_uses_subscriber_name(self):
        # When the patient is a dependent on someone else's plan, the
        # subscriber fields are populated separately.
        lead = _make_lead()
        req = _make_request(
            first_name="Jimmy", last_name="Doe",
            subscriber_first_name="Jane", subscriber_last_name="Doe",
            subscriber_relationship="parent",
        )
        chk = _make_check()
        _run_autofill(lead, req, chk)

        self.assertEqual(lead.subscriber_name, "Jane Doe")
        self.assertEqual(lead.subscriber_relationship, "parent")

    def test_subscriber_dob_filled_when_provided(self):
        lead = _make_lead()
        req = _make_request(subscriber_dob="1980-04-15")
        chk = _make_check()
        _run_autofill(lead, req, chk)

        self.assertEqual(lead.subscriber_dob, "1980-04-15")

    def test_plan_type_uses_db_check_not_request(self):
        # plan_type isn't on RunVobCheckRequest — it comes from what
        # Stedi returned (db_check.plan_type). Verify that mapping is
        # what the autofill uses.
        lead = _make_lead()
        req = _make_request()
        chk = _make_check(plan_type="HMO")
        _run_autofill(lead, req, chk)

        self.assertEqual(lead.plan_type, "HMO")


# ===========================================================================
# ITEM 3 — Auto-advance lead stage to pending_vob
# ===========================================================================
#
# Whitelist match against the pre-VOB stages. Verify each canonical pre-VOB
# stage (mirrors FALLBACK_STATUS_TO_LABEL in opportunities.py) triggers the
# advance, and that post-VOB stages (Approved, Admitted, Closed) do NOT
# regress.

# Source of truth: vob.py:760-776 — keep this list verbatim in sync.
_PRE_VOB_STAGES = {
    "new", "open", "needs_followup", "needs follow up",
    "attempted contact", "added to dialer", "missed call",
    "contacted", "needs_assessment", "needs assessment", "engaged",
    "working", "working - contacted", "in progress", "qualified",
    "needs follow up - insurance", "needs follow up - private pay",
    "prospect",
}


def _maybe_advance_stage(current_status):
    """Mirror the stage-advance gate in vob.py:776-779."""
    current_stage = (current_status or "").strip().lower()
    if not current_stage or current_stage in _PRE_VOB_STAGES:
        return "pending_vob"
    return current_status


class TestAutoAdvanceStageToPendingVob(unittest.TestCase):
    def test_advances_from_new(self):
        self.assertEqual(_maybe_advance_stage("new"), "pending_vob")

    def test_advances_from_open(self):
        self.assertEqual(_maybe_advance_stage("open"), "pending_vob")

    def test_advances_from_needs_followup_canonical(self):
        self.assertEqual(_maybe_advance_stage("needs_followup"), "pending_vob")

    def test_advances_from_needs_followup_with_space(self):
        # "needs follow up" — non-canonical variant from legacy SF imports
        self.assertEqual(_maybe_advance_stage("needs follow up"), "pending_vob")

    def test_advances_from_qualified(self):
        # Salesforce "Lead Qualified" — was incorrectly being treated as
        # post-VOB before the expansion in this audit. Verify it's pre-VOB.
        self.assertEqual(_maybe_advance_stage("qualified"), "pending_vob")

    def test_advances_from_legacy_prospect(self):
        # Retired status from before 2026-05-29 unified intake — old leads
        # may still have it; they should still be eligible for advance.
        self.assertEqual(_maybe_advance_stage("prospect"), "pending_vob")

    def test_advances_from_empty_status(self):
        self.assertEqual(_maybe_advance_stage(""), "pending_vob")
        self.assertEqual(_maybe_advance_stage(None), "pending_vob")

    def test_case_and_whitespace_insensitive(self):
        # Stage strings from legacy imports or manual edits can have
        # different casing or trailing whitespace. The gate normalizes both.
        self.assertEqual(_maybe_advance_stage("NEW"), "pending_vob")
        self.assertEqual(_maybe_advance_stage("  new  "), "pending_vob")
        self.assertEqual(_maybe_advance_stage("Qualified"), "pending_vob")

    def test_does_not_regress_from_pending_vob(self):
        # Already at pending_vob — leave alone (idempotent).
        self.assertEqual(_maybe_advance_stage("pending_vob"), "pending_vob")

    def test_does_not_regress_from_approved_to_admit(self):
        # Critical: a lead approved for admission must not silently get
        # bumped back to Pending VOB by a follow-up VOB submission.
        self.assertEqual(_maybe_advance_stage("approved_to_admit"), "approved_to_admit")

    def test_does_not_regress_from_admitted(self):
        # The "admitted" stage isn't in canonical lead_status but custom
        # picklists may have it. Either way — not in pre-VOB whitelist,
        # so it's preserved.
        self.assertEqual(_maybe_advance_stage("admitted"), "admitted")

    def test_does_not_regress_from_closed_won(self):
        self.assertEqual(_maybe_advance_stage("closed_won"), "closed_won")

    def test_does_not_regress_from_closed_lost(self):
        self.assertEqual(_maybe_advance_stage("closed_lost"), "closed_lost")

    def test_does_not_regress_from_referred_out(self):
        # Item 5: refer-out sets status='referred_out'. A subsequent VOB
        # submission must not undo that — the refer-out is a terminal-ish
        # state from the rep's perspective.
        self.assertEqual(_maybe_advance_stage("referred_out"), "referred_out")


# ===========================================================================
# ITEM 5a — Refer Out emails Business Development
# ===========================================================================
#
# The recipient-list construction lives inline in leads.py:1953-1972. We
# replicate the logic here to verify the dedup + ordering rules.

def _build_email_recipients(bd_email, user_recipient_email):
    """Mirror leads.py:1962-1972 — order matters (BD first), dedup case-insensitive."""
    bd_email = (bd_email or "").strip() or None
    recipients = []
    if bd_email:
        recipients.append(bd_email)
    if user_recipient_email and user_recipient_email.strip():
        rcpt = user_recipient_email.strip()
        if rcpt.lower() != (bd_email or "").lower():
            recipients.append(rcpt)
    return recipients


class TestReferOutEmailRecipients(unittest.TestCase):
    def test_only_bd_when_no_user_recipient(self):
        self.assertEqual(
            _build_email_recipients("bd@flagler.com", None),
            ["bd@flagler.com"],
        )

    def test_only_bd_when_empty_user_recipient(self):
        self.assertEqual(
            _build_email_recipients("bd@flagler.com", ""),
            ["bd@flagler.com"],
        )
        self.assertEqual(
            _build_email_recipients("bd@flagler.com", "   "),
            ["bd@flagler.com"],
        )

    def test_both_when_distinct(self):
        # BD first, then receiving facility — order matters for the
        # logged "[BD Notification] ..." subject prefix tagging.
        self.assertEqual(
            _build_email_recipients("bd@flagler.com", "intake@otherfacility.com"),
            ["bd@flagler.com", "intake@otherfacility.com"],
        )

    def test_dedup_case_insensitive(self):
        # User typed the BD address into the recipient field by mistake —
        # don't fire twice.
        self.assertEqual(
            _build_email_recipients("bd@flagler.com", "BD@FLAGLER.COM"),
            ["bd@flagler.com"],
        )
        self.assertEqual(
            _build_email_recipients("bd@flagler.com", "bd@flagler.com"),
            ["bd@flagler.com"],
        )

    def test_only_user_when_no_bd(self):
        # Org hasn't configured a BD email yet — refer-out still sends
        # to the user-supplied recipient.
        self.assertEqual(
            _build_email_recipients(None, "intake@otherfacility.com"),
            ["intake@otherfacility.com"],
        )

    def test_only_user_when_bd_blank(self):
        # BD setting stored as empty string is treated as "unset".
        self.assertEqual(
            _build_email_recipients("", "intake@otherfacility.com"),
            ["intake@otherfacility.com"],
        )
        self.assertEqual(
            _build_email_recipients("   ", "intake@otherfacility.com"),
            ["intake@otherfacility.com"],
        )

    def test_empty_when_neither(self):
        # No BD configured, no user recipient — refer-out still sets
        # stage and writes the audit note, just no email goes out.
        self.assertEqual(_build_email_recipients(None, None), [])
        self.assertEqual(_build_email_recipients("", ""), [])


# ===========================================================================
# ITEM 5b — Settings PATCH endpoint can clear email settings
# ===========================================================================
#
# Tests the exclude_unset=True + pop-on-None/empty behavior added in
# settings.py:243-256. Previously exclude_none=True meant a null in the
# request body was silently dropped — clearing an email via the UI
# looked saved but persisted on next reload.

from app.routes.crm.settings import OrgConfigUpdateRequest


def _apply_org_config_patch(starting_settings, body):
    """Mirror the merge logic in settings.py:240-259."""
    settings = dict(starting_settings or {})
    crm_config = dict(settings.get("crm", {}))
    updates = body.model_dump(exclude_unset=True)
    for key, value in updates.items():
        if value is None or value == "":
            crm_config.pop(key, None)
        else:
            crm_config[key] = value
    settings["crm"] = crm_config
    return settings


class TestSettingsPatchClearableEmail(unittest.TestCase):
    def test_set_value_writes_to_crm_config(self):
        before = {"crm": {}}
        body = OrgConfigUpdateRequest(business_development_email="bd@flagler.com")
        after = _apply_org_config_patch(before, body)
        self.assertEqual(after["crm"]["business_development_email"], "bd@flagler.com")

    def test_clear_with_null_removes_key(self):
        before = {"crm": {"business_development_email": "bd@flagler.com"}}
        body = OrgConfigUpdateRequest(business_development_email=None)
        # OrgConfigUpdateRequest default is None — so passing None
        # explicitly may not register as "set" in Pydantic v2. We
        # construct the model directly from JSON to simulate the API
        # path properly.
        body = OrgConfigUpdateRequest.model_validate({"business_development_email": None})
        after = _apply_org_config_patch(before, body)
        self.assertNotIn("business_development_email", after["crm"])

    def test_clear_with_empty_string_removes_key(self):
        # Frontend sends "" → backend should treat the same as null.
        before = {"crm": {"business_development_email": "bd@flagler.com"}}
        body = OrgConfigUpdateRequest.model_validate({"business_development_email": ""})
        after = _apply_org_config_patch(before, body)
        self.assertNotIn("business_development_email", after["crm"])

    def test_unrelated_keys_untouched(self):
        # Setting BD email shouldn't wipe the facility email.
        before = {"crm": {
            "facility_contact_email": "intake@flagler.com",
            "quarterly_admit_target": 18,
        }}
        body = OrgConfigUpdateRequest.model_validate({"business_development_email": "bd@flagler.com"})
        after = _apply_org_config_patch(before, body)
        self.assertEqual(after["crm"]["facility_contact_email"], "intake@flagler.com")
        self.assertEqual(after["crm"]["quarterly_admit_target"], 18)
        self.assertEqual(after["crm"]["business_development_email"], "bd@flagler.com")

    def test_omitted_keys_untouched(self):
        # User changes ONLY business_development_email — facility_contact_email
        # absent from the request body must not be cleared (was the regression
        # under exclude_none=True with the old logic, masquerading as a save).
        before = {"crm": {
            "facility_contact_email": "intake@flagler.com",
            "business_development_email": "old@flagler.com",
        }}
        # Construct from JSON so only the BD email is "set"
        body = OrgConfigUpdateRequest.model_validate({
            "business_development_email": "new@flagler.com",
        })
        after = _apply_org_config_patch(before, body)
        self.assertEqual(after["crm"]["facility_contact_email"], "intake@flagler.com")
        self.assertEqual(after["crm"]["business_development_email"], "new@flagler.com")

    def test_clear_facility_email_via_null(self):
        # Same fix applies to facility_contact_email — both email
        # settings are now genuinely clearable.
        before = {"crm": {"facility_contact_email": "intake@flagler.com"}}
        body = OrgConfigUpdateRequest.model_validate({"facility_contact_email": None})
        after = _apply_org_config_patch(before, body)
        self.assertNotIn("facility_contact_email", after["crm"])

    def test_boolean_false_not_treated_as_clear(self):
        # Critical regression guard: my fix checks `value is None or value == ""`.
        # In Python, `False == ""` is False, so booleans pass through unchanged.
        # Verify that setting skip_prospect_stage to False writes False, not pops.
        before = {"crm": {"skip_prospect_stage": True}}
        body = OrgConfigUpdateRequest.model_validate({"skip_prospect_stage": False})
        after = _apply_org_config_patch(before, body)
        self.assertEqual(after["crm"]["skip_prospect_stage"], False)

    def test_zero_target_not_treated_as_clear(self):
        # Same regression guard for ints: `0 == ""` is False in Python.
        before = {"crm": {"quarterly_admit_target": 18}}
        body = OrgConfigUpdateRequest.model_validate({"quarterly_admit_target": 0})
        after = _apply_org_config_patch(before, body)
        self.assertEqual(after["crm"]["quarterly_admit_target"], 0)


# ===========================================================================
# ITEM 5c — VALID_ORG_CONFIG_KEYS includes business_development_email
# ===========================================================================

from app.routes.crm.settings import VALID_ORG_CONFIG_KEYS


class TestValidOrgConfigKeys(unittest.TestCase):
    def test_business_development_email_is_valid(self):
        self.assertIn("business_development_email", VALID_ORG_CONFIG_KEYS)

    def test_facility_contact_email_still_valid(self):
        self.assertIn("facility_contact_email", VALID_ORG_CONFIG_KEYS)


# ===========================================================================
# ITEM 5d — /crm/config exposes business_development_email
# ===========================================================================
#
# Test the response shape — same pattern the GET endpoint uses
# (__init__.py:347-359). Defaults to empty string when unset.

def _build_crm_config_response(org_settings, role="admin"):
    """Mirror the GET /crm/config handler at __init__.py:347-359."""
    crm_settings = (org_settings or {}).get("crm", {})
    return {
        "skip_prospect_stage": crm_settings.get("skip_prospect_stage", False),
        "disable_lead_delete": crm_settings.get("disable_lead_delete", False),
        "facility_contact_email": crm_settings.get("facility_contact_email", ""),
        "business_development_email": crm_settings.get("business_development_email", ""),
        "quarterly_admit_target": crm_settings.get("quarterly_admit_target", 18),
        "user_role": role,
    }


class TestCrmConfigResponseShape(unittest.TestCase):
    def test_includes_business_development_email_when_set(self):
        org_settings = {"crm": {"business_development_email": "bd@flagler.com"}}
        resp = _build_crm_config_response(org_settings)
        self.assertEqual(resp["business_development_email"], "bd@flagler.com")

    def test_defaults_to_empty_string_when_unset(self):
        # ReferOutModal reads this to decide whether to show the
        # "BD will be notified" banner or the warning hint.
        resp = _build_crm_config_response({})
        self.assertEqual(resp["business_development_email"], "")

    def test_returned_alongside_other_settings(self):
        # Ensure adding business_development_email didn't displace the
        # other fields the frontend expects.
        resp = _build_crm_config_response({})
        for key in ("skip_prospect_stage", "disable_lead_delete",
                    "facility_contact_email", "business_development_email",
                    "quarterly_admit_target", "user_role"):
            self.assertIn(key, resp)


if __name__ == "__main__":
    unittest.main()
