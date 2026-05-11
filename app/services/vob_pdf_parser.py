"""
VOB PDF Auto-Parser — Extract structured fields from billing company VOB PDFs.

Designed for Salesforce "Print This Page" VOB forms (e.g., Visionary VOB Depot).
Uses PyMuPDF (fitz) to extract text blocks with coordinates, then maps label-value
pairs based on the known Salesforce VOB layout.

Architecture:
  - Deterministic regex/positional extraction (not AI) — auditable and reproducible.
  - Returns a structured dict with sections matching the Salesforce VOB form.
  - Caller shows parsed fields for user confirmation before saving to DB.
"""

import re
from typing import Any, Optional

from loguru import logger


# ─── Salesforce VOB label definitions ──────────────────────────────────────
# Each tuple: (label_text_in_pdf, output_key, section)
# Order within a section matters for display but not for parsing.

FIELD_DEFS: list[tuple[str, str, str]] = [
    # VOB Approval
    ("VOB Priority", "vob_priority", "vob_approval"),
    ("VOB Complete", "vob_complete", "vob_approval"),
    ("VOB Status", "vob_status", "vob_approval"),
    ("VOB Approval", "vob_approval_status", "vob_approval"),
    ("Related Opportunity", "related_opportunity", "vob_approval"),

    # Demographics
    ("Patient Name", "patient_name", "demographics"),
    ("Patient DOB", "patient_dob", "demographics"),
    ("Subscriber Name", "subscriber_name", "demographics"),
    ("Subscriber DOB", "subscriber_dob", "demographics"),
    ("Subscriber SSN", "subscriber_ssn", "demographics"),
    ("Subscriber Relationship to Patient", "subscriber_relationship", "demographics"),
    ("Subscriber Address", "subscriber_address", "demographics"),
    ("Subscriber Employer", "subscriber_employer", "demographics"),

    # Policy Information
    ("Insurance Provider", "insurance_provider", "policy_information"),
    ("Member ID", "member_id", "policy_information"),
    ("Plan Type", "plan_type", "policy_information"),
    ("Group Number", "group_number", "policy_information"),
    ("Funding Type", "funding_type", "policy_information"),
    ("Insurance Phone Number", "insurance_phone", "policy_information"),
    ("Claims Address", "claims_address", "policy_information"),
    ("Payer ID", "payer_id", "policy_information"),
    ("Pharmacy Vendor", "pharmacy_vendor", "policy_information"),
    ("Pharm. Vendor Phone", "pharmacy_vendor_phone", "policy_information"),
    ("Effective Date", "effective_date", "policy_information"),
    ("Term Date", "term_date", "policy_information"),
    ("Date of last COB", "date_of_last_cob", "policy_information"),
    ("AOB/PTP", "aob_ptp", "policy_information"),
    ("Is this the Primary policy", "is_primary_policy", "policy_information"),
    ("COBRA", "cobra", "policy_information"),
    ("Plan Year/Calendar Year", "plan_year_calendar_year", "policy_information"),
    ("Plan through employer", "plan_through_employer", "policy_information"),
    ("Month-to-Month Plan", "month_to_month_plan", "policy_information"),
    ("Affordable Care Act plan", "aca_plan", "policy_information"),
    ("Policy Comments", "policy_comments", "policy_information"),

    # Patient Responsibility
    ("Remaining DED", "remaining_deductible", "patient_responsibility"),
    ("Total Remaining PR", "total_remaining_pr", "patient_responsibility"),
    ("Remaining OOP", "remaining_oop", "patient_responsibility"),

    # Financial Details
    ("Deductible Accumulation", "deductible_accumulation", "financial_details"),
    ("Deductible", "deductible", "financial_details"),
    ("OOP Max Accumulation", "oop_max_accumulation", "financial_details"),
    ("OOP Max", "oop_max", "financial_details"),
    ("Coinsurance", "coinsurance", "financial_details"),
    ("100% Coverage when met", "full_coverage_when_met", "financial_details"),
    ("DED applies to OOP", "ded_applies_to_oop", "financial_details"),
    ("Does Coins. Apply to OOP", "coins_apply_to_oop", "financial_details"),
    ("Individual/Family plan", "individual_family_plan", "financial_details"),
    ("Co-Pays/Admission Fees", "copays_admission_fees", "financial_details"),
    ("PR Comments", "pr_comments", "financial_details"),

    # Coverage/Codes
    ("Detox?", "coverage_detox", "coverage_codes"),
    ("H0010", "coverage_detox_code", "coverage_codes"),
    ("Residential?", "coverage_residential", "coverage_codes"),
    ("H0018", "coverage_residential_code", "coverage_codes"),
    ("PHP?", "coverage_php", "coverage_codes"),
    ("S0201", "coverage_php_code", "coverage_codes"),
    ("IOP?", "coverage_iop", "coverage_codes"),
    ("H0015", "coverage_iop_code", "coverage_codes"),
    ("OP?", "coverage_op", "coverage_codes"),
    ("H0005", "coverage_op_code", "coverage_codes"),
    ("OON Fee Schedule", "oon_fee_schedule", "coverage_codes"),
    ("Preexisting exclusions", "preexisting_exclusions", "coverage_codes"),
    ("3rd Party Pricing", "third_party_pricing", "coverage_codes"),
    ("Pre-Cert Penalty", "pre_cert_penalty", "coverage_codes"),
    ("Auth. Required", "auth_required", "coverage_codes"),
    ("Authorization Dept", "authorization_dept", "coverage_codes"),
    ("Day Limits", "day_limits", "coverage_codes"),
    ("Auth. Phone Number", "auth_phone_number", "coverage_codes"),
    ("UA Covered", "ua_covered", "coverage_codes"),
    ("Dollar Limits", "dollar_limits", "coverage_codes"),
    ("UA Limits/Restrictions", "ua_limits_restrictions", "coverage_codes"),
    ("80305", "ua_code_80305", "coverage_codes"),
    ("Coverage Comments", "coverage_comments", "coverage_codes"),

    # Accreditations
    ("State Restrictions", "state_restrictions", "accreditations"),
    ("Free-standing Facility Covered", "freestanding_facility_covered", "accreditations"),

    # Reference
    ("Insurance Rep", "insurance_rep", "reference"),
    ("Reference Number", "reference_number", "reference"),
    ("Verified by", "verified_by", "reference"),
    ("Date/Time", "verified_date_time", "reference"),

    # Notes
    ("Additional Notes/Comments", "additional_notes", "notes"),

    # Metadata
    ("VOB Name", "vob_name", "metadata"),
    ("Owner", "owner", "metadata"),
    ("Created By", "created_by", "metadata"),
    ("Last Modified By", "last_modified_by", "metadata"),
]

