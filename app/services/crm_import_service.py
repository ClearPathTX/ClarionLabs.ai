"""
CRM Import Service — Orchestrates multi-object CRM imports from external CRM exports.

Handles:
- Account → Contact → Lead dependency ordering
- Custom field definition auto-creation
- PII encryption + hashing
- Deduplication by email/phone/name hash
- Cross-object FK resolution (SF AccountId → Clarion account_id)
"""

import re
import uuid
from datetime import datetime
from typing import Dict, List, Optional

from loguru import logger
from sqlalchemy.orm import Session

from app.core.pii_encryption import compute_pii_hash
from app.models.crm_models import (
    CRMAccount,
    CRMContact,
    CRMCustomFieldDefinition,
    CRMLead,
    CRMLeadInsurance,
)


# =============================================================================
# CUSTOM FIELD AUTO-CREATION
# =============================================================================

def _derive_field_name(source_column: str) -> str:
    """Derive a valid custom field_name from a source column name.

    Rules: lowercase, strip __c, replace non-alphanum with _, prepend sf_,
    must match ^[a-z][a-z0-9_]*$
    """
    name = source_column.lower().strip()
    name = re.sub(r"__c$", "", name)
    name = re.sub(r"[^a-z0-9]+", "_", name)
    name = name.strip("_")
    if not name:
        name = "imported_field"
    # Prepend sf_ to avoid collision with native fields
    name = f"sf_{name}"
    # Ensure starts with letter
    if not name[0].isalpha():
        name = f"sf_{name}"
    return name[:100]  # max field_name length


def create_custom_field_definitions(
    db: Session,
    org_id: str,
    object_type: str,
    custom_mappings: List[dict],
    all_sample_rows: List[dict],
) -> Dict[str, str]:
    """Create CRMCustomFieldDefinition rows for columns marked as 'custom'.

    Args:
        db: DB session
        org_id: Organization ID
        object_type: "lead", "contact", or "account"
        custom_mappings: List of mapping dicts with action="custom"
        all_sample_rows: All CSV rows for inferring dropdown options

    Returns:
        Mapping of source_column → field_name for value insertion.
    """
    source_to_field: Dict[str, str] = {}

    # Get current max display_order for this org/object_type
    max_order = (
        db.query(CRMCustomFieldDefinition.display_order)
        .filter(
            CRMCustomFieldDefinition.organization_id == org_id,
            CRMCustomFieldDefinition.object_type == object_type,
        )
        .order_by(CRMCustomFieldDefinition.display_order.desc())
        .first()
    )
    next_order = (max_order[0] + 1) if max_order else 0

    for m in custom_mappings:
        source_col = m["source_column"]
        field_name = _derive_field_name(source_col)
        field_label = m.get("custom_field_label") or _humanize_column(source_col)
        field_type = m.get("custom_field_type") or m.get("inferred_type") or "text"

        # Infer dropdown options from all rows if type is dropdown
        options = None
        if field_type == "dropdown":
            distinct = sorted(set(
                row.get(source_col, "").strip()
                for row in all_sample_rows
                if row.get(source_col, "").strip()
            ))
            if distinct:
                options = distinct[:50]  # cap at 50 options

        # Check if definition already exists (idempotent)
        existing = (
            db.query(CRMCustomFieldDefinition)
            .filter(
                CRMCustomFieldDefinition.organization_id == org_id,
                CRMCustomFieldDefinition.object_type == object_type,
                CRMCustomFieldDefinition.field_name == field_name,
            )
            .first()
        )

        if existing:
            source_to_field[source_col] = field_name
            # Update options if dropdown and we have better data
            if field_type == "dropdown" and options and not existing.options:
                existing.options = options
                existing.updated_at = datetime.utcnow()
            continue

        defn = CRMCustomFieldDefinition(
            id=str(uuid.uuid4()),
            organization_id=org_id,
            object_type=object_type,
            field_name=field_name,
            field_type=field_type,
            field_label=field_label,
            options=options,
            section_name="Imported Fields",
            display_order=next_order,
            is_required=False,
        )
        db.add(defn)
        source_to_field[source_col] = field_name
        next_order += 1

        logger.debug(f"Auto-created custom field: {field_name} ({field_type}) for {object_type}")

    return source_to_field


