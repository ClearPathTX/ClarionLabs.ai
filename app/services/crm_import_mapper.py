"""
CRM Import Mapper — Field mapping algorithm for CRM data imports.

Handles:
- Salesforce known-field mapping (highest confidence)
- Fuzzy matching fallback for custom/unknown fields
- Type inference from sample values
- Source CRM detection from file/column patterns
"""

import re
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from loguru import logger


# =============================================================================
# SOURCE CRM DETECTION
# =============================================================================

# Salesforce marker columns (present on most SF exported objects)
SF_MARKER_COLUMNS = {"Id", "IsDeleted", "CreatedDate", "LastModifiedDate", "SystemModstamp"}

# HubSpot marker columns
HS_MARKER_COLUMNS = {"hs_object_id", "hubspot_owner_id", "hs_createdate"}


def detect_source_crm(zip_filename: Optional[str], all_columns: List[str]) -> str:
    """Detect the source CRM from filename pattern and column names."""
    if zip_filename and re.match(r"WE_00D.+\.ZIP", zip_filename, re.IGNORECASE):
        return "salesforce"

    col_set = set(all_columns)

    # Check for SF marker columns (need at least 3 matches)
    if len(col_set & SF_MARKER_COLUMNS) >= 3:
        return "salesforce"

    # Check for HubSpot markers
    hs_lower = {c.lower() for c in col_set}
    if len(hs_lower & {c.lower() for c in HS_MARKER_COLUMNS}) >= 2:
        return "hubspot"

    return "unknown"


# =============================================================================
# OBJECT TYPE DETECTION FROM FILENAME
# =============================================================================

# Maps filename stems (lowercase) to Clarion object types
FILENAME_TO_OBJECT = {
    "lead": "lead",
    "leads": "lead",
    "contact": "contact",
    "contacts": "contact",
    "account": "account",
    "accounts": "account",
    "opportunity": "opportunity",
    "opportunities": "opportunity",
    # Salesforce custom objects
    "vob__c": "vob",
    "pre_screen__c": "pre_screen",
    "mh_pre_screen__c": "pre_screen",
    "task": "task",
    "opportunityhistory": "opportunity_history",
    "substance__c": "substance",
    "medication__c": "medication",
    "treatment_stays__c": "treatment_stay",
    "hospitalization__c": "hospitalization",
}

# Objects we recognize but skip (with a warning)
SKIPPABLE_OBJECTS = {
    "case", "cases",
    "campaign", "campaigns", "campaignmember", "campaignmembers",
    "event", "events", "note", "notes",
    "user", "users", "group", "groups",
}


def detect_object_type(filename: str) -> Tuple[Optional[str], Optional[str]]:
    """Detect object type from CSV filename.

    Returns (object_type, warning). object_type is None if unsupported.
    """
    import os
    stem = os.path.splitext(os.path.basename(filename))[0].lower().strip()

    obj_type = FILENAME_TO_OBJECT.get(stem)
    if obj_type:
        return obj_type, None

    if stem in SKIPPABLE_OBJECTS:
        return None, f"{filename}: '{stem}' objects are not imported (skipped)"

    return None, f"{filename}: unrecognized object type '{stem}' (skipped)"


# =============================================================================
# SALESFORCE KNOWN FIELD MAPS
# =============================================================================

# Maps SF API field names to Clarion field names.
# None = skip (SF internal field). "_special" prefix = needs custom handling.

