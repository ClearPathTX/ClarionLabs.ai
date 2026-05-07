"""Expand crm_pre_screen_records with full Salesforce-parity fields.

Adds ~61 new columns across 13 clinical sections: identity, consequences,
alcohol, substances (3 slots), overdose/withdrawal, treatment history,
mental health, risk assessment, ADLs/social, legal, pregnancy/hospitalization,
physical, and completion/approval. Includes 3 JSONB checklist columns for
boolean grids (withdrawal symptoms, MH conditions, physical conditions).

Revision ID: 162_pre_screen_expansion
Revises: 161_crm_vob_workflow_fields
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "162_pre_screen_expansion"
down_revision = "161_crm_vob_workflow_fields"
branch_labels = None
depends_on = None


def upgrade():
    existing = sa.inspect(op.get_bind()).get_columns("crm_pre_screen_records")
    existing_names = {c["name"] for c in existing}

    new_columns = [
        # Section 1: Identity
        ("pre_screen_name", sa.String(255)),
        ("first_name_last_initial", sa.String(100)),
        ("age", sa.Integer()),
        ("bmi", sa.Numeric(5, 2)),
        ("ps_insurance_provider", sa.String(255)),
        ("created_date_custom", sa.DateTime()),
        # Section 2: Consequences
        ("consequences_contributing_factors", sa.Text()),
        # Section 3: Alcohol
        ("alcohol_use", sa.Boolean()),
        ("alcohol_last_use", sa.String(100)),
        ("alcohol_amount", sa.String(100)),
        ("alcohol_frequency", sa.String(100)),
        ("alcohol_length_of_use", sa.String(100)),
        # Section 4: Substances
        ("substance_1_name", sa.String(255)),
        ("substance_1_dolu", sa.String(100)),
        ("substance_1_amount", sa.String(100)),
        ("substance_1_frequency", sa.String(100)),
        ("substance_1_length_of_use", sa.String(100)),
        ("substance_2_name", sa.String(255)),
        ("substance_2_dolu", sa.String(100)),
        ("substance_2_amount", sa.String(100)),
        ("substance_2_frequency", sa.String(100)),
        ("substance_2_length_of_use", sa.String(100)),
        ("substance_3_name", sa.String(255)),
        ("substance_3_dolu", sa.String(100)),
        ("substance_3_amount", sa.String(100)),
        ("substance_3_frequency", sa.String(100)),
        ("substance_3_length_of_use", sa.String(100)),
        ("other_substances", sa.Text()),
        # Section 5: Overdose / Withdrawal
        ("ever_overdosed", sa.Text()),
        ("seizures_blackouts_dts", sa.Text()),
        ("current_past_withdrawal", sa.Text()),
        ("other_addictions", sa.Text()),
        # Section 6: Treatment History
        ("been_to_treatment", sa.Text()),
        ("treatment_times", sa.Integer()),
        ("last_3_treatment_centers", sa.Text()),
        ("loc_length_of_stay", sa.Text()),
        ("twelve_step_involvement", sa.Text()),
        ("longest_sobriety", sa.String(100)),
        # Section 8: Risk Assessment
        ("suicide_risk_assessment", sa.Text()),
        ("helplessness_hopelessness", sa.Text()),
        ("abuse_history", sa.Text()),
        ("paranoia_hallucinations", sa.Text()),
        ("traumatic_events", sa.Text()),
        ("self_harm_history", sa.Text()),
        ("eating_disorder", sa.Text()),
        ("sex_offender_registry", sa.Text()),
        ("fire_history", sa.Text()),
        # Section 9: ADLs / Social
        ("adl_impact", sa.Text()),
        ("marital_problems", sa.Text()),
        ("currently_employed", sa.Text()),
        ("occupation_jeopardy", sa.Text()),
        ("short_term_disability_fmla", sa.Text()),
        ("living_situation", sa.Text()),
        ("children", sa.Text()),
        ("family_support", sa.Text()),
        ("family_addiction_mh_history", sa.Text()),
        # Section 10: Legal
        ("legal_history", sa.Text()),
        ("pending_court_cases", sa.Text()),
        # Section 11: Pregnancy / Hospitalization
        ("is_pregnant", sa.Text()),
        ("recent_hospitalizations", sa.Text()),
        ("nicotine_use", sa.Text()),
        ("when_why_hospitalized", sa.Text()),
        # Section 12: Physical
        ("pt_height", sa.String(20)),
        ("pt_weight", sa.String(20)),
        ("physical_other_details", sa.Text()),
        ("prescription_medications_detail", sa.Text()),
        ("known_allergies", sa.Text()),
        ("prescribed_medication_history", sa.Text()),
        ("dietary_restrictions", sa.Text()),
        ("willing_to_change_medications", sa.Text()),
        # Section 13: Completion / Approval
        ("pre_screen_complete", sa.Boolean()),
        ("ps_program", sa.String(255)),
        ("ps_approval_status", sa.String(100)),
        ("clinical_info_needed", sa.Text()),
        ("pa_reviewed_by_name", sa.String(255)),
        ("medical_info_needed", sa.Text()),
    ]

    for col_name, col_type in new_columns:
        if col_name not in existing_names:
            op.add_column("crm_pre_screen_records", sa.Column(col_name, col_type, nullable=True))

    # JSONB checklist columns (with server_default)
    jsonb_columns = [
        "withdrawal_symptoms_checklist",
        "mh_conditions_checklist",
        "physical_conditions_checklist",
    ]
    for col_name in jsonb_columns:
        if col_name not in existing_names:
            op.add_column(
                "crm_pre_screen_records",
                sa.Column(col_name, JSONB(), nullable=True, server_default="{}"),
            )


def downgrade():
    cols = [
        "pre_screen_name", "first_name_last_initial", "age", "bmi",
        "ps_insurance_provider", "created_date_custom",
        "consequences_contributing_factors",
        "alcohol_use", "alcohol_last_use", "alcohol_amount",
        "alcohol_frequency", "alcohol_length_of_use",
        "substance_1_name", "substance_1_dolu", "substance_1_amount",
        "substance_1_frequency", "substance_1_length_of_use",
        "substance_2_name", "substance_2_dolu", "substance_2_amount",
        "substance_2_frequency", "substance_2_length_of_use",
        "substance_3_name", "substance_3_dolu", "substance_3_amount",
        "substance_3_frequency", "substance_3_length_of_use",
        "other_substances",
        "ever_overdosed", "seizures_blackouts_dts",
        "current_past_withdrawal", "other_addictions",
        "withdrawal_symptoms_checklist",
        "been_to_treatment", "treatment_times", "last_3_treatment_centers",
        "loc_length_of_stay", "twelve_step_involvement", "longest_sobriety",
        "mh_conditions_checklist",
        "suicide_risk_assessment", "helplessness_hopelessness", "abuse_history",
        "paranoia_hallucinations", "traumatic_events", "self_harm_history",
        "eating_disorder", "sex_offender_registry", "fire_history",
        "adl_impact", "marital_problems", "currently_employed",
        "occupation_jeopardy", "short_term_disability_fmla", "living_situation",
        "children", "family_support", "family_addiction_mh_history",
        "legal_history", "pending_court_cases",
        "is_pregnant", "recent_hospitalizations", "nicotine_use",
        "when_why_hospitalized",
        "pt_height", "pt_weight", "physical_conditions_checklist",
        "physical_other_details", "prescription_medications_detail",
        "known_allergies", "prescribed_medication_history",
        "dietary_restrictions", "willing_to_change_medications",
        "pre_screen_complete", "ps_program", "ps_approval_status",
        "clinical_info_needed", "pa_reviewed_by_name", "medical_info_needed",
    ]
    for col_name in cols:
        op.drop_column("crm_pre_screen_records", col_name)
