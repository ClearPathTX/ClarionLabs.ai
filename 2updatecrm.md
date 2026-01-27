# CRM Phase 2: Full Salesforce Parity Update

## Overview
This document outlines all fields and sections needed to achieve full feature parity with the Salesforce lead management system based on analysis of the CPTS Lead record type.

---

## Section 1: Lead Information

| Field | Type | Notes |
|-------|------|-------|
| Lead Owner | User Reference | Dropdown with user avatars |
| Closer | User Reference | Dropdown with user avatars |
| Create Date/Time | DateTime | Auto-populated on creation |
| Lead ID | String | Auto-generated (e.g., L-57931) |
| Call Note | Text (Multi-line) | Detailed call notes |
| Chat ID | String | Chat/conversation identifier |
| Last Activity Datetime | DateTime | Auto-updated on activity |
| Lead Status (Flag) | Enum | Visual color indicator (red/yellow/green) |
| User | User Reference | Additional user assignment |
| Opt-in to email communications | Boolean | Email consent checkbox |
| Lead Source | String | e.g., "Spark To Recovery GMB" |
| isForm | Boolean | Was this from a form submission |
| Referred By | String | Referral source |
| Lead Status | Enum | New, Contacted, Qualified, Admitted, Lost |
| Disposition | Enum | Call outcome/disposition |
| Facility | Lookup/String | Facility assignment |
| Admit Date | Date | Date of admission |
| Hotlist Note | Text | Priority lead notes |
| Alumni F/U Stage | Enum | Alumni follow-up stage |

---

## Section 2: Patient Information

| Field | Type | Notes |
|-------|------|-------|
| Caller is Patient | Boolean | Checkbox - is caller the patient |
| Name | String | Full name (first + last) |
| Gender | Enum | Male, Female, Other, Prefer not to say |
| DOB | Date | Date of birth |
| Age | Integer | Auto-calculated from DOB |
| Patient Phone Number | Phone | Primary contact number |
| Email | Email | Patient email address |
| Opt-in to email communications | Boolean | Patient-specific email consent |

---

## Section 3: Address Information

| Field | Type | Notes |
|-------|------|-------|
| Street Address | String | Street address line |
| City | String | City |
| State | String | State/Province |
| ZIP | String | Postal code |
| Country | String | Country (default: US) |
| Map Display | Generated | Embedded map showing location |

---

## Section 4: Emergency Contacts

### Emergency Contact 1
| Field | Type | Notes |
|-------|------|-------|
| EC 1 Name | String | Name with relationship (e.g., "Diane (daughter)") |
| EC 1 Phone | Phone | Contact phone |
| EC 1 Email | Email | Contact email |
| EC 1 Relationship | Enum | Family, Spouse, Friend, Other |

### Emergency Contact 2
| Field | Type | Notes |
|-------|------|-------|
| EC 2 Name | String | Name with relationship |
| EC 2 Phone | Phone | Contact phone |
| EC 2 Email | Email | Contact email |
| EC 2 Relationship | Enum | Family, Spouse, Friend, Other |

---

## Section 5: Insurance Information

| Field | Type | Notes |
|-------|------|-------|
| Verify TX Link | URL | Link to VerifyTX VOB |
| Insurance | String | Insurance company name (e.g., "Health Net") |
| Insurance Pick List | Enum | Standard insurance options |
| Policy Number | String | Insurance policy number |
| Group ID | String | Insurance group ID |
| Primary Subscriber | Enum | Self, Spouse, Parent, Other |
| Subscriber DOB | Date | Subscriber date of birth |
| Subscriber Employer | String | Employer name |
| SSN | String (Encrypted) | Social security (masked, sensitive) |
| Rate | Currency | Negotiated rate |

---

## Section 6: VOB (Verification of Benefits)

### Live VOB Checkboxes (Per Facility)
| Field | Type |
|-------|------|
| Live VOB - Maple Moon | Boolean |
| Live VOB - Momentous Recovery Group | Boolean |
| Live VOB - Quest2Recovery | Boolean |
| Live VOB - Spark To Recovery | Boolean |
| Live VOB - Simonds Recovery Centers | Boolean |
| Live VOB - Quest BH | Boolean |
| Live VOB - Forward Recovery | Boolean |
| Live VOB - New Beginnings | Boolean |
| Live VOB - Bright Mission Recovery | Boolean |
| Live VOB - Golden Road Recovery | Boolean |
| Live VOB - Nectar Recovery | Boolean |
| Live VOB - Pathways Recovery Center | Boolean |
| Live VOB - Wellness Haven Recovery | Boolean |
| Live VOB - Flagler Health & Wellness | Boolean |
| Live VOB - PRISM | Boolean |

