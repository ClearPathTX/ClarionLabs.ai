# Dropped Columns Verification — Batches 1-3

- **8** columns still have CRM-side code/ORM references — these are BUGS we need to fix.
- **1** columns have CRM-side refs to investigate.
- **34** columns have zero CRM-side refs — clean drop.

PowerDialer-side refs are expected and tolerated for the ec1_/ec2_ family (PowerDialerLead has its own ec1_*/ec2_* columns).

## BUGS — CRM-side references remain (must fix) (8)

### `ec1_name`
- In CrmLead ORM: **True**
- CRM-side refs: 9, PowerDialer-side refs: 3
- Still declared on CrmLead ORM
- 9 CRM-side refs remain
- **Pydantic schemas (CRM)** (2 refs):
  - `172:    ec1_name: Optional[str] = None`
  - `418:    ec1_name: Optional[str] = None`
- **Services** (1 refs):
  - `app/services/audit_service.py:38:    "ec1_name", "ec2_name", "subscriber_first_name", "subscriber_last_name",`
- **Routes** (2 refs):
  - `app/routes/crm/schemas.py:172:    ec1_name: Optional[str] = None`
  - `app/routes/crm/schemas.py:418:    ec1_name: Optional[str] = None`
- **Frontend UI (CRM)** (4 refs):
  - `Front_End_UI/clearpath-ui/src/components/crm/DetailSections.tsx:247:    <DetailField label="EC - Name" value={lead.ec1_name} fieldKey="ec1_name" onSave={onSave} />`
  - `Front_End_UI/clearpath-ui/src/pages/LeadDetailSalesforce.tsx:762:                  <EditableField label="Name" value={lead.ec1_name} fieldKey="ec1_name" onSave={handleFieldSave} />`
  - `Front_End_UI/clearpath-ui/src/services/crmApi.ts:297:  ec1_name: string | null`
  - `Front_End_UI/clearpath-ui/src/services/crmApi.ts:868:  ec1_name?: string`

### `ec1_phone`
- In CrmLead ORM: **True**
- CRM-side refs: 9, PowerDialer-side refs: 3
- Still declared on CrmLead ORM
- 9 CRM-side refs remain
- **Pydantic schemas (CRM)** (2 refs):
  - `173:    ec1_phone: Optional[str] = None`
  - `419:    ec1_phone: Optional[str] = None`
- **Services** (1 refs):
  - `app/services/audit_service.py:35:    "ec1_phone", "ec2_phone", "facility_phone", "subscriber_phone",`
- **Routes** (2 refs):
  - `app/routes/crm/schemas.py:173:    ec1_phone: Optional[str] = None`
  - `app/routes/crm/schemas.py:419:    ec1_phone: Optional[str] = None`
- **Frontend UI (CRM)** (4 refs):
  - `Front_End_UI/clearpath-ui/src/components/crm/DetailSections.tsx:251:    <DetailField label="EC - Phone" value={lead.ec1_phone} fieldKey="ec1_phone" onSave={onSave} />`
  - `Front_End_UI/clearpath-ui/src/pages/LeadDetailSalesforce.tsx:763:                  <EditableField label="Phone" value={lead.ec1_phone} fieldKey="ec1_phone" onSave={handleFieldSave} type="phone" />`
  - `Front_End_UI/clearpath-ui/src/services/crmApi.ts:298:  ec1_phone: string | null`
  - `Front_End_UI/clearpath-ui/src/services/crmApi.ts:869:  ec1_phone?: string`

### `ec1_email`
- In CrmLead ORM: **True**
- CRM-side refs: 10, PowerDialer-side refs: 3
- Still declared on CrmLead ORM
- 10 CRM-side refs remain
- **Pydantic schemas (CRM)** (2 refs):
  - `174:    ec1_email: Optional[str] = None`
  - `420:    ec1_email: Optional[str] = None`
- **Services** (1 refs):
  - `app/services/audit_service.py:36:    "email", "contact_email", "ec1_email", "ec2_email", "subscriber_email",`
- **Routes** (3 refs):
  - `app/routes/crm/leads.py:1645:                    for ec_attr in ('ec1_email', 'ec2_email'):`
  - `app/routes/crm/schemas.py:174:    ec1_email: Optional[str] = None`
  - `app/routes/crm/schemas.py:420:    ec1_email: Optional[str] = None`
- **Frontend UI (CRM)** (4 refs):
  - `Front_End_UI/clearpath-ui/src/components/crm/DetailSections.tsx:253:    <DetailField label="EC - Email" value={lead.ec1_email} fieldKey="ec1_email" onSave={onSave} />`
  - `Front_End_UI/clearpath-ui/src/pages/LeadDetailSalesforce.tsx:764:                  <EditableField label="Email" value={lead.ec1_email} fieldKey="ec1_email" onSave={handleFieldSave} type="email" />`
  - `Front_End_UI/clearpath-ui/src/services/crmApi.ts:299:  ec1_email: string | null`
  - `Front_End_UI/clearpath-ui/src/services/crmApi.ts:870:  ec1_email?: string`

