"""
Change History API - Track Google Ads changes and their outcomes over time

Uses google_ads_change_events table from marketing database (clarion_postgres).
"""
import re
import json
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import text
from typing import Optional, List, Tuple
from datetime import datetime, timedelta
from pydantic import BaseModel
from loguru import logger

from app.core.pii_encryption import decrypt_pii, compute_pii_hash
from app.db.session import get_db
from app.core.security import get_current_active_user
from app.models.sqlalchemy_models import User
from app.integrations.google_ads_client import get_google_ads_client
from app.workers.recommendation_linkage_tasks import process_user_match_confirmation
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

router = APIRouter(prefix="/change-history", tags=["Change History"])

# Customer ID to Account Name mapping
# Based on campaign naming patterns in the database
CUSTOMER_ACCOUNT_NAMES = {
    "3330954191": "SA / VP",
    "3362544966": "Wellness Haven",
    "4505060346": "Forward Recovery",
    "4777502421": "Search Bid Test",
    "5700925913": "Flagler Health",
    "7525788799": "CPTS Search",
    "9149218445": "Flagler NonBranded",
}

# Google Ads Geo Target Constant IDs to Location Names
# Source: https://developers.google.com/google-ads/api/reference/data/geotargets
GEO_TARGET_LOCATIONS = {
    # US States
    "21133": "Alabama",
    "21132": "Alaska",
    "21136": "Arizona",
    "21135": "Arkansas",
    "21137": "California",
    "21138": "Colorado",
    "21139": "Connecticut",
    "21140": "Delaware",
    "21141": "District of Columbia",
    "21142": "Florida",
    "21143": "Georgia",
    "21144": "Hawaii",
    "21145": "Idaho",
    "21146": "Illinois",
    "21147": "Indiana",
    "21148": "Iowa",
    "21149": "Kansas",
    "21150": "Kentucky",
    "21151": "Louisiana",
    "21152": "Maine",
    "21153": "Maryland",
    "21154": "Massachusetts",
    "21155": "Michigan",
    "21156": "Minnesota",
    "21157": "Mississippi",
    "21158": "Missouri",
    "21159": "Montana",
    "21160": "Nebraska",
    "21161": "Nevada",
    "21162": "New Hampshire",
    "21163": "New Jersey",
    "21164": "New Mexico",
    "21165": "New York",
    "21166": "North Carolina",
    "21167": "North Dakota",
    "21168": "Ohio",
    "21169": "Oklahoma",
    "21170": "Oregon",
    "21171": "Pennsylvania",
    "21172": "Rhode Island",
    "21173": "South Carolina",
    "21174": "South Dakota",
    "21175": "Tennessee",
    "21176": "Texas",
    "21177": "Utah",
    "21178": "Vermont",
    "21179": "Virginia",
    "21180": "Washington",
    "21181": "West Virginia",
    "21182": "Wisconsin",
    "21183": "Wyoming",
    # Countries
    "2840": "United States",
    "2124": "Canada",
    "2826": "United Kingdom",
    "2036": "Australia",
    # Major US Cities/Metro Areas (common ones)
    "1014221": "Miami, FL",
    "1014226": "Orlando, FL",
    "1014210": "Tampa, FL",
    "1014212": "Jacksonville, FL",
    "1022744": "Fort Lauderdale, FL",
    "1014895": "Palm Beach, FL",
    "1014129": "New York, NY",
    "1014127": "Los Angeles, CA",
    "1014128": "Chicago, IL",
    "1014130": "Houston, TX",
    "1014131": "Phoenix, AZ",
    "1014132": "Philadelphia, PA",
    "1014133": "San Antonio, TX",
    "1014134": "San Diego, CA",
    "1014135": "Dallas, TX",
    "1014136": "San Jose, CA",
    "1014137": "Austin, TX",
    "1014205": "Atlanta, GA",
    "1014213": "Denver, CO",
    "1014214": "Boston, MA",
    "1014215": "Seattle, WA",
}


def get_location_name(criterion_id: str) -> Optional[str]:
    """Get friendly location name for a geo target criterion ID."""
    if not criterion_id:
        return None
    return GEO_TARGET_LOCATIONS.get(str(criterion_id))


def get_account_name(customer_id: str) -> str:
    """Get friendly account name for a customer ID."""
    if not customer_id:
        return "Unknown"
    return CUSTOMER_ACCOUNT_NAMES.get(str(customer_id), f"Account {customer_id}")


