"""
CRM Workflow Automation Engine.

Evaluates workflow rules when a lead field changes and executes the configured action.
Called from the lead update endpoint after fields are mutated but before commit.
"""

import uuid
from datetime import datetime, timedelta
from typing import Optional

from loguru import logger
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import (
    CRMWorkflowRule, CRMEnhancement as CRMLead, CRMLeadNote as CRMNote,
    OrganizationMember,
)


# Lazy import to avoid circular dependency
def _get_task_model():
    from app.models.sqlalchemy_models import Task
    return Task


def evaluate_rules(
    db: Session,
    app_db: Session,
    org_id: str,
    lead: CRMLead,
    changed_fields: dict,  # {field_name: new_value}
    user_id: Optional[int] = None,
):
    """
    Evaluate all active workflow rules for the org against the changed fields.
    Execute matching actions.

    Args:
        db: CRM database session
        app_db: App database session (for user/org lookups)
        org_id: Organization ID
        lead: The lead being updated (already has new values set)
        changed_fields: Dict of {field_name: new_value} for fields that changed
        user_id: ID of the user who triggered the change
    """
    if not changed_fields:
        return

    rules = db.query(CRMWorkflowRule).filter(
        CRMWorkflowRule.organization_id == org_id,
        CRMWorkflowRule.is_active == True,
    ).all()

    if not rules:
        return

    for rule in rules:
        try:
            if _rule_matches(rule, changed_fields):
                _execute_action(db, app_db, org_id, lead, rule, user_id)
                rule.execution_count = (rule.execution_count or 0) + 1
                rule.last_executed_at = datetime.utcnow()
        except Exception as e:
            logger.error(f"Workflow rule {rule.id} ({rule.name}) failed: {e}")


def _rule_matches(rule: CRMWorkflowRule, changed_fields: dict) -> bool:
    """Check if a rule's trigger condition matches the changed fields."""
    field = rule.trigger_field
    operator = rule.trigger_operator or 'equals'

    if field not in changed_fields:
        return False

    new_value = changed_fields[field]

    if operator == 'any_change':
        return True
    elif operator == 'changed':
        return True  # field is in changed_fields, so it changed
    elif operator == 'equals':
        return str(new_value).lower() == str(rule.trigger_value or '').lower()
    elif operator == 'not_equals':
        return str(new_value).lower() != str(rule.trigger_value or '').lower()

    return False


def _execute_action(
    db: Session,
    app_db: Session,
    org_id: str,
    lead: CRMLead,
    rule: CRMWorkflowRule,
    user_id: Optional[int],
):
    """Execute the action configured on a workflow rule."""
    action = rule.action_type
    config = rule.action_config or {}

    logger.info(f"Executing workflow '{rule.name}' → {action} on lead {lead.id}")

    if action == 'create_task':
        _action_create_task(db, org_id, lead, config, user_id)
    elif action == 'send_notification':
        _action_send_notification(db, app_db, org_id, lead, config, rule.name)
    elif action == 'change_field':
        _action_change_field(lead, config)
    elif action == 'send_email_blast':
        _action_send_email_blast(db, app_db, org_id, lead, config, rule.name)
    else:
        logger.warning(f"Unknown workflow action type: {action}")


def _action_create_task(db: Session, org_id: str, lead: CRMLead, config: dict, user_id: Optional[int]):
    """Create a task on the lead."""
    CRMTask = _get_task_model()

    due_days = config.get('due_days', 1)
    assignee_field = config.get('assignee_field', 'assigned_to_user_id')
    assignee_id = getattr(lead, assignee_field, None) if assignee_field else None

    task = CRMTask(
        organization_id=org_id,
        lead_id=lead.id,
        user_id=user_id,
        task_text=config.get('task_text', 'Auto-created task from workflow'),
        description=config.get('description'),
        status='active',
        priority=config.get('priority', 'medium'),
        due_date=datetime.utcnow() + timedelta(days=due_days) if due_days else None,
        assignee_id=assignee_id,
        source='automation',
    )
    db.add(task)

    # Also log as a system note
    note = CRMNote(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        lead_id=lead.id,
        user_id=None,
        content=f"⚡ Workflow auto-created task: {task.task_text}",
        note_type='system',
    )
    db.add(note)


