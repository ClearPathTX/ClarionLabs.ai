"""
B.E.N. Bulk Import API

Imports leads from spreadsheets/JSON into B.E.N. as patients + policies
and optionally runs live Stedi eligibility checks on each record.

Endpoints:
  POST /ben/import/preview  — normalize + validate records, no DB writes
  POST /ben/import/execute  — create patients/policies + run Stedi checks
"""
import asyncio
import uuid
from datetime import datetime, date
from typing import List, Optional, Any, Dict
from html.parser import HTMLParser

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.tenant import TenantContext, get_tenant_context
from app.core.pii_encryption import compute_pii_hash
from app.models.sqlalchemy_models import BenPatient, BenInsurancePolicy, BenEligibilityCheck
from app.services.insurance_normalizer import normalize_insurance
from app.services.smart_payer_service import get_smart_payer_service
from app.services.stedi_service import stedi_service

router = APIRouter(tags=["B.E.N. - Imports"])

# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class ImportLeadRecord(BaseModel):
    """A single lead record from a spreadsheet or CRM export."""
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    date_of_birth: Optional[str] = None          # Various formats accepted
    insurance: Optional[str] = None              # Free-text payer name
    plan_type: Optional[str] = None              # PPO / HMO / EPO / POS
    group_id: Optional[str] = None               # Group number (or candidate member ID)
    lead_source: Optional[str] = None
    stage_status: Optional[str] = None
    street: Optional[str] = None
    gender: Optional[str] = None                 # M / F / U
    state: Optional[str] = None                  # 2-letter patient state


class PreviewRecord(BaseModel):
    row_index: int
    first_name: Optional[str]
    last_name: Optional[str]
    date_of_birth: Optional[str]
    raw_insurance: Optional[str]
    canonical_payer: Optional[str]
    stedi_payer_id: Optional[str]
    payer_confidence: int
    plan_type: Optional[str]
    group_id: Optional[str]
    can_run_eligibility: bool
    issues: List[str]


class ImportPreviewRequest(BaseModel):
    records: List[ImportLeadRecord]


class ImportPreviewResponse(BaseModel):
    total: int
    verifiable: int                # Records we can attempt a Stedi check on
    not_verifiable: int            # Missing data / Medicaid / self-pay
    payer_unresolved: int          # Payer name couldn't be matched
    records: List[PreviewRecord]


class ImportExecuteRequest(BaseModel):
    records: List[ImportLeadRecord]
    run_eligibility: bool = Field(True, description="Attempt Stedi checks for records with enough data")
    deduplicate: bool = Field(True, description="Skip if patient already exists (same name + DOB)")
    use_group_as_member_id: bool = Field(
        True,
        description="Use group_id as candidate member_id for eligibility check when no dedicated member_id is present",
    )
    max_concurrent_checks: int = Field(5, ge=1, le=10, description="Parallel Stedi calls")


class ImportRecordResult(BaseModel):
    row_index: int
    last_name: Optional[str]
    status: str                    # created | duplicate | error | skipped
    patient_id: Optional[str] = None
    policy_id: Optional[str] = None
    check_id: Optional[str] = None
    check_status: Optional[str] = None      # success | error | skipped
    coverage_status: Optional[str] = None
    payer_resolved: Optional[str] = None
    error: Optional[str] = None


class ImportExecuteResponse(BaseModel):
    total: int
    created: int
    duplicates: int
    errors: int
    checks_attempted: int
    checks_succeeded: int
    checks_failed: int
    results: List[ImportRecordResult]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_date(raw: Optional[str]) -> Optional[date]:
    """Parse date strings in various formats."""
    if not raw:
        return None
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m-%d-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except ValueError:
            continue
    return None