### `ec1_relationship`
- In CrmLead ORM: **True**
- CRM-side refs: 8, PowerDialer-side refs: 3
- Still declared on CrmLead ORM
- 8 CRM-side refs remain
- **Pydantic schemas (CRM)** (2 refs):
  - `175:    ec1_relationship: Optional[str] = None`
  - `421:    ec1_relationship: Optional[str] = None`
- **Routes** (2 refs):
  - `app/routes/crm/schemas.py:175:    ec1_relationship: Optional[str] = None`
  - `app/routes/crm/schemas.py:421:    ec1_relationship: Optional[str] = None`
- **Frontend UI (CRM)** (4 refs):
  - `Front_End_UI/clearpath-ui/src/components/crm/DetailSections.tsx:249:    <DetailField label="EC Relationship" value={lead.ec1_relationship} fieldKey="ec1_relationship" onSave={onSave} />`
  - `Front_End_UI/clearpath-ui/src/pages/LeadDetailSalesforce.tsx:765:                  <EditableField label="Relationship" value={lead.ec1_relationship} fieldKey="ec1_relationship" onSave={handleFieldSave} type="select" options={RELATIONSHIP_OPTIONS} />`
  - `Front_End_UI/clearpath-ui/src/services/crmApi.ts:300:  ec1_relationship: string | null`
  - `Front_End_UI/clearpath-ui/src/services/crmApi.ts:871:  ec1_relationship?: string`

### `ec2_name`
- In CrmLead ORM: **True**
- CRM-side refs: 9, PowerDialer-side refs: 3
- Still declared on CrmLead ORM
- 9 CRM-side refs remain
- **Pydantic schemas (CRM)** (2 refs):
  - `176:    ec2_name: Optional[str] = None`
  - `422:    ec2_name: Optional[str] = None`
- **Services** (1 refs):
  - `app/services/audit_service.py:38:    "ec1_name", "ec2_name", "subscriber_first_name", "subscriber_last_name",`
- **Routes** (2 refs):
  - `app/routes/crm/schemas.py:176:    ec2_name: Optional[str] = None`
  - `app/routes/crm/schemas.py:422:    ec2_name: Optional[str] = None`
- **Frontend UI (CRM)** (4 refs):
  - `Front_End_UI/clearpath-ui/src/components/crm/DetailSections.tsx:248:    <DetailField label="EC2 - Name" value={lead.ec2_name} fieldKey="ec2_name" onSave={onSave} />`
  - `Front_End_UI/clearpath-ui/src/pages/LeadDetailSalesforce.tsx:769:                  <EditableField label="Name" value={lead.ec2_name} fieldKey="ec2_name" onSave={handleFieldSave} />`
  - `Front_End_UI/clearpath-ui/src/services/crmApi.ts:301:  ec2_name: string | null`
  - `Front_End_UI/clearpath-ui/src/services/crmApi.ts:872:  ec2_name?: string`

### `ec2_phone`
- In CrmLead ORM: **True**
- CRM-side refs: 9, PowerDialer-side refs: 3
- Still declared on CrmLead ORM
- 9 CRM-side refs remain
- **Pydantic schemas (CRM)** (2 refs):
  - `177:    ec2_phone: Optional[str] = None`
  - `423:    ec2_phone: Optional[str] = None`
- **Services** (1 refs):
  - `app/services/audit_service.py:35:    "ec1_phone", "ec2_phone", "facility_phone", "subscriber_phone",`
- **Routes** (2 refs):
  - `app/routes/crm/schemas.py:177:    ec2_phone: Optional[str] = None`
  - `app/routes/crm/schemas.py:423:    ec2_phone: Optional[str] = None`
- **Frontend UI (CRM)** (4 refs):
  - `Front_End_UI/clearpath-ui/src/components/crm/DetailSections.tsx:252:    <DetailField label="EC2 Phone" value={lead.ec2_phone} fieldKey="ec2_phone" onSave={onSave} />`
  - `Front_End_UI/clearpath-ui/src/pages/LeadDetailSalesforce.tsx:770:                  <EditableField label="Phone" value={lead.ec2_phone} fieldKey="ec2_phone" onSave={handleFieldSave} type="phone" />`
  - `Front_End_UI/clearpath-ui/src/services/crmApi.ts:302:  ec2_phone: string | null`
  - `Front_End_UI/clearpath-ui/src/services/crmApi.ts:873:  ec2_phone?: string`