### VOB Status Fields
| Field | Type | Notes |
|-------|------|-------|
| VOB Status | Enum | Pending, Approved, Denied, Not Verified |
| Assessment | Enum | Pending, Approved, Denied |

---

## Section 7: Financials

| Field | Type | Notes |
|-------|------|-------|
| Deductible | Currency | Total deductible amount |
| Ded Met | Currency | Deductible amount met |
| Ded Remaining | Currency | Remaining deductible |
| Co-Insurance | Percentage | Co-insurance percentage |
| Co-Pay | Currency | Co-pay amount |
| Out of Pocket | Currency | Max out-of-pocket |
| OOP Met | Currency | OOP amount met |
| OOP Remaining | Currency | Remaining OOP |
| Funds Collected | Currency | Funds already collected |
| Financial Notes | Text | Additional financial notes |

---

## Section 8: Travel Information

| Field | Type | Notes |
|-------|------|-------|
| Pick-Up / Drop-Off | Enum | Pick-Up, Drop-Off |
| Airport | String | Airport/Hospital name |
| Departure Date/Time | DateTime | Departure datetime |
| Arrival Date/Time | DateTime | Arrival datetime |
| Airline / Flight | String | Airline and flight info |
| Flight Route | String | Full route address |
| Appearance / Description | Text | Physical description for pickup |
| Travel Notes | Text | Additional travel notes |
| Amount for PN Flight | Currency | Flight cost for patient |

---

## Section 9: Flight Information (Detailed)

| Field | Type | Notes |
|-------|------|-------|
| Airline | String | Airline name |
| Flight Number | String | Flight number |
| Flight Confirmation Code | String | Booking confirmation |
| Arrival City State | String | Arrival location |
| Departure City State | String | Departure location |

---

## Section 10: Admit Alert

### Basic Info
| Field | Type | Notes |
|-------|------|-------|
| First Name Last Initial | String | Privacy-safe name (e.g., "Jerry H") |
| Projected Admit Date/Time | DateTime | Expected admission |
| Projected Discharge Plan | Enum | Full Continuum, Detox Only, Residential, PHP, IOP |
| Discussed Treatment Plan | Enum | Detox;Residential, PHP;IOP, etc. |
| How is Pt remaining insured? | Enum | Employer, COBRA, Marketplace, Medicaid |
| Needs FMLA/COBRA | Enum | Yes, No, N/A |
| Special Notes | Text | Important admission notes |

### Clinical Info
| Field | Type | Notes |
|-------|------|-------|
| Substance Usage | Enum | ETOH, Opioids, Benzos, Stimulants, Poly-substance |
| Prior Treatment | String | Prior treatment history |
| Medical Issues | Text | Medical conditions |
| Psych Issues | Text | Psychiatric conditions |
| Current Medications | Text | Current medications list |
| Current Legal Issues | String | Legal situation |

### Admit Alert Checkboxes (Per Facility)
| Field | Type |
|-------|------|
| Admit Alert - Maple Moon | Boolean |
| Admit Alert - Momentous Recovery Group | Boolean |
| Admit Alert - Quest2Recovery | Boolean |
| Admit Alert - Spark To Recovery | Boolean |
| Admit Alert - Simonds Recovery Centers | Boolean |
| Admit Alert - Quest BH | Boolean |
| Admit Alert - Forward Recovery | Boolean |
| Admit Alert - New Beginnings | Boolean |
| Admit Alert - Nectar Recovery | Boolean |
| Admit Alert - Pathways Recovery Center | Boolean |
| Admit Alert - Wellness Haven Recovery | Boolean |
| Admit Alert - Flagler Health & Wellness | Boolean |
| Admit Alert - PRISM | Boolean |
| Admit Alert - Golden Road Recovery | Boolean |
| Admit Alert - West Hollywood ATC | Boolean |
| Admit Alert - Mindfree Therapy Center | Boolean |
| Admit Alert - Bright Mission Recovery | Boolean |

---

## Section 11: Business Development