SF_LEAD_FIELD_MAP: Dict[str, Optional[str]] = {
    # SF internals — skip
    "Id": None,
    "OwnerId": None,
    "IsDeleted": None,
    "IsConverted": None,
    "ConvertedDate": None,
    "ConvertedAccountId": None,
    "ConvertedContactId": None,
    "ConvertedOpportunityId": None,
    "MasterRecordId": None,
    "SystemModstamp": None,
    "LastViewedDate": None,
    "LastReferencedDate": None,
    "Jigsaw": None,
    "JigsawContactId": None,
    "CleanStatus": None,
    "CreatedById": None,
    "LastModifiedById": None,
    "LastTransferDate": None,
    "PhotoUrl": None,
    "EmailBouncedDate": None,
    "EmailBouncedReason": None,
    "IndividualId": None,

    # Name parts — concatenated into contact_name by the importer
    "FirstName": "_first_name",
    "LastName": "_last_name",
    "MiddleName": None,  # Skip — contact_name built from First+Last
    "Salutation": None,
    "Suffix": None,
    "Name": "contact_name",

    # Contact info
    "Phone": "contact_phone",
    "MobilePhone": "contact_phone",
    "Email": "contact_email",
    "Street": "contact_address",
    "City": "contact_city",
    "State": "contact_state",
    "PostalCode": "contact_zip",
    "Country": None,

    # Core fields
    "Status": "status",
    "LeadSource": "lead_source",
    "Company": "company",
    "Description": "notes",
    "Title": None,
    "Rating": None,
    "Website": None,
    "AnnualRevenue": None,
    "NumberOfEmployees": None,
    "Industry": None,

    # Timestamps
    "CreatedDate": "lead_created_at",
    "LastModifiedDate": "_updated_at",
    "LastActivityDate": "_last_activity_at",

    # Common behavioral health custom fields
    "Disposition__c": "disposition",
    "Stage_Status__c": "disposition",
    "Referred_By__c": "referred_by",
    "Referral_Source__c": "referral_source",
    "How_Did_You_Hear__c": "how_did_you_hear",
    "Facility__c": "facility_name",
    "Facility_Name__c": "facility_name",
    "Insurance_Name__c": "insurance_name",
    "Insurance_Provider__c": "insurance_name",
    "Policy_Number__c": "policy_number",
    "Group_Id__c": "group_id",
    "Group_Number__c": "group_id",
    "Patient_Phone_Number__c": "contact_phone",
    "VOB_Status__c": "vob_status",
    "VOB_Verified__c": "vob_verified",
    "Subscriber_Name__c": "primary_subscriber",
    "GCLID__c": "gclid",
    "Qualifying_Factors__c": "qualifying_factors",
    "Ad_Campaign__c": "campaign_name",
    "Ad_Group__c": "ad_group_name",
}

SF_CONTACT_FIELD_MAP: Dict[str, Optional[str]] = {
    # SF internals — skip
    "Id": None,
    "OwnerId": None,
    "IsDeleted": None,
    "MasterRecordId": None,
    "SystemModstamp": None,
    "LastViewedDate": None,
    "LastReferencedDate": None,
    "CreatedById": None,
    "LastModifiedById": None,
    "PhotoUrl": None,
    "Jigsaw": None,
    "JigsawContactId": None,
    "CleanStatus": None,
    "EmailBouncedDate": None,
    "EmailBouncedReason": None,
    "IndividualId": None,
    "IsEmailBounced": None,

    # Contact fields
    "FirstName": "first_name",
    "LastName": "last_name",
    "MiddleName": "middle_name",
    "Salutation": "salutation",
    "Suffix": "suffix",
    "Name": "_full_name",  # Skip — derived from first+last
    "Email": "email",
    "Phone": "phone",
    "MobilePhone": "mobile",
    "HomePhone": "phone",
    "OtherPhone": None,
    "Fax": "fax",
    "Title": "title",
    "Department": "department",
    "Description": "description",

    # Account reference — resolved to account_id by importer
    "AccountId": "_account_ref",

    # Address
    "MailingStreet": "mailing_street",
    "MailingCity": "mailing_city",
    "MailingState": "mailing_state",
    "MailingPostalCode": "mailing_zip",
    "MailingCountry": "mailing_country",
    "OtherStreet": None,
    "OtherCity": None,
    "OtherState": None,
    "OtherPostalCode": None,
    "OtherCountry": None,

    # Timestamps
    "CreatedDate": "_created_at",
    "LastModifiedDate": "_updated_at",
    "LastActivityDate": "_last_activity_at",
    "Birthdate": None,

    # Lead source
    "LeadSource": "source",

    # Common BH custom fields
    "GCLID__c": "gclid",
}

