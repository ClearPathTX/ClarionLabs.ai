"""
Celery tasks for processing Meta leadgen webhook events.

When Meta sends a leadgen webhook, the API handler dispatches this task
to fetch the full lead data from the Meta Graph API and store it in
organization_meta_leads.

Also includes a backfill task that fetches all historical leads from
a page's lead forms when first connected (or on-demand).
"""

import time
import json
import httpx
from datetime import datetime
from typing import Optional, List

from loguru import logger

from app.workers.celery_app import celery_app
from app.db.session import get_unscoped_session
from app.models.sqlalchemy_models import (
    Facility,
    MetaAdsCampaign,
    OrganizationMetaPage,
    OrganizationMetaLead,
)
from app.services.facility_resolver import FacilityResolver
from app.core.pii_encryption import compute_pii_hash
from app.routes.meta_leads_api import parse_lead_fields, normalize_phone, normalize_state, parse_iso_datetime


def _resolve_meta_lead_facility(
    db,
    *,
    organization_id: str,
    campaign_id: Optional[str],
    resolver: FacilityResolver,
) -> Optional[str]:
    """Resolve which facility a Meta lead belongs to (Phase 4, ticket 4.3).

    Order:
      1. If campaign_id is set and we know its account, ask the resolver
         (campaign-override > account-default).
      2. Fall back to the organization's default facility row.
      3. None if neither — downstream backfill will fix.
    """
    if campaign_id:
        try:
            account_id = (
                db.query(MetaAdsCampaign.account_id)
                .filter(MetaAdsCampaign.campaign_id == str(campaign_id))
                .scalar()
            )
        except Exception as e:
            logger.warning(
                f"[META-WEBHOOK] campaign→account lookup failed for "
                f"campaign_id={campaign_id}: {e}"
            )
            account_id = None
        if account_id:
            try:
                resolved = resolver.resolve_campaign_to_facility(
                    "meta", account_id, str(campaign_id)
                )
                if resolved:
                    return resolved
            except Exception as e:
                logger.warning(
                    f"[META-WEBHOOK] FacilityResolver failed for "
                    f"campaign={campaign_id}: {e}"
                )

    # Fallback: organization's default facility.
    try:
        default_fac = (
            db.query(Facility.id)
            .filter(
                Facility.organization_id == organization_id,
                Facility.is_default == True,  # noqa: E712
                Facility.is_active == True,  # noqa: E712
            )
            .scalar()
        )
        return default_fac
    except Exception as e:
        logger.warning(
            f"[META-WEBHOOK] default-facility lookup failed for org "
            f"{organization_id}: {e}"
        )
        return None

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
    from app.services.demo_service import is_demo_org
    if is_demo_org(organization_id):
        logger.info(f"Skipping fetch_and_store_meta_lead for demo organization {organization_id}")
        return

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

        # Phase 4 rearchitect — facility is derived at READ time from
        # campaign_id → account → override, NOT stamped on this row.
        # The resolver is still warm-loaded so the CRM-side stamping
        # (see create_prospect_from_source below) and the 4.7
        # unmapped-campaign notification can use it without an extra
        # DB round-trip.
        resolver = FacilityResolver.warm_for_org(db, organization_id)
        resolved_facility_id = _resolve_meta_lead_facility(
            db,
            organization_id=organization_id,
            campaign_id=lead_data.get("campaign_id"),
            resolver=resolver,
        )

        # Create the lead record (no facility_id — derived at read time)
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

            # ── Phase 4.7 — unmapped-campaign notification ──────────
            # If the campaign is new to a shared Meta account (an account
            # that already has at least one override row), alert org
            # admins so they can route it. Safe: fails silently.
            try:
                campaign_id_for_notify = lead_data.get("campaign_id")
                if campaign_id_for_notify:
                    account_id_for_notify = (
                        db.query(MetaAdsCampaign.account_id)
                        .filter(MetaAdsCampaign.campaign_id == str(campaign_id_for_notify))
                        .scalar()
                    )
                    if account_id_for_notify:
                        from app.services.facility_notification_service import (
                            notify_unmapped_campaign,
                        )
                        notify_unmapped_campaign(
                            db,
                            organization_id=organization_id,
                            platform="meta",
                            account_id=account_id_for_notify,
                            campaign_id=str(campaign_id_for_notify),
                            campaign_name=lead_data.get("campaign_name"),
                        )
                        db.commit()
            except Exception as notify_err:
                logger.warning(
                    f"unmapped_campaign notify failed for org {organization_id} "
                    f"campaign={lead_data.get('campaign_id')}: {notify_err}"
                )

            # ── Create linked CRM prospect ──────────────────────────
            try:
                from app.services.crm_prospect_intake import create_prospect_from_source

                crm_lead, crm_action = create_prospect_from_source(
                    db=db,
                    org_id=organization_id,
                    facility_id=resolved_facility_id,
                    contact_name=full_name,
                    contact_phone=phone_normalized,
                    contact_email=email,
                    contact_city=city,
                    contact_state=state,
                    contact_zip=zip_code,
                    lead_source="Meta Ads",
                    attribution_channel="meta",
                    match_method="phone" if phone_hash else "none",
                    facebook_lead_id=leadgen_id,
                    campaign_id=lead_data.get("campaign_id"),
                    campaign_name=lead_data.get("campaign_name"),
                    facility_name=lead_data.get("form_name"),
                    notes=f"Auto-created from Meta lead form: {lead_data.get('form_name', 'Unknown')}",
                    meta_lead_record_id=meta_lead.id,
                )
                db.commit()
                logger.info(
                    f"CRM prospect {crm_lead.id} ({crm_action}) "
                    f"linked to meta lead {leadgen_id}"
                )
            except Exception as crm_err:
                logger.warning(
                    f"Failed to create CRM prospect for meta lead {leadgen_id}: {crm_err}"
                )
                db.rollback()
                # Don't fail the whole task — OrganizationMetaLead was already saved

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
                  "campaign_id,campaign_name,form_id,"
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


