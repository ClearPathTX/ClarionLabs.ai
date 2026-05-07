"""
CRM model re-exports.

The CRM Opportunities buildout split model imports into this namespace but
the file was never committed. Most referenced classes already exist in
``app.models.sqlalchemy_models`` (main ``Base``). This module re-exports them
under the names the CRM routes expect so imports resolve cleanly.

Aliased names (existing class → name used by CRM routes):
  CRMEnhancement        → CRMLead
  CRMLeadNote           → CRMNote
  Task                  → CRMTask
  LeadStageTransition   → CRMLeadStageTransition
  CustomFieldDefinition → CRMCustomFieldDefinition
  AuditLog              → CRMAuditLog

CRMLeadInsurance is a net-new class with no existing implementation; this
stub satisfies the import so the app can start. The ``crm_lead_insurance``
table does not yet exist in the database — any route that queries it will
fail at runtime until the schema is created.
"""
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.sql import func

from app.db.session import Base
from app.models.sqlalchemy_models import (
    AuditLog as CRMAuditLog,
    CRMAccount,
    CRMContact,
    CRMEnhancement as CRMLead,
    CRMLeadNote as CRMNote,
    CRMListView,
    CRMNotificationPref,
    CRMOpportunity,
    CRMPicklistValue,
    CRMVOBRecord,
    CRMPreScreenRecord,
    CustomFieldDefinition as CRMCustomFieldDefinition,
    LeadStageTransition as CRMLeadStageTransition,
    OpportunityContactRole,
    Task as CRMTask,
)


class CRMLeadInsurance(Base):
    __tablename__ = "crm_lead_insurance"

    id = Column(Integer, primary_key=True, autoincrement=True)
    organization_id = Column(String(36), ForeignKey("organizations.id"), nullable=False, index=True)
    lead_id = Column(Integer, index=True, nullable=False)
    rank = Column(Integer, default=1, nullable=False)
    insurance_provider = Column(String(255))
    policy_number = Column(String(100))
    group_number = Column(String(100))
    subscriber_name = Column(String(255))
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


__all__ = [
    "CRMAccount",
    "CRMAuditLog",
    "CRMContact",
    "CRMCustomFieldDefinition",
    "CRMLead",
    "CRMLeadInsurance",
    "CRMLeadStageTransition",
    "CRMListView",
    "CRMNote",
    "CRMNotificationPref",
    "CRMPicklistValue",
    "CRMPreScreenRecord",
    "CRMTask",
    "CRMVOBRecord",
    "OpportunityContactRole",
]
