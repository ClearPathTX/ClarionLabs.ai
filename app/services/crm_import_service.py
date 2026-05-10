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
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.pii_encryption import compute_pii_hash

# Valid Clarion CRM statuses (canonical lowercase set)
_VALID_STATUSES = frozenset({
    "new", "contacted", "qualified", "vob_pending", "vob_verified",
    "admitted", "disqualified", "closed_lost", "follow_up",
})

# Salesforce status → Clarion status (case-insensitive lookup)
_SF_STATUS_MAP: Dict[str, str] = {
    # Direct matches (capitalization variants)
    "new": "new",
    "contacted": "contacted",
    "qualified": "qualified",
    "admitted": "admitted",
    "closed_lost": "closed_lost",
    # Follow-up variants
    "follow-up": "follow_up",
    "follow up": "follow_up",
    "ltfu potential": "follow_up",
    # Contacted variants (call attempts / call dispositions)
    "missed call": "contacted",
    "cb dnlvm": "contacted",
    "cb lvm": "contacted",
    "hang up": "contacted",
    "dead air/bad connection": "contacted",
    "facility call": "contacted",
    "comp call": "contacted",
    "language barrier": "contacted",
    # Disqualified variants
    "no funds/state insurance": "disqualified",
    "not seeking help": "disqualified",
    "not sa/mh": "disqualified",
    "unqualified": "disqualified",
    "adolescent": "disqualified",
    # Closed variants
    "long term sober": "closed_lost",
    "closed": "closed_lost",
    "closed lost": "closed_lost",
    "closed won": "admitted",
}


def _normalize_status(raw: str) -> str:
    """Normalize a raw Salesforce status to a valid Clarion CRM status."""
    if not raw:
        return "new"
    lower = raw.strip().lower()
    if lower in _VALID_STATUSES:
        return lower
    return _SF_STATUS_MAP.get(lower, "new")