# =============================================================================
# Historical Backfill Task
# =============================================================================


def _fetch_form_leads_for_org(
    form_id: str,
    page_token: str,
    since_timestamp: Optional[int] = None,
    until_timestamp: Optional[int] = None,
) -> List[dict]:
    """Fetch all leads from a form using the org's page token with cursor pagination.

    Args:
        form_id: The Meta lead form ID
        page_token: The page access token (decrypted)
        since_timestamp: Unix timestamp — only fetch leads created after this time
        until_timestamp: Unix timestamp — only fetch leads created before this time

    Returns:
        List of lead data dicts from Meta API
    """
    url = f"{META_GRAPH_API_URL}/{form_id}/leads"
    params = {
        "access_token": page_token,
        "fields": "id,created_time,ad_id,ad_name,adset_id,adset_name,"
                  "campaign_id,campaign_name,form_id,form_name,"
                  "field_data,platform,is_organic",
        "limit": "100",
    }

    # Build time filter
    filters = []
    if since_timestamp:
        filters.append(
            {"field": "time_created", "operator": "GREATER_THAN", "value": str(since_timestamp)}
        )
    if until_timestamp:
        filters.append(
            {"field": "time_created", "operator": "LESS_THAN", "value": str(until_timestamp)}
        )
    if filters:
        params["filtering"] = json.dumps(filters)

    all_leads = []
    try:
        with httpx.Client(timeout=60.0) as client:
            while url:
                if params:
                    response = client.get(url, params=params)
                else:
                    response = client.get(url)

                if response.status_code != 200:
                    error_data = response.json() if response.headers.get(
                        "content-type", ""
                    ).startswith("application/json") else {}
                    error_msg = error_data.get("error", {}).get("message", response.text)
                    logger.error(
                        f"Meta API error fetching leads from form {form_id}: "
                        f"status={response.status_code}, msg={error_msg}"
                    )
                    break

                data = response.json()
                leads = data.get("data", [])
                all_leads.extend(leads)

                # Cursor pagination
                paging = data.get("paging", {})
                url = paging.get("next")
                params = None  # next URL includes all params

                if url:
                    time.sleep(0.3)  # Rate limit courtesy

    except Exception as e:
        logger.error(f"Error fetching leads from form {form_id}: {e}")

    return all_leads


