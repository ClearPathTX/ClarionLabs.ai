"""
Tests for Google Ads account discovery tenant isolation.

Bug 86e0btxuf: _discover_google_ads_accounts() was using the internal ClearPath
MCC (GOOGLE_ADS_LOGIN_CUSTOMER_ID) as login_customer_id, causing all portfolio
accounts to be stored under the connecting org.

Fix: login_customer_id must NOT be set from GOOGLE_ADS_LOGIN_CUSTOMER_ID in the
SaaS client discovery. The client config should only use the SaaS OAuth credentials
plus the client's own refresh token.
"""
import os
import sys

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-discovery-isolation-tests-32chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")
os.environ.setdefault("GOOGLE_SAAS_CLIENT_ID", "fake-saas-client-id")
os.environ.setdefault("GOOGLE_SAAS_CLIENT_SECRET", "fake-saas-client-secret")
os.environ.setdefault("GOOGLE_ADS_DEVELOPER_TOKEN", "fake-dev-token")
# This is the internal MCC that must NOT leak into SaaS discovery
os.environ.setdefault("GOOGLE_ADS_LOGIN_CUSTOMER_ID", "5825981431")

import uuid
import pytest
from unittest.mock import patch, MagicMock


# ── Inject a fake google.ads.googleads module so tests don't need the SDK ─────

def _make_mock_gads_module():
    mock_module = MagicMock()
    sys.modules.setdefault("google", MagicMock())
    sys.modules.setdefault("google.ads", MagicMock())
    sys.modules.setdefault("google.ads.googleads", MagicMock())
    sys.modules.setdefault("google.ads.googleads.client", mock_module)
    return mock_module

_gads_module = _make_mock_gads_module()


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_resource_name(customer_id: int) -> str:
    return f"customers/{customer_id}"


def _make_customer_row(customer_id: int, name: str, is_manager: bool = False):
    row = MagicMock()
    row.customer.id = customer_id
    row.customer.descriptive_name = name
    row.customer.manager = is_manager
    row.customer.status.name = "ENABLED"
    return row


def _make_customer_client_row(client_customer_id: int, name: str):
    row = MagicMock()
    row.customer_client.client_customer = f"customers/{client_customer_id}"
    row.customer_client.descriptive_name = name
    row.customer_client.manager = False
    row.customer_client.test_account = False
    row.customer_client.status.name = "ENABLED"
    return row


def _make_mock_db(refresh_token: str = "fake-token"):
    """Build a minimal mock DB session that returns a connected OAuth connection."""
    mock_db = MagicMock()
    mock_conn = MagicMock()
    mock_conn.get_refresh_token.return_value = refresh_token
    mock_conn.id = str(uuid.uuid4())
    mock_conn.account_id = None
    mock_conn.account_name = None
    mock_conn.label = None

    call_count = [0]
    def mock_first():
        call_count[0] += 1
        # First call: return the OAuth connection; subsequent: no existing account rows
        return mock_conn if call_count[0] == 1 else None

    mock_db.query.return_value.filter.return_value.first.side_effect = mock_first
    mock_db.query.return_value.filter.return_value.filter.return_value.first.return_value = None
    return mock_db, mock_conn


# ── Tests ─────────────────────────────────────────────────────────────────────

class TestDiscoveryClientConfig:
    """Verify the Google Ads client config for SaaS discovery does NOT include
    the internal ClearPath MCC as login_customer_id."""

    def _make_gads_client(self, captured_configs, resource_names, account_rows):
        """Return a factory that captures the config and returns a mock client."""
        def factory(config, version=None):
            captured_configs.append(dict(config))
            client = MagicMock()
            customer_service = MagicMock()
            accessible = MagicMock()
            accessible.resource_names = resource_names
            customer_service.list_accessible_customers.return_value = accessible
            ga_service = MagicMock()
            ga_service.search.return_value = account_rows
            client.get_service.side_effect = lambda svc: (
                customer_service if svc == "CustomerService" else ga_service
            )
            return client
        return factory

    def test_no_internal_mcc_in_client_config(self):
        """
        The client_config passed to GoogleAdsClient.load_from_dict must not
        contain login_customer_id = GOOGLE_ADS_LOGIN_CUSTOMER_ID (5825981431).
        """
        captured_configs = []
        mock_db, _ = _make_mock_db()
        factory = self._make_gads_client(
            captured_configs,
            resource_names=[_make_resource_name(3362544966)],
            account_rows=[_make_customer_row(3362544966, "Wellness Haven")],
        )
        _gads_module.GoogleAdsClient.load_from_dict.side_effect = factory

        with patch("app.db.session.SessionLocal", return_value=mock_db), \
             patch("app.routes.saas_api._set_discovery_status"):
            from app.routes.saas_api import _discover_google_ads_accounts
            _discover_google_ads_accounts(organization_id=str(uuid.uuid4()))

        assert captured_configs, "GoogleAdsClient.load_from_dict was never called"

        first_config = captured_configs[0]
        assert "login_customer_id" not in first_config, (
            f"Internal MCC login_customer_id={first_config.get('login_customer_id')} "
            f"must not appear in the SaaS client discovery config — "
            f"it would expose all portfolio accounts to the connecting org."
        )

    def test_only_saas_credentials_in_initial_config(self):
        """The initial discovery config must use SaaS app credentials only."""
        from app.core.config import settings

        captured_configs = []
        mock_db, _ = _make_mock_db(refresh_token="client-specific-token")
        factory = self._make_gads_client(
            captured_configs,
            resource_names=[],
            account_rows=[],
        )
        _gads_module.GoogleAdsClient.load_from_dict.side_effect = factory

        with patch("app.db.session.SessionLocal", return_value=mock_db), \
             patch("app.routes.saas_api._set_discovery_status"):
            from app.routes.saas_api import _discover_google_ads_accounts
            _discover_google_ads_accounts(organization_id=str(uuid.uuid4()))

        assert captured_configs
        first_config = captured_configs[0]
        # SaaS OAuth app credentials must be present
        assert first_config["client_id"] == settings.GOOGLE_SAAS_CLIENT_ID
        assert first_config["client_secret"] == settings.GOOGLE_SAAS_CLIENT_SECRET
        # The client's own refresh token must be used
        assert first_config["refresh_token"] == "client-specific-token"
        # The internal ClearPath MCC must not be injected
        assert "login_customer_id" not in first_config


