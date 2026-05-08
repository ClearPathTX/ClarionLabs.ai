"""Unit tests for AAA payer-rejection extraction in stedi_service.

Pure-function tests — no DB, no network. Synthetic AAA codes/descriptions only.
"""
from __future__ import annotations

import pytest

from app.services.stedi_service import (
    StediService,
    _AAA_CODE_USER_MESSAGE,
    _extract_aaa_error,
    aaa_user_message,
)


def _aaa(code: str, description: str = "Some AAA description", resolution: str = "Some resolution text") -> dict:
    return {
        "field": "AAA",
        "code": code,
        "description": description,
        "followupAction": "Please Correct and Resubmit",
        "possibleResolutions": resolution,
    }


# ---------- _extract_aaa_error: locations + priority ----------

class TestExtractAaaLocations:
    def test_top_level_aaa_extracted(self):
        resp = {"errors": [_aaa("72", "Invalid/Missing Subscriber/Insured ID")]}
        out = _extract_aaa_error(resp)
        assert out is not None
        assert out["code"] == "72"
        assert out["description"] == "Invalid/Missing Subscriber/Insured ID"
        assert out["location"] == "top"

    def test_subscriber_aaa_extracted(self):
        # Tameka's case shape — AAA-75 nested under subscriber
        resp = {
            "subscriber": {
                "memberId": "***",
                "firstName": "***",
                "aaaErrors": [_aaa("75", "Subscriber/Insured Not Found")],
            }
        }
        out = _extract_aaa_error(resp)
        assert out is not None
        assert out["code"] == "75"
        assert out["location"] == "subscriber"

    def test_payer_aaa_extracted(self):
        resp = {
            "payer": {
                "name": "TEST PAYER",
                "aaaErrors": [_aaa("42", "Unable to Respond at Current Time")],
            }
        }
        out = _extract_aaa_error(resp)
        assert out is not None
        assert out["code"] == "42"
        assert out["location"] == "payer"

    def test_top_level_takes_priority_when_multiple_aaa_locations_present(self):
        # System-level errors outweigh subscriber-level rejections
        resp = {
            "errors": [_aaa("43", "Invalid/Missing Provider Identification")],
            "subscriber": {"aaaErrors": [_aaa("75", "Subscriber/Insured Not Found")]},
        }
        out = _extract_aaa_error(resp)
        assert out["code"] == "43"
        assert out["location"] == "top"


# ---------- _extract_aaa_error: filtering / shape ----------

class TestExtractAaaFiltering:
    def test_non_aaa_field_in_errors_is_ignored(self):
        # Validation hints that aren't AAA-class should not flow through
        resp = {
            "errors": [
                {"field": "X12", "code": "999", "description": "Schema warning"},
                {"field": "VALIDATION", "code": "100", "description": "ignored"},
            ]
        }
        assert _extract_aaa_error(resp) is None

    def test_missing_code_is_skipped(self):
        # field=AAA but no code → not a real AAA entry
        resp = {"errors": [{"field": "AAA", "description": "no code"}]}
        assert _extract_aaa_error(resp) is None

    def test_empty_response_payload_does_not_crash(self):
        assert _extract_aaa_error({}) is None
        assert _extract_aaa_error(None) is None  # type: ignore[arg-type]

    def test_malformed_aaa_lists_handled_gracefully(self):
        # If aaaErrors is a string instead of a list (Stedi schema drift), don't crash
        resp = {"subscriber": {"aaaErrors": "oops"}}
        assert _extract_aaa_error(resp) is None

    def test_first_aaa_in_list_wins(self):
        # Payer can return multiple AAA entries; we surface the first.
        resp = {
            "errors": [
                _aaa("72", "first"),
                _aaa("75", "second"),
            ]
        }
        out = _extract_aaa_error(resp)
        assert out["code"] == "72"


# ---------- aaa_user_message ----------

class TestAaaUserMessage:
    @pytest.mark.parametrize("code", ["71", "72", "73", "75", "42", "80", "43", "51", "65"])
    def test_all_nine_observed_codes_have_user_messages(self, code):
        assert code in _AAA_CODE_USER_MESSAGE
        assert aaa_user_message(code) == _AAA_CODE_USER_MESSAGE[code]
        # Each message should be agent-actionable, not raw schema text
        assert len(_AAA_CODE_USER_MESSAGE[code]) >= 20

    def test_unknown_code_falls_back_to_description(self):
        out = aaa_user_message("999", "Some Stedi Description")
        assert out == "Some Stedi Description"

    def test_unknown_code_no_fallback_returns_none(self):
        assert aaa_user_message("999", None) is None
        assert aaa_user_message(None, None) is None


# ---------- parse_response integration ----------

class TestParseResponseAaaIntegration:
    def test_aaa_sets_coverage_status_payer_rejected(self):
        svc = StediService()
        resp = {
            "subscriber": {"aaaErrors": [_aaa("75", "Subscriber/Insured Not Found")]},
        }
        parsed = svc.parse_response(resp)
        assert parsed["coverage_status"] == "Payer Rejected"
        assert parsed["is_active"] is None
        assert parsed["payer_error_code"] == "75"
        assert parsed["payer_error_description"] == "Subscriber/Insured Not Found"
        assert parsed["payer_error_location"] == "subscriber"

    def test_aaa_skips_matcher_even_when_planStatus_present(self):
        # Defensive: if a payer ever returns BOTH planStatus AND an AAA error,
        # the rejection wins. coverage_status='Payer Rejected' must not be
        # overwritten by a Mixed/Active matcher verdict.
        svc = StediService()
        resp = {
            "errors": [_aaa("72", "Invalid/Missing Subscriber/Insured ID")],
            "planStatus": [
                {"statusCode": "1", "planDetails": "PLAN A", "serviceTypeCodes": ["30"]},
                {"statusCode": "6", "planDetails": "PLAN B", "serviceTypeCodes": ["30"]},
            ],
        }
        parsed = svc.parse_response(
            resp,
            policy_context={"group_number": None, "plan_name": None, "payer_name": "X"},
        )
        assert parsed["coverage_status"] == "Payer Rejected"
        assert parsed["payer_error_code"] == "72"
        assert parsed["matched_plan_status"] is None  # matcher never ran

    def test_no_aaa_keeps_normal_parse_path(self):
        svc = StediService()
        resp = {
            "planStatus": [
                {"statusCode": "1", "planDetails": "ACTIVE PLAN", "serviceTypeCodes": ["30"]},
            ],
        }
        parsed = svc.parse_response(
            resp,
            policy_context={"group_number": None, "plan_name": None, "payer_name": "X"},
        )
        assert parsed["payer_error_code"] is None
        assert parsed["coverage_status"] == "Active"
        assert parsed["is_active"] is True