@celery_app.task(
    name="app.workers.meta_leads_webhook_tasks.backfill_meta_leads_for_page",
    bind=True,
    max_retries=2,
    default_retry_delay=120,
    soft_time_limit=1800,
    time_limit=2100,
    acks_late=True,
)
def backfill_meta_leads_for_page(
    self,
    page_record_id: str,
    organization_id: str,
    since_timestamp: Optional[int] = None,
    until_timestamp: Optional[int] = None,
):
    """Backfill historical leads from all forms on a connected page.

    Fetches lead forms for the page, then paginates through all leads
    on each form. Deduplicates against existing records. Runs automatically
    after page subscription and can be triggered on-demand via API.

    Args:
        page_record_id: The OrganizationMetaPage record ID
        organization_id: The organization that owns this page
        since_timestamp: Unix timestamp — fetch leads created after this time.
                        If None, fetches all available leads (up to ~2 years).
        until_timestamp: Unix timestamp — fetch leads created before this time.
                        If None, defaults to now.
    """
    from app.services.demo_service import is_demo_org
    if is_demo_org(organization_id):
        logger.info(f"Skipping backfill_meta_leads_for_page for demo organization {organization_id}")
        return {"skipped": "demo_org"}

    db = get_unscoped_session()
    total_synced = 0
    total_skipped = 0
    total_errors = 0
    forms_processed = 0

    try:
        # Load page record and decrypt token
        page_record = db.query(OrganizationMetaPage).filter(
            OrganizationMetaPage.id == page_record_id
        ).first()

        if not page_record:
            logger.error(f"Backfill: page record {page_record_id} not found")
            return {"error": "page_record_not_found"}

        page_token = page_record.get_page_access_token()
        if not page_token:
            logger.error(f"Backfill: no page token for page {page_record_id}")
            return {"error": "no_page_token"}

        page_id = page_record.page_id
        page_name = page_record.page_name or page_id

        logger.info(
            f"Backfill starting: page={page_name} ({page_id}), org={organization_id}, "
            f"since={since_timestamp}, until={until_timestamp}"
        )

        # Step 1: Fetch lead forms for this page
        logger.info(f"Backfill: fetching lead forms for page {page_id}")
        forms = _fetch_page_lead_forms(page_id, page_token)
        if not forms:
            logger.warning(
                f"Backfill: no lead forms found for page {page_id}. "
                f"Ensure the token has leads_retrieval Advanced Access permission."
            )
            return {"forms_processed": 0, "synced": 0, "skipped": 0, "errors": 0}

        logger.info(f"Backfill: found {len(forms)} lead form(s) for page {page_name}")

        # Step 2: Process each form
        for form in forms:
            form_id = form.get("id")
            form_name = form.get("name", "Unknown Form")
            forms_processed += 1

            logger.info(f"Backfill: processing form '{form_name}' ({form_id})")

            # Fetch all leads from this form
            leads = _fetch_form_leads_for_org(
                form_id, page_token, since_timestamp, until_timestamp
            )

            if not leads:
                logger.info(f"Backfill: no leads found for form {form_id}")
                continue

            logger.info(f"Backfill: fetched {len(leads)} lead(s) from form '{form_name}'")

            # Bulk check which leads already exist
            lead_ids = [str(lead.get("id")) for lead in leads if lead.get("id")]
            existing_ids = set()
            if lead_ids:
                existing_rows = (
                    db.query(OrganizationMetaLead.meta_lead_id)
                    .filter(
                        OrganizationMetaLead.organization_id == organization_id,
                        OrganizationMetaLead.meta_lead_id.in_(lead_ids),
                    )
                    .all()
                )
                existing_ids = {row[0] for row in existing_rows}

            # Process each lead
            for lead_data in leads:
                meta_lead_id = str(lead_data.get("id"))
                if not meta_lead_id:
                    total_errors += 1
                    continue

                # Skip duplicates
                if meta_lead_id in existing_ids:
                    total_skipped += 1
                    continue

                try:
                    _store_backfill_lead(
                        db, lead_data, meta_lead_id, organization_id,
                        page_id, page_record_id, form_id,
                    )
                    total_synced += 1
                    existing_ids.add(meta_lead_id)  # Track for intra-batch dedup
                except Exception as lead_err:
                    if "unique" in str(lead_err).lower() or "uq_org_meta_lead_id" in str(lead_err):
                        db.rollback()
                        total_skipped += 1
                    else:
                        db.rollback()
                        total_errors += 1
                        logger.error(f"Backfill: error storing lead {meta_lead_id}: {lead_err}")

            # Small delay between forms
            time.sleep(0.5)

        # Update page record stats
        if total_synced > 0:
            page_record.leads_count = (page_record.leads_count or 0) + total_synced
            page_record.last_lead_received_at = datetime.utcnow()
            db.commit()

        result = {
            "page_id": page_id,
            "page_name": page_name,
            "forms_processed": forms_processed,
            "synced": total_synced,
            "skipped": total_skipped,
            "errors": total_errors,
        }
        logger.info(f"Backfill complete for page {page_name}: {result}")
        return result

    except Exception as e:
        db.rollback()
        logger.error(f"Backfill failed for page {page_record_id}: {e}")
        raise self.retry(exc=e)
    finally:
        db.close()