def extract_ids_from_resource_name(resource_name: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Extract ad_group_id and criterion_id from a resource name like:
    customers/5700925913/adGroupCriteria/195347034904~495330786
    Returns: (ad_group_id, criterion_id) = ("195347034904", "495330786")
    """
    if not resource_name:
        return None, None
    if '~' in resource_name:
        # Format: customers/{customer_id}/adGroupCriteria/{ad_group_id}~{criterion_id}
        parts = resource_name.split('~')
        if len(parts) == 2:
            criterion_id = parts[1]
            # Extract ad_group_id from the part before ~
            ad_group_part = parts[0]
            # The ad_group_id is after the last /
            ad_group_id = ad_group_part.split('/')[-1] if '/' in ad_group_part else ad_group_part
            return ad_group_id, criterion_id
    return None, None


def extract_criterion_id(resource_name: str) -> Optional[str]:
    """
    Extract criterion ID from a resource name like:
    customers/5700925913/adGroupCriteria/195347034904~495330786
    Returns: 495330786
    """
    _, criterion_id = extract_ids_from_resource_name(resource_name)
    return criterion_id


def lookup_keyword_text(marketing_db: Session, customer_id: str, criterion_id: str) -> Optional[str]:
    """
    Look up the keyword text from keyword_performance table using the criterion ID.
    """
    try:
        query = """
            SELECT DISTINCT keyword_text, match_type
            FROM keyword_performance
            WHERE customer_id = :customer_id
            AND ad_group_criterion_id = :criterion_id
            LIMIT 1
        """
        result = marketing_db.execute(text(query), {
            "customer_id": customer_id,
            "criterion_id": criterion_id
        }).fetchone()

        if result and result[0]:
            keyword_text = result[0]
            match_type = result[1] if len(result) > 1 else None
            if match_type:
                return f"{keyword_text} ({match_type})"
            return keyword_text
        return None
    except Exception as e:
        logger.debug(f"Could not lookup keyword text from database: {e}")
        return None


def lookup_keyword_from_google_ads(customer_id: str, change_resource_name: str) -> Optional[dict]:
    """
    Look up keyword details directly from Google Ads API using criterion ID.
    This is a fallback when database lookup fails.

    Args:
        customer_id: Google Ads customer ID
        change_resource_name: Resource name like customers/.../adGroupCriteria/123~456

    Returns:
        Dictionary with keyword_text, match_type, etc. or None
    """
    try:
        client = get_google_ads_client(customer_id=customer_id)
        if not client:
            logger.debug("Google Ads client not configured, skipping API lookup")
            return None

        ad_group_id, criterion_id = extract_ids_from_resource_name(change_resource_name)
        if not ad_group_id or not criterion_id:
            return None

        result = client.get_keyword_by_criterion_id(
            customer_id=customer_id,
            ad_group_id=ad_group_id,
            criterion_id=criterion_id
        )

        if result and result.get("found"):
            logger.info(f"Found keyword from Google Ads API: {result.get('keyword_text')}")
            return result

        return None
    except Exception as e:
        logger.debug(f"Could not lookup keyword from Google Ads API: {e}")
        return None


def enrich_changes_with_keyword(
    changes: list,
    change_resource_type: str,
    change_resource_name: str,
    customer_id: str,
    marketing_db: Session
) -> list:
    """
    For Ad Group Criterion changes, look up and add the keyword text.

    Tries database first, then falls back to Google Ads API.
    """
    if change_resource_type != 'Ad Group Criterion':
        return changes

    criterion_id = extract_criterion_id(change_resource_name)
    if not criterion_id:
        return changes

    # Check if keyword info is already present
    has_keyword = any(c.get('field') in ['keyword', 'keyword_text'] for c in changes)
    if has_keyword:
        return changes

    # First try database lookup
    keyword_text = lookup_keyword_text(marketing_db, customer_id, criterion_id)

    # If database lookup fails, try Google Ads API
    if not keyword_text:
        keyword_info = lookup_keyword_from_google_ads(customer_id, change_resource_name)
        if keyword_info:
            keyword_text = keyword_info.get('keyword_text')
            match_type = keyword_info.get('match_type')
            if match_type and keyword_text:
                keyword_text = f"{keyword_text} ({match_type})"

    if keyword_text:
        changes = list(changes)  # Make a copy
        changes.insert(0, {
            'field': 'keyword',
            'old': None,
            'new': keyword_text
        })

    return changes


class ChangeEventResponse(BaseModel):
    id: int
    resource_name: str
    change_date_time: datetime
    user_email: Optional[str] = None
    client_type: Optional[str] = None
    change_resource_type: Optional[str] = None
    change_resource_name: Optional[str] = None
    operation: Optional[str] = None
    customer_id: Optional[str] = None
    account_name: Optional[str] = None
    changes: Optional[list] = None
    created_at: Optional[datetime] = None
    # Campaign/Ad Group info from google_ads_change_events
    campaign_id: Optional[int] = None
    campaign_name: Optional[str] = None
    ad_group_id: Optional[int] = None
    ad_group_name: Optional[str] = None
    # Performance metrics
    impressions_before: Optional[int] = None
    impressions_after: Optional[int] = None
    clicks_before: Optional[int] = None
    clicks_after: Optional[int] = None
    cost_before: Optional[float] = None
    cost_after: Optional[float] = None
    conversions_before: Optional[float] = None
    conversions_after: Optional[float] = None
    # Change percentages
    impressions_change_pct: Optional[float] = None
    clicks_change_pct: Optional[float] = None
    cost_change_pct: Optional[float] = None
    conversions_change_pct: Optional[float] = None
    outcome_score: Optional[str] = None

    class Config:
        from_attributes = True


class ChangeHistoryResponse(BaseModel):
    changes: List[ChangeEventResponse]
    total: int
    page: int
    page_size: int


class ChangeHistoryStats(BaseModel):
    total_changes: int
    changes_by_type: dict
    changes_by_user: dict
    changes_by_operation: dict


def parse_protobuf_text(text) -> dict:
    """
    Parse protobuf text format into a flat dictionary.
    Handles nested structures like:
    campaign_criterion {
      resource_name: "customers/123/campaignCriteria/456"
      keyword {
        text: "rehab near me"
        match_type: EXACT
      }
    }

    Returns a flat dict where nested fields are stored by their leaf key name.
    Also extracts contextual information for nested blocks (age_range, income_range, etc.)

    Input can be:
    - A string containing protobuf text
    - A JSON string like '{"data": "protobuf text..."}'
    - A dict like {"data": "protobuf text..."} (from PostgreSQL JSON column)
    """
    if not text:
        return {}

    # Handle dict input from PostgreSQL JSON column (e.g., {"data": "protobuf text..."})
    if isinstance(text, dict):
        if 'data' in text:
            text = text['data']
        else:
            return {}

    # At this point text should be a string
    if not isinstance(text, str):
        return {}

    # Handle JSON string wrapped protobuf text (e.g., '{"data": "protobuf text..."}')
    if text.strip().startswith('{') and '"data"' in text:
        try:
            json_obj = json.loads(text)
            if isinstance(json_obj, dict) and 'data' in json_obj:
                text = json_obj['data']
        except json.JSONDecodeError:
            pass  # Not valid JSON, continue with original text

    result = {}

    # Extract ALL key: value pairs with regex (ignores nesting structure)
    # Match: key: "value" or key: NUMBER or key: ENUM_VALUE or key: true/false
    simple_pattern = r'(\w+):\s*(?:"([^"]*)"|([\d.-]+)|([A-Z_]+)|(\btrue\b|\bfalse\b))'

    for match in re.finditer(simple_pattern, text):
        key = match.group(1)
        # Get the matched value (string, number, enum, or boolean)
        value = match.group(2) or match.group(3) or match.group(4) or match.group(5)
        if value:
            result[key] = value

    # Special handling for demographic targeting blocks (age_range, income_range, gender, etc.)
    # These have nested blocks like: age_range { type_: AGE_RANGE_18_24 }
    demographic_blocks = ['age_range', 'income_range', 'gender', 'parental_status']
    for block_type in demographic_blocks:
        block_pattern = rf'{block_type}\s*\{{\s*type_:\s*([A-Z_0-9]+)\s*\}}'
        block_match = re.search(block_pattern, text)
        if block_match:
            # Store the full type value under the block name (e.g., age_range: AGE_RANGE_18_24)
            result[block_type] = block_match.group(1)

    return result


def parse_changes_from_protobuf(old_text: str, new_text: str, changed_fields: list) -> list:
    """
    Parse old/new protobuf text into a list of changes for the frontend.
    The old_resource_json and new_resource_json columns contain protobuf text format,
    not actual JSON.
    """
    changes = []

    # Parse protobuf text to flat dicts
    old_data = parse_protobuf_text(old_text) if old_text else {}
    new_data = parse_protobuf_text(new_text) if new_text else {}

    # Track which fields we've already added
    added_fields = set()

    # Process the explicitly changed fields
    for field in (changed_fields or []):
        # Get the last part of the field name for lookup (e.g., "keyword.text" -> "text")
        field_parts = field.split('.')
        field_name = field_parts[-1] if field_parts else field

        old_val = old_data.get(field_name)
        new_val = new_data.get(field_name)

        # For CREATE operations, old is usually empty
        # For REMOVE operations, new is usually empty
        # Always include the field if we have at least one value
        changes.append({
            "field": field_name,
            "old": str(old_val) if old_val is not None else None,
            "new": str(new_val) if new_val is not None else None
        })
        added_fields.add(field_name)

    # Also include demographic targeting fields if present in the data but not in changed_fields
    # These are important for CREATE operations where we want to show what type of targeting was added
    demographic_fields = ['age_range', 'income_range', 'gender', 'parental_status']
    for demo_field in demographic_fields:
        if demo_field not in added_fields:
            old_val = old_data.get(demo_field)
            new_val = new_data.get(demo_field)
            if old_val or new_val:
                changes.append({
                    "field": demo_field,
                    "old": str(old_val) if old_val is not None else None,
                    "new": str(new_val) if new_val is not None else None
                })

    return changes


@router.get("/events", response_model=ChangeHistoryResponse)
async def get_change_events(
    customer_id: Optional[str] = Query(None, description="Filter by customer ID"),
    user_email: Optional[str] = Query(None, description="Filter by user email"),
    change_type: Optional[str] = Query(None, description="Filter by change resource type"),
    operation: Optional[str] = Query(None, description="Filter by operation (CREATE, UPDATE, DELETE)"),
    start_date: Optional[str] = Query(None, description="Start date (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="End date (YYYY-MM-DD)"),
    outcome: Optional[str] = Query(None, description="Filter by outcome (positive, negative, neutral)"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=10, le=100),
    sort_by: str = Query("change_date_time", description="Sort field"),
    sort_order: str = Query("desc", description="Sort order (asc, desc)"),
    current_user: User = Depends(get_current_active_user),
    marketing_db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get change events from google_ads_change_events with optional filtering and performance outcomes.
    """
    try:
        # Build the base query using google_ads_change_events from marketing DB
        # Filter out IP exclusion changes (ip_block in old/new resource JSON)
        query = """
            SELECT
                ce.id,
                ce.resource_name,
                ce.change_date_time,
                ce.user_email,
                ce.client_type,
                ce.change_resource_type,
                ce.change_resource_name,
                ce.resource_change_operation as operation,
                ce.customer_id::text,
                ce.changed_fields,
                ce.old_resource_json,
                ce.new_resource_json,
                ce.synced_at as created_at,
                ce.campaign_id,
                ce.campaign_name,
                ce.ad_group_id,
                ce.ad_group_name
            FROM google_ads_change_events ce
            WHERE 1=1
            AND (ce.old_resource_json::text NOT LIKE '%ip_block%' OR ce.old_resource_json IS NULL)
            AND (ce.new_resource_json::text NOT LIKE '%ip_block%' OR ce.new_resource_json IS NULL)
            AND ce.organization_id = :org_id
        """

        params = {"org_id": str(ctx.org_id)}

        # Apply filters
        if customer_id:
            query += " AND ce.customer_id = :customer_id"
            params["customer_id"] = int(customer_id)

        if user_email:
            email_hash = compute_pii_hash(user_email, "email")
            if email_hash:
                query += " AND ce.user_email_hash = :user_email_hash"
                params["user_email_hash"] = email_hash
            else:
                query += " AND 1=0"  # No hash key = no results

        if change_type:
            query += " AND ce.change_resource_type = :change_type"
            params["change_type"] = change_type

        if operation:
            query += " AND ce.resource_change_operation = :operation"
            params["operation"] = operation

        if start_date:
            query += " AND ce.change_date_time >= :start_date"
            params["start_date"] = start_date

        if end_date:
            query += " AND ce.change_date_time <= :end_date"
            params["end_date"] = end_date + " 23:59:59"

        # Count total
        count_query = "SELECT COUNT(*) FROM (" + query + ") as counted"
        total_result = marketing_db.execute(text(count_query), params).scalar()
        total = total_result or 0

        # Apply sorting
        valid_sort_fields = ["change_date_time", "user_email_hash", "change_resource_type", "resource_change_operation", "customer_id", "campaign_name"]
        if sort_by not in valid_sort_fields:
            sort_by = "change_date_time"
        sort_direction = "DESC" if sort_order.lower() == "desc" else "ASC"
        query += " ORDER BY ce." + sort_by + " " + sort_direction

        # Apply pagination
        offset = (page - 1) * page_size
        query += " LIMIT :limit OFFSET :offset"
        params["limit"] = page_size
        params["offset"] = offset

        # Execute query
        result = marketing_db.execute(text(query), params)
        rows = result.fetchall()

        changes = []
        for row in rows:
            change_resource_type = row[5]
            change_resource_name = row[6]
            cust_id = str(row[8]) if row[8] else None

            # Parse changes from protobuf text fields
            # changed_fields is stored as JSON string in DB, need to parse it
            changed_fields_raw = row[9]
            if changed_fields_raw:
                if isinstance(changed_fields_raw, str):
                    try:
                        changed_fields = json.loads(changed_fields_raw)
                    except json.JSONDecodeError:
                        changed_fields = []
                elif isinstance(changed_fields_raw, list):
                    changed_fields = changed_fields_raw
                else:
                    changed_fields = []
            else:
                changed_fields = []

            old_text = row[10] or ""
            new_text = row[11] or ""
            changes_data = parse_changes_from_protobuf(old_text, new_text, changed_fields)

            # For criterion changes, extract and add the criterion_id and location name
            # This helps the frontend show location names for bid adjustments
            if change_resource_type in ('AD_GROUP_CRITERION', 'CAMPAIGN_CRITERION') and change_resource_name:
                _, criterion_id = extract_ids_from_resource_name(change_resource_name)
                if criterion_id:
                    changes_data = list(changes_data)

                    # Add criterion_id if not already present
                    has_criterion_id = any(c.get('field') == 'criterion_id' for c in changes_data)
                    if not has_criterion_id:
                        changes_data.append({
                            'field': 'criterion_id',
                            'old': None,
                            'new': criterion_id
                        })

                    # Look up and add location name if available
                    location_name = get_location_name(criterion_id)
                    if location_name:
                        has_location = any(c.get('field') == 'location_name' for c in changes_data)
                        if not has_location:
                            changes_data.append({
                                'field': 'location_name',
                                'old': None,
                                'new': location_name
                            })

            # Enrich with keyword text for Ad Group Criterion changes
            if change_resource_type == 'AD_GROUP_CRITERION' and cust_id:
                changes_data = enrich_changes_with_keyword(
                    changes_data,
                    change_resource_type,
                    change_resource_name,
                    cust_id,
                    marketing_db
                )

            # Extract field_type from change_resource_name for asset changes
            # Resource name format: customers/{id}/campaignAssets/{campaign_id}~{asset_id}~{FIELD_TYPE}
            if change_resource_type in ('CAMPAIGN_ASSET', 'AD_GROUP_ASSET', 'CUSTOMER_ASSET') and change_resource_name:
                # Check if field_type is already in changes
                has_field_type = any(c.get('field') == 'field_type' and c.get('new') for c in changes_data)
                if not has_field_type:
                    # Try to extract from resource name (e.g., ~SITELINK at the end)
                    parts = change_resource_name.split('~')
                    if len(parts) >= 3:
                        potential_field_type = parts[-1]
                        # Check if it's a known field type (not a number)
                        if potential_field_type and not potential_field_type.isdigit():
                            changes_data = list(changes_data)
                            changes_data.append({
                                'field': 'field_type',
                                'old': None,
                                'new': potential_field_type
                            })

            change_data = {
                "id": row[0],
                "resource_name": row[1],
                "change_date_time": row[2],
                "user_email": decrypt_pii(row[3]) if row[3] else None,
                "client_type": row[4],
                "change_resource_type": change_resource_type,
                "change_resource_name": change_resource_name,
                "operation": row[7],
                "customer_id": cust_id,
                "changes": changes_data,
                "created_at": row[12],
                "campaign_id": row[13],
                "campaign_name": row[14],
                "ad_group_id": row[15],
                "ad_group_name": row[16],
                "account_name": get_account_name(cust_id)
            }

            # Get performance data for this change
            change_date = row[2]

            if change_date and cust_id:
                performance = get_performance_comparison(
                    marketing_db,
                    cust_id,
                    change_date
                )
                change_data.update(performance)

            # Calculate outcome score
            change_data["outcome_score"] = calculate_outcome_score(change_data)

            changes.append(ChangeEventResponse(**change_data))

        # Filter by outcome if specified (post-processing since it's calculated)
        if outcome:
            changes = [c for c in changes if c.outcome_score == outcome]

        return ChangeHistoryResponse(
            changes=changes,
            total=total,
            page=page,
            page_size=page_size
        )

    except Exception as e:
        logger.error(f"Error fetching change events: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/stats", response_model=ChangeHistoryStats)
async def get_change_stats(
    customer_id: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(get_current_active_user),
    marketing_db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get statistics about change events from google_ads_change_events.
    """
    try:
        params = {"org_id": str(ctx.org_id)}
        # Filter out IP exclusion changes (ip_block in old/new resource JSON)
        where_clause = """WHERE 1=1
            AND (old_resource_json::text NOT LIKE '%ip_block%' OR old_resource_json IS NULL)
            AND (new_resource_json::text NOT LIKE '%ip_block%' OR new_resource_json IS NULL)
            AND organization_id = :org_id"""

        if customer_id:
            where_clause += " AND customer_id = :customer_id"
            params["customer_id"] = int(customer_id)

        if start_date:
            where_clause += " AND change_date_time >= :start_date"
            params["start_date"] = start_date

        if end_date:
            where_clause += " AND change_date_time <= :end_date"
            params["end_date"] = end_date + " 23:59:59"

        # Total changes
        total_query = "SELECT COUNT(*) FROM google_ads_change_events " + where_clause
        total = marketing_db.execute(text(total_query), params).scalar() or 0

        # Changes by type
        type_query = (
            "SELECT change_resource_type, COUNT(*)"
            " FROM google_ads_change_events " + where_clause +
            " GROUP BY change_resource_type"
            " ORDER BY COUNT(*) DESC"
        )
        type_result = marketing_db.execute(text(type_query), params)
        changes_by_type = {row[0] or "Unknown": row[1] for row in type_result}

        # Changes by user (group by hash, decrypt for display)
        user_query = (
            "SELECT user_email_hash, user_email, COUNT(*)"
            " FROM google_ads_change_events " + where_clause +
            " GROUP BY user_email_hash, user_email"
            " ORDER BY COUNT(*) DESC"
            " LIMIT 10"
        )
        user_result = marketing_db.execute(text(user_query), params)
        changes_by_user = {
            (decrypt_pii(row[1]) if row[1] else "Unknown"): row[2]
            for row in user_result
        }

        # Changes by operation
        op_query = (
            "SELECT resource_change_operation, COUNT(*)"
            " FROM google_ads_change_events " + where_clause +
            " GROUP BY resource_change_operation"
            " ORDER BY COUNT(*) DESC"
        )
        op_result = marketing_db.execute(text(op_query), params)
        changes_by_operation = {row[0] or "Unknown": row[1] for row in op_result}

        return ChangeHistoryStats(
            total_changes=total,
            changes_by_type=changes_by_type,
            changes_by_user=changes_by_user,
            changes_by_operation=changes_by_operation
        )

    except Exception as e:
        logger.error(f"Error fetching change stats: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/accounts")
async def get_accounts(
    current_user: User = Depends(get_current_active_user),
    marketing_db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get list of customer accounts for filtering (derived from change events).
    """
    try:
        # Get distinct customers from change events
        query = """
            SELECT DISTINCT customer_id::text
            FROM google_ads_change_events
            WHERE customer_id IS NOT NULL
            AND organization_id = :org_id
            ORDER BY customer_id
        """
        result = marketing_db.execute(text(query), {"org_id": str(ctx.org_id)})
        accounts = [{"customer_id": row[0], "account_name": get_account_name(row[0])} for row in result]
        return accounts

    except Exception as e:
        logger.error(f"Error fetching accounts: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/users")
async def get_change_users(
    current_user: User = Depends(get_current_active_user),
    marketing_db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get list of users who made changes.
    """
    try:
        query = """
            SELECT DISTINCT user_email_hash, user_email
            FROM google_ads_change_events
            WHERE user_email IS NOT NULL
            AND organization_id = :org_id
            ORDER BY user_email_hash
        """
        result = marketing_db.execute(text(query), {"org_id": str(ctx.org_id)})
        users = [decrypt_pii(row[1]) if row[1] else None for row in result]
        users = [u for u in users if u]  # Filter out any None values
        return users

    except Exception as e:
        logger.error(f"Error fetching users: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/change-types")
async def get_change_types(
    current_user: User = Depends(get_current_active_user),
    marketing_db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get list of change resource types.
    """
    try:
        query = """
            SELECT DISTINCT change_resource_type
            FROM google_ads_change_events
            WHERE change_resource_type IS NOT NULL
            AND organization_id = :org_id
            ORDER BY change_resource_type
        """
        result = marketing_db.execute(text(query), {"org_id": str(ctx.org_id)})
        types = [row[0] for row in result]
        return types

    except Exception as e:
        logger.error(f"Error fetching change types: {e}")
        raise HTTPException(status_code=500, detail=str(e))


def get_performance_comparison(marketing_db: Session, customer_id: str, change_date: datetime) -> dict:
    """
    Get performance metrics before and after a change.
    Returns metrics for 7 days before and 7 days after the change.
    """
    try:
        before_start = (change_date - timedelta(days=7)).strftime('%Y-%m-%d')
        before_end = (change_date - timedelta(days=1)).strftime('%Y-%m-%d')
        after_start = (change_date + timedelta(days=1)).strftime('%Y-%m-%d')
        after_end = (change_date + timedelta(days=7)).strftime('%Y-%m-%d')

        # Query for campaign performance (marketing DB) - cost_micros is in micros
        performance_query = """
            SELECT
                SUM(impressions) as impressions,
                SUM(clicks) as clicks,
                SUM(cost_micros) / 1000000.0 as cost,
                SUM(conversions) as conversions
            FROM campaign_performance
            WHERE customer_id = :customer_id
            AND date BETWEEN :start_date AND :end_date
        """

        # Before metrics
        before_result = marketing_db.execute(text(performance_query), {
            "customer_id": customer_id,
            "start_date": before_start,
            "end_date": before_end
        }).fetchone()

        # After metrics
        after_result = marketing_db.execute(text(performance_query), {
            "customer_id": customer_id,
            "start_date": after_start,
            "end_date": after_end
        }).fetchone()

        result = {}

        if before_result and before_result[0]:
            result["impressions_before"] = int(before_result[0] or 0)
            result["clicks_before"] = int(before_result[1] or 0)
            result["cost_before"] = float(before_result[2] or 0)
            result["conversions_before"] = float(before_result[3] or 0)

        if after_result and after_result[0]:
            result["impressions_after"] = int(after_result[0] or 0)
            result["clicks_after"] = int(after_result[1] or 0)
            result["cost_after"] = float(after_result[2] or 0)
            result["conversions_after"] = float(after_result[3] or 0)

        # Calculate percentage changes for basic metrics
        for metric in ["impressions", "clicks", "cost", "conversions"]:
            before_key = f"{metric}_before"
            after_key = f"{metric}_after"
            change_key = f"{metric}_change_pct"

            before_val = result.get(before_key)
            after_val = result.get(after_key)

            if before_val and after_val and before_val > 0:
                result[change_key] = ((after_val - before_val) / before_val) * 100

        # Calculate CTR (Click-Through Rate) and its change
        impressions_before = result.get("impressions_before")
        impressions_after = result.get("impressions_after")
        clicks_before = result.get("clicks_before")
        clicks_after = result.get("clicks_after")

        if impressions_before and impressions_before > 0:
            ctr_before = (clicks_before / impressions_before) * 100
            result["ctr_before"] = ctr_before

        if impressions_after and impressions_after > 0:
            ctr_after = (clicks_after / impressions_after) * 100
            result["ctr_after"] = ctr_after

        # Calculate CTR change percentage
        if result.get("ctr_before") and result.get("ctr_after") and result.get("ctr_before") > 0:
            ctr_before = result.get("ctr_before")
            ctr_after = result.get("ctr_after")
            result["ctr_change_pct"] = ((ctr_after - ctr_before) / ctr_before) * 100

        # Calculate CPA (Cost Per Conversion) and its change
        conversions_before = result.get("conversions_before")
        conversions_after = result.get("conversions_after")
        cost_before = result.get("cost_before")
        cost_after = result.get("cost_after")

        if conversions_before and conversions_before > 0:
            cpa_before = cost_before / conversions_before
            result["cpa_before"] = cpa_before

        if conversions_after and conversions_after > 0:
            cpa_after = cost_after / conversions_after
            result["cpa_after"] = cpa_after

        # Calculate CPA change percentage
        if result.get("cpa_before") and result.get("cpa_after") and result.get("cpa_before") > 0:
            cpa_before = result.get("cpa_before")
            cpa_after = result.get("cpa_after")
            result["cost_per_conversion_change_pct"] = ((cpa_after - cpa_before) / cpa_before) * 100

        return result

    except Exception as e:
        logger.error(f"Error getting performance comparison: {e}")
        return {}


def calculate_outcome_score(change_data: dict) -> str:
    """
    Calculate an overall outcome score based on performance changes using weighted metrics.

    Universal scoring across all change types:
    - Conversions change (40%): Primary business goal
    - Cost per conversion change (30%): Efficiency indicator
    - CTR change (20%): Quality/relevance indicator
    - Clicks change (10%): Traffic driver

    Returns: "positive", "negative", or "neutral"
    """
    try:
        score = 0.0
        has_data = False

        # 1. Conversions change (40% weight) - PRIMARY METRIC
        conversions_change = change_data.get("conversions_change_pct")
        if conversions_change is not None:
            has_data = True
            if conversions_change > 5:
                score += 1.0 * 0.40  # +0.40
            elif conversions_change < -5:
                score -= 1.0 * 0.40  # -0.40

        # 2. Cost per conversion change (30% weight) - EFFICIENCY
        # Calculate if not already in change_data
        cost_per_conv_change = change_data.get("cost_per_conversion_change_pct")
        if cost_per_conv_change is None:
            # Try to calculate from raw metrics
            conversions_before = change_data.get("conversions_before")
            conversions_after = change_data.get("conversions_after")
            cost_before = change_data.get("cost_before")
            cost_after = change_data.get("cost_after")

            if (conversions_before and conversions_after and
                cost_before is not None and cost_after is not None and
                conversions_before > 0 and conversions_after > 0):

                cpa_before = cost_before / conversions_before
                cpa_after = cost_after / conversions_after
                cost_per_conv_change = ((cpa_after - cpa_before) / cpa_before) * 100

        if cost_per_conv_change is not None:
            has_data = True
            # Lower CPA is better, so negative change is positive
            if cost_per_conv_change < -5:
                score += 1.0 * 0.30  # +0.30
            elif cost_per_conv_change > 5:
                score -= 1.0 * 0.30  # -0.30

        # 3. CTR change (20% weight) - QUALITY INDICATOR
        ctr_change = change_data.get("ctr_change_pct")
        if ctr_change is None:
            # Try to calculate from raw metrics
            clicks_before = change_data.get("clicks_before")
            clicks_after = change_data.get("clicks_after")
            impressions_before = change_data.get("impressions_before")
            impressions_after = change_data.get("impressions_after")

            if (clicks_before is not None and clicks_after is not None and
                impressions_before and impressions_after and
                impressions_before > 0 and impressions_after > 0):

                ctr_before = (clicks_before / impressions_before) * 100
                ctr_after = (clicks_after / impressions_after) * 100
                ctr_change = ((ctr_after - ctr_before) / ctr_before) * 100

        if ctr_change is not None:
            has_data = True
            if ctr_change > 3:
                score += 1.0 * 0.20  # +0.20
            elif ctr_change < -3:
                score -= 1.0 * 0.20  # -0.20

        # 4. Clicks change (10% weight) - TRAFFIC DRIVER
        clicks_change = change_data.get("clicks_change_pct")
        if clicks_change is not None:
            has_data = True
            if clicks_change > 5:
                score += 1.0 * 0.10  # +0.10
            elif clicks_change < -5:
                score -= 1.0 * 0.10  # -0.10

        if not has_data:
            return "neutral"

        if score > 0:
            return "positive"
        elif score < 0:
            return "negative"
        else:
            return "neutral"

    except Exception as e:
        logger.debug(f"Error calculating outcome score: {e}")
        return "neutral"


class MeasureImpactResponse(BaseModel):
    change_id: int
    measurement_period_days: int
    before_period: dict
    after_period: dict
    metrics: dict
    outcome_score: str
    analysis: str


@router.get("/measure/{change_id}")
async def measure_change_impact(
    change_id: int,
    days: int = Query(7, description="Measurement period in days (7, 30, 90)"),
    current_user: User = Depends(get_current_active_user),
    marketing_db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Measure the impact of a specific change over a custom time period.
    Compares performance X days before vs X days after the change.
    """
    try:
        # Get the change event from google_ads_change_events
        query = """
            SELECT
                ce.id, ce.change_date_time, ce.customer_id::text, ce.change_resource_type,
                ce.change_resource_name, ce.resource_change_operation, ce.changed_fields,
                ce.old_resource_json, ce.new_resource_json, ce.user_email,
                ce.campaign_name, ce.ad_group_name
            FROM google_ads_change_events ce
            WHERE ce.id = :change_id
            AND ce.organization_id = :org_id
        """
        result = marketing_db.execute(text(query), {"change_id": change_id, "org_id": str(ctx.org_id)}).fetchone()

        if not result:
            raise HTTPException(status_code=404, detail="Change event not found")

        change_date = result[1]
        customer_id = result[2]
        change_type = result[3]
        change_resource_name = result[4]
        operation = result[5]
        account_name = get_account_name(customer_id)
        # Parse changed_fields from JSON string
        changed_fields_raw = result[6]
        if changed_fields_raw:
            if isinstance(changed_fields_raw, str):
                try:
                    changed_fields = json.loads(changed_fields_raw)
                except json.JSONDecodeError:
                    changed_fields = []
            elif isinstance(changed_fields_raw, list):
                changed_fields = changed_fields_raw
            else:
                changed_fields = []
        else:
            changed_fields = []
        old_text = result[7] or ""
        new_text = result[8] or ""
        user_email = decrypt_pii(result[9]) if result[9] else None
        campaign_name = result[10]
        ad_group_name = result[11]

        # Parse changes from protobuf text
        changes = parse_changes_from_protobuf(old_text, new_text, changed_fields)

        # Enrich changes with keyword text for Ad Group Criterion changes
        if change_type == 'AD_GROUP_CRITERION' and customer_id:
            changes = enrich_changes_with_keyword(
                changes,
                change_type,
                change_resource_name,
                customer_id,
                marketing_db
            )

        # Calculate date ranges
        before_start = (change_date - timedelta(days=days)).strftime('%Y-%m-%d')
        before_end = (change_date - timedelta(days=1)).strftime('%Y-%m-%d')
        after_start = (change_date + timedelta(days=1)).strftime('%Y-%m-%d')
        after_end = (change_date + timedelta(days=days)).strftime('%Y-%m-%d')

        # Query for performance metrics (cost_micros is in micros, divide by 1000000)
        performance_query = """
            SELECT
                SUM(impressions) as impressions,
                SUM(clicks) as clicks,
                SUM(cost_micros) / 1000000.0 as cost,
                SUM(conversions) as conversions,
                CASE WHEN SUM(impressions) > 0 THEN SUM(clicks)::float / SUM(impressions) * 100 ELSE 0 END as ctr,
                CASE WHEN SUM(clicks) > 0 THEN (SUM(cost_micros) / 1000000.0) / SUM(clicks) ELSE 0 END as cpc,
                CASE WHEN SUM(conversions) > 0 THEN (SUM(cost_micros) / 1000000.0) / SUM(conversions) ELSE 0 END as cost_per_conversion
            FROM campaign_performance
            WHERE customer_id = :customer_id
            AND date BETWEEN :start_date AND :end_date
        """

        # Before metrics
        before_result = marketing_db.execute(text(performance_query), {
            "customer_id": customer_id,
            "start_date": before_start,
            "end_date": before_end
        }).fetchone()

        # After metrics
        after_result = marketing_db.execute(text(performance_query), {
            "customer_id": customer_id,
            "start_date": after_start,
            "end_date": after_end
        }).fetchone()

        before_metrics = {
            "impressions": int(before_result[0] or 0) if before_result else 0,
            "clicks": int(before_result[1] or 0) if before_result else 0,
            "cost": float(before_result[2] or 0) if before_result else 0,
            "conversions": float(before_result[3] or 0) if before_result else 0,
            "ctr": float(before_result[4] or 0) if before_result else 0,
            "cpc": float(before_result[5] or 0) if before_result else 0,
            "cost_per_conversion": float(before_result[6] or 0) if before_result else 0,
        }

        after_metrics = {
            "impressions": int(after_result[0] or 0) if after_result else 0,
            "clicks": int(after_result[1] or 0) if after_result else 0,
            "cost": float(after_result[2] or 0) if after_result else 0,
            "conversions": float(after_result[3] or 0) if after_result else 0,
            "ctr": float(after_result[4] or 0) if after_result else 0,
            "cpc": float(after_result[5] or 0) if after_result else 0,
            "cost_per_conversion": float(after_result[6] or 0) if after_result else 0,
        }

        # Query for conversion breakdown by type
        conversion_breakdown_query = """
            SELECT
                conversion_action_name,
                conversion_action_category,
                SUM(all_conversions) as conversions
            FROM conversion_actions
            WHERE customer_id = :customer_id
            AND date BETWEEN :start_date AND :end_date
            AND all_conversions > 0
            GROUP BY conversion_action_name, conversion_action_category
            ORDER BY conversions DESC
        """

        # Before conversion breakdown
        before_conversions_result = marketing_db.execute(text(conversion_breakdown_query), {
            "customer_id": customer_id,
            "start_date": before_start,
            "end_date": before_end
        }).fetchall()

        # After conversion breakdown
        after_conversions_result = marketing_db.execute(text(conversion_breakdown_query), {
            "customer_id": customer_id,
            "start_date": after_start,
            "end_date": after_end
        }).fetchall()

        # Build conversion breakdown dicts
        before_conversion_breakdown = {}
        for row in before_conversions_result:
            name = row[0]
            category = row[1]
            convs = float(row[2] or 0)
            before_conversion_breakdown[name] = {
                "conversions": convs,
                "category": category
            }

        after_conversion_breakdown = {}
        for row in after_conversions_result:
            name = row[0]
            category = row[1]
            convs = float(row[2] or 0)
            after_conversion_breakdown[name] = {
                "conversions": convs,
                "category": category
            }

        # Merge both to get all conversion types
        all_conversion_types = set(before_conversion_breakdown.keys()) | set(after_conversion_breakdown.keys())
        conversion_breakdown = {}
        for conv_type in all_conversion_types:
            before_data = before_conversion_breakdown.get(conv_type, {"conversions": 0, "category": ""})
            after_data = after_conversion_breakdown.get(conv_type, {"conversions": 0, "category": ""})
            before_val = before_data["conversions"]
            after_val = after_data["conversions"]
            change = after_val - before_val
            category = after_data.get("category") or before_data.get("category", "")

            conversion_breakdown[conv_type] = {
                "before": before_val,
                "after": after_val,
                "change": change,
                "category": category
            }

        # Add breakdown to metrics
        before_metrics["conversion_breakdown"] = before_conversion_breakdown
        after_metrics["conversion_breakdown"] = after_conversion_breakdown

        # Calculate changes (skip conversion_breakdown since it's a dict)
        metrics = {}
        numeric_keys = ["impressions", "clicks", "cost", "conversions", "ctr", "cpc", "cost_per_conversion"]
        for key in numeric_keys:
            before_val = before_metrics.get(key, 0)
            after_val = after_metrics.get(key, 0)

            if before_val > 0:
                change_pct = ((after_val - before_val) / before_val) * 100
            elif after_val > 0:
                change_pct = 100.0
            else:
                change_pct = 0.0

            metrics[key] = {
                "before": before_val,
                "after": after_val,
                "change": after_val - before_val,
                "change_pct": round(change_pct, 2)
            }

        # Add conversion breakdown to metrics
        metrics["conversion_breakdown"] = conversion_breakdown

        # Calculate outcome score using universal weighted metrics
        score = 0.0
        has_data = before_metrics["impressions"] > 0 or after_metrics["impressions"] > 0

        # 1. Conversions change (40% weight) - PRIMARY METRIC
        conversions_change = metrics["conversions"]["change_pct"]
        if conversions_change > 5:
            score += 1.0 * 0.40  # +0.40
        elif conversions_change < -5:
            score -= 1.0 * 0.40  # -0.40

        # 2. Cost per conversion change (30% weight) - EFFICIENCY
        # Calculate CPA change from cost and conversions
        cost_change = metrics["cost"]["change_pct"]
        conv_change = metrics["conversions"]["change_pct"]

        # CPA change approximation: CPA_change ≈ Cost_change - Conversions_change
        # (This is a simplification; exact calculation uses before/after values)
        if "cost_per_conversion" in metrics:
            cpa_change = metrics["cost_per_conversion"]["change_pct"]
        else:
            # Estimate CPA change
            cpa_change = cost_change - conv_change if conv_change != 0 else cost_change

        if cpa_change < -5:  # Lower CPA is better
            score += 1.0 * 0.30  # +0.30
        elif cpa_change > 5:
            score -= 1.0 * 0.30  # -0.30

        # 3. CTR change (20% weight) - QUALITY INDICATOR
        ctr_change = metrics["ctr"]["change_pct"]
        if ctr_change > 3:
            score += 1.0 * 0.20  # +0.20
        elif ctr_change < -3:
            score -= 1.0 * 0.20  # -0.20

        # 4. Clicks change (10% weight) - TRAFFIC DRIVER
        clicks_change = metrics["clicks"]["change_pct"]
        if clicks_change > 5:
            score += 1.0 * 0.10  # +0.10
        elif clicks_change < -5:
            score -= 1.0 * 0.10  # -0.10

        if not has_data:
            outcome_score = "no_data"
        elif score > 0:
            outcome_score = "positive"
        elif score < 0:
            outcome_score = "negative"
        else:
            outcome_score = "neutral"

        # Generate analysis text
        analysis = generate_change_analysis(
            change_type, operation, changes, metrics, outcome_score, days,
            account_name, user_email, change_resource_name
        )

        return {
            "change_id": change_id,
            "measurement_period_days": days,
            "change_date": change_date.isoformat(),
            "change_type": change_type,
            "operation": operation,
            "account_name": account_name,
            "user_email": user_email,
            "changes_made": changes,
            "before_period": {
                "start": before_start,
                "end": before_end,
                "metrics": before_metrics
            },
            "after_period": {
                "start": after_start,
                "end": after_end,
                "metrics": after_metrics
            },
            "metrics_comparison": metrics,
            "outcome_score": outcome_score,
            "analysis": analysis
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error measuring change impact: {e}")
        raise HTTPException(status_code=500, detail=str(e))


def generate_change_analysis(
    change_type: str, operation: str, changes: list, metrics: dict,
    outcome_score: str, days: int, account_name: str, user_email: str,
    resource_name: str
) -> str:
    """Generate a human-readable analysis of the change impact."""

    # Build the analysis
    parts = []

    # Header
    op_text = {"CREATE": "created", "UPDATE": "updated", "DELETE": "removed"}.get(operation, "modified")
    parts.append(f"**{change_type}** was {op_text} by {user_email or 'unknown user'} for {account_name or 'unknown account'}.")

    # What changed
    if changes:
        parts.append("\n\n**Changes Made:**")
        for change in changes[:5]:  # Limit to 5 changes
            field = change.get("field", "Unknown field")
            old_val = change.get("old", "N/A")
            new_val = change.get("new", "N/A")
            if old_val and new_val:
                parts.append(f"\n- {field}: {old_val} → {new_val}")
            elif new_val:
                parts.append(f"\n- {field}: Set to {new_val}")
            elif old_val:
                parts.append(f"\n- {field}: Removed (was {old_val})")

    # Impact summary
    parts.append(f"\n\n**Impact over {days} days:**")

    # Key metrics
    clicks_change = metrics["clicks"]["change_pct"]
    conv_change = metrics["conversions"]["change_pct"]
    cost_change = metrics["cost"]["change_pct"]
    ctr_change = metrics["ctr"]["change_pct"]

    # Clicks
    if clicks_change > 0:
        parts.append(f"\n- ✅ Clicks increased by {clicks_change:.1f}%")
    elif clicks_change < 0:
        parts.append(f"\n- ❌ Clicks decreased by {abs(clicks_change):.1f}%")
    else:
        parts.append(f"\n- ➖ Clicks unchanged")

    # Conversions
    if conv_change > 0:
        parts.append(f"\n- ✅ Conversions increased by {conv_change:.1f}%")
    elif conv_change < 0:
        parts.append(f"\n- ❌ Conversions decreased by {abs(conv_change):.1f}%")
    else:
        parts.append(f"\n- ➖ Conversions unchanged")

    # Cost
    if cost_change < 0:
        parts.append(f"\n- ✅ Cost decreased by {abs(cost_change):.1f}%")
    elif cost_change > 0:
        parts.append(f"\n- ⚠️ Cost increased by {cost_change:.1f}%")
    else:
        parts.append(f"\n- ➖ Cost unchanged")

    # CTR
    if ctr_change > 0:
        parts.append(f"\n- ✅ CTR improved by {ctr_change:.1f}%")
    elif ctr_change < 0:
        parts.append(f"\n- ❌ CTR decreased by {abs(ctr_change):.1f}%")

    # Overall assessment
    parts.append("\n\n**Overall Assessment:**")
    if outcome_score == "positive":
        parts.append("\n🎉 This change had a **positive impact** on performance. The improvements in key metrics suggest this was a beneficial optimization.")
    elif outcome_score == "negative":
        parts.append("\n⚠️ This change had a **negative impact** on performance. Consider reviewing and potentially reverting this change.")
    elif outcome_score == "no_data":
        parts.append("\n📊 **Insufficient data** to measure impact. This could be due to low traffic or the change being too recent.")
    else:
        parts.append("\n➖ This change had a **neutral impact** on performance. No significant changes in key metrics were observed.")

    return "".join(parts)


# =====================================================================
# RECOMMENDATION LINKAGE ENDPOINTS
# =====================================================================


class ConfirmMatchRequest(BaseModel):
    """Request to confirm a recommendation-change match"""
    recommendation_id: int
    change_id: int


class ConfirmMatchResponse(BaseModel):
    """Response for confirmed match"""
    success: bool
    message: str
    recommendation_id: int
    change_id: int
    match_method: str


@router.post("/recommendations/{recommendation_id}/confirm-change/{change_id}", response_model=ConfirmMatchResponse)
async def confirm_recommendation_change_match(
    recommendation_id: int,
    change_id: int,
    current_user: User = Depends(get_current_active_user),
    app_db: Session = Depends(get_db),
    marketing_db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Confirm that a specific Google Ads change corresponds to a recommendation.

    This is used when the automatic matching system finds multiple possible matches
    and needs user confirmation, or when manually linking a change to a recommendation.

    Args:
        recommendation_id: ID of the recommendation from the app database
        change_id: ID of the Google Ads change event from the marketing database
        current_user: Current authenticated user
        app_db: Application database session
        marketing_db: Marketing database session (for change events)

    Returns:
        ConfirmMatchResponse with success status and updated match method
    """
    try:
        logger.info(f"User user_id={current_user.id} confirming match between recommendation {recommendation_id} and change {change_id}")

        # Verify the change exists in marketing_db and belongs to same org
        change_query = """
            SELECT id FROM google_ads_change_events WHERE id = :change_id AND organization_id = :org_id
        """
        change_exists = marketing_db.execute(text(change_query), {"change_id": change_id, "org_id": str(ctx.org_id)}).fetchone()

        if not change_exists:
            raise HTTPException(status_code=404, detail=f"Change event {change_id} not found")

        # Verify the recommendation exists in app_db
        rec_query = """
            SELECT id FROM recommendation_feedback WHERE id = :recommendation_id
        """
        rec_exists = app_db.execute(text(rec_query), {"recommendation_id": recommendation_id}).fetchone()

        if not rec_exists:
            raise HTTPException(status_code=404, detail=f"Recommendation {recommendation_id} not found")

        # Process the user confirmation
        process_user_match_confirmation(recommendation_id, change_id, marketing_db)

        # Fetch updated match info
        updated_query = """
            SELECT match_method, match_confidence, user_confirmed
            FROM google_ads_change_events
            WHERE id = :change_id
        """
        updated = marketing_db.execute(text(updated_query), {"change_id": change_id}).fetchone()
        match_method = updated[0] if updated else "user_confirmed"

        logger.success(f"Successfully linked recommendation {recommendation_id} to change {change_id}")

        return ConfirmMatchResponse(
            success=True,
            message=f"Successfully confirmed match between recommendation {recommendation_id} and change {change_id}",
            recommendation_id=recommendation_id,
            change_id=change_id,
            match_method=match_method or "user_confirmed"
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error confirming match: {e}")
        raise HTTPException(status_code=500, detail=f"Error confirming match: {str(e)}")
