"""
B.E.N. Helpers - Shared helper functions

Contains utility functions used across B.E.N. modules.
"""
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import BenEligibilityCheck, BenPatient
from app.models.ben_schemas import (
    EligibilityCheckResponse,
    EligibilitySummary,
    BenefitDetail,
)
from app.services.stedi_service import aaa_user_message


def build_check_response(check: BenEligibilityCheck, db: Session) -> EligibilityCheckResponse:
    """Build EligibilityCheckResponse from database model"""

    # Patient identity. The frontend's name/DOB cascade falls back to subscriber_name
    # when patient fields are missing — which historically caused dependent VOBs to
    # display the policyholder's name (e.g. Esteban Cantu) instead of the actual
    # patient (Christian Garcia) after Re-Verify, because the 271 sometimes omits
    # the dependent block while always including subscriber. The authoritative
    # patient name lives on BenPatient; surface it on every response so the cascade
    # doesn't have to rely on parser-derived fields.
    patient = check.patient
    patient_first_name = patient.first_name if patient else None
    patient_last_name = patient.last_name if patient else None
    patient_dob = patient.date_of_birth if patient else None
    patient_gender = patient.gender if patient else None

    # Build summary
    summary = EligibilitySummary(
        is_active=check.is_active or False,
        coverage_status=check.coverage_status or "Unknown",
        plan_name=check.plan_name,
        plan_type=check.plan_type,
        ind_deductible_remaining=check.ind_deductible_remaining,
        ind_oop_remaining=check.ind_oop_remaining,
        copay_amount=check.copay_amount,
        coinsurance_percent=check.coinsurance_percent,
        mh_copay=check.mh_copay,
        mh_coinsurance_percent=check.mh_coinsurance_percent,
        mh_inpatient_days_remaining=check.mh_inpatient_days_remaining,
        mh_outpatient_visits_remaining=check.mh_outpatient_visits_remaining,
        sa_copay=check.sa_copay,
        sa_coinsurance_percent=check.sa_coinsurance_percent,
        sa_inpatient_days_remaining=check.sa_inpatient_days_remaining,
        sa_detox_days_remaining=check.sa_detox_days_remaining,
        prior_auth_required=check.prior_auth_required,
        referral_required=check.referral_required,
    )

    # Get benefits
    benefits = [BenefitDetail.model_validate(b) for b in check.benefits]

    return EligibilityCheckResponse(
        id=check.id,
        patient_id=check.patient_id,
        policy_id=check.policy_id,
        status=check.status,
        error_code=check.error_code,
        error_message=check.error_message,

        # Provider info used (for network determination accuracy)
        provider_npi_used=check.provider_npi_used,
        provider_name_used=check.provider_name_used,
        provider_taxonomy_used=check.provider_taxonomy_used,
        service_codes_used=check.service_type_codes,

        summary=summary,
        is_active=check.is_active,
        coverage_status=check.coverage_status,
        is_aso=check.is_aso,
        matched_plan_status=check.matched_plan_status,
        matched_plan_details=check.matched_plan_details,
        other_active_plans=check.other_active_plans,
        payer_error_code=check.payer_error_code,
        payer_error_description=check.payer_error_description,
        payer_error_resolution=check.payer_error_resolution,
        payer_error_location=check.payer_error_location,
        payer_error_user_message=aaa_user_message(
            check.payer_error_code, check.payer_error_description
        ) if check.payer_error_code else None,
        plan_name=check.plan_name,
        plan_type=check.plan_type,
        plan_begin_date=check.plan_begin_date,
        plan_end_date=check.plan_end_date,

        # Subscriber info from response
        subscriber_name=check.subscriber_name,
        subscriber_member_id=check.subscriber_member_id,
        subscriber_group_number=check.subscriber_group_number,
        subscriber_address=check.subscriber_address,
        subscriber_dob_from_response=check.subscriber_dob_from_response,
        subscriber_gender_from_response=check.subscriber_gender_from_response,

        # Patient identity from BenPatient (authoritative — survives 271 omissions)
        patient_first_name=patient_first_name,
        patient_last_name=patient_last_name,
        patient_dob=patient_dob,
        patient_gender=patient_gender,

        # Dependent info
        dependent_name=check.dependent_name,
        dependent_relationship=check.dependent_relationship,
        dependent_dob_from_response=check.dependent_dob_from_response,
        dependent_address=check.dependent_address,

        # Payer info from response
        payer_name_from_response=check.payer_name_from_response,
        payer_id_from_response=check.payer_id_from_response,
        payer_contact_info=check.payer_contact_info,

        # Additional plan details
        plan_number=check.plan_number,
        group_number_from_response=check.group_number_from_response,
        group_name=check.group_name,
        plan_description=check.plan_description,
        plan_network_id=check.plan_network_id,
        plan_network_description=check.plan_network_description,
        eligibility_begin_date=check.eligibility_begin_date,
        eligibility_end_date=check.eligibility_end_date,

        # Deductibles (in-network)
        ind_deductible_total=check.ind_deductible_total,
        ind_deductible_met=check.ind_deductible_met,
        ind_deductible_remaining=check.ind_deductible_remaining,
        fam_deductible_total=check.fam_deductible_total,
        fam_deductible_met=check.fam_deductible_met,
        fam_deductible_remaining=check.fam_deductible_remaining,

        # Deductibles (out-of-network)
        ind_deductible_oon_total=check.ind_deductible_oon_total,
        ind_deductible_oon_met=check.ind_deductible_oon_met,
        ind_deductible_oon_remaining=check.ind_deductible_oon_remaining,
        fam_deductible_oon_total=check.fam_deductible_oon_total,
        fam_deductible_oon_met=check.fam_deductible_oon_met,
        fam_deductible_oon_remaining=check.fam_deductible_oon_remaining,

        # Out-of-pocket (in-network)
        ind_oop_max=check.ind_oop_max,
        ind_oop_met=check.ind_oop_met,
        ind_oop_remaining=check.ind_oop_remaining,
        fam_oop_max=check.fam_oop_max,
        fam_oop_met=check.fam_oop_met,
        fam_oop_remaining=check.fam_oop_remaining,

        # Out-of-pocket (out-of-network)
        ind_oop_oon_max=check.ind_oop_oon_max,
        ind_oop_oon_met=check.ind_oop_oon_met,
        ind_oop_oon_remaining=check.ind_oop_oon_remaining,
        fam_oop_oon_max=check.fam_oop_oon_max,
        fam_oop_oon_met=check.fam_oop_oon_met,
        fam_oop_oon_remaining=check.fam_oop_oon_remaining,

        # Copay/coinsurance
        copay_amount=check.copay_amount,
        coinsurance_percent=check.coinsurance_percent,
        copay_oon_amount=check.copay_oon_amount,
        coinsurance_oon_percent=check.coinsurance_oon_percent,

        # Mental health (in-network)
        mh_copay=check.mh_copay,
        mh_coinsurance_percent=check.mh_coinsurance_percent,
        mh_inpatient_days_allowed=check.mh_inpatient_days_allowed,
        mh_inpatient_days_used=check.mh_inpatient_days_used,
        mh_inpatient_days_remaining=check.mh_inpatient_days_remaining,
        mh_outpatient_visits_allowed=check.mh_outpatient_visits_allowed,
        mh_outpatient_visits_used=check.mh_outpatient_visits_used,
        mh_outpatient_visits_remaining=check.mh_outpatient_visits_remaining,

        # Mental health (out-of-network)
        mh_copay_oon=check.mh_copay_oon,
        mh_coinsurance_oon_percent=check.mh_coinsurance_oon_percent,
        mh_inpatient_days_oon_allowed=check.mh_inpatient_days_oon_allowed,
        mh_inpatient_days_oon_remaining=check.mh_inpatient_days_oon_remaining,
        mh_outpatient_visits_oon_allowed=check.mh_outpatient_visits_oon_allowed,
        mh_outpatient_visits_oon_remaining=check.mh_outpatient_visits_oon_remaining,

        # Substance abuse (in-network)
        sa_copay=check.sa_copay,
        sa_coinsurance_percent=check.sa_coinsurance_percent,
        sa_inpatient_days_allowed=check.sa_inpatient_days_allowed,
        sa_inpatient_days_used=check.sa_inpatient_days_used,
        sa_inpatient_days_remaining=check.sa_inpatient_days_remaining,
        sa_detox_days_allowed=check.sa_detox_days_allowed,
        sa_detox_days_used=check.sa_detox_days_used,
        sa_detox_days_remaining=check.sa_detox_days_remaining,

        # Substance abuse (out-of-network)
        sa_copay_oon=check.sa_copay_oon,
        sa_coinsurance_oon_percent=check.sa_coinsurance_oon_percent,
        sa_inpatient_days_oon_allowed=check.sa_inpatient_days_oon_allowed,
        sa_inpatient_days_oon_remaining=check.sa_inpatient_days_oon_remaining,
        sa_detox_days_oon_allowed=check.sa_detox_days_oon_allowed,
        sa_detox_days_oon_remaining=check.sa_detox_days_oon_remaining,

        # Hospital/facility
        hospital_inpatient_copay=check.hospital_inpatient_copay,
        hospital_inpatient_coinsurance=check.hospital_inpatient_coinsurance,
        hospital_outpatient_copay=check.hospital_outpatient_copay,
        hospital_outpatient_coinsurance=check.hospital_outpatient_coinsurance,
        urgent_care_copay=check.urgent_care_copay,
        er_copay=check.er_copay,

        # Pharmacy
        pharmacy_deductible=check.pharmacy_deductible,
        pharmacy_deductible_remaining=check.pharmacy_deductible_remaining,
        rx_generic_copay=check.rx_generic_copay,
        rx_brand_copay=check.rx_brand_copay,
        rx_specialty_copay=check.rx_specialty_copay,
        rx_mail_order_copay=check.rx_mail_order_copay,
        pbm_name=check.pbm_name,
        pbm_phone=check.pbm_phone,
        pbm_member_id=check.pbm_member_id,
        drug_formulary_number=check.drug_formulary_number,

        # Administered by
        administered_by_name=check.administered_by_name,
        administered_by_id=check.administered_by_id,

        # Carve-outs
        mh_carveout_name=check.mh_carveout_name,
        mh_carveout_phone=check.mh_carveout_phone,
        mh_carveout_member_id=check.mh_carveout_member_id,
        sa_carveout_name=check.sa_carveout_name,
        sa_carveout_phone=check.sa_carveout_phone,
        sa_carveout_member_id=check.sa_carveout_member_id,

        # Lifetime/annual limits
        lifetime_max=check.lifetime_max,
        lifetime_remaining=check.lifetime_remaining,
        annual_benefit_max=check.annual_benefit_max,
        annual_benefit_remaining=check.annual_benefit_remaining,

        # Residential/PHP/IOP
        residential_days_allowed=check.residential_days_allowed,
        residential_days_used=check.residential_days_used,
        residential_days_remaining=check.residential_days_remaining,
        residential_copay=check.residential_copay,
        residential_coinsurance=check.residential_coinsurance,
        php_days_allowed=check.php_days_allowed,
        php_days_remaining=check.php_days_remaining,
        php_copay=check.php_copay,
        iop_days_allowed=check.iop_days_allowed,
        iop_days_remaining=check.iop_days_remaining,
        iop_copay=check.iop_copay,

        # Medicare/Medicaid
        medicare_part=check.medicare_part,
        medicare_mbi=check.medicare_mbi,
        medicaid_recipient_id=check.medicaid_recipient_id,
        is_medicare=check.is_medicare,
        is_medicaid=check.is_medicaid,
        is_managed_care=check.is_managed_care,

        # COB
        cob_indicator=check.cob_indicator,
        other_insurance_info=check.other_insurance_info,

        # Authorization
        prior_auth_required=check.prior_auth_required,
        prior_auth_phone=check.prior_auth_phone,
        referral_required=check.referral_required,

        # Notes
        payer_notes=check.payer_notes,

        # Benefits and timestamps
        benefits=benefits,
        created_at=check.created_at,
        response_received_at=check.response_received_at,
        stedi_eligibility_search_id=check.stedi_eligibility_search_id,

        # Internal ranking (rep_admin only writes; everyone reads)
        policy_ranking=check.policy_ranking,
    )
