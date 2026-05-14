"""Regression tests for the VOB PDF parser.

Locks in the behavior that was broken before the migration-193 work:

1. ``clean_currency`` returns the FIRST currency amount in multi-amount
   strings (was concatenating digits and producing nonsense numbers, e.g.
   "$250 ER, $50 specialist, $20 PCP" → 2505020.0).
2. Accumulator strings like "$1,750.00 of $3,000.00" now parse to 1750.0
   (was returning None because two dots broke ``float()`` — silently
   dropped deductible_met / oop_met).
3. ``parse_vob_pdf`` extracts ≥48 of the 80 populated fields from the
   reference Salesforce-export PDF (was extracting many but bleeding
   adjacent values into them, e.g. coverage_detox='Admit').
4. Coverage-table rows produce correct yes/no flag + details pairs.
5. ``map_parsed_to_columns`` routes parsed keys to the columns added in
   migration 193 (effective_date, term_date, coverage_*_details, etc.).

The fixture PDF is the real Visionary-template print-from-Salesforce file
used during the 2026-05 audit. If the fixture changes, expected values
below need to track it.
"""

from __future__ import annotations

import os

import pytest

from app.services.vob_pdf_parser import (
    clean_currency,
    clean_date,
    map_parsed_to_columns,
    parse_vob_pdf,
)


FIXTURE_PATH = os.path.join(
    os.path.dirname(__file__), "fixtures", "test_vob_sample.pdf"
)


# ─── Currency parsing ─────────────────────────────────────────────────────


def test_clean_currency_single_amount():
    assert clean_currency("$1,234.56") == 1234.56
    assert clean_currency("$0.00") == 0.0


def test_clean_currency_accumulator_takes_first_amount():
    # "$X of $Y" — Salesforce deductible/OOP accumulator format. Pre-fix
    # this returned None (two dots broke float), silently dropping the
    # value. Should now return the first amount ($X = met).
    assert clean_currency("$1,750.00 of $3,000.00") == 1750.0
    assert clean_currency("$3,450.00 of $6,000.00") == 3450.0


def test_clean_currency_multi_value_string_takes_first_amount():
    # Pre-fix this returned 2505020.0 (concat-then-float corruption).
    assert clean_currency("$250 ER, $50 specialist, $20 PCP") == 250.0


def test_clean_currency_empty_inputs_return_none():
    assert clean_currency("") is None
    assert clean_currency(None) is None  # type: ignore[arg-type]
    assert clean_currency("N/A") is None


# ─── Date parsing ─────────────────────────────────────────────────────────


def test_clean_date_handles_common_formats():
    import datetime

    assert clean_date("01/01/2026") == datetime.date(2026, 1, 1)
    assert clean_date("12/31/2026") == datetime.date(2026, 12, 31)
    assert clean_date("2026-01-01") == datetime.date(2026, 1, 1)
    assert clean_date("") is None
    assert clean_date("not a date") is None


# ─── Full-PDF parser ──────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def parsed_pdf() -> dict:
    """Parse the reference fixture once and reuse across tests."""
    if not os.path.exists(FIXTURE_PATH):
        pytest.skip(f"fixture missing: {FIXTURE_PATH}")
    with open(FIXTURE_PATH, "rb") as f:
        return parse_vob_pdf(f.read())


def test_parser_reaches_full_quality_on_reference_pdf(parsed_pdf):
    """Quality 'full' means we detected ≥50% of defined labels."""
    assert parsed_pdf["parse_quality"] == "full"
    # The reference PDF has 82 defined labels; we expect at least 75
    # detected. Strict floor — regressions here usually indicate the
    # cleanup rules accidentally dropped a section.
    assert parsed_pdf["fields_extracted"] >= 75


def test_parser_fixes_coverage_table_bleed(parsed_pdf):
    """Coverage code rows must not bleed neighbor values into each other.

    Before the line-based parser rewrite, the coverage table extracted:
      coverage_detox = 'Admit'   ← wrong, value bled from neighbor
      coverage_op    = 'Max'     ← wrong, value bled from 'OOP Max'
    After the rewrite these should be 'Yes' (the actual covered flag).
    """
    fm = parsed_pdf["field_map"]
    assert fm.get("coverage_detox") == "Yes"
    assert fm.get("coverage_residential") == "Yes"
    assert fm.get("coverage_php") == "Yes"
    assert fm.get("coverage_iop") == "Yes"
    assert fm.get("coverage_op") == "Yes"
    # And the details column should hold the human-readable benefit text.
    assert "prior auth" in (fm.get("coverage_detox_code") or "").lower()