SF_ACCOUNT_FIELD_MAP: Dict[str, Optional[str]] = {
    # SF internals — skip
    "Id": None,
    "OwnerId": None,
    "IsDeleted": None,
    "MasterRecordId": None,
    "SystemModstamp": None,
    "LastViewedDate": None,
    "LastReferencedDate": None,
    "CreatedById": None,
    "LastModifiedById": None,
    "ParentId": None,
    "Jigsaw": None,
    "JigsawCompanyId": None,
    "CleanStatus": None,

    # PersonAccount orgs have FirstName/LastName on Accounts — skip so
    # they don't fuzzy-match to "name" before the real Name column.
    "FirstName": None,
    "LastName": None,

    # Core fields
    "Name": "name",
    "Type": "account_type",
    "Industry": "industry",
    "Website": "website",
    "Phone": "phone",
    "Description": "description",

    # Address
    "BillingStreet": "billing_address",
    "BillingCity": "billing_city",
    "BillingState": "billing_state",
    "BillingPostalCode": "billing_zip",
    "BillingCountry": None,
    "ShippingStreet": None,
    "ShippingCity": None,
    "ShippingState": None,
    "ShippingPostalCode": None,
    "ShippingCountry": None,

    # Timestamps
    "CreatedDate": "_created_at",
    "LastModifiedDate": "_updated_at",
    "LastActivityDate": None,

    # Misc
    "AnnualRevenue": None,
    "NumberOfEmployees": None,
    "Fax": None,
    "Sic": None,
    "Site": None,
    "AccountNumber": None,
    "Rating": None,
    "Ownership": None,
    "TickerSymbol": None,
    "NumberofLocations__c": None,
}

SF_OPPORTUNITY_FIELD_MAP: Dict[str, Optional[str]] = {
    # SF internals — skip
    "Id": "_sf_id",  # Kept for dedup by salesforce_id
    "OwnerId": None,
    "IsDeleted": None,
    "MasterRecordId": None,
    "SystemModstamp": None,
    "LastViewedDate": None,
    "LastReferencedDate": None,
    "CreatedById": None,
    "LastModifiedById": None,
    "IsPrivate": None,
    "HasOpenActivity": None,
    "HasOverdueTask": None,
    "HasOpportunityLineItem": None,
    "IsClosed": "is_closed",
    "IsWon": "is_won",
    "FiscalYear": None,
    "FiscalQuarter": None,
    "StageSortOrder": None,

    # Core fields
    "Name": "name",
    "AccountId": "_account_ref",
    "StageName": "stage_name",
    "Amount": "amount",
    "Probability": "probability",
    "ExpectedRevenue": "expected_revenue",
    "CloseDate": "close_date",
    "Type": "opportunity_type",
    "LeadSource": "lead_source",
    "NextStep": "next_step",
    "Description": "description",
    "CampaignId": None,
    "ForecastCategory": None,
    "ForecastCategoryName": None,
    "TotalOpportunityQuantity": None,

    # Timestamps
    "CreatedDate": "created_date",
    "LastModifiedDate": "last_modified_date",
    "LastActivityDate": "last_activity_date",
    "LastStageChangeDate": None,

    # Common behavioral health custom fields on Opportunities
    "Facility__c": "facility_name",
    "Facility_Name__c": "facility_name",
    "Insurance__c": "insurance_name",
    "Insurance_Name__c": "insurance_name",
    "Disposition__c": "disposition",
    "Contact_Name__c": "contact_name",
    "Contact_Phone__c": "contact_phone",
    "Contact_Email__c": "contact_email",
    "GCLID__c": "gclid",
    "UTM_Source__c": "utm_source",
    "UTM_Medium__c": "utm_medium",
    "UTM_Campaign__c": "utm_campaign",
}

SF_VOB_FIELD_MAP: Dict[str, Optional[str]] = {
    # SF internals — skip
    "Id": "_sf_id",
    "OwnerId": None,
    "IsDeleted": None,
    "CreatedById": None,
    "LastModifiedById": None,
    "SystemModstamp": None,
    "LastViewedDate": None,
    "LastReferencedDate": None,
    "RecordTypeId": None,
    "Name": None,
    # Relationship refs
    "Opportunity__c": "_opp_ref",
    "Lead__c": "_lead_ref",
    "Contact__c": "_contact_ref",
    # Core VOB fields
    "Insurance_Name__c": "insurance_provider",
    "Insurance_Provider__c": "insurance_provider",
    "Member_ID__c": "member_id",
    "Member_Id__c": "member_id",
    "Plan_Type__c": "plan_type",
    "Status__c": "status",
    "Priority__c": "priority",
    "Program__c": "program",
    "Facility_Name__c": "facility_name",
    # Financials
    "Deductible__c": "deductible",
    "Deductible_Met__c": "deductible_met",
    "OOP_Max__c": "out_of_pocket_max",
    "OOP_Met__c": "oop_met",
    "Coinsurance__c": "coinsurance_percent",
    "Copay__c": "copay",
    # Notes
    "Notes__c": "notes",
    "Approval_Notes__c": "approval_notes",
    "Denial_Reason__c": "denial_reason",
    # Timestamps
    "CreatedDate": "created_at",
    "LastModifiedDate": None,
}

