"""
Migrate CRM data from clarion_postgres → clarion_crm (standalone CRM DB).

Decomposes the 160-column crm_enhancement mega-table into normalized tables:
  - crm_leads (core ~60 cols)
  - crm_lead_demographics (1:1)
  - crm_lead_insurance (1:N — primary rank=1, secondary rank=2)
  - crm_lead_emergency_contacts (1:N — ec1 → order=1, ec2 → order=2)
  - crm_lead_travel (1:1)
  - crm_lead_clinical (1:1)
  - crm_lead_admit_alert (1:1)
  - crm_lead_marketing (1:1)
  - crm_lead_ben (1:1)
  - crm_lead_facility_flags (1:N — converts 32 boolean columns)

Also copies supporting tables: notes, VOB records, contacts, accounts, tasks,
picklists, custom fields, list views, notification prefs, stage transitions, audit log.

Usage:
    python scripts/migrate_crm_to_standalone.py [--batch-size 500] [--dry-run]
"""
import argparse
import sys
import os
from uuid import uuid4
from datetime import datetime, timezone

# Add project root to path
sys.path.insert(0, os.path.realpath(os.path.join(os.path.dirname(__file__), '..')))

from loguru import logger
from sqlalchemy import text
from app.db.session import SessionLocal
from app.db.crm_session import CRMSessionLocal

# Legacy facility boolean column → slug mapping
FACILITY_VOB_COLUMNS = {
    "live_vob_maple_moon": "maple_moon",
    "live_vob_momentous": "momentous",
    "live_vob_quest2recovery": "quest2recovery",
    "live_vob_spark_to_recovery": "spark_to_recovery",
    "live_vob_simonds": "simonds",
    "live_vob_quest_bh": "quest_bh",
    "live_vob_forward_recovery": "forward_recovery",
    "live_vob_new_beginnings": "new_beginnings",
    "live_vob_bright_mission": "bright_mission",
    "live_vob_golden_road": "golden_road",
    "live_vob_nectar": "nectar",
    "live_vob_pathways": "pathways",
    "live_vob_wellness_haven": "wellness_haven",
    "live_vob_flagler": "flagler",
    "live_vob_prism": "prism",
}

FACILITY_ADMIT_COLUMNS = {
    "admit_alert_maple_moon": "maple_moon",
    "admit_alert_momentous": "momentous",
    "admit_alert_quest2recovery": "quest2recovery",
    "admit_alert_spark_to_recovery": "spark_to_recovery",
    "admit_alert_simonds": "simonds",
    "admit_alert_quest_bh": "quest_bh",
    "admit_alert_forward_recovery": "forward_recovery",
    "admit_alert_new_beginnings": "new_beginnings",
    "admit_alert_nectar": "nectar",
    "admit_alert_pathways": "pathways",
    "admit_alert_wellness_haven": "wellness_haven",
    "admit_alert_flagler": "flagler",
    "admit_alert_prism": "prism",
    "admit_alert_golden_road": "golden_road",
    "admit_alert_west_hollywood": "west_hollywood",
    "admit_alert_mindfree": "mindfree",
    "admit_alert_bright_mission": "bright_mission",
}


def _uuid():
    return str(uuid4())


def _now():
    return datetime.now(timezone.utc)


