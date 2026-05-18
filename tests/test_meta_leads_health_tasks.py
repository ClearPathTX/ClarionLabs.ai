"""Unit tests for app/workers/meta_leads_health_tasks.py.

External Meta Graph API calls are mocked. We exercise:
1. is_lead_access_error matcher across all canonical Meta error shapes.
2. _probe_one_page for healthy / revoked / stale / unchecked.
3. Notification emitted on healthy → revoked transition (and not repeated).
4. _probe_pages_for_orgs only touches subscribed + active Pages.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from app.models.sqlalchemy_models import (
    Notification,
    Organization,
    OrganizationMember,
    OrganizationMetaPage,
)
from app.workers import meta_leads_health_tasks as mlh


# --- Fixtures --------------------------------------------------------------


def _make_org(db, org_id, name="Org") -> Organization:
    org = Organization(id=org_id, name=name, slug=name.lower(), status="active")
    db.add(org)
    db.flush()
    return org


def _make_user_admin(db, org_id, user_id_seed: int):
    from app.models.sqlalchemy_models import User
    user = User(
        email=f"admin{user_id_seed}@example.com",
        hashed_password="x",
        full_name="Admin",
        is_active=True,
        role="admin",
    )
    db.add(user)
    db.flush()
    db.add(
        OrganizationMember(
            id=f"mem-{user_id_seed}",
            organization_id=org_id,
            user_id=user.id,
            role="admin",
            status="active",
        )
    )
    db.flush()
    return user


def _make_page(db, org_id, page_id="PAGE_1", page_name="Test Page", **kwargs) -> OrganizationMetaPage:
    page = OrganizationMetaPage(
        organization_id=org_id,
        page_id=page_id,
        page_name=page_name,
        is_active=kwargs.pop("is_active", True),
        is_subscribed=kwargs.pop("is_subscribed", True),
        last_lead_received_at=kwargs.pop("last_lead_received_at", None),
        lead_access_status=kwargs.pop("lead_access_status", "healthy"),
        **kwargs,
    )
    db.add(page)
    db.flush()
    return page


# --- is_lead_access_error matcher -----------------------------------------


@pytest.mark.parametrize("err, expected", [
    # Canonical revoked / unassigned shape
    ({"code": 100, "error_subcode": 33, "message": "Object with ID ... does not exist"}, True),
    # code=200 with lead-access hint
    ({"code": 200, "message": "Permission for lead access has been revoked"}, True),
    ({"code": 200, "message": "Requires ads_management permission"}, True),
    ({"code": 200, "message": "manage_pages permission has been revoked"}, True),
    # code=200 with unrelated message — not a lead-access signal
    ({"code": 200, "message": "Application request limit reached"}, False),
    # Token-level OAuth error — routed to token-refresh, not Leads Access
    ({"code": 190, "message": "Error validating access token"}, False),
    # Rate limit — not a lead-access signal
    ({"code": 4, "message": "Application request limit reached"}, False),
    # Empty error dict
    ({}, False),
    # code=100 without subcode=33 — too risky to flag (could be any 100)
    ({"code": 100, "message": "Bad request"}, False),
])
def test_is_lead_access_error_matcher(err, expected):
    assert mlh.is_lead_access_error(err) is expected


# --- _probe_one_page behavior ---------------------------------------------


def test_probe_one_page_healthy_clears_error(db_session):
    org = _make_org(db_session, "00000000-0000-4000-a000-aaaaaaaa0010", "Org Healthy")
    page = _make_page(
        db_session, org.id,
        lead_access_status="revoked",
        lead_access_last_error="prior error blob",
    )
    db_session.commit()

    with patch.object(mlh, "_fetch_first_form_id", return_value="FORM_1"), \
         patch.object(mlh, "_probe_form_leads", return_value=(True, None)), \
         patch.object(OrganizationMetaPage, "get_page_access_token", return_value="tok"):
        status = mlh._probe_one_page(db_session, page)

    assert status == "healthy"
    assert page.lead_access_status == "healthy"
    assert page.lead_access_last_error is None
    assert page.lead_access_last_checked_at is not None


def test_probe_one_page_revoked_writes_error(db_session):
    org = _make_org(db_session, "00000000-0000-4000-a000-aaaaaaaa0011", "Org Revoked")
    page = _make_page(db_session, org.id, lead_access_status="healthy")
    db_session.commit()

    err = {"code": 100, "error_subcode": 33, "message": "Object missing permissions"}
    with patch.object(mlh, "_fetch_first_form_id", return_value="FORM_1"), \
         patch.object(mlh, "_probe_form_leads", return_value=(False, err)), \
         patch.object(OrganizationMetaPage, "get_page_access_token", return_value="tok"):
        status = mlh._probe_one_page(db_session, page)

    assert status == "revoked"
    assert page.lead_access_status == "revoked"
    assert "Object missing permissions" in (page.lead_access_last_error or "")


def test_probe_one_page_stale_when_healthy_but_silent_too_long(db_session):
    org = _make_org(db_session, "00000000-0000-4000-a000-aaaaaaaa0012", "Org Stale")
    long_ago = datetime.utcnow() - timedelta(days=mlh._STALE_DAYS + 1)
    page = _make_page(
        db_session, org.id,
        last_lead_received_at=long_ago,
        lead_access_status="healthy",
    )
    db_session.commit()

    with patch.object(mlh, "_fetch_first_form_id", return_value="FORM_1"), \
         patch.object(mlh, "_probe_form_leads", return_value=(True, None)), \
         patch.object(OrganizationMetaPage, "get_page_access_token", return_value="tok"):
        status = mlh._probe_one_page(db_session, page)

    assert status == "stale"
    assert page.lead_access_status == "stale"


def test_probe_one_page_no_forms_stays_healthy(db_session):
    org = _make_org(db_session, "00000000-0000-4000-a000-aaaaaaaa0013", "Org NoForms")
    page = _make_page(db_session, org.id, lead_access_status="unchecked")
    db_session.commit()

    with patch.object(mlh, "_fetch_first_form_id", return_value=None), \
         patch.object(OrganizationMetaPage, "get_page_access_token", return_value="tok"):
        status = mlh._probe_one_page(db_session, page)

    assert status == "healthy"
    assert page.lead_access_status == "healthy"


def test_probe_one_page_no_token_marks_unchecked(db_session):
    org = _make_org(db_session, "00000000-0000-4000-a000-aaaaaaaa0014", "Org NoToken")
    page = _make_page(db_session, org.id, lead_access_status="healthy")
    db_session.commit()

    with patch.object(OrganizationMetaPage, "get_page_access_token", return_value=None):
        status = mlh._probe_one_page(db_session, page)

    assert status == "unchecked"
    assert page.lead_access_status == "unchecked"


# --- Notification emission on transition ----------------------------------


def test_revoked_transition_emits_one_notification_per_admin(db_session):
    org = _make_org(db_session, "00000000-0000-4000-a000-aaaaaaaa0020", "Org Notify")
    _make_user_admin(db_session, org.id, 1)
    _make_user_admin(db_session, org.id, 2)
    page = _make_page(db_session, org.id, lead_access_status="healthy")
    db_session.commit()

    err = {"code": 100, "error_subcode": 33, "message": "missing permissions"}
    with patch.object(mlh, "_fetch_first_form_id", return_value="FORM_1"), \
         patch.object(mlh, "_probe_form_leads", return_value=(False, err)), \
         patch.object(OrganizationMetaPage, "get_page_access_token", return_value="tok"):
        mlh._probe_one_page(db_session, page)

    db_session.commit()
    notifs = (
        db_session.query(Notification)
        .filter(
            Notification.organization_id == org.id,
            Notification.notification_type == "meta_leads_access",
        )
        .all()
    )
    # One notification per admin
    assert len(notifs) == 2
    assert all(n.severity == "warning" for n in notifs)
    assert all((n.extra_data or {}).get("status") == "revoked" for n in notifs)


def test_no_notification_when_already_revoked(db_session):
    """Transitioning revoked → revoked should not re-notify."""
    org = _make_org(db_session, "00000000-0000-4000-a000-aaaaaaaa0021", "Org NoRenotify")
    _make_user_admin(db_session, org.id, 10)
    page = _make_page(db_session, org.id, lead_access_status="revoked")
    db_session.commit()

    err = {"code": 100, "error_subcode": 33, "message": "missing permissions"}
    with patch.object(mlh, "_fetch_first_form_id", return_value="FORM_1"), \
         patch.object(mlh, "_probe_form_leads", return_value=(False, err)), \
         patch.object(OrganizationMetaPage, "get_page_access_token", return_value="tok"):
        mlh._probe_one_page(db_session, page)

    db_session.commit()
    notifs = (
        db_session.query(Notification)
        .filter(Notification.notification_type == "meta_leads_access")
        .count()
    )
    assert notifs == 0


# --- _probe_pages_for_orgs filtering --------------------------------------


def test_probe_pages_skips_inactive_and_unsubscribed(db_session):
    org = _make_org(db_session, "00000000-0000-4000-a000-aaaaaaaa0030", "Org Filter")
    _make_page(db_session, org.id, page_id="ACTIVE_SUB", is_active=True, is_subscribed=True)
    _make_page(db_session, org.id, page_id="INACTIVE", is_active=False, is_subscribed=True)
    _make_page(db_session, org.id, page_id="UNSUB", is_active=True, is_subscribed=False)
    db_session.commit()

    with patch.object(mlh, "_fetch_first_form_id", return_value=None), \
         patch.object(OrganizationMetaPage, "get_page_access_token", return_value="tok"):
        result = mlh._probe_pages_for_orgs(db_session, org_ids=[org.id])

    assert result["pages_checked"] == 1
    # Only the active+subscribed page should have a recent check timestamp.
    pages = (
        db_session.query(OrganizationMetaPage)
        .filter(OrganizationMetaPage.organization_id == org.id)
        .all()
    )
    by_pid = {p.page_id: p for p in pages}
    assert by_pid["ACTIVE_SUB"].lead_access_last_checked_at is not None
    assert by_pid["INACTIVE"].lead_access_last_checked_at is None
    assert by_pid["UNSUB"].lead_access_last_checked_at is None