def _fetch_page_lead_forms(page_id: str, page_token: str) -> List[dict]:
    """Fetch all lead gen forms for a page."""
    url = f"{META_GRAPH_API_URL}/{page_id}/leadgen_forms"
    params = {
        "access_token": page_token,
        "fields": "id,name",
        "limit": "100",
    }

    all_forms = []
    try:
        with httpx.Client(timeout=30.0) as client:
            while url:
                if params:
                    response = client.get(url, params=params)
                else:
                    response = client.get(url)

                if response.status_code != 200:
                    logger.error(
                        f"Failed to fetch lead forms for page {page_id}: "
                        f"status={response.status_code}, body={response.text[:500]}"
                    )
                    break

                data = response.json()
                all_forms.extend(data.get("data", []))
                url = data.get("paging", {}).get("next")
                params = None
    except Exception as e:
        logger.error(f"Error fetching lead forms for page {page_id}: {e}")

    return all_forms


def _store_backfill_lead(
    db,
    lead_data: dict,
    meta_lead_id: str,
    organization_id: str,
    page_id: str,
    page_record_id: str,
    form_id: str,
):
    """Parse and store a single lead from backfill data. Reuses the same
    field parsing logic as the webhook task."""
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

    phone_hash = compute_pii_hash(phone_normalized, "phone") if phone_normalized else None
    email_hash_val = compute_pii_hash(email, "email") if email else None

    standard_keys = {
        "full_name", "full name", "first_name", "first name",
        "last_name", "last name", "email", "phone_number",
        "phone number", "phone", "state", "state/region",
        "city", "zip_code", "zip", "postal_code", "country",
    }
    form_responses = {k: v for k, v in fields.items() if k not in standard_keys}

    created_time = parse_iso_datetime(lead_data.get("created_time"))
    actual_form_id = form_id or lead_data.get("form_id")

    meta_lead = OrganizationMetaLead(
        organization_id=organization_id,
        meta_lead_id=meta_lead_id,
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

    db.begin_nested()
    db.add(meta_lead)
    db.flush()
    db.commit()  # Commit the savepoint

    # Create linked CRM prospect (same pattern as webhook task)
    try:
        from app.services.crm_prospect_intake import create_prospect_from_source

        crm_lead, _ = create_prospect_from_source(
            db=db,
            org_id=organization_id,
            contact_name=full_name,
            contact_phone=phone_normalized,
            contact_email=email,
            contact_city=city,
            contact_state=state,
            contact_zip=zip_code,
            lead_source="Meta Ads",
            attribution_channel="meta",
            match_method="phone" if phone_hash else "none",
            facebook_lead_id=meta_lead_id,
            campaign_id=lead_data.get("campaign_id"),
            campaign_name=lead_data.get("campaign_name"),
            facility_name=lead_data.get("form_name"),
            notes=f"Auto-created from Meta backfill: {lead_data.get('form_name', 'Unknown')}",
            meta_lead_record_id=meta_lead.id,
        )
        db.commit()
    except Exception as crm_err:
        logger.warning(f"Failed to create CRM prospect for backfill lead {meta_lead_id}: {crm_err}")
        db.rollback()