# Build a lookup: normalized label → (output_key, section)
# Sort by label length descending so longer labels match first (e.g., "Deductible Accumulation" before "Deductible")
_LABEL_LOOKUP: list[tuple[str, str, str]] = sorted(
    [(label.lower().rstrip("?").strip(), key, section) for label, key, section in FIELD_DEFS],
    key=lambda x: len(x[0]),
    reverse=True,
)

# Section headers in the PDF (used to detect section boundaries)
SECTION_HEADERS = [
    "VOB Approval", "Demographics", "Policy Information",
    "Patient Responsibility", "Financial Details", "Coverage/Codes",
    "Accreditations", "Pharmacy Benefits", "Reference", "Notes",
]

# The coverage/codes section has a paired layout: service label on left, code on right
# Map service lines to their HCPCS code column values
COVERAGE_SERVICE_PAIRS = {
    "detox": "H0010",
    "residential": "H0018",
    "php": "S0201",
    "iop": "H0015",
    "op": "H0005",
}

# Accreditation service types that appear as label-value pairs in the section
ACCREDITATION_SERVICES = ["Detox", "Residential", "PHP", "IOP/OP"]


def parse_vob_pdf(file_bytes: bytes) -> dict[str, Any]:
    """
    Extract structured VOB fields from a billing company PDF.

    Args:
        file_bytes: Raw PDF file bytes.

    Returns:
        Dict with keys:
          - sections: dict of section_name → {field_key: value, ...}
          - field_map: flat dict of field_key → value (for easy column mapping)
          - raw_text: full extracted text (for debugging/audit)
          - coverage_services: dict of service_type → {covered: str, code: str}
          - accreditations: dict of service_type → str
          - parse_quality: "full" | "partial" | "low" — confidence indicator
    """
    import fitz  # PyMuPDF

    try:
        doc = fitz.open(stream=file_bytes, filetype="pdf")
    except Exception as e:
        logger.error(f"VOB PDF parse: failed to open PDF: {e}")
        return {"error": f"Failed to open PDF: {e}", "parse_quality": "error"}

    # ── Step 1: Extract all text blocks with positions ──────────────────
    all_blocks: list[dict] = []
    full_text_parts: list[str] = []

    for page_num in range(len(doc)):
        page = doc[page_num]
        # Get text blocks: (x0, y0, x1, y1, text, block_no, block_type)
        blocks = page.get_text("blocks")
        for b in blocks:
            text = b[4].strip()
            if text:
                all_blocks.append({
                    "x0": b[0], "y0": b[1], "x1": b[2], "y1": b[3],
                    "text": text, "page": page_num,
                })
                full_text_parts.append(text)

    doc.close()
    raw_text = "\n".join(full_text_parts)

    if not raw_text.strip():
        return {"error": "PDF contains no extractable text", "parse_quality": "error"}

    # ── Step 2: Clean Salesforce artifacts ──────────────────────────────
    # Remove page headers/footers that Salesforce injects into print-to-PDF:
    #   - Timestamps: "5/11/26, 11:41 AM"
    #   - Title bars: "; ~ Salesforce - Enterprise Edition"
    #   - URLs: "https://...salesforce.com/..."
    #   - Page numbers: "1/2", "2/2"
    #   - Copyright: "Copyright © 2000-..."
    cleaned_lines: list[str] = []
    for line in raw_text.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        # Skip Salesforce page headers/footers
        if re.match(r'^\d{1,2}/\d{1,2}/\d{2,4},\s+\d{1,2}:\d{2}\s*(AM|PM)', stripped):
            continue
        if 'Salesforce - Enterprise Edition' in stripped:
            continue
        if re.match(r'^https?://.*salesforce\.com', stripped):
            continue
        if re.match(r'^\d+/\d+$', stripped):
            continue
        if stripped.startswith('Copyright ©'):
            continue
        # Skip Salesforce action links
        if stripped in ('Close Window', 'Print This Page', 'Expand All | Collapse All'):
            continue
        cleaned_lines.append(stripped)

    cleaned_text = "\n".join(cleaned_lines)

    # ── Step 3: Parse label-value pairs ─────────────────────────────────
    field_map: dict[str, str] = {}
    sections: dict[str, dict[str, str]] = {}

    # Build a single searchable string with normalized whitespace
    search_text = re.sub(r'\s+', ' ', cleaned_text)

    # Track which character positions have been claimed by a label match
    claimed_ranges: list[tuple[int, int]] = []

    for norm_label, key, section in _LABEL_LOOKUP:
        # Build a regex that matches the label (case-insensitive) possibly followed
        # by "?" and then captures the value up to the next known label or section header.
        # Escape special regex chars in the label
        escaped = re.escape(norm_label)
        # Allow optional trailing "?" and optional ":" after label
        pattern = escaped + r'\??\s*:?\s*'

        matches = list(re.finditer(pattern, search_text, re.IGNORECASE))
        for match in matches:
            start = match.start()
            end = match.end()

            # Skip if this range overlaps with an already-claimed label
            if any(s <= start < e for s, e in claimed_ranges):
                continue

            # Extract value: everything from end of label match to the next known label
            # or to a reasonable cutoff (200 chars)
            value_region = search_text[end:end + 300]

            # Find where the next label starts in the value region
            next_label_pos = len(value_region)
            for other_label, _, _ in _LABEL_LOOKUP:
                other_escaped = re.escape(other_label)
                other_match = re.search(other_escaped + r'\??\s*:?\s*', value_region, re.IGNORECASE)
                if other_match and other_match.start() < next_label_pos:
                    next_label_pos = other_match.start()

            # Also stop at section headers
            for header in SECTION_HEADERS:
                header_match = re.search(re.escape(header), value_region, re.IGNORECASE)
                if header_match and header_match.start() < next_label_pos:
                    next_label_pos = header_match.start()

            value = value_region[:next_label_pos].strip()

            # Clean up: remove common artifacts
            value = re.sub(r'^[:\-–—]\s*', '', value)  # Leading colons/dashes
            value = value.strip()

            # Strip trailing Salesforce page breaks / URLs that leaked in
            value = re.sub(r'https?://\S+', '', value).strip()
            value = re.sub(r'\d{1,2}/\d{1,2}/\d{2,4},\s+\d{1,2}:\d{2}\s*(AM|PM).*', '', value).strip()

            # Skip empty, clearly non-value, or single-punctuation extractions
            if not value or value.lower() in ('n/a', '-', '—', '.', ';', ','):
                value = ""
            # Skip if the "value" is just a single punctuation or whitespace char
            if len(value) <= 1 and not value.isalnum():
                value = ""
            # Skip if value is just another label name that leaked in
            if value.lower() in ('comments', 'notes', 'phone', 'address', 'name', 'date'):
                value = ""

            if key not in field_map or (value and not field_map[key]):
                field_map[key] = value
                if section not in sections:
                    sections[section] = {}
                sections[section][key] = value

            claimed_ranges.append((start, end))
            break  # Take first match only per label

    # ── Step 4: Coverage Services (paired label + HCPCS code) ───────────
    coverage_services: dict[str, dict[str, str]] = {}
    for service, code in COVERAGE_SERVICE_PAIRS.items():
        label_key = f"coverage_{service}"
        code_key = f"coverage_{service}_code"
        covered_val = field_map.get(label_key, "")
        code_val = field_map.get(code_key, code)  # Default to the known HCPCS code
        coverage_services[service] = {
            "covered": covered_val,
            "hcpcs_code": code_val if code_val else code,
        }

    # ── Step 5: Accreditations ──────────────────────────────────────────
    accreditations: dict[str, str] = {}
    for svc in ACCREDITATION_SERVICES:
        svc_lower = svc.lower().replace("/", "_")
        # Look for accreditation values near the section
        accred_pattern = re.compile(
            re.escape(svc) + r'\??\s*:?\s*([^\n]{0,100})',
            re.IGNORECASE,
        )
        # Search in the accreditations section area of text
        accred_section_match = re.search(r'Accreditations(.*?)(?:Pharmacy Benefits|Reference|Notes|$)', search_text, re.IGNORECASE | re.DOTALL)
        if accred_section_match:
            accred_text = accred_section_match.group(1)
            m = accred_pattern.search(accred_text)
            if m:
                accreditations[svc_lower] = m.group(1).strip()

    # ── Step 6: Quality assessment ──────────────────────────────────────
    total_fields = len(FIELD_DEFS)
    found_fields = sum(1 for v in field_map.values() if v)
    labels_detected = len(field_map)  # Includes empty-value labels

    # Quality is based on structure detection (labels found), not fill rate.
    # A blank form with all labels detected is "full" structure quality.
    if labels_detected >= total_fields * 0.5:
        quality = "full"
    elif labels_detected >= total_fields * 0.2:
        quality = "partial"
    else:
        quality = "low"

    logger.info(
        f"VOB PDF parse: {labels_detected} labels detected, "
        f"{found_fields} with values, out of {total_fields} defined (quality={quality})"
    )

    return {
        "sections": sections,
        "field_map": field_map,
        "raw_text": raw_text[:5000],  # Cap raw text to avoid bloating response
        "coverage_services": coverage_services,
        "accreditations": accreditations,
        "parse_quality": quality,
        "fields_extracted": found_fields,
        "fields_total": total_fields,
    }