class TestDiscoveryStoresOnlyClientAccounts:
    """Verify only the connecting org's own accounts are stored."""

    def test_single_account_stored_under_correct_org(self):
        """When the client has one account, exactly one row is written with their org_id."""
        org_id = str(uuid.uuid4())
        wh_customer_id = 3362544966

        stored_accounts = []
        mock_db, _ = _make_mock_db()
        mock_db.add.side_effect = lambda obj: stored_accounts.append(obj)

        def factory(config, version=None):
            client = MagicMock()
            customer_service = MagicMock()
            accessible = MagicMock()
            accessible.resource_names = [_make_resource_name(wh_customer_id)]
            customer_service.list_accessible_customers.return_value = accessible
            ga_service = MagicMock()
            ga_service.search.return_value = [_make_customer_row(wh_customer_id, "Wellness Haven")]
            client.get_service.side_effect = lambda svc: (
                customer_service if svc == "CustomerService" else ga_service
            )
            return client

        _gads_module.GoogleAdsClient.load_from_dict.side_effect = factory

        with patch("app.db.session.SessionLocal", return_value=mock_db), \
             patch("app.routes.saas_api._set_discovery_status"):
            from app.routes.saas_api import _discover_google_ads_accounts
            _discover_google_ads_accounts(organization_id=org_id)

        gads_accounts = [a for a in stored_accounts if hasattr(a, "customer_id")]
        assert len(gads_accounts) == 1, (
            f"Expected 1 account stored, got {len(gads_accounts)}. "
            f"Multiple accounts would indicate MCC portfolio leakage."
        )
        assert gads_accounts[0].customer_id == wh_customer_id
        assert gads_accounts[0].organization_id == org_id

    def test_mcc_children_scoped_to_client_mcc_not_internal_mcc(self):
        """
        When the client has their own MCC, Step 3 discovers only that MCC's children.
        The internal ClearPath MCC (5825981431) must never be used as mcc_id,
        which would pull in all other clients' accounts.
        """
        org_id = str(uuid.uuid4())
        client_mcc_id = 9999999999    # client's OWN MCC (not ClearPath internal)
        client_child_id = 3362544966  # the account under client's MCC
        internal_mcc_id = 5825981431  # ClearPath internal MCC — must NOT appear

        stored_accounts = []
        mock_db, _ = _make_mock_db()
        mock_db.add.side_effect = lambda obj: stored_accounts.append(obj)

        # Track load_from_dict calls: first has no login_customer_id (Step 1+2),
        # second has login_customer_id = str(client_mcc_id) for Step 2 check,
        # third has login_customer_id = str(client_mcc_id) for Step 3 MCC children.
        call_num = [0]

        def factory(config, version=None):
            call_num[0] += 1
            client = MagicMock()

            if call_num[0] == 1:
                # Step 1: list accessible customers — returns the client MCC
                customer_service = MagicMock()
                accessible = MagicMock()
                accessible.resource_names = [_make_resource_name(client_mcc_id)]
                customer_service.list_accessible_customers.return_value = accessible
                # Step 2 ga_service check not called here (CustomerService only)
                client.get_service.return_value = customer_service
            elif call_num[0] == 2:
                # Step 2: check if this customer is a manager account
                ga_service = MagicMock()
                ga_service.search.return_value = [
                    _make_customer_row(client_mcc_id, "Client MCC", is_manager=True)
                ]
                client.get_service.return_value = ga_service
            else:
                # Step 3: MCC child discovery — returns only this client's child accounts
                ga_service = MagicMock()
                ga_service.search.return_value = [
                    _make_customer_client_row(client_child_id, "Wellness Haven")
                ]
                client.get_service.return_value = ga_service

            return client

        _gads_module.GoogleAdsClient.load_from_dict.side_effect = factory

        with patch("app.db.session.SessionLocal", return_value=mock_db), \
             patch("app.routes.saas_api._set_discovery_status"):
            from app.routes.saas_api import _discover_google_ads_accounts
            _discover_google_ads_accounts(organization_id=org_id)

        gads_accounts = [a for a in stored_accounts if hasattr(a, "customer_id")]
        stored_ids = {a.customer_id for a in gads_accounts}

        assert client_child_id in stored_ids, "Client's own child account should be stored"
        assert internal_mcc_id not in stored_ids, (
            f"Internal ClearPath MCC {internal_mcc_id} must not be stored as an account"
        )
        # Confirm org isolation — all stored accounts belong to the right org
        for acct in gads_accounts:
            assert acct.organization_id == org_id, (
                f"Account {acct.customer_id} was stored under org {acct.organization_id}, "
                f"expected {org_id}"
            )