SF_PRE_SCREEN_FIELD_MAP: Dict[str, Optional[str]] = {
    # SF internals — skip
    "Id": "_sf_id",
    "OwnerId": None,
    "IsDeleted": None,
    "CreatedById": None,
    "LastModifiedById": None,
    "SystemModstamp": None,
    "LastViewedDate": None,
    "LastReferencedDate": None,
    "RecordTypeId": None,
    "Name": None,
    # Relationship refs
    "Lead__c": "_lead_ref",
    "Opportunity__c": "_opp_ref",
    "Contact__c": "_contact_ref",
    # Clinical fields
    "Substance_History__c": "substance_history",
    "Substance_Use__c": "substance_history",
    "Mental_Health_History__c": "mental_health_history",
    "MH_History__c": "mental_health_history",
    "Current_Medications__c": "current_medications",
    "Medications__c": "current_medications",
    "Medical_Conditions__c": "medical_conditions",
    "Medical_History__c": "medical_conditions",
    "Prior_Treatment__c": "prior_treatment",
    "Previous_Treatment__c": "prior_treatment",
    "Suicide_Risk_Level__c": "suicide_risk_level",
    "SI_Risk__c": "suicide_risk_level",
    "Clinical_Notes__c": "clinical_notes",
    "Notes__c": "clinical_notes",
    "Status__c": "status",
    # Timestamps
    "CreatedDate": "created_at",
    "LastModifiedDate": None,
}

SF_TASK_FIELD_MAP: Dict[str, Optional[str]] = {
    # SF internals — skip
    "Id": "_sf_id",
    "OwnerId": None,
    "IsDeleted": None,
    "CreatedById": None,
    "LastModifiedById": None,
    "SystemModstamp": None,
    "RecurrenceActivityId": None,
    "IsRecurrence": None,
    "IsClosed": None,
    "IsArchived": None,
    "WhoCount": None,
    "WhatCount": None,
    # Relationship refs
    "WhoId": "_who_id",
    "WhatId": "_what_id",
    # Content
    "Subject": "subject",
    "Description": "content",
    "Status": "task_status",
    "Priority": "priority",
    "Type": "task_type",
    "ActivityDate": "activity_date",
    "CallType": "call_type",
    "CallDurationInSeconds": "call_duration",
    "CallDisposition": "call_disposition",
    "CallObject": None,
    # Timestamps
    "CreatedDate": "created_at",
    "LastModifiedDate": None,
    "CompletedDateTime": None,
    "ReminderDateTime": None,
}

SF_OPPORTUNITY_HISTORY_FIELD_MAP: Dict[str, Optional[str]] = {
    # SF internals
    "Id": None,
    "IsDeleted": None,
    "CreatedById": None,
    "SystemModstamp": None,
    # Relationship
    "OpportunityId": "_opp_ref",
    # Stage fields
    "StageName": "stage_name",
    "Amount": "amount",
    "ExpectedRevenue": "expected_revenue",
    "CloseDate": "close_date",
    "Probability": "probability",
    "ForecastCategory": None,
    "ForecastCategoryName": None,
    "SortOrder": None,
    # Timestamps
    "CreatedDate": "created_at",
    "CreatedDateForInsert": None,
}

SF_FIELD_MAPS = {
    "lead": SF_LEAD_FIELD_MAP,
    "contact": SF_CONTACT_FIELD_MAP,
    "account": SF_ACCOUNT_FIELD_MAP,
    "opportunity": SF_OPPORTUNITY_FIELD_MAP,
    "vob": SF_VOB_FIELD_MAP,
    "pre_screen": SF_PRE_SCREEN_FIELD_MAP,
    "task": SF_TASK_FIELD_MAP,
    "opportunity_history": SF_OPPORTUNITY_HISTORY_FIELD_MAP,
}


# =============================================================================
# CLARION NATIVE FIELD LISTS (for target dropdown + fuzzy matching)
# =============================================================================

