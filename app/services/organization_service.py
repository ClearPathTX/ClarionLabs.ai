"""
Organization Service

Handles organization settings initialization, defaults, and deep merge utilities.
Used during registration and lazy-loaded on profile access for existing orgs.
"""
import copy
from typing import Any, Dict

from loguru import logger


DEFAULT_ORG_SETTINGS: Dict[str, Any] = {
    "timezone": "America/New_York",
    "notifications": {
        "email_digest": True,
        "digest_frequency": "weekly",
        "campaign_alerts": True,
        "sync_failure_alerts": True,
        "trial_expiration_alerts": True,
    },
    "data_retention": {
        "months": 24,
    },
    "branding": {
        "primary_color": "#06b6d4",
        "logo_url": None,
    },
    "onboarding": {
        "completed_steps": [],
        "skipped_steps": [],
        "wizard_dismissed": False,
        "emails_sent": {},
    },
    "facilities": [],
    "crm": {
        "skip_prospect_stage": False,
        "disable_lead_delete": False,
        "quarterly_admit_target": 18,
        "facility_contact_email": "",
    },
}


def deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """
    Recursively merge override into base dict.

    - Dict values are merged recursively
    - All other values from override replace base values
    - Keys in base not present in override are preserved

    Returns a new dict (does not mutate inputs).
    """
    result = copy.deepcopy(base)
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def initialize_organization_settings(org) -> None:
    """
    Populate organization settings with defaults on registration.

    Called during the registration flow before db.commit().
    """
    org.settings = copy.deepcopy(DEFAULT_ORG_SETTINGS)
    logger.info(f"Initialized default settings for org {org.id}")


def ensure_default_settings(org) -> bool:
    """
    Ensure org has all default setting keys, adding any missing ones.

    Called lazily on profile access for existing orgs that may have been
    created before new default keys were added.

    Returns True if settings were updated (caller should commit), False otherwise.
    """
    if not org.settings:
        org.settings = copy.deepcopy(DEFAULT_ORG_SETTINGS)
        logger.info(f"Org {org.id} had empty settings, populated with defaults")
        return True

    merged = deep_merge(DEFAULT_ORG_SETTINGS, org.settings)
    if merged != org.settings:
        org.settings = merged
        logger.info(f"Org {org.id} settings updated with new default keys")
        return True

    return False