| Field | Type | Notes |
|-------|------|-------|
| Reason for Refer Out | Text | Why lead was referred out |
| Referred To | String | Where lead was referred |
| Facility Buckets | Multi-select | Facility categorization |
| Did Pt Admit? | Boolean | Final admission status |

---

## Section 12: Marketing Data

### UTM Parameters
| Field | Type | Notes |
|-------|------|-------|
| Phone | Phone | Marketing phone number |
| Conversion Time | DateTime | Timestamp of conversion |
| utm_source | String | Traffic source |
| utm_medium | String | Marketing medium |
| utm_campaign | String | Campaign name |
| campid | String | Campaign ID |
| adgid | String | Ad Group ID |
| utm_term | String | Search term |
| utm_content | String | Ad content variant |

### Click IDs
| Field | Type | Notes |
|-------|------|-------|
| GCLID | String | Google Click ID |
| GBRAID | String | Google App Attribution |
| WBRAID | String | Google Web-to-App Attribution |
| Facebook Lead ID | String | Meta Lead ID |
| Facebook Click ID | String | Meta Click ID |

### Call Tracking
| Field | Type | Notes |
|-------|------|-------|
| Missed Call | Boolean | Was call missed |
| Last Missed Call Date/Time | DateTime | Last missed call timestamp |
| Landing URL CTM | URL | Call tracking landing URL |
| Meta Chat URL | URL | Messenger chat URL |

---

## Section 13: Additional Information

| Field | Type | Notes |
|-------|------|-------|
| Call ID | String | CTM/Tracking Call ID |
| Patient Name | String | Display name |

---

## Section 14: System Information

| Field | Type | Notes |
|-------|------|-------|
| Created By | User Reference | User who created + timestamp |
| Last Modified By | User Reference | Last editor + timestamp |
| Company | String | Company name |
| Lead Record Type | Enum | CPTS Lead, etc. |
| Ad Campaign | String | Associated ad campaign |
| Ad Group | String | Associated ad group |

---

## Implementation Priority

### Phase 2A: High Priority (Core Fields)
1. **Patient Information** - Gender, DOB, Age, Caller is Patient
2. **Emergency Contacts** - Full EC1 and EC2 sections
3. **Insurance Information** - All insurance fields
4. **Financials** - Deductible, OOP, etc.
5. **VOB Checkboxes** - Per-facility VOB tracking

### Phase 2B: Medium Priority (Operations)
1. **Travel Information** - Full travel section
2. **Admit Alert** - Clinical info, facility alerts
3. **Business Development** - Referral tracking

### Phase 2C: Lower Priority (Marketing)
1. **Marketing Data** - Full UTM tracking
2. **Click IDs** - All attribution IDs
3. **System Information** - Audit fields

---

## Database Migration Estimate

### New Tables Needed
1. `crm_emergency_contacts` - Emergency contact info
2. `crm_insurance_details` - Insurance information
3. `crm_financials` - Financial details
4. `crm_travel_info` - Travel arrangements
5. `crm_admit_alerts` - Admission alert data
6. `crm_marketing_attribution` - UTM and click tracking

### Columns to Add to `crm_enhancement`
- ~50+ new columns across all sections
- OR use JSONB columns for flexible storage per section

---

## UI Components Needed

1. **LeadDetailPage.tsx** - Full Salesforce-style detail view with collapsible sections
2. **EmergencyContactsSection.tsx** - EC1/EC2 management
3. **InsuranceSection.tsx** - Insurance form with VOB checkboxes
4. **FinancialsSection.tsx** - Financial calculations
5. **TravelSection.tsx** - Travel planning
6. **AdmitAlertSection.tsx** - Clinical intake form
7. **MarketingDataSection.tsx** - Attribution display

---

## Notes from Screenshots

1. **Tabs at top**: Details, Activity, Chatter - suggests tabbed interface
2. **Edit icons (pencil)**: Inline editing for each field
3. **Collapsible sections**: Each section can expand/collapse
4. **User avatars**: Show user profile images next to assignments
5. **Link formatting**: Phone numbers, emails, URLs are clickable
6. **Map integration**: Address shows embedded map
7. **Checkbox grids**: VOB and Admit Alert have facility checkbox grids
8. **Currency formatting**: Financial fields show proper currency format
9. **Date/Time formatting**: Consistent datetime display
10. **Info icons**: Some fields have tooltip help icons
