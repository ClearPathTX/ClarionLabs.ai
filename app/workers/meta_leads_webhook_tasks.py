"""
Celery tasks for processing Meta leadgen webhook events.

When Meta sends a leadgen webhook, the API handler dispatches this task
to fetch the full lead data from the Meta Graph API and store it in
organization_meta_leads.
"""

import httpx
from datetime import datetime
from typing import Optional

from loguru import logger

from app.workers.celery_app import celery_app
from app.db.session import get_unscoped_session
from app.models.sqlalchemy_models import OrganizationMetaPage, OrganizationMetaLead
from app.core.pii_encryption import compute_pii_hash
from app.routes.meta_leads_api import parse_lead_fields, normalize_phone, normalize_state, parse_iso_datetime

META_GRAPH_API_URL = "https://graph.facebook.com/v21.0"


@celery_app.task(
    name="app.workers.meta_leads_webhook_tasks.fetch_and_store_meta_lead",
    bind=True,
    max_retries=3,
    default_retry_delay=60,
    acks_late=True,
)
def fetch_and_store_meta_lead(
    self,
    leadgen_id: str,
    page_id: str,
    form_id: Optional[str],
    organization_id: str,
    page_record_id: str,
):
    """Fetch a single lead from Meta Graph API and store in organization_meta_leads.

    Args:
        leadgen_id: The Meta lead ID from the webhook event
        page_id: The Facebook Page ID
        form_id: The lead form ID (may be None from webhook)
        organization_id: The organization that owns this page
        page_record_id: The OrganizationMetaPage record ID
    """
    db = get_unscoped_session()
    try:
        # Get page record for the access token
        page_record = db.query(OrganizationMetaPage).filter(
            OrganizationMetaPage.id == page_record_id
        ).first()

        if not page_record:
            logger.error(f"Page record {page_record_id} not found, cannot fetch lead {leadgen_id}")
            return

        page_token = page_record.get_page_access_token()
        if not page_token:
            logger.error(f"No page token for page {page_record_id}, cannot fetch lead {leadgen_id}")
            return

        # Check for duplicate before fetching from API
        existing = db.query(OrganizationMetaLead).filter(
            OrganizationMetaLead.organization_id == organization_id,
            OrganizationMetaLead.meta_lead_id == leadgen_id,
        ).first()

        if existing:
            logger.info(f"Lead {leadgen_id} already exists for org {organization_id}, skipping")
            return

        # Fetch lead data from Meta Graph API
        lead_data = _fetch_lead_from_meta(leadgen_id, page_token)
        if not lead_data:
            logger.error(f"Failed to fetch lead {leadgen_id} from Meta API")
            raise self.retry(exc=Exception(f"Meta API returned no data for lead {leadgen_id}"))

        # Parse the lead data
        field_data = lead_data.get("field_data", [])
        fields = parse_lead_fields(field_data)

        # Extract standard fields
        full_name = fields.get("full_name") or fields.get("full name")
        first_name = fields.get("first_name") or fields.get("first name")
        last_name = fields.get("last_name") or fields.get("last name")
        if not full_name and first_name:
            full_name = f"{first_name} {last_name or ''}".strip()

        email = fields.get("email")
        phone_raw = fields.get("phone_number") or fields.get("phone number") or fields.get("phone")
        phone_normalized = normalize_phone(phone_raw)

        state_raw = fields.get("state") or fields.get("state/region")
        state = normalize_state(state_raw)
        city = fields.get("city")
        zip_code = fields.get("zip_code") or fields.get("zip") or fields.get("postal_code")
        country = fields.get("country")

        # Compute PII hashes for dedup/search
        phone_hash = compute_pii_hash(phone_normalized, "phone") if phone_normalized else None
        email_hash_val = compute_pii_hash(email, "email") if email else None

        # Build form_responses dict (all non-standard fields)
        standard_keys = {
            "full_name", "full name", "first_name", "first name",
            "last_name", "last name", "email", "phone_number",
            "phone number", "phone", "state", "state/region",
            "city", "zip_code", "zip", "postal_code", "country",
        }
        form_responses = {k: v for k, v in fields.items() if k not in standard_keys}

        # Parse timestamps
        created_time = parse_iso_datetime(lead_data.get("created_time"))

        # Get form_id from lead data if not in webhook
        actual_form_id = form_id or lead_data.get("form_id")

        # Create the lead record
        meta_lead = OrganizationMetaLead(
            organization_id=organization_id,
            meta_lead_id=leadgen_id,
            form_id=actual_form_id,
            page_id=page_id,
            page_id_ref=page_record_id,
            ad_id=lead_data.get("ad_id"),
            ad_name=lead_data.get("ad_name"),
            adset_id=lead_data.get("adset_id"),
            adset_name=lead_data.get("adset_name"),
            campaign_id=lead_data.get("campaign_id"),
            campaign_name=lead_data.get("campaign_name"),
            form_name=lead_data.get("form_name"),
            full_name=full_name,
            first_name=first_name,
            last_name=last_name,
            email=email,
            phone_number=phone_normalized,
            phone_raw=phone_raw,
            phone_number_hash=phone_hash,
            email_hash=email_hash_val,
            city=city,
            state=state,
            zip_code=zip_code,
            country=country,
            form_responses=form_responses if form_responses else None,
            platform=lead_data.get("platform", "fb"),
            is_organic=lead_data.get("is_organic", False),
            created_time=created_time,
            status="new",
        )

        # Use savepoint for safe insert (duplicate key protection)
        try:
            db.begin_nested()
            db.add(meta_lead)
            db.flush()
            db.commit()  # Commit the savepoint

            # Update page record stats
            page_record.last_lead_received_at = datetime.utcnow()
            page_record.leads_count = (page_record.leads_count or 0) + 1
            db.commit()

            logger.info(
                f"Stored meta lead {leadgen_id} for org {organization_id} "
                f"(page={page_id}, form={actual_form_id})"
            )
        except Exception as dup_err:
            db.rollback()
            if "uq_org_meta_lead_id" in str(dup_err) or "unique" in str(dup_err).lower():
                logger.info(f"Duplicate lead {leadgen_id} for org {organization_id}, skipping")
            else:
                raise

    except Exception as e:
        db.rollback()
        logger.error(f"Error processing lead {leadgen_id}: {e}")
        raise self.retry(exc=e)
    finally:
        db.close()