def test_parser_captures_full_multi_token_values(parsed_pdf):
    """Multi-token values must not be clipped at the first whitespace.

    Pre-fix:  auth_required = 'Yes for'
    Post-fix: auth_required = 'Yes for Detox/Res/PHP'
    """
    fm = parsed_pdf["field_map"]
    assert fm.get("auth_required") == "Yes for Detox/Res/PHP"
    assert fm.get("day_limits") == "30 res, 60 PHP, 90 IOP per CY"
    assert "$250" in (fm.get("copays_admission_fees") or "")


def test_parser_captures_accumulators_intact(parsed_pdf):
    """'$X of $Y' values stay as the raw extracted string — the
    map_parsed_to_columns layer is responsible for splitting them."""
    fm = parsed_pdf["field_map"]
    assert fm.get("deductible_accumulation") == "$1,750.00 of $3,000.00"
    assert fm.get("oop_max_accumulation") == "$3,450.00 of $6,000.00"


# ─── Column mapping ───────────────────────────────────────────────────────


def test_mapping_writes_to_new_193_columns(parsed_pdf):
    """The columns added in migration 193 must receive their parsed values."""
    mapped = map_parsed_to_columns(parsed_pdf)
    v = mapped["vob_updates"]

    # Migration 193 columns — every key here was DROPPED before the fix.
    assert v["effective_date"] == "2026-01-01"
    assert v["term_date"] == "2026-12-31"
    assert v["group_number"] == "0837465"
    assert v["payer_id"] == "60054"
    assert v["auth_required"] == "Yes for Detox/Res/PHP"
    assert v["auth_phone_number"] == "1-800-424-4327"
    assert v["coverage_detox"] == "Yes"
    assert "prior auth" in v["coverage_detox_details"].lower()
    assert v["coverage_residential"] == "Yes"
    assert v["coverage_php"] == "Yes"
    assert v["coverage_iop"] == "Yes"
    assert v["coverage_op"] == "Yes"
    assert v["remaining_deductible"] == 1250.0
    assert v["remaining_oop"] == 2550.0
    assert v["total_remaining_pr"] == 3800.0
    assert v["insurance_rep"] == "Maria Gonzalez"
    assert v["reference_number"] == "AET-2026-051221-77834"
    assert v["funding_type"] == "Self-Funded"
    assert v["insurance_phone"] == "1-800-872-3862"


def test_mapping_fixes_copay_and_accumulator_corruption(parsed_pdf):
    """Pre-fix: copay=2505020.0 and deductible_met / oop_met silently dropped."""
    v = map_parsed_to_columns(parsed_pdf)["vob_updates"]
    assert v["copay"] == 250.0  # was 2,505,020 — a 4-order-of-magnitude bug
    assert v["deductible_met"] == 1750.0  # was missing
    assert v["oop_met"] == 3450.0  # was missing
    assert v["deductible"] == 3000.0
    assert v["out_of_pocket_max"] == 6000.0
    assert v["coinsurance_percent"] == 20


def test_mapping_drops_lead_demographics_to_lead_target(parsed_pdf):
    """Demographics map to the lead, not the VOB record — billers can't write
    them, but managers' apply path uses them."""
    mapped = map_parsed_to_columns(parsed_pdf)
    lead = mapped["lead_updates"]
    assert lead["patient_name"] == "Sarah Thompson"
    assert lead["primary_subscriber"] == "Sarah Thompson"
    assert lead["subscriber_employer"] == "Sunshine Restaurants Inc"


def test_mapping_grows_from_17_to_at_least_40_columns(parsed_pdf):
    """The bug the user reported: most of the PDF didn't 'take and record'.

    Before migration 193 only 17 of the 80 extracted fields had column
    targets. After 193 we expect ≥40 vob_updates landing on dedicated
    columns from this fixture.
    """
    mapped = map_parsed_to_columns(parsed_pdf)
    assert len(mapped["vob_updates"]) >= 40, (
        f"only {len(mapped['vob_updates'])} vob_updates — regression. "
        f"keys={sorted(mapped['vob_updates'].keys())}"
    )