### `ec2_email`
- In CrmLead ORM: **True**
- CRM-side refs: 10, PowerDialer-side refs: 3
- Still declared on CrmLead ORM
- 10 CRM-side refs remain
- **Pydantic schemas (CRM)** (2 refs):
  - `178:    ec2_email: Optional[str] = None`
  - `424:    ec2_email: Optional[str] = None`
- **Services** (1 refs):
  - `app/services/audit_service.py:36:    "email", "contact_email", "ec1_email", "ec2_email", "subscriber_email",`
- **Routes** (3 refs):
  - `app/routes/crm/leads.py:1645:                    for ec_attr in ('ec1_email', 'ec2_email'):`
  - `app/routes/crm/schemas.py:178:    ec2_email: Optional[str] = None`
  - `app/routes/crm/schemas.py:424:    ec2_email: Optional[str] = None`
- **Frontend UI (CRM)** (4 refs):
  - `Front_End_UI/clearpath-ui/src/components/crm/DetailSections.tsx:254:    <DetailField label="EC2 Email" value={lead.ec2_email} fieldKey="ec2_email" onSave={onSave} />`
  - `Front_End_UI/clearpath-ui/src/pages/LeadDetailSalesforce.tsx:771:                  <EditableField label="Email" value={lead.ec2_email} fieldKey="ec2_email" onSave={handleFieldSave} type="email" />`
  - `Front_End_UI/clearpath-ui/src/services/crmApi.ts:303:  ec2_email: string | null`
  - `Front_End_UI/clearpath-ui/src/services/crmApi.ts:874:  ec2_email?: string`

### `ec2_relationship`
- In CrmLead ORM: **True**
- CRM-side refs: 8, PowerDialer-side refs: 3
- Still declared on CrmLead ORM
- 8 CRM-side refs remain
- **Pydantic schemas (CRM)** (2 refs):
  - `179:    ec2_relationship: Optional[str] = None`
  - `425:    ec2_relationship: Optional[str] = None`
- **Routes** (2 refs):
  - `app/routes/crm/schemas.py:179:    ec2_relationship: Optional[str] = None`
  - `app/routes/crm/schemas.py:425:    ec2_relationship: Optional[str] = None`
- **Frontend UI (CRM)** (4 refs):
  - `Front_End_UI/clearpath-ui/src/components/crm/DetailSections.tsx:250:    <DetailField label="EC2 Relationship" value={lead.ec2_relationship} fieldKey="ec2_relationship" onSave={onSave} />`
  - `Front_End_UI/clearpath-ui/src/pages/LeadDetailSalesforce.tsx:772:                  <EditableField label="Relationship" value={lead.ec2_relationship} fieldKey="ec2_relationship" onSave={handleFieldSave} type="select" options={RELATIONSHIP_OPTIONS} />`
  - `Front_End_UI/clearpath-ui/src/services/crmApi.ts:304:  ec2_relationship: string | null`
  - `Front_End_UI/clearpath-ui/src/services/crmApi.ts:875:  ec2_relationship?: string`

## CHECK — non-zero CRM-side refs (investigate) (1)

### `subscriber_ssn_encrypted`
- In CrmLead ORM: **False**
- CRM-side refs: 1, PowerDialer-side refs: 0
- 1 CRM-side refs remain
- **Services** (1 refs):
  - `app/services/audit_service.py:41:    "ssn_last_four", "subscriber_ssn_encrypted",`

## OK — clean drop (34)

### `live_vob_bright_mission`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `live_vob_flagler`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `live_vob_forward_recovery`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `live_vob_golden_road`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `live_vob_maple_moon`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `live_vob_momentous`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `live_vob_nectar`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `live_vob_new_beginnings`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `live_vob_pathways`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `live_vob_prism`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `live_vob_quest2recovery`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `live_vob_quest_bh`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `live_vob_simonds`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `live_vob_spark_to_recovery`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `live_vob_wellness_haven`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `admit_alert_bright_mission`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `admit_alert_flagler`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `admit_alert_forward_recovery`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `admit_alert_golden_road`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `admit_alert_maple_moon`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `admit_alert_mindfree`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `admit_alert_momentous`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `admit_alert_nectar`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `admit_alert_new_beginnings`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `admit_alert_pathways`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `admit_alert_prism`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `admit_alert_quest2recovery`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `admit_alert_quest_bh`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `admit_alert_simonds`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `admit_alert_spark_to_recovery`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `admit_alert_wellness_haven`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `admit_alert_west_hollywood`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 1
- 1 PowerDialer-side refs (expected for ec1/ec2)

### `ec1_email_opt_in`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 0

### `ec2_email_opt_in`
- In CrmLead ORM: **False**
- CRM-side refs: 0, PowerDialer-side refs: 0