# ─── Field mapping: parsed PDF keys → CRMVOBRecord / CRMEnhancement columns ──

# Maps parsed field keys to (target_model, column_name)
# "vob" = CRMVOBRecord, "lead" = CRMEnhancement
VOB_COLUMN_MAP: dict[str, tuple[str, str]] = {
    # → CRMVOBRecord columns
    "insurance_provider": ("vob", "insurance_provider"),
    "member_id": ("vob", "member_id"),
    "plan_type": ("vob", "plan_type"),
    "vob_priority": ("vob", "priority"),
    "deductible": ("vob", "deductible"),
    "deductible_accumulation": ("vob", "deductible_met"),
    "oop_max": ("vob", "out_of_pocket_max"),
    "oop_max_accumulation": ("vob", "oop_met"),
    "coinsurance": ("vob", "coinsurance_percent"),
    "copays_admission_fees": ("vob", "copay"),
    "additional_notes": ("vob", "notes"),

    # → CRMEnhancement (lead) columns
    "patient_name": ("lead", "patient_name"),
    "patient_dob": ("lead", "patient_dob"),
    "subscriber_name": ("lead", "primary_subscriber"),
    "subscriber_dob": ("lead", "subscriber_dob"),
    "subscriber_employer": ("lead", "subscriber_employer"),
    "group_number": ("lead", "group_id"),
}

