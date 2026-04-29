"""Add Salesforce-parity fields: Admit Alert, HFA/Finance, Refer Out, Outbound Referral, Manager/Approval.

Fills remaining gaps between ClarionLabs CRM and the Salesforce Opportunity record spec
captured from FHW screenshots (2026-04-15).

New columns on crm_enhancement (28):
  - Admit Alert: admit_alert_facility, date_of_commitment, projected_loc, committed_length_of_stay
  - HFA / Finance: total_amount_collected, billing_account_number, amount_collected, date_processed,
      type_of_payment, processed_by_user_id, additional_funds_collected, hfa_discussed_for_travel,
      additional_funds_date, additional_funds_by_user_id, cost_hfa_travel
  - Refer Out / INN Transfer: refer_out_insurance_type, willing_to_travel, sa_or_mh, desired_loc,
      transferred_to, refer_out_note, is_refer_out
  - Outbound Referral: outbound_referral_org, outbound_representative, outbound_referral_contact,
      step_down_referral_status, discharge_date, discharge_location, discharge_type, alumni_discharge_notes

New columns on crm_vob_records (8):
  - Manager/Approval: pa_approval_status, pa_reviewed_by_user_id, pa_approval_notes, program,
      minimum_amount_needed, file_priority, loss_qa, loss_review_by_user_id
"""

from alembic import op
import sqlalchemy as sa

revision = '134_crm_salesforce_parity_fields'
down_revision = '133_reclassify_dialer_outcomes'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)

    # ------------------------------------------------------------------
    # crm_enhancement — new columns
    # ------------------------------------------------------------------
    existing_tables = inspector.get_table_names()
    if 'crm_enhancement' in existing_tables:
        existing = {c['name'] for c in inspector.get_columns('crm_enhancement')}

        # Admit Alert Details (4 new)
        if 'admit_alert_facility' not in existing:
            op.add_column('crm_enhancement', sa.Column('admit_alert_facility', sa.String(255), nullable=True))
        if 'date_of_commitment' not in existing:
            op.add_column('crm_enhancement', sa.Column('date_of_commitment', sa.DateTime, nullable=True))
        if 'projected_loc' not in existing:
            op.add_column('crm_enhancement', sa.Column('projected_loc', sa.String(100), nullable=True))
        if 'committed_length_of_stay' not in existing:
            op.add_column('crm_enhancement', sa.Column('committed_length_of_stay', sa.String(100), nullable=True))

        # HFA / Finance (11 new)
        if 'total_amount_collected' not in existing:
            op.add_column('crm_enhancement', sa.Column('total_amount_collected', sa.Numeric(12, 2), nullable=True))
        if 'billing_account_number' not in existing:
            op.add_column('crm_enhancement', sa.Column('billing_account_number', sa.String(100), nullable=True))
        if 'amount_collected' not in existing:
            op.add_column('crm_enhancement', sa.Column('amount_collected', sa.Numeric(12, 2), nullable=True))
        if 'date_processed' not in existing:
            op.add_column('crm_enhancement', sa.Column('date_processed', sa.DateTime, nullable=True))
        if 'type_of_payment' not in existing:
            op.add_column('crm_enhancement', sa.Column('type_of_payment', sa.String(50), nullable=True))
        if 'processed_by_user_id' not in existing:
            op.add_column('crm_enhancement', sa.Column('processed_by_user_id', sa.Integer, nullable=True))
        if 'additional_funds_collected' not in existing:
            op.add_column('crm_enhancement', sa.Column('additional_funds_collected', sa.Numeric(12, 2), nullable=True))
        if 'hfa_discussed_for_travel' not in existing:
            op.add_column('crm_enhancement', sa.Column('hfa_discussed_for_travel', sa.Boolean, nullable=True))
        if 'additional_funds_date' not in existing:
            op.add_column('crm_enhancement', sa.Column('additional_funds_date', sa.DateTime, nullable=True))
        if 'additional_funds_by_user_id' not in existing:
            op.add_column('crm_enhancement', sa.Column('additional_funds_by_user_id', sa.Integer, nullable=True))
        if 'cost_hfa_travel' not in existing:
            op.add_column('crm_enhancement', sa.Column('cost_hfa_travel', sa.Numeric(12, 2), nullable=True))

        # Refer Out / INN Transfer (7 new)
        if 'refer_out_insurance_type' not in existing:
            op.add_column('crm_enhancement', sa.Column('refer_out_insurance_type', sa.String(100), nullable=True))
        if 'willing_to_travel' not in existing:
            op.add_column('crm_enhancement', sa.Column('willing_to_travel', sa.String(20), nullable=True))
        if 'sa_or_mh' not in existing:
            op.add_column('crm_enhancement', sa.Column('sa_or_mh', sa.String(20), nullable=True))
        if 'desired_loc' not in existing:
            op.add_column('crm_enhancement', sa.Column('desired_loc', sa.String(100), nullable=True))
        if 'transferred_to' not in existing:
            op.add_column('crm_enhancement', sa.Column('transferred_to', sa.String(255), nullable=True))
        if 'refer_out_note' not in existing:
            op.add_column('crm_enhancement', sa.Column('refer_out_note', sa.Text, nullable=True))
        if 'is_refer_out' not in existing:
            op.add_column('crm_enhancement', sa.Column('is_refer_out', sa.Boolean, nullable=True))

        # Outbound Referral Detail (8 new — reason_for_refer_out & referred_to already exist)
        if 'outbound_referral_org' not in existing:
            op.add_column('crm_enhancement', sa.Column('outbound_referral_org', sa.String(255), nullable=True))
        if 'outbound_representative' not in existing:
            op.add_column('crm_enhancement', sa.Column('outbound_representative', sa.String(255), nullable=True))
        if 'outbound_referral_contact' not in existing:
            op.add_column('crm_enhancement', sa.Column('outbound_referral_contact', sa.String(255), nullable=True))
        if 'step_down_referral_status' not in existing:
            op.add_column('crm_enhancement', sa.Column('step_down_referral_status', sa.String(50), nullable=True))
        if 'discharge_date' not in existing:
            op.add_column('crm_enhancement', sa.Column('discharge_date', sa.DateTime, nullable=True))
        if 'discharge_location' not in existing:
            op.add_column('crm_enhancement', sa.Column('discharge_location', sa.String(255), nullable=True))
        if 'discharge_type' not in existing:
            op.add_column('crm_enhancement', sa.Column('discharge_type', sa.String(50), nullable=True))
        if 'alumni_discharge_notes' not in existing:
            op.add_column('crm_enhancement', sa.Column('alumni_discharge_notes', sa.Text, nullable=True))

    # ------------------------------------------------------------------
    # crm_vob_records — Manager/Approval chain (8 new)
    # ------------------------------------------------------------------
    if 'crm_vob_records' in existing_tables:
        existing_vob = {c['name'] for c in inspector.get_columns('crm_vob_records')}

        if 'pa_approval_status' not in existing_vob:
            op.add_column('crm_vob_records', sa.Column('pa_approval_status', sa.String(50), nullable=True))
        if 'pa_reviewed_by_user_id' not in existing_vob:
            op.add_column('crm_vob_records', sa.Column('pa_reviewed_by_user_id', sa.Integer, nullable=True))
        if 'pa_approval_notes' not in existing_vob:
            op.add_column('crm_vob_records', sa.Column('pa_approval_notes', sa.Text, nullable=True))
        if 'program' not in existing_vob:
            op.add_column('crm_vob_records', sa.Column('program', sa.String(100), nullable=True))
        if 'minimum_amount_needed' not in existing_vob:
            op.add_column('crm_vob_records', sa.Column('minimum_amount_needed', sa.Numeric(12, 2), nullable=True))
        if 'file_priority' not in existing_vob:
            op.add_column('crm_vob_records', sa.Column('file_priority', sa.String(20), nullable=True))
        if 'loss_qa' not in existing_vob:
            op.add_column('crm_vob_records', sa.Column('loss_qa', sa.Boolean, nullable=True))
        if 'loss_review_by_user_id' not in existing_vob:
            op.add_column('crm_vob_records', sa.Column('loss_review_by_user_id', sa.Integer, nullable=True))


def downgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    # crm_vob_records
    if 'crm_vob_records' in existing_tables:
        existing_vob = {c['name'] for c in inspector.get_columns('crm_vob_records')}
        for col in [
            'pa_approval_status', 'pa_reviewed_by_user_id', 'pa_approval_notes', 'program',
            'minimum_amount_needed', 'file_priority', 'loss_qa', 'loss_review_by_user_id',
        ]:
            if col in existing_vob:
                op.drop_column('crm_vob_records', col)

    # crm_enhancement
    if 'crm_enhancement' in existing_tables:
        existing = {c['name'] for c in inspector.get_columns('crm_enhancement')}
        for col in [
            'admit_alert_facility', 'date_of_commitment', 'projected_loc', 'committed_length_of_stay',
            'total_amount_collected', 'billing_account_number', 'amount_collected', 'date_processed',
            'type_of_payment', 'processed_by_user_id', 'additional_funds_collected',
            'hfa_discussed_for_travel', 'additional_funds_date', 'additional_funds_by_user_id',
            'cost_hfa_travel',
            'refer_out_insurance_type', 'willing_to_travel', 'sa_or_mh', 'desired_loc',
            'transferred_to', 'refer_out_note', 'is_refer_out',
            'outbound_referral_org', 'outbound_representative', 'outbound_referral_contact',
            'step_down_referral_status', 'discharge_date', 'discharge_location', 'discharge_type',
            'alumni_discharge_notes',
        ]:
            if col in existing:
                op.drop_column('crm_enhancement', col)