from app.models.crm_models import (
    CRMAccount,
    CRMContact,
    CRMCustomFieldDefinition,
    CRMLead,
    CRMOpportunity,
)
from app.models.sqlalchemy_models import CRMLeadNote, CRMVOBRecord, CRMPreScreenRecord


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

    IMPORT_ORDER = {
        "account": 0, "contact": 1, "lead": 2, "opportunity": 3,
        "vob": 4, "pre_screen": 5, "task": 6, "opportunity_history": 7,
        "pitch_note": 8,
        "substance": 9, "medication": 10, "treatment_stay": 11, "hospitalization": 12,
    }

    def __init__(self, db: Session, org_id: str, user_id: Optional[int],
                 progress_callback=None, total_rows: int = 0):
        self.db = db
        self.org_id = org_id
        self.user_id = user_id
        self.sf_account_id_map: Dict[str, str] = {}  # SF Id → Clarion account.id
        self.account_name_map: Dict[str, str] = {}    # Normalized name → Clarion account.id
        self.sf_lead_id_map: Dict[str, int] = {}      # SF Lead Id → Clarion crm_enhancement.id
        self.sf_contact_id_map: Dict[str, str] = {}   # SF Contact Id → Clarion crm_contacts.id
        self.sf_opp_id_map: Dict[str, int] = {}       # SF Opp Id → Clarion crm_enhancement.id
        self._sf_maps_loaded = False
        self.progress_callback = progress_callback
        self._total_rows_processed = 0
        self._total_rows = total_rows
        self._completed_objects: List[dict] = []

    _PROGRESS_INTERVAL = 1000  # report to frontend every N rows (lightweight, no DB commit)

    def _report_progress(self, current_object: str, batch_rows: int = 0):
        """Report progress to the callback (if any)."""
        self._total_rows_processed += batch_rows
        if self.progress_callback:
            self.progress_callback(
                current_object,
                self._total_rows_processed,
                self._total_rows,
                self._completed_objects,
            )

    def _maybe_report_rows(self, current_object: str, rows_in_object: int):
        """Lightweight progress tick — fires every _PROGRESS_INTERVAL rows without
        touching the DB or committing. Keeps the frontend counter moving between
        batch commit boundaries."""
        if rows_in_object % self._PROGRESS_INTERVAL == 0 and self.progress_callback:
            self.progress_callback(
                current_object,
                self._total_rows_processed + rows_in_object,
                self._total_rows,
                self._completed_objects,
            )

    def _ensure_rls(self):
        """Re-activate RLS context and timeouts after commit/rollback/expunge_all.

        PostgreSQL SET ROLE is reset on every connection checkout (see
        session.py reset_role_on_checkout). Re-establish RLS and re-apply
        statement_timeout in case a fresh connection was checked out from
        the pool (the connect-event listener sets it to 120s).
        """
        try:
            self.db.execute(text("SET ROLE app_user"))
            self.db.execute(text(f"SET app.current_org_id = '{self.org_id}'"))
            self.db.execute(text("SET statement_timeout = '600000'"))
            self.db.execute(text("SET idle_in_transaction_session_timeout = '600000'"))
        except Exception as e:
            logger.warning(f"Failed to re-activate RLS: {e}")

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
            raw_files.pop(fname, None)
            return rows
        return self._run(configs, get_rows)

    def execute_from_file(
        self,
        file_path: str,
        is_zip: bool,
        zip_entries: Dict[str, Optional[str]],
        configs: List[dict],
    ) -> List[dict]:
        """Run import from a file on disk, extracting each CSV to a temp file
        and streaming rows to keep memory bounded."""
        import csv as csv_module
        import io
        import os
        import tempfile
        import zipfile

        # Extend DB statement timeout for large imports (10 minutes)
        try:
            self.db.execute(text("SET statement_timeout = '600000'"))
            self.db.execute(text("SET idle_in_transaction_session_timeout = '600000'"))
        except Exception as e:
            logger.warning(f"Could not extend DB timeout: {e}")

        def get_rows(fname: str):
            """Extract CSV to a temp file, then stream rows one at a time.

            Returns (row_count, generator) tuple.  The generator yields dicts
            and keeps only ONE row in memory at a time — critical for 400K+
            row CSVs that would otherwise OOM the container.
            """
            tmp_csv_path = None
            try:
                if is_zip:
                    entry_name = zip_entries.get(fname, fname)
                    if not entry_name:
                        return 0, iter([])
                    session_dir = os.path.dirname(file_path)
                    tmp_csv_path = os.path.join(session_dir, f"_extract_{fname}")
                    with zipfile.ZipFile(file_path) as zf:
                        with zf.open(entry_name) as src, open(tmp_csv_path, 'wb') as dst:
                            while True:
                                chunk = src.read(4 * 1024 * 1024)
                                if not chunk:
                                    break
                                dst.write(chunk)
                    csv_file_path = tmp_csv_path
                else:
                    csv_file_path = file_path

                # Detect encoding from first 8KB
                with open(csv_file_path, 'rb') as f:
                    head = f.read(8192)
                encoding = 'utf-8-sig'
                for enc in ('utf-8-sig', 'utf-8', 'latin-1'):
                    try:
                        head.decode(enc)
                        encoding = enc
                        break
                    except UnicodeDecodeError:
                        continue

                # Count rows by streaming (fast — only counts newlines)
                row_count = 0
                with open(csv_file_path, 'rb') as f:
                    while True:
                        chunk = f.read(1024 * 1024)
                        if not chunk:
                            break
                        row_count += chunk.count(b"\n")
                row_count = max(row_count - 1, 0)  # Subtract header

                file_size_mb = os.path.getsize(csv_file_path) / 1024 / 1024
                logger.info(f"Streaming {row_count:,} rows from {fname} ({file_size_mb:.1f} MB)")

                # Generator that streams rows from disk — cleanup on exhaustion
                _tmp = tmp_csv_path  # capture for closure

                def row_generator():
                    try:
                        with open(csv_file_path, 'r', encoding=encoding, errors='replace') as f:
                            reader = csv_module.DictReader(f)
                            for row in reader:
                                yield row
                    finally:
                        if _tmp and os.path.exists(_tmp):
                            try:
                                os.remove(_tmp)
                            except Exception:
                                pass

                return row_count, row_generator()

            except Exception as e:
                logger.error(f"Failed to parse {fname}: {e}")
                if tmp_csv_path and os.path.exists(tmp_csv_path):
                    try:
                        os.remove(tmp_csv_path)
                    except Exception:
                        pass
                return 0, iter([])

        return self._run(configs, get_rows)

    def _run(self, configs: List[dict], get_rows_fn) -> List[dict]:
        """Core import loop used by all execute methods.

        get_rows_fn may return:
          - A list of dicts (legacy execute / execute_lazy)
          - A (row_count, generator) tuple (execute_from_file — streaming)
        """
        import itertools

        ordered = sorted(configs, key=lambda c: self.IMPORT_ORDER.get(c["object_type"], 99))
        results = []

        # Reset per-run counters (preserve _total_rows if pre-set by caller)
        self._total_rows_processed = 0
        self._completed_objects = []

        # Pre-load existing accounts for name-based resolution
        self._load_existing_accounts()

        for config in ordered:
            filename = config["filename"]
            self._report_progress(config["object_type"])

            raw = get_rows_fn(filename)

            # Unpack streaming tuple vs legacy list
            if isinstance(raw, tuple):
                row_count, rows_iter = raw
            else:
                rows_iter = raw
                row_count = len(raw) if raw else 0

            if row_count == 0:
                result = {
                    "object_type": config["object_type"],
                    "created": 0,
                    "updated": 0,
                    "skipped": 0,
                    "errors": [f"No data found for {filename}"],
                    "custom_fields_created": [],
                }
                results.append(result)
                self._completed_objects.append(result)
                continue

            # Collect a small sample for custom field type inference,
            # then chain it back onto the iterator so no rows are lost.
            sample = list(itertools.islice(rows_iter, 100))
            rows_iter = itertools.chain(sample, rows_iter)

            if not self._total_rows:
                # No pre-calculated total — accumulate from per-CSV row counts
                self._total_rows += row_count
            self._ensure_rls()
            logger.info(f"Starting {config['object_type']} import: {row_count:,} rows")
            result = self._import_object(rows_iter, config, sample)
            results.append(result)
            self._completed_objects.append(result)
            self._report_progress(config["object_type"])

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

    def _import_object(self, rows, config: dict, sample: Optional[List[dict]] = None) -> dict:
        """Import a single object type.

        Args:
            rows: Iterable of row dicts (may be a list or a generator).
            config: Import config with object_type, mappings, mode.
            sample: Optional small sample of rows for custom field type inference.
                    If None, falls back to first 100 rows of `rows` (only safe if rows is a list).
        """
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

        # Auto-create custom field definitions (use sample for dropdown inference)
        custom_field_name_map = {}
        created_field_names = []
        if custom_cols:
            sample_rows = sample if sample else (rows[:100] if isinstance(rows, list) else [])
            custom_field_name_map = create_custom_field_definitions(
                self.db, self.org_id, object_type, custom_cols, sample_rows,
            )
            created_field_names = list(custom_field_name_map.values())

        # Import rows
        if object_type == "account":
            result = self._import_accounts(rows, field_map, custom_field_name_map, skip_cols, mode)
        elif object_type == "contact":
            result = self._import_contacts(rows, field_map, custom_field_name_map, skip_cols, mode)
        elif object_type == "lead":
            result = self._import_leads(rows, field_map, custom_field_name_map, skip_cols, mode)
        elif object_type == "opportunity":
            result = self._import_opportunities(rows, field_map, custom_field_name_map, skip_cols, mode)
        elif object_type == "vob":
            result = self._import_vob_records(rows, field_map, custom_field_name_map, skip_cols, mode)
        elif object_type == "pre_screen":
            result = self._import_pre_screens(rows, field_map, custom_field_name_map, skip_cols, mode)
        elif object_type == "task":
            result = self._import_tasks(rows, field_map, custom_field_name_map, skip_cols, mode)
        elif object_type == "opportunity_history":
            result = self._import_opportunity_history(rows, field_map, custom_field_name_map, skip_cols, mode)
        elif object_type == "pitch_note":
            result = self._import_pitch_notes(rows, field_map, custom_field_name_map, skip_cols, mode)
        elif object_type in ("substance", "medication", "treatment_stay", "hospitalization"):
            result = self._import_secondary_object(rows, object_type)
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
        BATCH_SIZE = 10000
        created, updated, skipped = 0, 0, 0
        errors = []
        now = datetime.utcnow()
        bulk_batch: List[dict] = []
        rows_in_obj = 0

        for i, row in enumerate(rows, start=2):
            rows_in_obj += 1
            self._maybe_report_rows("account", rows_in_obj)
            try:
                mapped = self._apply_mappings(row, field_map, custom_map, skip_cols)
                name = mapped.get("name", "").strip()
                if not name:
                    first = row.get("FirstName", "").strip()
                    last = row.get("LastName", "").strip()
                    name = f"{first} {last}".strip()
                if not name:
                    skipped += 1
                    continue

                sf_id = row.get("Id", "").strip()
                norm_name = name.lower()
                existing_id = self.account_name_map.get(norm_name)

                if existing_id and mode == "insert":
                    if sf_id:
                        self.sf_account_id_map[sf_id] = existing_id
                    skipped += 1
                    continue

                if existing_id and mode == "upsert":
                    acc = self.db.query(CRMAccount).get(existing_id)
                    if acc:
                        self._update_account_fields(acc, mapped)
                        if sf_id:
                            self.sf_account_id_map[sf_id] = existing_id
                        updated += 1
                    continue

                custom_fields = mapped.pop("_custom_fields", None)
                new_id = str(uuid.uuid4())
                self.account_name_map[norm_name] = new_id
                if sf_id:
                    self.sf_account_id_map[sf_id] = new_id

                bulk_batch.append({
                    "id": new_id,
                    "organization_id": self.org_id,
                    "name": name,
                    "account_type": mapped.get("account_type"),
                    "industry": mapped.get("industry"),
                    "website": mapped.get("website"),
                    "phone": mapped.get("phone"),
                    "billing_address": mapped.get("billing_address"),
                    "billing_city": mapped.get("billing_city"),
                    "billing_state": mapped.get("billing_state"),
                    "billing_zip": mapped.get("billing_zip"),
                    "description": mapped.get("description"),
                    "custom_fields": custom_fields or {},
                    "owner_user_id": self.user_id,
                    "created_by_user_id": self.user_id,
                    "created_at": now,
                    "updated_at": now,
                })
                created += 1

                if len(bulk_batch) >= BATCH_SIZE:
                    self.db.bulk_insert_mappings(CRMAccount, bulk_batch)
                    self.db.commit()
                    self._ensure_rls()
                    self._report_progress("account", len(bulk_batch))
                    logger.info(f"Account bulk insert: {created} created so far")
                    bulk_batch = []

            except Exception as e:
                errors.append(f"Row {i}: {str(e)[:200]}")
                try:
                    self.db.rollback()
                    self._ensure_rls()
                    bulk_batch = []
                except Exception:
                    pass

        if bulk_batch:
            self.db.bulk_insert_mappings(CRMAccount, bulk_batch)
            self.db.commit()
            self._ensure_rls()
            self._report_progress("account", len(bulk_batch))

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
        BATCH_SIZE = 10000
        created, updated, skipped = 0, 0, 0
        errors = []
        now = datetime.utcnow()
        bulk_batch: List[dict] = []
        rows_in_obj = 0

        # Pre-load existing contact hashes for dedup (capped to avoid OOM on
        # large tables — previous failed imports can leave millions of rows).
        existing_email_hashes: set = set()
        existing_phone_hashes: set = set()
        contact_count = (
            self.db.query(CRMContact.id)
            .filter(CRMContact.organization_id == self.org_id)
            .count()
        )
        if contact_count <= 100_000:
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
            logger.info(f"Contact dedup: pre-loaded {len(existing_email_hashes)} email + {len(existing_phone_hashes)} phone hashes")
        else:
            logger.warning(
                f"Contact dedup: skipping pre-load ({contact_count:,} rows > 100K). "
                f"Within-import dedup only."
            )

        for i, row in enumerate(rows, start=2):
            rows_in_obj += 1
            self._maybe_report_rows("contact", rows_in_obj)
            try:
                mapped = self._apply_mappings(row, field_map, custom_map, skip_cols)

                last_name = mapped.get("last_name", "").strip()
                if not last_name:
                    full = mapped.get("_full_name", "").strip()
                    if full:
                        parts = full.rsplit(" ", 1)
                        mapped["first_name"] = parts[0] if len(parts) > 1 else ""
                        last_name = parts[-1]
                    else:
                        errors.append(f"Row {i}: missing last_name — skipped")
                        continue

                email = mapped.get("email", "").strip()
                phone = mapped.get("phone", "").strip() or mapped.get("mobile", "").strip()
                email_hash = compute_pii_hash(email, "email") if email else None
                phone_hash = compute_pii_hash(phone, "phone") if phone else None

                is_dup = (
                    (email_hash and email_hash in existing_email_hashes) or
                    (phone_hash and phone_hash in existing_phone_hashes)
                )
                if is_dup and mode == "insert":
                    skipped += 1
                    if (skipped + created) % 25000 == 0:
                        self._report_progress("contact", 0)
                    continue

                account_id = None
                account_ref = mapped.pop("_account_ref", None)
                if account_ref:
                    account_id = self.sf_account_id_map.get(account_ref) or \
                                 self.account_name_map.get(account_ref.strip().lower())

                custom_fields = mapped.pop("_custom_fields", None)

                if email_hash:
                    existing_email_hashes.add(email_hash)
                if phone_hash:
                    existing_phone_hashes.add(phone_hash)

                bulk_batch.append({
                    "id": str(uuid.uuid4()),
                    "organization_id": self.org_id,
                    "account_id": account_id,
                    "salutation": mapped.get("salutation"),
                    "first_name": mapped.get("first_name"),
                    "middle_name": mapped.get("middle_name"),
                    "last_name": last_name,
                    "suffix": mapped.get("suffix"),
                    "title": mapped.get("title"),
                    "department": mapped.get("department"),
                    "email": email or None,
                    "phone": phone or None,
                    "mobile": mapped.get("mobile"),
                    "fax": mapped.get("fax"),
                    "gclid": mapped.get("gclid"),
                    "mailing_street": mapped.get("mailing_street"),
                    "mailing_city": mapped.get("mailing_city"),
                    "mailing_state": mapped.get("mailing_state"),
                    "mailing_zip": mapped.get("mailing_zip"),
                    "mailing_country": mapped.get("mailing_country"),
                    "email_hash": email_hash,
                    "phone_hash": phone_hash,
                    "nurture_stage": mapped.get("nurture_stage") or "cold",
                    "source": mapped.get("source") or "import",
                    "description": mapped.get("description"),
                    "custom_fields": custom_fields or {},
                    "owner_user_id": self.user_id,
                    "created_by_user_id": self.user_id,
                    "created_at": now,
                    "updated_at": now,
                    "is_deleted": False,
                    "activity_count": 0,
                })
                created += 1

                if len(bulk_batch) >= BATCH_SIZE:
                    self.db.bulk_insert_mappings(CRMContact, bulk_batch)
                    self.db.commit()
                    self._ensure_rls()
                    self._report_progress("contact", len(bulk_batch))
                    logger.info(f"Contact bulk insert: {created} created so far")
                    bulk_batch = []

            except Exception as e:
                errors.append(f"Row {i}: {str(e)[:200]}")
                try:
                    self.db.rollback()
                    self._ensure_rls()
                    bulk_batch = []
                except Exception:
                    pass

        if bulk_batch:
            self.db.bulk_insert_mappings(CRMContact, bulk_batch)
            self.db.commit()
            self._ensure_rls()
            self._report_progress("contact", len(bulk_batch))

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
        rows_in_obj = 0

        # Pre-load existing lead hashes for dedup (capped to avoid OOM)
        existing_hashes: set = set()
        lead_count = (
            self.db.query(CRMLead.id)
            .filter(CRMLead.organization_id == self.org_id)
            .count()
        )
        if lead_count <= 200_000:
            for h in (
                self.db.query(CRMLead.contact_phone_hash, CRMLead.contact_email_hash)
                .filter(CRMLead.organization_id == self.org_id)
                .all()
            ):
                if h[0]:
                    existing_hashes.add(("phone", h[0]))
                if h[1]:
                    existing_hashes.add(("email", h[1]))
            logger.info(f"Lead dedup: pre-loaded {len(existing_hashes)} hashes")
        else:
            logger.warning(
                f"Lead dedup: skipping pre-load ({lead_count:,} rows > 200K). "
                f"Within-import dedup only."
            )

        now = datetime.utcnow()
        bulk_batch: List[dict] = []

        for i, row in enumerate(rows, start=2):
            rows_in_obj += 1
            self._maybe_report_rows("lead", rows_in_obj)
            try:
                mapped = self._apply_mappings(row, field_map, custom_map, skip_cols)

                first = mapped.pop("_first_name", "").strip()
                last = mapped.pop("_last_name", "").strip()
                contact_name = mapped.get("contact_name", "").strip()
                if not contact_name and (first or last):
                    contact_name = f"{first} {last}".strip()

                mapped.pop("_updated_at", None)
                mapped.pop("_last_activity_at", None)

                if not any([contact_name, mapped.get("contact_phone"), mapped.get("contact_email")]):
                    errors.append(f"Row {i}: missing name, phone, or email — skipped")
                    continue

                phone = mapped.get("contact_phone", "").strip()
                email = mapped.get("contact_email", "").strip()
                name = contact_name

                phone_hash = compute_pii_hash(phone, "phone") if phone else None
                email_hash = compute_pii_hash(email, "email") if email else None
                name_hash = compute_pii_hash(name, "name") if name else None

                is_dup = (
                    (phone_hash and ("phone", phone_hash) in existing_hashes) or
                    (email_hash and ("email", email_hash) in existing_hashes)
                )
                if is_dup and mode == "insert":
                    skipped += 1
                    if (skipped + created) % 25000 == 0:
                        self._report_progress("lead", 0)
                    continue

                lead_created_at = self._parse_datetime(mapped.get("lead_created_at"))
                custom_fields = mapped.pop("_custom_fields", None)

                vob_verified = mapped.get("vob_verified")
                if isinstance(vob_verified, str):
                    vob_verified = vob_verified.lower() in ("true", "1", "yes")
                elif not isinstance(vob_verified, bool):
                    vob_verified = False

                if phone_hash:
                    existing_hashes.add(("phone", phone_hash))
                if email_hash:
                    existing_hashes.add(("email", email_hash))

                bulk_batch.append({
                    "organization_id": self.org_id,
                    "lead_id": f"SF-IMPORT-{uuid.uuid4().hex[:12].upper()}",
                    "lead_source": mapped.get("lead_source") or "crm_import",
                    "status": _normalize_status(mapped.get("status", "")),
                    "contact_name": name or None,
                    "contact_phone": phone or None,
                    "contact_email": email or None,
                    "contact_address": mapped.get("contact_address"),
                    "contact_city": mapped.get("contact_city"),
                    "contact_state": mapped.get("contact_state"),
                    "contact_zip": mapped.get("contact_zip"),
                    "contact_phone_hash": phone_hash,
                    "contact_email_hash": email_hash,
                    "contact_name_hash": name_hash,
                    "disposition": mapped.get("disposition"),
                    "notes": mapped.get("notes"),
                    "facility_name": mapped.get("facility_name"),
                    "company": mapped.get("company"),
                    "referred_by": mapped.get("referred_by"),
                    "referral_source": mapped.get("referral_source"),
                    "how_did_you_hear": mapped.get("how_did_you_hear"),
                    "gclid": mapped.get("gclid"),
                    "campaign_id": self._safe_int(mapped.get("campaign_id")),
                    "campaign_name": mapped.get("campaign_name"),
                    "ad_group_name": mapped.get("ad_group_name"),
                    "qualifying_factors": mapped.get("qualifying_factors") or [],
                    "vob_status": mapped.get("vob_status"),
                    "vob_verified": vob_verified,
                    "lead_score": self._safe_int(mapped.get("lead_score")) or 0,
                    "custom_fields": custom_fields or {},
                    "is_manual_entry": True,
                    "created_by_user_id": self.user_id,
                    "lead_created_at": lead_created_at or now,
                    "created_at": now,
                    "updated_at": now,
                    "is_deleted": False,
                    "lead_status_flag": "none",
                    "last_activity_at": now,
                    "insurance_name": mapped.get("insurance_name"),
                    "policy_number": mapped.get("policy_number"),
                    "group_id": mapped.get("group_id"),
                    "primary_subscriber": mapped.get("primary_subscriber"),
                })
                created += 1

                if len(bulk_batch) >= BATCH_SIZE:
                    self.db.bulk_insert_mappings(CRMLead, bulk_batch)
                    self.db.commit()
                    self._ensure_rls()
                    self._report_progress("lead", len(bulk_batch))
                    logger.info(f"Lead bulk insert: {created} created so far")
                    bulk_batch = []

            except Exception as e:
                errors.append(f"Row {i}: {str(e)[:200]}")
                try:
                    self.db.rollback()
                    self._ensure_rls()
                    bulk_batch = []
                except Exception:
                    pass

        if bulk_batch:
            self.db.bulk_insert_mappings(CRMLead, bulk_batch)
            self.db.commit()
            self._ensure_rls()
            self._report_progress("lead", len(bulk_batch))

        return {"created": created, "updated": updated, "skipped": skipped, "errors": errors[:50]}

    # -------------------------------------------------------------------------
    # OPPORTUNITY IMPORT
    # -------------------------------------------------------------------------

    def _import_opportunities(
        self,
        rows: List[dict],
        field_map: Dict[str, str],
        custom_map: Dict[str, str],
        skip_cols: set,
        mode: str,
    ) -> dict:
        """Import Opportunities into crm_opportunities (dedicated table).

        Deduplicates by salesforce_id within the org. Resolves account
        references from previously imported crm_accounts rows.
        """
        BATCH_SIZE = 5000
        created, updated, skipped = 0, 0, 0
        batch_pending = 0
        errors = []
        rows_in_obj = 0

        # Pre-load existing salesforce_ids for dedup
        existing_sf_ids: set = set()
        for (sf_id,) in (
            self.db.query(CRMOpportunity.salesforce_id)
            .filter(
                CRMOpportunity.organization_id == self.org_id,
                CRMOpportunity.salesforce_id.isnot(None),
            )
            .all()
        ):
            existing_sf_ids.add(sf_id)

        for i, row in enumerate(rows, start=2):
            rows_in_obj += 1
            self._maybe_report_rows("opportunity", rows_in_obj)
            try:
                mapped = self._apply_mappings(row, field_map, custom_map, skip_cols)

                # Assemble contact_name from separate first/last when mapped individually
                first = mapped.pop("_first_name", "").strip()
                last = mapped.pop("_last_name", "").strip()
                if (first or last) and not mapped.get("contact_name"):
                    mapped["contact_name"] = f"{first} {last}".strip()

                sf_id = mapped.pop("_sf_id", None) or row.get("Id", "").strip() or None

                # Dedup by SF Id
                if sf_id and sf_id in existing_sf_ids:
                    if mode == "insert":
                        skipped += 1
                        continue
                    # upsert: update existing record
                    existing = (
                        self.db.query(CRMOpportunity)
                        .filter(
                            CRMOpportunity.organization_id == self.org_id,
                            CRMOpportunity.salesforce_id == sf_id,
                        )
                        .first()
                    )
                    if existing:
                        self._update_opportunity_fields(existing, mapped)
                        updated += 1
                        batch_pending += 1
                    else:
                        skipped += 1
                    continue

                # Resolve account → account_id + facility_name
                account_ref = mapped.pop("_account_ref", None)
                account_id: Optional[str] = None
                facility_name = mapped.get("facility_name")
                if account_ref:
                    clarion_acc_id = self.sf_account_id_map.get(account_ref)
                    if clarion_acc_id:
                        account_id = clarion_acc_id
                        if not facility_name:
                            acc = self.db.query(CRMAccount).get(clarion_acc_id)
                            if acc:
                                facility_name = acc.name

                # Opportunity name — fall back to contact name
                opp_name = (mapped.get("name") or "").strip()
                contact_name = mapped.get("contact_name") or opp_name or None
                if not opp_name:
                    opp_name = contact_name or f"Opportunity {sf_id or uuid.uuid4().hex[:8].upper()}"

                # Parse dates + booleans
                close_date = self._parse_datetime(mapped.get("close_date"))
                created_date = self._parse_datetime(mapped.get("created_date"))
                now = datetime.utcnow()

                is_closed = mapped.get("is_closed")
                if isinstance(is_closed, str):
                    is_closed = is_closed.lower() in ("true", "1", "yes")
                is_won = mapped.get("is_won")
                if isinstance(is_won, str):
                    is_won = is_won.lower() in ("true", "1", "yes")

                def _decimal(val):
                    if val is None:
                        return None
                    try:
                        return float(str(val).replace(",", "").strip())
                    except (ValueError, TypeError):
                        return None

                custom_fields = mapped.pop("_custom_fields", None) or {}

                opp = CRMOpportunity(
                    id=str(uuid.uuid4()),
                    organization_id=self.org_id,
                    salesforce_id=sf_id,
                    source_crm="salesforce",
                    name=opp_name,
                    stage_name=mapped.get("stage_name") or None,
                    amount=_decimal(mapped.get("amount")),
                    probability=_decimal(mapped.get("probability")),
                    expected_revenue=_decimal(mapped.get("expected_revenue")),
                    close_date=close_date,
                    is_closed=bool(is_closed),
                    is_won=bool(is_won),
                    opportunity_type=mapped.get("opportunity_type") or None,
                    lead_source=mapped.get("lead_source") or None,
                    next_step=mapped.get("next_step") or None,
                    description=mapped.get("description") or None,
                    contact_name=contact_name,
                    contact_phone=mapped.get("contact_phone") or None,
                    contact_email=mapped.get("contact_email") or None,
                    facility_name=facility_name or None,
                    account_id=account_id,
                    gclid=mapped.get("gclid") or None,
                    utm_source=mapped.get("utm_source") or None,
                    utm_medium=mapped.get("utm_medium") or None,
                    utm_campaign=mapped.get("utm_campaign") or None,
                    custom_fields=custom_fields,
                    created_by_user_id=self.user_id,
                    created_at=created_date or now,
                    updated_at=now,
                    is_deleted=False,
                )
                self.db.add(opp)
                if sf_id:
                    existing_sf_ids.add(sf_id)

                created += 1
                batch_pending += 1

                if batch_pending >= BATCH_SIZE:
                    self.db.commit()
                    self.db.expunge_all()
                    self._ensure_rls()
                    self._report_progress("opportunity", batch_pending)
                    logger.info(f"Opportunity import batch commit: {created} created so far")
                    batch_pending = 0

            except Exception as e:
                errors.append(f"Row {i}: {str(e)[:200]}")
                try:
                    self.db.rollback()
                    self._ensure_rls()
                except Exception:
                    pass

        if batch_pending:
            self.db.commit()
            self.db.expunge_all()
            self._report_progress("opportunity", batch_pending)

        return {"created": created, "updated": updated, "skipped": skipped, "errors": errors[:50]}

    def _update_opportunity_fields(self, opp: CRMOpportunity, mapped: dict) -> None:
        """Apply mapped fields onto an existing CRMOpportunity for upsert.

        Mirrors the type coercion used during creation: numeric strings are
        parsed, dates go through _parse_datetime, and booleans accept
        "true"/"1"/"yes" strings from CSV.
        """
        def _decimal(val):
            if val is None:
                return None
            try:
                return float(str(val).replace(",", "").strip())
            except (ValueError, TypeError):
                return None

        def _bool(val):
            if val is None:
                return None
            if isinstance(val, bool):
                return val
            return str(val).lower() in ("true", "1", "yes")

        # Text fields — set as-is if present
        for src in ("stage_name", "opportunity_type", "lead_source", "next_step",
                    "description", "contact_name", "contact_phone", "contact_email",
                    "facility_name"):
            val = mapped.get(src)
            if val is not None:
                setattr(opp, src, val)

        # Numeric fields — parse from CSV strings
        for src in ("amount", "probability", "expected_revenue"):
            val = _decimal(mapped.get(src))
            if val is not None:
                setattr(opp, src, val)

        # Date field
        close_date = self._parse_datetime(mapped.get("close_date"))
        if close_date is not None:
            opp.close_date = close_date

        # Boolean fields
        for src in ("is_closed", "is_won"):
            val = _bool(mapped.get(src))
            if val is not None:
                setattr(opp, src, val)

        opp.updated_at = datetime.utcnow()

    # -------------------------------------------------------------------------
    # SF ID MAP LOADER
    # -------------------------------------------------------------------------

    def _load_sf_id_maps(self):
        """Build SF Id → Clarion ID lookup maps from previously imported records.

        Called lazily before VOB/PreScreen/Task/OpportunityHistory import.
        Reads only id + lead_id columns — safe even for large orgs.

        Opportunity resolution:
          1. Legacy path — SF-OPP-* entries in crm_enhancement (pre-migration data)
          2. New path    — crm_opportunities.salesforce_id where lead_id IS NOT NULL
             (opportunity was linked to a lead at import time or manually)
          If an opportunity has no lead_id the VOB/PreScreen row will be skipped
          with an explicit error message rather than silently.
        """
        if self._sf_maps_loaded:
            return

        # SF-IMPORT-<hex> leads (from Lead.csv import)
        for row in (
            self.db.query(CRMLead.id, CRMLead.lead_id)
            .filter(
                CRMLead.organization_id == self.org_id,
                CRMLead.lead_id.like("SF-IMPORT-%"),
            )
            .yield_per(5000)
            .all()
        ):
            suffix = row.lead_id[len("SF-IMPORT-"):]
            self.sf_lead_id_map[suffix] = row.id

        # Legacy: SF-OPP-<sfid> leads (pre-migration data in crm_enhancement)
        for row in (
            self.db.query(CRMLead.id, CRMLead.lead_id)
            .filter(
                CRMLead.organization_id == self.org_id,
                CRMLead.lead_id.like("SF-OPP-%"),
            )
            .yield_per(5000)
            .all()
        ):
            sf_id = row.lead_id[len("SF-OPP-"):]
            self.sf_opp_id_map[sf_id] = row.id

        # New: crm_opportunities with salesforce_id + a linked lead_id
        # Only opportunities that have a lead_id can anchor VOB/PreScreen rows
        try:
            for row in (
                self.db.query(CRMOpportunity.salesforce_id, CRMOpportunity.lead_id)
                .filter(
                    CRMOpportunity.organization_id == self.org_id,
                    CRMOpportunity.salesforce_id.isnot(None),
                    CRMOpportunity.lead_id.isnot(None),
                )
                .yield_per(5000)
                .all()
            ):
                # Don't overwrite a legacy entry — legacy is already correct
                if row.salesforce_id not in self.sf_opp_id_map:
                    self.sf_opp_id_map[row.salesforce_id] = row.lead_id
        except Exception as e:
            logger.warning(f"Could not load crm_opportunities SF ID map: {e}")

        self._sf_maps_loaded = True
        logger.info(
            f"SF ID maps loaded: {len(self.sf_lead_id_map)} leads, "
            f"{len(self.sf_opp_id_map)} opportunities — org={self.org_id}"
        )

    def _resolve_sf_ref(self, sf_id: Optional[str]) -> Optional[int]:
        """Resolve a Salesforce WhoId/WhatId/Opportunity__c to a Clarion lead integer ID.

        Returns None when:
          - sf_id is empty/None
          - The SF ID doesn't exist in this org's imported data
          - The SF ID resolves to a crm_opportunities row that has no lead_id
            (standalone opportunity — VOB/PreScreen require a lead anchor)
        """
        if not sf_id:
            return None
        return self.sf_opp_id_map.get(sf_id) or self.sf_lead_id_map.get(sf_id)

    # -------------------------------------------------------------------------
    # VOB RECORD IMPORT
    # -------------------------------------------------------------------------

    def _import_vob_records(
        self,
        rows,
        field_map: Dict[str, str],
        custom_map: Dict[str, str],
        skip_cols: set,
        mode: str,
    ) -> dict:
        """Import Salesforce VOB__c records into crm_vob_records."""
        from decimal import Decimal, InvalidOperation

        BATCH_SIZE = 2000
        created, updated, skipped = 0, 0, 0
        batch_pending = 0
        errors = []

        self._load_sf_id_maps()

        for i, row in enumerate(rows, start=2):
            try:
                mapped = self._apply_mappings(row, field_map, custom_map, skip_cols)

                # Resolve lead — try _opp_ref first, then _lead_ref
                opp_ref = mapped.pop("_opp_ref", None) or row.get("Opportunity__c", "").strip()
                lead_ref = mapped.pop("_lead_ref", None) or row.get("Lead__c", "").strip()
                contact_ref = mapped.pop("_contact_ref", None)

                lead_id = self._resolve_sf_ref(opp_ref) or self._resolve_sf_ref(lead_ref)
                if not lead_id:
                    skipped += 1
                    if skipped <= 50:
                        errors.append(f"Row {i}: unresolvable SF ref opp={opp_ref!r} lead={lead_ref!r} — skipped")
                    continue

                def safe_decimal(val) -> Optional[Decimal]:
                    if not val:
                        return None
                    try:
                        return Decimal(str(val).replace(",", "").replace("$", "").strip())
                    except InvalidOperation:
                        return None

                vob = CRMVOBRecord(
                    id=str(uuid.uuid4()),
                    organization_id=self.org_id,
                    lead_id=lead_id,
                    pulled_by_user_id=self.user_id,
                    pulled_at=self._parse_datetime(mapped.get("created_at")) or datetime.utcnow(),
                    insurance_provider=mapped.get("insurance_provider"),
                    member_id=mapped.get("member_id"),
                    plan_type=mapped.get("plan_type"),
                    status=mapped.get("status") or "working",
                    priority=mapped.get("priority"),
                    program=mapped.get("program"),
                    facility_name=mapped.get("facility_name"),
                    deductible=safe_decimal(mapped.get("deductible")),
                    deductible_met=safe_decimal(mapped.get("deductible_met")),
                    out_of_pocket_max=safe_decimal(mapped.get("out_of_pocket_max")),
                    oop_met=safe_decimal(mapped.get("oop_met")),
                    coinsurance_percent=self._safe_int(mapped.get("coinsurance_percent")),
                    copay=safe_decimal(mapped.get("copay")),
                    notes=mapped.get("notes"),
                    approval_notes=mapped.get("approval_notes"),
                    denial_reason=mapped.get("denial_reason"),
                    created_at=self._parse_datetime(mapped.get("created_at")) or datetime.utcnow(),
                )
                self.db.add(vob)
                created += 1
                batch_pending += 1

                if batch_pending >= BATCH_SIZE:
                    self.db.commit()
                    self.db.expunge_all()
                    self._ensure_rls()
                    self._report_progress("vob", batch_pending)
                    logger.info(f"VOB import batch commit: {created} created so far")
                    batch_pending = 0

            except Exception as e:
                errors.append(f"Row {i}: {str(e)[:200]}")
                try:
                    self.db.rollback()
                    self._ensure_rls()
                except Exception:
                    pass

        if batch_pending:
            self.db.commit()
            self.db.expunge_all()
            self._report_progress("vob", batch_pending)

        return {"created": created, "updated": updated, "skipped": skipped, "errors": errors[:50]}

    # -------------------------------------------------------------------------
    # PRE-SCREEN IMPORT
    # -------------------------------------------------------------------------

    def _import_pre_screens(
        self,
        rows,
        field_map: Dict[str, str],
        custom_map: Dict[str, str],
        skip_cols: set,
        mode: str,
    ) -> dict:
        """Import Salesforce Pre_Screen__c / MH_Pre_Screen__c into crm_pre_screen_records."""
        BATCH_SIZE = 2000
        created, updated, skipped = 0, 0, 0
        batch_pending = 0
        errors = []

        self._load_sf_id_maps()

        for i, row in enumerate(rows, start=2):
            try:
                mapped = self._apply_mappings(row, field_map, custom_map, skip_cols)

                opp_ref = mapped.pop("_opp_ref", None) or row.get("Opportunity__c", "").strip()
                lead_ref = mapped.pop("_lead_ref", None) or row.get("Lead__c", "").strip()
                mapped.pop("_contact_ref", None)

                lead_id = self._resolve_sf_ref(opp_ref) or self._resolve_sf_ref(lead_ref)
                if not lead_id:
                    skipped += 1
                    if skipped <= 50:
                        errors.append(f"Row {i}: unresolvable SF ref — skipped")
                    continue

                pre_screen = CRMPreScreenRecord(
                    id=str(uuid.uuid4()),
                    organization_id=self.org_id,
                    lead_id=lead_id,
                    submitted_by_user_id=self.user_id,
                    status=mapped.get("status") or "submitted",
                    substance_history=mapped.get("substance_history"),
                    mental_health_history=mapped.get("mental_health_history"),
                    current_medications=mapped.get("current_medications"),
                    medical_conditions=mapped.get("medical_conditions"),
                    prior_treatment=mapped.get("prior_treatment"),
                    suicide_risk_level=mapped.get("suicide_risk_level"),
                    clinical_notes=mapped.get("clinical_notes"),
                    created_at=self._parse_datetime(mapped.get("created_at")) or datetime.utcnow(),
                )
                self.db.add(pre_screen)
                created += 1
                batch_pending += 1

                if batch_pending >= BATCH_SIZE:
                    self.db.commit()
                    self.db.expunge_all()
                    self._ensure_rls()
                    self._report_progress("pre_screen", batch_pending)
                    logger.info(f"Pre-screen import batch commit: {created} created so far")
                    batch_pending = 0

            except Exception as e:
                errors.append(f"Row {i}: {str(e)[:200]}")
                try:
                    self.db.rollback()
                    self._ensure_rls()
                except Exception:
                    pass

        if batch_pending:
            self.db.commit()
            self.db.expunge_all()
            self._report_progress("pre_screen", batch_pending)

        return {"created": created, "updated": updated, "skipped": skipped, "errors": errors[:50]}

    # -------------------------------------------------------------------------
    # TASK IMPORT (SF Tasks → crm_lead_notes)
    # -------------------------------------------------------------------------

    def _import_tasks(
        self,
        rows,
        field_map: Dict[str, str],
        custom_map: Dict[str, str],
        skip_cols: set,
        mode: str,
    ) -> dict:
        """Import Salesforce Tasks into crm_lead_notes as activity history.

        Tasks are stored as note_type='system' notes. WhoId and WhatId are
        resolved to Clarion lead IDs where possible; unresolvable tasks are
        stored as orphan notes (lead_id=NULL is allowed on crm_lead_notes).
        """
        BATCH_SIZE = 5000
        created, skipped = 0, 0
        batch_pending = 0
        errors = []

        self._load_sf_id_maps()

        for i, row in enumerate(rows, start=2):
            try:
                mapped = self._apply_mappings(row, field_map, custom_map, skip_cols)

                who_id = mapped.pop("_who_id", None) or row.get("WhoId", "").strip()
                what_id = mapped.pop("_what_id", None) or row.get("WhatId", "").strip()

                # Resolve lead: WhatId (opportunity) takes priority, then WhoId (lead/contact)
                lead_id = self._resolve_sf_ref(what_id) or self._resolve_sf_ref(who_id)

                subject = mapped.get("subject", "").strip() or "SF Task"
                body = mapped.get("content", "").strip()
                call_disp = mapped.get("call_disposition", "").strip()
                task_type = mapped.get("task_type", "").strip()

                # Build rich content line
                content_parts = [subject]
                if body:
                    content_parts.append(body)
                if call_disp:
                    content_parts.append(f"Disposition: {call_disp}")
                content = "\n\n".join(content_parts)

                # Choose note_type based on task type
                note_type = "call_note" if task_type.lower() in ("call", "log a call") else "system"

                note = CRMLeadNote(
                    id=str(uuid.uuid4()),
                    organization_id=self.org_id,
                    lead_id=lead_id,  # nullable — orphan notes allowed
                    user_id=self.user_id,
                    content=content or "(empty task)",
                    note_type=note_type,
                    metadata_json={
                        "sf_task_id": row.get("Id", ""),
                        "sf_status": mapped.get("task_status"),
                        "sf_priority": mapped.get("priority"),
                        "call_duration": self._safe_int(mapped.get("call_duration")),
                        "activity_date": mapped.get("activity_date"),
                        "sf_who_id": who_id or None,
                        "sf_what_id": what_id or None,
                    },
                    created_at=self._parse_datetime(mapped.get("created_at")) or datetime.utcnow(),
                )
                self.db.add(note)
                created += 1
                batch_pending += 1

                if batch_pending >= BATCH_SIZE:
                    self.db.commit()
                    self.db.expunge_all()
                    self._ensure_rls()
                    self._report_progress("task", batch_pending)
                    logger.info(f"Task import batch commit: {created} created so far")
                    batch_pending = 0

            except Exception as e:
                errors.append(f"Row {i}: {str(e)[:200]}")
                try:
                    self.db.rollback()
                    self._ensure_rls()
                except Exception:
                    pass

        if batch_pending:
            self.db.commit()
            self.db.expunge_all()
            self._report_progress("task", batch_pending)

        return {"created": created, "updated": 0, "skipped": skipped, "errors": errors[:50]}

    # -------------------------------------------------------------------------
    # OPPORTUNITY HISTORY IMPORT → crm_lead_notes (status_change notes)
    # -------------------------------------------------------------------------

    def _import_opportunity_history(
        self,
        rows,
        field_map: Dict[str, str],
        custom_map: Dict[str, str],
        skip_cols: set,
        mode: str,
    ) -> dict:
        """Import Salesforce OpportunityHistory into crm_lead_notes as stage change notes."""
        BATCH_SIZE = 5000
        created, skipped = 0, 0
        batch_pending = 0
        errors = []

        self._load_sf_id_maps()

        for i, row in enumerate(rows, start=2):
            try:
                mapped = self._apply_mappings(row, field_map, custom_map, skip_cols)

                opp_ref = mapped.pop("_opp_ref", None) or row.get("OpportunityId", "").strip()
                lead_id = self._resolve_sf_ref(opp_ref)

                stage_name = mapped.get("stage_name", "").strip()
                if not stage_name:
                    skipped += 1
                    continue

                amount = mapped.get("amount", "")
                content = f"Stage changed to: {stage_name}"
                if amount:
                    content += f" (amount: ${amount})"

                note = CRMLeadNote(
                    id=str(uuid.uuid4()),
                    organization_id=self.org_id,
                    lead_id=lead_id,  # nullable — orphan notes allowed
                    user_id=self.user_id,
                    content=content,
                    note_type="status_change",
                    metadata_json={
                        "stage_name": stage_name,
                        "amount": amount or None,
                        "probability": mapped.get("probability"),
                        "close_date": mapped.get("close_date"),
                        "sf_opp_id": opp_ref or None,
                    },
                    created_at=self._parse_datetime(mapped.get("created_at")) or datetime.utcnow(),
                )
                self.db.add(note)
                created += 1
                batch_pending += 1

                if batch_pending >= BATCH_SIZE:
                    self.db.commit()
                    self.db.expunge_all()
                    self._ensure_rls()
                    self._report_progress("opportunity_history", batch_pending)
                    logger.info(f"Opp history import batch commit: {created} created so far")
                    batch_pending = 0

            except Exception as e:
                errors.append(f"Row {i}: {str(e)[:200]}")
                try:
                    self.db.rollback()
                    self._ensure_rls()
                except Exception:
                    pass

        if batch_pending:
            self.db.commit()
            self.db.expunge_all()
            self._report_progress("opportunity_history", batch_pending)

        return {"created": created, "updated": 0, "skipped": skipped, "errors": errors[:50]}

    # -------------------------------------------------------------------------
    # PITCH NOTE IMPORT (Pitch_Note__c → crm_lead_notes)
    # -------------------------------------------------------------------------

    def _import_pitch_notes(
        self,
        rows,
        field_map: Dict[str, str],
        custom_map: Dict[str, str],
        skip_cols: set,
        mode: str,
    ) -> dict:
        """Import Salesforce Pitch_Note__c records into crm_lead_notes.

        Each pitch note is stored as note_type='pitch_note'. Key fields are
        preserved in metadata_json so they can be queried/displayed without
        parsing free-text content. Unresolvable opportunity refs are allowed —
        notes are stored with lead_id=NULL rather than dropped.
        """
        BATCH_SIZE = 2000
        created, skipped = 0, 0
        batch_pending = 0
        errors = []

        self._load_sf_id_maps()

        for i, row in enumerate(rows, start=2):
            try:
                mapped = self._apply_mappings(row, field_map, custom_map, skip_cols)

                opp_ref = mapped.pop("_opp_ref", None) or row.get("Opportunity__c", "").strip()
                lead_id = self._resolve_sf_ref(opp_ref)

                # Build readable content from pitch fields
                lines = []
                facility = mapped.get("pitched_facility", "").strip()
                outcome = mapped.get("outcome", "").strip()
                objection = mapped.get("primary_objection", "").strip()
                secondary_obj = mapped.get("secondary_objection", "").strip()
                explanation = mapped.get("objection_explanation", "").strip()
                comments = mapped.get("comments", "").strip()

                if facility:
                    lines.append(f"Facility Pitched: {facility}")
                if outcome:
                    lines.append(f"Outcome: {outcome}")
                if objection:
                    lines.append(f"Primary Objection: {objection}")
                if secondary_obj:
                    lines.append(f"Secondary Objection: {secondary_obj}")
                if explanation:
                    lines.append(f"Explanation: {explanation}")
                if comments:
                    lines.append(f"Comments: {comments}")

                content = "\n".join(lines) if lines else "(pitch note)"

                note = CRMLeadNote(
                    id=str(uuid.uuid4()),
                    organization_id=self.org_id,
                    lead_id=lead_id,  # nullable — orphan notes allowed
                    user_id=self.user_id,
                    content=content,
                    note_type="pitch_note",
                    metadata_json={
                        "sf_pitch_note_id": row.get("Id", "") or None,
                        "pitched_facility": facility or None,
                        "outcome": outcome or None,
                        "primary_objection": objection or None,
                        "secondary_objection": secondary_obj or None,
                        "ec_involved": mapped.get("ec_involved") or None,
                        "ec_supportive": mapped.get("ec_supportive") or None,
                        "oon_explained": mapped.get("oon_explained") or None,
                        "attempted_pr_collection": mapped.get("attempted_pr_collection") or None,
                        "attempted_travel_collection": mapped.get("attempted_travel_collection") or None,
                        "discussed_los": mapped.get("discussed_los") or None,
                        "location_disclosed": mapped.get("location_disclosed") or None,
                        "sf_opp_id": opp_ref or None,
                    },
                    created_at=self._parse_datetime(mapped.get("created_at")) or datetime.utcnow(),
                )
                self.db.add(note)
                created += 1
                batch_pending += 1

                if batch_pending >= BATCH_SIZE:
                    self.db.commit()
                    self.db.expunge_all()
                    self._ensure_rls()
                    self._report_progress("pitch_note", batch_pending)
                    logger.info(f"Pitch note import batch commit: {created} created so far")
                    batch_pending = 0

            except Exception as e:
                errors.append(f"Row {i}: {str(e)[:200]}")
                try:
                    self.db.rollback()
                    self._ensure_rls()
                except Exception:
                    pass

        if batch_pending:
            self.db.commit()
            self.db.expunge_all()
            self._report_progress("pitch_note", batch_pending)

        return {"created": created, "updated": 0, "skipped": skipped, "errors": errors[:50]}

    # -------------------------------------------------------------------------
    # SECONDARY OBJECTS (substance, medication, treatment_stay, hospitalization)
    # -------------------------------------------------------------------------

    def _import_secondary_object(self, rows, object_type: str) -> dict:
        """Skip secondary objects not yet mapped to a target table.

        Close the generator without iterating — temp file is cleaned up by the
        generator's finally block on close/GC.  Draining all rows just to count
        them wastes significant time on large files.
        """
        if hasattr(rows, 'close'):
            try:
                rows.close()
            except Exception:
                pass
        logger.info(f"Secondary object '{object_type}': skipped (no target table yet)")
        return {
            "created": 0, "updated": 0, "skipped": 0,
            "errors": [f"{object_type}: import not yet supported — rows skipped"],
        }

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
