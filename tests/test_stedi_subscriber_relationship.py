"""Regression tests for subscriber_relationship case-insensitive handling in
build_eligibility_request.

The form (BEN.tsx) writes 'Self'/'Spouse'/'Child'/'Other' with leading caps; the
validation in build_eligibility_request was previously a strict lowercase
comparison, which mis-classified the most common case ('Self', meaning the
patient IS the subscriber) as dependent and surfaced a confusing error to
agents. 45% of prod policies have the capitalized 'Self' value.
"""
from __future__ import annotations

from datetime import date

import pytest

from app.services.stedi_service import StediService


def _common_kwargs(**overrides):
    base = dict(
        payer_id="TEST_PAYER",
        member_id="A123456789",
        first_name="Pat",
        last_name="Test",
        date_of_birth=date(1990, 1, 1),
    )
    base.update(overrides)
    return base


# ---------- Patient-is-subscriber cases — must NOT raise ----------

class TestSelfRelationshipDoesNotRaise:
    """When the patient is the subscriber, no subscriber_first/last_name is
    needed. The validation must accept both 'self' and 'Self' (and any other
    casing) without raising."""

    @pytest.mark.parametrize("value", ["self", "Self", "SELF", "Self ", " self"])
    def test_self_with_no_subscriber_names_does_not_raise(self, value):
        svc = StediService()
        req = svc.build_eligibility_request(
            **_common_kwargs(subscriber_relationship=value),
        )
        # Patient is in the subscriber slot, no dependent block
        assert req["subscriber"]["firstName"] == "PAT"
        assert req["subscriber"]["lastName"] == "TEST"
        assert "dependents" not in req

    def test_default_relationship_is_self(self):
        # build_eligibility_request defaults subscriber_relationship to 'self'
        svc = StediService()
        req = svc.build_eligibility_request(**_common_kwargs())
        assert "dependents" not in req

    def test_none_relationship_is_treated_as_self(self):
        svc = StediService()
        req = svc.build_eligibility_request(
            **_common_kwargs(subscriber_relationship=None),
        )
        assert "dependents" not in req


# ---------- Dependent-relationship cases — must still raise without names ----------

class TestDependentRelationshipStillValidates:
    """The original safety check must still fire for genuine dependent
    relationships when subscriber names are missing — that's the bug class
    the validation was added to prevent."""

    @pytest.mark.parametrize("value", ["spouse", "Spouse", "SPOUSE", "child", "Child", "other", "Other"])
    def test_dependent_without_subscriber_names_raises(self, value):
        svc = StediService()
        with pytest.raises(ValueError, match="subscriber_first_name and subscriber_last_name are required"):
            svc.build_eligibility_request(
                **_common_kwargs(subscriber_relationship=value),
            )

    def test_dependent_with_subscriber_names_promotes_patient_to_dependent_block(self):
        svc = StediService()
        req = svc.build_eligibility_request(
            **_common_kwargs(
                subscriber_relationship="Spouse",
                subscriber_first_name="Sam",
                subscriber_last_name="Subscriber",
                subscriber_dob=date(1985, 5, 5),
            ),
        )
        # Subscriber slot now holds the actual subscriber
        assert req["subscriber"]["firstName"] == "SAM"
        assert req["subscriber"]["lastName"] == "SUBSCRIBER"
        # Patient is in the dependents slot (Stedi expects a list, not a singular dict)
        assert isinstance(req["dependents"], list)
        assert len(req["dependents"]) == 1
        assert req["dependents"][0]["firstName"] == "PAT"
        assert req["dependents"][0]["lastName"] == "TEST"

    def test_lowercase_dependent_with_subscriber_names_also_promotes(self):
        # Belt-and-suspenders: confirm the normalization doesn't break the
        # already-working lowercase path.
        svc = StediService()
        req = svc.build_eligibility_request(
            **_common_kwargs(
                subscriber_relationship="spouse",
                subscriber_first_name="Sam",
                subscriber_last_name="Subscriber",
            ),
        )
        assert req["dependents"][0]["firstName"] == "PAT"
        assert req["subscriber"]["firstName"] == "SAM"