CLARION_LEAD_FIELDS = {
    "contact_name": {"label": "Contact Name", "type": "text"},
    "contact_phone": {"label": "Phone", "type": "text"},
    "contact_email": {"label": "Email", "type": "text"},
    "contact_address": {"label": "Address", "type": "text"},
    "contact_city": {"label": "City", "type": "text"},
    "contact_state": {"label": "State", "type": "text"},
    "contact_zip": {"label": "Zip Code", "type": "text"},
    "status": {"label": "Status", "type": "text"},
    "disposition": {"label": "Disposition", "type": "text"},
    "lead_source": {"label": "Lead Source", "type": "text"},
    "facility_name": {"label": "Facility", "type": "text"},
    "company": {"label": "Company", "type": "text"},
    "notes": {"label": "Notes", "type": "text"},
    "referred_by": {"label": "Referred By", "type": "text"},
    "referral_source": {"label": "Referral Source", "type": "text"},
    "how_did_you_hear": {"label": "How Did You Hear", "type": "text"},
    "gclid": {"label": "GCLID", "type": "text"},
    "campaign_id": {"label": "Campaign ID", "type": "text"},
    "campaign_name": {"label": "Campaign Name", "type": "text"},
    "ad_group_name": {"label": "Ad Group Name", "type": "text"},
    "qualifying_factors": {"label": "Qualifying Factors", "type": "text"},
    "lead_created_at": {"label": "Lead Created At", "type": "date"},
    "insurance_name": {"label": "Insurance Provider", "type": "text"},
    "policy_number": {"label": "Policy Number", "type": "text"},
    "group_id": {"label": "Group Number", "type": "text"},
    "primary_subscriber": {"label": "Primary Subscriber", "type": "text"},
    "vob_status": {"label": "VOB Status", "type": "text"},
    "vob_verified": {"label": "VOB Verified", "type": "checkbox"},
    "lead_score": {"label": "Lead Score", "type": "number"},
}

CLARION_CONTACT_FIELDS = {
    "first_name": {"label": "First Name", "type": "text"},
    "last_name": {"label": "Last Name", "type": "text"},
    "middle_name": {"label": "Middle Name", "type": "text"},
    "salutation": {"label": "Salutation", "type": "text"},
    "suffix": {"label": "Suffix", "type": "text"},
    "email": {"label": "Email", "type": "text"},
    "phone": {"label": "Phone", "type": "text"},
    "mobile": {"label": "Mobile", "type": "text"},
    "fax": {"label": "Fax", "type": "text"},
    "title": {"label": "Title", "type": "text"},
    "department": {"label": "Department", "type": "text"},
    "description": {"label": "Description", "type": "text"},
    "source": {"label": "Source", "type": "text"},
    "gclid": {"label": "GCLID", "type": "text"},
    "mailing_street": {"label": "Mailing Street", "type": "text"},
    "mailing_city": {"label": "Mailing City", "type": "text"},
    "mailing_state": {"label": "Mailing State", "type": "text"},
    "mailing_zip": {"label": "Mailing Zip", "type": "text"},
    "mailing_country": {"label": "Mailing Country", "type": "text"},
    "nurture_stage": {"label": "Nurture Stage", "type": "text"},
}

CLARION_ACCOUNT_FIELDS = {
    "name": {"label": "Name", "type": "text"},
    "account_type": {"label": "Account Type", "type": "text"},
    "industry": {"label": "Industry", "type": "text"},
    "website": {"label": "Website", "type": "text"},
    "phone": {"label": "Phone", "type": "text"},
    "description": {"label": "Description", "type": "text"},
    "billing_address": {"label": "Billing Address", "type": "text"},
    "billing_city": {"label": "Billing City", "type": "text"},
    "billing_state": {"label": "Billing State", "type": "text"},
    "billing_zip": {"label": "Billing Zip", "type": "text"},
}

