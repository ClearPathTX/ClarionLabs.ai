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
"""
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


__all__ = [
    "CRMAccount",
    "CRMAuditLog",
    "CRMContact",
    "CRMCustomFieldDefinition",
    "CRMLead",
    "CRMLeadStageTransition",
    "CRMListView",
    "CRMNote",
    "CRMNotificationPref",
    "CRMOpportunity",
    "CRMPicklistValue",
    "CRMPreScreenRecord",
    "CRMTask",
    "CRMVOBRecord",
    "OpportunityContactRole",
]