def migrate_leads(src, dst, batch_size: int, dry_run: bool):
    """Migrate crm_enhancement → crm_leads + extension tables."""
    logger.info("Migrating leads...")

    # Count total
    total = src.execute(text("SELECT COUNT(*) FROM crm_enhancement")).scalar()
    logger.info(f"Total crm_enhancement rows: {total}")

    offset = 0
    migrated = 0

    while offset < total:
        rows = src.execute(
            text("SELECT * FROM crm_enhancement ORDER BY id LIMIT :limit OFFSET :offset"),
            {"limit": batch_size, "offset": offset}
        ).mappings().all()

        if not rows:
            break

        for row in rows:
            lead_id = row["id"]

            # Check if already migrated (idempotent)
            existing = dst.execute(
                text("SELECT id FROM crm_leads WHERE id = :id"),
                {"id": lead_id}
            ).scalar()
            if existing:
                continue

            # 1. Insert core lead
            dst.execute(text("""
                INSERT INTO crm_leads (
                    id, organization_id, lead_id, gclid,
                    campaign_id, campaign_name, ad_group_id, ad_group_name,
                    status, lead_status_flag, disposition,
                    lead_source, match_method, attribution_channel,
                    referral_source, referred_by,
                    contact_name, contact_phone, contact_email,
                    contact_address, contact_city, contact_state, contact_zip,
                    contact_phone_hash, contact_email_hash, contact_name_hash,
                    assigned_to_user_id, closer_user_id, lead_owner_user_id,
                    next_follow_up_at, follow_up_notes,
                    last_activity_at, lead_created_at,
                    lead_score, score_breakdown,
                    vob_verified, admitted, vob_status,
                    is_hotlist, is_form, is_manual_entry, email_opt_in,
                    facility_id, facility_name,
                    rate, notes, call_note, chat_id,
                    hotlist_note, alumni_followup_stage, form_name,
                    how_did_you_hear, company, lead_record_type, assessment_status,
                    custom_fields, qualifying_factors, labels,
                    is_deleted, deleted_at, deleted_by_user_id,
                    created_by_user_id, last_modified_by_user_id, last_modified_at,
                    created_at, updated_at
                ) VALUES (
                    :id, :organization_id, :lead_id, :gclid,
                    :campaign_id, :campaign_name, :ad_group_id, :ad_group_name,
                    :status, :lead_status_flag, :disposition,
                    :lead_source, :match_method, :attribution_channel,
                    :referral_source, :referred_by,
                    :contact_name, :contact_phone, :contact_email,
                    :contact_address, :contact_city, :contact_state, :contact_zip,
                    :contact_phone_hash, :contact_email_hash, :contact_name_hash,
                    :assigned_to_user_id, :closer_user_id, :lead_owner_user_id,
                    :next_follow_up_at, :follow_up_notes,
                    :last_activity_at, :lead_created_at,
                    :lead_score, :score_breakdown,
                    :vob_verified, :admitted, :vob_status,
                    :is_hotlist, :is_form, :is_manual_entry, :email_opt_in,
                    :facility_id, :facility_name,
                    :rate, :notes, :call_note, :chat_id,
                    :hotlist_note, :alumni_followup_stage, :form_name,
                    :how_did_you_hear, :company, :lead_record_type, :assessment_status,
                    :custom_fields, :qualifying_factors, :labels,
                    :is_deleted, :deleted_at, :deleted_by_user_id,
                    :created_by_user_id, :last_modified_by_user_id, :last_modified_at,
                    :created_at, :updated_at
                )
            """), {
                "id": lead_id,
                "organization_id": row["organization_id"],
                "lead_id": row.get("lead_id"),
                "gclid": row.get("gclid"),
                "campaign_id": row.get("campaign_id"),
                "campaign_name": row.get("campaign_name"),
                "ad_group_id": row.get("ad_group_id"),
                "ad_group_name": row.get("ad_group_name"),
                "status": row.get("status"),
                "lead_status_flag": row.get("lead_status_flag", "none"),
                "disposition": row.get("disposition"),
                "lead_source": row.get("lead_source"),
                "match_method": row.get("match_method"),
                "attribution_channel": row.get("attribution_channel"),
                "referral_source": row.get("referral_source"),
                "referred_by": row.get("referred_by"),
                "contact_name": row.get("contact_name"),
                "contact_phone": row.get("contact_phone"),
                "contact_email": row.get("contact_email"),
                "contact_address": row.get("contact_address"),
                "contact_city": row.get("contact_city"),
                "contact_state": row.get("contact_state"),
                "contact_zip": row.get("contact_zip"),
                "contact_phone_hash": row.get("contact_phone_hash"),
                "contact_email_hash": row.get("contact_email_hash"),
                "contact_name_hash": row.get("contact_name_hash"),
                "assigned_to_user_id": row.get("assigned_to_user_id"),
                "closer_user_id": row.get("closer_user_id"),
                "lead_owner_user_id": row.get("lead_owner_user_id"),
                "next_follow_up_at": row.get("next_follow_up_at"),
                "follow_up_notes": row.get("follow_up_notes"),
                "last_activity_at": row.get("last_activity_at"),
                "lead_created_at": row.get("lead_created_at"),
                "lead_score": row.get("lead_score", 0),
                "score_breakdown": row.get("score_breakdown") or "{}",
                "vob_verified": row.get("vob_verified"),
                "admitted": row.get("admitted"),
                "vob_status": row.get("vob_status"),
                "is_hotlist": row.get("is_hotlist", False),
                "is_form": row.get("is_form", False),
                "is_manual_entry": row.get("is_manual_entry", False),
                "email_opt_in": row.get("email_opt_in", False),
                "facility_id": row.get("facility_id"),
                "facility_name": row.get("facility_name"),
                "rate": row.get("rate"),
                "notes": row.get("notes"),
                "call_note": row.get("call_note"),
                "chat_id": row.get("chat_id"),
                "hotlist_note": row.get("hotlist_note"),
                "alumni_followup_stage": row.get("alumni_followup_stage"),
                "form_name": row.get("form_name"),
                "how_did_you_hear": row.get("how_did_you_hear"),
                "company": row.get("company"),
                "lead_record_type": row.get("lead_record_type"),
                "assessment_status": row.get("assessment_status"),
                "custom_fields": row.get("custom_fields") or "{}",
                "qualifying_factors": row.get("qualifying_factors") or "[]",
                "labels": row.get("labels") or "[]",
                "is_deleted": row.get("is_deleted", False),
                "deleted_at": row.get("deleted_at"),
                "deleted_by_user_id": row.get("deleted_by_user_id"),
                "created_by_user_id": row.get("created_by_user_id"),
                "last_modified_by_user_id": row.get("last_modified_by_user_id"),
                "last_modified_at": row.get("last_modified_at"),
                "created_at": row.get("created_at") or _now(),
                "updated_at": row.get("updated_at") or _now(),
            })

            org_id = row["organization_id"]
            now = _now()

            # 2. Demographics
            if any(row.get(k) for k in ["caller_is_patient", "patient_name", "patient_gender", "patient_dob", "patient_age"]):
                dst.execute(text("""
                    INSERT INTO crm_lead_demographics (id, organization_id, lead_id, caller_is_patient,
                        patient_name, patient_gender, patient_dob, patient_age, patient_email_opt_in,
                        created_at, updated_at)
                    VALUES (:id, :org, :lid, :cip, :pn, :pg, :pdob, :pa, :peo, :now, :now)
                """), {
                    "id": _uuid(), "org": org_id, "lid": lead_id,
                    "cip": row.get("caller_is_patient", False),
                    "pn": row.get("patient_name"), "pg": row.get("patient_gender"),
                    "pdob": row.get("patient_dob"), "pa": row.get("patient_age"),
                    "peo": row.get("patient_email_opt_in", False), "now": now,
                })

            # 3. Primary Insurance (rank=1)
            if any(row.get(k) for k in ["insurance_name", "policy_number", "group_id", "primary_subscriber"]):
                dst.execute(text("""
                    INSERT INTO crm_lead_insurance (id, organization_id, lead_id, rank,
                        insurance_provider, insurance_picklist, policy_number, group_number,
                        subscriber_name, subscriber_dob, subscriber_employer, subscriber_ssn_encrypted,
                        deductible, deductible_met, deductible_remaining, coinsurance_percent,
                        copay, out_of_pocket_max, oop_met, oop_remaining,
                        verify_tx_link, funds_collected, financial_notes,
                        created_at, updated_at)
                    VALUES (:id, :org, :lid, 1,
                        :ip, :ipl, :pn, :gn, :sn, :sd, :se, :ss,
                        :ded, :dm, :dr, :cp_pct, :copay, :oop_max, :oop_m, :oop_r,
                        :vtl, :fc, :fn, :now, :now)
                """), {
                    "id": _uuid(), "org": org_id, "lid": lead_id,
                    "ip": row.get("insurance_name"), "ipl": row.get("insurance_picklist"),
                    "pn": row.get("policy_number"), "gn": row.get("group_id"),
                    "sn": row.get("primary_subscriber"), "sd": row.get("subscriber_dob"),
                    "se": row.get("subscriber_employer"), "ss": row.get("subscriber_ssn_encrypted"),
                    "ded": row.get("deductible"), "dm": row.get("deductible_met"),
                    "dr": row.get("deductible_remaining"), "cp_pct": row.get("coinsurance_percent"),
                    "copay": row.get("copay"), "oop_max": row.get("out_of_pocket_max"),
                    "oop_m": row.get("oop_met"), "oop_r": row.get("oop_remaining"),
                    "vtl": row.get("verify_tx_link"), "fc": row.get("funds_collected"),
                    "fn": row.get("financial_notes"), "now": now,
                })

            # 4. Secondary Insurance (rank=2)
            if any(row.get(k) for k in ["sec_insurance_provider", "sec_member_id", "sec_group_number"]):
                dst.execute(text("""
                    INSERT INTO crm_lead_insurance (id, organization_id, lead_id, rank,
                        insurance_provider, member_id, group_number,
                        subscriber_name, subscriber_dob, subscriber_employer,
                        plan_type, provider_phone,
                        created_at, updated_at)
                    VALUES (:id, :org, :lid, 2,
                        :ip, :mid, :gn, :sn, :sd, :se, :pt, :pp, :now, :now)
                """), {
                    "id": _uuid(), "org": org_id, "lid": lead_id,
                    "ip": row.get("sec_insurance_provider"), "mid": row.get("sec_member_id"),
                    "gn": row.get("sec_group_number"), "sn": row.get("sec_subscriber_name"),
                    "sd": row.get("sec_subscriber_dob"), "se": row.get("sec_subscriber_employer"),
                    "pt": row.get("sec_plan_type"), "pp": row.get("sec_provider_phone"),
                    "now": now,
                })

            # 5. Emergency Contacts
            if any(row.get(k) for k in ["ec1_name", "ec1_phone"]):
                dst.execute(text("""
                    INSERT INTO crm_lead_emergency_contacts (id, organization_id, lead_id,
                        display_order, name, phone, email, relationship_type, created_at, updated_at)
                    VALUES (:id, :org, :lid, 1, :n, :p, :e, :r, :now, :now)
                """), {
                    "id": _uuid(), "org": org_id, "lid": lead_id,
                    "n": row.get("ec1_name"), "p": row.get("ec1_phone"),
                    "e": row.get("ec1_email"), "r": row.get("ec1_relationship"), "now": now,
                })
            if any(row.get(k) for k in ["ec2_name", "ec2_phone"]):
                dst.execute(text("""
                    INSERT INTO crm_lead_emergency_contacts (id, organization_id, lead_id,
                        display_order, name, phone, email, relationship_type, created_at, updated_at)
                    VALUES (:id, :org, :lid, 2, :n, :p, :e, :r, :now, :now)
                """), {
                    "id": _uuid(), "org": org_id, "lid": lead_id,
                    "n": row.get("ec2_name"), "p": row.get("ec2_phone"),
                    "e": row.get("ec2_email"), "r": row.get("ec2_relationship"), "now": now,
                })

            # 6. Travel
            if any(row.get(k) for k in ["travel_type", "airport_location", "airline_name", "flight_number"]):
                dst.execute(text("""
                    INSERT INTO crm_lead_travel (id, organization_id, lead_id,
                        travel_type, airport_location, departure_datetime, arrival_datetime,
                        airline_name, airline_flight, flight_number, flight_route,
                        flight_confirmation, flight_cost, arrival_city_state, departure_city_state,
                        appearance_description, travel_notes, created_at, updated_at)
                    VALUES (:id, :org, :lid,
                        :tt, :al, :dd, :ad, :an, :af, :fn, :fr, :fc, :fco, :acs, :dcs,
                        :apd, :tn, :now, :now)
                """), {
                    "id": _uuid(), "org": org_id, "lid": lead_id,
                    "tt": row.get("travel_type"), "al": row.get("airport_location"),
                    "dd": row.get("departure_datetime"), "ad": row.get("arrival_datetime"),
                    "an": row.get("airline_name"), "af": row.get("airline_flight"),
                    "fn": row.get("flight_number"), "fr": row.get("flight_route"),
                    "fc": row.get("flight_confirmation"), "fco": row.get("flight_cost"),
                    "acs": row.get("arrival_city_state"), "dcs": row.get("departure_city_state"),
                    "apd": row.get("appearance_description"), "tn": row.get("travel_notes"),
                    "now": now,
                })

            # 7. Clinical
            if any(row.get(k) for k in ["substance_usage", "prior_treatment", "medical_issues", "psych_issues"]):
                dst.execute(text("""
                    INSERT INTO crm_lead_clinical (id, organization_id, lead_id,
                        substance_usage, prior_treatment, medical_issues, psych_issues,
                        current_medications, current_legal_issues, created_at, updated_at)
                    VALUES (:id, :org, :lid, :su, :pt, :mi, :pi, :cm, :cli, :now, :now)
                """), {
                    "id": _uuid(), "org": org_id, "lid": lead_id,
                    "su": row.get("substance_usage"), "pt": row.get("prior_treatment"),
                    "mi": row.get("medical_issues"), "pi": row.get("psych_issues"),
                    "cm": row.get("current_medications"), "cli": row.get("current_legal_issues"),
                    "now": now,
                })

            # 8. Admit Alert
            if any(row.get(k) for k in ["projected_admit_datetime", "discussed_treatment_plan", "special_notes"]):
                dst.execute(text("""
                    INSERT INTO crm_lead_admit_alert (id, organization_id, lead_id,
                        first_name_last_initial, projected_admit_datetime, projected_discharge_plan,
                        discussed_treatment_plan, how_pt_remaining_insured, needs_fmla_cobra,
                        special_notes, did_pt_admit, reason_for_refer_out, referred_to,
                        facility_buckets, created_at, updated_at)
                    VALUES (:id, :org, :lid, :fnli, :pad, :pdp, :dtp, :hpri, :nfc,
                        :sn, :dpa, :rfro, :rt, :fb, :now, :now)
                """), {
                    "id": _uuid(), "org": org_id, "lid": lead_id,
                    "fnli": row.get("first_name_last_initial"),
                    "pad": row.get("projected_admit_datetime"),
                    "pdp": row.get("projected_discharge_plan"),
                    "dtp": row.get("discussed_treatment_plan"),
                    "hpri": row.get("how_pt_remaining_insured"),
                    "nfc": row.get("needs_fmla_cobra"),
                    "sn": row.get("special_notes"),
                    "dpa": row.get("did_pt_admit"),
                    "rfro": row.get("reason_for_refer_out"),
                    "rt": row.get("referred_to"),
                    "fb": row.get("facility_buckets"), "now": now,
                })

            # 9. Marketing
            if any(row.get(k) for k in ["utm_source", "utm_medium", "utm_campaign", "facebook_lead_id", "ctm_call_id"]):
                dst.execute(text("""
                    INSERT INTO crm_lead_marketing (id, organization_id, lead_id,
                        utm_source, utm_medium, utm_campaign, utm_term, utm_content,
                        campid, adgid, gbraid, wbraid, facebook_lead_id, facebook_click_id,
                        marketing_phone, conversion_time, missed_call, last_missed_call_datetime,
                        landing_url_ctm, meta_chat_url, ctm_call_id, search_term,
                        ad_campaign_name, ad_group_assignment, created_at, updated_at)
                    VALUES (:id, :org, :lid,
                        :us, :um, :uc, :ut, :ucont, :cid, :agid, :gb, :wb, :fli, :fci,
                        :mp, :ct, :mc, :lmcd, :luc, :mcu, :cci, :st,
                        :acn, :aga, :now, :now)
                """), {
                    "id": _uuid(), "org": org_id, "lid": lead_id,
                    "us": row.get("utm_source"), "um": row.get("utm_medium"),
                    "uc": row.get("utm_campaign"), "ut": row.get("utm_term"),
                    "ucont": row.get("utm_content"), "cid": row.get("campid"),
                    "agid": row.get("adgid"), "gb": row.get("gbraid"),
                    "wb": row.get("wbraid"), "fli": row.get("facebook_lead_id"),
                    "fci": row.get("facebook_click_id"), "mp": row.get("marketing_phone"),
                    "ct": row.get("conversion_time"), "mc": row.get("missed_call", False),
                    "lmcd": row.get("last_missed_call_datetime"),
                    "luc": row.get("landing_url_ctm"), "mcu": row.get("meta_chat_url"),
                    "cci": row.get("ctm_call_id"), "st": row.get("search_term"),
                    "acn": row.get("ad_campaign_name"), "aga": row.get("ad_group_assignment"),
                    "now": now,
                })

            # 10. B.E.N. Integration
            if any(row.get(k) for k in ["ben_patient_id", "ben_payer_name", "ben_coverage_status"]):
                dst.execute(text("""
                    INSERT INTO crm_lead_ben (id, organization_id, lead_id,
                        ben_patient_id, ben_eligibility_check_id, ben_payer_name, ben_plan_name,
                        ben_coverage_status, ben_is_active, ben_deductible_remaining, ben_oop_remaining,
                        ben_copay_amount, ben_coinsurance_percent, ben_prior_auth_required,
                        vob_checked_at, ben_last_sync_at, created_at, updated_at)
                    VALUES (:id, :org, :lid,
                        :bpi, :beci, :bpn, :bpln, :bcs, :bia, :bdr, :bor,
                        :bca, :bcp, :bpar, :vca, :blsa, :now, :now)
                """), {
                    "id": _uuid(), "org": org_id, "lid": lead_id,
                    "bpi": row.get("ben_patient_id"), "beci": row.get("ben_eligibility_check_id"),
                    "bpn": row.get("ben_payer_name"), "bpln": row.get("ben_plan_name"),
                    "bcs": row.get("ben_coverage_status"), "bia": row.get("ben_is_active"),
                    "bdr": row.get("ben_deductible_remaining"), "bor": row.get("ben_oop_remaining"),
                    "bca": row.get("ben_copay_amount"), "bcp": row.get("ben_coinsurance_percent"),
                    "bpar": row.get("ben_prior_auth_required"),
                    "vca": row.get("vob_checked_at"), "blsa": row.get("ben_last_sync_at"),
                    "now": now,
                })

            # 11. Facility Flags (convert 32 booleans → rows)
            for col, slug in FACILITY_VOB_COLUMNS.items():
                if row.get(col):
                    dst.execute(text("""
                        INSERT INTO crm_lead_facility_flags (id, organization_id, lead_id,
                            facility_slug, flag_type, is_active, created_at, updated_at)
                        VALUES (:id, :org, :lid, :slug, 'vob', true, :now, :now)
                        ON CONFLICT (organization_id, lead_id, facility_slug, flag_type) DO NOTHING
                    """), {"id": _uuid(), "org": org_id, "lid": lead_id, "slug": slug, "now": now})

            for col, slug in FACILITY_ADMIT_COLUMNS.items():
                if row.get(col):
                    dst.execute(text("""
                        INSERT INTO crm_lead_facility_flags (id, organization_id, lead_id,
                            facility_slug, flag_type, is_active, created_at, updated_at)
                        VALUES (:id, :org, :lid, :slug, 'admit_alert', true, :now, :now)
                        ON CONFLICT (organization_id, lead_id, facility_slug, flag_type) DO NOTHING
                    """), {"id": _uuid(), "org": org_id, "lid": lead_id, "slug": slug, "now": now})

            # Also migrate JSONB facility flags
            for flag_field, flag_type in [("facility_vob_flags", "vob"), ("facility_admit_alerts", "admit_alert")]:
                flags_json = row.get(flag_field)
                if flags_json and isinstance(flags_json, dict):
                    for slug, val in flags_json.items():
                        if val:
                            dst.execute(text("""
                                INSERT INTO crm_lead_facility_flags (id, organization_id, lead_id,
                                    facility_slug, flag_type, is_active, created_at, updated_at)
                                VALUES (:id, :org, :lid, :slug, :ft, true, :now, :now)
                                ON CONFLICT (organization_id, lead_id, facility_slug, flag_type) DO NOTHING
                            """), {"id": _uuid(), "org": org_id, "lid": lead_id, "slug": slug, "ft": flag_type, "now": now})

            migrated += 1

        if not dry_run:
            dst.commit()
        offset += batch_size
        logger.info(f"  Progress: {min(offset, total)}/{total} rows processed, {migrated} migrated")

    # Reset sequence
    if not dry_run and migrated > 0:
        dst.execute(text("SELECT setval('crm_leads_id_seq', (SELECT COALESCE(MAX(id), 1) FROM crm_leads))"))
        dst.commit()

    logger.info(f"Leads migration complete: {migrated} rows migrated")