CLARION_OPPORTUNITY_FIELDS = {
    "name": {"label": "Opportunity Name", "type": "text"},
    "stage_name": {"label": "Stage", "type": "text"},
    "amount": {"label": "Amount", "type": "currency"},
    "probability": {"label": "Probability (%)", "type": "number"},
    "expected_revenue": {"label": "Expected Revenue", "type": "currency"},
    "close_date": {"label": "Close Date", "type": "date"},
    "opportunity_type": {"label": "Type", "type": "text"},
    "lead_source": {"label": "Lead Source", "type": "text"},
    "next_step": {"label": "Next Step", "type": "text"},
    "description": {"label": "Description", "type": "text"},
    "is_closed": {"label": "Closed", "type": "checkbox"},
    "is_won": {"label": "Won", "type": "checkbox"},
    "facility_name": {"label": "Facility", "type": "text"},
    "insurance_name": {"label": "Insurance", "type": "text"},
    "disposition": {"label": "Disposition", "type": "text"},
    "contact_name": {"label": "Contact Name", "type": "text"},
    "contact_phone": {"label": "Contact Phone", "type": "text"},
    "contact_email": {"label": "Contact Email", "type": "text"},
    "gclid": {"label": "GCLID", "type": "text"},
    "utm_source": {"label": "UTM Source", "type": "text"},
    "utm_medium": {"label": "UTM Medium", "type": "text"},
    "utm_campaign": {"label": "UTM Campaign", "type": "text"},
    "created_date": {"label": "Created Date", "type": "date"},
    "last_modified_date": {"label": "Last Modified Date", "type": "date"},
    "last_activity_date": {"label": "Last Activity Date", "type": "date"},
}

CLARION_VOB_FIELDS = {
    "insurance_provider": {"label": "Insurance Provider", "type": "text"},
    "member_id": {"label": "Member ID", "type": "text"},
    "plan_type": {"label": "Plan Type", "type": "text"},
    "status": {"label": "Status", "type": "text"},
    "priority": {"label": "Priority", "type": "text"},
    "program": {"label": "Program", "type": "text"},
    "facility_name": {"label": "Facility", "type": "text"},
    "deductible": {"label": "Deductible", "type": "currency"},
    "deductible_met": {"label": "Deductible Met", "type": "currency"},
    "out_of_pocket_max": {"label": "OOP Max", "type": "currency"},
    "oop_met": {"label": "OOP Met", "type": "currency"},
    "coinsurance_percent": {"label": "Coinsurance %", "type": "number"},
    "copay": {"label": "Copay", "type": "currency"},
    "notes": {"label": "Notes", "type": "text"},
    "approval_notes": {"label": "Approval Notes", "type": "text"},
    "denial_reason": {"label": "Denial Reason", "type": "text"},
    "created_at": {"label": "Created Date", "type": "date"},
}

CLARION_PRE_SCREEN_FIELDS = {
    "substance_history": {"label": "Substance History", "type": "text"},
    "mental_health_history": {"label": "Mental Health History", "type": "text"},
    "current_medications": {"label": "Current Medications", "type": "text"},
    "medical_conditions": {"label": "Medical Conditions", "type": "text"},
    "prior_treatment": {"label": "Prior Treatment", "type": "text"},
    "suicide_risk_level": {"label": "Suicide Risk Level", "type": "dropdown"},
    "clinical_notes": {"label": "Clinical Notes", "type": "text"},
    "status": {"label": "Status", "type": "text"},
    "created_at": {"label": "Created Date", "type": "date"},
}

CLARION_TASK_FIELDS = {
    "subject": {"label": "Subject", "type": "text"},
    "content": {"label": "Description", "type": "text"},
    "task_status": {"label": "Status", "type": "text"},
    "priority": {"label": "Priority", "type": "text"},
    "task_type": {"label": "Type", "type": "text"},
    "activity_date": {"label": "Activity Date", "type": "date"},
    "call_type": {"label": "Call Type", "type": "text"},
    "call_duration": {"label": "Call Duration (s)", "type": "number"},
    "call_disposition": {"label": "Call Disposition", "type": "text"},
    "created_at": {"label": "Created Date", "type": "date"},
}

CLARION_OPPORTUNITY_HISTORY_FIELDS = {
    "stage_name": {"label": "Stage Name", "type": "text"},
    "amount": {"label": "Amount", "type": "currency"},
    "expected_revenue": {"label": "Expected Revenue", "type": "currency"},
    "close_date": {"label": "Close Date", "type": "date"},
    "probability": {"label": "Probability (%)", "type": "number"},
    "created_at": {"label": "Changed At", "type": "date"},
}