# Fields that should be parsed as currency (strip $, commas → float)
CURRENCY_FIELDS = {
    "deductible", "deductible_accumulation", "oop_max", "oop_max_accumulation",
    "copays_admission_fees", "remaining_deductible", "remaining_oop",
    "total_remaining_pr",
}

# Fields that should be parsed as percentage (strip % → int)
PERCENT_FIELDS = {"coinsurance"}


def clean_currency(value: str) -> Optional[float]:
    """Parse a currency string like '$1,234.56' → 1234.56."""
    if not value:
        return None
    cleaned = re.sub(r'[^\d.\-]', '', value)
    try:
        return float(cleaned)
    except (ValueError, TypeError):
        return None


def clean_percent(value: str) -> Optional[int]:
    """Parse a percentage string like '80%' → 80."""
    if not value:
        return None
    cleaned = re.sub(r'[^\d]', '', value)
    try:
        return int(cleaned)
    except (ValueError, TypeError):
        return None


def map_parsed_to_columns(parsed: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """
    Map parsed PDF fields to DB column values, ready to apply.

    Returns:
        {
            "vob_updates": {column_name: value, ...},   # For CRMVOBRecord
            "lead_updates": {column_name: value, ...},   # For CRMEnhancement
        }
    """
    field_map = parsed.get("field_map", {})
    vob_updates: dict[str, Any] = {}
    lead_updates: dict[str, Any] = {}

    for parsed_key, (target, column) in VOB_COLUMN_MAP.items():
        value = field_map.get(parsed_key, "")
        if not value:
            continue

        # Type coerce
        if parsed_key in CURRENCY_FIELDS:
            coerced = clean_currency(value)
            if coerced is not None:
                value = coerced
            else:
                continue
        elif parsed_key in PERCENT_FIELDS:
            coerced = clean_percent(value)
            if coerced is not None:
                value = coerced
            else:
                continue

        if target == "vob":
            vob_updates[column] = value
        else:
            lead_updates[column] = value

    return {"vob_updates": vob_updates, "lead_updates": lead_updates}