def _normalize_plan_type(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    upper = raw.strip().upper()
    for known in ("PPO", "HMO", "EPO", "POS", "HDHP", "POS"):
        if known in upper:
            return known
    return raw.strip()


def _preview_record(row_index: int, rec: ImportLeadRecord) -> PreviewRecord:
    """Build a preview record with payer normalization (no DB access)."""
    issues: List[str] = []

    if not rec.last_name:
        issues.append("Missing last name")
    if not rec.date_of_birth or not _parse_date(rec.date_of_birth):
        issues.append("Missing or invalid date of birth")

    payer = normalize_insurance(rec.insurance or "", state_hint=rec.state)

    can_run = (
        bool(rec.last_name)
        and bool(_parse_date(rec.date_of_birth))
        and bool(rec.group_id)
        and payer.is_commercial
        and payer.canonical_name is not None
    )

    if not rec.group_id:
        issues.append("No group/member ID — eligibility check requires a member ID")
    if not payer.is_commercial:
        issues.append(f"'{rec.insurance}' is not verifiable via Stedi (Medicaid/self-pay/unknown)")
    elif payer.canonical_name is None:
        issues.append(f"Could not resolve payer for '{rec.insurance}'")
    elif payer.confidence < 60:
        issues.append(f"Low confidence payer match ({payer.confidence}%) — verify before submitting")

    return PreviewRecord(
        row_index=row_index,
        first_name=rec.first_name,
        last_name=rec.last_name,
        date_of_birth=rec.date_of_birth,
        raw_insurance=rec.insurance,
        canonical_payer=payer.canonical_name,
        stedi_payer_id=payer.stedi_payer_id,
        payer_confidence=payer.confidence,
        plan_type=_normalize_plan_type(rec.plan_type),
        group_id=rec.group_id,
        can_run_eligibility=can_run,
        issues=issues,
    )


async def _resolve_stedi_payer_id(payer_name: str, state: Optional[str]) -> Optional[str]:
    """Resolve a canonical payer name to a Stedi trading partner ID via search."""
    norm = normalize_insurance(payer_name, state_hint=state)
    if norm.stedi_payer_id:
        return norm.stedi_payer_id

    if not norm.search_query:
        return None

    try:
        service = get_smart_payer_service()
        payers = await service.search_payers_async(norm.search_query, state=state, limit=5)
        if payers:
            best = payers[0]
            logger.info(f"Resolved payer '{payer_name}' → {best.id} ({best.name})")
            return best.id
    except Exception as e:
        logger.warning(f"Payer ID resolution failed for '{payer_name}': {e}")

    return None


async def _run_eligibility_check(
    db: Session,
    patient: BenPatient,
    policy: BenInsurancePolicy,
    org_id: str,
    provider_npi: Optional[str],
    provider_name: Optional[str],
    provider_taxonomy: Optional[str],
    requested_by: Optional[str] = None,
) -> Dict[str, Any]:
    """Perform a Stedi eligibility check and persist the result."""
    check_id = str(uuid.uuid4())
    db_check = BenEligibilityCheck(
        id=check_id,
        patient_id=patient.id,
        policy_id=policy.id,
        status="pending",
        provider_npi_used=provider_npi,
        provider_name_used=provider_name,
        provider_taxonomy_used=provider_taxonomy,
        organization_id=org_id,
        requested_by=requested_by,
    )
    db.add(db_check)
    db.commit()

    try:
        request_payload, response_payload = await stedi_service.check_eligibility(
            payer_id=policy.payer_id or policy.payer_name.upper().replace(" ", "_"),
            member_id=policy.member_id or policy.group_number or "",
            first_name=patient.first_name or "UNKNOWN",
            last_name=patient.last_name,
            date_of_birth=patient.date_of_birth,
            gender=patient.gender,
            provider_name=provider_name,
            provider_npi=provider_npi,
            provider_taxonomy=provider_taxonomy,
        )

        # Thread policy_context so the matcher can resolve the entered policy's
        # honest status when Stedi returns multiple planStatus[] entries.
        # ClickUp 86e12jq67. member_id lets the parser resolve BCBS home plans
        # from the alpha prefix instead of trusting the BlueCard routing partner.
        parsed = stedi_service.parse_response(
            response_payload,
            policy_context={
                "group_number": policy.group_number,
                "plan_name": policy.plan_name,
                "payer_name": policy.payer_name,
            },
            member_id=policy.member_id,
        )

        db_check.request_payload = request_payload
        db_check.response_payload = response_payload
        db_check.status = "success" if parsed.get("status") == "success" else "error"
        db_check.response_received_at = datetime.utcnow()
        db_check.is_active = parsed.get("is_active")
        db_check.coverage_status = parsed.get("coverage_status")
        db_check.matched_plan_status = parsed.get("matched_plan_status")
        db_check.matched_plan_details = parsed.get("matched_plan_details")
        db_check.other_active_plans = parsed.get("other_active_plans")
        db_check.plan_name = parsed.get("plan_name")
        db_check.plan_type = parsed.get("plan_type")
        db_check.payer_name_from_response = parsed.get("payer_name_from_response")
        db_check.stedi_eligibility_search_id = parsed.get("stedi_eligibility_search_id")
        db_check.ind_deductible_total = parsed.get("ind_deductible_total")
        db_check.ind_deductible_remaining = parsed.get("ind_deductible_remaining")
        db_check.ind_oop_max = parsed.get("ind_oop_max")
        db_check.ind_oop_remaining = parsed.get("ind_oop_remaining")
        db_check.coinsurance_percent = parsed.get("coinsurance_percent")
        db_check.mh_inpatient_days_allowed = parsed.get("mh_inpatient_days_allowed")
        db_check.sa_inpatient_days_allowed = parsed.get("sa_inpatient_days_allowed")
        db.commit()

        return {
            "check_id": check_id,
            "check_status": db_check.status,
            "coverage_status": db_check.coverage_status,
        }

    except Exception as e:
        logger.error(f"Eligibility check failed for patient {patient.id}: {e}")
        db_check.status = "error"
        db_check.error_message = str(e)[:500]
        db.commit()
        return {
            "check_id": check_id,
            "check_status": "error",
            "coverage_status": None,
            "error": str(e),
        }


# ---------------------------------------------------------------------------
# HTML-XLS parser (for LOOKxls.xls style files)
# ---------------------------------------------------------------------------

class _HTMLTableParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows: List[List[str]] = []
        self.headers: List[str] = []
        self._current_row: List[str] = []
        self._current_cell: str = ""
        self._in_cell: bool = False
        self._header_done: bool = False

    def handle_starttag(self, tag, _attrs):
        if tag in ("td", "th"):
            self._in_cell = True
            self._current_cell = ""

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self._current_row.append(self._current_cell.strip())
            self._in_cell = False
        elif tag == "tr":
            if self._current_row:
                if not self._header_done:
                    self.headers = [h.strip() for h in self._current_row]
                    self._header_done = True
                else:
                    self.rows.append(self._current_row[:])
                self._current_row = []

    def handle_data(self, data):
        if self._in_cell:
            self._current_cell += data

    def handle_entityref(self, name):
        if self._in_cell and name == "amp":
            self._current_cell += "&"


def _parse_html_xls(content: str) -> List[ImportLeadRecord]:
    """Parse an HTML-disguised XLS file into a list of ImportLeadRecord."""
    parser = _HTMLTableParser()
    parser.feed(content)

    if not parser.headers:
        raise ValueError("No table headers found in file")

    # Map header names to field keys (case-insensitive, flexible)
    _HEADER_MAP = {
        "first name": "first_name",
        "last name": "last_name",
        "firstname": "first_name",
        "lastname": "last_name",
        "dob": "date_of_birth",
        "date of birth": "date_of_birth",
        "insurance": "insurance",
        "plan type": "plan_type",
        "plantype": "plan_type",
        "group id": "group_id",
        "group number": "group_id",
        "member id": "group_id",
        "lead source": "lead_source",
        "leadsource": "lead_source",
        "stage status": "stage_status",
        "status": "stage_status",
        "street": "street",
        "address": "street",
        "gender": "gender",
        "state": "state",
    }

    col_map: Dict[int, str] = {}
    for i, h in enumerate(parser.headers):
        key = _HEADER_MAP.get(h.lower().strip())
        if key:
            col_map[i] = key

    records: List[ImportLeadRecord] = []
    for row in parser.rows:
        data: Dict[str, Optional[str]] = {}
        for i, field_key in col_map.items():
            val = row[i].strip() if i < len(row) else ""
            data[field_key] = val if val else None
        records.append(ImportLeadRecord(**data))

    return records


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/import/preview", response_model=ImportPreviewResponse)
async def preview_import(
    request: ImportPreviewRequest,
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Preview a bulk import without writing to the database.

    Normalizes payer names, validates records, and flags issues.
    Use this before /import/execute to review what will happen.
    """
    previews = [_preview_record(i, rec) for i, rec in enumerate(request.records)]

    return ImportPreviewResponse(
        total=len(previews),
        verifiable=sum(1 for p in previews if p.can_run_eligibility),
        not_verifiable=sum(1 for p in previews if not p.can_run_eligibility),
        payer_unresolved=sum(1 for p in previews if p.canonical_payer is None),
        records=previews,
    )


@router.post("/import/upload-xls", response_model=ImportPreviewResponse)
async def preview_xls_upload(
    file: UploadFile = File(..., description="HTML-XLS or CSV file"),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Upload an XLS/HTML-XLS file for preview parsing.

    Accepts HTML-disguised XLS files (as exported from Excel/CRMs).
    Returns a preview — call /import/execute with the parsed records to commit.
    """
    content = await file.read()
    try:
        text = content.decode("ISO-8859-1")
    except Exception:
        text = content.decode("utf-8", errors="replace")

    try:
        records = _parse_html_xls(text)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"Failed to parse file: {e}")

    previews = [_preview_record(i, rec) for i, rec in enumerate(records)]

    return ImportPreviewResponse(
        total=len(previews),
        verifiable=sum(1 for p in previews if p.can_run_eligibility),
        not_verifiable=sum(1 for p in previews if not p.can_run_eligibility),
        payer_unresolved=sum(1 for p in previews if p.canonical_payer is None),
        records=previews,
    )


@router.post("/import/execute", response_model=ImportExecuteResponse)
async def execute_import(
    request: ImportExecuteRequest,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Import leads into B.E.N. as patients + policies and run Stedi eligibility checks.

    For each record:
    1. Normalizes the payer name → Stedi trading partner ID
    2. Deduplicates by last_name_hash + DOB (optional)
    3. Creates BenPatient + BenInsurancePolicy
    4. Runs a live Stedi 270/271 eligibility check (optional)

    The group_id field is stored as group_number AND attempted as member_id
    for eligibility checks when use_group_as_member_id=True.
    """
    results: List[ImportRecordResult] = []
    semaphore = asyncio.Semaphore(request.max_concurrent_checks)

    # Collect eligibility tasks to run after all patients are created
    eligibility_tasks: List[tuple] = []  # (row_index, patient, policy)

    # Provider info from the requesting user's facility settings
    provider_npi = ctx.user.facility_npi if ctx.user else None
    provider_name = ctx.user.facility_name if ctx.user else None
    provider_taxonomy = ctx.user.facility_taxonomy if ctx.user else None

    # --- Phase 1: Create patients and policies ---
    for i, rec in enumerate(request.records):
        result = ImportRecordResult(row_index=i, last_name=rec.last_name, status="error")

        try:
            # Validate minimum required fields
            dob = _parse_date(rec.date_of_birth)
            if not rec.last_name:
                result.error = "Missing last name"
                results.append(result)
                continue

            # Normalize payer
            payer = normalize_insurance(rec.insurance or "", state_hint=rec.state)

            # Resolve Stedi payer ID if not hardcoded
            stedi_id = payer.stedi_payer_id
            if not stedi_id and payer.search_query and payer.is_commercial:
                stedi_id = await _resolve_stedi_payer_id(payer.canonical_name or rec.insurance or "", rec.state)

            # Deduplication check
            if request.deduplicate and dob and rec.last_name:
                last_hash = compute_pii_hash(rec.last_name, "name")
                dob_hash = compute_pii_hash(str(dob), "default")
                existing = db.query(BenPatient).filter(
                    BenPatient.organization_id == ctx.org_id,
                    BenPatient.last_name_hash == last_hash,
                    BenPatient.dob_hash == dob_hash,
                ).first()
                if existing:
                    result.status = "duplicate"
                    result.patient_id = existing.id
                    # Still try to link a policy if we have one
                    existing_policy = db.query(BenInsurancePolicy).filter(
                        BenInsurancePolicy.patient_id == existing.id,
                        BenInsurancePolicy.organization_id == ctx.org_id,
                    ).first()
                    if existing_policy:
                        result.policy_id = existing_policy.id
                    results.append(result)
                    continue

            # Create patient
            patient_id = str(uuid.uuid4())
            db_patient = BenPatient(
                id=patient_id,
                organization_id=ctx.org_id,
                first_name=rec.first_name,
                last_name=rec.last_name,
                date_of_birth=dob,
                gender=(rec.gender or "U").upper()[:1] if rec.gender else None,
                address_line1=rec.street,
                state=rec.state,
                first_name_hash=compute_pii_hash(rec.first_name, "name") if rec.first_name else None,
                last_name_hash=compute_pii_hash(rec.last_name, "name") if rec.last_name else None,
                dob_hash=compute_pii_hash(str(dob), "default") if dob else None,
            )
            db.add(db_patient)
            db.flush()

            # Create insurance policy
            policy_id = str(uuid.uuid4())
            member_id_for_check = rec.group_id if request.use_group_as_member_id else None
            db_policy = BenInsurancePolicy(
                id=policy_id,
                organization_id=ctx.org_id,
                patient_id=patient_id,
                payer_id=stedi_id,
                payer_name=payer.canonical_name or rec.insurance or "Unknown",
                member_id=member_id_for_check,
                group_number=rec.group_id,
                plan_type=_normalize_plan_type(rec.plan_type),
                is_primary=True,
                member_id_hash=compute_pii_hash(member_id_for_check, "default") if member_id_for_check else None,
            )
            db.add(db_policy)
            db.commit()

            result.status = "created"
            result.patient_id = patient_id
            result.policy_id = policy_id
            result.payer_resolved = payer.canonical_name

            # Queue eligibility check if eligible
            if (
                request.run_eligibility
                and dob
                and rec.last_name
                and stedi_id
                and member_id_for_check
                and payer.is_commercial
            ):
                eligibility_tasks.append((i, db_patient, db_policy))

        except Exception as e:
            logger.error(f"Import row {i} failed: {e}")
            db.rollback()
            result.status = "error"
            result.error = str(e)[:300]

        results.append(result)

    # --- Phase 2: Run eligibility checks concurrently ---
    async def _run_with_semaphore(row_idx: int, patient: BenPatient, policy: BenInsurancePolicy):
        async with semaphore:
            return row_idx, await _run_eligibility_check(
                db, patient, policy, ctx.org_id, provider_npi, provider_name, provider_taxonomy,
                requested_by=str(ctx.user.id) if ctx.user else None,
            )

    if eligibility_tasks:
        logger.info(f"Running {len(eligibility_tasks)} Stedi eligibility checks...")
        check_coros = [_run_with_semaphore(ri, pt, po) for ri, pt, po in eligibility_tasks]
        check_results = await asyncio.gather(*check_coros, return_exceptions=True)

        # Merge check results back into the result list
        result_by_row = {r.row_index: r for r in results}
        for item in check_results:
            if isinstance(item, Exception):
                logger.error(f"Eligibility gather error: {item}")
                continue
            row_idx, check_data = item
            if row_idx in result_by_row:
                r = result_by_row[row_idx]
                r.check_id = check_data.get("check_id")
                r.check_status = check_data.get("check_status")
                r.coverage_status = check_data.get("coverage_status")
                if check_data.get("error"):
                    r.error = check_data["error"]

    # --- Summary ---
    checks_attempted = len(eligibility_tasks)
    checks_succeeded = sum(1 for r in results if r.check_status == "success")
    checks_failed = sum(1 for r in results if r.check_status == "error")

    logger.info(
        f"Import complete: {len(results)} records — "
        f"created={sum(1 for r in results if r.status == 'created')}, "
        f"duplicates={sum(1 for r in results if r.status == 'duplicate')}, "
        f"errors={sum(1 for r in results if r.status == 'error')}, "
        f"checks={checks_attempted} attempted / {checks_succeeded} OK"
    )

    return ImportExecuteResponse(
        total=len(results),
        created=sum(1 for r in results if r.status == "created"),
        duplicates=sum(1 for r in results if r.status == "duplicate"),
        errors=sum(1 for r in results if r.status == "error"),
        checks_attempted=checks_attempted,
        checks_succeeded=checks_succeeded,
        checks_failed=checks_failed,
        results=results,
    )
