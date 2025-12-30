# ClearPath CRM Application - Implementation Plan

## 📊 Overview

Build a comprehensive CRM system integrated into the Command Center to manage leads, track calls, and optimize campaign ROI.

### Available Data:
- **303 Leads** with status tracking, VOB verification, admission tracking
- **502 Calls** with transcripts, outcomes, demographics, duration
- **Campaign Attribution** via GCLID linking leads to ads/campaigns
- **Call Demographics** (age, gender, location)

---

## 🎯 Core Features

### 1. **Lead Management Dashboard**

**Features:**
- Searchable/filterable lead list
- Lead status pipeline view (New → Contacted → VOB → Qualified → Admitted)
- Bulk actions (assign, update status, tag)
- Quick stats: total leads, conversion rate, VOB rate, admission rate
- Export to CSV

**Filters:**
- Status (all statuses from data)
- VOB verification status (verified/not verified)
- Admission status (admitted/not admitted)
- Date range (lead created date)
- Campaign/source
- Lead source

**Columns:**
- Lead ID
- Contact info (from call data if linked)
- Status
- Source/Campaign
- Created date
- VOB status
- Admitted status
- Last activity
- Assigned to (future)

### 2. **Individual Lead Detail View**

**Sections:**

#### A. Lead Summary Card
- Lead ID, status, created date
- Quick actions: Update status, Add note, Call, Email
- Campaign attribution (campaign name, ad group)
- Lead source
- GCLID for tracking

#### B. Timeline/Activity Feed
- All interactions chronologically
- Call logs with outcomes
- Status changes
- Notes added
- VOB verification events
- Admission events

#### C. Call History
- List of all calls for this lead (linked via GCLID or phone)
- Call date/time
- Duration
- Outcome
- Transcript preview (expandable)
- Caller demographics (age, gender, location)

#### D. Campaign Attribution
- Which campaign/ad group generated this lead
- Cost data (if available from Google Ads)
- Keyword that triggered the ad
- Landing page

#### E. VOB & Admission Tracking
- VOB status
- VOB verification date
- Admission status
- Rate/pricing info
- Insurance status

#### F. Notes & Tasks
- Add/view notes
- Create follow-up tasks
- @ mentions for team members (future)

### 3. **Lead Status Workflow**

**Status Pipeline:**
```
New Lead → Contacted → VOB Pending → VOB Verified → Qualified → Admitted
         ↓
    Unqualified/Lost (with reason)
```

**Actions per status:**
- **New Lead**: Assign to rep, initiate contact
- **Contacted**: Log call outcome, schedule follow-up
- **VOB Pending**: Submit VOB request
- **VOB Verified**: Review rates, present options
- **Qualified**: Schedule intake
- **Admitted**: Complete admission paperwork

### 4. **Call Center Integration**

**Features:**
- View all calls in chronological order
- Filter by outcome, date, duration
- Read call transcripts
- Link calls to leads (via GCLID matching)
- Call outcome analytics
- Average call duration by outcome
- Sentiment analysis (future - use transcripts with AI)