def _fetch_lead_from_meta(leadgen_id: str, page_token: str) -> Optional[dict]:
    """Fetch lead data from Meta Graph API.

    Args:
        leadgen_id: The Meta lead ID
        page_token: The page access token

    Returns:
        Lead data dict or None on failure
    """
    url = f"{META_GRAPH_API_URL}/{leadgen_id}"
    params = {
        "access_token": page_token,
        "fields": "id,created_time,ad_id,ad_name,adset_id,adset_name,"
                  "campaign_id,campaign_name,form_id,form_name,"
                  "field_data,platform,is_organic",
    }

    try:
        with httpx.Client(timeout=30) as client:
            response = client.get(url, params=params)

            if response.status_code == 200:
                return response.json()

            error_data = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
            error_code = error_data.get("error", {}).get("code")
            error_msg = error_data.get("error", {}).get("message", response.text)

            logger.error(
                f"Meta API error fetching lead {leadgen_id}: "
                f"status={response.status_code}, code={error_code}, msg={error_msg}"
            )

            # Token-related errors — don't retry
            if error_code in (190, 102):
                logger.error(f"Token error for lead {leadgen_id}, not retrying")
                return None

            return None

    except httpx.TimeoutException:
        logger.error(f"Timeout fetching lead {leadgen_id} from Meta API")
        return None
    except Exception as e:
        logger.error(f"Exception fetching lead {leadgen_id}: {e}")
        return None