def _action_send_notification(db: Session, app_db: Session, org_id: str, lead: CRMLead, config: dict, rule_name: str):
    """Send an in-app notification."""
    try:
        from app.services.crm_notification_service import notify_crm_event

        title = config.get('title', f'Workflow: {rule_name}')
        message = config.get('message', f'Workflow "{rule_name}" triggered on lead #{lead.id}')

        # Determine target user
        target_user_id = None
        if config.get('target_user_field'):
            target_user_id = getattr(lead, config['target_user_field'], None)
        elif config.get('target_role'):
            # Find first active member with that role
            member = app_db.query(OrganizationMember).filter(
                OrganizationMember.organization_id == org_id,
                OrganizationMember.role == config['target_role'],
                OrganizationMember.status == 'active',
            ).first()
            if member:
                target_user_id = member.user_id

        if target_user_id:
            notify_crm_event(
                db, org_id, "workflow_action", target_user_id,
                title=title, message=message,
                extra_data={"lead_id": lead.id, "rule_name": rule_name},
            )
    except Exception as e:
        logger.error(f"Workflow notification failed: {e}")


def _action_change_field(lead: CRMLead, config: dict):
    """Set a field on the lead to a specific value."""
    field = config.get('field')
    value = config.get('value')
    if not field or not hasattr(lead, field):
        return

    # Type coercion
    if value is not None:
        col = getattr(lead.__class__, field, None)
        if col is not None:
            col_type = str(getattr(col, 'type', ''))
            if 'BOOLEAN' in col_type.upper():
                value = str(value).lower() in ('true', '1', 'yes')
            elif 'INTEGER' in col_type.upper():
                try:
                    value = int(value)
                except (ValueError, TypeError):
                    return

    setattr(lead, field, value)


def _action_send_email_blast(
    db: Session,
    app_db: Session,
    org_id: str,
    lead: CRMLead,
    config: dict,
    rule_name: str,
):
    """
    Send an email blast to org members matching a role, or to a direct email list.

    config keys:
      - recipient_role: str — find all active members with this role → send email to each
      - recipient_emails: list[str] — direct email addresses
      - subject: str — email subject (supports {lead_name}, {facility}, {status} placeholders)
      - body: str — email body text (same placeholders)
    """
    try:
        from app.services.email_service import email_service
        from app.models.sqlalchemy_models import User

        lead_name = lead.contact_name or lead.patient_name or f"Lead #{lead.id}"
        facility = lead.facility_name or 'N/A'
        status = lead.status or 'N/A'
        admit_date = ''
        if lead.projected_admit_datetime:
            admit_date = lead.projected_admit_datetime.strftime('%Y-%m-%d %H:%M')

        placeholders = {
            'lead_name': lead_name,
            'facility': facility,
            'status': status,
            'admit_date': admit_date,
            'lead_id': str(lead.id),
        }

        subject = (config.get('subject') or f'Workflow Alert: {rule_name}').format_map(
            _SafeFormatMap(placeholders)
        )
        body_text = (config.get('body') or f'Workflow "{rule_name}" triggered on {lead_name}').format_map(
            _SafeFormatMap(placeholders)
        )
        body_html = f"<div style='font-family:sans-serif;font-size:14px;line-height:1.6'>{body_text.replace(chr(10), '<br>')}</div>"

        # Collect recipient emails
        recipients: list[str] = []

        if config.get('recipient_role'):
            members = app_db.query(OrganizationMember).filter(
                OrganizationMember.organization_id == org_id,
                OrganizationMember.role == config['recipient_role'],
                OrganizationMember.status == 'active',
            ).all()
            user_ids = [m.user_id for m in members]
            if user_ids:
                users = app_db.query(User).filter(User.id.in_(user_ids), User.is_active == True).all()
                recipients.extend(u.email for u in users if u.email)

        if config.get('recipient_emails'):
            recipients.extend(config['recipient_emails'])

        # Deduplicate
        recipients = list(dict.fromkeys(recipients))

        if not recipients:
            logger.warning(f"Workflow email blast '{rule_name}': no recipients resolved")
            return

        result = email_service.send_bulk_email(recipients, subject, body_html, body_text)
        logger.info(
            f"Workflow email blast '{rule_name}': "
            f"sent={result['success']}, failed={result['failed']}"
        )

        # Log as system note
        note = CRMNote(
            id=str(uuid.uuid4()),
            organization_id=org_id,
            lead_id=lead.id,
            user_id=None,
            content=f"Email blast sent to {len(recipients)} recipient(s) via workflow '{rule_name}'",
            note_type='system',
        )
        db.add(note)

    except Exception as e:
        logger.error(f"Workflow email blast '{rule_name}' failed: {e}")


class _SafeFormatMap(dict):
    """A dict subclass that returns the key as-is for missing placeholders."""
    def __missing__(self, key):
        return f'{{{key}}}'
