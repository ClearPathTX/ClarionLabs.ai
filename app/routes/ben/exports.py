"""
B.E.N. Exports API - VOB Export endpoints (JSON, CSV, PDF)

Contains endpoints for exporting eligibility check data in various formats:
- GET /eligibility/checks/{check_id}/export/json
- GET /eligibility/checks/{check_id}/export/csv
- GET /eligibility/checks/{check_id}/export/pdf
"""
import csv
import io
import os
import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import StreamingResponse, Response
from loguru import logger
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.sqlalchemy_models import BenEligibilityCheck, BenCheckHistory
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.services.audit_service import log_audit, ACTION_EXPORT

router = APIRouter(tags=["B.E.N. - Exports"])


# =============================================================================
# VOB EXPORT ENDPOINTS (JSON/CSV/PDF)
# =============================================================================

@router.get("/eligibility/checks/{check_id}/export/json")
async def export_check_json(
    check_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Export eligibility check as JSON for external use.

    Returns a structured JSON document suitable for:
    - Integration with other systems
    - Custom report generation
    - Data archival
    """
    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id, BenEligibilityCheck.organization_id == ctx.org_id).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Eligibility check {check_id} not found")

    patient = check.patient
    policy = check.policy

    export_data = {
        "export_date": datetime.utcnow().isoformat(),
        "export_type": "VOB",
        "check_id": check_id,
        "patient": {
            "id": patient.id,
            "name": f"{patient.last_name}, {patient.first_name}",
            "date_of_birth": patient.date_of_birth.isoformat() if patient.date_of_birth else None,
            "gender": patient.gender,
        },
        "insurance": {
            "payer_name": policy.payer_name,
            "member_id": policy.member_id,
            "group_number": policy.group_number,
            "plan_name": check.plan_name,
            "plan_type": check.plan_type,
        },
        "eligibility": {
            "check_date": check.created_at.isoformat(),
            "is_active": check.is_active,
            "coverage_status": check.coverage_status,
            "plan_begin_date": check.plan_begin_date.isoformat() if check.plan_begin_date else None,
            "plan_end_date": check.plan_end_date.isoformat() if check.plan_end_date else None,
        },
        "deductibles": {
            "individual": {
                "total": check.ind_deductible_total,
                "met": check.ind_deductible_met,
                "remaining": check.ind_deductible_remaining,
            },
            "family": {
                "total": check.fam_deductible_total,
                "met": check.fam_deductible_met,
                "remaining": check.fam_deductible_remaining,
            },
        },
        "out_of_pocket": {
            "individual": {
                "max": check.ind_oop_max,
                "met": check.ind_oop_met,
                "remaining": check.ind_oop_remaining,
            },
            "family": {
                "max": check.fam_oop_max,
                "met": check.fam_oop_met,
                "remaining": check.fam_oop_remaining,
            },
        },
        "copay_coinsurance": {
            "copay": check.copay_amount,
            "coinsurance_percent": check.coinsurance_percent,
        },
        "mental_health": {
            "copay": check.mh_copay,
            "coinsurance_percent": check.mh_coinsurance_percent,
            "inpatient_days": {
                "allowed": check.mh_inpatient_days_allowed,
                "used": check.mh_inpatient_days_used,
                "remaining": check.mh_inpatient_days_remaining,
            },
            "outpatient_visits": {
                "allowed": check.mh_outpatient_visits_allowed,
                "used": check.mh_outpatient_visits_used,
                "remaining": check.mh_outpatient_visits_remaining,
            },
        },
        "substance_abuse": {
            "copay": check.sa_copay,
            "coinsurance_percent": check.sa_coinsurance_percent,
            "inpatient_days": {
                "allowed": check.sa_inpatient_days_allowed,
                "used": check.sa_inpatient_days_used,
                "remaining": check.sa_inpatient_days_remaining,
            },
            "detox_days": {
                "allowed": check.sa_detox_days_allowed,
                "used": check.sa_detox_days_used,
                "remaining": check.sa_detox_days_remaining,
            },
        },
        "residential_php_iop": {
            "residential": {
                "days_allowed": check.residential_days_allowed,
                "days_remaining": check.residential_days_remaining,
                "copay": check.residential_copay,
            },
            "php": {
                "days_allowed": check.php_days_allowed,
                "days_remaining": check.php_days_remaining,
                "copay": check.php_copay,
            },
            "iop": {
                "days_allowed": check.iop_days_allowed,
                "days_remaining": check.iop_days_remaining,
                "copay": check.iop_copay,
            },
        },
        "authorization": {
            "prior_auth_required": check.prior_auth_required,
            "prior_auth_phone": check.prior_auth_phone,
            "referral_required": check.referral_required,
        },
        "carveouts": {
            "mental_health": {
                "name": check.mh_carveout_name,
                "phone": check.mh_carveout_phone,
            },
            "substance_abuse": {
                "name": check.sa_carveout_name,
                "phone": check.sa_carveout_phone,
            },
        },
        "notes": check.payer_notes,
    }

    log_audit(db, ctx.org_id, ctx.user.id if hasattr(ctx, 'user') and ctx.user else None,
              ACTION_EXPORT, "eligibility_check", resource_id=check_id,
              changes={"format": "json"})

    return export_data


@router.get("/eligibility/checks/{check_id}/export/csv")
async def export_check_csv(
    check_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Export eligibility check as CSV.

    Returns a CSV file suitable for Excel or other spreadsheet applications.
    """
    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id, BenEligibilityCheck.organization_id == ctx.org_id).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Eligibility check {check_id} not found")

    patient = check.patient
    policy = check.policy

    # Create CSV in memory
    output = io.StringIO()
    writer = csv.writer(output)

    # Header row
    writer.writerow(["Field", "Value"])

    # Patient info
    writer.writerow(["PATIENT INFORMATION", ""])
    writer.writerow(["Patient Name", f"{patient.last_name}, {patient.first_name}"])
    writer.writerow(["Date of Birth", patient.date_of_birth.strftime("%m/%d/%Y") if patient.date_of_birth else ""])
    writer.writerow(["Gender", patient.gender or ""])

    # Insurance info
    writer.writerow(["", ""])
    writer.writerow(["INSURANCE INFORMATION", ""])
    writer.writerow(["Payer", policy.payer_name])
    writer.writerow(["Member ID", policy.member_id])
    writer.writerow(["Group Number", policy.group_number or ""])
    writer.writerow(["Plan Name", check.plan_name or ""])
    writer.writerow(["Plan Type", check.plan_type or ""])

    # Coverage status
    writer.writerow(["", ""])
    writer.writerow(["COVERAGE STATUS", ""])
    writer.writerow(["Check Date", check.created_at.strftime("%m/%d/%Y %H:%M")])
    writer.writerow(["Active", "Yes" if check.is_active else "No"])
    writer.writerow(["Status", check.coverage_status or ""])
    writer.writerow(["Plan Begin Date", check.plan_begin_date.strftime("%m/%d/%Y") if check.plan_begin_date else ""])
    writer.writerow(["Plan End Date", check.plan_end_date.strftime("%m/%d/%Y") if check.plan_end_date else ""])

    # Deductibles
    writer.writerow(["", ""])
    writer.writerow(["DEDUCTIBLES (In-Network)", ""])
    writer.writerow(["Individual Total", f"${check.ind_deductible_total or 0:,.2f}"])
    writer.writerow(["Individual Met", f"${check.ind_deductible_met or 0:,.2f}"])
    writer.writerow(["Individual Remaining", f"${check.ind_deductible_remaining or 0:,.2f}"])
    writer.writerow(["Family Total", f"${check.fam_deductible_total or 0:,.2f}"])
    writer.writerow(["Family Met", f"${check.fam_deductible_met or 0:,.2f}"])
    writer.writerow(["Family Remaining", f"${check.fam_deductible_remaining or 0:,.2f}"])

    # Out-of-pocket
    writer.writerow(["", ""])
    writer.writerow(["OUT-OF-POCKET (In-Network)", ""])
    writer.writerow(["Individual Max", f"${check.ind_oop_max or 0:,.2f}"])
    writer.writerow(["Individual Met", f"${check.ind_oop_met or 0:,.2f}"])
    writer.writerow(["Individual Remaining", f"${check.ind_oop_remaining or 0:,.2f}"])
    writer.writerow(["Family Max", f"${check.fam_oop_max or 0:,.2f}"])
    writer.writerow(["Family Met", f"${check.fam_oop_met or 0:,.2f}"])
    writer.writerow(["Family Remaining", f"${check.fam_oop_remaining or 0:,.2f}"])

    # Copay/coinsurance
    writer.writerow(["", ""])
    writer.writerow(["COPAY / COINSURANCE", ""])
    writer.writerow(["General Copay", f"${check.copay_amount or 0:,.2f}"])
    writer.writerow(["General Coinsurance", f"{check.coinsurance_percent or 0}%"])

    # Mental health
    writer.writerow(["", ""])
    writer.writerow(["MENTAL HEALTH BENEFITS", ""])
    writer.writerow(["MH Copay", f"${check.mh_copay or 0:,.2f}"])
    writer.writerow(["MH Coinsurance", f"{check.mh_coinsurance_percent or 0}%"])
    writer.writerow(["Inpatient Days Allowed", check.mh_inpatient_days_allowed or "Unlimited"])
    writer.writerow(["Inpatient Days Used", check.mh_inpatient_days_used or 0])
    writer.writerow(["Inpatient Days Remaining", check.mh_inpatient_days_remaining or "N/A"])
    writer.writerow(["Outpatient Visits Allowed", check.mh_outpatient_visits_allowed or "Unlimited"])
    writer.writerow(["Outpatient Visits Used", check.mh_outpatient_visits_used or 0])
    writer.writerow(["Outpatient Visits Remaining", check.mh_outpatient_visits_remaining or "N/A"])

    # Substance abuse
    writer.writerow(["", ""])
    writer.writerow(["SUBSTANCE ABUSE BENEFITS", ""])
    writer.writerow(["SA Copay", f"${check.sa_copay or 0:,.2f}"])
    writer.writerow(["SA Coinsurance", f"{check.sa_coinsurance_percent or 0}%"])
    writer.writerow(["Inpatient Days Allowed", check.sa_inpatient_days_allowed or "Unlimited"])
    writer.writerow(["Inpatient Days Used", check.sa_inpatient_days_used or 0])
    writer.writerow(["Inpatient Days Remaining", check.sa_inpatient_days_remaining or "N/A"])
    writer.writerow(["Detox Days Allowed", check.sa_detox_days_allowed or "Unlimited"])
    writer.writerow(["Detox Days Used", check.sa_detox_days_used or 0])
    writer.writerow(["Detox Days Remaining", check.sa_detox_days_remaining or "N/A"])

    # Residential/PHP/IOP
    writer.writerow(["", ""])
    writer.writerow(["RESIDENTIAL / PHP / IOP", ""])
    writer.writerow(["Residential Days Allowed", check.residential_days_allowed or "N/A"])
    writer.writerow(["Residential Days Remaining", check.residential_days_remaining or "N/A"])
    writer.writerow(["PHP Days Allowed", check.php_days_allowed or "N/A"])
    writer.writerow(["PHP Days Remaining", check.php_days_remaining or "N/A"])
    writer.writerow(["IOP Days Allowed", check.iop_days_allowed or "N/A"])
    writer.writerow(["IOP Days Remaining", check.iop_days_remaining or "N/A"])

    # Authorization
    writer.writerow(["", ""])
    writer.writerow(["AUTHORIZATION", ""])
    writer.writerow(["Prior Auth Required", "Yes" if check.prior_auth_required else "No"])
    writer.writerow(["Prior Auth Phone", check.prior_auth_phone or ""])
    writer.writerow(["Referral Required", "Yes" if check.referral_required else "No"])

    # Carveouts
    if check.mh_carveout_name or check.sa_carveout_name:
        writer.writerow(["", ""])
        writer.writerow(["CARVE-OUTS", ""])
        if check.mh_carveout_name:
            writer.writerow(["MH Carveout", check.mh_carveout_name])
            writer.writerow(["MH Carveout Phone", check.mh_carveout_phone or ""])
        if check.sa_carveout_name:
            writer.writerow(["SA Carveout", check.sa_carveout_name])
            writer.writerow(["SA Carveout Phone", check.sa_carveout_phone or ""])

    output.seek(0)

    log_audit(db, ctx.org_id, ctx.user.id if hasattr(ctx, 'user') and ctx.user else None,
              ACTION_EXPORT, "eligibility_check", resource_id=check_id,
              changes={"format": "csv"})

    filename = f"VOB_{patient.last_name}_{patient.first_name}_{check.created_at.strftime('%Y%m%d')}.csv"

    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@router.get("/eligibility/checks/{check_id}/export/pdf")
async def export_check_pdf(
    check_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Export eligibility check as a professional PDF VOB report.

    Returns a formatted PDF suitable for printing or sharing with billing teams.
    """
    from app.services.vob_pdf_service import vob_pdf_service

    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id, BenEligibilityCheck.organization_id == ctx.org_id).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Eligibility check {check_id} not found")

    patient = check.patient
    policy = check.policy

    # Get facility name from env or default
    facility_name = os.getenv("DEFAULT_FACILITY_NAME", "B.E.N. Benefits Verification")

    try:
        pdf_bytes = vob_pdf_service.generate_vob_pdf(
            check=check,
            patient=patient,
            policy=policy,
            facility_name=facility_name,
        )

        filename = f"VOB_{patient.last_name}_{patient.first_name}_{check.created_at.strftime('%Y%m%d')}.pdf"

        # Log export
        db_history = BenCheckHistory(
            id=str(uuid.uuid4()),
            check_id=check_id,
            action="exported_pdf",
            organization_id=ctx.org_id,
        )
        db.add(db_history)
        db.commit()

        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )

    except Exception as e:
        logger.error(f"Error generating PDF: {e}")
        raise HTTPException(status_code=500, detail=f"Error generating PDF: {str(e)}")
