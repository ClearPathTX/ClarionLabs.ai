from datetime import datetime, timezone

import sqlalchemy as sa
from sqlalchemy import Column, Integer, String, Float, DateTime, Date, Time, ForeignKey, ForeignKeyConstraint, Text, Boolean, BigInteger, Double, \
    SmallInteger, Index, UniqueConstraint, Numeric, func, JSON, text, event, Computed
from sqlalchemy.dialects.postgresql import JSONB, ARRAY, TSVECTOR, UUID

# Optional pgvector support (for RAG/embeddings)
try:
    from pgvector.sqlalchemy import Vector
    PGVECTOR_AVAILABLE = True
except ImportError:
    # Fallback: create a Vector-like type that ignores the dimension argument
    # Text() in PostgreSQL doesn't accept a length, so we wrap it
    class _TextVector(Text):
        """Fallback for Vector when pgvector is not installed."""
        def __init__(self, *args, **kwargs):
            super().__init__()
    Vector = _TextVector  # type: ignore
    PGVECTOR_AVAILABLE = False

from sqlalchemy.orm import relationship, backref
from app.db.session import Base
from app.core.pii_types import EncryptedString, EncryptedDate, EncryptedJSON


class User(Base):
    """User accounts for authentication and conversation ownership"""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), nullable=False, unique=True, index=True)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(255), nullable=True)
    is_active = Column(Boolean, default=True, index=True)
    is_superuser = Column(Boolean, default=False)
    role = Column(String(50), default='client', nullable=False, index=True)  # 'clearpath_employee' or 'client'
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    last_login = Column(DateTime, nullable=True)
    # Tokens issued before this time are invalid (set on password change/reset)
    tokens_invalidated_at = Column(DateTime, nullable=True)

    # GDPR/CCPA deletion fields
    deletion_requested_at = Column(DateTime, nullable=True)
    deletion_scheduled_for = Column(DateTime, nullable=True, index=True)
    deletion_status = Column(String(20), nullable=True)  # pending, cancelled, completed, anonymized

    # DEPRECATED: email_hash no longer used — direct email lookup instead.
    # Column retained for backward compatibility; will be removed in a future migration.
    email_hash = Column(String(64), nullable=True, index=True)

    # SaaS user fields (added for unified auth)
    user_type = Column(String(20), default='internal', nullable=False, index=True)  # 'internal' or 'saas'
    company_name = Column(String(255), nullable=True)
    first_name = Column(String(255), nullable=True)
    last_name = Column(String(255), nullable=True)
    is_email_verified = Column(Boolean, default=True)  # True for internal users by default
    email_verification_token = Column(String(64), nullable=True, index=True)
    email_verification_token_expires = Column(DateTime, nullable=True)
    # Timezone preference for date range calculations in AI Analyst
    timezone = Column(String(50), default="America/New_York", nullable=False)

    # UI theme preference (light/dark) — server-persisted so it follows the
    # user across devices. NULL means "not set, client falls back to its own
    # default (localStorage or 'light')." Constrained to {'light','dark'} via
    # CHECK constraint (see migration 153_add_user_theme_preference).
    theme = Column(String(8), nullable=True)

    # CTM agent ID override — set when the rep's CTM account email differs from their Clarion login.
    # When set, the Live Call Coach uses this directly and skips the email→agent_id lookup entirely.
    ctm_agent_id = Column(String(64), nullable=True)

    # Facility/Provider info for insurance eligibility checks (B.E.N.)
    facility_name = Column(String(255), nullable=True)  # Legal business name
    facility_npi = Column(String(10), nullable=True)  # 10-digit NPI
    facility_taxonomy = Column(String(20), nullable=True)  # Provider taxonomy code (e.g., 261QR0405X)
    facility_address = Column(String(500), nullable=True)  # Full address
    facility_phone = Column(String(50), nullable=True)  # Contact phone
    facility_tax_id = Column(String(255), nullable=True)  # Tax ID / EIN (optional)
    facility_service_codes = Column(JSONB, nullable=True)  # Service type codes offered (e.g., ["BJ", "AI", "MH"])

    # Multi-facility tenancy (Epic 12 Phase 1.1) — the user's preferred
    # facility to land on at login. Nullable so users created before the
    # backfill (none, post-migration 209) and any future edge cases stay
    # safe; SET NULL on facility delete so a removed facility doesn't
    # cascade-delete the user.
    default_facility_id = Column(
        String(36),
        ForeignKey("facilities.id", ondelete="SET NULL"),
        nullable=True,
    )

    # SSO identity linking
    sso_provider = Column(String(50), nullable=True, index=True)  # 'saml', 'oidc'
    sso_subject_id = Column(String(255), nullable=True)  # IdP NameID or OIDC sub claim
    sso_linked_at = Column(DateTime, nullable=True)

    # Relationship to conversations
    conversations = relationship("Conversation", back_populates="user", cascade="all, delete-orphan")
    # Phase 7 — owned templates and per-message notes (cascade-on-user-delete).
    templates = relationship("Template", back_populates="owner", cascade="all, delete-orphan", foreign_keys="Template.owner_user_id")
    message_notes = relationship("MessageNote", back_populates="author", cascade="all, delete-orphan", foreign_keys="MessageNote.author_user_id")
    b_notes = relationship("BNote", back_populates="author", cascade="all, delete-orphan", foreign_keys="BNote.author_user_id")
    # Phase 8 — chart annotations the user authored. CASCADE on user delete
    # so an offboarded user's annotations are removed (operational events
    # tied to a deleted user have no audit value).
    chart_annotations = relationship("ChartAnnotation", back_populates="author", cascade="all, delete-orphan", foreign_keys="ChartAnnotation.author_user_id")
    facility_services = relationship("FacilityService", back_populates="user", cascade="all, delete-orphan")
    custom_columns = relationship("ProspectorCustomColumn", back_populates="user", cascade="all, delete-orphan")
    prospector_folders = relationship("ProspectorFolder", back_populates="user", cascade="all, delete-orphan")

    __table_args__ = (
        Index('ix_user_email_active', 'email', 'is_active'),
        Index('ix_user_role', 'role'),
        Index('ix_user_sso_identity', 'sso_provider', 'sso_subject_id', unique=True,
              postgresql_where=sa.text('sso_provider IS NOT NULL AND sso_subject_id IS NOT NULL')),
    )


class RevokedToken(Base):
    """
    Stores revoked JWT tokens for internal users.
    Tokens are checked against this table on each request to support logout/revocation.
    Old entries are automatically cleaned up via scheduled job.
    """
    __tablename__ = "revoked_tokens"

    id = Column(Integer, primary_key=True, index=True)
    jti = Column(String(36), unique=True, nullable=False, index=True)  # JWT ID (UUID)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    revoked_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    expires_at = Column(DateTime, nullable=False)  # Token's original expiry (for cleanup)
    reason = Column(String(50), nullable=True)  # "logout", "password_change", "admin_revoke"

    user = relationship("User", backref=backref("revoked_tokens", cascade="all, delete-orphan"))

    __table_args__ = (
        Index('ix_revoked_token_jti', 'jti'),
        Index('ix_revoked_token_expires', 'expires_at'),  # For cleanup queries
    )


class FacilityService(Base):
    """
    Facility service offerings with rates for cost estimation.

    Each facility can configure their services and daily rates,
    which are used to calculate estimated patient costs based on
    insurance eligibility responses.
    """
    __tablename__ = "facility_services"

    id = Column(String(36), primary_key=True)  # UUID
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)

    # Service identification
    service_code = Column(String(10), nullable=False)  # EDI service type code (BJ, AI, MH, etc.)
    service_name = Column(String(100), nullable=False)  # Human readable name
    service_category = Column(String(50), nullable=False)  # residential, detox, php, iop, outpatient

    # Rates
    daily_rate = Column(Float, nullable=False)  # Daily rate in dollars

    # Typical stay info (for estimation)
    typical_stay_days = Column(Integer, nullable=True)  # Average length of stay
    min_stay_days = Column(Integer, nullable=True)  # Minimum recommended stay
    max_stay_days = Column(Integer, nullable=True)  # Maximum typical stay

    # Settings
    is_active = Column(Boolean, default=True)  # Is this service currently offered?
    requires_prior_auth = Column(Boolean, default=True)  # Does this typically require prior auth?

    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationship
    user = relationship("User", back_populates="facility_services")

    __table_args__ = (
        UniqueConstraint('user_id', 'service_code', name='uix_facility_service_user_code'),
    )


class CRMEnhancement(Base):
    """Canonical CRM lead row (Epic 13 Phase 2.9a — renamed from CRMEnhancement).

    The spine of the CRM. 10 child tables (notes, vob_records, files,
    chat_rooms, etc.) FK to this via `lead_id`. Was historically named
    "CRMEnhancement" / "crm_enhancement" reflecting a long-obsolete
    purpose as a Google-Ads cross-enrichment table.

    Phase 2.9b will audit the column set (currently ~274) to identify
    dead columns; Phase 2.9c will drop them in batches. This class def
    is intentionally unchanged structurally — only the class + table
    name are renamed.
    """
    __tablename__ = "crm_enhancement"
    __table_args__ = (
        UniqueConstraint('lead_id', 'organization_id', name='uq_crm_leads_lead_org'),
    )

    # Primary identification
    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    # Multi-facility tenancy (Epic 12 Phase 2.2). Backfill via campaign_id
    # → google_ads_campaigns → ad-account → facility_id; fallback to org default.
    facility_id = Column(String(36), ForeignKey("facilities.id", ondelete="SET NULL"), nullable=True, index=True)
    lead_id = Column(String, index=True)
    salesforce_id = Column(String(18), nullable=True, index=True)  # SF 18-char Id; UPSERT key for historical imports (migration 200)
    # Bidirectional SF sync (migration 226). salesforce_last_sync_at tracks
    # the most recent SF→CRM write; salesforce_last_synced_stage remembers
    # the SF stage we last mapped from (drift signal); salesforce_object_type
    # disambiguates whether salesforce_id points to a Lead or Opportunity;
    # last_modified_by_sync drives the "local edits stick" conflict policy.
    salesforce_last_sync_at = Column(DateTime(timezone=True), nullable=True)
    salesforce_last_synced_stage = Column(String(64), nullable=True)
    salesforce_object_type = Column(String(20), nullable=True)  # 'Lead' or 'Opportunity'
    last_modified_by_sync = Column(Boolean, nullable=False, server_default=sa.text("false"), default=False)
    gclid = Column(String, index=True)  # Google Click ID - key for call matching
    meta_lead_id = Column(String(50), nullable=True, index=True)  # Meta lead id — join key to organization_meta_leads.meta_lead_id

    # Campaign/Ad Group attribution
    campaign_id = Column(BigInteger, index=True)
    campaign_name = Column(String, index=True)
    ad_group_id = Column(BigInteger, index=True)
    ad_group_name = Column(String, index=True)

    # Lead status and tracking
    status = Column(String, index=True)
    lead_created_at = Column(DateTime)
    vob_verified = Column(Boolean)
    admitted = Column(Boolean)
    admitted_at = Column(DateTime, nullable=True)  # When admitted was set to True (separate from updated_at)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)
    rate = Column(Float)
    vob_status = Column(String)
    lead_source = Column(String)
    notes = Column(Text)

    # VOB workflow fields (Salesforce-parity)
    rx_bin = Column(String(50))
    rx_pcn = Column(String(50))
    rx_group = Column(String(50))
    vob_pulled_by_user_id = Column(Integer)  # References users.id in app_db (cross-db)
    vob_priority = Column(String(50))
    vob_working = Column(Boolean)
    vob_pulled_date = Column(DateTime)

    # Manager section fields — F10 (added 2026-05-27). Mirror the manager-level
    # VOB/PA approval workflow surfaced on the client's Manager section
    # screenshot. The analogous fields on crm_vob_records (migration 161)
    # cover the VOB record lifecycle; these live on the lead so the Lead
    # Detail page can render and edit them without a VOB JOIN.
    vob_approval = Column(String(50))                       # picklist: approved/denied/pending
    vob_approved_denied_by_user_id = Column(Integer)        # FK to users.id (cross-db)
    vob_denial_reason = Column(Text)
    vob_approved = Column(Boolean)                          # checkbox shortcut
    vob_approval_notes = Column(Text)
    minimum_amount_needed = Column(Numeric(12, 2))
    submit_to_google = Column(Boolean)                      # "Good Payer / Submit to Google"
    pa_approval_status = Column(String(50))
    pa_reviewed_by_user_id = Column(Integer)                # FK to users.id (cross-db)
    pa_approval_notes = Column(Text)
    program = Column(String(100))
    file_priority = Column(String(20))                      # picklist: High/Med/Low
    loss_qa = Column(Boolean)
    loss_review_by_user_id = Column(Integer)                # FK to users.id (cross-db)

    # Legacy columns from Salesforce import — encrypted at rest
    name = Column(EncryptedString)  # Legacy: Use contact_name instead
    phone = Column(EncryptedString)  # Legacy: Use contact_phone instead

    # B.E.N. Integration Fields (VOB auto-sync)
    vob_checked_at = Column(DateTime)  # Timestamp of last VOB verification via B.E.N.
    ben_patient_id = Column(String(36), index=True)  # UUID of linked B.E.N. patient
    ben_eligibility_check_id = Column(String(36), index=True)  # UUID of most recent eligibility check
    ben_payer_name = Column(String(255))  # Payer name from B.E.N. check
    ben_plan_name = Column(String(255))  # Plan name from B.E.N. check
    ben_coverage_status = Column(String(50))  # Coverage status (active, inactive, etc.)
    ben_is_active = Column(Boolean)  # Is coverage currently active
    ben_deductible_remaining = Column(Numeric(12, 2))  # Individual deductible remaining
    ben_oop_remaining = Column(Numeric(12, 2))  # Individual OOP remaining

    # Attribution tracking
    match_method = Column(String(50), index=True)  # gclid, phone, none
    attribution_channel = Column(String(50), index=True)  # google_ads, meta, microsoft_ads, organic, direct, paid_other, referral, email, other
    ben_copay_amount = Column(Numeric(12, 2))  # Copay amount
    ben_coinsurance_percent = Column(Numeric(5, 2))  # Coinsurance percentage
    ben_prior_auth_required = Column(Boolean)  # Is prior auth required
    ben_last_sync_at = Column(DateTime, default=datetime.now)  # Last B.E.N. sync timestamp

    # Contact Information (Feature 1.7) — encrypted at rest
    contact_name = Column(EncryptedString)
    contact_phone = Column(EncryptedString)
    contact_email = Column(EncryptedString)
    contact_address = Column(EncryptedString)
    contact_city = Column(EncryptedString)
    contact_state = Column(String(50))  # NOT encrypted (needed for geo queries)
    contact_zip = Column(EncryptedString)

    # HMAC-SHA256 hash columns for searchable PII
    contact_phone_hash = Column(String(64), nullable=True)
    contact_email_hash = Column(String(64), nullable=True)
    contact_name_hash = Column(String(64), nullable=True)

    # Lowercased, non-encrypted projection of contact_name for substring
    # search. Kept in sync by the before_insert / before_update listener
    # below — never set this directly. The hash column above gives exact-
    # match lookups; this column gives `ilike '%kim%'` substring matches
    # backed by a pg_trgm GIN index (see migration 216_*).
    contact_name_search = Column(String(255), nullable=True, index=False)

    # Postgres GENERATED columns (migration 228). DB-side computed; the
    # ORM reads but never writes them.
    #   dedup_key           = COALESCE(phone_hash, email_hash, name_hash)
    #   is_pipeline_visible = NOT in EXCLUDED_STATUSES, NOT soft-deleted
    # Used by list_opportunities() to dedup the leads list and skip
    # non-pipeline rows without scanning the whole table.
    #
    # The Computed() marker tells SQLAlchemy these are server-generated and
    # MUST be excluded from INSERT/UPDATE statements — without it, Postgres
    # rejects every INSERT with `errors.GeneratedAlways: cannot insert a
    # non-DEFAULT value into column "dedup_key"`. The expression argument
    # below is documentation only; alembic owns the real DDL.
    dedup_key = Column(
        Text,
        Computed(
            "COALESCE(contact_phone_hash, contact_email_hash, contact_name_hash)",
            persisted=True,
        ),
        nullable=True,
    )
    is_pipeline_visible = Column(
        Boolean,
        Computed("status IS NOT NULL", persisted=True),
        nullable=True,
    )

    # Assignment & Follow-up Tracking (Feature 1.7)
    assigned_to_user_id = Column(Integer, index=True)  # References users.id in app_db (cross-db)
    next_follow_up_at = Column(DateTime)
    follow_up_notes = Column(Text)

    # Custom Fields (Feature 1.7 - for Phase 3 customization)
    custom_fields = Column(JSONB, default=dict)

    # Manual Entry Tracking (Feature 1.1)
    is_manual_entry = Column(Boolean, default=False)
    created_by_user_id = Column(Integer)  # References users.id in app_db (cross-db)

    # Soft Delete Support (Feature 1.3)
    is_deleted = Column(Boolean, default=False, index=True)
    deleted_at = Column(DateTime)
    deleted_by_user_id = Column(Integer)  # References users.id in app_db (cross-db)

    # Lead Scoring (Feature 1.5)
    lead_score = Column(Integer, default=0, index=True)
    score_breakdown = Column(JSONB, default=dict)  # {"vob_verified": 40, "has_call": 20, ...}
    probability = Column(Numeric(5, 2))  # 0–100 percent likelihood

    # Salesforce-like Fields (Feature 1.7 Extension)
    closer_user_id = Column(Integer, index=True)  # User who closes the deal
    lead_owner_user_id = Column(Integer, index=True)  # User who owns the lead
    # Issue 7 (Flagler 2026-05-28) — Lead Information section user-FK columns.
    # Each gets a partial index via migration 225 for resolveUserName lookups.
    insurance_obtained_by_user_id = Column(Integer)
    pa_completed_by_user_id = Column(Integer)  # Distinct from pa_reviewed_by_user_id (Manager section).
    closer_assist_user_id = Column(Integer)
    finances_disclosed_by_user_id = Column(Integer)
    # Issue 7 — Lead Information text/freeform columns.
    pitch_1 = Column(Text)
    pitch_2 = Column(Text)
    # Issue 7 follow-up (Flagler 2026-06-01) — rep who delivered each pitch.
    # Partial-indexed via migration 228; mirrors closer_user_id pattern.
    pitch_1_by_user_id = Column(Integer)
    pitch_2_by_user_id = Column(Integer)
    inbound_referral_org = Column(String(255))
    comments = Column(Text)  # Section-level free-text comments (distinct from notes table).
    call_note = Column(Text)  # Notes from calls
    chat_id = Column(String(100))  # Chat/conversation ID
    last_activity_at = Column(DateTime)  # Last activity timestamp
    lead_status_flag = Column(String(20), default='none')  # Visual flag: none, red, yellow, green
    disposition = Column(String(100))  # Call/contact disposition
    # Legacy `facility_id` Integer column dropped in migration 217 (it was
    # added speculatively, never populated — 866K NULL rows, zero callers).
    # The new VARCHAR(36) facility_id at the top of this class supersedes it.
    facility_name = Column(String(255))  # Facility name
    referred_by = Column(String(255))  # Referral source person/entity
    referral_source = Column(String(100))  # Referral source category
    hotlist_note = Column(Text)  # Priority lead notes
    is_hotlist = Column(Boolean, default=False)  # Is this a priority lead
    alumni_followup_stage = Column(String(50))  # Alumni follow-up stage
    is_form = Column(Boolean, default=False)  # Was this from a form submission
    form_name = Column(String(255))  # Form name if applicable
    email_opt_in = Column(Boolean, default=False)  # Email opt-in consent

    # Salesforce "Patient Inquiry" new-lead fields (migration 115)
    qualifying_factors = Column(JSONB, default=list, server_default='[]')
    how_did_you_hear = Column(Text)  # Free-text answer, distinct from referral_source
    labels = Column(JSONB, default=list, server_default='[]')  # Bulk "Assign Label" tags

    # =========================================================================
    # PHASE 2: Full Salesforce Parity Fields
    # =========================================================================

    # Patient Information (Extended)
    caller_is_patient = Column(Boolean, default=False)
    patient_gender = Column(String(50))
    patient_dob = Column(Date)
    patient_age = Column(Integer)
    patient_email_opt_in = Column(Boolean, default=False)
    patient_name = Column(String(255))
    # Issue 8 (Flagler 2026-05-28) — Patient Details parity columns.
    preferred_name = Column(String(255))  # Patient's preferred/chosen name.
    is_transgender = Column(Boolean, default=False, server_default=sa.text('false'))
    guest_email = Column(String(255))  # Analog to existing guest_phone when caller != patient.
    time_zone = Column(String(100))  # IANA timezone (e.g. "America/Los_Angeles").
    patient_ssn_encrypted = Column(EncryptedString)  # Patient SSN — distinct from subscriber_ssn_encrypted (insurance subscriber).

    # Emergency Contacts
    ec1_name = Column(String(255))
    ec1_phone = Column(String(50))
    ec1_email = Column(String(255))
    ec1_relationship = Column(String(100))
    ec1_email_opt_in = Column(Boolean, default=True, server_default=sa.text('true'))
    ec2_name = Column(String(255))
    ec2_phone = Column(String(50))
    ec2_email = Column(String(255))
    ec2_relationship = Column(String(100))
    ec2_email_opt_in = Column(Boolean, default=True, server_default=sa.text('true'))

    # Insurance Information
    verify_tx_link = Column(String(500))
    insurance_name = Column(String(255))
    insurance_picklist = Column(String(255))
    plan_type = Column(String(100))  # F6 — added 2026-05-27. Mirrors sec_plan_type for primary insurance.
    insurance_phone = Column(String(50))  # F6 — added 2026-05-27. Insurance provider phone for primary insurance.
    policy_number = Column(String(100))
    group_id = Column(String(100))
    # primary_subscriber was semantically misnamed — its SUBSCRIBER_OPTIONS
    # dropdown stored relationship values (self/spouse/parent/other), not a
    # subscriber NAME. Issue 10 (Flagler 2026-05-28) splits this into the two
    # fields below. primary_subscriber stays as a read-through shim for one
    # release so existing reads don't break; drop once the frontend stops
    # writing to it.
    primary_subscriber = Column(String(100))
    subscriber_name = Column(EncryptedString)  # Issue 10 — encrypted PHI (person name from insurance card).
    subscriber_relationship = Column(String(20))  # Issue 10 — self/spouse/parent/child/other.
    member_id = Column(String(100))  # Issue 10 — member/subscriber ID from insurance card (distinct from policy_number).
    funding_type = Column(String(50))  # Issue 10 — Self-funded/Fully-insured/Government/Marketplace, picklist value.
    subscriber_dob = Column(Date)
    subscriber_employer = Column(String(255))
    # subscriber_ssn_encrypted removed in migration 220 (Epic 13 Phase 2.9c batch 1) — 0 rows, no code refs.

    # Secondary Insurance
    sec_insurance_provider = Column(String(255))
    sec_subscriber_name = Column(String(255))  # TODO Issue 11 follow-up: switch to EncryptedString for PHI parity with subscriber_name
    sec_member_id = Column(String(100))
    sec_group_number = Column(String(100))
    sec_subscriber_employer = Column(String(255))
    # Issue 11 (Flagler 2026-05-28): migration 223 converts sec_subscriber_dob
    # from String(20) → Date for parity with primary subscriber_dob.
    sec_subscriber_dob = Column(Date)
    sec_plan_type = Column(String(100))
    sec_provider_phone = Column(String(50))
    sec_subscriber_relationship = Column(String(100))
    sec_funding_type = Column(String(50))  # Issue 11 — mirrors primary funding_type.
    sec_verify_tx_link = Column(String(500))  # Issue 11 — secondary VerifyTX Info URL.

    # VOB flags — stored in facility_vob_flags JSONB (boolean columns retired, still in DB)
    facility_vob_flags = Column(JSONB, default=dict, server_default='{}')
    facility_admit_alerts = Column(JSONB, default=dict, server_default='{}')

    assessment_status = Column(String(50))

    # Financials
    deductible = Column(Numeric(12, 2))
    deductible_met = Column(Numeric(12, 2))
    deductible_remaining = Column(Numeric(12, 2))
    coinsurance_percent = Column(Numeric(5, 2))
    copay = Column(Numeric(12, 2))
    out_of_pocket_max = Column(Numeric(12, 2))
    oop_met = Column(Numeric(12, 2))
    oop_remaining = Column(Numeric(12, 2))
    funds_collected = Column(Numeric(12, 2))
    financial_notes = Column(Text)

    # HFA / Finance
    total_amount_collected = Column(Numeric(12, 2))
    billing_account_number = Column(String(100))
    amount_collected = Column(Numeric(12, 2))
    date_processed = Column(DateTime)
    type_of_payment = Column(String(50))  # cash, credit_card, insurance, check, wire, other
    processed_by_user_id = Column(Integer)
    additional_funds_collected = Column(Numeric(12, 2))
    hfa_discussed_for_travel = Column(Boolean)
    additional_funds_date = Column(DateTime)
    additional_funds_by_user_id = Column(Integer)
    cost_hfa_travel = Column(Numeric(12, 2))

    # Travel Information
    travel_type = Column(String(50))  # Pick-Up, Drop-Off
    airport_location = Column(String(255))
    departure_datetime = Column(DateTime)
    arrival_datetime = Column(DateTime)
    airline_flight = Column(String(255))
    flight_route = Column(String(500))
    appearance_description = Column(Text)
    travel_notes = Column(Text)
    flight_cost = Column(Numeric(12, 2))
    airline_name = Column(String(100))
    flight_number = Column(String(50))
    flight_confirmation = Column(String(100))
    arrival_city_state = Column(String(255))
    departure_city_state = Column(String(255))
    guest_phone = Column(String(50))
    travel_description = Column(Text)
    website_booked_on = Column(String(255))
    travel_close_date = Column(DateTime)
    confirmation_number = Column(String(100))
    ct_paid_for_travel = Column(Boolean)
    booked_date = Column(DateTime)
    travel_cost = Column(Numeric(12, 2))
    promissory_note = Column(Text)
    travel_admit_alert = Column(Boolean)

    # Admit Alert
    first_name_last_initial = Column(String(100))
    admit_alert_facility = Column(String(255))  # Specific facility for handoff
    date_of_commitment = Column(DateTime)  # DOC
    projected_admit_datetime = Column(DateTime)
    projected_loc = Column(String(100))  # Projected Length of Care
    committed_length_of_stay = Column(String(100))  # Committed LOS
    projected_discharge_plan = Column(String(100))
    discussed_treatment_plan = Column(String(255))
    how_pt_remaining_insured = Column(String(100))
    needs_fmla_cobra = Column(String(50))
    special_notes = Column(Text)

    # Clinical Info
    substance_usage = Column(String(255))
    prior_treatment = Column(Text)
    medical_issues = Column(Text)
    psych_issues = Column(Text)
    current_medications = Column(Text)
    current_legal_issues = Column(Text)

    # Admit alert flags — stored in facility_admit_alerts JSONB (boolean columns retired, still in DB)

    # Refer Out / INN Transfer
    refer_out_insurance_type = Column(String(100))
    willing_to_travel = Column(String(20))  # yes, no, unknown
    sa_or_mh = Column(String(20))  # sa, mh, both
    desired_loc = Column(String(100))  # Desired Level of Care
    transferred_to = Column(String(255))
    refer_out_note = Column(Text)
    is_refer_out = Column(Boolean)

    # Outbound Referral Detail
    outbound_referral_org = Column(String(255))
    outbound_representative = Column(String(255))
    outbound_referral_contact = Column(String(255))
    referred_to_contact_id = Column(
        String(36),
        ForeignKey('crm_contacts.id', ondelete='SET NULL'),
        nullable=True,
        index=True,
    )
    step_down_referral_status = Column(String(50))
    discharge_date = Column(DateTime)
    discharge_location = Column(String(255))
    discharge_type = Column(String(50))
    alumni_discharge_notes = Column(Text)

    # Business Development (legacy)
    reason_for_refer_out = Column(Text)
    referred_to = Column(String(255))
    facility_buckets = Column(String(500))
    did_pt_admit = Column(Boolean)

    # Marketing Data / UTM Tracking
    marketing_phone = Column(String(50))
    conversion_time = Column(DateTime)
    utm_source = Column(String(255))
    utm_medium = Column(String(255))
    utm_campaign = Column(String(255))
    campid = Column(String(100))
    adgid = Column(String(100))
    utm_term = Column(String(255))
    utm_content = Column(String(255))

    # Click IDs
    gbraid = Column(String(255))
    wbraid = Column(String(255))
    facebook_lead_id = Column(String(255))
    facebook_click_id = Column(String(255))

    # Call Tracking
    missed_call = Column(Boolean, default=False)
    last_missed_call_datetime = Column(DateTime)
    landing_url_ctm = Column(Text)
    meta_chat_url = Column(Text)

    # Additional Information
    ctm_call_id = Column(String(100))

    # Search Term Attribution (CTM call sync pipeline)
    # DB column is 'searchterm' (no underscore) - map explicitly
    search_term = Column('searchterm', String(500), index=True)

    # System Information
    company = Column(String(255))
    lead_record_type = Column(String(100))
    ad_campaign_name = Column(String(255))
    ad_group_assignment = Column(String(255))
    last_modified_by_user_id = Column(Integer)
    last_modified_at = Column(DateTime)

    # RAG/Embedding Support (Phase 2 Feature)
    call_note_embedding = Column(Vector(1536), nullable=True, server_default=sa.text("NULL"))  # OpenAI text-embedding-3-small — server_default prevents insertmanyvalues TEXT cast
    embedding_generated_at = Column(DateTime, nullable=True)  # When embedding was generated
    embedding_model = Column(String(50), default='text-embedding-3-small', nullable=True)  # Model used

    __table_args__ = (
        Index('ix_crm_active_status', 'is_deleted', 'status'),
        Index('ix_crm_contact_phone', 'contact_phone'),
        Index('ix_crm_contact_email', 'contact_email'),
        Index('ix_crm_lead_created_at', 'lead_created_at'),  # Performance: analytics queries
        Index('ix_crm_embedding_generated', 'embedding_generated_at'),  # Track embedding freshness
        Index('ix_crm_org_lead_created', 'organization_id', 'lead_created_at'),  # KPI trend queries
        Index('ix_crm_org_campaign_lead_created', 'organization_id', 'campaign_id', 'lead_created_at'),  # Campaign-filtered KPIs
    )


def _sync_crm_enhancement_search_columns(_mapper, _connection, target):
    """Keep ``contact_name_search`` aligned with ``contact_name``.

    ``contact_name`` is stored as ``EncryptedString`` so we can't run
    ``ilike`` against it. ``contact_name_search`` is a non-encrypted,
    lowercased projection used by the Prospects search endpoint (see
    ``app/routes/crm/prospects.py``). The hash column ``contact_name_hash``
    handles exact-match lookups; this column handles substring search.
    Driven from this listener instead of route-level code so that EVERY
    write path stays consistent — including bulk imports, Celery jobs,
    and admin scripts that bypass the route layer.
    """
    name = target.contact_name
    if name is None:
        target.contact_name_search = None
    else:
        # Coerce to str + lowercase + trim. Truncate to the column length
        # cap so an oversized contact_name doesn't blow up the insert.
        normalized = str(name).strip().lower()
        target.contact_name_search = normalized[:255] if normalized else None


event.listen(CRMEnhancement, "before_insert", _sync_crm_enhancement_search_columns)
event.listen(CRMEnhancement, "before_update", _sync_crm_enhancement_search_columns)


class CallLevelData(Base):
    __tablename__ = "call_level_data"

    gclid = Column(String, index=True)
    # Composite PK (organization_id, call_id) — migration 217. Same source call_id
    # can exist under multiple tenants when cross-tenant CTM transfer is enabled.
    call_id = Column(BigInteger, primary_key=True, autoincrement=False, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), primary_key=True, nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    # Set on transferred rows — points at the source ClearPath call_id. NULL for native rows.
    source_call_id = Column(BigInteger, nullable=True, index=True)
    # Facility is derived at read time from tracking_number → organization_ctm_tracking_numbers.facility_id
    # (Epic 12 Phase 4 rearchitect). No stored facility_id column.
    caller_phone = Column(EncryptedString)
    caller_phone_hash = Column(String(64), nullable=True)
    call_datetime = Column(DateTime, index=True)
    call_duration_seconds = Column(Integer)
    transcript = Column(EncryptedString)  # May contain PHI
    call_outcome = Column(String)
    caller_age = Column(Integer)
    caller_gender = Column(String)
    city = Column(EncryptedString)
    state = Column(String)  # NOT encrypted (needed for geo aggregations)
    zip_code = Column(EncryptedString)
    campaign_id = Column(BigInteger, index=True)
    ad_group_id = Column(BigInteger, index=True)
    keyword = Column(String)
    landing_page_url = Column(String)
    # DB column is 'searchterm' (no underscore) - map explicitly
    search_term = Column('searchterm', String, index=True)
    ctm_call_id = Column(String, index=True)
    direction = Column(String)  # 'inbound', 'outbound', 'msg_inbound', 'msg_outbound', 'form', etc.
    utm_source = Column(String)
    utm_medium = Column(String)
    utm_campaign = Column(String)
    # CTM metadata columns (exist in DB via CPTS sync, no migration needed)
    tracking_number = Column(String)
    tracking_source = Column(String)
    source = Column(String)
    ctm_account_id = Column(String(50))
    call_status = Column(String(50))
    fbclid = Column(String(255))
    msclkid = Column(String(255))
    likelihood = Column(Integer)
    ring_time = Column(Integer)
    talk_time = Column(Integer)
    is_first_call = Column(Boolean)
    recording_url = Column(String)
    agent_id = Column(String)
    agent_name = Column(String)
    meta_lead_id = Column(String)
    ga_source = Column(String)
    ga_medium = Column(String)
    ga_campaign = Column(String)
    referrer = Column(String)

    __table_args__ = (
        Index('ix_call_org_campaign_datetime', 'organization_id', 'campaign_id', 'call_datetime'),  # Call analytics
        Index('ix_call_org_state', 'organization_id', 'state'),  # Geographic aggregations
        Index('ix_call_org_dir_datetime', 'organization_id', 'direction', 'call_datetime'),  # CTM dashboard base filter
        Index('ix_call_org_agent_datetime', 'organization_id', 'agent_name', 'call_datetime'),  # Agent wait time + profile
        Index('ix_call_org_source', 'organization_id', 'source'),  # Client scoping LIKE filter
    )


class ConversionAction(Base):
    """Tracks Google Ads conversion actions"""
    __tablename__ = "conversion_actions"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    customer_id = Column(BigInteger, index=True)
    campaign_id = Column(BigInteger, nullable=True, index=True)
    conversion_action_id = Column(BigInteger, index=True)
    conversion_action_name = Column(String, index=True)
    conversion_action_category = Column(String, index=True)
    conversion_action_type = Column(String)
    conversion_action_origin = Column(String)
    primary_for_goal = Column(Boolean)
    counting_type = Column(String)
    attribution_model = Column(String)
    all_conversions = Column(Double)
    all_conversions_value = Column(Double)
    date = Column(DateTime, index=True)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    __table_args__ = (
        Index('idx_conversion_action_date', 'conversion_action_id', 'date'),
        Index('idx_conversion_action_name', 'conversion_action_name', 'date'),
        Index('idx_conversion_category', 'conversion_action_category', 'date'),
    )


class GoogleAdsCampaign(Base):
    __tablename__ = 'google_ads_campaigns'

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, index=True)
    customer_id = Column(BigInteger, nullable=False, index=True)
    campaign_id = Column(BigInteger, nullable=False, index=True)
    campaign_name = Column(String(500), nullable=True)
    campaign_status = Column(String(50), nullable=True)
    serving_status = Column(String(50), nullable=True)
    advertising_channel_type = Column(String(100), nullable=True)
    bidding_strategy_type = Column(String(100), nullable=True)
    campaign_budget_amount_micros = Column(BigInteger, nullable=True)
    campaign_budget_type = Column(String(50), nullable=True)
    start_date = Column(String(20), nullable=True)
    end_date = Column(String(20), nullable=True)
    campaign_resource_name = Column(String(500), nullable=True)
    target_roas = Column(Double, nullable=True)
    optimization_score = Column(Double, nullable=True)
    tracking_url_template = Column(Text, nullable=True)
    final_url_suffix = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint('organization_id', 'customer_id', 'campaign_id', name='uq_google_ads_campaigns_org_cust_camp'),
    )


class CampaignPerformance(Base):
    __tablename__ = 'campaign_performance'

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    # Facility is derived at read time from customer_id / campaign_id via
    # organization_google_ads_accounts + facility_campaign_overrides
    # (Epic 12 Phase 4 rearchitect). No stored facility_id column.
    customer_id = Column(BigInteger, index=True)
    campaign_id = Column(BigInteger, index=True)
    campaign_name = Column(String)
    campaign_status = Column(String, index=True)
    campaign_type = Column(String)
    campaign_budget_amount = Column(BigInteger)
    campaign_budget_name = Column(String)
    campaign_budget_type = Column(String)
    optimization_score = Column(Double)
    bidding_strategy_type = Column(String)
    clicks = Column(BigInteger)
    impressions = Column(BigInteger)
    interactions = Column(BigInteger)
    interaction_rate = Column(Double)
    cost_micros = Column(BigInteger)
    average_cpm = Column(Double)
    average_cpc = Column(Double)
    average_cost = Column(Double)
    average_cpv = Column(Double)
    conversions = Column(Double)
    conversion_value = Column(Double)
    conversion_rate = Column(Double)
    conversions_from_interactions_rate = Column(Double)
    cost_per_conversion = Column(Double)
    value_per_conversion = Column(Double)
    roas = Column(Double)
    engagement_rate = Column(Double)
    engagements = Column(BigInteger)
    search_impression_share = Column(Double)
    search_top_impression_share = Column(Double)
    search_absolute_top_impression_share = Column(Double)
    top_impression_percentage = Column(Double)
    absolute_top_impression_percentage = Column(Double)
    click_through_rate = Column(Double)
    date = Column(DateTime, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        Index('ix_campaign_perf_customer_date', 'customer_id', 'date'),
        Index('ix_campaign_perf_campaign_date', 'campaign_id', 'date'),
        Index('ix_campaign_perf_type_date', 'campaign_type', 'date'),
        Index('ix_camp_perf_org_date', 'organization_id', 'date'),
    )


class KeywordPerformance(Base):
    __tablename__ = "keyword_performance"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    customer_id = Column(String, index=True)
    campaign_id = Column(BigInteger, index=True)
    campaign_name = Column(String)
    ad_group_id = Column(BigInteger, index=True)
    ad_group_name = Column(String)
    keyword_text = Column(String, index=True)
    match_type = Column(String, index=True)
    keyword_status = Column(String)
    quality_score = Column(Integer)
    creative_quality_score = Column(String)
    post_click_quality_score = Column(String)
    search_predicted_ctr = Column(String)
    max_cpc_bid_micros = Column(BigInteger)
    first_page_cpc_micros = Column(BigInteger)
    top_of_page_cpc_micros = Column(BigInteger)
    clicks = Column(Integer)
    impressions = Column(Integer)
    click_through_rate = Column(Double)
    average_cost_per_click = Column(Double)
    cost_micros = Column(BigInteger)
    conversions = Column(Double)
    conversions_from_interactions_rate = Column(Double)
    cost_per_conversion = Column(Double)
    conversion_value = Column(Double)
    search_impression_share = Column(Double)
    search_top_impression_share = Column(Double)
    search_absolute_top_impression_share = Column(Double)
    top_impression_percentage = Column(Double)
    absolute_top_impression_percentage = Column(Double)
    date = Column(DateTime, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        Index('ix_keyword_perf_customer_date', 'customer_id', 'date'),
        Index('ix_keyword_perf_campaign_date', 'campaign_id', 'date'),
        Index('ix_keyword_perf_quality', 'quality_score', 'date'),
        Index('ix_keyword_perf_text_customer', 'keyword_text', 'customer_id'),
        Index('ix_keyword_perf_org_date', 'organization_id', 'date'),
    )


class Project(Base):
    """User-owned folder that groups chat conversations. Optional free-text
    context_instructions is applied to every thread in the project (prepended
    to the system prompt at stream time)."""
    __tablename__ = "projects"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    color = Column(String(20), nullable=True)
    icon = Column(String(50), nullable=True)
    context_instructions = Column(Text, nullable=True)
    is_archived = Column(Boolean, default=False, index=True)
    sort_order = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    conversations = relationship("Conversation", back_populates="project")
    pinned_artifacts = relationship("PinnedArtifact", back_populates="project", cascade="all, delete-orphan")
    # Phase 4 Track B — rolling project memory + recurring topics. One-to-one,
    # CASCADE-deleted with the project. Worker writes; chat reads.
    memory = relationship(
        "ProjectMemory",
        back_populates="project",
        uselist=False,
        cascade="all, delete-orphan",
    )
    # Phase 7 — templates scoped to this project. Project deletion sets
    # template.project_id to NULL (template survives, becomes user-global).
    templates = relationship("Template", back_populates="project")

    __table_args__ = (
        Index('ix_project_org_user_archived', 'organization_id', 'user_id', 'is_archived'),
    )


class Conversation(Base):
    """Stores chat conversation sessions"""
    __tablename__ = "conversations"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    project_id = Column(Integer, ForeignKey('projects.id', ondelete='SET NULL'), nullable=True, index=True)
    title = Column(String(500), nullable=False)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    is_pinned = Column(Boolean, default=False, index=True)
    is_archived = Column(Boolean, default=False, index=True)
    tags = Column(JSONB, default=list)  # Array of tags for categorization
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    user = relationship("User", back_populates="conversations")
    project = relationship("Project", back_populates="conversations")
    messages = relationship("Message", back_populates="conversation", cascade="all, delete-orphan")
    # Phase 10 — token-based public share links for messages in this thread.
    # Cascade-deleted with the conversation.
    share_links = relationship("AnalysisShareLink", back_populates="conversation", cascade="all, delete-orphan")

    __table_args__ = (
        Index('ix_conversation_user_created', 'user_id', 'created_at'),
        Index('ix_conversation_pinned_created', 'is_pinned', 'created_at'),
        Index('ix_conversation_project_created', 'project_id', 'created_at'),
    )


class PinnedArtifact(Base):
    """A response block (kpi/table/chart/recommendations/data_summary/headline)
    pinned to a project. Payload is the structured block data; provenance stores
    the originating tool call so refresh can re-run it."""
    __tablename__ = "pinned_artifacts"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    project_id = Column(Integer, ForeignKey('projects.id', ondelete='CASCADE'), nullable=False, index=True)
    source_message_id = Column(Integer, ForeignKey('messages.id', ondelete='SET NULL'), nullable=True)
    source_conversation_id = Column(Integer, ForeignKey('conversations.id', ondelete='SET NULL'), nullable=True)
    artifact_type = Column(String(30), nullable=False)  # kpi|table|chart|recommendations|data_summary|headline
    title = Column(String(255), nullable=False)
    subtitle = Column(String(500), nullable=True)
    payload = Column(JSONB, nullable=False)
    provenance = Column(JSONB, nullable=True)  # {tool_name, tool_input} for refresh
    pinned_by_user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    project = relationship("Project", back_populates="pinned_artifacts")

    __table_args__ = (
        Index('ix_pinned_artifact_project_type_created', 'project_id', 'artifact_type', 'created_at'),
    )


class ProjectMemory(Base):
    """Phase 4 Track B — rolling per-project memory.

    One row per project (UNIQUE(project_id)). The
    ``refresh_project_memory`` worker (``app.workers.project_memory_tasks``)
    runs nightly per project that has new activity since
    ``last_summarized_at`` and updates:

      - ``rolling_summary``      Sonnet 4.6 paragraph distilling the
                                 project's recent activity.
      - ``recurring_topics``     JSONB list — one entry per cluster
                                 surfaced by ``find_semantic_clusters``
                                 over ``messages.embedding`` for this
                                 project's threads. Each entry carries
                                 ``{topic, last_seen, mention_count,
                                 thread_ids, days_active}``.
      - ``last_summarized_at`` / ``last_summarized_message_id``
                                 watermark used by the worker for
                                 idempotency (skip when no new activity).

    Read by:
      - ``analyst_api._build_project_memory_section`` (system-prompt
        addendum — top of every chat turn in a project's threads).
      - Track C's ``/projects/{id}/knowledge-panel`` endpoint (frontend
        right rail).
    """
    __tablename__ = "project_memory"

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    project_id = Column(
        Integer,
        ForeignKey('projects.id', ondelete='CASCADE'),
        nullable=False,
        unique=True,
        index=True,
    )
    organization_id = Column(String(36), nullable=False)
    rolling_summary = Column(Text, nullable=True)
    # JSONB array of {topic, last_seen, mention_count, thread_ids, days_active}.
    # Default at the column level so SQLite tests get an empty list back too.
    recurring_topics = Column(JSONB, nullable=True, default=list)
    last_summarized_at = Column(DateTime(timezone=True), nullable=True)
    last_summarized_message_id = Column(
        Integer,
        ForeignKey('messages.id', ondelete='SET NULL'),
        nullable=True,
    )
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    project = relationship("Project", back_populates="memory")


class Message(Base):
    """Stores individual messages within conversations"""
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    conversation_id = Column(Integer, ForeignKey('conversations.id', ondelete='CASCADE'), nullable=False, index=True)
    role = Column(String(20), nullable=False)  # 'user' or 'assistant'
    content = Column(Text, nullable=False)
    data_summary = Column(JSONB, nullable=True)  # Stores the data_summary from AI responses
    recommendations = Column(JSONB, nullable=True)  # Stores recommendations given in this message
    # Phase 1 trust metadata — written by Track C (time_window from the
    # resolved date range echo) and Track B (methodology_callouts from the
    # rules engine). Both nullable; frontend tolerates missing values.
    time_window = Column(JSONB, nullable=True)  # {"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}
    methodology_callouts = Column(JSONB, nullable=True)  # list of MethodologyCallout dicts
    confidence_reasoning = Column(JSONB, nullable=True)  # per-block-id reasoning strings
    # Phase 3 — full-text search vector maintained by Postgres trigger
    # `messages_search_vector_trigger`. Indexed via GIN; backed by
    # alembic 180_add_message_search_index.
    search_vector = Column(TSVECTOR, nullable=True)
    # Phase 4 Track A — thread-memory substrate. One embedding per Q-A
    # pair (user message + assistant summary, concatenated) so semantic
    # recall across project threads works without per-message vectors.
    # `summary` is the Haiku-generated ~1-sentence distillation of the
    # assistant turn, used as fallback content when conversation_budget
    # replaces older messages with their summary. All three are nullable;
    # the thread_memory_tasks worker backfills async on a debounced
    # schedule (5min after the last message in a thread).
    embedding = Column(Vector(1536), nullable=True)
    summary = Column(Text, nullable=True)
    summary_generated_at = Column(DateTime(timezone=True), nullable=True)
    error = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    # Relationship to conversation
    conversation = relationship("Conversation", back_populates="messages")
    # Phase 7 — per-user durable commentary. Cascade so a deleted message takes
    # its notes with it.
    notes = relationship("MessageNote", back_populates="message", cascade="all, delete-orphan")
    # Phase 10 — token-based public share links for THIS assistant message.
    # Cascade so a deleted message takes its share links with it (the public
    # route would 404 anyway; clean up the rows for hygiene).
    share_links = relationship("AnalysisShareLink", back_populates="message", cascade="all, delete-orphan")

    __table_args__ = (
        Index('ix_message_conversation_created', 'conversation_id', 'created_at'),
        Index('ix_message_role', 'role', 'created_at'),
    )


class LLMTokenUsage(Base):
    """
    Tracks Anthropic API token usage for cost monitoring and analytics.

    Stores token counts, calculated costs (in cents), and contextual metadata
    for all Claude API calls across the platform.
    """
    __tablename__ = "llm_token_usage"

    # Primary key - BigInteger like UserActivity for high-volume tracking
    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)

    # User/Conversation linkage (all optional - not all calls have conversation context)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=True, index=True)
    conversation_id = Column(Integer, ForeignKey('conversations.id', ondelete='CASCADE'), nullable=True, index=True)
    message_id = Column(Integer, ForeignKey('messages.id', ondelete='CASCADE'), nullable=True, index=True)

    # API call details
    endpoint = Column(String(255), nullable=False, index=True)  # e.g., "/meta-analyst/insights"
    model = Column(String(100), nullable=False)  # e.g., "claude-sonnet-4-6"
    call_type = Column(String(20), nullable=False)  # 'streaming' or 'non_streaming'

    # Token usage (from Anthropic response.usage)
    input_tokens = Column(Integer, nullable=False)
    output_tokens = Column(Integer, nullable=False)
    total_tokens = Column(Integer, nullable=False)

    # Cost calculation (stored in CENTS to avoid floating-point errors)
    input_cost_cents = Column(Integer, nullable=False)
    output_cost_cents = Column(Integer, nullable=False)
    total_cost_cents = Column(Integer, nullable=False)

    # Pricing snapshot (cents per million tokens - for historical accuracy)
    input_price_per_mtok_cents = Column(Integer, nullable=False)
    output_price_per_mtok_cents = Column(Integer, nullable=False)

    # Request metadata
    request_type = Column(String(50), nullable=True)  # e.g., 'meta_insight', 'creative_analysis'
    extra_data = Column(JSONB, nullable=True)  # campaign_ids, account_ids, days, etc.

    # Performance
    response_time_ms = Column(Integer, nullable=True)

    # Error tracking
    error = Column(Boolean, default=False)
    error_message = Column(Text, nullable=True)

    # Timestamp
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False, index=True)

    # Composite indexes for analytics queries
    __table_args__ = (
        Index('ix_llm_token_usage_user_created', 'user_id', 'created_at'),
        Index('ix_llm_token_usage_endpoint_created', 'endpoint', 'created_at'),
        Index('ix_llm_token_usage_model_created', 'model', 'created_at'),
        Index('ix_llm_token_usage_conversation', 'conversation_id', 'created_at'),
        Index('ix_llm_token_usage_request_type', 'request_type', 'created_at'),
    )


class ParserAccuracyLog(Base):
    """
    Tracks SmartQueryParser parse events for accuracy measurement over time.

    Every call to SmartQueryParser.parse() logs a row here. When a user sends
    a clarification response to a previous ambiguous parse, correction_received
    is updated to True on the original row, enabling true accuracy calculation.

    Accuracy formula:
        accurate = parse_method='claude' AND confidence >= 0.75 AND NOT correction_received
        accuracy_rate = accurate / total (rolling window)
    """
    __tablename__ = "parser_accuracy_logs"

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)

    # Unique ID returned to the frontend so clarification responses can link back
    parse_log_id = Column(String(36), nullable=False, unique=True, index=True)

    # Who made the request
    user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=True, index=True)

    # What was parsed
    raw_query = Column(Text, nullable=False)
    platform = Column(String(20), nullable=False)  # 'meta' or 'google'

    # Parse outcome
    parse_method = Column(String(20), nullable=False)  # 'claude', 'timeout', 'error', 'parse_error'
    confidence = Column(Float, nullable=False)
    ambiguity = Column(String(30), nullable=True)   # 'facility', 'date', 'metric', 'intent', etc.
    intent = Column(String(30), nullable=True)       # 'performance', 'comparison', etc.

    # Resolution quality
    facilities_count = Column(Integer, nullable=False, default=0)   # facilities Claude identified
    accounts_matched = Column(Integer, nullable=False, default=0)   # accounts successfully resolved
    needs_clarification = Column(Boolean, nullable=False, default=False)

    # Performance
    response_time_ms = Column(Integer, nullable=True)

    # Correction signal — set True when user sends clarification_response referencing this parse
    correction_received = Column(Boolean, nullable=False, default=False)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)

    __table_args__ = (
        Index('ix_parser_accuracy_user_created', 'user_id', 'created_at'),
        Index('ix_parser_accuracy_org_created', 'organization_id', 'created_at'),
        Index('ix_parser_accuracy_method_created', 'parse_method', 'created_at'),
        Index('ix_parser_accuracy_platform_created', 'platform', 'created_at'),
    )


class UserEmailPreference(Base):
    """Stores user email addresses for notifications"""
    __tablename__ = "user_email_preferences"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    email = Column(String(255), nullable=False)
    is_primary = Column(Boolean, default=False)
    is_verified = Column(Boolean, default=False)
    verification_token = Column(String(100), nullable=True)
    email_notifications_enabled = Column(Boolean, default=True)
    campaign_alerts_enabled = Column(Boolean, default=True)
    weekly_digest_enabled = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        Index('ix_email_pref_user_primary', 'user_id', 'is_primary'),
    )


class UserPreferences(Base):
    """One-row-per-user preferences (sync across devices).

    Phase-2 fields (locale, reduced_motion, default_date_range, auto_refresh,
    export_format) are wired to UI today. Phase-3 fields (digest_frequency,
    quiet_hours, muted_notification_types) are stored write-only here and
    consumed by the Notifications work in Phase 3. Phase-6 fields
    (anomaly_*) gate the proactive anomaly detector's per-user volume.
    """
    __tablename__ = "user_preferences"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'),
                     nullable=False, unique=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'),
                             nullable=False,
                             server_default='00000000-0000-4000-a000-000000000001',
                             index=True)

    locale = Column(String(10), nullable=False, server_default='en-US')
    reduced_motion = Column(Boolean, nullable=False, server_default=sa.text('false'))
    default_date_range = Column(String(10), nullable=False, server_default='30')
    auto_refresh = Column(Boolean, nullable=False, server_default=sa.text('false'))
    export_format = Column(String(10), nullable=False, server_default='csv')

    digest_frequency = Column(String(10), nullable=False, server_default='weekly')
    quiet_hours = Column(JSONB, nullable=True)
    muted_notification_types = Column(JSONB, nullable=False, server_default='[]')

    # Phase 6 — anomaly notification gating (migration 161).
    # sensitivity maps to z-score threshold inside the detector
    # (low=3.0 / medium=2.5 / high=2.0). min_confidence is the floor on
    # `min(z/3.0, 1.0) * band_severity_weight`. enabled is the master switch.
    anomaly_sensitivity = Column(String(10), nullable=False, server_default='medium')
    anomaly_min_confidence = Column(Float, nullable=False, server_default=sa.text('0.6'))
    anomaly_notifications_enabled = Column(Boolean, nullable=False, server_default=sa.text('true'))

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow,
                        onupdate=datetime.utcnow, nullable=False)


class CampaignAlert(Base):
    """Stores campaign alert rules and thresholds"""
    __tablename__ = "campaign_alerts"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    campaign_id = Column(BigInteger, nullable=True, index=True)  # Null = all campaigns
    campaign_name = Column(String, nullable=True)
    alert_type = Column(String(50), nullable=False, index=True)  # 'cost', 'conversions', 'ctr', 'roas', etc.
    threshold_value = Column(Double, nullable=False)
    comparison_operator = Column(String(10), nullable=False)  # '>', '<', '>=', '<=', '='
    is_active = Column(Boolean, default=True, index=True)
    notification_method = Column(String(20), default='both')  # 'email', 'in_app', 'both'
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        Index('ix_alert_user_active', 'user_id', 'is_active'),
        Index('ix_alert_campaign_type', 'campaign_id', 'alert_type'),
    )


class Notification(Base):
    """Stores in-app notifications for users"""
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    title = Column(String(255), nullable=False)
    message = Column(Text, nullable=False)
    notification_type = Column(String(50), nullable=False, index=True)  # 'campaign_alert', 'system', 'info'
    severity = Column(String(20), default='info')  # 'info', 'warning', 'critical'
    is_read = Column(Boolean, default=False, index=True)
    related_campaign_id = Column(BigInteger, nullable=True, index=True)
    related_alert_id = Column(Integer, ForeignKey('campaign_alerts.id', ondelete='SET NULL'), nullable=True)
    extra_data = Column(JSONB, nullable=True)  # Additional data like metric values, comparisons (renamed from metadata to avoid conflict)
    # Epic 12 Phase D — facility attribution for anomaly notifications. NULL =
    # not facility-attributable (org-level notification) or legacy row written
    # before this column existed. The anomaly detector stamps this by resolving
    # the alert's campaign/account to a facility; Pulse filters /anomalies by it.
    facility_id = Column(String(36), ForeignKey('facilities.id', ondelete='SET NULL'), nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    read_at = Column(DateTime, nullable=True)

    __table_args__ = (
        Index('ix_notification_user_read', 'user_id', 'is_read', 'created_at'),
        Index('ix_notification_type_created', 'notification_type', 'created_at'),
    )


# ---------------------------------------------------------------------------
# Phase 7 — Workflow multipliers (templates, schedules, runs, notes)
# ---------------------------------------------------------------------------
# Four tables back the proactive analyst workflow surface:
#   - Template          → reusable saved analysis (parameterized seed prompt)
#   - TemplateSchedule  → per-template cron firing in the user's TZ
#   - TemplateRun       → durable history of every firing (scheduled or run-now)
#   - MessageNote       → per-user durable commentary on assistant messages
#
# Backed by alembic 185_phase7_workflow_multipliers. Notification.notification_type
# gains a new value 'template_run_complete' (no schema change — column is
# String(50) and free-form, by convention).


# Phase 7 Template cadence values; mirror VARCHAR(20) cadence column.
TEMPLATE_SCHEDULE_CADENCES = ('daily', 'weekly', 'monthly', 'custom')

# Phase 7 TemplateRun status values; mirror VARCHAR(20) status column.
TEMPLATE_RUN_STATUSES = ('queued', 'running', 'succeeded', 'failed', 'empty')


class Template(Base):
    """A saved analyst thread that can be re-run on demand against fresh data.

    Templates are reusable PROMPTS, not frozen RESPONSES — replay re-invokes the
    analyst with current tools so the numbers are always fresh. The `seed_message`
    is the user's original question with placeholders substituted at run time
    (see `app/llm/template_substitution.py` whitelist: `{{date_range}}`,
    `{{previous_period}}`, `{{project_name}}`, `{{user_first_name}}`).

    Owner-scoped in v1 (no org-wide sharing). The optional `frozen_block_kinds`
    list is woven into the system prompt to softly enforce "this template
    always emits KPI + Trend + Recommendations."
    """
    __tablename__ = "templates"

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    owner_user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    project_id = Column(Integer, ForeignKey('projects.id', ondelete='SET NULL'), nullable=True, index=True)

    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    seed_message = Column(Text, nullable=False)
    system_prompt_addendum = Column(Text, nullable=True)
    default_params = Column(JSONB, nullable=False, server_default=sa.text("'{}'::jsonb"))
    frozen_block_kinds = Column(JSONB, nullable=True)  # list[str] | null

    # Provenance — the conversation/message this template was saved from.
    source_conversation_id = Column(Integer, ForeignKey('conversations.id', ondelete='SET NULL'), nullable=True)
    source_message_id = Column(Integer, ForeignKey('messages.id', ondelete='SET NULL'), nullable=True)

    created_at = Column(DateTime(timezone=True), nullable=False, server_default=sa.text('now()'))
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=sa.text('now()'))
    archived_at = Column(DateTime(timezone=True), nullable=True)

    owner = relationship('User', back_populates='templates')
    project = relationship('Project', back_populates='templates')
    schedules = relationship('TemplateSchedule', back_populates='template', cascade='all, delete-orphan')
    runs = relationship('TemplateRun', back_populates='template', cascade='all, delete-orphan')

    __table_args__ = (
        Index('ix_templates_owner_active', 'owner_user_id', 'archived_at',
              postgresql_where=sa.text('archived_at IS NULL')),
        Index('ix_templates_project_active', 'project_id', 'archived_at',
              postgresql_where=sa.text('archived_at IS NULL AND project_id IS NOT NULL')),
    )


class TemplateSchedule(Base):
    """Per-template cron firing owned by the user.

    The minute-tick worker (`app.workers.template_scheduler_tasks.tick_template_schedules`)
    selects rows with `enabled=true AND next_run_at <= now()` (UTC, partial-
    index-backed), enqueues per-row `run_template`, and advances `next_run_at`
    using the user's TZ. Quiet-hours suppression reuses the Phase 6 anomaly
    worker's `_is_in_quiet_hours` and `_next_business_hour` helpers.

    `delivery_channels` JSONB is `["app"]` (default) or `["app","email"]`.
    Email is stubbed in v1 — the schedule editor renders it disabled.
    """
    __tablename__ = "template_schedules"

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    template_id = Column(BigInteger, ForeignKey('templates.id', ondelete='CASCADE'), nullable=False, index=True)
    owner_user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)

    cadence = Column(String(20), nullable=False)  # daily | weekly | monthly | custom
    at_local_time = Column(Time, nullable=False)
    weekday = Column(SmallInteger, nullable=True)        # weekly only — 0=Mon..6=Sun
    day_of_month = Column(SmallInteger, nullable=True)   # monthly only — 1..28 (29-31 collapse)
    cron_expr = Column(Text, nullable=True)              # custom only — 5-field cron
    delivery_channels = Column(JSONB, nullable=False, server_default=sa.text("'[\"app\"]'::jsonb"))

    enabled = Column(Boolean, nullable=False, server_default=sa.text('true'))
    next_run_at = Column(DateTime(timezone=True), nullable=False)
    last_run_at = Column(DateTime(timezone=True), nullable=True)
    last_run_status = Column(String(20), nullable=True)

    created_at = Column(DateTime(timezone=True), nullable=False, server_default=sa.text('now()'))
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=sa.text('now()'))

    template = relationship('Template', back_populates='schedules')
    runs = relationship('TemplateRun', back_populates='schedule')

    __table_args__ = (
        Index('ix_template_schedules_due', 'next_run_at',
              postgresql_where=sa.text('enabled = true')),
    )


class TemplateRun(Base):
    """Durable history of every template firing (scheduled OR run-now).

    `result_blocks` stores the structured block array the analyst emitted as
    JSON, so the run-detail UI can re-render without re-invoking tools. The
    follow-up grounding flow reads this row via `_build_template_run_grounding_section`
    when a new analyst chat carries `context_template_run_id=N`.

    `tool_call_log` makes "the run failed at 8 AM" debuggable from the admin
    UI without rerunning the analyst.

    A `Notification` row with `notification_type='template_run_complete'` and
    `extra_data={'template_run_id': id, ...}` references this row.
    """
    __tablename__ = "template_runs"

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    template_id = Column(BigInteger, ForeignKey('templates.id', ondelete='CASCADE'), nullable=False, index=True)
    owner_user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    schedule_id = Column(BigInteger, ForeignKey('template_schedules.id', ondelete='SET NULL'), nullable=True)

    scheduled_at = Column(DateTime(timezone=True), nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)

    seed_question = Column(Text, nullable=False)
    result_blocks = Column(JSONB, nullable=True)
    result_text = Column(Text, nullable=True)
    tool_call_log = Column(JSONB, nullable=True)
    error_message = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, server_default='queued')

    created_at = Column(DateTime(timezone=True), nullable=False, server_default=sa.text('now()'))
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=sa.text('now()'))

    template = relationship('Template', back_populates='runs')
    schedule = relationship('TemplateSchedule', back_populates='runs')

    __table_args__ = (
        Index('ix_template_runs_owner_scheduled', 'owner_user_id', 'scheduled_at'),
        Index('ix_template_runs_in_flight', 'status', 'scheduled_at',
              postgresql_where=sa.text("status IN ('queued','running')")),
        Index('ix_template_runs_template', 'template_id', 'scheduled_at'),
    )


class MessageNote(Base):
    """Per-user, durable commentary attached to a specific assistant message.

    Notes are 1:N per message, per-user — multiple users on a shared
    conversation each annotate independently. Soft-deleted via `deleted_at`
    so undo is a single timestamp clear.

    Has its own `search_vector` TSVECTOR + GIN index — kept separate from
    `Message.search_vector` to avoid touching the existing
    `messages_search_vector_trigger` and to allow per-user filtering on FTS
    hits cleanly. The `message_notes_search_vector_trigger` is created in
    migration 163.

    Read by `app.workers.project_memory_tasks._recent_turn_summaries` when
    composing the rolling-summary prompt — user-flagged notes boost project
    memory recall on what the user found important.
    """
    __tablename__ = "message_notes"

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    message_id = Column(Integer, ForeignKey('messages.id', ondelete='CASCADE'), nullable=False, index=True)
    author_user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)

    note_text = Column(Text, nullable=False)
    # Trigger-maintained — see migration 163. Untyped on the Python side; we
    # read TSVECTOR via raw SQL in the FTS query path.
    search_vector = Column(TSVECTOR, nullable=True)

    created_at = Column(DateTime(timezone=True), nullable=False, server_default=sa.text('now()'))
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=sa.text('now()'))
    deleted_at = Column(DateTime(timezone=True), nullable=True)

    message = relationship('Message', back_populates='notes')
    author = relationship('User', back_populates='message_notes')

    __table_args__ = (
        Index('ix_message_notes_message_author', 'message_id', 'author_user_id',
              postgresql_where=sa.text('deleted_at IS NULL')),
        Index('ix_message_notes_author_created', 'author_user_id', 'created_at',
              postgresql_where=sa.text('deleted_at IS NULL')),
    )


class BNote(Base):
    """B Notes — per-user, free-floating notepad bubble.

    A standalone notepad surface mounted in App.tsx that follows the user
    across every page. Distinct from MessageNote (which is anchored to a
    specific assistant message). Each user has many notes; the bubble UI
    shows a list + an editor.

    Per-user-per-org scoped. RLS is enforced via `organization_id` like
    every other tenant-owned table.
    """
    __tablename__ = "b_notes"

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    author_user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)

    title = Column(String(200), nullable=False, default='Untitled', server_default='Untitled')
    body = Column(Text, nullable=False, default='', server_default='')

    created_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc),
                        server_default=sa.text('now()'))
    updated_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc),
                        onupdate=lambda: datetime.now(timezone.utc),
                        server_default=sa.text('now()'))
    deleted_at = Column(DateTime(timezone=True), nullable=True)

    author = relationship('User', back_populates='b_notes')

    __table_args__ = (
        Index('ix_b_notes_author_updated', 'author_user_id', 'updated_at',
              postgresql_where=sa.text('deleted_at IS NULL')),
    )


# ---------------------------------------------------------------------------
# Phase 8 — Chart annotations + Phase 10 — Analysis share links
# ---------------------------------------------------------------------------
# ChartAnnotation        → per-org event log surfaced on charts ("budget paused")
# AnalysisShareLink      → token-based public share for a single assistant message
# Backed by migration 186_phase8_10_annotations_share.


# Phase 8 ChartAnnotation category enum — mirrors the VARCHAR(20) column.
CHART_ANNOTATION_CATEGORIES = (
    'campaign_launch',
    'budget_change',
    'pause',
    'site_event',
    'client_change',
    'other',
)


class ChartAnnotation(Base):
    """Per-org timestamped event surfaced on analyst charts.

    Operators mark events ("Phoenix Search budget paused 5/15", "Site outage
    6/2-6/4") and the analyst's grounding pipeline reads them when explaining
    trends — so it stops speculating about audience saturation when the answer
    is operational.

    Time window:
      - ``starts_at`` is required.
      - ``ends_at`` is nullable. NULL = single-point ("changed at 3pm");
        set for ranges ("outage 6/2-6/4").

    Scope (all nullable; NULL = cross-scope):
      - ``platform``  — 'meta' | 'google' | 'ctm' | NULL
      - ``entity_type`` + ``entity_id`` — 'campaign' | 'account' | 'org' + id

    A "Phoenix Search budget pause" annotation (entity_type='campaign',
    entity_id='12345') only surfaces on charts of that specific campaign;
    a cross-org "site outage" (all NULL) surfaces on every chart whose
    window overlaps.

    Soft-deleted via ``deleted_at`` so undo is a single timestamp clear.
    Per-org, not per-user — operational context is shared (one team member
    flags an event; everyone sees it on their charts).
    """
    __tablename__ = "chart_annotations"

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    author_user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)

    label = Column(String(120), nullable=False)
    description = Column(Text, nullable=True)
    starts_at = Column(DateTime(timezone=True), nullable=False)
    ends_at = Column(DateTime(timezone=True), nullable=True)

    platform = Column(String(20), nullable=True)
    entity_type = Column(String(50), nullable=True)
    entity_id = Column(String(100), nullable=True)
    category = Column(String(20), nullable=False, server_default='other')

    created_at = Column(DateTime(timezone=True), nullable=False, server_default=sa.text('now()'))
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=sa.text('now()'))
    deleted_at = Column(DateTime(timezone=True), nullable=True)

    author = relationship('User', back_populates='chart_annotations')

    __table_args__ = (
        Index('ix_chart_annotations_org_window', 'organization_id', 'starts_at', 'ends_at',
              postgresql_where=sa.text('deleted_at IS NULL')),
        Index('ix_chart_annotations_entity', 'entity_type', 'entity_id', 'starts_at',
              postgresql_where=sa.text('deleted_at IS NULL AND entity_type IS NOT NULL')),
    )


class AnalysisShareLink(Base):
    """Token-based public share for a single assistant message.

    The user clicks "Share" on an assistant response → a token is generated
    (``secrets.token_urlsafe(32)``, ~256 bits of entropy) → anyone with the
    URL can open ``/shared/analysis/<token>`` and view the message + blocks
    read-only (no follow-up composer, no sidebar, no auth required).

    Distinct from ``ConversationShare`` (which is share-with-a-specific-user
    and requires the recipient to log in). Token-based shares need their own
    audit trail (``view_count``, ``last_viewed_at``) and revoke semantics
    (``revoked_at``).

    The public route returns 404 on:
      - revoked_at IS NOT NULL
      - expires_at < now()
      - the underlying message was deleted (CASCADE handles this)
    """
    __tablename__ = "analysis_share_links"

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    message_id = Column(Integer, ForeignKey('messages.id', ondelete='CASCADE'), nullable=False, index=True)
    conversation_id = Column(Integer, ForeignKey('conversations.id', ondelete='CASCADE'), nullable=False, index=True)

    share_token = Column(String(64), nullable=False)
    created_by_user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)

    created_at = Column(DateTime(timezone=True), nullable=False, server_default=sa.text('now()'))
    expires_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)

    view_count = Column(Integer, nullable=False, server_default=sa.text('0'))
    last_viewed_at = Column(DateTime(timezone=True), nullable=True)

    message = relationship('Message', back_populates='share_links')
    conversation = relationship('Conversation', back_populates='share_links')

    __table_args__ = (
        Index('ix_analysis_share_links_token', 'share_token', unique=True),
        Index('ix_analysis_share_links_message', 'message_id',
              postgresql_where=sa.text('revoked_at IS NULL')),
    )


# ---------------------------------------------------------------------------
# Command Center hero — Clarion-driven dashboard surface
# ---------------------------------------------------------------------------
# Three small tables back the redesigned Command Center:
#   - ClarionBrief       → overnight LLM finding, one row per org per day
#   - UserSessionDelta   → "since last login" rollup, one row per user
#   - ClarionStarter     → org-scoped Console suggested prompts
# Backed by migration 139_command_center_tables.py with RLS via tenant_isolation
# policy (same pattern as 81 other tenant-scoped tables; see 042_enable_rls).


class ClarionBrief(Base):
    """Daily Clarion brief — one row per (org, module, day) in v2.3.

    Originally a single-finding-per-org daily row in v2.0 (powered the
    right-rail "Overnight Brief" panel that we later removed). v2.3
    repurposes the table for module-scoped briefs:

      - `module`         — 'meta' | 'googleads' | 'ctm' (extensible). NULL
                           for legacy v2.0 rows. The launcher card on the
                           Command Center reads its module's row to drive
                           its dot color (green/amber/red) and inline metric.
      - `headline_metric` — { value, prefix?, suffix?, label } JSONB; the
                           one key number to surface inline on the launcher.

    Generated daily at 03:30 UTC by
    app.workers.clarion_brief_tasks.generate_module_briefs and read by
    GET /api/v1/command-center/module-briefs (returns a map keyed by module).
    """
    __tablename__ = "clarion_briefs"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    organization_id = Column(String(36), ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False)
    facility_id = Column(String(36), ForeignKey('facilities.id'), nullable=True, index=True)
    generated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    severity = Column(String(20), nullable=False)  # 'info' | 'watch' | 'urgent'
    headline = Column(String(255), nullable=False)
    body = Column(Text, nullable=False)
    seed_question = Column(Text, nullable=False)
    related_module = Column(String(50), nullable=True)
    related_module_path = Column(String(255), nullable=True)
    supporting_data = Column(JSONB, nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)

    # v2.3 columns — see migration 141_module_briefs.
    module = Column(String(32), nullable=True, index=True)
    headline_metric = Column(JSONB, nullable=True)


class UserSessionDelta(Base):
    """Pre-computed "since you were last here" rollup, one row per user.

    Generated by app.workers.session_delta_tasks.compute_since_last_login_deltas
    every 30 min. Upserted (user_id is PK). Read by the Since-Last-Login strip
    via GET /api/v1/command-center/since-last-login.

    The `deltas` JSONB shape is a list of:
      { icon: str, sentence: str, seed_question: str, module_path: str }
    """
    __tablename__ = "user_session_deltas"

    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    organization_id = Column(String(36), ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False)
    since_timestamp = Column(DateTime(timezone=True), nullable=False)
    computed_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    deltas = Column(JSONB, nullable=False)


class ClarionStarter(Base):
    """Org-scoped suggested prompt for the Clarion Console.

    Up to six rows per active org (v2.2 bumped from 3). Generated daily by
    app.workers.clarion_starter_tasks.generate_clarion_starters off the day's
    overnight brief + recent state-of-business movers. Read by the Console
    via GET /api/v1/command-center/state-of-business (bundled into that
    response so the hero needs only one API roundtrip per visit).

    The `source` column carries a short attribution tag the Console renders
    as a small badge inside each chip — META, GOOGLE, BRIEF, PIPELINE, OPS.
    Tells the user *why* Clarion picked this question.
    """
    __tablename__ = "clarion_starters"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    organization_id = Column(String(36), ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False)
    label = Column(String(120), nullable=False)
    prompt = Column(Text, nullable=False)
    icon = Column(String(50), nullable=True)
    rank = Column(Integer, nullable=False, server_default='0')
    source = Column(String(32), nullable=True)  # v2.2 attribution badge
    generated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    expires_at = Column(DateTime(timezone=True), nullable=False)


class CommandCenterSnapshot(Base):
    """Postgres mirror of the State-of-Business payload for a fast Redis-miss fallback.

    Redis stays the hot cache (`state_of_business:{org_id}`, 20-min TTL).
    This row is the warm fallback the API endpoint reads when Redis is cold,
    so cold loads no longer trigger a synchronous SQL recompute. The Celery
    refresh task UPSERTs here every 15 min alongside its Redis write.
    """
    __tablename__ = "command_center_snapshots"

    # Epic 12 Phase D — per-facility snapshots. We moved off the org-only PK to
    # a surrogate id + a unique index on (organization_id, COALESCE(facility_id,
    # '__org__')), mirroring synth_report_takeaways. A composite PK can't work:
    # facility_id is NULL for the org-aggregate row and Postgres PKs reject
    # NULL. The COALESCE unique index keeps the NULL-aggregate row unique and
    # lets the upsert target the right (org, facility) row.
    # BigInteger to match migration 238's BIGSERIAL-backed id column.
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    organization_id = Column(String(36), ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False, index=True)
    # NULL = org-aggregate row (the "All facilities" view + zero-facility orgs).
    facility_id = Column(String(36), ForeignKey('facilities.id', ondelete='CASCADE'), nullable=True, index=True)
    payload = Column(JSONB, nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SearchTermPerformance(Base):
    """Tracks actual user search terms and their performance"""
    __tablename__ = "search_term_performance"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    customer_id = Column(BigInteger, index=True)
    campaign_id = Column(BigInteger, index=True)
    campaign_name = Column(String)
    ad_group_id = Column(BigInteger, index=True)
    ad_group_name = Column(String)
    keyword_criterion_id = Column(BigInteger)
    keyword_text = Column(String, index=True)
    keyword_match_type = Column(String)
    search_term = Column(String, index=True)  # What user actually searched
    search_term_match_type = Column(String, index=True)
    impressions = Column(BigInteger)
    clicks = Column(BigInteger)
    click_through_rate = Column(Double)
    cost_micros = Column(BigInteger)
    conversions = Column(Double)
    conversions_value = Column(Double)
    conversions_from_interactions_rate = Column(Double)
    conversion_rate = Column(Double)
    cost_per_conversion = Column(Double)
    all_conversions = Column(Double)
    all_conversions_value = Column(Double)
    average_cost = Column(Double)
    average_cpc = Column(Double)
    average_cpm = Column(Double)
    engagements = Column(BigInteger)
    engagement_rate = Column(Double)
    interactions = Column(BigInteger)
    interaction_rate = Column(Double)
    device = Column(String, index=True)
    ad_network_type = Column(String, index=True)  # SEARCH or SEARCH_PARTNERS - indexed for filtering
    date = Column(DateTime, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        Index('ix_search_term_perf_campaign_date', 'campaign_id', 'date'),
        Index('ix_search_term_text', 'search_term', 'date'),
        Index('ix_search_term_keyword', 'keyword_text', 'search_term'),
        Index('ix_search_term_network_campaign', 'ad_network_type', 'campaign_id', 'date'),  # For SEARCH filter queries
    )


class AdGroupPerformance(Base):
    """Detailed ad group performance metrics"""
    __tablename__ = "ad_group_performance"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    customer_id = Column(BigInteger, index=True)
    campaign_id = Column(BigInteger, index=True)
    campaign_name = Column(String)
    ad_group_id = Column(BigInteger, index=True)
    ad_group_name = Column(String, index=True)
    ad_group_status = Column(String, index=True)
    ad_group_type = Column(String)
    target_roas = Column(BigInteger)
    effective_target_roas = Column(BigInteger)
    optimized_targeting_enabled = Column(Boolean)
    clicks = Column(BigInteger)
    impressions = Column(BigInteger)
    cost_micros = Column(BigInteger)
    click_through_rate = Column(Double)
    average_cpc = Column(Double)
    average_cpm = Column(Double)
    average_cost = Column(Double)
    conversions = Column(Double)
    conversion_value = Column(Double)
    conversion_rate = Column(Double)
    conversions_from_interactions_rate = Column(Double)
    cost_per_conversion = Column(Double)
    value_per_conversion = Column(Double)
    all_conversions = Column(Double)
    all_conversions_value = Column(Double)
    roas = Column(Double)
    engagements = Column(BigInteger)
    engagement_rate = Column(Double)
    interactions = Column(BigInteger)
    interaction_rate = Column(Double)
    search_impression_share = Column(Double)
    search_top_impression_share = Column(Double)
    search_absolute_top_impression_share = Column(Double)
    search_rank_lost_impression_share = Column(Double)
    top_impression_percentage = Column(Double)
    absolute_top_impression_percentage = Column(Double)
    device = Column(String, index=True)
    day_of_week = Column(String, index=True)
    ad_network_type = Column(String)
    date = Column(DateTime, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        Index('ix_ad_group_perf_campaign_date', 'campaign_id', 'date'),
        Index('ix_ad_group_perf_status_date', 'ad_group_status', 'date'),
    )


class AdsPerformance(Base):
    """Individual ad performance metrics"""
    __tablename__ = "ads_performance"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    customer_id = Column(BigInteger, index=True)
    campaign_id = Column(BigInteger, index=True)
    campaign_name = Column(String)
    ad_group_id = Column(BigInteger, index=True)
    ad_group_name = Column(String)
    ad_id = Column(BigInteger, index=True)
    ad_type = Column(String, index=True)
    ad_status = Column(String, index=True)
    ad_strength = Column(String)
    text_ad_headline = Column(String)
    text_ad_description_1 = Column(String)
    text_ad_description_2 = Column(String)
    clicks = Column(BigInteger)
    impressions = Column(BigInteger)
    cost_micros = Column(BigInteger)
    click_through_rate = Column(Double)
    average_cpc = Column(Double)
    average_cpm = Column(Double)
    conversions = Column(Double)
    conversion_value = Column(Double)
    conversion_rate = Column(Double)
    conversions_from_interactions_rate = Column(Double)
    cost_per_conversion = Column(Double)
    value_per_conversion = Column(Double)
    all_conversions = Column(Double)
    all_conversions_value = Column(Double)
    roas = Column(Integer)
    engagements = Column(BigInteger)
    engagement_rate = Column(Double)
    interactions = Column(BigInteger)
    interaction_rate = Column(Double)
    device = Column(String, index=True)
    date = Column(DateTime, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        Index('ix_ads_perf_campaign_date', 'campaign_id', 'date'),
        Index('ix_ads_perf_ad_id_date', 'ad_id', 'date'),
        Index('ix_ads_perf_status_date', 'ad_status', 'date'),
    )


class SearchTermKeywordRecommendation(Base):
    """Recommendations for search terms that should become keywords"""
    __tablename__ = "search_term_keyword_recommendations"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    # BigInteger: Google Ads campaign IDs are 11+ digits and overflow int32.
    # Migration 190 widens the DB column from integer → bigint.
    campaign_id = Column(BigInteger, nullable=False, index=True)
    campaign_name = Column(String(255), nullable=False)
    search_term = Column(String(500), nullable=False, index=True)

    # Scoring
    opportunity_score = Column(Float, nullable=False)  # 0-100
    confidence = Column(Float, nullable=False)  # 0-100

    # Performance metrics
    conversions = Column(Integer, default=0)
    cost = Column(Float, default=0.0)
    ctr = Column(Float, default=0.0)
    cpa = Column(Float, default=0.0)
    volume = Column(Integer, default=0)

    # Recommendation details
    recommended_match_type = Column(String(50))  # exact, phrase, broad
    estimated_monthly_impact = Column(Float, default=0.0)  # Revenue impact

    # Tracking
    status = Column(String(50), default='pending', index=True)  # pending, implemented, rejected, archived
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    implemented_date = Column(DateTime, nullable=True)
    measured_date = Column(DateTime, nullable=True)

    # Results tracking
    actual_impact = Column(Float, nullable=True)
    user_notes = Column(Text, nullable=True)

    __table_args__ = (
        Index('ix_search_keyword_campaign_date', 'campaign_id', 'created_at'),
        Index('ix_search_keyword_term', 'search_term'),
        Index('ix_search_keyword_status', 'status'),
    )


class SearchTermNegativeKeywordRecommendation(Base):
    """Recommendations for search terms that should be negative keywords"""
    __tablename__ = "search_term_negative_recommendations"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    # BigInteger: see comment in SearchTermKeywordRecommendation above.
    campaign_id = Column(BigInteger, nullable=False, index=True)
    campaign_name = Column(String(255), nullable=False)
    search_term = Column(String(500), nullable=False, index=True)

    # Scoring
    risk_score = Column(Float, nullable=False)  # 0-100
    confidence = Column(Float, nullable=False)  # 0-100

    # Performance metrics
    clicks = Column(Integer, default=0)
    cost = Column(Float, default=0.0)
    conversions = Column(Integer, default=0)

    # Recommendation details
    reason = Column(String(100))  # no_conversions, high_cpa, wrong_intent, low_conversion_rate
    recommended_match_type = Column(String(50))  # exact, phrase, broad
    estimated_monthly_savings = Column(Float, default=0.0)

    # Tracking
    status = Column(String(50), default='pending', index=True)  # pending, implemented, rejected, archived
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    implemented_date = Column(DateTime, nullable=True)
    measured_date = Column(DateTime, nullable=True)

    # Results tracking
    actual_savings = Column(Float, nullable=True)
    user_notes = Column(Text, nullable=True)

    __table_args__ = (
        Index('ix_search_negative_campaign_date', 'campaign_id', 'created_at'),
        Index('ix_search_negative_term', 'search_term'),
        Index('ix_search_negative_status', 'status'),
    )


# =============================================================================
# TEAM MESSAGING MODELS
# =============================================================================

class DirectMessage(Base):
    """1:1 direct messages between users"""
    __tablename__ = "direct_messages"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    sender_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    recipient_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    read_at = Column(DateTime, nullable=True)  # NULL = unread
    deleted_by_sender = Column(Boolean, default=False)
    deleted_by_recipient = Column(Boolean, default=False)

    # Relationships
    sender = relationship("User", foreign_keys=[sender_id], backref="sent_direct_messages")
    recipient = relationship("User", foreign_keys=[recipient_id], backref="received_direct_messages")

    __table_args__ = (
        Index('ix_dm_sender_recipient_created', 'sender_id', 'recipient_id', 'created_at'),
        Index('ix_dm_recipient_unread', 'recipient_id', 'read_at'),
    )


class ConversationShare(Base):
    """Shared AI conversations between users"""
    __tablename__ = "conversation_shares"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    conversation_id = Column(Integer, ForeignKey('conversations.id', ondelete='CASCADE'), nullable=False, index=True)
    shared_by_user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    shared_with_user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    permission_level = Column(String(20), default='read')  # 'read' or 'read_write'
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    read_at = Column(DateTime, nullable=True)  # When recipient first viewed

    # Relationships
    conversation = relationship("Conversation", backref="shares")
    shared_by = relationship("User", foreign_keys=[shared_by_user_id], backref="shared_conversations")
    shared_with = relationship("User", foreign_keys=[shared_with_user_id], backref="received_shared_conversations")

    __table_args__ = (
        Index('ix_share_recipient_created', 'shared_with_user_id', 'created_at'),
        UniqueConstraint('conversation_id', 'shared_with_user_id', name='uq_share_conv_user'),
    )


class ChatRoom(Base):
    """Group chat rooms for team messaging"""
    __tablename__ = "chat_rooms"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    created_by_user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True, index=True)
    is_private = Column(Boolean, default=True)  # Private = invite only
    lead_id = Column(Integer, ForeignKey('crm_enhancement.id', ondelete='CASCADE'), nullable=True)  # Links room to a CRM lead
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    creator = relationship("User", backref="created_chat_rooms")
    members = relationship("ChatRoomMember", back_populates="room", cascade="all, delete-orphan")
    messages = relationship("ChatRoomMessage", back_populates="room", cascade="all, delete-orphan")

    __table_args__ = (
        Index('ix_chat_rooms_updated_at', 'updated_at'),
        Index('ix_chat_rooms_lead_id', 'lead_id'),
    )


class ChatRoomMember(Base):
    """Membership in chat rooms"""
    __tablename__ = "chat_room_members"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    room_id = Column(Integer, ForeignKey('chat_rooms.id', ondelete='CASCADE'), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    role = Column(String(20), default='member')  # 'admin' or 'member'
    joined_at = Column(DateTime, default=datetime.utcnow)
    last_read_at = Column(DateTime, nullable=True)  # Track what they've read

    # Relationships
    room = relationship("ChatRoom", back_populates="members")
    user = relationship("User", backref="chat_room_memberships")

    __table_args__ = (
        UniqueConstraint('room_id', 'user_id', name='uq_room_member'),
    )


class ChatRoomMessage(Base):
    """Messages within chat rooms"""
    __tablename__ = "chat_room_messages"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    room_id = Column(Integer, ForeignKey('chat_rooms.id', ondelete='CASCADE'), nullable=False, index=True)
    sender_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True, index=True)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    edited_at = Column(DateTime, nullable=True)
    is_deleted = Column(Boolean, default=False)

    # Relationships
    room = relationship("ChatRoom", back_populates="messages")
    sender = relationship("User", backref="chat_room_messages")

    __table_args__ = (
        Index('ix_room_msg_room_created', 'room_id', 'created_at'),
    )


# =============================================================================
# LEAD PROSPECTOR MODELS
# =============================================================================

class ProspectorSearch(Base):
    """Stores lead prospector search sessions"""
    __tablename__ = "prospector_searches"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    search_name = Column(String(255), nullable=True)  # Optional name for the search
    location = Column(String(500), nullable=False)  # City, address, or coordinates
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    radius_meters = Column(Integer, default=10000)  # Search radius
    business_type = Column(String(255), nullable=False)  # e.g., "chiropractor", "dentist"
    keyword = Column(String(255), nullable=True)  # Additional search keyword
    total_found = Column(Integer, default=0)  # Total businesses found
    no_website_count = Column(Integer, default=0)  # Businesses without websites
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    # Relationships
    user = relationship("User", backref="prospector_searches")
    prospects = relationship("Prospect", back_populates="search", cascade="all, delete-orphan")

    __table_args__ = (
        Index('ix_prospector_search_user_created', 'user_id', 'created_at'),
    )


class Prospect(Base):
    """Stores individual business prospects from Google Places or website imports"""
    __tablename__ = "prospects"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    search_id = Column(Integer, ForeignKey('prospector_searches.id', ondelete='CASCADE'), nullable=True, index=True)  # Nullable for website-imported leads
    user_id = Column(Integer, ForeignKey('users.id'), nullable=True, index=True)  # Direct user ownership for website imports

    # Google Places data
    place_id = Column(String(255), nullable=False, index=True)  # Google Place ID
    name = Column(EncryptedString, nullable=False)
    formatted_address = Column(EncryptedString, nullable=True)
    phone = Column(EncryptedString, nullable=True)

    # HMAC-SHA256 hash columns for search
    phone_hash = Column(String(64), nullable=True)
    name_hash = Column(String(64), nullable=True)
    website = Column(String(1000), nullable=True)  # NULL = no website (hot lead!)
    has_website = Column(Boolean, default=False, index=True)

    # Location
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)

    # Business info
    business_status = Column(String(50), nullable=True)  # OPERATIONAL, CLOSED, etc.
    rating = Column(Float, nullable=True)
    user_ratings_total = Column(Integer, nullable=True)
    types = Column(JSONB, nullable=True)  # Business types from Google

    # Lead status tracking
    lead_status = Column(String(50), default='new', index=True)  # new, contacted, qualified, converted, not_interested
    notes = Column(Text, nullable=True)
    contacted_at = Column(DateTime, nullable=True)
    converted_at = Column(DateTime, nullable=True)
    is_saved = Column(Boolean, default=False, index=True)  # Saved/bookmarked for later action
    saved_at = Column(DateTime, nullable=True)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    search = relationship("ProspectorSearch", back_populates="prospects")

    __table_args__ = (
        Index('ix_prospect_search_has_website', 'search_id', 'has_website'),
        Index('ix_prospect_place_id', 'place_id'),
        Index('ix_prospect_lead_status', 'lead_status', 'created_at'),
        UniqueConstraint('search_id', 'place_id', name='uq_search_place'),
    )


# =============================================================================
# PROSPECTOR CUSTOM COLUMNS (App DB - Per User Custom Fields)
# =============================================================================

class ProspectorCustomColumn(Base):
    """
    User-defined custom columns for the My Leads table.
    Each user can create their own columns (e.g., "Call Back Date", "Priority", etc.)
    """
    __tablename__ = "prospector_custom_columns"
    __bind_key__ = "app"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    column_order = Column(Integer, default=0)  # For ordering columns
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    user = relationship("User", back_populates="custom_columns")
    values = relationship("ProspectorCustomColumnValue", back_populates="column", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint('user_id', 'name', name='uq_user_column_name'),
    )


class ProspectorCustomColumnValue(Base):
    """
    Values for custom columns per prospect.
    Links a prospect to a custom column with the user-entered value.
    """
    __tablename__ = "prospector_custom_column_values"
    __bind_key__ = "app"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    column_id = Column(Integer, ForeignKey("prospector_custom_columns.id", ondelete="CASCADE"), nullable=False, index=True)
    prospect_id = Column(Integer, ForeignKey("prospects.id", ondelete="CASCADE"), nullable=False, index=True)
    value = Column(Text, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    column = relationship("ProspectorCustomColumn", back_populates="values")
    prospect = relationship("Prospect")

    __table_args__ = (
        UniqueConstraint('column_id', 'prospect_id', name='uq_column_prospect'),
    )


# =============================================================================
# PROSPECTOR FOLDERS (App DB - Per User Lead Organization)
# =============================================================================

class ProspectorFolder(Base):
    """
    User-defined folders for organizing leads in My Leads.
    Each user can create their own folders (e.g., "Hot Leads", "Follow Up", "Austin Area", etc.)
    """
    __tablename__ = "prospector_folders"
    __bind_key__ = "app"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    color = Column(String(20), default="gray")  # Color for visual identification
    folder_order = Column(Integer, default=0)  # For ordering folders in UI
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    user = relationship("User", back_populates="prospector_folders")
    prospect_assignments = relationship("ProspectorFolderAssignment", back_populates="folder", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint('user_id', 'name', name='uq_user_folder_name'),
    )


class ProspectorFolderAssignment(Base):
    """
    Links prospects to folders. A prospect can be in multiple folders.
    """
    __tablename__ = "prospector_folder_assignments"
    __bind_key__ = "app"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    folder_id = Column(Integer, ForeignKey("prospector_folders.id", ondelete="CASCADE"), nullable=False, index=True)
    prospect_id = Column(Integer, ForeignKey("prospects.id", ondelete="CASCADE"), nullable=False, index=True)
    added_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    folder = relationship("ProspectorFolder", back_populates="prospect_assignments")
    prospect = relationship("Prospect")

    __table_args__ = (
        UniqueConstraint('folder_id', 'prospect_id', name='uq_folder_prospect'),
    )


# =============================================================================
# GOOGLE ADS CHANGE EVENTS (Marketing DB - google_ads_change_events)
# =============================================================================

class GoogleAdsChangeEvent(Base):
    """
    Google Ads change history from the marketing database.

    This is the primary source of change data synced directly from Google Ads API.
    Contains detailed change information including old/new resource JSON.
    """
    __tablename__ = "google_ads_change_events"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    customer_id = Column(BigInteger, nullable=True, index=True)
    resource_name = Column(String(500), nullable=False)
    change_resource_name = Column(String(500), nullable=False)
    change_date_time = Column(DateTime(timezone=True), nullable=False, index=True)
    campaign_resource_name = Column(String(500), nullable=False)
    ad_group_resource_name = Column(String(500), nullable=False)
    asset_resource_name = Column(String(500), nullable=False)
    change_resource_type = Column(String(100), nullable=False, index=True)
    resource_change_operation = Column(String(50), nullable=False, index=True)
    user_email = Column(EncryptedString, nullable=True)
    user_email_hash = Column(String(64), nullable=True, index=True)
    client_type = Column(String(100), nullable=True)
    changed_fields = Column(JSONB, nullable=True)
    old_resource_json = Column(JSONB, nullable=True)
    new_resource_json = Column(JSONB, nullable=True)
    synced_at = Column(DateTime(timezone=True), nullable=False)

    # Denormalized for easier querying
    campaign_id = Column(BigInteger, nullable=True, index=True)
    campaign_name = Column(String(255), nullable=True)
    ad_group_id = Column(BigInteger, nullable=True, index=True)
    ad_group_name = Column(String(255), nullable=True)
    asset_id = Column(BigInteger, nullable=True)
    asset_name = Column(String(255), nullable=True)

    __table_args__ = (
        Index('ix_gads_change_customer_date', 'customer_id', 'change_date_time'),
        Index('ix_gads_change_type_date', 'change_resource_type', 'change_date_time'),
        Index('ix_gads_change_campaign', 'campaign_id', 'change_date_time'),
    )


# =============================================================================
# TASK MANAGEMENT SYSTEM (App DB - clearpath_app_db)
# =============================================================================

class Task(Base):
    """
    Task management with inbox-first workflow.

    Status flow: inbox -> active -> done
    Buckets: today, upcoming, someday (for active tasks)

    Designed for future Fireflies.ai integration - tasks can come from
    manual entry or AI-extracted action items from meetings.
    """
    __tablename__ = "tasks"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)

    # Core task data
    task_text = Column(Text, nullable=False)
    description = Column(Text, nullable=True)  # Optional longer description

    # Status: inbox (AI suggested / needs review), active (user confirmed), done (completed)
    status = Column(String(20), default='inbox', nullable=False, index=True)

    # Bucket for active tasks: today, upcoming, someday
    bucket = Column(String(20), default='today', nullable=False, index=True)

    # Optional priority: low, medium, high (never required)
    priority = Column(String(20), nullable=True, index=True)

    # Due date (optional)
    due_date = Column(Date, nullable=True, index=True)

    # Time tracking
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True, index=True)

    # Source tracking (for future Fireflies integration)
    # source: manual, fireflies, ai, email, etc.
    source = Column(String(50), default='manual', nullable=False, index=True)
    source_id = Column(String(255), nullable=True)  # e.g., fireflies_meeting_id
    source_context = Column(Text, nullable=True)  # Context from meeting, etc.

    # For AI-extracted tasks: confidence score (0.0 - 1.0)
    confidence_score = Column(Float, nullable=True)

    # Assignee (for team tasks - nullable for personal tasks)
    assignee_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True, index=True)

    # CRM lead link (optional - for tasks tied to a specific lead)
    lead_id = Column(Integer, ForeignKey('crm_enhancement.id', ondelete='CASCADE'), nullable=True, index=True)

    # CRM contact link (optional - for tasks tied to a nurture contact)
    contact_id = Column(String(36), ForeignKey('crm_contacts.id', ondelete='CASCADE'), nullable=True, index=True)

    # Recurring task support
    is_recurring = Column(Boolean, default=False)
    recurrence_rule = Column(String(100), nullable=True)  # e.g., 'daily', 'weekly', 'monthly'
    parent_task_id = Column(Integer, ForeignKey('tasks.id', ondelete='SET NULL'), nullable=True)

    # Soft delete support
    is_deleted = Column(Boolean, default=False, index=True)
    deleted_at = Column(DateTime, nullable=True)

    # Relationships
    user = relationship("User", foreign_keys=[user_id], backref="tasks")
    assignee = relationship("User", foreign_keys=[assignee_id], backref="assigned_tasks")
    lead = relationship("CRMEnhancement", backref="tasks")
    contact = relationship("CRMContact", backref="tasks")
    tags = relationship("TaskTag", back_populates="task", cascade="all, delete-orphan")

    __table_args__ = (
        Index('ix_task_user_status', 'user_id', 'status', 'is_deleted'),
        Index('ix_task_user_bucket', 'user_id', 'bucket', 'is_deleted'),
        Index('ix_task_due_date', 'due_date', 'status'),
        Index('ix_task_source', 'source', 'created_at'),
        Index('ix_task_lead_id', 'lead_id', 'status', 'is_deleted'),
    )


class TaskTag(Base):
    """Optional tags for tasks (flat, no hierarchy)"""
    __tablename__ = "task_tags"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    task_id = Column(Integer, ForeignKey('tasks.id', ondelete='CASCADE'), nullable=False, index=True)
    tag_name = Column(String(100), nullable=False, index=True)

    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationship
    task = relationship("Task", back_populates="tags")

    __table_args__ = (
        UniqueConstraint('task_id', 'tag_name', name='uq_task_tag'),
        Index('ix_task_tag_name', 'tag_name'),
    )


# =============================================================================
# WEBSITE BUILDER MODELS
# =============================================================================

class Website(Base):
    """
    Website projects for the Website Builder feature.

    Each website can have multiple pages and assets.
    Only ClearPath employees can create websites (enforced in API).
    """
    __tablename__ = "websites"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    user_id = Column(Integer, nullable=False, index=True)  # References users.id in clearpath_app_db (no FK constraint - cross-database)

    # Basic info
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)

    # Template used (null = blank canvas)
    template_id = Column(String(50), nullable=True)  # e.g., 'marketing', 'portfolio', 'business'

    # Theme configuration
    theme_config = Column(JSONB, nullable=True, default=dict)  # colors, fonts, etc.

    # Optional custom domain (Vercel subdomain used by default)
    domain = Column(String(255), nullable=True)

    # Status
    status = Column(String(50), default='draft', nullable=False, index=True)  # draft, published, archived

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships (user relationship removed - cross-database with clearpath_app_db)
    pages = relationship("WebsitePage", back_populates="website", cascade="all, delete-orphan", order_by="WebsitePage.order")
    assets = relationship("WebsiteAsset", back_populates="website", cascade="all, delete-orphan")
    deployments = relationship("WebsiteDeployment", back_populates="website", cascade="all, delete-orphan", order_by="WebsiteDeployment.created_at.desc()")

    __table_args__ = (
        Index('ix_website_user_status', 'user_id', 'status'),
        Index('ix_website_created', 'created_at'),
    )


class WebsitePage(Base):
    """
    Individual pages within a website.

    Each page has a path (URL), order in navigation, and sections (JSONB).
    """
    __tablename__ = "website_pages"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    website_id = Column(Integer, ForeignKey('websites.id', ondelete='CASCADE'), nullable=False, index=True)

    # Page info
    name = Column(String(255), nullable=False)  # Display name, e.g., "Home", "About Us"
    path = Column(String(255), nullable=False)  # URL path, e.g., "/", "/about"
    order = Column(Integer, default=0, nullable=False)  # Order in navigation

    # Page content - array of section configurations
    # Each section: { type, id, content, settings }
    sections = Column(JSONB, nullable=False, default=list)

    # SEO metadata
    seo_meta = Column(JSONB, nullable=True, default=dict)  # title, description, og_image, etc.

    # Whether to show in navigation
    show_in_nav = Column(Boolean, default=True)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationship
    website = relationship("Website", back_populates="pages")

    __table_args__ = (
        Index('ix_website_page_website_order', 'website_id', 'order'),
        UniqueConstraint('website_id', 'path', name='uq_website_page_path'),
    )


class WebsiteAsset(Base):
    """
    Assets (images, files) used in websites.

    Images from Freepik/Unsplash are downloaded and stored locally.
    """
    __tablename__ = "website_assets"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    website_id = Column(Integer, ForeignKey('websites.id', ondelete='CASCADE'), nullable=False, index=True)

    # File info
    filename = Column(String(255), nullable=False)
    original_filename = Column(String(255), nullable=True)  # Original name from source
    file_path = Column(String(1000), nullable=False)  # Local storage path
    file_size = Column(Integer, nullable=True)  # Size in bytes
    mime_type = Column(String(100), nullable=True)  # e.g., 'image/jpeg'

    # Source tracking
    source = Column(String(50), nullable=False, index=True)  # 'upload', 'freepik', 'unsplash'
    original_url = Column(String(2000), nullable=True)  # URL from Freepik/Unsplash
    source_id = Column(String(255), nullable=True)  # ID from source API
    attribution = Column(String(500), nullable=True)  # Required attribution text

    # Optional metadata
    alt_text = Column(String(500), nullable=True)
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    # Relationship
    website = relationship("Website", back_populates="assets")

    __table_args__ = (
        Index('ix_website_asset_website_source', 'website_id', 'source'),
    )


class WebsiteDeployment(Base):
    """
    Deployment history for websites.

    Tracks GitHub repo creation and Vercel deployments.
    """
    __tablename__ = "website_deployments"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    website_id = Column(Integer, ForeignKey('websites.id', ondelete='CASCADE'), nullable=False, index=True)

    # GitHub info
    github_repo = Column(String(255), nullable=True)  # e.g., 'username/repo-name'
    github_url = Column(String(500), nullable=True)
    commit_sha = Column(String(40), nullable=True)

    # Vercel info
    vercel_project_id = Column(String(255), nullable=True)
    vercel_deployment_id = Column(String(255), nullable=True)

    # URLs
    preview_url = Column(String(500), nullable=True)  # Vercel preview URL
    production_url = Column(String(500), nullable=True)  # Production URL

    # Status
    status = Column(String(50), default='pending', nullable=False, index=True)  # pending, building, live, failed
    error_message = Column(Text, nullable=True)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    deployed_at = Column(DateTime, nullable=True)  # When deployment went live

    # Relationship
    website = relationship("Website", back_populates="deployments")

    __table_args__ = (
        Index('ix_website_deployment_status', 'website_id', 'status'),
        Index('ix_website_deployment_created', 'created_at'),
    )


class GeneratedMedia(Base):
    """Store generated videos and images from Runway ML and DALL-E"""
    __tablename__ = "generated_media"

    id = Column(String(36), primary_key=True, index=True)  # UUID
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    media_type = Column(String(20), nullable=False, index=True)  # 'image' or 'video'
    filename = Column(String(255), nullable=False, unique=True)  # Local filename
    local_path = Column(String(512), nullable=False)  # Full path on disk
    external_url = Column(String(2048), nullable=True)  # Original URL from Runway/OpenAI (backup)
    prompt = Column(Text, nullable=False)  # Enhanced prompt used
    original_prompt = Column(Text, nullable=True)  # Original user prompt
    style_preset = Column(String(50), nullable=True)
    mood_tone = Column(String(50), nullable=True)
    video_length = Column(Integer, nullable=True)  # Duration in seconds (for videos)
    file_size_bytes = Column(BigInteger, nullable=True)  # Size of downloaded file
    source_ad_id = Column(String(50), nullable=True, index=True)  # Meta ad ID this was inspired by
    placement = Column(String(50), nullable=True)  # Meta ad placement (feed, stories_reels, right_column, carousel)
    primary_text = Column(Text, nullable=True)  # Body copy text above the ad image in Feed
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    downloaded_at = Column(DateTime, nullable=True)  # When file was downloaded

    __table_args__ = (
        Index('ix_generated_media_type', 'media_type'),
        Index('ix_generated_media_created', 'created_at'),
        Index('ix_generated_media_filename', 'filename'),
        Index('ix_generated_media_org_placement', 'organization_id', 'placement', 'created_at'),
    )


# =============================================================================
# ML VISUAL PATTERNS (learned pattern weights from ad grading)
# Table created by migration 013. This model maps to the existing table.
# =============================================================================

class MLVisualPattern(Base):
    """Learned visual pattern weights per account, populated by daily grading task."""
    __tablename__ = "ml_visual_patterns"

    id = Column(Integer, primary_key=True, index=True)
    account_id = Column(String(50), nullable=False, index=True)
    pattern_type = Column(String(50), nullable=False)   # 'face', 'mood', 'quality', 'text', 'composition', 'color'
    pattern_name = Column(String(100), nullable=False)   # e.g., 'has_faces', 'hopeful', 'professional'
    top_performer_percentage = Column(Float, nullable=True)
    bottom_performer_percentage = Column(Float, nullable=True)
    lift_percentage = Column(Float, nullable=True)       # top% - bottom%
    avg_cpl_with_pattern = Column(Float, nullable=True)
    avg_cpl_without_pattern = Column(Float, nullable=True)
    avg_ctr_with_pattern = Column(Float, nullable=True)
    avg_ctr_without_pattern = Column(Float, nullable=True)
    sample_size = Column(Integer, nullable=True)
    confidence_score = Column(Float, nullable=True)      # 0-1 sigmoid
    insight_text = Column(Text, nullable=True)
    recommendation = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint('account_id', 'pattern_type', 'pattern_name', name='uq_visual_pattern_account_type_name'),
    )


# =============================================================================
# META (FACEBOOK/INSTAGRAM) ADS MODELS
# Matches existing tables: meta_ads_campaigns, meta_ads_ads, meta_ads_insights_daily, etc.
# =============================================================================

class MetaAdsCampaign(Base):
    """Meta Ads campaigns from Facebook/Instagram"""
    __tablename__ = "meta_ads_campaigns"

    campaign_id = Column(String(50), primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    account_id = Column(String(50), nullable=False, index=True)
    name = Column(String(500), nullable=False)
    objective = Column(String(100), nullable=True)
    status = Column(String(50), nullable=False, index=True)
    effective_status = Column(String(50), nullable=True)
    special_ad_categories = Column(JSONB, nullable=True)
    daily_budget = Column(BigInteger, nullable=True)
    lifetime_budget = Column(BigInteger, nullable=True)
    meta_created_time = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class MetaAdsAdSet(Base):
    """Meta Ads - ad sets with targeting info"""
    __tablename__ = "meta_ads_ad_sets"

    adset_id = Column(String(50), primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    account_id = Column(String(50), nullable=False, index=True)
    campaign_id = Column(String(50), nullable=False, index=True)
    name = Column(String(500), nullable=False)
    status = Column(String(50), nullable=False, index=True)
    effective_status = Column(String(50), nullable=True)
    optimization_goal = Column(String(100), nullable=True)
    billing_event = Column(String(100), nullable=True)
    destination_type = Column(String(100), nullable=True)
    targeting = Column(JSONB, nullable=True)  # Contains geo_locations, interests, etc.
    # ABO budgets — Meta's default. Stored in cents to match Campaign budgets.
    # The Meta Ads Pipeline (separate repo) populates these; until ABO sync
    # ships there, the columns stay NULL for everyone. See ClickUp 86e17zmb2.
    daily_budget = Column(BigInteger, nullable=True)
    lifetime_budget = Column(BigInteger, nullable=True)
    meta_created_time = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class MetaAdsCreative(Base):
    """Meta Ads - creative content with CTA and landing page info"""
    __tablename__ = "meta_ads_creatives"

    creative_id = Column(String(50), primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    account_id = Column(String(50), nullable=False, index=True)
    name = Column(String(255), nullable=True)
    headline = Column(String(500), nullable=True)
    body = Column(Text, nullable=True)
    cta_type = Column(String(50), nullable=True, index=True)
    link_url = Column(Text, nullable=True)
    link_destination_display_url = Column(String(255), nullable=True)
    image_hash = Column(String(100), nullable=True, index=True)
    video_id = Column(String(50), nullable=True, index=True)
    thumbnail_url = Column(Text, nullable=True)
    # Permanent S3 mirror of the Meta-CDN `thumbnail_url` above. The CDN URL
    # expires (signed token); the S3 path persists. Pipeline-side worker
    # downloads the thumbnail and writes both columns. See alembic 166.
    thumbnail_s3_path = Column(String(500), nullable=True)
    thumbnail_download_status = Column(
        String(20), nullable=False, server_default='pending', index=True
    )
    creative_type = Column(String(50), nullable=True)
    object_story_spec = Column(JSONB, nullable=True)
    asset_feed_spec = Column(JSONB, nullable=True)
    actor_id = Column(String(50), nullable=True)
    instagram_actor_id = Column(String(50), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        ForeignKeyConstraint(
            ['organization_id', 'image_hash'],
            ['meta_ads_images.organization_id', 'meta_ads_images.image_hash'],
            name='meta_ads_creatives_image_hash_fkey',
        ),
        ForeignKeyConstraint(
            ['organization_id', 'video_id'],
            ['meta_ads_videos.organization_id', 'meta_ads_videos.video_id'],
            name='meta_ads_creatives_video_id_fkey',
        ),
    )


class MetaAdsImage(Base):
    """Meta Ads - images downloaded from Meta and stored in S3"""
    __tablename__ = "meta_ads_images"

    organization_id = Column(String(36), ForeignKey('organizations.id'), primary_key=True, nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    image_hash = Column(String(64), primary_key=True, index=True)
    account_id = Column(String(50), nullable=False, index=True)
    s3_path = Column(Text, nullable=True)
    original_url = Column(Text, nullable=True)
    name = Column(String(255), nullable=True)
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    meta_created_time = Column(DateTime, nullable=True)
    downloaded_at = Column(DateTime, nullable=True)
    download_status = Column(String(20), nullable=True, index=True)  # 'success', 'failed', 'pending'
    created_at = Column(DateTime, default=datetime.utcnow)


class MetaAdsVideo(Base):
    """Meta Ads - videos downloaded from Meta and stored in S3.

    Table is owned/populated by the Meta Ads Pipeline codebase. ORM model
    here is read-only. The Meta Pipeline's schema uses different column
    names than the original ORM expected, so we keep the Python attribute
    names this codebase relies on (length_seconds, s3_thumbnail_path,
    s3_video_path) and map them to the real columns via `name=...`.

    Thumbnails stored at: thumbnails/{account_id}/{video_id}_thumb.jpg
    """
    __tablename__ = "meta_ads_videos"

    organization_id = Column(
        String(36),
        ForeignKey('organizations.id'),
        primary_key=True,
        nullable=False,
        server_default='00000000-0000-4000-a000-000000000001',
        index=True,
    )
    video_id = Column(String(50), primary_key=True, index=True)
    account_id = Column(String(50), nullable=False, index=True)
    title = Column(String(500), nullable=True)
    # Pipeline-owned table uses `duration_seconds`; keep `length_seconds`
    # as the Python attribute so all readers in this repo stay stable.
    length_seconds = Column("duration_seconds", Float, nullable=True)
    # Pipeline-owned table uses `thumbnail_s3_path` / `s3_path`. Same name
    # remap so consumers don't need to know about the schema drift.
    s3_thumbnail_path = Column("thumbnail_s3_path", Text, nullable=True)
    s3_video_path = Column("s3_path", Text, nullable=True)
    thumbnail_url = Column("thumbnail_original_url", Text, nullable=True)
    original_url = Column(Text, nullable=True)
    download_status = Column(String(20), nullable=True, index=True)  # 'success', 'failed', 'pending'
    meta_created_time = Column(DateTime, nullable=True)
    downloaded_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class MetaAdsAd(Base):
    """Meta Ads - individual ads"""
    __tablename__ = "meta_ads_ads"

    ad_id = Column(String(50), primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    account_id = Column(String(50), nullable=False, index=True)
    campaign_id = Column(String(50), nullable=False, index=True)
    adset_id = Column(String(50), nullable=True, index=True)
    creative_id = Column(String(50), nullable=True)
    name = Column(String(500), nullable=False)
    status = Column(String(50), nullable=False, index=True)
    effective_status = Column(String(50), nullable=True, index=True)
    # Media fields for S3 image/video lookup
    image_hash = Column(String(64), nullable=True, index=True)
    video_id = Column(String(50), nullable=True, index=True)
    media_type = Column(String(20), nullable=True)  # 'image', 'video', 'carousel'
    meta_created_time = Column(DateTime, nullable=True)
    meta_updated_time = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, index=True)


class MetaAdsInsightsDaily(Base):
    """Daily performance metrics for Meta Ads"""
    __tablename__ = "meta_ads_insights_daily"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    # Facility is derived at read time from account_id / campaign_id via
    # organization_meta_ads_accounts + facility_campaign_overrides
    # (Epic 12 Phase 4 rearchitect). No stored facility_id column.
    ad_id = Column(String(50), nullable=True, index=True)
    account_id = Column(String(50), nullable=False, index=True)
    campaign_id = Column(String(50), nullable=False, index=True)
    adset_id = Column(String(50), nullable=True, index=True)
    date = Column(DateTime, nullable=False, index=True)

    # Spend & reach metrics
    impressions = Column(BigInteger, default=0)
    reach = Column(BigInteger, default=0)
    frequency = Column(Float, default=0)
    spend = Column(Float, default=0)

    # Engagement metrics
    clicks = Column(BigInteger, default=0)
    unique_clicks = Column(BigInteger, default=0)
    inline_link_clicks = Column(BigInteger, default=0)
    unique_inline_link_clicks = Column(BigInteger, default=0)
    ctr = Column(Float, default=0)
    unique_ctr = Column(Float, default=0)
    inline_link_click_ctr = Column(Float, default=0)
    cpc = Column(Float, default=0)
    cpm = Column(Float, default=0)
    cost_per_unique_click = Column(Float, default=0)
    cost_per_unique_inline_link_click = Column(Float, default=0)

    # Actions stored as JSONB
    actions = Column(JSONB, nullable=True)
    action_values = Column(JSONB, nullable=True)
    cost_per_action_type = Column(JSONB, nullable=True)
    conversions = Column(JSONB, nullable=True)
    conversion_values = Column(JSONB, nullable=True)

    # Video metrics as JSONB
    video_play_actions = Column(JSONB, nullable=True)
    video_p25_watched = Column(JSONB, nullable=True)
    video_p50_watched = Column(JSONB, nullable=True)
    video_p75_watched = Column(JSONB, nullable=True)
    video_p100_watched = Column(JSONB, nullable=True)
    video_thruplay = Column(JSONB, nullable=True)
    video_avg_time_watched = Column(JSONB, nullable=True)
    video_continuous_2sec = Column(JSONB, nullable=True)
    cost_per_thruplay = Column(JSONB, nullable=True)

    # Quality rankings
    quality_ranking = Column(String(50), nullable=True)
    engagement_rate_ranking = Column(String(50), nullable=True)
    conversion_rate_ranking = Column(String(50), nullable=True)

    estimated_ad_recall_lift = Column(Float, nullable=True)
    estimated_ad_recallers = Column(BigInteger, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)


class MetaAdsInsightsDemographics(Base):
    """Demographic performance breakdown for Meta Ads"""
    __tablename__ = "meta_ads_insights_demographics"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    ad_id = Column(String(50), nullable=True, index=True)
    account_id = Column(String(50), nullable=False, index=True)
    campaign_id = Column(String(50), nullable=True, index=True)
    adset_id = Column(String(50), nullable=True, index=True)
    date = Column(DateTime, nullable=False, index=True)

    # Demographic dimensions
    age = Column(String(20), nullable=True, index=True)
    gender = Column(String(20), nullable=True, index=True)

    # Metrics
    impressions = Column(BigInteger, default=0)
    reach = Column(BigInteger, default=0)
    spend = Column(Float, default=0)
    clicks = Column(BigInteger, default=0)
    inline_link_clicks = Column(BigInteger, default=0)
    actions = Column(JSONB, nullable=True)
    cost_per_action_type = Column(JSONB, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)


class MetaAdsChangeEvent(Base):
    """
    Meta Ads Activity Log / Change History events.

    Populated by the Meta Ads Pipeline (separate repo) from the
    `/act_<id>/activities` edge. One pull per ad account captures
    changes across all object levels (account, campaign, ad set, ad).

    object_type values use Meta's legacy naming:
        ACCOUNT          — the ad account itself
        CAMPAIGN_GROUP   — what the UI calls a "campaign"
        CAMPAIGN         — what the UI calls an "ad set"
        ADGROUP          — what the UI calls an "ad"

    Dedup is by SHA-256 over (event_time, event_type, object_id, actor_id,
    extra_data) because Meta does not expose a stable event ID.
    """
    __tablename__ = "meta_ads_change_events"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    account_id = Column(String(50), nullable=False)
    event_time = Column(DateTime(timezone=True), nullable=False)
    event_type = Column(String(100), nullable=False)
    translated_event_type = Column(String(255), nullable=True)
    object_id = Column(String(50), nullable=False)
    object_type = Column(String(20), nullable=False)
    object_name = Column(String(500), nullable=True)
    actor_id = Column(String(50), nullable=True)
    actor_name = Column(String(255), nullable=True)
    extra_data = Column(JSONB, nullable=True)
    dedup_hash = Column(String(64), nullable=False)
    synced_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    __table_args__ = (
        UniqueConstraint("organization_id", "dedup_hash", name="uq_meta_change_events_org_hash"),
    )


# =============================================================================
# POWER DIALER LEADS (META ADS LEADS FROM GOOGLE SHEETS VIA ZAPIER)
# =============================================================================

class PowerDialerLead(Base):
    """
    Leads from Meta Ads captured via Google Sheets and Zapier webhook.

    These leads come from Facebook/Instagram lead forms and are stored
    in Google Sheets by customer. Zapier monitors the sheets and sends
    new leads to this table via webhook.

    Stored in clarion_postgres (marketing database) alongside other Meta Ads data.
    """
    __tablename__ = "power_dialer_leads"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    # Multi-facility tenancy (Epic 12 Phase 2.3). Backfill tries to slug-match
    # the existing facility_name text field first; falls back to org default.
    facility_id = Column(String(36), ForeignKey("facilities.id", ondelete="SET NULL"), nullable=True, index=True)

    # Meta Ads source identifiers (prefixes stripped: l:, ag:, as:, c:, f:)
    meta_lead_id = Column(String(50), nullable=True, index=True)  # From 'id' column, strip 'l:'
    form_id = Column(String(50), nullable=True, index=True)       # Strip 'f:'
    ad_id = Column(String(50), nullable=True, index=True)         # Strip 'ag:'
    adset_id = Column(String(50), nullable=True, index=True)      # Strip 'as:'
    campaign_id = Column(String(50), nullable=True, index=True)   # Strip 'c:'

    # Ad info (names)
    ad_name = Column(String(500), nullable=True)
    adset_name = Column(String(500), nullable=True)
    campaign_name = Column(String(500), nullable=True)
    form_name = Column(String(500), nullable=True)

    # Contact information — encrypted at rest
    full_name = Column(EncryptedString, nullable=True)
    phone_number = Column(EncryptedString, nullable=False, index=True)  # Normalized E.164 format
    phone_raw = Column(EncryptedString, nullable=True)                 # Original format from sheet (with p: prefix)

    # Location
    state = Column(String(50), nullable=True, index=True)  # Normalized to 2-letter code when possible

    # Lead metadata from Meta Ads
    created_time = Column(DateTime(timezone=True), nullable=True, index=True)  # From Meta Ads
    platform = Column(String(20), nullable=True)   # 'fb' or 'ig'
    is_organic = Column(Boolean, default=False)

    # Customer/Facility identification (from Google Sheet tab name)
    sheet_name = Column(String(255), nullable=False, index=True)   # Google Sheet tab name
    facility_name = Column(String(255), nullable=True, index=True) # Derived from sheet name
    facility_transfer_number = Column(String(20), nullable=True)   # Phone number for call transfers

    # Status tracking
    meta_lead_status = Column(String(50), nullable=True, index=True)  # Status from Meta/sheet (CREATED, etc.)
    dialer_status = Column(String(50), default='new', nullable=False, index=True)
    # dialer_status values: new, queued, calling, contacted, qualified, not_interested, invalid, duplicate

    # Auto Dialer tracking (added 2026-01-08)
    attempts = Column(Integer, default=0, nullable=True)  # Total cumulative call attempts
    max_attempts = Column(Integer, default=5, nullable=True)  # Default 5 for new leads, adjusted dynamically based on lead age
    attempts_today = Column(Integer, default=0, nullable=True)  # Attempts made today (resets daily)
    last_attempt_date = Column(Date, nullable=True)  # Date of last attempt (for resetting attempts_today)
    last_call_at = Column(DateTime(timezone=True), nullable=True)  # Last call timestamp
    next_retry_at = Column(DateTime(timezone=True), nullable=True)  # When to retry (NULL = call now)
    last_outcome = Column(String(50), nullable=True)  # no-answer, busy, voicemail, answered, failed
    blocked_at = Column(DateTime(timezone=True), nullable=True)  # When added to DNC list
    blocked_reason = Column(String(200), nullable=True)  # contacted, manual, opt-out, salesforce_status:*
    sf_status_override = Column(String(100), nullable=True)  # Raw Salesforce lead status value

    # Form responses (custom form questions - varies by form/sheet)
    # Stores all non-standard columns as key-value pairs for call center display
    form_responses = Column(JSONB, nullable=True)

    # Deduplication
    is_duplicate = Column(Boolean, default=False, index=True)
    duplicate_of_id = Column(Integer, ForeignKey('power_dialer_leads.id', ondelete='SET NULL'), nullable=True)

    # Rep assignment (for per-rep dialer sessions)
    assigned_rep_id = Column(Integer, nullable=True, index=True)  # User ID (no FK - cross-db)

    # Lead claiming (after connected call)
    claimed_at = Column(DateTime(timezone=True), nullable=True)
    claimed_by_rep_id = Column(Integer, nullable=True, index=True)
    claim_reason = Column(String(50), nullable=True)  # 'connected', 'manual'
    keep_in_dialer = Column(Boolean, default=True, server_default='true', index=True)
    last_connected_rep_id = Column(Integer, nullable=True)

    # Welcome message tracking
    welcome_message_id = Column(String(100), nullable=True)  # Message handle from iMessage provider
    welcome_message_sent_at = Column(DateTime(timezone=True), nullable=True)
    welcome_message_status = Column(String(50), nullable=True)  # sent, delivered, failed
    welcome_message_error = Column(Text, nullable=True)  # Error message if failed

    # Facebook Messenger tracking
    meta_psid = Column(String(50), nullable=True, index=True)  # Page-Scoped User ID for Messenger
    messenger_opted_in = Column(Boolean, default=False, server_default='false')
    messenger_welcome_sent_at = Column(DateTime(timezone=True), nullable=True)
    messenger_welcome_status = Column(String(50), nullable=True)  # sent, delivered, failed, matched, no_match

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # =========================================================================
    # CRM Enhancement Fields (for full lead management like Google Ads leads)
    # =========================================================================

    # Contact Information — encrypted at rest
    contact_name = Column(EncryptedString, nullable=True)
    contact_phone = Column(EncryptedString, nullable=True)
    contact_email = Column(EncryptedString, nullable=True)
    contact_address = Column(EncryptedString, nullable=True)
    contact_city = Column(EncryptedString, nullable=True)
    contact_state = Column(String(50), nullable=True)  # NOT encrypted (needed for geo queries)
    contact_zip = Column(EncryptedString, nullable=True)

    # Patient Information — encrypted at rest
    patient_name = Column(EncryptedString, nullable=True)
    patient_dob = Column(EncryptedDate, nullable=True)
    patient_gender = Column(String(50), nullable=True)
    patient_age = Column(Integer, nullable=True)
    caller_is_patient = Column(Boolean, default=False, nullable=True)

    # Emergency Contacts — encrypted at rest
    ec1_name = Column(EncryptedString, nullable=True)
    ec1_phone = Column(EncryptedString, nullable=True)
    ec1_email = Column(EncryptedString, nullable=True)
    ec1_relationship = Column(String(100), nullable=True)
    ec2_name = Column(EncryptedString, nullable=True)
    ec2_phone = Column(EncryptedString, nullable=True)
    ec2_email = Column(EncryptedString, nullable=True)
    ec2_relationship = Column(String(100), nullable=True)

    # Insurance Information — encrypted at rest
    insurance_name = Column(String(255), nullable=True)
    policy_number = Column(EncryptedString, nullable=True)
    group_id = Column(EncryptedString, nullable=True)
    primary_subscriber = Column(EncryptedString, nullable=True)
    subscriber_dob = Column(EncryptedDate, nullable=True)
    verify_tx_link = Column(String(500), nullable=True)

    # VOB Per-Facility Checkboxes
    live_vob_maple_moon = Column(Boolean, default=False, nullable=True)
    live_vob_momentous = Column(Boolean, default=False, nullable=True)
    live_vob_quest2recovery = Column(Boolean, default=False, nullable=True)
    live_vob_spark_to_recovery = Column(Boolean, default=False, nullable=True)
    live_vob_simonds = Column(Boolean, default=False, nullable=True)
    live_vob_quest_bh = Column(Boolean, default=False, nullable=True)
    live_vob_forward_recovery = Column(Boolean, default=False, nullable=True)
    live_vob_new_beginnings = Column(Boolean, default=False, nullable=True)
    live_vob_bright_mission = Column(Boolean, default=False, nullable=True)
    live_vob_golden_road = Column(Boolean, default=False, nullable=True)
    live_vob_nectar = Column(Boolean, default=False, nullable=True)
    live_vob_pathways = Column(Boolean, default=False, nullable=True)
    live_vob_wellness_haven = Column(Boolean, default=False, nullable=True)
    live_vob_flagler = Column(Boolean, default=False, nullable=True)
    live_vob_prism = Column(Boolean, default=False, nullable=True)

    # VOB Status
    vob_verified = Column(Boolean, default=False, nullable=True)
    vob_status = Column(String(50), nullable=True)
    assessment_status = Column(String(50), nullable=True)

    # B.E.N. Integration Fields
    ben_patient_id = Column(String(36), nullable=True, index=True)
    ben_eligibility_check_id = Column(String(36), nullable=True, index=True)
    ben_payer_name = Column(String(255), nullable=True)
    ben_plan_name = Column(String(255), nullable=True)
    ben_coverage_status = Column(String(50), nullable=True)
    ben_is_active = Column(Boolean, nullable=True)
    ben_deductible_remaining = Column(Numeric(12, 2), nullable=True)
    ben_oop_remaining = Column(Numeric(12, 2), nullable=True)
    ben_copay_amount = Column(Numeric(12, 2), nullable=True)
    ben_coinsurance_percent = Column(Numeric(5, 2), nullable=True)
    ben_prior_auth_required = Column(Boolean, nullable=True)
    vob_checked_at = Column(DateTime, nullable=True)

    # Financials
    rate = Column(Float, nullable=True)
    deductible = Column(Numeric(12, 2), nullable=True)
    deductible_met = Column(Numeric(12, 2), nullable=True)
    deductible_remaining = Column(Numeric(12, 2), nullable=True)
    coinsurance_percent = Column(Numeric(5, 2), nullable=True)
    copay = Column(Numeric(12, 2), nullable=True)
    out_of_pocket_max = Column(Numeric(12, 2), nullable=True)
    oop_met = Column(Numeric(12, 2), nullable=True)
    oop_remaining = Column(Numeric(12, 2), nullable=True)
    funds_collected = Column(Numeric(12, 2), nullable=True)
    financial_notes = Column(Text, nullable=True)

    # Admit Alert
    admitted = Column(Boolean, default=False, nullable=True)
    projected_admit_datetime = Column(DateTime, nullable=True)
    projected_discharge_plan = Column(String(100), nullable=True)
    special_notes = Column(Text, nullable=True)

    # Admit Alert Per-Facility Checkboxes
    admit_alert_maple_moon = Column(Boolean, default=False, nullable=True)
    admit_alert_momentous = Column(Boolean, default=False, nullable=True)
    admit_alert_quest2recovery = Column(Boolean, default=False, nullable=True)
    admit_alert_spark_to_recovery = Column(Boolean, default=False, nullable=True)
    admit_alert_simonds = Column(Boolean, default=False, nullable=True)
    admit_alert_quest_bh = Column(Boolean, default=False, nullable=True)
    admit_alert_forward_recovery = Column(Boolean, default=False, nullable=True)
    admit_alert_new_beginnings = Column(Boolean, default=False, nullable=True)
    admit_alert_nectar = Column(Boolean, default=False, nullable=True)
    admit_alert_pathways = Column(Boolean, default=False, nullable=True)
    admit_alert_wellness_haven = Column(Boolean, default=False, nullable=True)
    admit_alert_flagler = Column(Boolean, default=False, nullable=True)
    admit_alert_prism = Column(Boolean, default=False, nullable=True)
    admit_alert_golden_road = Column(Boolean, default=False, nullable=True)
    admit_alert_west_hollywood = Column(Boolean, default=False, nullable=True)
    admit_alert_mindfree = Column(Boolean, default=False, nullable=True)
    admit_alert_bright_mission = Column(Boolean, default=False, nullable=True)

    # Notes and Disposition
    notes = Column(Text, nullable=True)
    call_note = Column(Text, nullable=True)
    disposition = Column(String(100), nullable=True)
    hotlist_note = Column(Text, nullable=True)
    is_hotlist = Column(Boolean, default=False, nullable=True)

    # Status tracking
    status = Column(String(100), nullable=True)
    lead_source = Column(String(100), nullable=True)

    # Salesforce Integration (added 2026-02-04)
    # Note: salesforce_lead_id and salesforce_last_sync_at already existed in production
    # Migration 027 added: salesforce_instance_url, salesforce_link_source
    # Migration 028 added: salesforce_sync_attempted_at for retry logic
    salesforce_lead_id = Column(String(18), nullable=True, index=True)  # 18-character SF Lead ID
    salesforce_last_sync_at = Column(DateTime(timezone=True), nullable=True)  # Last successful SF sync (existing name)
    salesforce_sync_status = Column(String(50), nullable=True)  # Sync status (existing column)
    salesforce_sync_error = Column(Text, nullable=True)  # Sync error message (existing column)
    salesforce_instance_url = Column(String(255), nullable=True)  # SF instance URL (new)
    salesforce_link_source = Column(String(20), nullable=True)  # How SF ID was obtained (new)
    salesforce_sync_attempted_at = Column(DateTime(timezone=True), nullable=True, index=True)  # First sync attempt time (for retry logic)

    # HMAC-SHA256 hash columns for exact-match search on encrypted PII
    phone_number_hash = Column(String(64), nullable=True)
    phone_raw_hash = Column(String(64), nullable=True)
    contact_email_hash = Column(String(64), nullable=True)

    # Per-lead CTM forwarding state. Aggregate state still lives on MetaLeadForm;
    # these columns are the source of truth for whether *this* lead reached CTM.
    ctm_forward_status = Column(String(20), nullable=True)  # queued|success|failed|skipped|NULL(pre-feature) — covered by ix_pdl_form_status_created
    ctm_forwarded_at = Column(DateTime(timezone=True), nullable=True)
    ctm_last_error = Column(String(2000), nullable=True)
    ctm_last_status_code = Column(Integer, nullable=True)
    ctm_attempt_count = Column(Integer, default=0, server_default='0', nullable=False)
    ctm_last_attempt_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        # Unique constraint for deduplication (same lead from same form)
        UniqueConstraint('meta_lead_id', 'form_id', name='uq_power_dialer_lead_source'),
        # Composite indexes for common queries
        Index('ix_pdl_phone_hash_facility', 'phone_number_hash', 'facility_name'),
        Index('ix_power_dialer_lead_status_created', 'dialer_status', 'created_at'),
        Index('ix_power_dialer_lead_sheet_status', 'sheet_name', 'dialer_status'),
        Index('ix_power_dialer_lead_assigned_rep', 'assigned_rep_id', 'dialer_status'),
        Index('ix_power_dialer_lead_keep_age', 'keep_in_dialer', 'created_at', 'dialer_status'),
        Index('ix_pdl_phone_number_hash', 'phone_number_hash'),
        Index('ix_pdl_phone_raw_hash', 'phone_raw_hash'),
        Index('ix_pdl_contact_email_hash', 'contact_email_hash'),
        # CTM monitoring: per-form leads listing with status filter + recent transfer counts
        Index('ix_pdl_form_status_created', 'organization_id', 'form_id', 'ctm_forward_status', 'created_at'),
        Index('ix_pdl_form_forwarded_at', 'form_id', 'ctm_forwarded_at'),
    )


# =============================================================================
# MESSAGE TEMPLATES (SENDBLUE AUTO-MESSAGING)
# =============================================================================

class MessageTemplate(Base):
    """
    Message templates for Mac Mini iMessage auto-messaging when leads arrive.

    Templates are matched to incoming leads by facility_name and/or form_id.
    The template with the highest priority and most specific match is used.

    Matching priority (highest to lowest):
    1. Exact match: form_id + facility_name
    2. Form match: form_id only (facility_name is NULL)
    3. Facility match: facility_name only (form_id is NULL)
    4. Default: Both NULL (fallback template)

    Stored in clarion_postgres (marketing database).
    """
    __tablename__ = "message_templates"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)

    # Template identification
    name = Column(String(100), nullable=False)  # e.g., "Forward Recovery Welcome"
    template_type = Column(String(50), nullable=True, index=True)  # business_hours, after_hours_weekday, friday_weekend

    # Matching criteria (NULL = match any)
    facility_name = Column(String(255), nullable=True, index=True)  # Match leads by facility
    form_id = Column(String(100), nullable=True, index=True)        # Match leads by Meta form ID
    campaign_id = Column(String(100), nullable=True, index=True)    # Match leads by campaign

    # Message content
    content = Column(Text, nullable=False)  # Message with {{placeholders}}
    media_url = Column(String(500), nullable=True)  # Optional image/video URL

    # Template settings
    is_active = Column(Boolean, default=True, nullable=False, index=True)
    priority = Column(Integer, default=0, nullable=False)  # Higher = matched first

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    created_by = Column(Integer, nullable=True)  # User ID (no FK - cross-db)

    __table_args__ = (
        Index('ix_message_template_facility_form', 'facility_name', 'form_id'),
        Index('ix_message_template_active_priority', 'is_active', 'priority'),
    )


class LeadMessage(Base):
    """
    Two-way message history for lead conversations.

    Supports Mac mini iMessage fleet for messaging.
    Stores both outbound messages (sent to leads) and inbound messages
    (replies from leads) to enable rep conversations.
    """
    __tablename__ = "lead_messages"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)

    # Link to the lead
    lead_id = Column(Integer, ForeignKey('power_dialer_leads.id', ondelete='CASCADE'), nullable=False, index=True)

    # Message direction
    direction = Column(String(10), nullable=False, index=True)  # 'inbound' or 'outbound'

    # Message content
    content = Column(Text, nullable=False)
    media_url = Column(String(500), nullable=True)

    # Message provider tracking
    message_provider = Column(String(20), default='mac_mini', nullable=False, index=True)  # 'mac_mini'
    message_provider_id = Column(String(100), nullable=True, index=True)  # Mac mini message ID
    status = Column(String(50), default='pending', nullable=False, index=True)  # pending, sent, delivered, failed, received
    error_message = Column(Text, nullable=True)

    # Mac mini specific fields
    mac_mini_device_id = Column(Integer, nullable=True)  # 1, 2, 3, or 4
    mac_mini_phone_number = Column(String(50), nullable=True)  # Phone number used by Mac mini for sending

    # Geographic routing tracking
    routing_type = Column(String(50), nullable=True, index=True)  # 'geographic', 'round_robin', 'closest_distance'
    routing_state = Column(String(2), nullable=True, index=True)  # State matched: 'CA', 'FL', 'NY', 'IL'
    routing_source = Column(String(50), nullable=True)  # How location was detected: 'phone_number', 'address', 'form_responses'
    routing_distance_miles = Column(Float, nullable=True)  # Distance from lead to selected device

    # For inbound messages, store the sender phone
    from_phone = Column(String(50), nullable=True)
    to_phone = Column(String(50), nullable=True)

    # Who sent the outbound message (NULL for auto-welcome, NULL for inbound)
    sent_by_user_id = Column(Integer, nullable=True, index=True)

    # Read status for inbound messages
    is_read = Column(Boolean, default=False, nullable=False, index=True)
    read_at = Column(DateTime(timezone=True), nullable=True)
    read_by_user_id = Column(Integer, nullable=True)

    # Timestamps
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False, index=True)
    sent_at = Column(DateTime(timezone=True), nullable=True)  # When actually sent/delivered

    # Relationship
    lead = relationship("PowerDialerLead", backref="messages")

    __table_args__ = (
        Index('ix_lead_message_lead_created', 'lead_id', 'created_at'),
        Index('ix_lead_message_direction_status', 'direction', 'status'),
        Index('ix_lead_message_unread', 'is_read', 'direction'),  # For finding unread inbound
        Index('ix_lead_message_provider', 'message_provider', 'mac_mini_device_id'),  # For provider queries
    )


# =============================================================================
# MAC MINI IMESSAGE FLEET MANAGEMENT
# =============================================================================

class MacMiniDevice(Base):
    """
    Mac mini device in the iMessage fleet.

    Represents a single Mac mini running AppleScript to send iMessages.
    Each device has a unique phone number for SMS/iMessage sending.
    """
    __tablename__ = "mac_mini_devices"

    id = Column(Integer, primary_key=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    device_name = Column(String(50), nullable=False)
    hostname = Column(String(255), nullable=False, unique=True)
    phone_number = Column(String(50), nullable=False, unique=True)

    # Device status
    is_active = Column(Boolean, default=True, nullable=False)
    is_healthy = Column(Boolean, default=True, nullable=False, index=True)

    # Health tracking
    last_health_check = Column(DateTime(timezone=True), nullable=True)
    last_used_at = Column(DateTime(timezone=True), nullable=True, index=True)

    # Statistics
    total_messages_sent = Column(Integer, default=0, nullable=False)
    total_messages_failed = Column(Integer, default=0, nullable=False)

    # Timestamps
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    # Relationships
    health_logs = relationship("MacMiniHealthLog", backref="device", cascade="all, delete-orphan")

    __table_args__ = (
        Index('ix_mac_mini_device_health', 'is_active', 'is_healthy'),
        Index('ix_mac_mini_device_usage', 'last_used_at'),
    )


class MacMiniHealthLog(Base):
    """
    Health check log for Mac mini devices.

    Records all health checks to track device availability and performance.
    """
    __tablename__ = "mac_mini_health_log"

    id = Column(Integer, primary_key=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    device_id = Column(Integer, ForeignKey('mac_mini_devices.id', ondelete='CASCADE'), nullable=False)

    # Health check details
    check_type = Column(String(50), nullable=False)  # ssh, applescript, database
    status = Column(String(20), nullable=False)  # success, failed
    error_message = Column(Text, nullable=True)
    response_time_ms = Column(Integer, nullable=True)

    # Timestamp
    checked_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False, index=True)

    __table_args__ = (
        Index('ix_mac_mini_health_device_checked', 'device_id', 'checked_at'),
        Index('ix_mac_mini_health_status', 'status', 'checked_at'),
    )


class MacMiniCommand(Base):
    """
    Remote command queue for Mac Mini fleet devices.

    Commands are created by admins and polled by Mac Mini agents.
    Supports: restart_messages_app, reboot, run_diagnostic.
    """
    __tablename__ = "mac_mini_commands"

    id = Column(Integer, primary_key=True)
    device_id = Column(Integer, ForeignKey('mac_mini_devices.id', ondelete='CASCADE'), nullable=False)
    command_type = Column(String(50), nullable=False)  # restart_messages_app, reboot, run_diagnostic
    payload = Column(JSON, nullable=True)  # optional parameters
    status = Column(String(20), nullable=False, default='pending')  # pending, executing, completed, failed
    result = Column(JSON, nullable=True)  # execution output
    error_message = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index('ix_mac_mini_cmd_device_status', 'device_id', 'status'),
        Index('ix_mac_mini_cmd_status_created', 'status', 'created_at'),
    )


# =============================================================================
# FACILITY (MULTI-FACILITY TENANCY TIER — Epic 12)
# =============================================================================
# The new tenant tier between `organizations` and per-org data. Every
# organization has at least one facility (the "default"). Multi-facility
# orgs (Quadrant, Flyland, internal) can carve up their accounts, leads,
# calls, and users across multiple facilities. Single-facility orgs see
# no UX change — every existing record is auto-assigned to the default.
#
# Distinct from `DialerFacility` (below), which models power-dialer
# treatment centers. They are NOT the same concept. The dialer model may
# eventually gain a FK to this Facility, but that's Phase 3 work.

class Facility(Base):
    """Tenant-tier facility within an organization (Epic 12).

    Carries the per-facility identity (name, slug, default flag) that
    every fact table will eventually scope to. Created in migration 205.
    """

    __tablename__ = "facilities"

    # NOTE: id is stored as VARCHAR(36) (not native UUID) to match the
    # codebase-wide convention used by organizations.id, users-related FKs,
    # and DialerFacility.id. The default expression generates a UUID at
    # insert time so callers don't need to provide one.
    id = Column(
        String(36),
        primary_key=True,
        server_default=text("gen_random_uuid()::text"),
    )
    organization_id = Column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    name = Column(String(255), nullable=False)
    slug = Column(String(255), nullable=False)
    is_active = Column(Boolean, nullable=False, server_default=text("true"))
    # NOTE: `is_default` was dropped in migration 234. Org-level
    # attribution is now expressed via facility_id IS NULL on dependent
    # rows; there is no longer a "default facility" row. Org-wide users
    # are identified by OrganizationMember.role / UserFacilityAssignment.
    archived_at = Column(DateTime(timezone=True), nullable=True)
    # Behavioral-health facility attributes (Epic 12 — benchmarks). Captured
    # now so the data accumulates; auto-tuning benchmark bands from capacity
    # (e.g. CPL targets scaled by bed count) is a future epic, not wired yet.
    bed_count = Column(Integer, nullable=True)
    level_of_care = Column(String(64), nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at = Column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "slug", name="uq_facilities_org_slug"),
        # is_default partial unique index also dropped in migration 234.
        Index("ix_facilities_organization_id", "organization_id"),
    )


class UserFacilityAssignment(Base):
    """Per-user, per-facility role assignment (Epic 12).

    Drives the JWT's facility_access claim (Phase 1.1) and the route-guard
    role checks (Phase 1.2). Org-level admins (organization_members.role =
    'admin') get implicit access to every facility in their org and do NOT
    need rows in this table.
    """

    __tablename__ = "user_facility_assignments"

    id = Column(
        String(36),
        primary_key=True,
        server_default=text("gen_random_uuid()::text"),
    )
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    facility_id = Column(
        String(36),
        ForeignKey("facilities.id", ondelete="CASCADE"),
        nullable=False,
    )
    role = Column(String(20), nullable=False)
    assigned_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at = Column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    __table_args__ = (
        UniqueConstraint(
            "user_id", "facility_id", name="uq_user_facility_assignment"
        ),
        sa.CheckConstraint(
            "role IN ('viewer','editor','admin')",
            name="ck_user_facility_assignment_role",
        ),
        Index("ix_ufa_user_id", "user_id"),
        Index("ix_ufa_facility_id", "facility_id"),
    )


class CtmSourceFacilityMapping(Base):
    """Per-(org, tracking_source) → facility mapping (Epic 12 Phase 8a).

    Lets the Settings → Facilities CTM section attribute calls based on
    `call_level_data.tracking_source` (the CTM source label, e.g.
    "Google Ads CTC", "Maple Moon Website") rather than CTM's
    tracking-number sync.

    `organization_ctm_tracking_numbers.facility_id` still exists for
    other read-paths; this table is purely the workbench's mapping store.
    """

    __tablename__ = "ctm_source_facility_mappings"

    id = Column(
        String(36),
        primary_key=True,
        server_default=text("gen_random_uuid()::text"),
    )
    organization_id = Column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    tracking_source = Column(String(255), nullable=False)
    facility_id = Column(
        String(36),
        ForeignKey("facilities.id", ondelete="CASCADE"),
        nullable=False,
    )
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at = Column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "tracking_source", name="uq_ctm_source_org"),
    )


class FacilityRecommendationDismissal(Base):
    """Persistent rejection of a fuzzy-matched facility recommendation.

    The Settings → Facilities workbench generates two kinds of
    recommendations: "this account looks like an existing facility" and
    "create a new facility for this cluster of accounts." Without this
    table the operator sees the same suggestion on every page load.

    Migration 231 creates the table + dedupe unique index. The
    recommendation service filters dismissed rows out of its output.
    """

    __tablename__ = "facility_recommendation_dismissals"

    id = Column(
        String(36),
        primary_key=True,
        server_default=text("gen_random_uuid()::text"),
    )
    organization_id = Column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    # 'existing_match' or 'new_proposal' — enforced via CHECK in the migration.
    kind = Column(String(32), nullable=False)
    platform = Column(String(16), nullable=True)
    account_id = Column(String(64), nullable=True)
    facility_id = Column(
        String(36),
        ForeignKey("facilities.id", ondelete="CASCADE"),
        nullable=True,
    )
    proposed_name = Column(String(255), nullable=True)
    dismissed_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    dismissed_at = Column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class FacilityCampaignOverride(Base):
    """Campaign-level facility override (Epic 12 Phase 2.5b).

    Lets a single ad account serve multiple facilities, partitioned by
    campaign. Used when internal-org (or any multi-facility org) runs
    campaigns for two facilities through one shared Meta/Google account.

    Resolution: campaign-level override beats account-level default.
    Phase 2.5's FacilityResolver consumes this table; Phase 3 read paths
    pass the resolver's `(default_accounts, override_campaigns)` tuple
    into their `WHERE account_id IN … OR campaign_id IN …` clauses.

    Created empty in migration 211. Phase 2.5c migration 212 seeds rows
    for internal-org campaigns whose owning customer is not in the same
    facility's customer_ids list. Phase 2b admin UI lets humans edit.
    """

    __tablename__ = "facility_campaign_overrides"

    id = Column(
        String(36),
        primary_key=True,
        server_default=text("gen_random_uuid()::text"),
    )
    organization_id = Column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    facility_id = Column(
        String(36),
        ForeignKey("facilities.id", ondelete="CASCADE"),
        nullable=False,
    )
    platform = Column(String(10), nullable=False)  # 'google' or 'meta'
    account_id = Column(String(64), nullable=False)
    campaign_id = Column(String(64), nullable=False)
    campaign_name = Column(String(255), nullable=True)
    is_active = Column(Boolean, nullable=False, server_default=text("true"))
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    __table_args__ = (
        sa.CheckConstraint(
            "platform IN ('google','meta')",
            name="ck_fco_platform_valid",
        ),
        UniqueConstraint(
            "platform",
            "account_id",
            "campaign_id",
            name="uq_fco_one_facility_per_campaign",
        ),
    )


class FacilityLeadSourceOverride(Base):
    """Per-org SF lead-source → facility mapping (Epic 12 Phase 2.4).

    Routes Salesforce leads to facilities based on the SF `lead_source`
    string, with an optional secondary discriminator for sources that
    need to split. `filter_field` + `filter_value` are paired — either
    both set (conditional mapping) or both NULL (unconditional).

    Resolution: FacilityResolver.resolve_lead_source_to_facility looks
    up (org_id, source_value) first with the request's filter_context;
    falls back to org default if no row matches.

    Table starts empty. Multi-facility orgs populate via the Phase 2b
    Facilities admin page.
    """

    __tablename__ = "facility_lead_source_overrides"

    id = Column(
        String(36),
        primary_key=True,
        server_default=text("gen_random_uuid()::text"),
    )
    organization_id = Column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    facility_id = Column(
        String(36),
        ForeignKey("facilities.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_value = Column(String(255), nullable=False)
    filter_field = Column(String(64), nullable=True)
    filter_value = Column(String(255), nullable=True)
    is_active = Column(Boolean, nullable=False, server_default=text("true"))
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    __table_args__ = (
        sa.CheckConstraint(
            "(filter_field IS NULL) = (filter_value IS NULL)",
            name="ck_flso_filter_field_value_paired",
        ),
    )


class FacilityGoal(Base):
    """Per-facility per-metric goals (Epic 12 Phase 5.5).

    Each row is a goal that was active over a specific date range.
    Goals are versioned — when a target is updated, the old row's
    `effective_to` is set to today and a new row is created. Historical
    lookup is preserved.

    Consumed by:
      - Benchmark dashboard: overlay target reference lines per metric.
      - Analyst tool: answer "are we on target?" questions.
      - Per-facility dashboards: "actual vs target" widget.
    """

    __tablename__ = "facility_goals"

    id = Column(
        String(36),
        primary_key=True,
        server_default=text("gen_random_uuid()::text"),
    )
    organization_id = Column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    facility_id = Column(
        String(36),
        ForeignKey("facilities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    metric = Column(String(64), nullable=False)  # cpl, spend_cap, leads_target, admit_rate, conversion_rate
    target_value = Column(Numeric(14, 4), nullable=False)
    period = Column(String(10), nullable=False)  # weekly | monthly | quarterly
    effective_from = Column(Date, nullable=False)
    effective_to = Column(Date, nullable=True)  # NULL = current
    is_active = Column(Boolean, nullable=False, server_default=text("true"))
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    __table_args__ = (
        sa.CheckConstraint(
            "period IN ('weekly', 'monthly', 'quarterly')",
            name="ck_facility_goals_period",
        ),
        Index(
            "idx_facility_goals_lookup",
            "facility_id",
            "metric",
            "is_active",
        ),
    )


class KpiThresholdOverride(Base):
    """Per-tenant override of the global KPI good/bad bands (Epic 12 — benchmarks).

    The global rubric lives in `app/llm/kpi_baselines.yaml` and is applied by
    `kpi_baselines.classify()`. This table lets an org redefine "what good/bad
    means" for a (platform, metric), with an optional per-facility override.

    Resolution order at read time (see `BaselineResolver` in kpi_baselines.py):
        facility override (facility_id = X) → org override (facility_id IS NULL)
        → global YAML default.

    Distinct from `FacilityGoal` (a single target *value* to hit) — this stores
    the full 4-tier band structure (excellent/good/review/action) the analyst,
    Pulse, and confidence chips already consume. Current-only (not versioned):
    a band override is a config preference; `log_audit` records change history.
    """

    __tablename__ = "kpi_threshold_overrides"

    id = Column(
        String(36),
        primary_key=True,
        server_default=text("gen_random_uuid()::text"),
    )
    organization_id = Column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # NULL = org-wide default override; non-null = facility-specific override.
    facility_id = Column(
        String(36),
        ForeignKey("facilities.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    platform = Column(String(32), nullable=False)  # google_ads | meta_ads | ctm | salesforce
    metric = Column(String(64), nullable=False)
    # Ordered list of {tier, min, max, label} — same shape as kpi_baselines.yaml.
    bands = Column(JSONB, nullable=False)
    # Usually inherited from the YAML metric block; allow override.
    direction = Column(String(20), nullable=True)  # higher_is_better | lower_is_better
    rationale = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, server_default=text("true"))
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    __table_args__ = (
        # One active override per scope+metric. COALESCE because Postgres
        # treats NULLs as distinct in a unique index, so a plain unique on
        # facility_id wouldn't dedupe org-level rows.
        Index(
            "uq_kpi_threshold_scope",
            "organization_id",
            text("COALESCE(facility_id, '')"),
            "platform",
            "metric",
            unique=True,
            postgresql_where=text("is_active"),
        ),
        Index(
            "idx_kpi_threshold_lookup",
            "organization_id",
            "facility_id",
            "platform",
            "metric",
            "is_active",
        ),
    )


class OrgEconomicTarget(Base):
    """Org-wide economic anchors the owner sets (Epic 12 — benchmarks economics).

    The facility owner tells Clarion their *business* targets — what an admit is
    allowed to cost, how many admits/month they need, the expected lead→admit
    rate, a spend ceiling. Clarion back-calculates acceptable upstream costs
    (CPL/CPC ceilings, required lead volume, suggested budget) from these and the
    org's own measured funnel conversion rates, so it can judge metrics against
    the customer's economics rather than the generic behavioral-health rubric.

    ORG-WIDE only (no facility_id) by product decision — distinct from:
      - `FacilityGoal` (per-facility, versioned, single metric target value)
      - `KpiThresholdOverride` (the 4-tier good/bad band structure)

    Current-only (not versioned): an anchor is a config preference. One active
    row per (org, metric). `log_audit` records change history. Metric ids:
    target_cost_per_admit (usd), monthly_admit_goal (count), target_admit_rate
    (percent), spend_cap (usd / month).
    """

    __tablename__ = "org_economic_targets"

    id = Column(
        String(36),
        primary_key=True,
        server_default=text("gen_random_uuid()::text"),
    )
    organization_id = Column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    metric = Column(String(64), nullable=False)
    target_value = Column(Numeric(14, 4), nullable=False)
    is_active = Column(Boolean, nullable=False, server_default=text("true"))
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    __table_args__ = (
        # One active anchor per (org, metric).
        Index(
            "uq_org_economic_target",
            "organization_id",
            "metric",
            unique=True,
            postgresql_where=text("is_active"),
        ),
    )


# =============================================================================
# DIALER FACILITIES (POWER DIALER TREATMENT CENTERS)
# =============================================================================
# Renamed from `Facility` / `facilities` to `DialerFacility` / `dialer_facilities`
# in migration 204. The name `Facility` is now used by the tenant-tier model
# above for the multi-facility architecture epic.

class DialerFacility(Base):
    """
    Dialer-facility entity for managing treatment centers in the power dialer.

    Facilities are independent entities with their own transfer numbers and NPI.
    Reps are assigned to facilities via the FacilityRep junction table.
    """
    __tablename__ = "dialer_facilities"

    id = Column(String(36), primary_key=True)  # UUID
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    name = Column(String(255), nullable=False, unique=True, index=True)
    transfer_number = Column(String(20), nullable=True)  # CTM queue number (legacy)
    external_transfer_number = Column(String(20), nullable=True)  # For rep-initiated call transfers to facility call centers
    npi = Column(String(10), nullable=True)  # 10-digit National Provider Identifier
    is_active = Column(Boolean, default=True, nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    created_by = Column(Integer, nullable=True)  # User ID who created (no FK - cross-db)

    # Relationship to rep assignments
    rep_assignments = relationship("FacilityRep", back_populates="facility", cascade="all, delete-orphan")

    __table_args__ = (
        Index('ix_dialer_facilities_active_name', 'is_active', 'name'),
    )


class FacilityRep(Base):
    """
    Junction table linking dialer-facilities to reps.

    Tracks which reps are assigned to which dialer facilities for lead routing
    and call transfers in the power dialer.
    """
    __tablename__ = "facility_reps"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    facility_id = Column(String(36), ForeignKey('dialer_facilities.id', ondelete='CASCADE'), nullable=False, index=True)
    rep_id = Column(Integer, nullable=False, index=True)  # User ID (no FK - cross-db)
    assigned_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    assigned_by = Column(Integer, nullable=True)  # User ID who assigned (no FK - cross-db)
    is_active = Column(Boolean, default=True, nullable=False)

    # Relationship back to the dialer facility
    facility = relationship("DialerFacility", back_populates="rep_assignments")

    __table_args__ = (
        UniqueConstraint('facility_id', 'rep_id', name='uq_facility_rep'),
        Index('ix_facility_reps_active', 'facility_id', 'is_active'),
        Index('ix_facility_reps_rep_active', 'rep_id', 'is_active'),
    )


# =============================================================================
# FACILITY REP ASSIGNMENTS (LEGACY - LINKS REPS TO FACILITIES FROM LEADS)
# =============================================================================

class FacilityRepAssignmentDB(Base):
    """
    Links reps to facilities. Facilities come from power_dialer_leads.facility_name.

    This is a simple many-to-many relationship between facility names and rep IDs.
    No need to duplicate facility data - we just reference the facility_name string.
    """
    __tablename__ = "facility_rep_assignments"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)

    # Facility name (matches power_dialer_leads.facility_name)
    facility_name = Column(String(255), nullable=False, index=True)

    # Rep info
    rep_id = Column(Integer, nullable=False, index=True)  # User ID (no FK - cross-db)
    rep_name = Column(String(255), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint('facility_name', 'rep_id', name='uq_facility_rep_assignment'),
        Index('ix_facility_rep_facility_name', 'facility_name'),
        Index('ix_facility_rep_rep_id', 'rep_id'),
    )


# =============================================================================
# PER-REP DIALER SESSIONS (INDEPENDENT DIALER STATE PER REP)
# =============================================================================

class RepDialerSessionDB(Base):
    """
    Tracks each rep's independent dialer session state.

    Each rep has their own dialer session that runs independently.
    When a rep starts their dialer, only their leads are processed.
    Admin dashboard monitors all sessions in real-time.
    """
    __tablename__ = "rep_dialer_sessions"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    rep_id = Column(Integer, nullable=False, unique=True, index=True)  # User ID (no FK - cross-db)

    # Session state
    status = Column(String(20), default='stopped', nullable=False, index=True)  # running, paused, stopped
    is_available = Column(Boolean, default=False, nullable=False)  # Auto-pause when false

    # Stats (reset daily or on session start)
    active_calls = Column(Integer, default=0, nullable=False)
    completed_today = Column(Integer, default=0, nullable=False)
    transferred_today = Column(Integer, default=0, nullable=False)
    no_answers_today = Column(Integer, default=0, nullable=False)

    # Timestamps
    started_at = Column(DateTime(timezone=True), nullable=True)
    paused_at = Column(DateTime(timezone=True), nullable=True)
    last_call_at = Column(DateTime(timezone=True), nullable=True)
    stats_reset_at = Column(DateTime(timezone=True), nullable=True)

    # Rep config (cached from user for quick access)
    transfer_phone = Column(String(50), nullable=True)
    ctm_queue_number = Column(String(50), nullable=True)  # Rep's dedicated CTM tracking number
    rep_name = Column(String(255), nullable=True)

    # Age group selection for dialing
    selected_age_group = Column(String(20), default='all')  # 'new', 'recent', 'older', 'stale', 'all'

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationship to active calls
    active_calls_rel = relationship("RepActiveCallDB", back_populates="session", cascade="all, delete-orphan")

    __table_args__ = (
        Index('ix_rep_dialer_sessions_status_available', 'status', 'is_available'),
    )


class RepActiveCallDB(Base):
    """
    Real-time call tracking for admin dashboard.

    Tracks active calls per rep for the admin dashboard to display
    which reps are on calls and call details.
    """
    __tablename__ = "rep_active_calls"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    rep_id = Column(Integer, nullable=False, index=True)  # User ID (no FK - cross-db)
    session_id = Column(Integer, ForeignKey('rep_dialer_sessions.id', ondelete='SET NULL'), nullable=True, index=True)

    # Call identifiers
    call_sid = Column(String(50), nullable=False, unique=True, index=True)
    lead_id = Column(Integer, nullable=True)  # No FK - power_dialer_leads may be in different DB

    # Phone numbers
    from_number = Column(String(50), nullable=True)
    to_number = Column(String(50), nullable=True)

    # Status tracking
    status = Column(String(30), nullable=False, index=True)  # dialing, ringing, answered, transferred, completed
    started_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    answered_at = Column(DateTime(timezone=True), nullable=True)
    transferred_at = Column(DateTime(timezone=True), nullable=True)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    duration_seconds = Column(Integer, nullable=True)

    # Lead context (denormalized for quick dashboard display)
    lead_name = Column(String(255), nullable=True)
    lead_state = Column(String(10), nullable=True)
    facility_name = Column(String(255), nullable=True)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    # Relationships
    session = relationship("RepDialerSessionDB", back_populates="active_calls_rel")
    # Note: No relationship to PowerDialerLead - may be in different database

    __table_args__ = (
        Index('ix_rep_active_calls_rep_status', 'rep_id', 'status'),
    )


# =============================================================================
# B.E.N. (BENEFITS ELIGIBILITY NAVIGATOR) MODELS
# =============================================================================

class BenPayer(Base):
    """Reference table of supported insurance payers for B.E.N."""
    __tablename__ = "ben_payers"

    id = Column(String(50), primary_key=True)  # Stedi payer ID (e.g., "AETNA", "BCBS")
    name = Column(String(255), nullable=False)  # Display name
    alternate_names = Column(JSONB, nullable=True)  # Other names this payer goes by
    eligibility_supported = Column(Boolean, default=True)  # Supports 270/271 eligibility checks
    claims_supported = Column(Boolean, default=False)  # Supports claims submission
    enrollment_required = Column(Boolean, default=False)  # Requires enrollment before use
    notes = Column(Text, nullable=True)  # Payer-specific notes
    logo_url = Column(String(500), nullable=True)  # Payer logo URL
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class BenPatient(Base):
    """Patient demographics for insurance eligibility verification"""
    __tablename__ = "ben_patients"

    id = Column(String(36), primary_key=True)  # UUID
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    lead_id = Column(String(36), nullable=True, index=True)  # FK to CRM leads (optional)

    # Demographics (required for eligibility check) — encrypted at rest
    first_name = Column(EncryptedString, nullable=False)
    last_name = Column(EncryptedString, nullable=False)
    date_of_birth = Column(EncryptedDate, nullable=False)
    gender = Column(String(10), nullable=True)  # M, F, U

    # Optional identifiers — encrypted at rest
    ssn_last_four = Column(EncryptedString, nullable=True)  # Last 4 of SSN

    # Contact info — encrypted at rest
    phone = Column(EncryptedString, nullable=True)
    email = Column(EncryptedString, nullable=True)

    # Address — encrypted at rest
    address_line1 = Column(EncryptedString, nullable=True)
    address_line2 = Column(EncryptedString, nullable=True)
    city = Column(EncryptedString, nullable=True)
    state = Column(String(2), nullable=True)  # State code (e.g., "FL") — NOT encrypted (needed for geo queries)
    zip_code = Column(EncryptedString, nullable=True)

    # HMAC-SHA256 hash columns for exact-match search
    first_name_hash = Column(String(64), nullable=True)
    last_name_hash = Column(String(64), nullable=True)
    dob_hash = Column(String(64), nullable=True)
    phone_hash = Column(String(64), nullable=True)
    email_hash = Column(String(64), nullable=True)
    ssn_last_four_hash = Column(String(64), nullable=True)

    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    created_by = Column(String(36), nullable=True)  # User who created the record

    # Relationships
    policies = relationship("BenInsurancePolicy", back_populates="patient", cascade="all, delete-orphan")
    eligibility_checks = relationship("BenEligibilityCheck", back_populates="patient", cascade="all, delete-orphan")

    __table_args__ = (
        Index('ix_ben_patient_first_name_hash', 'first_name_hash'),
        Index('ix_ben_patient_last_name_hash', 'last_name_hash'),
        Index('ix_ben_patient_phone_hash', 'phone_hash'),
        Index('ix_ben_patient_email_hash', 'email_hash'),
    )


class BenInsurancePolicy(Base):
    """Insurance policy/card information for patients"""
    __tablename__ = "ben_insurance_policies"

    id = Column(String(36), primary_key=True)  # UUID
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    patient_id = Column(String(36), ForeignKey('ben_patients.id', ondelete='CASCADE'), nullable=False, index=True)

    # Payer info
    payer_id = Column(String(50), ForeignKey('ben_payers.id'), nullable=True)  # Stedi payer ID
    payer_name = Column(String(255), nullable=False)  # Insurance company name

    # Card info (as written on insurance card) — encrypted at rest
    member_id = Column(EncryptedString, nullable=False)  # Member/subscriber ID
    group_number = Column(EncryptedString, nullable=True)
    plan_name = Column(String(255), nullable=True)
    plan_type = Column(String(50), nullable=True)  # PPO, HMO, EPO, POS, etc.

    # Subscriber info (if patient is dependent) — encrypted at rest
    subscriber_relationship = Column(String(20), default='self')  # self, spouse, child, other
    subscriber_first_name = Column(EncryptedString, nullable=True)
    subscriber_last_name = Column(EncryptedString, nullable=True)
    subscriber_dob = Column(EncryptedDate, nullable=True)

    # Policy dates
    policy_start_date = Column(Date, nullable=True)
    policy_end_date = Column(Date, nullable=True)

    # Priority
    is_primary = Column(Boolean, default=True)  # Primary vs secondary insurance

    # HMAC-SHA256 hash column for exact-match search
    member_id_hash = Column(String(64), nullable=True)

    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    patient = relationship("BenPatient", back_populates="policies")
    payer = relationship("BenPayer")
    eligibility_checks = relationship("BenEligibilityCheck", back_populates="policy", cascade="all, delete-orphan")

    __table_args__ = (
        Index('ix_ben_policy_payer', 'payer_id'),
        Index('ix_ben_policy_member_hash', 'member_id_hash'),
    )


class BenEligibilityCheck(Base):
    """
    VOB requests and responses with summary fields for fast UI access.

    Hybrid approach:
    - Raw JSON for complete data preservation
    - Summary fields for fast queries
    - Normalized benefits in separate table for drill-down
    """
    __tablename__ = "ben_eligibility_checks"

    id = Column(String(36), primary_key=True)  # UUID
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    patient_id = Column(String(36), ForeignKey('ben_patients.id', ondelete='CASCADE'), nullable=False, index=True)
    policy_id = Column(String(36), ForeignKey('ben_insurance_policies.id', ondelete='CASCADE'), nullable=False, index=True)

    # Request info
    requested_by = Column(String(36), nullable=True)  # User who ran the check
    service_type_codes = Column(ARRAY(Text), nullable=True)  # STCs requested (e.g., ["MH", "AI", "30"])
    date_of_service = Column(Date, nullable=True)  # Proposed treatment date

    # Provider/Facility info used in request (for accurate network determination)
    provider_npi_used = Column(String(10), nullable=True)  # NPI sent in 270 request
    provider_name_used = Column(String(255), nullable=True)  # Facility name sent
    provider_taxonomy_used = Column(String(20), nullable=True)  # Taxonomy code sent

    # Stedi tracking
    stedi_eligibility_search_id = Column(String(255), nullable=True, index=True)
    stedi_trace_id = Column(String(255), nullable=True)

    # Raw request/response (never lose data) — encrypted at rest
    request_payload = Column(EncryptedJSON, nullable=True)  # Raw 270 request JSON
    response_payload = Column(EncryptedJSON, nullable=True)  # Raw 271 response JSON

    # Status
    status = Column(String(20), nullable=False, default='pending', index=True)  # pending, success, error, timeout
    error_code = Column(String(20), nullable=True)
    error_message = Column(Text, nullable=True)

    # =========================================================================
    # SUMMARY FIELDS (computed on save for fast UI access)
    # =========================================================================

    # Coverage status
    is_active = Column(Boolean, nullable=True)  # Is coverage currently active?
    coverage_status = Column(String(50), nullable=True)  # Active, Inactive, Unknown, Mixed
    # Plan-status matcher outcome (ClickUp 86e12jq67) — resolves which planStatus[]
    # entry in the 271 corresponds to the *entered* policy, so multi-plan 271s don't
    # silently report Active when the entered plan is actually Inactive. Null on rows
    # parsed before the matcher shipped.
    matched_plan_status = Column(String(20), nullable=True)  # Active, Inactive, Mixed, Unknown
    matched_plan_details = Column(String(255), nullable=True)  # planDetails string of the matched entry
    other_active_plans = Column(JSONB, nullable=True)  # list of {plan_details, status, status_code, service_type_codes} for other Actives

    # ASO (Administrative Services Only / self-insured trust) detection. Set true
    # when the 271 confirms Active + network but has no benefit cost data and an
    # EB*U "Contact Following Entity" segment — the trust's SPD owns benefits,
    # not the carrier's claims system. UI surfaces a dedicated banner with
    # group number, plan name, and customer-service phone for these checks.
    is_aso = Column(Boolean, nullable=True, index=True)

    # Payer AAA rejection surfacing — when Stedi/payer returns an AAA error
    # (e.g. code 75 "Subscriber/Insured Not Found"), the agent needs to know the
    # lookup was rejected and what to fix. Null on Active/Inactive/Mixed/Unknown rows.
    payer_error_code = Column(String(20), nullable=True)  # AAA code: 71/72/73/75/42/80/43/51/65/...
    payer_error_description = Column(Text, nullable=True)  # Raw AAA description from Stedi
    payer_error_resolution = Column(Text, nullable=True)  # Stedi's possibleResolutions text
    payer_error_location = Column(String(20), nullable=True)  # 'top' | 'subscriber' | 'payer'

    plan_name = Column(String(255), nullable=True)  # Plan name from response
    plan_type = Column(String(50), nullable=True)  # PPO, HMO, etc.
    plan_begin_date = Column(Date, nullable=True)
    plan_end_date = Column(Date, nullable=True)

    # Subscriber info from response — encrypted at rest
    subscriber_name = Column(EncryptedString, nullable=True)
    subscriber_member_id = Column(EncryptedString, nullable=True)
    subscriber_group_number = Column(String(100), nullable=True)
    subscriber_address = Column(JSONB, nullable=True)
    subscriber_dob_from_response = Column(EncryptedDate, nullable=True)
    subscriber_gender_from_response = Column(String(10), nullable=True)
    subscriber_phone = Column(EncryptedString, nullable=True)  # Phone from 271 response
    subscriber_email = Column(EncryptedString, nullable=True)  # Email from 271 response

    # Dependent info — encrypted at rest
    dependent_name = Column(EncryptedString, nullable=True)
    dependent_relationship = Column(String(50), nullable=True)
    dependent_dob_from_response = Column(EncryptedDate, nullable=True)
    dependent_address = Column(JSONB, nullable=True)

    # Payer info from response
    payer_name_from_response = Column(String(255), nullable=True)
    payer_id_from_response = Column(String(100), nullable=True)
    payer_contact_info = Column(JSONB, nullable=True)

    # Additional plan details
    plan_number = Column(String(100), nullable=True)
    group_number_from_response = Column(String(100), nullable=True)
    group_name = Column(String(255), nullable=True)
    plan_description = Column(Text, nullable=True)
    plan_network_id = Column(String(100), nullable=True)
    plan_network_description = Column(String(255), nullable=True)
    eligibility_begin_date = Column(Date, nullable=True)
    eligibility_end_date = Column(Date, nullable=True)

    # Individual deductible (in-network)
    ind_deductible_total = Column(Float, nullable=True)
    ind_deductible_met = Column(Float, nullable=True)
    ind_deductible_remaining = Column(Float, nullable=True)

    # Family deductible (in-network)
    fam_deductible_total = Column(Float, nullable=True)
    fam_deductible_met = Column(Float, nullable=True)
    fam_deductible_remaining = Column(Float, nullable=True)

    # Individual out-of-pocket max (in-network)
    ind_oop_max = Column(Float, nullable=True)
    ind_oop_met = Column(Float, nullable=True)
    ind_oop_remaining = Column(Float, nullable=True)

    # Family out-of-pocket max (in-network)
    fam_oop_max = Column(Float, nullable=True)
    fam_oop_met = Column(Float, nullable=True)
    fam_oop_remaining = Column(Float, nullable=True)

    # Copay/coinsurance (general)
    copay_amount = Column(Float, nullable=True)
    coinsurance_percent = Column(Integer, nullable=True)  # e.g., 20 for 20%

    # Mental Health specific (if returned)
    mh_copay = Column(Float, nullable=True)
    mh_coinsurance_percent = Column(Integer, nullable=True)
    mh_inpatient_days_allowed = Column(Integer, nullable=True)
    mh_inpatient_days_used = Column(Integer, nullable=True)
    mh_inpatient_days_remaining = Column(Integer, nullable=True)
    mh_outpatient_visits_allowed = Column(Integer, nullable=True)
    mh_outpatient_visits_used = Column(Integer, nullable=True)
    mh_outpatient_visits_remaining = Column(Integer, nullable=True)

    # Substance Abuse specific (if returned)
    sa_copay = Column(Float, nullable=True)
    sa_coinsurance_percent = Column(Integer, nullable=True)
    sa_inpatient_days_allowed = Column(Integer, nullable=True)
    sa_inpatient_days_used = Column(Integer, nullable=True)
    sa_inpatient_days_remaining = Column(Integer, nullable=True)
    sa_detox_days_allowed = Column(Integer, nullable=True)
    sa_detox_days_used = Column(Integer, nullable=True)
    sa_detox_days_remaining = Column(Integer, nullable=True)

    # Out-of-Network Deductibles
    ind_deductible_oon_total = Column(Float, nullable=True)
    ind_deductible_oon_met = Column(Float, nullable=True)
    ind_deductible_oon_remaining = Column(Float, nullable=True)
    fam_deductible_oon_total = Column(Float, nullable=True)
    fam_deductible_oon_met = Column(Float, nullable=True)
    fam_deductible_oon_remaining = Column(Float, nullable=True)

    # Out-of-Network OOP Max
    ind_oop_oon_max = Column(Float, nullable=True)
    ind_oop_oon_met = Column(Float, nullable=True)
    ind_oop_oon_remaining = Column(Float, nullable=True)
    fam_oop_oon_max = Column(Float, nullable=True)
    fam_oop_oon_met = Column(Float, nullable=True)
    fam_oop_oon_remaining = Column(Float, nullable=True)

    # Out-of-Network Copay/Coinsurance
    copay_oon_amount = Column(Float, nullable=True)
    coinsurance_oon_percent = Column(Integer, nullable=True)
    mh_copay_oon = Column(Float, nullable=True)
    mh_coinsurance_oon_percent = Column(Integer, nullable=True)
    sa_copay_oon = Column(Float, nullable=True)
    sa_coinsurance_oon_percent = Column(Integer, nullable=True)

    # Out-of-Network Day/Visit Limits
    mh_inpatient_days_oon_allowed = Column(Integer, nullable=True)
    mh_inpatient_days_oon_remaining = Column(Integer, nullable=True)
    mh_outpatient_visits_oon_allowed = Column(Integer, nullable=True)
    mh_outpatient_visits_oon_remaining = Column(Integer, nullable=True)
    sa_inpatient_days_oon_allowed = Column(Integer, nullable=True)
    sa_inpatient_days_oon_remaining = Column(Integer, nullable=True)
    sa_detox_days_oon_allowed = Column(Integer, nullable=True)
    sa_detox_days_oon_remaining = Column(Integer, nullable=True)

    # Hospital/Facility Copays
    hospital_inpatient_copay = Column(Float, nullable=True)
    hospital_inpatient_coinsurance = Column(Integer, nullable=True)
    hospital_outpatient_copay = Column(Float, nullable=True)
    hospital_outpatient_coinsurance = Column(Integer, nullable=True)
    urgent_care_copay = Column(Float, nullable=True)
    er_copay = Column(Float, nullable=True)

    # Pharmacy Benefits
    pharmacy_deductible = Column(Float, nullable=True)
    pharmacy_deductible_remaining = Column(Float, nullable=True)
    rx_generic_copay = Column(Float, nullable=True)
    rx_brand_copay = Column(Float, nullable=True)
    rx_specialty_copay = Column(Float, nullable=True)
    rx_mail_order_copay = Column(Float, nullable=True)
    pbm_name = Column(String(255), nullable=True)
    pbm_phone = Column(String(50), nullable=True)
    pbm_member_id = Column(String(100), nullable=True)
    drug_formulary_number = Column(String(100), nullable=True)

    # Administered by (BlueCard / delegated plan administrator)
    administered_by_name = Column(String(255), nullable=True)
    administered_by_id = Column(String(50), nullable=True)

    # Carve-outs
    mh_carveout_name = Column(String(255), nullable=True)
    mh_carveout_phone = Column(String(50), nullable=True)
    mh_carveout_member_id = Column(String(100), nullable=True)
    sa_carveout_name = Column(String(255), nullable=True)
    sa_carveout_phone = Column(String(50), nullable=True)
    sa_carveout_member_id = Column(String(100), nullable=True)

    # Lifetime/Annual Limits
    lifetime_max = Column(Float, nullable=True)
    lifetime_remaining = Column(Float, nullable=True)
    annual_benefit_max = Column(Float, nullable=True)
    annual_benefit_remaining = Column(Float, nullable=True)

    # Residential/PHP/IOP
    residential_days_allowed = Column(Integer, nullable=True)
    residential_days_used = Column(Integer, nullable=True)
    residential_days_remaining = Column(Integer, nullable=True)
    residential_copay = Column(Float, nullable=True)
    residential_coinsurance = Column(Integer, nullable=True)
    php_days_allowed = Column(Integer, nullable=True)
    php_days_remaining = Column(Integer, nullable=True)
    php_copay = Column(Float, nullable=True)
    iop_days_allowed = Column(Integer, nullable=True)
    iop_days_remaining = Column(Integer, nullable=True)
    iop_copay = Column(Float, nullable=True)

    # Medicare/Medicaid
    medicare_part = Column(String(10), nullable=True)
    medicare_mbi = Column(String(50), nullable=True)
    medicaid_recipient_id = Column(String(100), nullable=True)
    is_medicare = Column(Boolean, nullable=True, default=False)
    is_medicaid = Column(Boolean, nullable=True, default=False)
    is_managed_care = Column(Boolean, nullable=True, default=False)

    # Coordination of Benefits
    cob_indicator = Column(String(50), nullable=True)
    other_insurance_info = Column(JSONB, nullable=True)

    # Authorization
    prior_auth_required = Column(Boolean, nullable=True)
    prior_auth_phone = Column(String(20), nullable=True)
    referral_required = Column(Boolean, nullable=True)

    # Pre-computed UI-friendly summary (for quick display)
    summary_json = Column(JSONB, nullable=True)

    # Payer notes/messages
    payer_notes = Column(Text, nullable=True)

    # HMO/EPO non-affiliated remap signal — set when the plan has no real OON
    # tier (HM/HN/EP) AND the payer flagged the transaction non-affiliated.
    # UI uses these to render the "not contracted" banner above the In/Out tabs.
    provider_affiliation_status = Column(String(20), nullable=True)  # "affiliated" | "non_affiliated"
    plan_is_hmo_like = Column(Boolean, nullable=True)
    non_affiliated_remap_applied = Column(Boolean, nullable=True)

    # Team features
    assigned_to = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True, index=True)
    priority = Column(String(20), default='normal')  # urgent, high, normal, low
    tags = Column(ARRAY(Text), default=[])
    internal_notes = Column(Text, nullable=True)
    workflow_status = Column(String(30), default='new')  # new, in_review, pending_auth, approved, denied, completed
    # Internal placement-friendliness ranking — set by rep_admin only.
    # Allowed values: tier_1, tier_2, tier_3, tier_4, tier_5 (NULL = unranked).
    policy_ranking = Column(String(10), nullable=True, index=True)
    due_date = Column(Date, nullable=True)
    last_activity_at = Column(DateTime, default=datetime.utcnow)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    response_received_at = Column(DateTime, nullable=True)

    # Relationships
    patient = relationship("BenPatient", back_populates="eligibility_checks")
    policy = relationship("BenInsurancePolicy", back_populates="eligibility_checks")
    benefits = relationship("BenBenefit", back_populates="eligibility_check", cascade="all, delete-orphan")
    history = relationship("BenCheckHistory", back_populates="eligibility_check", cascade="all, delete-orphan")
    notes = relationship("BenCheckNote", back_populates="eligibility_check", cascade="all, delete-orphan")
    assignee = relationship("User", foreign_keys=[assigned_to])

    __table_args__ = (
        Index('ix_ben_check_status', 'status'),
        Index('ix_ben_check_created', 'created_at'),
        Index('ix_ben_check_workflow_status', 'workflow_status'),
        Index('ix_ben_check_priority', 'priority'),
        Index('ix_ben_check_policy_ranking', 'policy_ranking'),
    )


class BenBenefit(Base):
    """
    Normalized storage of benefitsInformation array entries.

    Each row represents one benefit entry from the 271 response.
    Allows drill-down into specific benefit details.
    """
    __tablename__ = "ben_benefits"

    id = Column(String(36), primary_key=True)  # UUID
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    check_id = Column(String(36), ForeignKey('ben_eligibility_checks.id', ondelete='CASCADE'), nullable=False, index=True)

    # Benefit identification
    code = Column(String(10), nullable=True, index=True)  # Benefit type code (C=Deductible, A=Co-Insurance, B=Co-Payment)
    name = Column(String(100), nullable=True)  # Human-readable name

    # Service type
    service_type_codes = Column(ARRAY(Text), nullable=True)  # Array of STCs this applies to (e.g., ["MH", "30"])
    service_types = Column(ARRAY(Text), nullable=True)  # Human-readable service types

    # Coverage level
    coverage_level_code = Column(String(10), nullable=True)  # IND, FAM, EMP, etc.
    coverage_level = Column(String(50), nullable=True)  # Individual, Family, Employee, etc.

    # Network status
    in_plan_network_indicator = Column(String(5), nullable=True)  # Y, N, U, W
    is_in_network = Column(Boolean, nullable=True, index=True)  # Computed from indicator

    # Benefit values
    benefit_amount = Column(Float, nullable=True)  # Dollar amount (copay, deductible, etc.)
    benefit_percent = Column(Float, nullable=True)  # Percentage (coinsurance)
    benefit_quantity = Column(Integer, nullable=True)  # Quantity (days, visits)
    benefit_quantity_qualifier = Column(String(10), nullable=True)  # DY=Days, VS=Visits, etc.

    # Time period
    time_qualifier_code = Column(String(10), nullable=True)  # 23=Calendar Year, 32=Lifetime, etc.
    time_qualifier = Column(String(50), nullable=True)  # Human-readable time period

    # Authorization
    auth_or_cert_indicator = Column(String(5), nullable=True)  # Y, N, U (prior auth required?)

    # Additional info from response
    additional_info = Column(ARRAY(Text), nullable=True)  # Array of additional text messages

    # Related entities (provider contacts, etc.)
    related_entities = Column(JSONB, nullable=True)  # JSON array of related entities

    # Raw benefit entry (for debugging)
    raw_benefit = Column(JSONB, nullable=True)

    # Additional benefit details
    plan_coverage = Column(String(255), nullable=True)  # Plan name from benefit
    insurance_type_code = Column(String(10), nullable=True)  # PR=PPO, HM=HMO, etc.
    insurance_type = Column(String(100), nullable=True)  # Human readable insurance type
    description = Column(Text, nullable=True)  # Benefit description
    message_text = Column(Text, nullable=True)  # Payer message
    benefits_date_info = Column(JSONB, nullable=True)  # Benefit-specific dates

    # Place of service (from eligibilityAdditionalInformation)
    place_of_service = Column(String(100), nullable=True)  # e.g., "Inpatient Hospital"
    place_of_service_code = Column(String(10), nullable=True, index=True)  # CMS POS code (e.g., "21")

    # Enhanced entity info
    entity_identifier = Column(String(100), nullable=True)  # Entity identifier from related entity
    entity_name = Column(String(255), nullable=True)  # Entity name
    entity_member_id = Column(String(100), nullable=True)  # Entity member/identification value
    entity_phone = Column(String(50), nullable=True)  # Entity phone number
    entity_url = Column(String(500), nullable=True)  # Entity URL
    entity_address = Column(JSONB, nullable=True)  # Full address JSON
    entity_fax = Column(String(50), nullable=True)
    entity_contact_name = Column(String(255), nullable=True)  # e.g., "AUTHORIZATION DEPARTMENT"
    entity_npi = Column(String(20), nullable=True)
    entity_taxonomy = Column(String(20), nullable=True)  # Provider taxonomy code

    # Human readable quantity qualifier
    benefit_quantity_qualifier_name = Column(String(100), nullable=True)  # e.g., "Days", "Visits"

    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationship
    eligibility_check = relationship("BenEligibilityCheck", back_populates="benefits")

    __table_args__ = (
        Index('ix_ben_benefit_code', 'code'),
    )


class BcbsPrefixMapping(Base):
    """Learned BlueCard alpha-prefix → home plan mappings.

    The static BCBS_ALPHA_PREFIX_MAP in smart_payer_service.py covers prefixes
    we've explicitly catalogued. When a 271 comes back via the BlueCard hub
    (QDTRP) with `administered_by_name` pointing at a known home plan, we
    cache the prefix → home plan here so subsequent checks route direct
    instead of hitting the thin BlueCard hub path. Global table (no
    organization scope): prefix → home plan is a universal property of the
    BlueCard system, not org-specific.
    """
    __tablename__ = "bcbs_prefix_mappings"

    prefix = Column(String(5), primary_key=True)
    home_plan_name = Column(String(255), nullable=False)
    home_plan_state = Column(String(2), nullable=True)
    stedi_payer_id = Column(String(50), nullable=True)
    source = Column(String(20), nullable=False, default="learned")  # 'learned' | 'manual'
    first_seen_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    last_seen_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    seen_count = Column(Integer, nullable=False, default=1)


class BenCheckHistory(Base):
    """Audit log of eligibility check activity"""
    __tablename__ = "ben_check_history"

    id = Column(String(36), primary_key=True)  # UUID
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    check_id = Column(String(36), ForeignKey('ben_eligibility_checks.id', ondelete='CASCADE'), nullable=False, index=True)
    action = Column(String(50), nullable=False, index=True)  # created, retried, viewed, exported, etc.
    performed_by = Column(String(36), nullable=True)  # User who performed the action
    details = Column(JSONB, nullable=True)  # Additional action details
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationship
    eligibility_check = relationship("BenEligibilityCheck", back_populates="history")


class BenCheckNote(Base):
    """Team notes/comments on eligibility checks for collaboration"""
    __tablename__ = "ben_check_notes"

    id = Column(String(36), primary_key=True)  # UUID
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    check_id = Column(String(36), ForeignKey('ben_eligibility_checks.id', ondelete='CASCADE'), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True, index=True)
    content = Column(Text, nullable=False)
    note_type = Column(String(20), default='comment')  # comment, system, alert, resolution
    is_pinned = Column(Boolean, default=False)
    parent_note_id = Column(String(36), ForeignKey('ben_check_notes.id', ondelete='CASCADE'), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    eligibility_check = relationship("BenEligibilityCheck", back_populates="notes")
    user = relationship("User")
    replies = relationship("BenCheckNote", backref=backref("parent", remote_side="BenCheckNote.id"))



# =============================================================================
# WEBSITE CONTACT FORM SUBMISSIONS
# =============================================================================

class WebsiteContact(Base):
    """
    Contact form submissions from facility websites.
    These are general inquiries submitted through the contact form.
    """
    __tablename__ = "contacts"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    name = Column(String(255), nullable=False)
    email = Column(String(255), nullable=False, index=True)
    phone = Column(String(50), nullable=True)
    message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class WebsiteAssessment(Base):
    """
    Assessment/intake form submissions from facility websites.
    These contain structured answers to service-specific questions.
    """
    __tablename__ = "assessments"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    service_type = Column(String(100), nullable=False, index=True)
    answers = Column(JSONB, nullable=False)  # Structured Q&A responses
    contact_name = Column(String(255), nullable=False)
    contact_email = Column(String(255), nullable=False, index=True)
    contact_phone = Column(String(50), nullable=True)
    contact_company = Column(String(255), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


# =============================================================================
# REP ANALYTICS TRACKING MODELS
# =============================================================================

class DialerCallAttemptDB(Base):
    """
    Historical record of every call attempt placed by the dialer.
    Tracks complete call lifecycle with timing metrics for analytics.
    """
    __tablename__ = "dialer_call_attempts"

    # Primary Key
    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    # Multi-facility tenancy (Epic 12 Phase 2.3). Backfill inherits the
    # facility from the parent PowerDialerLead row; falls back to org default.
    facility_id = Column(String(36), ForeignKey("facilities.id", ondelete="SET NULL"), nullable=True, index=True)

    # Call identifiers
    call_sid = Column(String(50), nullable=False, unique=True, index=True)  # Twilio call SID
    lead_id = Column(Integer, nullable=True, index=True)  # FK to power_dialer_leads

    # Rep/Session linkage (cross-db references - no FK constraints)
    rep_id = Column(Integer, nullable=False, index=True)  # References users.id in app DB
    session_id = Column(Integer, nullable=True, index=True)  # References rep_dialer_sessions.id

    # Phone numbers
    from_number = Column(String(50), nullable=False)  # Caller ID
    to_number = Column(String(50), nullable=False)  # Lead's phone number

    # Call timing (all in seconds)
    ring_time = Column(Integer, nullable=True)  # Time from dial to answer
    wait_time = Column(Integer, nullable=True)  # Time from answer to transfer
    talk_time = Column(Integer, nullable=True)  # Time rep was on call
    total_duration = Column(Integer, nullable=True)  # Total call duration from Twilio

    # Call Status Progression
    status = Column(String(30), nullable=False, index=True)  # dialing, ringing, answered, etc.
    outcome = Column(String(50), nullable=True, index=True)  # transferred, no_answer, busy, etc.

    # Timestamps (timezone-aware)
    started_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)
    ringing_at = Column(DateTime(timezone=True), nullable=True)
    answered_at = Column(DateTime(timezone=True), nullable=True)
    transferred_at = Column(DateTime(timezone=True), nullable=True)
    ended_at = Column(DateTime(timezone=True), nullable=True, index=True)

    # Lead Context (denormalized for fast queries)
    lead_name = Column(String(255), nullable=True)
    lead_state = Column(String(10), nullable=True, index=True)
    facility_name = Column(String(255), nullable=True, index=True)

    # Attempt tracking
    attempt_number = Column(Integer, nullable=True)  # Which attempt (1, 2, 3...)
    total_attempts = Column(Integer, nullable=True)  # Total attempts on this lead

    # Transfer details
    transfer_to_number = Column(String(50), nullable=True)
    transfer_success = Column(Boolean, nullable=True)  # Did transfer complete?

    # Metadata
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        # Composite indexes for multi-column queries
        # Note: single-column indexes are created by Column(index=True) above
        Index('ix_dca_rep_started', 'rep_id', 'started_at'),
        Index('ix_dca_outcome_started', 'outcome', 'started_at'),
        Index('ix_dca_status_outcome', 'status', 'outcome'),
        Index('ix_dca_rep_status_started', 'rep_id', 'status', 'started_at'),
        Index('ix_dca_rep_outcome_started', 'rep_id', 'outcome', 'started_at'),
        Index('ix_dca_facility_started', 'facility_name', 'started_at'),
        Index('ix_dca_lead_started', 'lead_id', 'started_at'),
    )


class RepSessionEventDB(Base):
    """
    Event log for session state changes (login/logout/pause/resume).
    Used to calculate active time and audit session lifecycle.
    """
    __tablename__ = "rep_session_events"

    # Primary Key
    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)

    # Session linkage
    session_id = Column(Integer, ForeignKey('rep_dialer_sessions.id', ondelete='CASCADE'), nullable=False, index=True)
    rep_id = Column(Integer, nullable=False, index=True)  # Cross-db reference: users.id in app DB

    # Event details
    event_type = Column(String(20), nullable=False, index=True)  # login, logout, start, pause, resume, stop
    previous_status = Column(String(20), nullable=True)  # stopped, running, paused
    new_status = Column(String(20), nullable=False)  # stopped, running, paused
    previous_availability = Column(Boolean, nullable=True)
    new_availability = Column(Boolean, nullable=False)

    # Metadata
    event_timestamp = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)
    triggered_by = Column(String(50), nullable=True)  # 'user', 'system', 'admin'
    reason = Column(String(255), nullable=True)  # Optional reason for event

    # Stats snapshot at time of event (for delta calculation)
    active_calls_at_event = Column(Integer, nullable=True)
    completed_today_at_event = Column(Integer, nullable=True)
    transferred_today_at_event = Column(Integer, nullable=True)

    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        # Session history queries
        Index('ix_rep_session_events_session_time', 'session_id', 'event_timestamp'),
        Index('ix_rep_session_events_rep_time', 'rep_id', 'event_timestamp'),

        # Event type analysis
        Index('ix_rep_session_events_type_time', 'event_type', 'event_timestamp'),

        # Status transitions
        Index('ix_rep_session_events_status_transition', 'previous_status', 'new_status', 'event_timestamp'),
    )


class RepDailyStatsDB(Base):
    """
    Daily aggregated metrics per rep.
    One row per rep per day. Pre-calculated for fast dashboard queries.
    """
    __tablename__ = "rep_daily_stats"

    # Composite Primary Key
    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    rep_id = Column(Integer, nullable=False, index=True)  # Cross-db reference: users.id in app DB
    stat_date = Column(Date, nullable=False, index=True)  # Date in UTC

    # Session metrics
    total_session_time_seconds = Column(Integer, nullable=False, server_default='0')
    total_available_time_seconds = Column(Integer, nullable=False, server_default='0')
    total_paused_time_seconds = Column(Integer, nullable=False, server_default='0')
    login_count = Column(Integer, nullable=False, server_default='0')
    logout_count = Column(Integer, nullable=False, server_default='0')

    # Call volume metrics
    total_calls = Column(Integer, nullable=False, server_default='0')
    calls_answered = Column(Integer, nullable=False, server_default='0')
    calls_transferred = Column(Integer, nullable=False, server_default='0')
    calls_completed = Column(Integer, nullable=False, server_default='0')

    # Outcome breakdown
    no_answers = Column(Integer, nullable=False, server_default='0')
    busy_signals = Column(Integer, nullable=False, server_default='0')
    voicemails = Column(Integer, nullable=False, server_default='0')
    screening_detected = Column(Integer, nullable=False, server_default='0')
    failed_calls = Column(Integer, nullable=False, server_default='0')

    # Timing aggregates (all in seconds)
    total_ring_time = Column(Integer, nullable=False, server_default='0')
    total_wait_time = Column(Integer, nullable=False, server_default='0')
    total_talk_time = Column(Integer, nullable=False, server_default='0')
    avg_ring_time = Column(Integer, nullable=True)
    avg_wait_time = Column(Integer, nullable=True)
    avg_talk_time = Column(Integer, nullable=True)

    # Performance metrics (calculated)
    answer_rate = Column(Float, nullable=True)  # calls_answered / total_calls
    transfer_rate = Column(Float, nullable=True)  # calls_transferred / calls_answered
    completion_rate = Column(Float, nullable=True)  # calls_completed / calls_transferred

    # Lead metrics
    unique_leads_called = Column(Integer, nullable=False, server_default='0')
    leads_claimed = Column(Integer, nullable=False, server_default='0')

    # Facility breakdown (JSONB for flexibility)
    calls_by_facility = Column(JSONB, nullable=True)  # {"Maple Moon": 12, "Forward Recovery": 8}
    transfers_by_facility = Column(JSONB, nullable=True)

    # Hourly distribution (for peak time analysis)
    calls_by_hour = Column(JSONB, nullable=True)  # {"14": 5, "15": 8, "16": 3}

    # Timestamps
    first_call_at = Column(DateTime(timezone=True), nullable=True)
    last_call_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        # Unique constraint on rep + date
        UniqueConstraint('rep_id', 'stat_date', name='uq_rep_daily_stats_rep_date'),

        # Date range queries
        Index('ix_rep_daily_stats_date', 'stat_date'),
        Index('ix_rep_daily_stats_rep_date', 'rep_id', 'stat_date'),

        # Performance queries
        Index('ix_rep_daily_stats_answer_rate', 'answer_rate', 'stat_date'),
        Index('ix_rep_daily_stats_transfer_rate', 'transfer_rate', 'stat_date'),
    )


# =============================================================================
# Multi-Tenant Organization Models
# =============================================================================
# These models establish the tenant hierarchy for multi-tenant architecture.
# Organization is the root entity — all tenant-scoped data links to it.
# =============================================================================

import uuid as _uuid


def _generate_uuid():
    """Generate a UUID string for primary keys"""
    return str(_uuid.uuid4())


class Organization(Base):
    """
    Core tenant entity for multi-tenant architecture.

    Every client/company is an Organization. All tenant-scoped data
    (campaigns, leads, calls, etc.) will link to an Organization via
    organization_id foreign keys.
    """
    __tablename__ = "organizations"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    name = Column(String(255), nullable=False)
    slug = Column(String(100), unique=True, nullable=False, index=True)  # URL-safe identifier

    # Business details
    legal_name = Column(String(255), nullable=True)
    tax_id = Column(String(20), nullable=True)  # EIN for HIPAA BAA

    # Industry classification (for cross-tenant learning tiers)
    industry = Column(String(50), nullable=True, index=True)  # 'addiction_treatment', 'legal_services', 'healthcare', etc.

    # Healthcare provider info (for B.E.N.)
    npi = Column(String(10), nullable=True)
    taxonomy_code = Column(String(20), nullable=True)
    address = Column(JSONB, nullable=True)
    phone = Column(String(20), nullable=True)

    # Settings
    settings = Column(JSONB, default=dict)

    # Add-on modules (e.g. {"ben": True, "media_generator": True})
    add_ons = Column(JSONB, default=dict)

    # SSO/SAML configuration (per-organization)
    sso_config = Column(JSONB, nullable=True)

    # Stripe billing (for SaaS customers)
    stripe_customer_id = Column(String(255), nullable=True, unique=True, index=True)
    stripe_subscription_id = Column(String(255), nullable=True, unique=True, index=True)
    subscription_tier = Column(String(50), default='internal', nullable=False)  # internal, free, professional
    # Trial dunning ladder: trialing -> grace_period -> trial_expired.
    # Worker (`app/workers/trial_tasks.py`) advances the state machine; the
    # access-tier resolver (`app/core/access.py`) maps each state to a UI
    # tier (full / banner_only / read_only / locked). `grace_period` is the
    # 7-day soft-landing window after `trial_ends_at`.
    subscription_status = Column(String(50), default='active', nullable=False)  # active, trialing, grace_period, trial_expired, canceled, past_due
    trial_ends_at = Column(DateTime, nullable=True)
    # Set when an org transitions `trialing` -> `grace_period` (worker fills
    # this with `trial_ends_at + 7 days`). NULL for orgs that never entered
    # the grace period (pre-2026-05-04 rows, or active subscriptions).
    grace_ends_at = Column(DateTime, nullable=True)
    # Dunning-email idempotency: timestamp of the last `send_dunning_reminders`
    # send for each pinch-point email. The worker filters orgs whose timestamp
    # is within the last 20 hours so a manual run + scheduled tick on the same
    # UTC day cannot double-send. NULL = never sent.
    trial_ending_tomorrow_email_at = Column(DateTime, nullable=True)
    grace_final_warning_email_at = Column(DateTime, nullable=True)
    subscription_current_period_end = Column(DateTime, nullable=True)
    subscription_cancel_at_period_end = Column(Boolean, default=False)
    # Grandfathered customers — pre-launch orgs backfilled by migration 196 to
    # Operator-tier feature access at no charge. Frontend renders a "Founding
    # customer" badge instead of the upgrade prompt; the billing webhook
    # treats these orgs as locked (`is_legacy=True` means no Stripe upgrades).
    # New orgs created after the migration get `is_legacy=False`.
    is_legacy = Column(Boolean, default=False, nullable=False, server_default='false')

    # Epic 12 Phase 6 — sales/admin override for the per-facility cap. NULL = use
    # the tier's `facilities_included` default. An integer = hard cap that
    # supersedes the tier (e.g. grandfathered Operator with 25 free facilities).
    # Read via `app/services/facility_tier_service.get_facility_cap`.
    facility_cap_override = Column(Integer, nullable=True)

    # CTM integration — keyword to match source column in call_level_data
    # e.g. "flagler" matches "Flagler Health & Wellness - Meta Ads"
    ctm_source_keyword = Column(String(100), nullable=True)

    # Status
    status = Column(String(20), default='active', nullable=False, index=True)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    members = relationship("OrganizationMember", back_populates="organization", cascade="all, delete-orphan")
    google_ads_accounts = relationship("OrganizationGoogleAdsAccount", back_populates="organization", cascade="all, delete-orphan")
    meta_ads_accounts = relationship("OrganizationMetaAdsAccount", back_populates="organization", cascade="all, delete-orphan")
    ga4_accounts = relationship("OrganizationGA4Account", back_populates="organization", cascade="all, delete-orphan")
    oauth_connections = relationship("OrganizationOAuthConnection", back_populates="organization", cascade="all, delete-orphan")
    billing_events = relationship("OrganizationBillingEvent", back_populates="organization", cascade="all, delete-orphan")
    data_sync_jobs = relationship("DataSyncJob", back_populates="organization", cascade="all, delete-orphan")
    invitations = relationship("OrganizationInvitation", back_populates="organization", cascade="all, delete-orphan")
    meta_pages = relationship("OrganizationMetaPage", back_populates="organization", cascade="all, delete-orphan")
    meta_leads = relationship("OrganizationMetaLead", back_populates="organization", cascade="all, delete-orphan")
    salesforce_objects = relationship("OrganizationSalesforceObject", back_populates="organization", cascade="all, delete-orphan")
    salesforce_fields = relationship("OrganizationSalesforceField", back_populates="organization", cascade="all, delete-orphan")
    stage_mappings = relationship("OrganizationStageMapping", back_populates="organization", cascade="all, delete-orphan")
    pipeline_stages = relationship("OrganizationPipelineStage", back_populates="organization", cascade="all, delete-orphan")
    lead_source_mappings = relationship("OrganizationLeadSourceMapping", back_populates="organization", cascade="all, delete-orphan")
    lead_source_campaign_mappings = relationship("OrganizationLeadSourceCampaignMapping", back_populates="organization", cascade="all, delete-orphan")
    report_saved_views = relationship("ReportSavedView", back_populates="organization", cascade="all, delete-orphan")

    # Salesforce mapping completion
    sf_mapping_completed_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index('ix_organization_status', 'status'),
        Index('ix_organization_industry', 'industry'),
    )

    def __repr__(self):
        return f"<Organization(id={self.id}, name='{self.name}', slug='{self.slug}')>"


class OrganizationMember(Base):
    """
    Organization membership — links users to organizations with roles.

    Replaces the legacy allowed_campaign_ids/allowed_customer_ids JSONB
    arrays on the User model with proper relational membership.
    """
    __tablename__ = "organization_members"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    # Role: owner, admin, member, viewer
    role = Column(String(50), nullable=False, default='member')
    permissions = Column(JSONB, default=dict)

    # Status
    status = Column(String(20), default='active', nullable=False)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    organization = relationship("Organization", back_populates="members")
    user = relationship("User", backref="organization_memberships")

    __table_args__ = (
        UniqueConstraint('organization_id', 'user_id', name='uq_org_member_org_user'),
        Index('ix_org_member_user', 'user_id'),
        Index('ix_org_member_org', 'organization_id'),
    )

    def __repr__(self):
        return f"<OrganizationMember(org={self.organization_id}, user={self.user_id}, role='{self.role}')>"


class OrganizationUserGroup(Base):
    """
    Named user groups within an organization (e.g. "Sales Reps", "Managers").

    Admins/owners create and manage groups; any org member can view which
    groups they belong to.
    """
    __tablename__ = "organization_user_groups"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    description = Column(Text, nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    organization = relationship("Organization")
    members = relationship(
        "OrganizationUserGroupMember",
        back_populates="group",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        UniqueConstraint('organization_id', 'name', name='uq_org_user_group_name'),
        Index('ix_org_user_group_org', 'organization_id'),
    )

    def __repr__(self):
        return f"<OrganizationUserGroup(id={self.id}, org={self.organization_id}, name='{self.name}')>"


class OrganizationUserGroupMember(Base):
    """Join table: users ↔ organization user groups."""
    __tablename__ = "organization_user_group_members"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    group_id = Column(String(36), ForeignKey("organization_user_groups.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    added_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    added_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    group = relationship("OrganizationUserGroup", back_populates="members")
    user = relationship("User", foreign_keys=[user_id], backref="user_group_memberships")

    __table_args__ = (
        UniqueConstraint('group_id', 'user_id', name='uq_user_group_member'),
        Index('ix_user_group_member_user', 'user_id'),
        Index('ix_user_group_member_org', 'organization_id'),
    )

    def __repr__(self):
        return f"<OrganizationUserGroupMember(group={self.group_id}, user={self.user_id})>"


class OrganizationGoogleAdsAccount(Base):
    """
    Google Ads account connections per organization.

    Links Google Ads customer IDs to organizations (not individual users).
    Supports the multi-tenant learning plan Phase 4.
    """
    __tablename__ = "organization_google_ads_accounts"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    # Multi-facility tenancy (Epic 12 Phase 2.1). Set on insert by the sync
    # layer via FacilityResolver.resolve_account_to_facility; existing rows
    # backfilled to the org's default facility via migration 210.
    facility_id = Column(String(36), ForeignKey("facilities.id", ondelete="SET NULL"), nullable=True, index=True)
    oauth_connection_id = Column(String(36), ForeignKey("organization_oauth_connections.id", ondelete="SET NULL"), nullable=True, index=True)
    customer_id = Column(BigInteger, nullable=False)  # Google Ads customer ID
    customer_name = Column(String(255), nullable=True)
    refresh_token = Column(Text, nullable=True)  # Encrypted
    access_token = Column(Text, nullable=True)  # Encrypted
    connected_at = Column(DateTime, default=datetime.utcnow)
    last_sync = Column(DateTime, nullable=True)
    is_active = Column(Boolean, default=True)

    # Core account metadata (from Google Ads API)
    currency_code = Column(String(10), nullable=True)
    time_zone = Column(String(100), nullable=True)
    is_manager_account = Column(Boolean, default=False)
    is_test_account = Column(Boolean, default=False)
    auto_tagging_enabled = Column(Boolean, default=False)

    # Discovery tracking
    discovered_via_api = Column(Boolean, default=False)
    discovered_from_data = Column(Boolean, default=False)
    discovered_from_ga4 = Column(Boolean, default=False)
    discovered_at = Column(DateTime, nullable=True)
    last_verified = Column(DateTime, nullable=True)
    has_access = Column(Boolean, default=True)
    access_level = Column(String(50), nullable=True)

    # UI display fields
    campaigns_count = Column(Integer, nullable=True)
    last_30_days_spend = Column(Numeric(12, 2), nullable=True)

    # Sync tracking
    sync_enabled = Column(Boolean, default=True)
    last_sync_at = Column(DateTime, nullable=True)
    last_sync_status = Column(String(50), nullable=True)
    last_sync_error = Column(Text, nullable=True)
    historical_sync_status = Column(String(50), default='pending')  # pending, running, completed, failed
    historical_sync_completed_at = Column(DateTime, nullable=True)
    initial_sync_status = Column(String(50), nullable=False, server_default='pending')  # pending, in_progress, completed, failed
    initial_sync_completed_at = Column(DateTime, nullable=True)
    consecutive_failures = Column(Integer, default=0)

    # Relationships
    organization = relationship("Organization", back_populates="google_ads_accounts")
    oauth_connection = relationship("OrganizationOAuthConnection", back_populates="google_ads_accounts", foreign_keys=[oauth_connection_id])

    __table_args__ = (
        UniqueConstraint('organization_id', 'customer_id', name='uq_org_gads_org_customer'),
    )

    def __repr__(self):
        return f"<OrganizationGoogleAdsAccount(org={self.organization_id}, customer_id={self.customer_id})>"


class OrganizationMetaAdsAccount(Base):
    """
    Meta Ads account connections per organization.

    Links Meta (Facebook) Ads account IDs to organizations.
    """
    __tablename__ = "organization_meta_ads_accounts"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    # Multi-facility tenancy (Epic 12 Phase 2.1).
    facility_id = Column(String(36), ForeignKey("facilities.id", ondelete="SET NULL"), nullable=True, index=True)
    oauth_connection_id = Column(String(36), ForeignKey("organization_oauth_connections.id", ondelete="SET NULL"), nullable=True, index=True)
    account_id = Column(String(50), nullable=False)
    account_name = Column(String(255), nullable=True)
    access_token = Column(Text, nullable=True)  # Encrypted
    connected_at = Column(DateTime, default=datetime.utcnow)
    last_sync = Column(DateTime, nullable=True)
    is_active = Column(Boolean, default=True)

    # Sync tracking
    sync_enabled = Column(Boolean, default=True)
    last_sync_at = Column(DateTime, nullable=True)
    last_sync_status = Column(String(50), nullable=True)
    last_sync_error = Column(Text, nullable=True)
    historical_sync_status = Column(String(50), default='pending')  # pending, running, completed, failed
    historical_sync_completed_at = Column(DateTime, nullable=True)
    # Phase 1 of two-phase backfill (structure + last 30d insights). Flips to
    # 'completed' once the user can start using the app; historical_sync_*
    # continues running in the background for the full date range.
    initial_sync_status = Column(String(20), nullable=False, server_default='pending')  # pending, in_progress, completed, failed
    initial_sync_completed_at = Column(DateTime, nullable=True)
    consecutive_failures = Column(Integer, default=0)

    # Watermark for /activities edge incremental sync. NULL = no pull yet,
    # backfill the full 180-day Meta retention window on first run.
    last_change_events_synced_at = Column(DateTime(timezone=True), nullable=True)

    # Relationships
    organization = relationship("Organization", back_populates="meta_ads_accounts")
    oauth_connection = relationship("OrganizationOAuthConnection", back_populates="meta_ads_accounts", foreign_keys=[oauth_connection_id])

    __table_args__ = (
        UniqueConstraint('organization_id', 'account_id', name='uq_org_meta_org_account'),
    )

    def __repr__(self):
        return f"<OrganizationMetaAdsAccount(org={self.organization_id}, account_id={self.account_id})>"


class OrganizationCtmAccount(Base):
    """
    CallTrackingMetrics account connections per organization.

    This is the SAME table the Connections page uses to store CTM OAuth
    connections for external orgs — a pre-existing connected-account table
    (integer PK + sync-tracking columns, sibling of the Google Ads / GA4 /
    Salesforce account tables). The Meta → CTM multi-account feature REUSES it
    rather than introducing a parallel table.

    The Meta → CTM feature adds four columns (guarded ADD COLUMN in migration
    235): encrypted access/secret keys, the selected-reactor subset, and an
    is_default flag.

    The default row (is_default=True) typically has NULL encrypted keys — that
    signals "read credentials from settings.CTM_* (env)". Connected rows carry
    the access/secret key encrypted at rest (app.core.encryption, same pattern
    as OAuth tokens). See resolve_ctm_credentials() in app/services/ctm_service.py.
    """
    __tablename__ = "organization_ctm_accounts"

    # Integer autoincrement PK — this table predates the String(36) UUID
    # convention used by newer tables.
    id = Column(Integer, primary_key=True, autoincrement=True)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)

    # CTM account identity — the {account_id} in /api/v1/accounts/{account_id}/...
    ctm_account_id = Column(String(50), nullable=False)

    # --- Existing connected-account columns (created outside this model) ---
    account_name = Column(String(255), nullable=True)  # human label
    status = Column(String(50), nullable=True, server_default='active')
    timezone = Column(String(255), nullable=True)
    sync_enabled = Column(Boolean, nullable=False, server_default=sa.text('true'))
    last_sync_at = Column(DateTime(timezone=True), nullable=True)
    last_sync_status = Column(String(255), nullable=True)
    last_sync_record_count = Column(Integer, nullable=True, server_default='0')
    historical_sync_status = Column(String(50), nullable=True)
    historical_sync_completed_at = Column(DateTime(timezone=True), nullable=True)
    earliest_data_date = Column(Date, nullable=True)
    discovered_at = Column(DateTime(timezone=True), nullable=True, server_default=sa.text('CURRENT_TIMESTAMP'))
    initial_sync_status = Column(String(50), nullable=False, server_default='pending')
    initial_sync_completed_at = Column(DateTime(timezone=True), nullable=True)

    # --- Meta → CTM feature columns (added by migration 235) ---
    # Encrypted credentials. NULL on the default row => read from env.
    encrypted_access_key = Column(Text, nullable=True)
    encrypted_secret_key = Column(Text, nullable=True)
    # Persisted subset of CTM reactor ids the user chose to sync (NULL = all,
    # which is the default-account behavior). Recurring sync respects this so a
    # reactor temporarily vanishing from CTM doesn't lose its "selected" status.
    selected_ctm_reactor_ids = Column(JSON, nullable=True)
    is_default = Column(Boolean, nullable=False, server_default=sa.text('false'))

    __table_args__ = (
        UniqueConstraint('organization_id', 'ctm_account_id', name='uq_user_ctm_account'),
        Index('ix_user_ctm_accounts_user', 'organization_id'),
    )

    # IMPORTANT: `sync_enabled` is CPTS's flag — its CTM dispatchers
    # (daily_ctm_dispatcher / ctm_incremental_dispatcher) enumerate this table
    # to pull CALL DATA into the warehouse. Accounts connected here purely for
    # Meta→CTM lead FORWARDING set sync_enabled=False so CPTS skips them; they
    # are still "active" for our forwarding feature. So our active/visibility
    # notion is decoupled from sync_enabled — it keys off `status` only.
    @property
    def is_active(self) -> bool:
        return (self.status or 'active') not in ('deleted', 'disabled', 'archived')

    def __repr__(self):
        return f"<OrganizationCtmAccount(org={self.organization_id}, ctm_account_id={self.ctm_account_id}, default={self.is_default})>"


class OrganizationGA4Account(Base):
    """
    GA4 property connections per organization.

    Links GA4 property IDs to organizations. Mirrors the pattern used
    by OrganizationGoogleAdsAccount and OrganizationMetaAdsAccount.
    """
    __tablename__ = "organization_ga4_accounts"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    # Multi-facility tenancy (Epic 12 Phase 2.1).
    facility_id = Column(String(36), ForeignKey("facilities.id", ondelete="SET NULL"), nullable=True, index=True)
    oauth_connection_id = Column(String(36), ForeignKey("organization_oauth_connections.id", ondelete="SET NULL"), nullable=True, index=True)
    property_id = Column(String(50), nullable=False)  # GA4 property ID (e.g., "123456789")
    property_name = Column(String(255), nullable=True)
    account_id = Column(String(50), nullable=True)  # GA4 account ID
    account_name = Column(String(255), nullable=True)
    connected_at = Column(DateTime, default=datetime.utcnow)
    is_active = Column(Boolean, default=True)

    # Sync tracking
    sync_enabled = Column(Boolean, default=True)
    last_sync_at = Column(DateTime, nullable=True)
    last_sync_status = Column(String(50), nullable=True)
    last_sync_error = Column(Text, nullable=True)
    historical_sync_status = Column(String(50), default='pending')
    historical_sync_completed_at = Column(DateTime, nullable=True)
    initial_sync_status = Column(String(50), nullable=False, server_default='pending')  # pending, in_progress, completed, failed
    initial_sync_completed_at = Column(DateTime, nullable=True)
    consecutive_failures = Column(Integer, default=0)

    # Relationships
    organization = relationship("Organization", back_populates="ga4_accounts")
    oauth_connection = relationship("OrganizationOAuthConnection", back_populates="ga4_accounts", foreign_keys=[oauth_connection_id])

    __table_args__ = (
        UniqueConstraint('organization_id', 'property_id', name='uq_org_ga4_org_property'),
    )

    def __repr__(self):
        return f"<OrganizationGA4Account(org={self.organization_id}, property_id={self.property_id})>"


class AuditLog(Base):
    """
    Audit log for HIPAA compliance.

    Captures all data access with user, timestamp, IP, and changes.
    Required for HIPAA access controls and audit reporting.
    """
    __tablename__ = "audit_log"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    organization_id = Column(String(36), ForeignKey("organizations.id"), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    # Multi-facility tenancy (Epic 12 Phase 4.6). No FK — audit rows must
    # survive facility deletion. Nullable so api-key / all-facilities paths
    # can still write audit entries unscoped.
    facility_id = Column(String(36), nullable=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)

    # Action details
    action = Column(String(50), nullable=False)  # view, create, update, delete, export
    resource_type = Column(String(100), nullable=False)
    resource_id = Column(String(100), nullable=True)

    # Context
    ip_address = Column(String(45), nullable=True)  # Supports IPv6
    changes = Column(JSONB, nullable=True)

    # Timestamp
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    __table_args__ = (
        Index('ix_audit_log_org_created', 'organization_id', 'created_at'),
        Index('ix_audit_log_user_created', 'user_id', 'created_at'),
        Index('ix_audit_log_action', 'action', 'resource_type'),
    )

    def __repr__(self):
        return f"<AuditLog(id={self.id}, action='{self.action}', resource='{self.resource_type}')>"


# =============================================================================
# UNIFIED OAUTH CONNECTIONS (replaces saas_oauth_connections +
# organization_google_ads_accounts + organization_meta_ads_accounts)
# =============================================================================

class OrganizationOAuthConnection(Base):
    """
    Unified OAuth connection table for all external service integrations.

    Stores encrypted access/refresh tokens at the organization level for:
    - Google Ads (MCC and individual accounts)
    - Google Analytics 4
    - Salesforce CRM
    - Meta (Facebook) Ads
    - Call Tracking Metrics (API key)
    """
    __tablename__ = "organization_oauth_connections"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    connected_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    # Service identification
    service = Column(String(50), nullable=False)  # google_ads, ga4, salesforce, ctm, meta_ads

    # OAuth tokens (encrypted at rest using Fernet)
    access_token_encrypted = Column(Text, nullable=True)
    refresh_token_encrypted = Column(Text, nullable=True)
    token_expires_at = Column(DateTime, nullable=True)

    # Service-specific data
    account_id = Column(String(255), nullable=True)  # e.g., Google Ads customer ID
    account_name = Column(String(255), nullable=True)
    scopes = Column(ARRAY(String), nullable=True)

    # Connection health tracking
    is_connected = Column(Boolean, default=False)
    is_healthy = Column(Boolean, default=False)
    last_refresh_at = Column(DateTime, nullable=True)
    last_health_check = Column(DateTime, nullable=True)
    error_message = Column(Text, nullable=True)

    # Human-readable label for distinguishing multiple connections of the same service
    label = Column(String(255), nullable=True)

    # Timestamps
    connected_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    organization = relationship("Organization", back_populates="oauth_connections")
    google_ads_accounts = relationship("OrganizationGoogleAdsAccount", back_populates="oauth_connection", foreign_keys="[OrganizationGoogleAdsAccount.oauth_connection_id]")
    meta_ads_accounts = relationship("OrganizationMetaAdsAccount", back_populates="oauth_connection", foreign_keys="[OrganizationMetaAdsAccount.oauth_connection_id]")
    ga4_accounts = relationship("OrganizationGA4Account", back_populates="oauth_connection", foreign_keys="[OrganizationGA4Account.oauth_connection_id]")
    meta_pages = relationship("OrganizationMetaPage", back_populates="oauth_connection", foreign_keys="[OrganizationMetaPage.oauth_connection_id]")

    __table_args__ = (
        UniqueConstraint('organization_id', 'service', 'account_id', name='uix_org_oauth_service_account'),
        Index('ix_org_oauth_service', 'service'),
        Index('ix_org_oauth_health', 'is_connected', 'is_healthy'),
    )

    def __repr__(self):
        return f"<OrganizationOAuthConnection(org={self.organization_id}, service={self.service}, connected={self.is_connected})>"

    def set_access_token(self, token: str) -> None:
        """Set the access token with encryption."""
        from app.core.encryption import encrypt_token
        self.access_token_encrypted = encrypt_token(token) if token else None

    def get_access_token(self):
        """Get the decrypted access token."""
        if not self.access_token_encrypted:
            return None
        from app.core.encryption import decrypt_token
        return decrypt_token(self.access_token_encrypted)

    def set_refresh_token(self, token: str) -> None:
        """Set the refresh token with encryption."""
        from app.core.encryption import encrypt_token
        self.refresh_token_encrypted = encrypt_token(token) if token else None

    def get_refresh_token(self):
        """Get the decrypted refresh token."""
        if not self.refresh_token_encrypted:
            return None
        from app.core.encryption import decrypt_token
        return decrypt_token(self.refresh_token_encrypted)

    def set_tokens(self, access_token: str, refresh_token=None, expires_at=None) -> None:
        """Set both tokens with encryption in a single call."""
        self.set_access_token(access_token)
        if refresh_token:
            self.set_refresh_token(refresh_token)
        if expires_at:
            self.token_expires_at = expires_at

    def is_token_expired(self) -> bool:
        """Check if the access token has expired."""
        if not self.token_expires_at:
            return False
        return datetime.utcnow() > self.token_expires_at


# =============================================================================
# ORGANIZATION BILLING EVENTS (replaces saas_billing_events)
# =============================================================================

class OrganizationBillingEvent(Base):
    """
    Audit log for Stripe billing events at the organization level.

    Records all webhook events for debugging, compliance, and analytics.
    """
    __tablename__ = "organization_billing_events"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)

    # Stripe event data
    stripe_event_id = Column(String(255), nullable=False, unique=True)
    event_type = Column(String(100), nullable=False)
    amount_cents = Column(Integer, nullable=True)
    currency = Column(String(3), nullable=True)
    status = Column(String(50), nullable=True)
    event_metadata = Column(JSONB, nullable=True)

    # Timestamp
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    # Relationships
    organization = relationship("Organization", back_populates="billing_events")

    __table_args__ = (
        Index('ix_org_billing_event_type', 'event_type'),
        Index('ix_org_billing_org_created', 'organization_id', 'created_at'),
    )

    def __repr__(self):
        return f"<OrganizationBillingEvent(id={self.id}, type={self.event_type})>"


# =============================================================================
# DATA SYNC JOBS (cross-codebase sync tracking)
# =============================================================================

class DataSyncJob(Base):
    """
    Tracks data sync operations across all three codebases.

    ClarionLabs.ai creates records (status='pending') when tenants connect accounts.
    CPTS Backend and Meta Ads Pipeline poll for pending jobs, claim them, and
    update progress as they execute backfills and daily syncs.

    All three codebases read/write this table via the shared clarion_postgres DB.
    """
    __tablename__ = "data_sync_jobs"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)

    # Job identification
    platform = Column(String(20), nullable=False)  # google_ads, meta_ads, ga4, salesforce, ctm
    job_type = Column(String(50), nullable=False)  # historical_backfill, daily_incremental, manual
    account_id = Column(String(100), nullable=True)  # External account ID being synced

    # Job status
    status = Column(String(50), nullable=False, default='pending')  # pending, running, completed, failed, cancelled, rate_limited
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)

    # Progress tracking
    total_items = Column(Integer, nullable=True)
    processed_items = Column(Integer, default=0)
    failed_items = Column(Integer, default=0)
    progress_details = Column(JSONB, nullable=True)

    # Date range being synced
    date_start = Column(Date, nullable=True)
    date_end = Column(Date, nullable=True)

    # Error handling
    error_message = Column(Text, nullable=True)
    error_details = Column(JSONB, nullable=True)
    retry_count = Column(Integer, default=0)
    max_retries = Column(Integer, default=3)

    # Worker reference
    celery_task_id = Column(String(255), nullable=True)
    worker_codebase = Column(String(50), nullable=True)  # cpts, meta_pipeline, clarionlabs

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    organization = relationship("Organization", back_populates="data_sync_jobs")

    __table_args__ = (
        Index('ix_sync_jobs_org_status', 'organization_id', 'status'),
        Index('ix_sync_jobs_platform_status', 'platform', 'status'),
        Index('ix_sync_jobs_org_platform', 'organization_id', 'platform'),
    )

    def __repr__(self):
        return f"<DataSyncJob(id={self.id}, platform={self.platform}, status={self.status})>"


# ============================================================================
# SALESFORCE MULTI-TENANT DATA TABLES
# ============================================================================

class OrganizationSalesforceLead(Base):
    """Salesforce Lead records for SaaS tenants."""
    __tablename__ = "organization_salesforce_leads"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    # Facility is derived at read time from lead_source via
    # facility_lead_source_overrides (Epic 12 Phase 4 rearchitect).
    # No stored facility_id column.
    salesforce_id = Column(String(18), nullable=False)
    source_salesforce_id = Column(String(18), nullable=True)  # Original SF ID from source org (cross-org transfer)
    is_deleted = Column(Boolean, default=False)

    # Name fields — encrypted at rest
    salutation = Column(String(50))
    first_name = Column(EncryptedString)
    last_name = Column(EncryptedString)
    name = Column(EncryptedString)
    title = Column(String(255))

    # Company info
    company = Column(String(255))
    industry = Column(String(255))
    annual_revenue = Column(Float)
    number_of_employees = Column(Integer)

    # Contact info — encrypted at rest
    email = Column(EncryptedString)
    phone = Column(EncryptedString)
    mobile_phone = Column(EncryptedString)
    fax = Column(EncryptedString)
    website = Column(String(255))

    # HMAC-SHA256 hash columns for search
    email_hash = Column(String(64), nullable=True)
    phone_hash = Column(String(64), nullable=True)
    name_hash = Column(String(64), nullable=True)

    # Address — encrypted at rest
    # NOTE: `state` is encrypted because CPTS-backend (the writer for this table)
    # stores it via EncryptedString. Aggregations must decrypt then group in
    # Python — SQL GROUP BY on a Fernet-encrypted column produces gibberish
    # buckets (each row encrypts to a unique ciphertext).
    street = Column(EncryptedString)
    city = Column(EncryptedString)
    state = Column(EncryptedString)
    postal_code = Column(EncryptedString)
    country = Column(String(100))

    # Lead status and source
    status = Column(String(100))
    stage_status = Column(String(100))
    lead_source = Column(String(255))
    rating = Column(String(50))

    # Ownership
    owner_id = Column(String(18))
    owner_name = Column(String(255))

    # Conversion
    is_converted = Column(Boolean, default=False)
    converted_date = Column(DateTime(timezone=True))
    converted_account_id = Column(String(18))
    converted_contact_id = Column(String(18))
    converted_opportunity_id = Column(String(18))

    # Description
    description = Column(Text)

    # Salesforce timestamps
    created_date = Column(DateTime(timezone=True))
    created_by_id = Column(String(18))
    last_modified_date = Column(DateTime(timezone=True))
    last_modified_by_id = Column(String(18))
    last_activity_date = Column(DateTime(timezone=True))
    last_viewed_date = Column(DateTime(timezone=True))

    # Marketing attribution
    gclid = Column(String(255))
    fbclid = Column(String(255))
    utm_source = Column(String(255))
    utm_medium = Column(String(255))
    utm_campaign = Column(String(255))
    utm_term = Column(String(255))
    utm_content = Column(String(255))

    # Custom fields
    custom_fields = Column(JSONB, default=dict)

    # Sync metadata
    synced_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    sync_hash = Column(String(64))
    raw_data = Column(JSONB)

    __table_args__ = (
        UniqueConstraint('organization_id', 'salesforce_id', name='uq_user_sf_lead'),
        Index('ix_user_sf_leads_user', 'organization_id'),
        Index('ix_user_sf_leads_email', 'organization_id', 'email'),
        Index('ix_user_sf_leads_gclid', 'organization_id', 'gclid'),
        Index('ix_user_sf_leads_fbclid', 'organization_id', 'fbclid'),
        Index('ix_user_sf_leads_created', 'organization_id', 'created_date'),
        Index('ix_user_sf_leads_status', 'organization_id', 'status'),
        Index('ix_user_sf_leads_source', 'organization_id', 'lead_source'),
        Index('ix_user_sf_leads_stage_status', 'organization_id', 'stage_status'),
    )


class OrganizationSalesforceContact(Base):
    """Salesforce Contact records for SaaS tenants."""
    __tablename__ = "organization_salesforce_contacts"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    salesforce_id = Column(String(18), nullable=False)
    is_deleted = Column(Boolean, default=False)

    # Name fields — encrypted at rest
    salutation = Column(String(50))
    first_name = Column(EncryptedString)
    last_name = Column(EncryptedString)
    name = Column(EncryptedString)
    title = Column(String(255))
    department = Column(String(255))

    # Account relationship
    account_id = Column(String(18))
    account_name = Column(String(255))

    # Contact info — encrypted at rest
    email = Column(EncryptedString)
    phone = Column(EncryptedString)
    mobile_phone = Column(EncryptedString)
    home_phone = Column(EncryptedString)
    other_phone = Column(EncryptedString)
    fax = Column(EncryptedString)
    assistant_name = Column(EncryptedString)
    assistant_phone = Column(EncryptedString)

    # HMAC-SHA256 hash columns for search
    email_hash = Column(String(64), nullable=True)
    phone_hash = Column(String(64), nullable=True)
    name_hash = Column(String(64), nullable=True)

    # Mailing address — encrypted at rest
    # See note on OrganizationSalesforceLead.state about CPTS-side encryption.
    mailing_street = Column(EncryptedString)
    mailing_city = Column(EncryptedString)
    mailing_state = Column(EncryptedString)
    mailing_postal_code = Column(EncryptedString)
    mailing_country = Column(String(100))

    # Other address — encrypted at rest
    other_street = Column(EncryptedString)
    other_city = Column(EncryptedString)
    other_state = Column(EncryptedString)
    other_postal_code = Column(EncryptedString)
    other_country = Column(String(100))

    # Additional — encrypted at rest
    birthdate = Column(EncryptedDate)
    description = Column(Text)
    lead_source = Column(String(255))
    reports_to_id = Column(String(18))

    # Ownership
    owner_id = Column(String(18))
    owner_name = Column(String(255))

    # Salesforce timestamps
    created_date = Column(DateTime(timezone=True))
    created_by_id = Column(String(18))
    last_modified_date = Column(DateTime(timezone=True))
    last_modified_by_id = Column(String(18))
    last_activity_date = Column(DateTime(timezone=True))
    last_viewed_date = Column(DateTime(timezone=True))

    # Marketing attribution
    gclid = Column(String(255))
    fbclid = Column(String(255))
    utm_source = Column(String(255))
    utm_medium = Column(String(255))
    utm_campaign = Column(String(255))
    utm_term = Column(String(255))
    utm_content = Column(String(255))

    # Custom fields
    custom_fields = Column(JSONB, default=dict)

    # Sync metadata
    synced_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    sync_hash = Column(String(64))
    raw_data = Column(JSONB)

    __table_args__ = (
        UniqueConstraint('organization_id', 'salesforce_id', name='uq_user_sf_contact'),
        Index('ix_user_sf_contacts_user', 'organization_id'),
        Index('ix_user_sf_contacts_email', 'organization_id', 'email'),
        Index('ix_user_sf_contacts_account', 'organization_id', 'account_id'),
        Index('ix_user_sf_contacts_gclid', 'organization_id', 'gclid'),
        Index('ix_user_sf_contacts_fbclid', 'organization_id', 'fbclid'),
        Index('ix_user_sf_contacts_created', 'organization_id', 'created_date'),
        Index('ix_user_sf_contacts_source', 'organization_id', 'lead_source'),
    )


class OrganizationSalesforceAccount(Base):
    """Salesforce Account records for SaaS tenants."""
    __tablename__ = "organization_salesforce_accounts"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    salesforce_id = Column(String(18), nullable=False)
    is_deleted = Column(Boolean, default=False)

    # Account fields
    name = Column(String(255), nullable=False)
    account_number = Column(String(50))
    account_type = Column(String(100))
    industry = Column(String(255))
    annual_revenue = Column(Float)
    number_of_employees = Column(Integer)

    # Contact info
    phone = Column(String(50))
    fax = Column(String(50))
    website = Column(String(255))

    # Billing address
    billing_street = Column(Text)
    billing_city = Column(String(100))
    billing_state = Column(String(100))
    billing_postal_code = Column(String(50))
    billing_country = Column(String(100))

    # Shipping address
    shipping_street = Column(Text)
    shipping_city = Column(String(100))
    shipping_state = Column(String(100))
    shipping_postal_code = Column(String(50))
    shipping_country = Column(String(100))

    # Hierarchy
    parent_id = Column(String(18))
    parent_name = Column(String(255))

    # Additional
    description = Column(Text)
    rating = Column(String(50))
    site = Column(String(100))
    account_source = Column(String(255))
    sic_code = Column(String(20))
    ticker_symbol = Column(String(20))
    ownership = Column(String(100))

    # Ownership
    owner_id = Column(String(18))
    owner_name = Column(String(255))

    # Salesforce timestamps
    created_date = Column(DateTime(timezone=True))
    created_by_id = Column(String(18))
    last_modified_date = Column(DateTime(timezone=True))
    last_modified_by_id = Column(String(18))
    last_activity_date = Column(DateTime(timezone=True))
    last_viewed_date = Column(DateTime(timezone=True))

    # Marketing attribution
    gclid = Column(String(255))
    fbclid = Column(String(255))
    utm_source = Column(String(255))
    utm_medium = Column(String(255))
    utm_campaign = Column(String(255))

    # Custom fields
    custom_fields = Column(JSONB, default=dict)

    # Sync metadata
    synced_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    sync_hash = Column(String(64))
    raw_data = Column(JSONB)

    __table_args__ = (
        UniqueConstraint('organization_id', 'salesforce_id', name='uq_user_sf_account'),
        Index('ix_user_sf_accounts_user', 'organization_id'),
        Index('ix_user_sf_accounts_name', 'organization_id', 'name'),
        Index('ix_user_sf_accounts_type', 'organization_id', 'account_type'),
        Index('ix_user_sf_accounts_created', 'organization_id', 'created_date'),
        Index('ix_user_sf_accounts_gclid', 'organization_id', 'gclid'),
        Index('ix_user_sf_accounts_fbclid', 'organization_id', 'fbclid'),
    )


class OrganizationSalesforceOpportunity(Base):
    """Salesforce Opportunity records for SaaS tenants."""
    __tablename__ = "organization_salesforce_opportunities"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    # Multi-facility tenancy (Epic 12 Phase 2.2). Backfill inherits from
    # the linked OrganizationSalesforceLead via lead_id; fallback to org default.
    facility_id = Column(String(36), ForeignKey("facilities.id", ondelete="SET NULL"), nullable=True, index=True)
    salesforce_id = Column(String(18), nullable=False)
    is_deleted = Column(Boolean, default=False)

    # Opportunity fields
    name = Column(String(255), nullable=False)

    # Account relationship
    account_id = Column(String(18))
    account_name = Column(String(255))

    # Stage and status
    stage_name = Column(String(100))
    probability = Column(Float)
    forecast_category = Column(String(100))
    forecast_category_name = Column(String(100))
    is_closed = Column(Boolean, default=False)
    is_won = Column(Boolean, default=False)

    # Financials
    amount = Column(Float)
    expected_revenue = Column(Float)

    # Dates
    close_date = Column(DateTime(timezone=True))

    # Type and source
    opportunity_type = Column(String(100))
    lead_source = Column(String(255))
    next_step = Column(String(255))

    # Campaign
    campaign_id = Column(String(18))
    campaign_name = Column(String(255))

    # Primary contact
    primary_contact_id = Column(String(18))
    primary_contact_name = Column(String(255))

    # Description
    description = Column(Text)

    # Ownership
    owner_id = Column(String(18))
    owner_name = Column(String(255))

    # Salesforce timestamps
    created_date = Column(DateTime(timezone=True))
    created_by_id = Column(String(18))
    last_modified_date = Column(DateTime(timezone=True))
    last_modified_by_id = Column(String(18))
    last_activity_date = Column(DateTime(timezone=True))
    last_viewed_date = Column(DateTime(timezone=True))
    last_stage_change_date = Column(DateTime(timezone=True))

    # Marketing attribution
    gclid = Column(String(255))
    fbclid = Column(String(255))
    utm_source = Column(String(255))
    utm_medium = Column(String(255))
    utm_campaign = Column(String(255))

    # Custom fields
    custom_fields = Column(JSONB, default=dict)

    # Sync metadata
    synced_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    sync_hash = Column(String(64))
    raw_data = Column(JSONB)

    __table_args__ = (
        UniqueConstraint('organization_id', 'salesforce_id', name='uq_user_sf_opportunity'),
        Index('ix_user_sf_opps_user', 'organization_id'),
        Index('ix_user_sf_opps_account', 'organization_id', 'account_id'),
        Index('ix_user_sf_opps_stage', 'organization_id', 'stage_name'),
        Index('ix_user_sf_opps_close', 'organization_id', 'close_date'),
        Index('ix_user_sf_opps_amount', 'organization_id', 'amount'),
        Index('ix_user_sf_opps_won', 'organization_id', 'is_won'),
        Index('ix_user_sf_opps_gclid', 'organization_id', 'gclid'),
        Index('ix_user_sf_opps_fbclid', 'organization_id', 'fbclid'),
    )


class OrganizationSalesforceCampaign(Base):
    """Salesforce Campaign records for SaaS tenants."""
    __tablename__ = "organization_salesforce_campaigns"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    salesforce_id = Column(String(18), nullable=False)
    is_deleted = Column(Boolean, default=False)

    # Campaign fields
    name = Column(String(255), nullable=False)
    is_active = Column(Boolean, default=True)
    campaign_type = Column(String(100))
    status = Column(String(100))

    # Dates
    start_date = Column(DateTime(timezone=True))
    end_date = Column(DateTime(timezone=True))

    # Financials
    budgeted_cost = Column(Float)
    actual_cost = Column(Float)
    expected_revenue = Column(Float)

    # Response metrics
    expected_response = Column(Float)
    number_sent = Column(Integer)

    # Hierarchy
    parent_id = Column(String(18))
    parent_name = Column(String(255))

    # Description
    description = Column(Text)

    # Ownership
    owner_id = Column(String(18))
    owner_name = Column(String(255))

    # Campaign statistics
    number_of_leads = Column(Integer)
    number_of_converted_leads = Column(Integer)
    number_of_contacts = Column(Integer)
    number_of_responses = Column(Integer)
    number_of_opportunities = Column(Integer)
    number_of_won_opportunities = Column(Integer)
    amount_all_opportunities = Column(Float)
    amount_won_opportunities = Column(Float)

    # Salesforce timestamps
    created_date = Column(DateTime(timezone=True))
    created_by_id = Column(String(18))
    last_modified_date = Column(DateTime(timezone=True))
    last_modified_by_id = Column(String(18))
    last_activity_date = Column(DateTime(timezone=True))
    last_viewed_date = Column(DateTime(timezone=True))

    # Marketing attribution
    google_ads_campaign_id = Column(String(50))
    utm_source = Column(String(255))
    utm_medium = Column(String(255))
    utm_campaign = Column(String(255))

    # Custom fields
    custom_fields = Column(JSONB, default=dict)

    # Sync metadata
    synced_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    sync_hash = Column(String(64))
    raw_data = Column(JSONB)

    __table_args__ = (
        UniqueConstraint('organization_id', 'salesforce_id', name='uq_user_sf_campaign'),
        Index('ix_user_sf_campaigns_user', 'organization_id'),
        Index('ix_user_sf_campaigns_name', 'organization_id', 'name'),
        Index('ix_user_sf_campaigns_active', 'organization_id', 'is_active'),
        Index('ix_user_sf_campaigns_status', 'organization_id', 'status'),
        Index('ix_user_sf_campaigns_type', 'organization_id', 'campaign_type'),
        Index('ix_user_sf_campaigns_dates', 'organization_id', 'start_date', 'end_date'),
    )


class OrganizationSalesforceCampaignMember(Base):
    """Salesforce CampaignMember records — links Leads/Contacts to Campaigns."""
    __tablename__ = "organization_salesforce_campaign_members"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    salesforce_id = Column(String(18), nullable=False)
    is_deleted = Column(Boolean, default=False)

    # Relationships
    campaign_id = Column(String(18), nullable=False)
    campaign_name = Column(String(255))
    lead_id = Column(String(18))
    contact_id = Column(String(18))
    lead_or_contact_id = Column(String(18))
    lead_or_contact_owner_id = Column(String(18))

    # Status
    status = Column(String(100))
    has_responded = Column(Boolean, default=False)

    # Dates
    first_responded_date = Column(DateTime(timezone=True))
    created_date = Column(DateTime(timezone=True))
    last_modified_date = Column(DateTime(timezone=True))

    # Sync metadata
    synced_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    raw_data = Column(JSONB)

    __table_args__ = (
        UniqueConstraint('organization_id', 'salesforce_id', name='uq_user_sf_campaign_member'),
        Index('ix_user_sf_cm_campaign', 'organization_id', 'campaign_id'),
        Index('ix_user_sf_cm_lead', 'organization_id', 'lead_id'),
        Index('ix_user_sf_cm_contact', 'organization_id', 'contact_id'),
    )


# =============================================================================
# Salesforce Metadata & Mapping Models
# =============================================================================

class OrganizationSalesforceObject(Base):
    """Salesforce object metadata — tracks which SF objects are available per org."""
    __tablename__ = "organization_salesforce_objects"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)

    # Object identification
    object_api_name = Column(String(100), nullable=False)
    object_label = Column(String(255))
    object_label_plural = Column(String(255))

    # Object characteristics
    is_custom = Column(Boolean, default=False)
    is_queryable = Column(Boolean, default=True)
    is_searchable = Column(Boolean, default=True)
    is_createable = Column(Boolean, default=False)
    is_updateable = Column(Boolean, default=False)
    is_deletable = Column(Boolean, default=False)

    # Record stats
    record_count = Column(Integer)
    record_count_updated_at = Column(DateTime(timezone=True))

    # Sync configuration
    sync_enabled = Column(Boolean, default=False)
    sync_priority = Column(Integer, default=0)
    last_sync_at = Column(DateTime(timezone=True))
    last_sync_record_count = Column(Integer)
    last_sync_status = Column(String(50))

    # Historical backfill tracking
    historical_sync_status = Column(String(50))
    historical_sync_completed_at = Column(DateTime(timezone=True))
    initial_sync_status = Column(String(50), nullable=False, server_default='pending')  # pending, in_progress, completed, failed
    initial_sync_completed_at = Column(DateTime(timezone=True))

    # Metadata
    discovered_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    # Relationships
    organization = relationship("Organization", back_populates="salesforce_objects")
    fields = relationship("OrganizationSalesforceField", back_populates="sf_object", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint('organization_id', 'object_api_name', name='uq_user_sf_object'),
        Index('ix_user_sf_objects_user', 'organization_id'),
        Index('ix_user_sf_objects_sync', 'organization_id', 'sync_enabled'),
    )


class OrganizationSalesforceField(Base):
    """Salesforce field metadata — per-object field discovery with mapping configuration."""
    __tablename__ = "organization_salesforce_fields"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    object_id = Column(Integer, ForeignKey("organization_salesforce_objects.id", ondelete="CASCADE"), nullable=False)

    # Field identification
    field_api_name = Column(String(255), nullable=False)
    field_label = Column(String(255))

    # Field characteristics
    field_type = Column(String(50))
    field_length = Column(Integer)
    is_custom = Column(Boolean, default=False)
    is_required = Column(Boolean, default=False)
    is_unique = Column(Boolean, default=False)
    is_filterable = Column(Boolean, default=True)
    is_sortable = Column(Boolean, default=True)

    # Reference field info
    reference_to = Column(String(255))

    # Picklist values
    picklist_values = Column(JSONB)

    # Field mapping
    mapped_to_standard = Column(String(100))
    is_auto_mapped = Column(Boolean, default=False)
    mapping_confidence = Column(Float)

    # Sync configuration
    sync_enabled = Column(Boolean, default=True)
    include_in_query = Column(Boolean, default=True)

    # Metadata
    discovered_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    # Relationships
    organization = relationship("Organization", back_populates="salesforce_fields")
    sf_object = relationship("OrganizationSalesforceObject", back_populates="fields")
    stage_mappings = relationship("OrganizationStageMapping", back_populates="source_field", cascade="all, delete-orphan")
    lead_source_mappings = relationship("OrganizationLeadSourceMapping", back_populates="source_field", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint('organization_id', 'object_id', 'field_api_name', name='uq_user_sf_field'),
        Index('ix_user_sf_fields_object', 'object_id'),
        Index('ix_user_sf_fields_mapping', 'organization_id', 'mapped_to_standard'),
    )


class OrganizationStageMapping(Base):
    """Maps Salesforce picklist values to standardized pipeline stages."""
    __tablename__ = "organization_stage_mappings"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    source_field_id = Column(Integer, ForeignKey("organization_salesforce_fields.id", ondelete="CASCADE"), nullable=False)

    # The raw Salesforce picklist value
    source_value = Column(String(255), nullable=False)

    # Our standardized stage
    standard_stage = Column(String(100), nullable=False)

    # Display
    display_order = Column(Integer, default=0)
    is_active = Column(Boolean, default=True)

    # Timestamps
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    # Relationships
    organization = relationship("Organization", back_populates="stage_mappings")
    source_field = relationship("OrganizationSalesforceField", back_populates="stage_mappings")

    __table_args__ = (
        UniqueConstraint('organization_id', 'source_field_id', 'source_value', name='uq_org_stage_mapping'),
        Index('ix_org_stage_mappings_stage', 'organization_id', 'standard_stage'),
        Index('ix_org_stage_mappings_field', 'source_field_id'),
    )


class OrganizationPipelineStage(Base):
    """Per-org, per-object pipeline bucket definitions.

    Each row is one bucket the org uses for funnel reporting on either the
    Lead or Opportunity object. The 5 predefined stages (new, pending_vob,
    viable_vob, pitched, admitted) seed automatically per org+scope as a
    linear chain via parent_stage_key. Orgs can disable predefined stages
    and add custom buckets.

    Funnel topology is a tree: each funnel stage names its parent_stage_key.
    Cumulative counts walk the subtree rooted at a stage. Sibling stages
    (same parent) are mutually exclusive branches and do NOT roll into each
    other. Non-funnel buckets (is_funnel_stage=False) sit outside the tree
    and render in a separate row of the synth report.
    """
    __tablename__ = "organization_pipeline_stages"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)

    # 'Lead' or 'Opportunity'
    object_scope = Column(String(50), nullable=False)

    # Stable machine slug — predefined uses constants from STANDARD_STAGES;
    # custom is auto-generated from the user's label.
    stage_key = Column(String(100), nullable=False)

    # Display
    label = Column(String(255), nullable=False)
    color = Column(String(20), nullable=False)
    description = Column(Text)

    # Bucket type
    is_predefined = Column(Boolean, nullable=False, default=False)
    is_enabled = Column(Boolean, nullable=False, default=True)
    display_order = Column(Integer, nullable=False, default=0)

    # Funnel topology
    is_funnel_stage = Column(Boolean, nullable=False, default=True)
    # NULL for non-funnel buckets and for the funnel root. Otherwise must
    # reference another row's stage_key in the same (org, object_scope).
    parent_stage_key = Column(String(100))

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    organization = relationship("Organization", back_populates="pipeline_stages")

    __table_args__ = (
        UniqueConstraint('organization_id', 'object_scope', 'stage_key', name='uq_org_pipeline_stage'),
        Index('ix_org_pipeline_stages_scope', 'organization_id', 'object_scope', 'is_enabled'),
        Index('ix_org_pipeline_stages_parent', 'organization_id', 'object_scope', 'parent_stage_key'),
    )


class OrganizationLeadSourceMapping(Base):
    """Maps Salesforce lead_source picklist values to standard grouping buckets.

    Groups like 'google_ads', 'meta_ads', 'other' are defaults.
    Orgs can also create custom groups (e.g. 'referral', 'website').
    Used by SF Leads and SF Opportunities tabs in the synth report.
    """
    __tablename__ = "organization_lead_source_mappings"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    source_field_id = Column(Integer, ForeignKey("organization_salesforce_fields.id", ondelete="CASCADE"), nullable=False)

    # The raw Salesforce lead_source picklist value
    source_value = Column(String(255), nullable=False)

    # Grouping bucket
    group_name = Column(String(100), nullable=False)    # "google_ads", "meta_ads", "other", or custom slug
    group_label = Column(String(255), nullable=False)   # Display name ("Google Ads", "Meta Ads", custom name)
    is_default_group = Column(Boolean, default=False)    # True for google_ads/meta_ads/other

    # Display
    display_order = Column(Integer, default=0)
    is_active = Column(Boolean, default=True)

    # Timestamps
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    # Relationships
    organization = relationship("Organization", back_populates="lead_source_mappings")
    source_field = relationship("OrganizationSalesforceField", back_populates="lead_source_mappings")

    __table_args__ = (
        UniqueConstraint('organization_id', 'source_field_id', 'source_value', name='uq_org_lead_source_mapping'),
        Index('ix_org_lead_source_mappings_group', 'organization_id', 'group_name'),
        Index('ix_org_lead_source_mappings_field', 'source_field_id'),
    )


class OrganizationLeadSourceCampaignMapping(Base):
    """Maps a Salesforce lead_source value to a specific ad platform campaign.

    Enables per-source spend/performance attribution by linking SF lead sources
    to Google Ads or Meta Ads campaign IDs. One campaign per source_value;
    many source_values can point to the same campaign.
    """
    __tablename__ = "organization_lead_source_campaign_mappings"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)

    # The raw SF lead_source picklist value (same value used in OrganizationLeadSourceMapping)
    source_value = Column(String(255), nullable=False)

    # Ad platform identification
    platform = Column(String(50), nullable=False)           # "google_ads" or "meta_ads"
    campaign_id = Column(String(100), nullable=False)       # String for both platforms
    campaign_name = Column(String(500), nullable=True)      # Denormalized for display

    # Timestamps
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc),
                        onupdate=lambda: datetime.now(timezone.utc))

    # Relationships
    organization = relationship("Organization", back_populates="lead_source_campaign_mappings")

    __table_args__ = (
        UniqueConstraint('organization_id', 'source_value', 'campaign_id', name='uq_org_lead_source_campaign_mapping'),
        Index('ix_org_ls_campaign_mappings_org', 'organization_id'),
    )


class SynthReportTakeaway(Base):
    """AI-generated key takeaways for synth report, produced weekly by Clarion."""
    __tablename__ = "synth_report_takeaways"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    facility_id = Column(String(36), ForeignKey("facilities.id"), nullable=True, index=True)
    generated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    period_start = Column(DateTime(timezone=True), nullable=False)
    period_end = Column(DateTime(timezone=True), nullable=False)
    report_type = Column(String(50), nullable=False, default="combined")  # "sf_leads", "sf_opps", "combined"
    # Time horizon the takeaway analyzes. '30d' = strategic / multi-week
    # patterns; '7d' = this-week shifts and 24–72h actions. The Pulse page
    # exposes both via a header toggle. Defaults to '30d' for backward
    # compatibility with the existing Synth Report flow.
    window = Column(String(8), nullable=False, server_default="30d")
    insights = Column(JSONB, nullable=True)            # [{category, title, body, severity}]
    recommended_actions = Column(JSONB, nullable=True)  # [{priority, action, impact, timeline}]
    model_used = Column(String(100), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    organization = relationship("Organization")

    __table_args__ = (
        Index('ix_synth_takeaways_org_date', 'organization_id', 'generated_at'),
        Index('ix_synth_takeaways_org_type_window', 'organization_id', 'report_type', 'window', 'generated_at'),
    )


class ReportSavedView(Base):
    """Database-backed saved view configs for synth report tabs.

    Each view stores filter selections (date range, lead source groups, stages,
    visible columns, etc.) scoped to a user + org + report type.
    """
    __tablename__ = "report_saved_views"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)

    # Which report tab this view belongs to
    report_type = Column(String(50), nullable=False)  # "google_ads", "meta_ads", "sf_leads", "sf_opportunities"

    # View metadata
    name = Column(String(255), nullable=False)
    filters = Column(JSONB, nullable=False, default=dict)  # {date_range, lead_source_groups, stages, columns, etc.}
    is_default = Column(Boolean, default=False)

    # Timestamps
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    # Relationships
    organization = relationship("Organization", back_populates="report_saved_views")
    user = relationship("User")

    __table_args__ = (
        Index('ix_report_saved_views_user', 'organization_id', 'user_id', 'report_type'),
    )


class CRMListView(Base):
    """Salesforce-parity saved list views for the CRM leads page.

    Stores named filter + column combinations per user (or shared for the org).
    Examples: "Recently Viewed", "My New Leads", "LTFU Potential".
    """
    __tablename__ = "crm_list_views"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)

    name = Column(String(255), nullable=False)
    filter_json = Column(JSONB, nullable=False, default=dict, server_default='{}')
    column_config = Column(JSONB, nullable=True)
    sort_by = Column(String(50), nullable=True)
    sort_order = Column(String(10), nullable=True)
    is_default = Column(Boolean, default=False, server_default='false')
    is_shared = Column(Boolean, default=False, server_default='false')
    # Discriminator for system views. NULL = ordinary user view;
    # 'hotlist' = the org's editable Hotlist definition (one per org).
    # Added in migration 233.
    view_kind = Column(String(32), nullable=True)

    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    organization = relationship("Organization")
    user = relationship("User")

    __table_args__ = (
        Index('ix_crm_list_views_user', 'organization_id', 'user_id'),
    )


# =============================================================================
# SaaS Onboarding Models
# =============================================================================

class BAAAcceptance(Base):
    """
    HIPAA Business Associate Agreement acceptance records.

    Tracks when an organization accepted each version of the BAA,
    including IP address and user agent for audit purposes.
    """
    __tablename__ = "baa_acceptances"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    accepted_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    baa_version = Column(String(20), nullable=False)
    accepted_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    ip_address = Column(String(45), nullable=True)
    user_agent = Column(String(500), nullable=True)

    # Relationships
    organization = relationship("Organization")
    accepted_by = relationship("User")

    __table_args__ = (
        Index('ix_baa_org_version', 'organization_id', 'baa_version'),
    )

    def __repr__(self):
        return f"<BAAAcceptance(org={self.organization_id}, version='{self.baa_version}')>"


class OrganizationInvitation(Base):
    """
    Team member invitations for organizations.

    Tracks pending, accepted, expired, and revoked invitations.
    Tokens are secure random strings used in invitation links.
    """
    __tablename__ = "organization_invitations"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    invited_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    email = Column(String(255), nullable=False)
    role = Column(String(50), nullable=False, default='rep')  # admin, manager, rep, biller
    # Per-facility scope chosen at invite time (Epic 12 Phase 8b unified
    # invite flow). Empty list = org-wide; on accept we create one
    # UserFacilityAssignment row per id in this list.
    facility_ids = Column(JSONB, nullable=False, server_default=text("'[]'::jsonb"), default=list)
    token = Column(String(64), nullable=False, unique=True, index=True)
    status = Column(String(20), nullable=False, default='pending')  # pending, accepted, expired, revoked
    expires_at = Column(DateTime, nullable=False)
    accepted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    organization = relationship("Organization", back_populates="invitations")
    invited_by = relationship("User")

    __table_args__ = (
        Index('ix_invitation_org_status', 'organization_id', 'status'),
    )

    def __repr__(self):
        return f"<OrganizationInvitation(org={self.organization_id}, email='{self.email}', status='{self.status}')>"


class OrganizationUsageMetric(Base):
    """
    Usage metering for organizations.

    Tracks daily/monthly counts of various metrics (AI queries, leads created, etc.)
    for billing visibility and analytics. Uses PostgreSQL upsert for efficient counting.
    """
    __tablename__ = "organization_usage_metrics"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    metric_type = Column(String(50), nullable=False)  # ai_queries, leads_created, api_calls
    period = Column(String(10), nullable=False)  # daily, monthly
    period_start = Column(Date, nullable=False)
    count = Column(Integer, default=0, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint('organization_id', 'metric_type', 'period', 'period_start',
                         name='uq_usage_metric_org_type_period'),
        Index('ix_usage_org_type_period', 'organization_id', 'metric_type', 'period_start'),
    )


# =============================================================================
# ML Model Versioning & A/B Testing
# =============================================================================

class MLModelVersion(Base):
    """
    DB-backed registry of every trained ML model version.

    Replaces the filesystem-only ACTIVE_VERSION + metadata.json approach.
    Every save/train operation writes a row here so versions are queryable,
    auditable, and linkable to A/B tests.
    """
    __tablename__ = "ml_model_versions"

    id = Column(Integer, primary_key=True, index=True)
    model_type = Column(String(50), nullable=False, index=True)
    # e.g. lead, creative, fatigue, demographic, anomaly, call_prediction, lead_prediction
    version_string = Column(String(30), nullable=False)
    # e.g. 1.0.0, 1.1.0_learned
    status = Column(String(20), nullable=False, default='registered')
    # training | registered | active | archived | deprecated
    is_active = Column(Boolean, default=False, nullable=False)

    training_started_at = Column(DateTime, nullable=True)
    training_completed_at = Column(DateTime, nullable=True)
    training_duration_seconds = Column(Integer, nullable=True)

    training_params = Column(JSONB, nullable=True)       # hyperparameters used
    training_data_info = Column(JSONB, nullable=True)    # start_date, end_date, row_count, features
    metrics = Column(JSONB, nullable=True)               # mae, rmse, r2, auc, f1, precision, recall
    feature_columns = Column(JSONB, nullable=True)       # ordered list of feature names

    parent_version_id = Column(Integer, ForeignKey("ml_model_versions.id"), nullable=True)
    feedback_source = Column(String(100), nullable=True)  # ml_change_learnings | manual | scheduled

    model_file_path = Column(String(500), nullable=True)  # ./models/<type>/<version>/ or s3://...
    model_file_hash = Column(String(64), nullable=True)   # SHA-256 of primary pkl file

    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True)

    # Self-referential lineage
    parent_version = relationship("MLModelVersion", remote_side="MLModelVersion.id", foreign_keys="MLModelVersion.parent_version_id")

    # Back-refs from A/B tests
    ab_tests_as_control = relationship("MLABTest", foreign_keys="MLABTest.control_version_id", back_populates="control_version")
    ab_tests_as_treatment = relationship("MLABTest", foreign_keys="MLABTest.treatment_version_id", back_populates="treatment_version")

    __table_args__ = (
        UniqueConstraint('model_type', 'version_string', name='uq_ml_model_type_version'),
        Index('ix_ml_model_version_type_active', 'model_type', 'is_active'),
        Index('ix_ml_model_version_status', 'status'),
        Index('ix_ml_model_version_created_at', 'created_at'),
    )

    def __repr__(self):
        return f"<MLModelVersion(type='{self.model_type}', version='{self.version_string}', active={self.is_active})>"


class MLABTest(Base):
    """
    A/B test configuration and results between two model versions.

    Routes a configurable percentage of prediction traffic to a 'treatment'
    version while keeping the rest on the 'control' version.  After enough
    samples are collected, compute_test_results() runs a Welch t-test and
    records whether the treatment is significantly better.
    """
    __tablename__ = "ml_ab_tests"

    id = Column(Integer, primary_key=True, index=True)
    model_type = Column(String(50), nullable=False, index=True)
    test_name = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default='draft')
    # draft | running | paused | completed | cancelled

    control_version_id = Column(Integer, ForeignKey("ml_model_versions.id"), nullable=False)
    treatment_version_id = Column(Integer, ForeignKey("ml_model_versions.id"), nullable=False)

    control_split_pct = Column(Integer, default=50, nullable=False)    # % routed to control
    treatment_split_pct = Column(Integer, default=50, nullable=False)  # % routed to treatment
    split_rule = Column(String(30), default='random', nullable=False)
    # random | by_user_id | by_account_id | canary_percentage

    started_at = Column(DateTime, nullable=True)
    ended_at = Column(DateTime, nullable=True)
    min_sample_size = Column(Integer, default=100, nullable=True)
    primary_metric = Column(String(20), default='mae', nullable=False)
    # mae | rmse | r2 | auc | f1
    success_criteria = Column(Text, nullable=True)

    # Results (populated by get_test_results())
    is_statistically_significant = Column(Boolean, nullable=True)
    p_value = Column(Float, nullable=True)
    control_mean = Column(Float, nullable=True)
    treatment_mean = Column(Float, nullable=True)
    winner_version_id = Column(Integer, ForeignKey("ml_model_versions.id"), nullable=True)

    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True)

    control_version = relationship("MLModelVersion", foreign_keys=[control_version_id], back_populates="ab_tests_as_control")
    treatment_version = relationship("MLModelVersion", foreign_keys=[treatment_version_id], back_populates="ab_tests_as_treatment")
    winner_version = relationship("MLModelVersion", foreign_keys=[winner_version_id])
    predictions = relationship("MLPredictionLog", back_populates="ab_test")

    __table_args__ = (
        Index('ix_ml_ab_test_type_status', 'model_type', 'status'),
        Index('ix_ml_ab_test_started_at', 'started_at'),
    )

    def __repr__(self):
        return f"<MLABTest(id={self.id}, name='{self.test_name}', status='{self.status}')>"


class MLPredictionLog(Base):
    """
    Per-prediction log used to compute A/B test results post-hoc.

    Predictions are logged at request time with prediction_value only.
    actual_value is back-filled by the ML feedback loop once the real
    outcome is known, enabling MAE/RMSE computation per arm.
    """
    __tablename__ = "ml_predictions_log"

    id = Column(Integer, primary_key=True, index=True)
    ab_test_id = Column(Integer, ForeignKey("ml_ab_tests.id"), nullable=True, index=True)
    model_type = Column(String(50), nullable=False, index=True)
    model_version_id = Column(Integer, ForeignKey("ml_model_versions.id"), nullable=False, index=True)
    prediction_timestamp = Column(DateTime, default=datetime.utcnow, index=True)

    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    account_id = Column(String(50), nullable=True)
    campaign_id = Column(String(50), nullable=True)
    ad_id = Column(String(50), nullable=True)

    prediction_value = Column(Float, nullable=False)
    actual_value = Column(Float, nullable=True)    # back-filled by feedback loop
    residual = Column(Float, nullable=True)         # actual - predicted

    prediction_input = Column(JSONB, nullable=True)  # input features snapshot (optional)

    ab_test = relationship("MLABTest", back_populates="predictions")
    model_version = relationship("MLModelVersion")

    __table_args__ = (
        Index('ix_ml_pred_log_abtest_type_ts', 'ab_test_id', 'model_type', 'prediction_timestamp'),
        Index('ix_ml_pred_log_version_ts', 'model_version_id', 'prediction_timestamp'),
    )

    def __repr__(self):
        return f"<MLPredictionLog(id={self.id}, version_id={self.model_version_id}, pred={self.prediction_value})>"


# =============================================================================
# ORGANIZATION META PAGES (Facebook Pages connected for lead retrieval)
# =============================================================================

class OrganizationMetaPage(Base):
    """
    Facebook Pages connected by an organization for Meta Lead retrieval.

    Bridges webhook events (which arrive with a page_id) to the owning
    organization. Each page stores its own encrypted page access token
    and webhook subscription status.
    """
    __tablename__ = "organization_meta_pages"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    oauth_connection_id = Column(String(36), ForeignKey("organization_oauth_connections.id", ondelete="SET NULL"), nullable=True, index=True)

    # Facebook Page identifiers
    page_id = Column(String(50), nullable=False)
    page_name = Column(String(255), nullable=True)

    # Page-specific access token (encrypted at rest using Fernet)
    page_access_token_encrypted = Column(Text, nullable=True)

    # Connection status
    is_active = Column(Boolean, default=True)
    is_subscribed = Column(Boolean, default=False)  # Whether leadgen webhook subscription is active
    subscription_error = Column(Text, nullable=True)

    # Tracking
    connected_at = Column(DateTime, default=datetime.utcnow)
    last_lead_received_at = Column(DateTime, nullable=True)
    leads_count = Column(Integer, default=0)

    # Leads Access health probe (Meta requires manual CRM assignment in
    # Business Manager → Leads Access; webhook subscription alone doesn't
    # deliver leads). Populated by app/workers/meta_leads_health_tasks.py.
    lead_access_status = Column(String(32), nullable=True)  # healthy | revoked | stale | unchecked
    lead_access_last_checked_at = Column(DateTime(timezone=True), nullable=True)
    lead_access_last_error = Column(Text, nullable=True)

    # Epic 12 Phase 8a follow-up: pages are the canonical per-facility unit
    # on the Meta side (1 page = 1 brand most of the time). Ad accounts may
    # serve multiple pages, so we keep facility_id on accounts for the
    # shared-account override case but resolve facility from page first.
    facility_id = Column(
        String(36),
        ForeignKey("facilities.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Relationships
    organization = relationship("Organization", back_populates="meta_pages")
    oauth_connection = relationship("OrganizationOAuthConnection", back_populates="meta_pages", foreign_keys=[oauth_connection_id])
    meta_leads = relationship("OrganizationMetaLead", back_populates="page", foreign_keys="[OrganizationMetaLead.page_id_ref]")

    __table_args__ = (
        UniqueConstraint('organization_id', 'page_id', name='uq_org_meta_page'),
        Index('ix_meta_page_page_id', 'page_id'),  # Critical for webhook lookup across all orgs
    )

    def set_page_access_token(self, token: str) -> None:
        """Set the page access token with encryption."""
        from app.core.encryption import encrypt_token
        self.page_access_token_encrypted = encrypt_token(token) if token else None

    def get_page_access_token(self):
        """Get the decrypted page access token."""
        if not self.page_access_token_encrypted:
            return None
        from app.core.encryption import decrypt_token
        return decrypt_token(self.page_access_token_encrypted)

    def __repr__(self):
        return f"<OrganizationMetaPage(org={self.organization_id}, page_id={self.page_id}, subscribed={self.is_subscribed})>"


# =============================================================================
# ORGANIZATION META LEADS (Leads from Facebook Lead Ads via webhooks)
# =============================================================================

class OrganizationMetaLead(Base):
    """
    Clean CRM-style table for Meta (Facebook) leads retrieved via webhooks.

    Decoupled from the PowerDialerLead table — no dialer-specific fields.
    Leads can be promoted to the dialer via a separate action that copies
    data into PowerDialerLead.
    """
    __tablename__ = "organization_meta_leads"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    # Facility is derived at read time from campaign_id via
    # organization_meta_ads_accounts + facility_campaign_overrides
    # (Epic 12 Phase 4 rearchitect). No stored facility_id column.

    # Meta identifiers
    meta_lead_id = Column(String(50), nullable=False, index=True)
    form_id = Column(String(50), nullable=True, index=True)
    page_id = Column(String(50), nullable=True, index=True)

    # FK to organization_meta_pages for relationship
    page_id_ref = Column(String(36), ForeignKey("organization_meta_pages.id", ondelete="SET NULL"), nullable=True)

    # Ad attribution
    ad_id = Column(String(50), nullable=True)
    ad_name = Column(String(500), nullable=True)
    adset_id = Column(String(50), nullable=True)
    adset_name = Column(String(500), nullable=True)
    campaign_id = Column(String(50), nullable=True)
    campaign_name = Column(String(500), nullable=True)
    form_name = Column(String(500), nullable=True)

    # Contact info (encrypted at rest)
    full_name = Column(EncryptedString, nullable=True)
    first_name = Column(EncryptedString, nullable=True)
    last_name = Column(EncryptedString, nullable=True)
    email = Column(EncryptedString, nullable=True)
    phone_number = Column(EncryptedString, nullable=True)  # Normalized E.164
    phone_raw = Column(EncryptedString, nullable=True)      # Original format

    # PII hashes for dedup/search without decryption
    phone_number_hash = Column(String(64), nullable=True, index=True)
    email_hash = Column(String(64), nullable=True, index=True)

    # Location
    city = Column(String(100), nullable=True)
    state = Column(String(50), nullable=True, index=True)
    zip_code = Column(String(20), nullable=True)
    country = Column(String(50), nullable=True)

    # Form responses (custom questions beyond standard fields)
    form_responses = Column(JSONB, nullable=True)

    # Meta metadata
    platform = Column(String(20), nullable=True)  # 'fb' or 'ig'
    is_organic = Column(Boolean, default=False)
    created_time = Column(DateTime(timezone=True), nullable=True)  # Lead creation time from Meta

    # Status: new, contacted, qualified, promoted, archived
    status = Column(String(50), default='new', nullable=False, index=True)

    # Promotion to dialer
    promoted_to_dialer_at = Column(DateTime, nullable=True)
    promoted_lead_id = Column(Integer, nullable=True)  # ID in power_dialer_leads if promoted

    # CRM prospect link
    crm_lead_id = Column(Integer, nullable=True, index=True)  # ID in crm_enhancement if prospect created

    # Timestamps
    # NOTE: created_at is a naive DateTime (not DateTime(timezone=True)) but
    # the column is implicitly UTC — the default=datetime.utcnow contract
    # locks all writes to UTC, and synth_report / meta_attribution_fetcher
    # apply UTC bounds derived from the org's TZ on top of that. Any new
    # writer must use datetime.utcnow (or aware-then-converted-to-UTC) to
    # preserve this. A follow-up should switch to DateTime(timezone=True)
    # for symmetry with the SF lead/opp timestamps.
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    organization = relationship("Organization", back_populates="meta_leads")
    page = relationship("OrganizationMetaPage", back_populates="meta_leads", foreign_keys=[page_id_ref])

    __table_args__ = (
        UniqueConstraint('organization_id', 'meta_lead_id', name='uq_org_meta_lead_id'),
        Index('ix_org_meta_leads_org_status', 'organization_id', 'status'),
        Index('ix_org_meta_leads_org_created', 'organization_id', 'created_at'),
    )

    def __repr__(self):
        return f"<OrganizationMetaLead(id={self.id}, org={self.organization_id}, meta_lead_id={self.meta_lead_id}, status={self.status})>"


# =============================================================================
# META LEAD FORMS (per-form config: CTM forwarding URL + enable toggle)
# =============================================================================

class MetaLeadForm(Base):
    """
    One row per (organization, Meta lead form). Populated by a periodic
    discovery task that calls /{page_id}/leadgen_forms on Meta Graph and
    upserts here. Hosts per-form config used to forward each new Meta lead
    to a CallTrackingMetrics FormReactor URL (replacing the old Zapier path).
    """
    __tablename__ = "meta_lead_forms"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    page_id_ref = Column(String(36), ForeignKey("organization_meta_pages.id", ondelete="SET NULL"), nullable=True, index=True)

    # Meta identifiers
    page_id = Column(String(50), nullable=True, index=True)
    form_id = Column(String(50), nullable=False, index=True)
    form_name = Column(String(500), nullable=True)

    # Discovery bookkeeping
    first_seen_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    last_seen_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    # Meta's own creation timestamp from Graph API (`created_time` on the
    # leadgen form). NOT a DB-row timestamp — sourced from Meta directly.
    # Nullable for forms ingested before this column existed; the next
    # discovery sync will populate it via the upsert path.
    meta_created_time = Column(DateTime, nullable=True)

    # CTM forwarding config
    ctm_receiver_url = Column(Text, nullable=True)
    # Optional FK to a cached CTM FormReactor. When set, ctm_receiver_url is
    # mirrored from the reactor's receiver_url (and kept in sync on cascade).
    # Nulled out when an admin overrides the URL manually per-form.
    ctm_form_reactor_id = Column(
        String(36),
        ForeignKey("ctm_form_reactors.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    forwarding_enabled = Column(Boolean, default=False, nullable=False)

    # Forwarding health
    last_forwarded_at = Column(DateTime, nullable=True)
    last_forward_error = Column(Text, nullable=True)
    last_forward_status_code = Column(Integer, nullable=True)
    forward_error_count = Column(Integer, default=0, nullable=False)

    # Ads observed for this form (accumulated from lead insert path).
    # Shape: [{"ad_id": str, "ad_name": str, "campaign_name": str, "last_seen_at": ISO8601}]
    linked_ads = Column(JSONB, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint('organization_id', 'form_id', name='uq_meta_lead_form_org_form'),
        Index('ix_meta_lead_forms_org_enabled', 'organization_id', 'forwarding_enabled'),
    )

    def __repr__(self):
        return f"<MetaLeadForm(org={self.organization_id}, form_id={self.form_id}, enabled={self.forwarding_enabled})>"


# =============================================================================
# CTM FORM REACTORS (cache of CallTrackingMetrics FormReactor endpoints)
# =============================================================================

class CtmFormReactor(Base):
    """
    One row per (organization, CTM FormReactor). Synced daily from CTM's
    /api/v1/accounts/{account_id}/form_reactors.json endpoint. Holds the full
    receiver URL (with the per-reactor ?key=... query param) so many Meta forms
    can be mapped to one reactor and share the same destination.

    A CTM key rotation is handled by re-syncing + cascading the new URL to every
    MetaLeadForm linked via ctm_form_reactor_id.
    """
    __tablename__ = "ctm_form_reactors"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Which CTM account this reactor belongs to (FK -> organization_ctm_accounts,
    # which has an INTEGER PK). Nullable for the migration's ADD COLUMN step;
    # backfilled to the org's default account. The same ctm_reactor_id can
    # legitimately appear under two different CTM accounts, so uniqueness is
    # keyed on (account, reactor) not (org, reactor).
    organization_ctm_account_id = Column(
        Integer,
        ForeignKey("organization_ctm_accounts.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )

    # CTM identifiers
    ctm_reactor_id = Column(String(255), nullable=False)  # e.g. FRT472ABB...
    name = Column(String(500), nullable=True)
    tracking_source = Column(String(255), nullable=True)

    # Full POST URL including ?key=...  — the source of truth for forwarding
    receiver_url = Column(Text, nullable=True)

    # False once CTM stops returning it; we keep the row so linked meta forms
    # don't lose their FK.
    is_active = Column(Boolean, default=True, nullable=False)

    # Companion Tracking Source — CTM activities are tagged with the source's
    # numeric filter_id (`source_id` on the activity) and SID (`source_sid`).
    # Populated by /sources backfill so we can match activities back to a
    # reactor accurately. Nullable: not every reactor has a 1:1 source.
    ctm_tracking_source_id = Column(String(64), nullable=True)
    ctm_tracking_source_sid = Column(String(255), nullable=True)
    tracking_source_linked_at = Column(DateTime(timezone=True), nullable=True)

    first_seen_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    last_synced_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint('organization_ctm_account_id', 'ctm_reactor_id', name='uq_ctm_form_reactor_account_id'),
        Index('ix_ctm_form_reactors_org_active', 'organization_id', 'is_active'),
        Index('ix_ctm_form_reactors_tracking_source_id', 'ctm_tracking_source_id'),
    )

    def __repr__(self):
        return f"<CtmFormReactor(org={self.organization_id}, ctm_reactor_id={self.ctm_reactor_id}, active={self.is_active})>"


class GoodCallChunk(Base):
    """
    Chunked windows of high-quality CTM call transcripts for RAG-based live coaching.

    Each row is a ~10-turn window from a real admissions call. At coaching time,
    the live transcript is embedded and the most similar chunk is retrieved and
    injected into Claude's prompt as a concrete example of a good call.
    """
    __tablename__ = "good_call_chunks"

    id = Column(Integer, primary_key=True, autoincrement=True)

    # Source call metadata
    ctm_call_id = Column(String(50), nullable=False, index=True)
    call_date = Column(String(50), nullable=True)
    agent_name = Column(String(100), nullable=True)
    duration_seconds = Column(Integer, nullable=True)
    outcome = Column(String(200), nullable=True)   # "admitted", "booked", "vob", etc.

    # Chunk position within the call
    chunk_index = Column(Integer, nullable=False)   # 0-based position in call
    total_chunks = Column(Integer, nullable=False)  # total chunks for this call
    call_stage = Column(String(50), nullable=True)  # open, pitch, insurance, close

    # The actual text of this chunk (10 turns)
    chunk_text = Column(Text, nullable=False)

    # Embedding (OpenAI text-embedding-3-small, 1536 dims)
    embedding = Column(Vector(1536), nullable=True)
    embedded_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        Index("ix_good_call_chunks_call_id", "ctm_call_id"),
        Index("ix_good_call_chunks_outcome", "outcome"),
        Index("ix_good_call_chunks_stage", "call_stage"),
    )


class CRMLeadNote(Base):
    """Notes and activity entries on CRM leads — powers the Activity Timeline and Chatter tabs."""
    __tablename__ = "crm_lead_notes"

    id = Column(String(36), primary_key=True)  # UUID
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, index=True)
    lead_id = Column(Integer, ForeignKey('crm_enhancement.id', ondelete='CASCADE'), nullable=True, index=True)
    contact_id = Column(String(36), ForeignKey('crm_contacts.id', ondelete='CASCADE'), nullable=True, index=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True, index=True)
    content = Column(Text, nullable=False)
    note_type = Column(String(30), default='comment', nullable=False)
    # note_type values: comment, call_note, status_change, system, assignment, follow_up
    is_pinned = Column(Boolean, default=False)
    parent_note_id = Column(String(36), ForeignKey('crm_lead_notes.id', ondelete='CASCADE'), nullable=True)
    metadata_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User")
    lead = relationship("CRMEnhancement", backref="lead_notes")
    contact = relationship("CRMContact", backref="contact_notes")
    replies = relationship("CRMLeadNote", backref=backref("parent", remote_side="CRMLeadNote.id"))

    __table_args__ = (
        Index("ix_crm_lead_notes_lead_created", "lead_id", "created_at"),
        Index("ix_crm_lead_notes_org_lead", "organization_id", "lead_id"),
    )


class CRMVOBRecord(Base):
    """Per-lead VOB workflow records — Salesforce-parity "VOBs" related list."""
    __tablename__ = "crm_vob_records"

    id = Column(String(36), primary_key=True)  # UUID
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, index=True)
    lead_id = Column(Integer, ForeignKey('crm_enhancement.id', ondelete='CASCADE'), nullable=False, index=True)
    ben_eligibility_check_id = Column(String(36), nullable=True, index=True)  # Links to BenEligibilityCheck that auto-created this record

    pulled_by_user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    pulled_at = Column(DateTime, nullable=True)

    insurance_provider = Column(String(255), nullable=True)
    member_id = Column(String(100), nullable=True)
    plan_type = Column(String(100), nullable=True)

    status = Column(String(50), default='sent', nullable=False)
    priority = Column(String(20), nullable=True)

    deductible = Column(Numeric(12, 2), nullable=True)
    deductible_met = Column(Numeric(12, 2), nullable=True)
    out_of_pocket_max = Column(Numeric(12, 2), nullable=True)
    oop_met = Column(Numeric(12, 2), nullable=True)
    coinsurance_percent = Column(Integer, nullable=True)
    copay = Column(Numeric(12, 2), nullable=True)

    approved_by_user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    denial_reason = Column(Text, nullable=True)
    approval_notes = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    submit_to_google = Column(Boolean, default=False, nullable=False)
    facility_name = Column(String(255), nullable=True)

    # Manager / Approval Chain (Salesforce-parity)
    pa_approval_status = Column(String(50), nullable=True)  # pending, approved, denied
    pa_reviewed_by_user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    pa_approval_notes = Column(Text, nullable=True)
    program = Column(String(100), nullable=True)
    minimum_amount_needed = Column(Numeric(12, 2), nullable=True)
    file_priority = Column(String(20), nullable=True)  # low, medium, high, urgent
    loss_qa = Column(Boolean, nullable=True)
    loss_review_by_user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)

    # ── Expanded policy + coverage fields (migration 193) ─────────────
    # The VOB PDF parser extracts these from billing-company Salesforce PDFs.
    # Before 193 they were dropped after parsing because the schema only had
    # the 11 benefit-summary columns above. Keeping them as concrete columns
    # (not just JSONB) so they're queryable for reporting and surfaceable in
    # the drawer UI without a JSON lookup.

    # Policy info
    group_number = Column(String(100), nullable=True)
    payer_id = Column(String(50), nullable=True)
    funding_type = Column(String(50), nullable=True)
    insurance_phone = Column(String(50), nullable=True)
    claims_address = Column(Text, nullable=True)
    effective_date = Column(Date, nullable=True)
    term_date = Column(Date, nullable=True)
    policy_comments = Column(Text, nullable=True)

    # Patient responsibility (remaining amounts — different from accumulators)
    remaining_deductible = Column(Numeric(12, 2), nullable=True)
    remaining_oop = Column(Numeric(12, 2), nullable=True)
    total_remaining_pr = Column(Numeric(12, 2), nullable=True)
    pr_comments = Column(Text, nullable=True)

    # Authorization
    auth_required = Column(String(255), nullable=True)  # e.g. "Yes for Detox/Res/PHP"
    auth_phone_number = Column(String(50), nullable=True)
    authorization_dept = Column(String(255), nullable=True)
    day_limits = Column(Text, nullable=True)
    pre_cert_penalty = Column(Text, nullable=True)

    # Level-of-care coverage — five rows in the Salesforce coverage/codes
    # table. Each has a yes/no/conditional answer plus a free-form details
    # column. Kept as separate fields so reporting can filter on "covered
    # for PHP" without parsing free text.
    coverage_detox = Column(String(50), nullable=True)
    coverage_detox_details = Column(Text, nullable=True)
    coverage_residential = Column(String(50), nullable=True)
    coverage_residential_details = Column(Text, nullable=True)
    coverage_php = Column(String(50), nullable=True)
    coverage_php_details = Column(Text, nullable=True)
    coverage_iop = Column(String(50), nullable=True)
    coverage_iop_details = Column(Text, nullable=True)
    coverage_op = Column(String(50), nullable=True)
    coverage_op_details = Column(Text, nullable=True)
    coverage_comments = Column(Text, nullable=True)

    # Reference / audit-of-payer-call
    insurance_rep = Column(String(255), nullable=True)
    reference_number = Column(String(100), nullable=True)
    verified_by = Column(String(255), nullable=True)
    verified_date_time = Column(String(100), nullable=True)  # PDF format varies — kept as text

    # ── Remaining parser fields (migration 195) ───────────────────────
    # Migration 193 covered the high-priority biller-review fields. 195
    # promotes the remaining parser output out of parsed_pdf_data JSONB
    # so the drawer and reporting can read them as ordinary columns.
    # Y/N flag columns stay VARCHAR (not BOOLEAN) because payers respond
    # with qualifier strings like "Yes for Detox/Res/PHP" that we want
    # to keep intact.

    # Subscriber identity
    subscriber_ssn = Column(String(50), nullable=True)
    subscriber_relationship = Column(String(50), nullable=True)
    subscriber_address = Column(Text, nullable=True)

    # Pharmacy
    pharmacy_vendor = Column(String(255), nullable=True)
    pharmacy_vendor_phone = Column(String(50), nullable=True)

    # Coordination of benefits
    date_of_last_cob = Column(Date, nullable=True)

    # Policy flags
    aob_ptp = Column(String(20), nullable=True)
    is_primary_policy = Column(String(20), nullable=True)
    cobra = Column(String(20), nullable=True)
    plan_through_employer = Column(String(20), nullable=True)
    month_to_month_plan = Column(String(20), nullable=True)
    aca_plan = Column(String(20), nullable=True)
    vob_complete = Column(String(20), nullable=True)
    ded_applies_to_oop = Column(String(20), nullable=True)
    coins_apply_to_oop = Column(String(20), nullable=True)
    ua_covered = Column(String(20), nullable=True)
    freestanding_facility_covered = Column(String(20), nullable=True)

    # Plan attributes
    plan_year_calendar_year = Column(String(50), nullable=True)
    individual_family_plan = Column(String(50), nullable=True)

    # Cost-share rules
    oon_fee_schedule = Column(String(255), nullable=True)
    preexisting_exclusions = Column(Text, nullable=True)
    third_party_pricing = Column(String(255), nullable=True)

    # UA / drug screen
    dollar_limits = Column(String(255), nullable=True)
    ua_limits_restrictions = Column(Text, nullable=True)
    ua_code_80305 = Column(String(255), nullable=True)

    # Misc
    state_restrictions = Column(Text, nullable=True)

    # Full parsed output from uploaded billing company VOB PDFs (Salesforce print-to-PDF)
    parsed_pdf_data = Column(JSON, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    pulled_by = relationship("User", foreign_keys=[pulled_by_user_id])
    approved_by = relationship("User", foreign_keys=[approved_by_user_id])
    pa_reviewed_by = relationship("User", foreign_keys=[pa_reviewed_by_user_id])
    loss_reviewed_by = relationship("User", foreign_keys=[loss_review_by_user_id])
    lead = relationship("CRMEnhancement", backref="vob_records")

    __table_args__ = (
        Index("ix_crm_vob_records_org_lead", "organization_id", "lead_id"),
        Index("ix_crm_vob_records_status", "status"),
        Index("ix_crm_vob_records_lead_created", "lead_id", "created_at"),
        # Reporting: "VOBs expiring in next N days" runs term_date scans
        Index("ix_crm_vob_records_term_date", "term_date"),
    )


class CRMLeadFile(Base):
    """File attachments for CRM leads — documents, images, PDFs, etc."""
    __tablename__ = "crm_lead_files"

    id = Column(String(36), primary_key=True)  # UUID
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, index=True)
    lead_id = Column(Integer, ForeignKey('crm_enhancement.id', ondelete='CASCADE'), nullable=False, index=True)
    uploaded_by_user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)

    file_name = Column(String(500), nullable=False)  # Original filename
    file_key = Column(String(1000), nullable=False)   # S3 key / storage path
    file_size = Column(Integer, nullable=True)         # Bytes
    content_type = Column(String(200), nullable=True)  # MIME type
    description = Column(Text, nullable=True)

    # Optional link to a VOB record (for VOB-specific file attachments like verification PDFs)
    vob_record_id = Column(String(36), ForeignKey('crm_vob_records.id', ondelete='CASCADE'), nullable=True, index=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    uploaded_by = relationship("User", foreign_keys=[uploaded_by_user_id])
    lead = relationship("CRMEnhancement", backref="files")
    vob_record = relationship("CRMVOBRecord", backref="files")

    __table_args__ = (
        Index("ix_crm_lead_files_org_lead", "organization_id", "lead_id"),
    )


class CRMAccount(Base):
    """Parent organization for nurture contacts — referring facility, family unit, etc."""
    __tablename__ = "crm_accounts"

    id = Column(String(36), primary_key=True)  # UUID
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    account_type = Column(String(50), nullable=True)
    # account_type: referral_source, family, facility, alumni, partner, other
    industry = Column(String(100), nullable=True)
    website = Column(String(255), nullable=True)
    phone = Column(String(50), nullable=True)
    billing_address = Column(Text, nullable=True)
    billing_city = Column(String(100), nullable=True)
    billing_state = Column(String(50), nullable=True)
    billing_zip = Column(String(20), nullable=True)
    description = Column(Text, nullable=True)
    custom_fields = Column(JSON, nullable=True)
    owner_user_id = Column(Integer, nullable=True, index=True)
    created_by_user_id = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    contacts = relationship("CRMContact", back_populates="account")

    __table_args__ = (
        Index("ix_crm_accounts_org_name", "organization_id", "name"),
    )


class CRMContact(Base):
    """Nurture prospect — long-lived person tracked outside the active lead pipeline.

    Distinct from CRMEnhancement (active leads in pipeline). Contacts are referral
    sources, alumni, families, past inquiries — engaged via activity tracking
    (last_activity_at, next_activity_at) rather than stage progression.

    A contact can be promoted to an active lead via converted_to_lead_id.
    """
    __tablename__ = "crm_contacts"

    id = Column(String(36), primary_key=True)  # UUID
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, index=True)
    account_id = Column(String(36), ForeignKey('crm_accounts.id', ondelete='SET NULL'), nullable=True, index=True)

    # Salesforce contact fields
    salutation = Column(String(20), nullable=True)
    first_name = Column(String(100), nullable=True)
    middle_name = Column(String(100), nullable=True)
    last_name = Column(String(100), nullable=False)
    suffix = Column(String(20), nullable=True)
    title = Column(String(150), nullable=True)
    department = Column(String(150), nullable=True)
    email = Column(String(255), nullable=True)
    phone = Column(String(50), nullable=True)
    mobile = Column(String(50), nullable=True)
    fax = Column(String(50), nullable=True)
    gclid = Column(String(255), nullable=True, index=True)
    reports_to_contact_id = Column(String(36), ForeignKey('crm_contacts.id', ondelete='SET NULL'), nullable=True)

    # Address
    mailing_street = Column(Text, nullable=True)
    mailing_city = Column(String(100), nullable=True)
    mailing_state = Column(String(50), nullable=True)
    mailing_zip = Column(String(20), nullable=True)
    mailing_country = Column(String(50), nullable=True)

    # HMAC hash columns for searchable PII
    email_hash = Column(String(64), nullable=True, index=True)
    phone_hash = Column(String(64), nullable=True, index=True)

    # Nurture-specific
    nurture_stage = Column(String(30), default='cold', nullable=False)
    # nurture_stage: cold, warm, engaged, re_engagement, do_not_contact
    source = Column(String(50), nullable=True)
    # source: referral, alumni, past_inquiry, event, import, manual, web
    tags = Column(JSON, nullable=True)  # array of label strings
    description = Column(Text, nullable=True)
    custom_fields = Column(JSON, nullable=True)

    # Activity tracking — drives the screenshot 3 widgets
    last_activity_at = Column(DateTime, nullable=True, index=True)
    next_activity_at = Column(DateTime, nullable=True, index=True)
    activity_count = Column(Integer, default=0, nullable=False)

    # Conversion link
    converted_to_lead_id = Column(Integer, ForeignKey('crm_enhancement.id', ondelete='SET NULL'), nullable=True)
    converted_at = Column(DateTime, nullable=True)

    # Ownership
    owner_user_id = Column(Integer, nullable=True, index=True)
    created_by_user_id = Column(Integer, nullable=True)

    # Soft delete
    is_deleted = Column(Boolean, default=False, nullable=False, index=True)
    deleted_at = Column(DateTime, nullable=True)
    deleted_by_user_id = Column(Integer, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Bidirectional SF sync (migration 226). Same semantics as the
    # matching columns on CRMEnhancement — see those docstrings.
    salesforce_id = Column(String(18), nullable=True, index=True)
    salesforce_last_sync_at = Column(DateTime(timezone=True), nullable=True)
    salesforce_last_synced_stage = Column(String(64), nullable=True)
    salesforce_object_type = Column(String(20), nullable=True)  # 'Contact'
    last_modified_by_sync = Column(Boolean, nullable=False, server_default=sa.text("false"), default=False)

    account = relationship("CRMAccount", back_populates="contacts")
    reports_to = relationship("CRMContact", remote_side=[id], backref="direct_reports")
    converted_lead = relationship("CRMEnhancement", foreign_keys=[converted_to_lead_id])

    __table_args__ = (
        Index("ix_crm_contacts_org_stage", "organization_id", "nurture_stage"),
        Index("ix_crm_contacts_org_owner", "organization_id", "owner_user_id"),
        Index("ix_crm_contacts_org_last_activity", "organization_id", "last_activity_at"),
        Index("ix_crm_contacts_org_next_activity", "organization_id", "next_activity_at"),
        Index("ix_crm_contacts_last_name", "last_name"),
    )


class LeadStageTransition(Base):
    """Records stage_status transitions for SF leads — populated by a PostgreSQL trigger."""
    __tablename__ = "lead_stage_transitions"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), nullable=False)
    lead_id = Column(Integer, nullable=False)
    salesforce_id = Column(String(18))

    from_stage_status = Column(String(100))
    # Now nullable: trigger fires on either stage_status OR custom_fields
    # changes; transitions driven by custom_fields-only updates have no
    # standard-column "to" value to record.
    to_stage_status = Column(String(100))
    from_status = Column(String(100))
    to_status = Column(String(100))
    # Snapshots of `custom_fields` JSONB from before/after the update so the
    # synth report can resolve user-mapped lead_status fields that live in
    # custom SF fields rather than the standard Status column.
    from_custom_fields = Column(JSONB)
    to_custom_fields = Column(JSONB)

    transitioned_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    __table_args__ = (
        Index("ix_lst_org_lead_time", "organization_id", "lead_id", "transitioned_at"),
        Index("ix_lst_org_time", "organization_id", "transitioned_at"),
    )


class OppStageTransition(Base):
    """Records stage_name transitions for SF opportunities — populated by a PostgreSQL trigger."""
    __tablename__ = "opp_stage_transitions"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), nullable=False)
    opportunity_id = Column(Integer, nullable=False)
    salesforce_id = Column(String(18))

    from_stage_name = Column(String(100))
    # Now nullable: trigger fires on either stage_name OR custom_fields
    # changes; transitions driven by custom_fields-only updates have no
    # standard-column "to" value to record.
    to_stage_name = Column(String(100))
    # Snapshots of `custom_fields` JSONB so synth-report queries can resolve
    # user-mapped opp_stage fields that point at custom SF fields.
    from_custom_fields = Column(JSONB)
    to_custom_fields = Column(JSONB)

    transitioned_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    __table_args__ = (
        Index("ix_ost_org_opp_time", "organization_id", "opportunity_id", "transitioned_at"),
        Index("ix_ost_org_time", "organization_id", "transitioned_at"),
    )


# =============================================================================
# CUSTOM FIELD DEFINITIONS — metadata-driven custom fields per tenant
# =============================================================================

class CustomFieldDefinition(Base):
    """Metadata-driven custom field definitions — one per (org, object_type, field_name)."""
    __tablename__ = "custom_field_definitions"

    id = Column(String(36), primary_key=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False)
    object_type = Column(String(30), nullable=False)  # lead, contact, account
    field_name = Column(String(100), nullable=False)
    field_type = Column(String(30), nullable=False)  # text, number, date, dropdown, multi_select, checkbox, currency
    field_label = Column(String(255), nullable=False)
    options = Column(JSON, nullable=True)  # for dropdown/multi_select choices
    section_name = Column(String(100), default='Custom Fields')
    display_order = Column(Integer, default=0)
    is_required = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, onupdate=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint('organization_id', 'object_type', 'field_name', name='uq_custom_field_org_type_name'),
        Index('ix_custom_field_defs_org_type', 'organization_id', 'object_type'),
    )


# =============================================================================
# CRM NOTIFICATION PREFERENCES
# =============================================================================

class CRMNotificationPref(Base):
    """Per-user CRM event notification preferences."""
    __tablename__ = "crm_notification_prefs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    event_type = Column(String(50), nullable=False)
    # event_type: lead_assigned, status_changed, task_due, task_overdue, no_activity, lead_created, note_added
    in_app_enabled = Column(Boolean, default=True)
    email_enabled = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    user = relationship("User")

    __table_args__ = (
        UniqueConstraint('user_id', 'event_type', name='uq_crm_notif_pref_user_event'),
        Index('ix_crm_notif_prefs_user', 'user_id'),
        Index('ix_crm_notif_prefs_org', 'organization_id'),
    )


class CRMNotificationPrefDefault(Base):
    """Global default preference per CRM event_type (R7).

    Replaces the soft-coded DEFAULT_PREFS dict in crm_notification_service.
    Lookup order in get_user_crm_pref: user row → this table → Python
    DEFAULT_PREFS (kept as last-resort fallback so a stale migration can't
    break runtime).
    """
    __tablename__ = "crm_notification_pref_defaults"

    event_type = Column(String(64), primary_key=True)
    in_app_enabled = Column(Boolean, nullable=False, default=True)
    email_enabled = Column(Boolean, nullable=False, default=False)
    description = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


# =============================================================================
# CRM LEAD FOLLOWERS — users subscribed to lead changes
# =============================================================================

class CRMLeadFollower(Base):
    """Tracks which users follow (subscribe to) a lead for change notifications."""
    __tablename__ = "crm_lead_followers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False)
    lead_id = Column(Integer, ForeignKey('crm_enhancement.id', ondelete='CASCADE'), nullable=False)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint('lead_id', 'user_id', name='uq_crm_follower_lead_user'),
        Index('ix_crm_followers_lead', 'lead_id'),
        Index('ix_crm_followers_user', 'user_id'),
        Index('ix_crm_followers_org', 'organization_id'),
    )


# =============================================================================
# CRM PICKLIST VALUES — org-configurable dropdowns replacing hardcoded enums
# =============================================================================

class CRMPicklistValue(Base):
    """Per-org picklist values for configurable CRM dropdowns.

    Replaces hardcoded frontend constants (LEAD_STATUSES, DISPOSITIONS,
    LEAD_SOURCES, QUALIFYING_FACTORS, NURTURE_STAGES, PIPELINE_STAGES, etc.)
    with org-configurable, API-driven values.

    picklist_name examples:
        lead_status, disposition, lead_source, qualifying_factor,
        nurture_stage, pipeline_stage, referral_source, alumni_stage
    """
    __tablename__ = "crm_picklist_values"

    id = Column(String(36), primary_key=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False)
    picklist_name = Column(String(50), nullable=False)
    value = Column(String(100), nullable=False)
    label = Column(String(255), nullable=False)
    display_order = Column(Integer, default=0, nullable=False)
    color = Column(String(100), nullable=True)  # hex or tailwind class for UI
    is_default = Column(Boolean, default=False, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    is_system = Column(Boolean, default=False, nullable=False)  # org can rename but not delete
    metadata_json = Column(JSON, nullable=True)  # extensible (e.g. {"maps_to_status": "qualified", "probability": 50})
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, onupdate=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint('organization_id', 'picklist_name', 'value', name='uq_picklist_org_name_value'),
        Index('ix_picklist_org_name', 'organization_id', 'picklist_name'),
        Index('ix_picklist_org_name_active', 'organization_id', 'picklist_name', 'is_active'),
    )


class CRMEmailTemplate(Base):
    """Per-org, per-facility email templates for welcome letters, admin alerts, and referrals.

    template_type: 'welcome_letter', 'admin_alert', 'refer_out'
    facility_name: NULL = org default, otherwise facility-specific override.
    body_html: HTML with {{placeholder}} variables replaced at render time.
    """
    __tablename__ = "crm_email_templates"

    id = Column(Integer, primary_key=True, autoincrement=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, index=True)
    template_type = Column(String(50), nullable=False)
    facility_name = Column(String(255), nullable=True)
    subject = Column(String(500), nullable=False)
    body_html = Column(Text, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, onupdate=datetime.utcnow)


class CRMWorkflowRule(Base):
    """
    Org-configurable workflow automation rules.

    When a lead field changes to a specific value, execute an action:
    - create_task: auto-create a task on the lead
    - send_notification: send an in-app notification to a user/role
    - change_field: set another field to a value
    """
    __tablename__ = "crm_workflow_rules"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, index=True)
    created_by_user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)

    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)

    # Trigger: when this field changes to this value
    trigger_field = Column(String(100), nullable=False)       # e.g. "status"
    trigger_operator = Column(String(20), nullable=False, default='equals')  # equals, not_equals, changed, any_change
    trigger_value = Column(String(500), nullable=True)        # e.g. "vob_verified" (None for "any_change")

    # Action to execute
    action_type = Column(String(50), nullable=False)          # create_task, send_notification, change_field
    action_config = Column(JSONB, nullable=False, default=dict)
    # create_task: {"task_text": "...", "priority": "high", "due_days": 1, "assignee_field": "assigned_to_user_id"}
    # send_notification: {"title": "...", "message": "...", "target_role": "admin" | "target_user_field": "assigned_to_user_id"}
    # change_field: {"field": "...", "value": "..."}

    # Execution tracking
    execution_count = Column(Integer, default=0, nullable=False)
    last_executed_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, onupdate=datetime.utcnow)

    __table_args__ = (
        Index("ix_crm_workflow_rules_org_active", "organization_id", "is_active"),
    )


# =============================================================================
# CRM TEAM GROUPS — @Closers, @Clinical, @Billing, etc.
# =============================================================================

class CRMTeamGroup(Base):
    """Named team group within an org for @mention-based notification routing."""
    __tablename__ = "crm_team_groups"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    description = Column(Text, nullable=True)
    created_by_user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, onupdate=datetime.utcnow)

    creator = relationship("User", foreign_keys=[created_by_user_id])
    members = relationship("CRMTeamGroupMember", back_populates="group", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint('organization_id', 'name', name='uq_team_group_org_name'),
    )


class CRMTeamGroupMember(Base):
    """Membership in a CRM team group."""
    __tablename__ = "crm_team_group_members"

    id = Column(Integer, primary_key=True, index=True)
    group_id = Column(Integer, ForeignKey('crm_team_groups.id', ondelete='CASCADE'), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    added_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    group = relationship("CRMTeamGroup", back_populates="members")
    user = relationship("User")

    __table_args__ = (
        UniqueConstraint('group_id', 'user_id', name='uq_team_group_member'),
    )


class CRMLeadChatRoom(Base):
    """Links a ChatRoom to a CRM lead for lead-specific collaboration threads."""
    __tablename__ = "crm_lead_chat_rooms"

    id = Column(Integer, primary_key=True, index=True)
    room_id = Column(Integer, ForeignKey('chat_rooms.id', ondelete='CASCADE'), nullable=False, unique=True)
    lead_id = Column(Integer, ForeignKey('crm_enhancement.id', ondelete='CASCADE'), nullable=False, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    room = relationship("ChatRoom")
    lead = relationship("CRMEnhancement")


class CRMPreScreenRecord(Base):
    """Structured clinical pre-screen form — replaces free-text prescreen notes."""
    __tablename__ = "crm_pre_screen_records"

    id = Column(String(36), primary_key=True)  # UUID
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, index=True)
    lead_id = Column(Integer, ForeignKey('crm_enhancement.id', ondelete='CASCADE'), nullable=False, index=True)

    submitted_by_user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    assigned_clinical_user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)

    # Workflow status: draft → submitted → in_review → cleared | rejected
    status = Column(String(30), default='draft', nullable=False)

    # Structured clinical fields
    substance_history = Column(Text, nullable=True)
    mental_health_history = Column(Text, nullable=True)
    current_medications = Column(Text, nullable=True)
    medical_conditions = Column(Text, nullable=True)
    prior_treatment = Column(Text, nullable=True)
    suicide_risk_level = Column(String(30), nullable=True)  # none, low, moderate, high
    clinical_notes = Column(Text, nullable=True)

    # --- Expanded Salesforce-parity fields (migration 162) ---

    # Section 1: Identity / Header
    pre_screen_name = Column(String(255), nullable=True)
    first_name_last_initial = Column(String(100), nullable=True)
    age = Column(Integer, nullable=True)
    bmi = Column(Numeric(5, 2), nullable=True)
    ps_insurance_provider = Column(String(255), nullable=True)
    created_date_custom = Column(DateTime, nullable=True)

    # Section 2: Consequences
    consequences_contributing_factors = Column(Text, nullable=True)

    # Section 3: Alcohol
    alcohol_use = Column(Boolean, nullable=True)
    alcohol_last_use = Column(String(100), nullable=True)
    alcohol_amount = Column(String(100), nullable=True)
    alcohol_frequency = Column(String(100), nullable=True)
    alcohol_length_of_use = Column(String(100), nullable=True)

    # Section 4: Substances (3 slots)
    substance_1_name = Column(String(255), nullable=True)
    substance_1_dolu = Column(String(100), nullable=True)
    substance_1_amount = Column(String(100), nullable=True)
    substance_1_frequency = Column(String(100), nullable=True)
    substance_1_length_of_use = Column(String(100), nullable=True)
    substance_2_name = Column(String(255), nullable=True)
    substance_2_dolu = Column(String(100), nullable=True)
    substance_2_amount = Column(String(100), nullable=True)
    substance_2_frequency = Column(String(100), nullable=True)
    substance_2_length_of_use = Column(String(100), nullable=True)
    substance_3_name = Column(String(255), nullable=True)
    substance_3_dolu = Column(String(100), nullable=True)
    substance_3_amount = Column(String(100), nullable=True)
    substance_3_frequency = Column(String(100), nullable=True)
    substance_3_length_of_use = Column(String(100), nullable=True)
    other_substances = Column(Text, nullable=True)

    # Section 5: Overdose / Withdrawal
    ever_overdosed = Column(Text, nullable=True)
    seizures_blackouts_dts = Column(Text, nullable=True)
    current_past_withdrawal = Column(Text, nullable=True)
    other_addictions = Column(Text, nullable=True)
    withdrawal_symptoms_checklist = Column(JSONB, default=dict, server_default='{}')

    # Section 6: Treatment History
    been_to_treatment = Column(Text, nullable=True)
    treatment_times = Column(Integer, nullable=True)
    last_3_treatment_centers = Column(Text, nullable=True)
    loc_length_of_stay = Column(Text, nullable=True)
    twelve_step_involvement = Column(Text, nullable=True)
    longest_sobriety = Column(String(100), nullable=True)

    # Section 7: Mental Health conditions checklist
    mh_conditions_checklist = Column(JSONB, default=dict, server_default='{}')

    # Section 8: Risk Assessment
    suicide_risk_assessment = Column(Text, nullable=True)
    helplessness_hopelessness = Column(Text, nullable=True)
    abuse_history = Column(Text, nullable=True)
    paranoia_hallucinations = Column(Text, nullable=True)
    traumatic_events = Column(Text, nullable=True)
    self_harm_history = Column(Text, nullable=True)
    eating_disorder = Column(Text, nullable=True)
    sex_offender_registry = Column(Text, nullable=True)
    fire_history = Column(Text, nullable=True)

    # Section 9: ADLs / Social
    adl_impact = Column(Text, nullable=True)
    marital_problems = Column(Text, nullable=True)
    currently_employed = Column(Text, nullable=True)
    occupation_jeopardy = Column(Text, nullable=True)
    short_term_disability_fmla = Column(Text, nullable=True)
    living_situation = Column(Text, nullable=True)
    children = Column(Text, nullable=True)
    family_support = Column(Text, nullable=True)
    family_addiction_mh_history = Column(Text, nullable=True)

    # Section 10: Legal
    legal_history = Column(Text, nullable=True)
    pending_court_cases = Column(Text, nullable=True)

    # Section 11: Pregnancy / Hospitalization
    is_pregnant = Column(Text, nullable=True)
    recent_hospitalizations = Column(Text, nullable=True)
    nicotine_use = Column(Text, nullable=True)
    when_why_hospitalized = Column(Text, nullable=True)

    # Section 12: Physical
    pt_height = Column(String(20), nullable=True)
    pt_weight = Column(String(20), nullable=True)
    physical_conditions_checklist = Column(JSONB, default=dict, server_default='{}')
    physical_other_details = Column(Text, nullable=True)
    prescription_medications_detail = Column(Text, nullable=True)
    known_allergies = Column(Text, nullable=True)
    prescribed_medication_history = Column(Text, nullable=True)
    dietary_restrictions = Column(Text, nullable=True)
    willing_to_change_medications = Column(Text, nullable=True)

    # Section 13: Completion / Approval
    pre_screen_complete = Column(Boolean, nullable=True)
    ps_program = Column(String(255), nullable=True)
    ps_approval_status = Column(String(100), nullable=True)
    clinical_info_needed = Column(Text, nullable=True)
    pa_reviewed_by_name = Column(String(255), nullable=True)
    medical_info_needed = Column(Text, nullable=True)

    # Clearance tracking
    cleared_at = Column(DateTime, nullable=True)
    cleared_by_user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    submitted_by = relationship("User", foreign_keys=[submitted_by_user_id])
    assigned_clinical = relationship("User", foreign_keys=[assigned_clinical_user_id])
    cleared_by = relationship("User", foreign_keys=[cleared_by_user_id])
    lead = relationship("CRMEnhancement", backref="pre_screens")

    __table_args__ = (
        Index("ix_crm_pre_screen_org_lead", "organization_id", "lead_id"),
        Index("ix_crm_pre_screen_status", "organization_id", "status"),
    )


class CRMOpportunity(Base):
    """Native CRM Opportunity — first-class object separate from leads.

    Populated via the Import Wizard (Salesforce/HubSpot exports) or manual
    creation. Distinct from crm_enhancement (active leads in pipeline) and
    from organization_salesforce_opportunities (read-only SF sync mirror).
    """
    __tablename__ = "crm_opportunities"

    id = Column(String(36), primary_key=True)  # UUID
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, index=True)

    # Link to a real CRM lead if this opp was converted from one (optional)
    lead_id = Column(Integer, ForeignKey('crm_enhancement.id', ondelete='SET NULL'), nullable=True, index=True)
    # Link to nurture contact (optional)
    contact_id = Column(String(36), ForeignKey('crm_contacts.id', ondelete='SET NULL'), nullable=True, index=True)
    # Link to account (optional)
    account_id = Column(String(36), ForeignKey('crm_accounts.id', ondelete='SET NULL'), nullable=True, index=True)

    # Core opportunity fields
    name = Column(String(255), nullable=False)
    stage_name = Column(String(100), nullable=True)          # maps to pipeline_stage picklist
    amount = Column(Numeric(14, 2), nullable=True)
    probability = Column(Numeric(5, 2), nullable=True)       # 0–100
    expected_revenue = Column(Numeric(14, 2), nullable=True)
    close_date = Column(DateTime, nullable=True)
    is_closed = Column(Boolean, default=False, nullable=False)
    is_won = Column(Boolean, default=False, nullable=False)
    opportunity_type = Column(String(100), nullable=True)
    lead_source = Column(String(100), nullable=True)
    next_step = Column(String(255), nullable=True)
    description = Column(Text, nullable=True)

    # Contact info (denormalized for quick list display)
    contact_name = Column(String(255), nullable=True)
    contact_phone = Column(String(50), nullable=True)
    contact_email = Column(String(255), nullable=True)
    facility_name = Column(String(255), nullable=True)

    # Marketing attribution
    gclid = Column(String(255), nullable=True)
    utm_source = Column(String(255), nullable=True)
    utm_medium = Column(String(255), nullable=True)
    utm_campaign = Column(String(255), nullable=True)

    # Import / sync metadata
    salesforce_id = Column(String(18), nullable=True, index=True)   # SF Id for dedup
    source_crm = Column(String(50), nullable=True)                  # salesforce, hubspot, manual

    # Extensible custom fields
    custom_fields = Column(JSONB, default=dict, server_default='{}')

    # Ownership & audit
    owner_user_id = Column(Integer, nullable=True, index=True)
    created_by_user_id = Column(Integer, nullable=True)

    # Soft delete
    is_deleted = Column(Boolean, default=False, nullable=False, index=True)
    deleted_at = Column(DateTime, nullable=True)
    deleted_by_user_id = Column(Integer, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    lead = relationship("CRMEnhancement", foreign_keys=[lead_id])
    contact = relationship("CRMContact", foreign_keys=[contact_id])
    account = relationship("CRMAccount", foreign_keys=[account_id])

    __table_args__ = (
        UniqueConstraint('organization_id', 'salesforce_id', name='uq_crm_opp_org_sf_id'),
        Index('ix_crm_opps_org_stage', 'organization_id', 'stage_name'),
        Index('ix_crm_opps_org_won', 'organization_id', 'is_won'),
        Index('ix_crm_opps_org_closed', 'organization_id', 'is_closed'),
        Index('ix_crm_opps_org_created', 'organization_id', 'created_at'),
        Index('ix_crm_opps_org_close_date', 'organization_id', 'close_date'),
    )


class OpportunityContactRole(Base):
    """Many-to-many link between opportunities and contacts with a relationship type.

    In behavioral health the caller is often not the patient — it's their mom,
    spouse, friend, etc. This table tracks who is connected to each opportunity
    and in what capacity.
    """
    __tablename__ = "opportunity_contact_roles"

    id = Column(String(36), primary_key=True)  # UUID
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, index=True)
    opportunity_id = Column(String(36), nullable=False, index=True)
    contact_id = Column(String(36), ForeignKey('crm_contacts.id', ondelete='CASCADE'), nullable=False, index=True)
    relationship_type = Column(String(50), nullable=False)
    # relationship_type: self, mother, father, spouse, sibling, child, friend, guardian, counselor, other
    is_primary = Column(Boolean, default=False, nullable=False)
    notes = Column(Text, nullable=True)
    created_by_user_id = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    contact = relationship("CRMContact", foreign_keys=[contact_id])

    __table_args__ = (
        UniqueConstraint('opportunity_id', 'contact_id', name='uq_opp_contact_role'),
        Index('ix_opp_contact_roles_org', 'organization_id'),
        Index('ix_opp_contact_roles_opp', 'opportunity_id'),
    )


class CRMImportJob(Base):
    """Persistent import job tracking — survives Redis TTL expiry.

    Created when an import is dispatched, updated at each batch commit,
    and used as a fallback when Redis progress key has expired.
    """
    __tablename__ = "crm_import_jobs"

    id = Column(String(36), primary_key=True)  # job_id UUID
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, index=True)
    created_by_user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)

    status = Column(String(20), nullable=False, default='queued')
    # queued | running | completed | failed
    current_object = Column(String(50), nullable=True)
    rows_processed = Column(Integer, default=0)
    rows_total = Column(Integer, default=0)
    objects_completed = Column(JSON, nullable=True)
    error_message = Column(Text, nullable=True)
    results = Column(JSON, nullable=True)

    source_crm = Column(String(50), nullable=True)
    original_filename = Column(String(500), nullable=True)

    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        Index("ix_crm_import_jobs_org_created", "organization_id", "created_at"),
        Index("ix_crm_import_jobs_status", "status"),
    )


class CRMImportMappingTemplate(Base):
    """Saved field-mapping template for the Import Wizard.

    Lets users name and reuse their column → field configurations across imports
    so they don't have to reconfigure every time they import a new export.

    `mappings` is keyed by object_type (lead, contact, account, opportunity, …)
    and each value is a list of ConfirmedFieldMapping dicts:
        {source_column, action, target_field, custom_field_label, custom_field_type}
    """
    __tablename__ = "crm_import_mapping_templates"

    id = Column(String(36), primary_key=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    source_crm = Column(String(50), nullable=True)   # "salesforce", "hubspot", etc.
    mappings = Column(JSONB, nullable=False, server_default='{}')

    created_by_user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint('organization_id', 'name', name='uq_crm_import_template_org_name'),
        Index('ix_crm_import_templates_org_id', 'organization_id'),
    )


# ---------------------------------------------------------------------------
# Email delivery feedback (SES → SNS → webhook)
# ---------------------------------------------------------------------------
# email_delivery_events: forensic log of every bounce/complaint we receive.
# email_suppressions:    the gate consulted by EmailService.send_email().
# Both are global (no organization_id) — SES treats us as one sender account
# and we do not partition reputation per tenant.

class EmailDeliveryEvent(Base):
    """Audit log of SES delivery notifications received via SNS."""
    __tablename__ = "email_delivery_events"

    id = Column(String(36), primary_key=True)
    sns_message_id = Column(String(128), nullable=False, unique=True, index=True)
    event_type = Column(String(32), nullable=False)  # Bounce | Complaint | Delivery
    bounce_type = Column(String(32), nullable=True)  # Permanent | Transient | Undetermined
    bounce_subtype = Column(String(64), nullable=True)
    complaint_feedback_type = Column(String(64), nullable=True)
    recipient_email = Column(String(320), nullable=False, index=True)
    original_message_id = Column(String(128), nullable=True)
    payload = Column(JSONB, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class EmailSuppression(Base):
    """Recipients that should not be sent to.

    Populated by the SES webhook on permanent bounces and any complaint.
    Consulted by EmailService.send_email() before every send.
    """
    __tablename__ = "email_suppressions"

    id = Column(String(36), primary_key=True)
    email = Column(String(320), nullable=False, unique=True, index=True)
    reason = Column(String(32), nullable=False)  # hard_bounce | complaint | manual
    # Soft pointer to the originating event row — no FK, so we can purge old
    # events without breaking the suppression record.
    source_event_id = Column(String(36), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class OrganizationEmailSettings(Base):
    """Per-org outbound sender settings (R4 groundwork).

    When verification_status='verified', EmailService can render from this
    org's address instead of the global FROM_EMAIL/FROM_NAME. Verification
    itself is an admin-side SES identity setup (DKIM DNS records etc.);
    flipping the status to 'verified' is not done by application code.
    """
    __tablename__ = "organization_email_settings"

    organization_id = Column(String(36), primary_key=True)
    from_email = Column(String(320), nullable=False)
    from_name = Column(String(128), nullable=False)
    reply_to_email = Column(String(320), nullable=True)
    verification_status = Column(String(16), nullable=False, default="pending")  # pending | verified | failed
    ses_identity_arn = Column(String(256), nullable=True)
    verified_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class OutboundEmailLog(Base):
    """Per-attempt audit log of every EmailService.send_email() call.

    Sibling of EmailDeliveryEvent (which records what SES *told us happened*
    after the fact). This table records what *we tried to send*, so the
    question "did user X get the password-reset email at HH:MM" is answerable
    even when AWS_SES_CONFIGURATION_SET is not wired up and no SNS events
    flow back. Body content is intentionally not stored (no PII at rest beyond
    the recipient + subject).

    status:
        sent       — SMTP send_message() returned without raising
        failed     — SMTP raised after all retries; error_message has details
        suppressed — recipient was on the suppression list; never attempted
    """
    __tablename__ = "outbound_email_log"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    to_email = Column(String(320), nullable=False, index=True)
    subject = Column(String(998), nullable=False)
    # Caller-supplied name for grouping by transactional template
    # (e.g. "password_reset", "welcome_letter"). Optional — many callers
    # are still using inline f-strings.
    template_name = Column(String(64), nullable=True, index=True)
    status = Column(String(16), nullable=False, index=True)
    attempts = Column(Integer, nullable=False, default=1)
    error_message = Column(Text, nullable=True)
    has_attachment = Column(Boolean, nullable=False, default=False)
    # SHA-256(body_html) — lets audit answer "was this exact content sent
    # twice" / "what did we send" without retaining body bytes. Stored as
    # hex CHAR(64); intentionally not unique (the same template renders
    # identical bodies for many recipients).
    body_sha256 = Column(String(64), nullable=True, index=True)
    # Soft pointers — no FK. EmailSuppression / EmailDeliveryEvent use the
    # same pattern so log rows can be purged on a retention schedule without
    # cascading deletes onto org/user rows.
    organization_id = Column(String(36), nullable=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)


# ---------------------------------------------------------------------------
# CTM Webhook Integration — Per-org real-time lead capture config
# ---------------------------------------------------------------------------

class CTMWebhookConfig(Base):
    """Per-org CTM webhook configuration for real-time lead capture.

    One row per org. Stores the signing secret (encrypted) used to verify
    HMAC-SHA1 signatures on inbound CTM webhooks, plus health/status metadata.
    """
    __tablename__ = "ctm_webhook_config"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id"), nullable=False, unique=True, index=True)
    ctm_account_id = Column(String(64), nullable=False, index=True)
    signing_secret_encrypted = Column(Text, nullable=False)
    enabled = Column(Boolean, default=False, nullable=False)
    last_webhook_at = Column(DateTime, nullable=True)
    last_webhook_status = Column(String(32), nullable=True)  # ok | signature_failed | org_not_found | error
    last_error_message = Column(Text, nullable=True)
    webhooks_received_today = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class CTMTrackingNumberMapping(Base):
    """Maps CTM tracking numbers to source/campaign/facility labels.

    When a CTM webhook arrives with a tracking_number_id, we look up
    this table to enrich the lead with attribution data.
    """
    __tablename__ = "ctm_tracking_number_mapping"
    __table_args__ = (
        UniqueConstraint("organization_id", "ctm_tracking_number_id", name="uq_ctm_tracking_org_number"),
    )

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id"), nullable=False, index=True)
    ctm_tracking_number_id = Column(String(64), nullable=False)
    phone_number = Column(String(20), nullable=False)  # Normalized E.164
    source_label = Column(String(128), nullable=False)  # e.g. "Google Ads - Brand"
    campaign_label = Column(String(128), nullable=True)
    facility_id = Column(String(36), nullable=True)  # FK to crm_facilities if multi-facility
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class OrganizationCTMTrackingNumber(Base):
    """CTM tracking numbers per organization (production table).

    This is the live table written by the CTM sync (CPTS Backend) and
    read by the CTM webhook + audit script. The earlier
    `CTMTrackingNumberMapping` model targets a different table that is
    not currently in use; new code should bind to THIS model.
    """
    __tablename__ = "organization_ctm_tracking_numbers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    organization_id = Column(String(36), ForeignKey("organizations.id"), nullable=False, index=True)
    ctm_number_id = Column(String(100), nullable=False)
    ctm_account_id = Column(String(50), nullable=False)
    ctm_source_id = Column(String(100), nullable=True)
    phone_number = Column(String(20), nullable=False)
    formatted_number = Column(String(30), nullable=True)
    country_code = Column(String(5), nullable=True)
    name = Column(String(255), nullable=True)
    is_active = Column(Boolean, default=True)
    routing_type = Column(String(50), nullable=True)
    source_name = Column(String(255), nullable=True)
    total_calls = Column(Integer, default=0)
    total_minutes = Column(Integer, default=0)
    purchased_at = Column(DateTime(timezone=True), nullable=True)
    discovered_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    last_updated = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)
    # Multi-facility (Epic 12). FK ON DELETE SET NULL — facility removal
    # nulls the assignment rather than orphaning the tracking number.
    facility_id = Column(String(36), ForeignKey("facilities.id", ondelete="SET NULL"), nullable=True, index=True)

    __table_args__ = (
        UniqueConstraint("organization_id", "ctm_number_id", name="uq_user_ctm_number"),
        Index("ix_user_ctm_numbers_phone", "organization_id", "phone_number"),
        Index("ix_user_ctm_numbers_source", "organization_id", "ctm_source_id"),
        # The basic (organization_id) index is already covered by the
        # column-level index=True above — no separate declaration needed.
    )


class CTMLeadRoutingRule(Base):
    """Per-org rules for assigning CTM-sourced leads to reps/queues.

    Rules are evaluated in priority order (lower = first). The first
    matching rule determines the assignment. A default catch-all rule
    (priority 999, match_type='any') is seeded on first save.
    """
    __tablename__ = "ctm_lead_routing_rule"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(String(36), ForeignKey("organizations.id"), nullable=False, index=True)
    priority = Column(Integer, nullable=False)  # Lower = evaluated first
    name = Column(String(128), nullable=False)
    match_type = Column(String(32), nullable=False)  # tracking_number | source | facility | time_of_day | any
    match_value = Column(String(255), nullable=True)  # e.g. tracking_number_id or "Google Ads"
    assignment_type = Column(String(32), nullable=False)  # round_robin | specific_user | queue | unassigned
    assignment_target = Column(String(128), nullable=True)  # user_id or queue name
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


# =============================================================================
# RBAC — Capability catalog + role defaults + per-user-group overrides
# =============================================================================

class Capability(Base):
    """
    The capability catalog. Rows here mirror `app/core/capability_catalog.py`
    and are seeded by migration. The DB copy lets the matrix endpoint return
    metadata without coupling routes to the Python catalog at request time.

    This table is GLOBAL — same rows for every org. Per-org / per-group
    overrides live in `RoleCapability` and `UserGroupCapabilityOverride`.
    """
    __tablename__ = "capabilities"

    key = Column(String(80), primary_key=True)
    category = Column(String(40), nullable=False, index=True)
    label = Column(String(160), nullable=False)
    description = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class RoleCapability(Base):
    """
    Per-org default for `role x capability`. Editing a cell here changes
    what every member with that role can do, organization-wide.

    Only `owner` can mutate rows in this table (privilege-escalation guard
    enforced at the route layer). Rows for `owner` are not stored — owner
    is treated as "all true" implicitly.
    """
    __tablename__ = "role_capabilities"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    role = Column(String(20), nullable=False)  # admin | editor | viewer
    capability_key = Column(
        String(80), ForeignKey("capabilities.key", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    allowed = Column(Boolean, nullable=False, default=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint('organization_id', 'role', 'capability_key', name='uq_role_capability'),
    )


class BAADocument(Base):
    """
    Versioned BAA documents per organization. The is_current flag marks
    the active document; older versions are kept for the audit trail.
    PDFs live in S3 (bucket configured via env); only the key is stored.
    """
    __tablename__ = "baa_documents"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    version = Column(String(40), nullable=False)
    # Nullable: click-through acceptance has no S3 PDF. The DB row IS the
    # executed instrument (signer + timestamp + IP in baa_signatories).
    # The PDF upload path remains available as a follow-up.
    s3_key = Column(String(500), nullable=True)
    issued_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    effective_at = Column(DateTime, nullable=True)
    next_review_at = Column(DateTime, nullable=True)
    is_current = Column(Boolean, nullable=False, default=False, index=True)
    uploaded_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class BAASignatory(Base):
    """A signer entry on a BAA document. Tracks audit info for the signature."""
    __tablename__ = "baa_signatories"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    baa_document_id = Column(
        String(36), ForeignKey("baa_documents.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    signer_name = Column(String(200), nullable=False)
    signer_email = Column(String(255), nullable=False)
    signer_role = Column(String(120), nullable=True)  # e.g. "Workspace Owner" / "Clarion Counsel"
    signed_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    ip_address = Column(String(64), nullable=True)
    kind = Column(String(40), nullable=False, default='sign')  # sign | issue | addendum | review


class SubProcessor(Base):
    """
    Global sub-processor registry (same list for every org). Tracked as a
    DB table rather than a config constant so legal/compliance can update
    without a code deploy.
    """
    __tablename__ = "baa_sub_processors"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    name = Column(String(160), nullable=False, unique=True)
    purpose = Column(String(400), nullable=False)
    region = Column(String(40), nullable=True)
    baa_signed = Column(Boolean, nullable=False, default=False)
    last_reviewed_at = Column(DateTime, nullable=True)
    display_order = Column(Integer, nullable=False, default=100)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class BAAPostureItem(Base):
    """
    HIPAA posture checklist item. Promoted from a hardcoded constant in
    saas_baa_api.py so legal/compliance can update controls without a code
    deploy and changes are captured in the audit trail.
    """
    __tablename__ = "baa_posture_items"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    label = Column(String(160), nullable=False, unique=True)
    value = Column(String(400), nullable=False)
    icon = Column(String(40), nullable=False, default='shield')
    display_order = Column(Integer, nullable=False, default=100)
    version = Column(String(40), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    last_reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class UserGroupCapabilityOverride(Base):
    """
    Per-user-group override on top of the role defaults.

    When a user is in a group with an override for capability X, the
    override wins regardless of their role's default. If multiple groups
    apply and they disagree, ALLOW wins (deny-then-allow semantics) so
    adding groups never removes a capability.

    Absent row = no override (inherit from role default).
    """
    __tablename__ = "user_group_capability_overrides"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    user_group_id = Column(
        String(36), ForeignKey("organization_user_groups.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    capability_key = Column(
        String(80), ForeignKey("capabilities.key", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    allowed = Column(Boolean, nullable=False)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            'organization_id', 'user_group_id', 'capability_key',
            name='uq_user_group_capability_override',
        ),
    )


class UserCapabilityOverride(Base):
    """
    Per-individual-user override on top of role + group defaults.

    Highest-precedence layer below owner: when a user has an override for
    capability X, it wins over their group overrides, the per-org role
    override, and the in-code role default. This is the "edit this person's
    permissions directly" mechanism — e.g. grant one rep `synth_report.view`
    without touching their role or creating a one-person group.

    `allowed=True` grants, `allowed=False` explicitly denies, absent row = no
    override (resolve normally). Mirrors `UserGroupCapabilityOverride` exactly
    but scoped to a user instead of a group.
    """
    __tablename__ = "user_capability_overrides"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    capability_key = Column(
        String(80), ForeignKey("capabilities.key", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    allowed = Column(Boolean, nullable=False)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            'organization_id', 'user_id', 'capability_key',
            name='uq_user_capability_override',
        ),
    )


# =============================================================================
# Schedule module — org-scoped shifts, slots, recurring templates, audit log.
# Gated by RBAC capabilities `schedule.view` and `schedule.admin`.
# =============================================================================

class ScheduleTemplate(Base):
    """
    Recurring shift template. Admins define a pattern (RRULE string + start/end
    time + per-instance slot blueprint) and expand it into individual
    `schedule_shift` rows on a rolling horizon.

    Editing a template does NOT retroactively change already-materialized
    shifts — they keep their original values. Only unmaterialized future
    instances pick up the change on the next expansion run.
    """
    __tablename__ = "schedule_templates"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    name = Column(String(120), nullable=False)
    description = Column(Text, nullable=True)
    pick_mode = Column(String(20), nullable=False, default='open_claim')  # open_claim | assigned
    recurrence_rule = Column(Text, nullable=False)  # iCal RRULE e.g. "FREQ=WEEKLY;BYDAY=MO,WE,FR"
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=True)
    start_time = Column(Time, nullable=False)
    end_time = Column(Time, nullable=False)
    timezone = Column(String(64), nullable=False, default='America/New_York')
    status = Column(String(20), nullable=False, default='active')  # active | archived
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    slots = relationship(
        "ScheduleTemplateSlot",
        back_populates="template",
        cascade="all, delete-orphan",
    )


class ScheduleTemplateSlot(Base):
    """
    Per-template slot blueprint. Each row materializes into `count` rows
    of `schedule_slot` for every shift instance the template generates.

    When `assigned_user_id` is set, expansion creates the slots in
    status='assigned' (instead of 'open') with the rep pre-filled — useful
    for recurring shifts that always belong to the same person.
    """
    __tablename__ = "schedule_template_slots"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    template_id = Column(
        String(36), ForeignKey("schedule_templates.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    task_name = Column(String(120), nullable=False)
    count = Column(Integer, nullable=False, default=1)
    notes = Column(Text, nullable=True)
    assigned_user_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
    )

    template = relationship("ScheduleTemplate", back_populates="slots")


class ScheduleShift(Base):
    """
    A single dated shift instance. Created directly (one-off) or by expanding
    a `ScheduleTemplate`. Holds the shift's date, time window, pick mode, and
    publication status. Slots hang off this row.
    """
    __tablename__ = "schedule_shifts"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    template_id = Column(
        String(36), ForeignKey("schedule_templates.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    rotation_id = Column(
        String(36), ForeignKey("schedule_rotations.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    name = Column(String(120), nullable=False)
    description = Column(Text, nullable=True)
    shift_date = Column(Date, nullable=False, index=True)
    start_time = Column(Time, nullable=False)
    end_time = Column(Time, nullable=False)
    timezone = Column(String(64), nullable=False, default='America/New_York')
    pick_mode = Column(String(20), nullable=False, default='open_claim')  # open_claim | assigned
    status = Column(String(20), nullable=False, default='draft')  # draft | published | cancelled
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    published_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    slots = relationship(
        "ScheduleSlot",
        back_populates="shift",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index('ix_schedule_shifts_org_date', 'organization_id', 'shift_date'),
        UniqueConstraint(
            'organization_id', 'template_id', 'shift_date',
            name='uq_schedule_shift_template_instance',
        ),
    )


class ScheduleSlot(Base):
    """
    Individual claimable/assigned position within a shift. A shift has one
    or more slots; each slot is either open (claimable), claimed (rep took
    an open slot), assigned (admin placed a rep), released, or cancelled.

    Claiming is serialized via `SELECT ... FOR UPDATE` on this row in the
    service layer to prevent two reps double-claiming the same slot.
    """
    __tablename__ = "schedule_slots"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    shift_id = Column(
        String(36), ForeignKey("schedule_shifts.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    task_name = Column(String(120), nullable=False)
    assigned_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    status = Column(String(20), nullable=False, default='open')  # open | claimed | assigned | released | cancelled
    claimed_at = Column(DateTime, nullable=True)
    assigned_at = Column(DateTime, nullable=True)
    assigned_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    notes = Column(Text, nullable=True)
    # Clock-in / clock-out timestamps for time tracking. Non-null
    # clocked_in_at + null clocked_out_at = currently on the clock.
    clocked_in_at = Column(DateTime, nullable=True)
    clocked_out_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    shift = relationship("ScheduleShift", back_populates="slots")

    __table_args__ = (
        Index('ix_schedule_slots_assignee_status', 'assigned_user_id', 'status'),
    )


class ScheduleDropRequest(Base):
    """
    Rep-initiated, admin-resolved request to release a claimed slot.

    Reps can't self-release once they've claimed a slot — they submit a
    drop request which an org admin reviews. Approval calls the standard
    unassign path; denial leaves the slot owned by the rep.

    One active (`status='pending'`) row per (slot, rep). Resolved rows
    are kept for the audit trail.
    """
    __tablename__ = "schedule_drop_requests"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    slot_id = Column(
        String(36), ForeignKey("schedule_slots.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    shift_id = Column(
        String(36), ForeignKey("schedule_shifts.id", ondelete="CASCADE"),
        nullable=False,
    )
    rep_user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    reason = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default='pending')  # pending | approved | denied | cancelled
    resolved_by_user_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
    )
    resolved_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class ScheduleEventLog(Base):
    """
    Audit trail of every schedule state transition: template create/archive,
    shift publish/cancel, slot claim/release/assign/reassign. Written in the
    same transaction as the state change.
    """
    __tablename__ = "schedule_event_logs"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    template_id = Column(String(36), ForeignKey("schedule_templates.id", ondelete="SET NULL"), nullable=True)
    shift_id = Column(String(36), ForeignKey("schedule_shifts.id", ondelete="SET NULL"), nullable=True)
    slot_id = Column(String(36), ForeignKey("schedule_slots.id", ondelete="SET NULL"), nullable=True)
    actor_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    action = Column(String(40), nullable=False)
    payload = Column(JSONB, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    __table_args__ = (
        Index('ix_schedule_event_logs_org_created', 'organization_id', 'created_at'),
    )


# ----------------------------------------------------------------------------
# Schedule Rotation Engine (migration 215)
#
# Layered on top of the template/shift/slot system above. A Rotation is a
# named N-week pattern of (rep, weekday, shift_type) assignments. When
# activated, it materializes into the existing schedule_shifts +
# schedule_slots tables — so all downstream flows (claim, drop, clock-in/out,
# notifications) work without change. The constraint profile + rep
# attributes feed the validator and auto-fill algorithm.
# ----------------------------------------------------------------------------


class ScheduleConstraintProfile(Base):
    """
    Per-org defaults for scheduling rules. Captures target headcount per
    (weekday, shift), priority-day tiers, hard rules (40-hr/wk, 2-day-off,
    director coverage), and soft rules (tier-1 anchoring, new-hire pairing).

    A single `is_default=True` profile per org is enforced by partial unique
    index. Rotations can either point at a profile (full reuse) or
    override individual fields via `constraint_overrides` JSONB.
    """
    __tablename__ = "schedule_constraint_profiles"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    name = Column(String(120), nullable=False)
    is_default = Column(Boolean, nullable=False, default=False)
    # {"mon": {"M": 6, "E": 6}, "tue": {"M": 4, "E": 5}, ...}
    target_headcount = Column(JSONB, nullable=False, default=dict)
    # {"highest": ["mon","fri"], "secondary": ["sat","sun"], "third": ["tue","wed","thu"]}
    priority_tiers = Column(JSONB, nullable=False, default=dict)
    require_2_consecutive_off = Column(Boolean, nullable=False, default=True)
    forbid_e_to_m_turnaround = Column(Boolean, nullable=False, default=True)
    require_director_daily = Column(Boolean, nullable=False, default=True)
    forbid_directors_off_same_day = Column(Boolean, nullable=False, default=True)
    max_shifts_per_week = Column(Integer, nullable=False, default=5)
    shift_hours = Column(Integer, nullable=False, default=8)
    # ["mon","fri"]
    tier1_anchor_days = Column(JSONB, nullable=False, default=list)
    pair_new_hires_with_tier1 = Column(Boolean, nullable=False, default=True)
    # ["mon-tue","tue-wed","wed-thu","thu-fri","sat-sun"]
    allowed_off_patterns = Column(JSONB, nullable=False, default=list)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class ScheduleRepAttribute(Base):
    """
    Per-org, per-user scheduling attributes consumed by the validator and
    auto-fill. A user can have different attributes in different orgs
    (multi-tenant) — e.g. Tier-1 in their primary org, regular in another.

    Tiers: anchor (top closer) | closer | regular | trainee.
    Preferred shift: M | E | either.
    Rotation group: A | B | auto (auto = let the generator decide).
    """
    __tablename__ = "schedule_rep_attributes"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    tier = Column(String(20), nullable=False, default="regular")
    is_director = Column(Boolean, nullable=False, default=False)
    preferred_shift = Column(String(10), nullable=False, default="either")
    eligible_shifts = Column(JSONB, nullable=False, default=lambda: ["M", "E"])
    rotation_group = Column(String(10), nullable=False, default="auto")
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("organization_id", "user_id", name="uq_rep_attr_org_user"),
    )


class ScheduleRotation(Base):
    """
    Named N-week shift pattern. The 2-week admissions rotation from the
    Clear Path workbook is the canonical example: 12 reps, 5x8h/week,
    alternating weekend groups. Status flow: draft -> active -> archived.

    Activation materializes the pattern into schedule_shifts + schedule_slots
    on a rolling horizon (controlled by the nightly expand_active_rotations
    beat task). Editing a rotation only affects future materializations;
    already-materialized shifts keep their original state.
    """
    __tablename__ = "schedule_rotations"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    organization_id = Column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    name = Column(String(120), nullable=False)
    description = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default="draft")  # draft|active|archived
    period_weeks = Column(Integer, nullable=False, default=2)
    effective_start = Column(Date, nullable=False)
    end_date = Column(Date, nullable=True)
    constraint_profile_id = Column(
        String(36), ForeignKey("schedule_constraint_profiles.id", ondelete="SET NULL"),
        nullable=True,
    )
    constraint_overrides = Column(JSONB, nullable=False, default=dict)
    morning_start = Column(Time, nullable=False)
    morning_end = Column(Time, nullable=False)
    evening_start = Column(Time, nullable=False)
    evening_end = Column(Time, nullable=False)
    timezone = Column(String(64), nullable=False, default="America/New_York")
    pick_mode = Column(String(20), nullable=False, default="assigned")
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    activated_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    slots = relationship(
        "ScheduleRotationSlot",
        back_populates="rotation",
        cascade="all, delete-orphan",
    )


class ScheduleRotationSlot(Base):
    """
    Single (rotation, week_index, weekday, user) entry in the rotation
    pattern. shift_type ∈ {M, E, OFF}. OFF rows are kept explicitly so the
    validator can detect "2 consecutive days off" without inferring from
    missing rows.

    weekday: 0=Mon ... 6=Sun. week_index: 0..(period_weeks - 1).
    """
    __tablename__ = "schedule_rotation_slots"

    id = Column(String(36), primary_key=True, default=_generate_uuid)
    rotation_id = Column(
        String(36), ForeignKey("schedule_rotations.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    week_index = Column(Integer, nullable=False)
    weekday = Column(Integer, nullable=False)
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True, index=True,
    )
    shift_type = Column(String(10), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    rotation = relationship("ScheduleRotation", back_populates="slots")


# =============================================================================
# Salesforce ↔ Clarion bidirectional sync (migration 226)
# =============================================================================


class SalesforceStageMapping(Base):
    """Per-org mapping from Salesforce stage_name → canonical CRM status.

    Seeded for Flagler in migration 226 from the live SF stage distribution
    (Pending VOB, Approved for Admission, Long Term Follow Up, etc.).
    Editable via admin UI in a follow-up PR.

    The sync layer ([salesforce_stage_mapper.py](app/services/salesforce_stage_mapper.py))
    reads from this table with per-org TTL caching. If a SF stage has no
    mapping, the sync logs a warning and leaves the CRM status untouched
    (rather than crashing).
    """
    __tablename__ = "salesforce_stage_mappings"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        String(36), ForeignKey('organizations.id', ondelete='CASCADE'),
        nullable=False, index=True,
    )
    sf_object_type = Column(String(20), nullable=False)  # 'Lead' or 'Opportunity'
    sf_stage_name = Column(String(128), nullable=False)
    crm_status = Column(String(64), nullable=False)
    is_default = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            'organization_id', 'sf_object_type', 'sf_stage_name',
            name='uq_sf_stage_mapping',
        ),
        Index('ix_sf_stage_mappings_org', 'organization_id', 'sf_object_type'),
    )


class SalesforceSyncState(Base):
    """Per-org cursor for incremental SF→CRM sync.

    The sync task uses last_*_modified_seen as the high-water mark for the
    next SF query (`WHERE last_modified_date > last_*_modified_seen`).
    full_resync_at is set by the daily reconciliation job that ignores
    cursors and walks the whole mirror table.
    """
    __tablename__ = "salesforce_sync_state"

    organization_id = Column(
        String(36), ForeignKey('organizations.id', ondelete='CASCADE'),
        primary_key=True,
    )

    last_opp_sync_at = Column(DateTime(timezone=True), nullable=True)
    last_opp_modified_seen = Column(DateTime(timezone=True), nullable=True)
    last_lead_sync_at = Column(DateTime(timezone=True), nullable=True)
    last_lead_modified_seen = Column(DateTime(timezone=True), nullable=True)
    last_contact_sync_at = Column(DateTime(timezone=True), nullable=True)
    last_contact_modified_seen = Column(DateTime(timezone=True), nullable=True)
    full_resync_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
