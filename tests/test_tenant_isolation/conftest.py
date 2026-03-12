"""
Data factories for tenant isolation tests.

Each factory creates a model instance stamped with the given organization_id,
making it easy to set up cross-org scenarios.
"""
import uuid
from datetime import datetime, date, timedelta
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import (
    Conversation,
    Message,
    Notification,
    MessageTemplate,
    LLMTokenUsage,
    CRMEnhancement,
    CallLevelData,
    CampaignPerformance,
    PowerDialerLead,
    LeadMessage,
    OrganizationInvitation,
    BenPatient,
    BenInsurancePolicy,
    BenEligibilityCheck,
)
from app.models.activity_models import SecurityEvent


def make_conversation(
    db: Session,
    *,
    organization_id: str,
    user_id: int,
    title: str = "Test Conversation",
) -> Conversation:
    conv = Conversation(
        organization_id=organization_id,
        user_id=user_id,
        title=title,
    )
    db.add(conv)
    db.flush()
    return conv


def make_message(
    db: Session,
    *,
    organization_id: str,
    conversation_id: int,
    role: str = "user",
    content: str = "hello",
) -> Message:
    msg = Message(
        organization_id=organization_id,
        conversation_id=conversation_id,
        role=role,
        content=content,
    )
    db.add(msg)
    db.flush()
    return msg


def make_notification(
    db: Session,
    *,
    organization_id: str,
    user_id: int,
    title: str = "Test Alert",
    message: str = "Something happened",
    notification_type: str = "system",
) -> Notification:
    notif = Notification(
        organization_id=organization_id,
        user_id=user_id,
        title=title,
        message=message,
        notification_type=notification_type,
    )
    db.add(notif)
    db.flush()
    return notif


def make_message_template(
    db: Session,
    *,
    organization_id: str,
    name: str = "Welcome Template",
    content: str = "Hi {{first_name}}",
) -> MessageTemplate:
    tmpl = MessageTemplate(
        organization_id=organization_id,
        name=name,
        content=content,
        is_active=True,
        priority=0,
    )
    db.add(tmpl)
    db.flush()
    return tmpl


def make_token_usage(
    db: Session,
    *,
    organization_id: str,
    user_id: int,
    endpoint: str = "/test/endpoint",
    model: str = "claude-sonnet-4-5-20250929",
    input_tokens: int = 100,
    output_tokens: int = 50,
) -> LLMTokenUsage:
    usage = LLMTokenUsage(
        organization_id=organization_id,
        user_id=user_id,
        endpoint=endpoint,
        model=model,
        call_type="non_streaming",
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=input_tokens + output_tokens,
        input_cost_cents=1,
        output_cost_cents=1,
        total_cost_cents=2,
        input_price_per_mtok_cents=300,
        output_price_per_mtok_cents=1500,
        error=False,
    )
    db.add(usage)
    db.flush()
    return usage


def make_security_event(
    db: Session,
    *,
    organization_id: str,
    event_type: str = "suspicious_activity",
    severity: str = "medium",
    ip_address: str = "10.0.0.1",
    user_id: int | None = None,
    description: str = "Test security event",
) -> SecurityEvent:
    evt = SecurityEvent(
        organization_id=organization_id,
        user_id=user_id,
        event_type=event_type,
        severity=severity,
        ip_address=ip_address,
        description=description,
    )
    db.add(evt)
    db.flush()
    return evt


# =====================================================================
# CRM factories
# =====================================================================

def make_lead(
    db: Session,
    *,
    organization_id: str,
    contact_name: str = "Test Lead",
    contact_phone: str = "555-0100",
    status: str = "new",
    lead_source: str = "google_ads",
    campaign_name: str | None = None,
    lead_id: str | None = None,
) -> CRMEnhancement:
    lead = CRMEnhancement(
        organization_id=organization_id,
        lead_id=lead_id or uuid.uuid4().hex[:12],
        contact_name=contact_name,
        contact_phone=contact_phone,
        status=status,
        lead_source=lead_source,
        campaign_name=campaign_name,
    )
    db.add(lead)
    db.flush()
    return lead