CLARION_FIELDS = {
    "lead": CLARION_LEAD_FIELDS,
    "contact": CLARION_CONTACT_FIELDS,
    "account": CLARION_ACCOUNT_FIELDS,
    "opportunity": CLARION_OPPORTUNITY_FIELDS,
    "vob": CLARION_VOB_FIELDS,
    "pre_screen": CLARION_PRE_SCREEN_FIELDS,
    "task": CLARION_TASK_FIELDS,
    "opportunity_history": CLARION_OPPORTUNITY_HISTORY_FIELDS,
}


# =============================================================================
# TYPE INFERENCE
# =============================================================================

_BOOL_VALUES = {"true", "false", "yes", "no", "1", "0", "y", "n"}

_DATE_FORMATS = [
    "%Y-%m-%d",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M:%S.%fZ",
    "%Y-%m-%dT%H:%M:%S.%f%z",
    "%m/%d/%Y",
    "%m/%d/%y",
    "%d/%m/%Y",
]


def infer_field_type(values: List[str]) -> Tuple[str, Optional[List[str]]]:
    """Infer custom field type from sample values.

    Returns (field_type, options). options is set for dropdown type.
    """
    non_empty = [v.strip() for v in values if v and v.strip()]
    if not non_empty:
        return "text", None

    # Boolean check
    if all(v.lower() in _BOOL_VALUES for v in non_empty):
        return "checkbox", None

    # Numeric / currency check
    numeric_count = 0
    has_dollar = False
    for v in non_empty:
        cleaned = v.replace(",", "").replace("$", "").replace("(", "-").replace(")", "").strip()
        if "$" in v:
            has_dollar = True
        try:
            float(cleaned)
            numeric_count += 1
        except ValueError:
            pass

    if numeric_count == len(non_empty):
        return ("currency" if has_dollar else "number"), None

    # Date check
    date_count = 0
    for v in non_empty:
        for fmt in _DATE_FORMATS:
            try:
                datetime.strptime(v.strip()[:26], fmt)
                date_count += 1
                break
            except ValueError:
                continue
    if date_count == len(non_empty):
        return "date", None

    # Dropdown check (few distinct values relative to sample size)
    distinct = sorted(set(non_empty))
    if len(distinct) <= 15 and len(non_empty) >= 5:
        return "dropdown", distinct

    return "text", None


# =============================================================================
# FUZZY MATCHING
# =============================================================================

def _normalize(s: str) -> str:
    """Normalize a field name for fuzzy matching."""
    s = s.lower().strip()
    s = re.sub(r"__c$", "", s)  # Strip Salesforce custom suffix
    s = re.sub(r"[_\s\-]+", " ", s)  # Normalize separators
    # Strip common prefixes
    for prefix in ("contact ", "mailing ", "billing ", "shipping ", "other "):
        if s.startswith(prefix):
            s = s[len(prefix):]
            break
    return s.strip()


def _tokenize(s: str) -> set:
    """Split into token set for Jaccard similarity."""
    return set(_normalize(s).split())


def _jaccard(a: set, b: set) -> float:
    """Jaccard similarity between two token sets."""
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def fuzzy_match_field(
    source_column: str,
    target_fields: Dict[str, dict],
) -> Tuple[Optional[str], float]:
    """Find the best fuzzy match for a source column among target fields.

    Returns (target_field_name, confidence). None if no match above threshold.
    """
    norm_source = _normalize(source_column)
    source_tokens = _tokenize(source_column)

    best_target = None
    best_score = 0.0

    for field_name, info in target_fields.items():
        norm_target = _normalize(field_name)
        target_tokens = _tokenize(field_name)

        # Also try matching against the label
        norm_label = _normalize(info.get("label", ""))
        label_tokens = _tokenize(info.get("label", ""))

        # Exact normalized match
        if norm_source == norm_target or norm_source == norm_label:
            return field_name, 0.95

        # Jaccard similarity
        j_name = _jaccard(source_tokens, target_tokens)
        j_label = _jaccard(source_tokens, label_tokens)
        j_score = max(j_name, j_label)

        if j_score > 0.6:
            score = j_score * 0.8
            if score > best_score:
                best_score = score
                best_target = field_name

        # Substring containment
        if norm_source in norm_target or norm_target in norm_source:
            score = 0.7
            if score > best_score:
                best_score = score
                best_target = field_name
        if norm_source in norm_label or norm_label in norm_source:
            score = 0.7
            if score > best_score:
                best_score = score
                best_target = field_name

    if best_score >= 0.5:
        return best_target, best_score

    return None, 0.0