def _humanize_column(col: str) -> str:
    """Convert a column name to a human-readable label."""
    name = re.sub(r"__c$", "", col)
    name = re.sub(r"[_\-]+", " ", name)
    return name.strip().title()


# =============================================================================
# IMPORT ORCHESTRATOR
# =============================================================================

class CRMImportOrchestrator:
    """Orchestrates multi-object CRM import from an external CRM export."""

    IMPORT_ORDER = {"account": 0, "contact": 1, "lead": 2}

    def __init__(self, db: Session, org_id: str, user_id: Optional[int]):
        self.db = db
        self.org_id = org_id
        self.user_id = user_id
        self.sf_account_id_map: Dict[str, str] = {}  # SF Id → Clarion account.id
        self.account_name_map: Dict[str, str] = {}    # Normalized name → Clarion account.id

    def execute(
        self,
        csv_data: Dict[str, List[dict]],
        configs: List[dict],
    ) -> List[dict]:
        """Run import in dependency order (all CSVs pre-parsed)."""
        return self._run(configs, lambda fname: csv_data.get(fname, []))

    def execute_lazy(
        self,
        raw_files: Dict[str, bytes],
        configs: List[dict],
        parse_fn,
    ) -> List[dict]:
        """Run import, parsing each CSV on demand so only one is in memory."""
        def get_rows(fname: str) -> List[dict]:
            csv_bytes = raw_files.get(fname)
            if not csv_bytes:
                return []
            rows = parse_fn(csv_bytes)
            # Free raw bytes immediately
            raw_files.pop(fname, None)
            return rows
        return self._run(configs, get_rows)

    def _run(self, configs: List[dict], get_rows_fn) -> List[dict]:
        """Core import loop used by both execute() and execute_lazy()."""
        ordered = sorted(configs, key=lambda c: self.IMPORT_ORDER.get(c["object_type"], 99))
        results = []

        # Pre-load existing accounts for name-based resolution
        self._load_existing_accounts()

        for config in ordered:
            filename = config["filename"]
            rows = get_rows_fn(filename)
            if not rows:
                results.append({
                    "object_type": config["object_type"],
                    "created": 0,
                    "updated": 0,
                    "skipped": 0,
                    "errors": [f"No data found for {filename}"],
                    "custom_fields_created": [],
                })
                continue

            result = self._import_object(rows, config)
            results.append(result)

        return results

    def _load_existing_accounts(self):
        """Pre-load existing accounts for name-based FK resolution."""
        accounts = (
            self.db.query(CRMAccount.id, CRMAccount.name)
            .filter(CRMAccount.organization_id == self.org_id)
            .all()
        )
        for acc_id, acc_name in accounts:
            self.account_name_map[acc_name.strip().lower()] = acc_id

    def _import_object(self, rows: List[dict], config: dict) -> dict:
        """Import a single object type."""
        object_type = config["object_type"]
        mappings = config["mappings"]
        mode = config.get("mode", "insert")

        # Separate mappings by action
        field_map = {}      # source_col → target_field (for "map" action)
        custom_cols = []     # mapping dicts with action="custom"
        skip_cols = set()    # source columns to skip

        for m in mappings:
            action = m["action"]
            if action == "map" and m.get("target_field"):
                field_map[m["source_column"]] = m["target_field"]
            elif action == "custom":
                custom_cols.append(m)
            elif action == "skip":
                skip_cols.add(m["source_column"])

        # Auto-create custom field definitions
        custom_field_name_map = {}
        created_field_names = []
        if custom_cols:
            custom_field_name_map = create_custom_field_definitions(
                self.db, self.org_id, object_type, custom_cols, rows,
            )
            created_field_names = list(custom_field_name_map.values())

        # Import rows
        if object_type == "account":
            result = self._import_accounts(rows, field_map, custom_field_name_map, skip_cols, mode)
        elif object_type == "contact":
            result = self._import_contacts(rows, field_map, custom_field_name_map, skip_cols, mode)
        elif object_type == "lead":
            result = self._import_leads(rows, field_map, custom_field_name_map, skip_cols, mode)
        else:
            result = {"created": 0, "updated": 0, "skipped": 0, "errors": [f"Unknown object type: {object_type}"]}

        result["object_type"] = object_type
        result["custom_fields_created"] = created_field_names
        return result

    # -------------------------------------------------------------------------
    # ACCOUNT IMPORT
    # -------------------------------------------------------------------------

    def _import_accounts(
        self,
        rows: List[dict],
        field_map: Dict[str, str],
        custom_map: Dict[str, str],
        skip_cols: set,
        mode: str,
    ) -> dict:
        created, updated, skipped = 0, 0, 0
        errors = []

        for i, row in enumerate(rows, start=2):
            try:
                mapped = self._apply_mappings(row, field_map, custom_map, skip_cols)
                name = mapped.get("name", "").strip()
                if not name:
                    errors.append(f"Row {i}: missing account name — skipped")
                    continue

                # Track SF Id for cross-object resolution
                sf_id = row.get("Id", "").strip()

                # Dedup by name
                norm_name = name.lower()
                existing_id = self.account_name_map.get(norm_name)

                if existing_id and mode == "insert":
                    # Map SF Id to existing account
                    if sf_id:
                        self.sf_account_id_map[sf_id] = existing_id
                    skipped += 1
                    continue

                if existing_id and mode == "upsert":
                    # Update existing
                    acc = self.db.query(CRMAccount).get(existing_id)
                    if acc:
                        self._update_account_fields(acc, mapped)
                        if sf_id:
                            self.sf_account_id_map[sf_id] = existing_id
                        updated += 1
                        continue

                # Create new
                custom_fields = mapped.pop("_custom_fields", None)
                acc = CRMAccount(
                    organization_id=self.org_id,
                    name=name,
                    account_type=mapped.get("account_type"),
                    industry=mapped.get("industry"),
                    website=mapped.get("website"),
                    phone=mapped.get("phone"),
                    billing_address=mapped.get("billing_address"),
                    billing_city=mapped.get("billing_city"),
                    billing_state=mapped.get("billing_state"),
                    billing_zip=mapped.get("billing_zip"),
                    description=mapped.get("description"),
                    custom_fields=custom_fields or {},
                    owner_user_id=self.user_id,
                    created_by_user_id=self.user_id,
                )
                self.db.add(acc)
                self.db.flush()  # Get the id

                self.account_name_map[norm_name] = acc.id
                if sf_id:
                    self.sf_account_id_map[sf_id] = acc.id

                created += 1
            except Exception as e:
                errors.append(f"Row {i}: {str(e)}")

        if created or updated:
            self.db.commit()

        return {"created": created, "updated": updated, "skipped": skipped, "errors": errors[:50]}

    def _update_account_fields(self, acc: CRMAccount, mapped: dict):
        for field in ("account_type", "industry", "website", "phone", "billing_address",
                       "billing_city", "billing_state", "billing_zip", "description"):
            val = mapped.get(field)
            if val:
                setattr(acc, field, val)
        custom = mapped.get("_custom_fields")
        if custom:
            existing = acc.custom_fields or {}
            existing.update(custom)
            acc.custom_fields = existing
        acc.updated_at = datetime.utcnow()

    # -------------------------------------------------------------------------
    # CONTACT IMPORT
    # -------------------------------------------------------------------------

    def _import_contacts(
        self,
        rows: List[dict],
        field_map: Dict[str, str],
        custom_map: Dict[str, str],
        skip_cols: set,
        mode: str,
    ) -> dict:
        created, updated, skipped = 0, 0, 0
        errors = []

        # Pre-load existing contact hashes for dedup
        existing_email_hashes = set(
            h[0] for h in self.db.query(CRMContact.email_hash)
            .filter(CRMContact.organization_id == self.org_id, CRMContact.email_hash.isnot(None))
            .all()
        )
        existing_phone_hashes = set(
            h[0] for h in self.db.query(CRMContact.phone_hash)
            .filter(CRMContact.organization_id == self.org_id, CRMContact.phone_hash.isnot(None))
            .all()
        )

        for i, row in enumerate(rows, start=2):
            try:
                mapped = self._apply_mappings(row, field_map, custom_map, skip_cols)

                last_name = mapped.get("last_name", "").strip()
                if not last_name:
                    # Try to derive from full_name
                    full = mapped.get("_full_name", "").strip()
                    if full:
                        parts = full.rsplit(" ", 1)
                        mapped["first_name"] = parts[0] if len(parts) > 1 else ""
                        last_name = parts[-1]
                    else:
                        errors.append(f"Row {i}: missing last_name — skipped")
                        continue

                # PII hashing for dedup
                email = mapped.get("email", "").strip()
                phone = mapped.get("phone", "").strip() or mapped.get("mobile", "").strip()
                email_hash = compute_pii_hash(email, "email") if email else None
                phone_hash = compute_pii_hash(phone, "phone") if phone else None

                # Dedup
                is_dup = False
                if email_hash and email_hash in existing_email_hashes:
                    is_dup = True
                if phone_hash and phone_hash in existing_phone_hashes:
                    is_dup = True

                if is_dup and mode == "insert":
                    skipped += 1
                    continue

                # Resolve account reference
                account_id = None
                account_ref = mapped.pop("_account_ref", None)
                if account_ref:
                    # Try SF Id map first, then name lookup
                    account_id = self.sf_account_id_map.get(account_ref)
                    if not account_id:
                        account_id = self.account_name_map.get(account_ref.strip().lower())

                custom_fields = mapped.pop("_custom_fields", None)
                now = datetime.utcnow()

                contact = CRMContact(
                    organization_id=self.org_id,
                    account_id=account_id,
                    salutation=mapped.get("salutation"),
                    first_name=mapped.get("first_name"),
                    middle_name=mapped.get("middle_name"),
                    last_name=last_name,
                    suffix=mapped.get("suffix"),
                    title=mapped.get("title"),
                    department=mapped.get("department"),
                    email=email or None,
                    phone=phone or None,
                    mobile=mapped.get("mobile"),
                    fax=mapped.get("fax"),
                    gclid=mapped.get("gclid"),
                    mailing_street=mapped.get("mailing_street"),
                    mailing_city=mapped.get("mailing_city"),
                    mailing_state=mapped.get("mailing_state"),
                    mailing_zip=mapped.get("mailing_zip"),
                    mailing_country=mapped.get("mailing_country"),
                    email_hash=email_hash,
                    phone_hash=phone_hash,
                    nurture_stage=mapped.get("nurture_stage") or "cold",
                    source=mapped.get("source") or "import",
                    description=mapped.get("description"),
                    custom_fields=custom_fields or {},
                    owner_user_id=self.user_id,
                    created_by_user_id=self.user_id,
                    created_at=now,
                    updated_at=now,
                    is_deleted=False,
                    activity_count=0,
                )
                self.db.add(contact)

                # Track hashes for in-batch dedup
                if email_hash:
                    existing_email_hashes.add(email_hash)
                if phone_hash:
                    existing_phone_hashes.add(phone_hash)

                created += 1
            except Exception as e:
                errors.append(f"Row {i}: {str(e)}")

        if created:
            self.db.commit()

        return {"created": created, "updated": updated, "skipped": skipped, "errors": errors[:50]}

    # -------------------------------------------------------------------------
    # LEAD IMPORT
    # -------------------------------------------------------------------------

    def _import_leads(
        self,
        rows: List[dict],
        field_map: Dict[str, str],
        custom_map: Dict[str, str],
        skip_cols: set,
        mode: str,
    ) -> dict:
        BATCH_SIZE = 5000
        created, updated, skipped = 0, 0, 0
        batch_pending = 0
        errors = []

        # Pre-load existing lead hashes for dedup
        existing_hashes = set()
        for h in (
            self.db.query(CRMLead.contact_phone_hash, CRMLead.contact_email_hash)
            .filter(CRMLead.organization_id == self.org_id)
            .all()
        ):
            if h[0]:
                existing_hashes.add(("phone", h[0]))
            if h[1]:
                existing_hashes.add(("email", h[1]))

        for i, row in enumerate(rows, start=2):
            try:
                mapped = self._apply_mappings(row, field_map, custom_map, skip_cols)

                # Handle FirstName + LastName concatenation
                first = mapped.pop("_first_name", "").strip()
                last = mapped.pop("_last_name", "").strip()
                contact_name = mapped.get("contact_name", "").strip()
                if not contact_name and (first or last):
                    contact_name = f"{first} {last}".strip()
                    mapped["contact_name"] = contact_name

                # Handle timestamp fields
                updated_at_str = mapped.pop("_updated_at", None)
                last_activity_str = mapped.pop("_last_activity_at", None)

                if not any(mapped.get(f) for f in ("contact_name", "contact_phone", "contact_email")):
                    errors.append(f"Row {i}: missing name, phone, or email — skipped")
                    continue

                # PII hashing for dedup
                phone = mapped.get("contact_phone", "").strip()
                email = mapped.get("contact_email", "").strip()
                name = mapped.get("contact_name", "").strip()

                phone_hash = compute_pii_hash(phone, "phone") if phone else None
                email_hash = compute_pii_hash(email, "email") if email else None
                name_hash = compute_pii_hash(name, "name") if name else None

                # Dedup
                is_dup = False
                if phone_hash and ("phone", phone_hash) in existing_hashes:
                    is_dup = True
                if email_hash and ("email", email_hash) in existing_hashes:
                    is_dup = True

                if is_dup and mode == "insert":
                    skipped += 1
                    continue

                # Parse dates
                lead_created_at = self._parse_datetime(mapped.get("lead_created_at"))
                now = datetime.utcnow()

                custom_fields = mapped.pop("_custom_fields", None)

                # Handle vob_verified as boolean
                vob_verified = mapped.get("vob_verified")
                if isinstance(vob_verified, str):
                    vob_verified = vob_verified.lower() in ("true", "1", "yes")

                # Extract insurance fields (live on CRMLeadInsurance, not CRMLead)
                ins_provider = mapped.pop("insurance_name", None)
                ins_policy = mapped.pop("policy_number", None)
                ins_group = mapped.pop("group_id", None)
                ins_subscriber = mapped.pop("primary_subscriber", None)

                lead = CRMLead(
                    organization_id=self.org_id,
                    lead_id=f"SF-IMPORT-{uuid.uuid4().hex[:12].upper()}",
                    lead_source=mapped.get("lead_source") or "crm_import",
                    status=mapped.get("status") or "new",
                    contact_name=name or None,
                    contact_phone=phone or None,
                    contact_email=email or None,
                    contact_address=mapped.get("contact_address"),
                    contact_city=mapped.get("contact_city"),
                    contact_state=mapped.get("contact_state"),
                    contact_zip=mapped.get("contact_zip"),
                    contact_phone_hash=phone_hash,
                    contact_email_hash=email_hash,
                    contact_name_hash=name_hash,
                    disposition=mapped.get("disposition"),
                    notes=mapped.get("notes"),
                    facility_name=mapped.get("facility_name"),
                    company=mapped.get("company"),
                    referred_by=mapped.get("referred_by"),
                    referral_source=mapped.get("referral_source"),
                    how_did_you_hear=mapped.get("how_did_you_hear"),
                    gclid=mapped.get("gclid"),
                    campaign_id=self._safe_int(mapped.get("campaign_id")),
                    campaign_name=mapped.get("campaign_name"),
                    ad_group_name=mapped.get("ad_group_name"),
                    qualifying_factors=mapped.get("qualifying_factors") or [],
                    vob_status=mapped.get("vob_status"),
                    vob_verified=vob_verified if isinstance(vob_verified, bool) else False,
                    lead_score=self._safe_int(mapped.get("lead_score")) or 0,
                    custom_fields=custom_fields or {},
                    is_manual_entry=True,
                    created_by_user_id=self.user_id,
                    lead_created_at=lead_created_at or now,
                    created_at=now,
                    updated_at=now,
                    is_deleted=False,
                    lead_status_flag="none",
                    last_activity_at=now,
                )
                self.db.add(lead)

                # Create primary insurance record if any insurance data present
                if any([ins_provider, ins_policy, ins_group, ins_subscriber]):
                    self.db.flush()  # Get lead.id for FK
                    ins_record = CRMLeadInsurance(
                        organization_id=self.org_id,
                        lead_id=lead.id,
                        rank=1,
                        insurance_provider=ins_provider,
                        policy_number=ins_policy,
                        group_number=ins_group,
                        subscriber_name=ins_subscriber,
                    )
                    self.db.add(ins_record)

                # Track hashes for in-batch dedup
                if phone_hash:
                    existing_hashes.add(("phone", phone_hash))
                if email_hash:
                    existing_hashes.add(("email", email_hash))

                created += 1
                batch_pending += 1

                # Batch commit to limit memory pressure on large imports
                if batch_pending >= BATCH_SIZE:
                    self.db.commit()
                    logger.info(f"Lead import batch commit: {created} created so far")
                    batch_pending = 0
            except Exception as e:
                errors.append(f"Row {i}: {str(e)}")

        if batch_pending:
            self.db.commit()

        return {"created": created, "updated": updated, "skipped": skipped, "errors": errors[:50]}

    # -------------------------------------------------------------------------
    # HELPERS
    # -------------------------------------------------------------------------

    def _apply_mappings(
        self,
        row: dict,
        field_map: Dict[str, str],
        custom_map: Dict[str, str],
        skip_cols: set,
    ) -> dict:
        """Apply field mappings to a CSV row. Returns a flat dict with
        Clarion field names as keys, plus _custom_fields dict for custom values.
        """
        result = {}
        custom_fields = {}

        for source_col, raw_value in row.items():
            if not source_col or source_col in skip_cols:
                continue

            value = raw_value.strip() if raw_value else ""
            if not value:
                continue

            # Check standard field map
            target = field_map.get(source_col)
            if target:
                result[target] = value
                continue

            # Check custom field map
            custom_name = custom_map.get(source_col)
            if custom_name:
                custom_fields[custom_name] = value
                continue

            # Unmapped + not skipped = ignore (shouldn't happen with UI)

        if custom_fields:
            result["_custom_fields"] = custom_fields

        return result

    def _parse_datetime(self, value: Optional[str]) -> Optional[datetime]:
        """Parse a datetime string from various formats."""
        if not value:
            return None
        for fmt in (
            "%Y-%m-%dT%H:%M:%S.%fZ",
            "%Y-%m-%dT%H:%M:%S.%f%z",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d",
            "%m/%d/%Y",
            "%m/%d/%y",
        ):
            try:
                return datetime.strptime(value.strip()[:26], fmt)
            except ValueError:
                continue
        return None

    @staticmethod
    def _safe_int(value) -> Optional[int]:
        if value is None:
            return None
        try:
            return int(float(str(value).replace(",", "")))
        except (ValueError, TypeError):
            return None