def make_call(
    db: Session,
    *,
    organization_id: str,
    caller_phone: str = "555-0200",
    call_outcome: str = "answered",
    call_duration_seconds: int = 120,
) -> CallLevelData:
    call = CallLevelData(
        organization_id=organization_id,
        caller_phone=caller_phone,
        call_outcome=call_outcome,
        call_duration_seconds=call_duration_seconds,
    )
    db.add(call)
    db.flush()
    return call


def make_campaign_performance(
    db: Session,
    *,
    organization_id: str,
    campaign_name: str = "Test Campaign",
    campaign_id: int = 1001,
    clicks: int = 100,
    impressions: int = 1000,
    conversions: float = 10.0,
) -> CampaignPerformance:
    perf = CampaignPerformance(
        organization_id=organization_id,
        campaign_name=campaign_name,
        campaign_id=campaign_id,
        clicks=clicks,
        impressions=impressions,
        conversions=conversions,
    )
    db.add(perf)
    db.flush()
    return perf


# =====================================================================
# Messenger / Power Dialer factories
# =====================================================================

def make_power_dialer_lead(
    db: Session,
    *,
    organization_id: str,
    phone_number: str = "555-0300",
    sheet_name: str = "Default Sheet",
    full_name: str | None = "Test Dialer Lead",
    dialer_status: str = "new",
) -> PowerDialerLead:
    lead = PowerDialerLead(
        organization_id=organization_id,
        phone_number=phone_number,
        sheet_name=sheet_name,
        full_name=full_name,
        dialer_status=dialer_status,
    )
    db.add(lead)
    db.flush()
    return lead


def make_lead_message(
    db: Session,
    *,
    organization_id: str,
    lead_id: int,
    direction: str = "inbound",
    content: str = "Hello from test",
) -> LeadMessage:
    msg = LeadMessage(
        organization_id=organization_id,
        lead_id=lead_id,
        direction=direction,
        content=content,
    )
    db.add(msg)
    db.flush()
    return msg


# =====================================================================
# Invitation factory
# =====================================================================

def make_invitation(
    db: Session,
    *,
    organization_id: str,
    invited_by_user_id: int,
    email: str = "invitee@example.com",
    role: str = "member",
) -> OrganizationInvitation:
    inv = OrganizationInvitation(
        organization_id=organization_id,
        invited_by_user_id=invited_by_user_id,
        email=email,
        role=role,
        token=uuid.uuid4().hex,
        expires_at=datetime.utcnow() + timedelta(days=7),
    )
    db.add(inv)
    db.flush()
    return inv


# =====================================================================
# B.E.N. eligibility factories
# =====================================================================

def make_ben_patient(
    db: Session,
    *,
    organization_id: str,
    first_name: str = "Jane",
    last_name: str = "Doe",
    date_of_birth: date | None = None,
) -> BenPatient:
    patient = BenPatient(
        id=str(uuid.uuid4()),
        organization_id=organization_id,
        first_name=first_name,
        last_name=last_name,
        date_of_birth=date_of_birth or date(1990, 1, 15),
    )
    db.add(patient)
    db.flush()
    return patient


def make_ben_policy(
    db: Session,
    *,
    organization_id: str,
    patient_id: str,
    payer_name: str = "Blue Cross",
    member_id: str = "MEM-001",
) -> BenInsurancePolicy:
    policy = BenInsurancePolicy(
        id=str(uuid.uuid4()),
        organization_id=organization_id,
        patient_id=patient_id,
        payer_name=payer_name,
        member_id=member_id,
    )
    db.add(policy)
    db.flush()
    return policy


def make_ben_eligibility_check(
    db: Session,
    *,
    organization_id: str,
    patient_id: str,
    policy_id: str,
    status: str = "completed",
    coverage_status: str | None = "active",
) -> BenEligibilityCheck:
    check = BenEligibilityCheck(
        id=str(uuid.uuid4()),
        organization_id=organization_id,
        patient_id=patient_id,
        policy_id=policy_id,
        status=status,
        coverage_status=coverage_status,
        # Override ARRAY defaults that break SQLite
        tags=None,
        service_type_codes=None,
    )
    db.add(check)
    db.flush()
    return check