def migrate_table_direct(src, dst, src_table: str, dst_table: str, dry_run: bool, batch_size: int = 500):
    """Copy a table directly (same schema) from src → dst."""
    total = src.execute(text(f"SELECT COUNT(*) FROM {src_table}")).scalar()
    logger.info(f"Migrating {src_table} → {dst_table} ({total} rows)...")

    if total == 0:
        return

    # Get column names from source
    cols_result = src.execute(text(f"""
        SELECT column_name FROM information_schema.columns
        WHERE table_name = :table ORDER BY ordinal_position
    """), {"table": src_table}).fetchall()
    col_names = [r[0] for r in cols_result]

    # Check which columns exist in destination
    dst_cols_result = dst.execute(text(f"""
        SELECT column_name FROM information_schema.columns
        WHERE table_name = :table ORDER BY ordinal_position
    """), {"table": dst_table}).fetchall()
    dst_col_names = set(r[0] for r in dst_cols_result)

    # Only copy columns that exist in both source and destination
    common_cols = [c for c in col_names if c in dst_col_names]
    cols_str = ", ".join(common_cols)
    params_str = ", ".join(f":{c}" for c in common_cols)

    offset = 0
    migrated = 0

    while offset < total:
        rows = src.execute(
            text(f"SELECT {cols_str} FROM {src_table} ORDER BY id LIMIT :limit OFFSET :offset"),
            {"limit": batch_size, "offset": offset}
        ).mappings().all()

        if not rows:
            break

        for row in rows:
            row_dict = dict(row)
            try:
                dst.execute(
                    text(f"INSERT INTO {dst_table} ({cols_str}) VALUES ({params_str}) ON CONFLICT DO NOTHING"),
                    row_dict,
                )
                migrated += 1
            except Exception as e:
                logger.warning(f"  Skipped row in {dst_table}: {e}")

        if not dry_run:
            dst.commit()
        offset += batch_size

    logger.info(f"  {dst_table}: {migrated}/{total} rows migrated")