**Call Outcomes Available:**
(From your data - we'll discover these when connected)

### 5. **Campaign ROI by Lead Quality**

**Metrics:**
- Cost per lead (from Google Ads data)
- Lead-to-VOB conversion rate by campaign
- Lead-to-admission conversion rate
- Revenue per lead (if available)
- ROI by campaign
- Quality score by source

**Views:**
- Campaign comparison table
- Trend charts over time
- Funnel visualization (impressions → clicks → leads → VOB → admitted)

### 6. **Analytics Dashboard**

**Widgets:**
- Total leads (with trend)
- Conversion funnel
- Lead sources breakdown (pie chart)
- Leads by status (bar chart)
- VOB verification rate
- Admission rate
- Average time to VOB
- Average time to admission
- Top performing campaigns
- Call volume over time
- Call outcome distribution

---

## 🔧 Technical Implementation

### Backend (FastAPI)

#### New API Routes (`app/routes/crm_api.py`):

```python
# Lead Management
GET    /crm/leads                  # List leads with filters
GET    /crm/leads/{lead_id}        # Get lead details
POST   /crm/leads                  # Create new lead (manual entry)
PUT    /crm/leads/{lead_id}        # Update lead
DELETE /crm/leads/{lead_id}        # Delete lead
PATCH  /crm/leads/{lead_id}/status # Update lead status

# Lead Activities
GET    /crm/leads/{lead_id}/timeline      # Get activity timeline
POST   /crm/leads/{lead_id}/notes         # Add note
GET    /crm/leads/{lead_id}/calls         # Get call history
POST   /crm/leads/{lead_id}/tasks         # Create task

# Call Management
GET    /crm/calls                  # List all calls
GET    /crm/calls/{call_id}        # Get call details
PUT    /crm/calls/{call_id}        # Update call (add notes, outcome)

# Analytics
GET    /crm/analytics/overview     # Dashboard metrics
GET    /crm/analytics/funnel       # Conversion funnel
GET    /crm/analytics/campaigns    # Campaign performance
GET    /crm/analytics/sources      # Lead source breakdown

# Export
GET    /crm/export/leads           # Export leads to CSV
GET    /crm/export/calls           # Export calls to CSV
```

#### New Database Models:

```python
# Existing: CRMEnhancement, CallLevelData

# New models needed:
class LeadNote(Base):
    """Notes added to leads"""
    id, lead_id, user_id, note, created_at

class LeadActivity(Base):
    """Activity log for leads"""
    id, lead_id, activity_type, description, user_id, created_at

class LeadTask(Base):
    """Tasks/follow-ups for leads"""
    id, lead_id, title, description, due_date, status, assigned_to, created_by

class LeadAssignment(Base):
    """Track which user is assigned to which lead"""
    lead_id, user_id, assigned_at
```

### Frontend (React + TypeScript)

#### New Pages:

1. **`src/pages/CRM.tsx`** - Main CRM dashboard
   - Lead list with filters
   - Quick stats
   - Search bar

2. **`src/pages/LeadDetail.tsx`** - Individual lead view
   - All sections listed above
   - Tabbed interface

3. **`src/pages/Calls.tsx`** - Call center view
   - Call list
   - Call detail modal
   - Transcript viewer

#### New Components:

```
src/components/crm/
  ├── LeadList.tsx           # Lead table with sorting/filtering
  ├── LeadCard.tsx           # Lead summary card
  ├── LeadTimeline.tsx       # Activity timeline
  ├── CallHistory.tsx        # Call list for a lead
  ├── CallTranscript.tsx     # Transcript viewer
  ├── LeadNotes.tsx          # Notes section
  ├── LeadStatusBadge.tsx    # Status indicator
  ├── LeadFilters.tsx        # Filter sidebar
  ├── CampaignAttribution.tsx # Campaign info card
  ├── VOBTracker.tsx         # VOB status tracker
  ├── LeadMetrics.tsx        # Quick stats widgets
  └── FunnelChart.tsx        # Conversion funnel viz
```

#### New Services:

```typescript
src/services/crmApi.ts
  - getLeads(filters)
  - getLeadById(id)
  - updateLead(id, data)
  - updateLeadStatus(id, status)
  - addLeadNote(id, note)
  - getLeadTimeline(id)
  - getLeadCalls(id)
  - getCalls(filters)
  - getCallById(id)
  - getCRMAnalytics()
  - exportLeads(filters)
```

---

## 📱 UI/UX Design

### Layout:

```
┌─────────────────────────────────────────────────────────┐
│  Header: CRM | Search | + New Lead | User Profile       │
├───────────┬─────────────────────────────────────────────┤
│           │  📊 Quick Stats                             │
│ Filters   │  ┌───────┬───────┬───────┬───────┐         │
│           │  │ Total │  VOB  │Admit. │Conver.│         │
│ Status:   │  │  303  │  87%  │  42%  │  12%  │         │
│ ☑ All     │  └───────┴───────┴───────┴───────┘         │
│ ☐ New     │                                             │
│ ☐ Contact │  📋 Leads                                   │
│ ☐ VOB     │  ┌──────────────────────────────────────┐  │
│           │  │ID    │Name   │Status  │Source│Date  │  │
│ VOB:      │  ├──────────────────────────────────────┤  │
│ ☐ All     │  │L-001 │John D │VOB Pend│Camp A│11/13│→ │
│ ☐ Pending │  │L-002 │Jane S │New     │Camp B│11/12│→ │
│ ☐ Verified│  └──────────────────────────────────────┘  │
│           │                                             │
│ Date:     │  Pagination: ← 1 2 3 ... 20 →              │
│ [Last 30]▼│                                             │
└───────────┴─────────────────────────────────────────────┘
```

### Lead Detail:

```
┌─────────────────────────────────────────────────────────┐
│ ← Back to Leads    Lead L-52927                        │
├─────────────────────────────────────────────────────────┤
│ 📝 Lead Summary                  🏷️ Status: New Lead    │
│ Source: Wellness Haven - Google Ads                     │
│ Campaign: Wellness Haven | Leads-Search - CPTS         │
│ Created: Nov 13, 2025                                   │
│ [Update Status] [Add Note] [Call] [Email]              │
├─────────────────────────────────────────────────────────┤
│ Tabs: [Timeline] [Calls] [Campaign] [VOB] [Notes]      │
├─────────────────────────────────────────────────────────┤
│ 📅 Timeline:                                            │
│ ┌───────────────────────────────────────────────────┐   │
│ │ 📞 11/13 10:30 AM - Call received (5m 23s)        │   │
│ │    Outcome: Interested in treatment options       │   │
│ │                                                    │   │
│ │ ✏️  11/13 09:15 AM - Lead created                  │   │
│ │    Source: Google Ads - Wellness Haven            │   │
│ └───────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────┘
```

---

## 🚀 Implementation Phases

### Phase 1: Foundation (Week 1)
- ✅ Database schema review (existing tables are good!)
- Create CRM API routes
- Build basic lead list view
- Implement lead detail page
- Add filtering and search

### Phase 2: Core Features (Week 2)
- Lead status workflow
- Timeline/activity feed
- Call history integration
- Notes functionality
- Campaign attribution display

### Phase 3: Analytics (Week 3)
- Dashboard metrics
- Conversion funnel
- Campaign ROI analysis
- Charts and visualizations
- Export functionality

### Phase 4: Advanced Features (Week 4)
- Task management
- Team assignments
- Email notifications
- Lead scoring
- Automated workflows

---

## 🎨 Design System

**Colors:**
- Lead statuses: Color-coded badges
  - New: Blue
  - Contacted: Purple
  - VOB Pending: Yellow
  - VOB Verified: Green
  - Qualified: Teal
  - Admitted: Dark Green
  - Unqualified: Red

**Icons:**
- 👤 Lead
- 📞 Call
- ✉️ Email
- 📝 Note
- ✅ Task
- 📊 Campaign
- 💰 Revenue

---

## 📈 Success Metrics

After implementation, track:
- Time to first contact (lead → first call)
- Lead response rate
- VOB conversion rate
- Admission conversion rate
- Cost per admitted patient
- Revenue per lead source
- User adoption rate
- Data accuracy

---

## 🔐 Security & Permissions

**User Roles:**
- **Admin**: Full access to all leads and data
- **Manager**: Access to team leads, reporting
- **Rep**: Access to assigned leads only
- **Viewer**: Read-only access

**Data Protection:**
- PHI compliance considerations
- Audit logging for all changes
- Role-based access control
- Secure API endpoints

---

## 📝 Next Steps

1. Review this plan
2. Prioritize features
3. Start with Phase 1 implementation
4. Iterate based on user feedback

**Ready to start building?** Let me know which phase to begin with!