# =============================================================================
# MAIN MAPPING FUNCTION
# =============================================================================

def generate_field_mappings(
    object_type: str,
    columns: List[str],
    sample_rows: List[Dict[str, str]],
    source_crm: str,
) -> List[dict]:
    """Generate field mapping suggestions for a set of CSV columns.

    Two-pass algorithm so known-map entries always win regardless of column
    order (prevents fuzzy matches from stealing targets before known columns
    are processed).

    Returns list of mapping dicts:
    {
        source_column, sample_values, suggested_target, confidence,
        action ("map"|"custom"|"skip"), inferred_type, inferred_options
    }
    """
    # Get known field map for this object type + source CRM
    known_map = {}
    if source_crm == "salesforce":
        known_map = SF_FIELD_MAPS.get(object_type, {})

    target_fields = CLARION_FIELDS.get(object_type, {})

    # Track which targets have already been mapped to avoid double-mapping
    used_targets = set()
    # Dict keyed by column name so we can fill in order later
    col_results: Dict[str, dict] = {}

    # Collect sample values for every column up-front
    col_samples: Dict[str, List[str]] = {}
    for col in columns:
        samples = []
        for row in sample_rows[:5]:
            val = row.get(col, "")
            if val and val.strip():
                samples.append(val.strip())
        col_samples[col] = samples

    # ------------------------------------------------------------------
    # PASS 1: Known-field map entries (confidence 1.0, highest priority)
    # ------------------------------------------------------------------
    for col in columns:
        if col not in known_map:
            continue
        target = known_map[col]
        samples = col_samples[col]

        if target is None:
            col_results[col] = {
                "source_column": col,
                "sample_values": samples[:3],
                "suggested_target": None,
                "confidence": 1.0,
                "action": "skip",
                "inferred_type": "text",
                "inferred_options": None,
            }
            continue

        if target.startswith("_"):
            col_results[col] = {
                "source_column": col,
                "sample_values": samples[:3],
                "suggested_target": target,
                "confidence": 1.0,
                "action": "map",
                "inferred_type": "text",
                "inferred_options": None,
            }
            used_targets.add(target)
            continue

        if target not in used_targets:
            col_results[col] = {
                "source_column": col,
                "sample_values": samples[:3],
                "suggested_target": target,
                "confidence": 1.0,
                "action": "map",
                "inferred_type": target_fields.get(target, {}).get("type", "text"),
                "inferred_options": None,
            }
            used_targets.add(target)

    # ------------------------------------------------------------------
    # PASS 2: Remaining columns — fuzzy match then custom fallback
    # ------------------------------------------------------------------
    for col in columns:
        if col in col_results:
            continue
        samples = col_samples[col]

        # Fuzzy match against Clarion fields
        fuzzy_target, fuzzy_conf = fuzzy_match_field(col, target_fields)
        if fuzzy_target and fuzzy_target not in used_targets:
            col_results[col] = {
                "source_column": col,
                "sample_values": samples[:3],
                "suggested_target": fuzzy_target,
                "confidence": fuzzy_conf,
                "action": "map",
                "inferred_type": target_fields[fuzzy_target].get("type", "text"),
                "inferred_options": None,
            }
            used_targets.add(fuzzy_target)
            continue

        # No match — suggest as custom field
        field_type, options = infer_field_type([row.get(col, "") for row in sample_rows])
        col_results[col] = {
            "source_column": col,
            "sample_values": samples[:3],
            "suggested_target": None,
            "confidence": 0.0,
            "action": "custom",
            "inferred_type": field_type,
            "inferred_options": options,
        }

    # Return in original column order
    return [col_results[col] for col in columns if col in col_results]


def get_available_targets(object_type: str, custom_field_defs: List[dict] = None) -> List[dict]:
    """Return the list of available Clarion target fields for a given object type.

    Includes both native fields and any existing custom field definitions.
    """
    native = CLARION_FIELDS.get(object_type, {})
    targets = [
        {
            "field_name": name,
            "field_label": info["label"],
            "field_type": info["type"],
            "is_custom": False,
        }
        for name, info in native.items()
    ]

    if custom_field_defs:
        for d in custom_field_defs:
            targets.append({
                "field_name": d["field_name"],
                "field_label": d["field_label"],
                "field_type": d["field_type"],
                "is_custom": True,
            })

    return targets