def main():
    parser = argparse.ArgumentParser(description="Migrate CRM data to standalone database")
    parser.add_argument("--batch-size", type=int, default=500)
    parser.add_argument("--dry-run", action="store_true", help="Don't commit changes")
    args = parser.parse_args()

    logger.info("=" * 60)
    logger.info("CRM Data Migration: clarion_postgres → clarion_crm")
    logger.info(f"Batch size: {args.batch_size}, Dry run: {args.dry_run}")
    logger.info("=" * 60)

    src = SessionLocal()
    dst = CRMSessionLocal()

    try:
        # 1. Migrate leads (the big decomposition)
        migrate_leads(src, dst, args.batch_size, args.dry_run)

        # 2. Copy supporting tables
        supporting_tables = [
            ("crm_lead_notes", "crm_notes"),
            ("crm_vob_records", "crm_vob_records"),
            ("crm_accounts", "crm_accounts"),
            ("crm_contacts", "crm_contacts"),
            ("crm_picklist_values", "crm_picklist_values"),
            ("custom_field_definitions", "crm_custom_field_definitions"),
            ("crm_list_views", "crm_list_views"),
            ("crm_notification_prefs", "crm_notification_prefs"),
            ("lead_stage_transitions", "crm_lead_stage_transitions"),
        ]

        for src_table, dst_table in supporting_tables:
            try:
                migrate_table_direct(src, dst, src_table, dst_table, args.dry_run, args.batch_size)
            except Exception as e:
                logger.error(f"Failed to migrate {src_table}: {e}")
                dst.rollback()

        # 3. Migrate CRM-linked tasks
        logger.info("Migrating CRM-linked tasks...")
        crm_tasks = src.execute(text("""
            SELECT * FROM tasks WHERE lead_id IS NOT NULL OR contact_id IS NOT NULL
            ORDER BY id
        """)).mappings().all()
        logger.info(f"  Found {len(crm_tasks)} CRM-linked tasks")

        for task in crm_tasks:
            try:
                dst.execute(text("""
                    INSERT INTO crm_tasks (id, organization_id, user_id, task_text, description,
                        status, bucket, priority, due_date, lead_id, contact_id, assignee_id,
                        source, source_id, source_context, confidence_score,
                        is_recurring, recurrence_rule, parent_task_id,
                        is_deleted, deleted_at, created_at, updated_at, completed_at)
                    VALUES (:id, :org, :uid, :tt, :desc, :st, :bk, :pr, :dd, :lid, :cid, :aid,
                        :src, :sid, :sc, :cs, :ir, :rr, :pti, :idl, :da, :ca, :ua, :coa)
                    ON CONFLICT DO NOTHING
                """), {
                    "id": task["id"], "org": task["organization_id"],
                    "uid": task["user_id"], "tt": task["task_text"],
                    "desc": task.get("description"), "st": task["status"],
                    "bk": task["bucket"], "pr": task.get("priority"),
                    "dd": task.get("due_date"), "lid": task.get("lead_id"),
                    "cid": task.get("contact_id"), "aid": task.get("assignee_id"),
                    "src": task.get("source", "manual"), "sid": task.get("source_id"),
                    "sc": task.get("source_context"), "cs": task.get("confidence_score"),
                    "ir": task.get("is_recurring", False), "rr": task.get("recurrence_rule"),
                    "pti": task.get("parent_task_id"),
                    "idl": task.get("is_deleted", False), "da": task.get("deleted_at"),
                    "ca": task.get("created_at"), "ua": task.get("updated_at"),
                    "coa": task.get("completed_at"),
                })
            except Exception as e:
                logger.warning(f"  Skipped task {task['id']}: {e}")

        if not args.dry_run:
            dst.commit()
            # Reset task sequence
            dst.execute(text("SELECT setval('crm_tasks_id_seq', (SELECT COALESCE(MAX(id), 1) FROM crm_tasks))"))
            dst.commit()

        logger.info("=" * 60)
        logger.info("Migration complete!")
        logger.info("=" * 60)

    except Exception as e:
        logger.error(f"Migration failed: {e}")
        dst.rollback()
        raise
    finally:
        src.close()
        dst.close()


if __name__ == "__main__":
    main()
