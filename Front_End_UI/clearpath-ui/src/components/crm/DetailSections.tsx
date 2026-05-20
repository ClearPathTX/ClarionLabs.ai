/**
 * Modular detail page sections — reusable building blocks for OpportunityDetail.
 *
 * Each section is a self-contained component that renders a collapsible card
 * with a grid of editable fields. This replaces the monolithic 2,700-line
 * OpportunityDetail and the 81K-line LeadDetailSalesforce with composable pieces.
 */
import React, { useState } from 'react'
import {
  ChevronRight, ChevronDown, Edit,
  Info, HeartPulse, Phone, ShieldCheck, DollarSign, Plane,
  BadgeCheck, MapPin,
  ExternalLink,
} from 'lucide-react'
import type { LeadDetail } from '../../services/crmApi'

// ---------------------------------------------------------------------------
// Section wrapper
// ---------------------------------------------------------------------------
const ACCENTS: Record<string, { border: string; icon: string; bg: string }> = {
  cyan:    { border: 'border-l-(--accent)',   icon: 'text-(--accent)',   bg: 'bg-(--accent-soft)' },
  emerald: { border: 'border-l-(--ok)',       icon: 'text-(--ok)',       bg: 'bg-(--ok-soft)' },
  amber:   { border: 'border-l-(--warn)',     icon: 'text-(--warn)',     bg: 'bg-(--warn-soft)' },
  rose:    { border: 'border-l-(--accent-2)', icon: 'text-(--accent-2)', bg: 'bg-(--accent-2-soft)' },
  purple:  { border: 'border-l-(--accent-2)', icon: 'text-(--accent-2)', bg: 'bg-(--accent-2-soft)' },
  slate:   { border: 'border-l-(--ink-mute)', icon: 'text-(--ink-soft)', bg: 'bg-(--surface-2)' },
}

export const DetailSection: React.FC<{
  icon: React.ComponentType<any>
  title: string
  accent?: string
  defaultOpen?: boolean
  badge?: string | number
  actions?: React.ReactNode
  children: React.ReactNode
}> = ({ icon: Icon, title, accent = 'cyan', defaultOpen = true, badge, actions, children }) => {
  const [open, setOpen] = useState(defaultOpen)
  const a = ACCENTS[accent] || ACCENTS.cyan

  return (
    <div className={`rounded-xl border border-(--hairline) bg-(--surface) overflow-hidden mb-4 border-l-[3px] ${a.border}`}>
      <button
        onClick={() => setOpen(!open)}
        className={`w-full flex items-center gap-2 px-4 py-2.5 border-b border-(--hairline) hover:bg-(--surface-2) transition-colors ${!open ? 'bg-(--surface-2)' : a.bg}`}
      >
        {open ? (
          <ChevronDown className={`w-3.5 h-3.5 ${a.icon}`} />
        ) : (
          <ChevronRight className="w-3.5 h-3.5 text-(--ink-mute)" />
        )}
        <Icon className={`w-3.5 h-3.5 ${a.icon}`} />
        <span className="text-xs font-semibold text-(--ink) uppercase tracking-wide flex-1 text-left">{title}</span>
        {badge != null && (
          <span className="text-[10px] text-(--ink-soft) bg-(--surface-3) px-2 py-0.5 rounded-full">{badge}</span>
        )}
        {actions && <div onClick={e => e.stopPropagation()}>{actions}</div>}
      </button>
      {open && <div className="grid grid-cols-1 md:grid-cols-2">{children}</div>}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Field component (inline-editable)
// ---------------------------------------------------------------------------
const BoolBadge: React.FC<{ value: React.ReactNode }> = ({ value }) => {
  const str = String(value).toLowerCase()
  if (str === 'yes' || str === 'true') {
    return <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold bg-(--ok-soft) text-(--ok) border border-(--ok-line)">Yes</span>
  }
  if (str === 'no' || str === 'false') {
    return <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold bg-(--surface-2) text-(--ink-soft) border border-(--hairline-2)">No</span>
  }
  return <span className="text-(--ink-mute)">&mdash;</span>
}

export const DetailField: React.FC<{
  label: string
  value: React.ReactNode
  editable?: boolean
  fieldKey?: string
  fieldType?: 'text' | 'textarea' | 'number' | 'date' | 'boolean' | 'select'
  prefix?: string
  suffix?: string
  options?: { value: string; label: string }[]
  onSave?: (key: string, value: any) => Promise<void>
  span2?: boolean
}> = ({ label, value, editable = true, fieldKey, fieldType = 'text', prefix, suffix, options, onSave, span2 }) => {
  const canEdit = editable && !!fieldKey && !!onSave
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState('')
  const [saving, setSaving] = useState(false)

  const rawValue = (() => {
    if (value == null) return ''
    let s = String(value)
    if (prefix && s.startsWith(prefix)) s = s.slice(prefix.length)
    if (suffix && s.endsWith(suffix)) s = s.slice(0, -suffix.length)
    return s
  })()

  const start = () => { setDraft(rawValue); setEditing(true) }
  const cancel = () => setEditing(false)
  const save = async () => {
    if (!fieldKey || !onSave) return
    setSaving(true)
    try {
      let typed: any = draft
      if (fieldType === 'number') typed = draft === '' ? null : Number(draft)
      if (fieldType === 'boolean') typed = draft === 'true'
      if (fieldType === 'select') typed = draft || null
      await onSave(fieldKey, typed)
      setEditing(false)
    } finally {
      setSaving(false)
    }
  }

  const renderDisplay = () => {
    if (fieldType === 'boolean') return <BoolBadge value={value} />
    if (value == null || value === '' || value === undefined) return <span className="text-(--ink-mute)">&mdash;</span>
    return <span className="text-sm text-(--ink)">{value}</span>
  }

  return (
    <div className={`group flex items-start justify-between gap-3 px-4 py-2.5 border-b border-(--hairline) hover:bg-(--surface-2) transition-colors ${span2 || fieldType === 'textarea' ? 'md:col-span-2' : ''}`}>
      <div className="min-w-0 flex-1">
        <p className="text-[11px] uppercase tracking-wider text-(--ink-mute) mb-0.5">{label}</p>
        {editing ? (
          <div className="flex items-center gap-2 mt-1">
            {fieldType === 'textarea' ? (
              <textarea
                autoFocus
                value={draft}
                onChange={e => setDraft(e.target.value)}
                rows={3}
                className="flex-1 px-2 py-1.5 rounded-md bg-(--surface-2) border border-(--accent-line) text-(--ink) text-sm focus:outline-none focus:border-(--accent) focus:ring-1 focus:ring-(--accent-soft) resize-none"
              />
            ) : fieldType === 'boolean' ? (
              <select autoFocus value={draft} onChange={e => setDraft(e.target.value)} className="flex-1 px-2 py-1 rounded-md bg-(--surface-2) border border-(--accent-line) text-(--ink) text-sm focus:outline-none focus:border-(--accent)">
                <option value="">&mdash;</option>
                <option value="true">Yes</option>
                <option value="false">No</option>
              </select>
            ) : fieldType === 'select' && options ? (
              <select autoFocus value={draft} onChange={e => setDraft(e.target.value)} className="flex-1 px-2 py-1 rounded-md bg-(--surface-2) border border-(--accent-line) text-(--ink) text-sm focus:outline-none focus:border-(--accent)">
                <option value="">&mdash;</option>
                {options.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
              </select>
            ) : (
              <div className="flex-1 relative">
                {prefix && <span className="absolute left-2 top-1/2 -translate-y-1/2 text-(--ink-mute) text-sm pointer-events-none">{prefix}</span>}
                <input
                  autoFocus
                  type={fieldType === 'number' ? 'number' : fieldType === 'date' ? 'date' : 'text'}
                  value={draft}
                  onChange={e => setDraft(e.target.value)}
                  onKeyDown={e => { if (e.key === 'Enter') save(); if (e.key === 'Escape') cancel() }}
                  className={`w-full py-1 rounded-md bg-(--surface-2) border border-(--accent-line) text-(--ink) text-sm focus:outline-none focus:border-(--accent) focus:ring-1 focus:ring-(--accent-soft) ${prefix ? 'pl-5 pr-2' : 'px-2'}`}
                />
                {suffix && <span className="absolute right-2 top-1/2 -translate-y-1/2 text-(--ink-mute) text-sm pointer-events-none">{suffix}</span>}
              </div>
            )}
            <button onClick={save} disabled={saving} className="px-2.5 py-1 rounded-md bg-(--accent) text-(--accent-ink) text-xs font-medium hover:brightness-110 disabled:opacity-40 transition-colors">
              {saving ? '\u2026' : 'Save'}
            </button>
            <button onClick={cancel} className="px-2 py-1 rounded-md text-xs text-(--ink-soft) hover:text-(--ink) hover:bg-(--surface-3) transition-colors">
              Cancel
            </button>
          </div>
        ) : (
          <div className="truncate">{renderDisplay()}</div>
        )}
      </div>
      {canEdit && !editing && (
        <button onClick={start} className="opacity-0 group-hover:opacity-100 transition-opacity text-(--ink-mute) hover:text-(--accent) shrink-0 mt-4">
          <Edit className="w-3.5 h-3.5" />
        </button>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Pre-built section configurations
// ---------------------------------------------------------------------------

interface SectionConfig {
  lead: LeadDetail
  onSave: (key: string, value: any) => Promise<void>
  teamMemberOptions?: { value: string; label: string }[]
  resolveUserName?: (userId: number | null | undefined) => string
}

export const DetailsSection: React.FC<SectionConfig & {
  currentStage?: string
  stageOptions?: { value: string; label: string }[]
  dispositionOptions?: { value: string; label: string }[]
  statusFlagOptions?: { value: string; label: string }[]
}> = ({ lead, onSave, teamMemberOptions = [], resolveUserName, currentStage, stageOptions, dispositionOptions, statusFlagOptions }) => (
  <DetailSection icon={Info} title="Details">
    <DetailField label="Account Name" value={lead.facility_name} fieldKey="facility_name" onSave={onSave} />
    <DetailField label="Prospect Source" value={lead.lead_source} fieldKey="lead_source" onSave={onSave} />
    <DetailField label="Opportunity Owner" value={resolveUserName?.(lead.lead_owner_user_id ?? lead.assigned_to_user_id) ?? '\u2014'} fieldKey="lead_owner_user_id" fieldType="select" options={teamMemberOptions} onSave={onSave} />
    <DetailField label="Inbound Referral" value={lead.referred_by} fieldKey="referred_by" onSave={onSave} />
    <DetailField label="Referral Source" value={lead.referral_source} fieldKey="referral_source" onSave={onSave} />
    <DetailField label="How Did You Hear" value={lead.how_did_you_hear} fieldKey="how_did_you_hear" onSave={onSave} />
    <DetailField label="Prospect Status Flag" value={lead.lead_status_flag} fieldKey="lead_status_flag" fieldType="select" options={statusFlagOptions} onSave={onSave} />
    <DetailField label="Stage" value={currentStage} fieldKey="status" fieldType="select" options={stageOptions} onSave={onSave} />
    <DetailField label="Disposition" value={lead.disposition} fieldKey="disposition" fieldType="select" options={dispositionOptions} onSave={onSave} />
    <DetailField label="Closer" value={resolveUserName?.(lead.closer_user_id) ?? '\u2014'} fieldKey="closer_user_id" fieldType="select" options={teamMemberOptions} onSave={onSave} />
    <DetailField label="Assigned Agent" value={resolveUserName?.(lead.assigned_to_user_id) ?? '\u2014'} fieldKey="assigned_to_user_id" fieldType="select" options={teamMemberOptions} onSave={onSave} />
    <DetailField label="Is Hotlist" value={lead.is_hotlist ? 'Yes' : 'No'} fieldKey="is_hotlist" fieldType="boolean" onSave={onSave} />
    <DetailField label="Hotlist Note" value={lead.hotlist_note} fieldKey="hotlist_note" fieldType="textarea" onSave={onSave} />
    <DetailField label="Next Follow Up" value={lead.next_follow_up_at ? new Date(lead.next_follow_up_at).toLocaleDateString() : null} fieldKey="next_follow_up_at" fieldType="date" onSave={onSave} />
    <DetailField label="Follow Up Notes" value={lead.follow_up_notes} fieldKey="follow_up_notes" fieldType="textarea" onSave={onSave} />
    <DetailField label="Comments" value={lead.notes} fieldKey="notes" fieldType="textarea" onSave={onSave} />
    <DetailField label="Call Note" value={lead.call_note} fieldKey="call_note" fieldType="textarea" onSave={onSave} />
    <DetailField label="Last Activity" value={lead.last_activity_at ? new Date(lead.last_activity_at).toLocaleString() : null} editable={false} />
  </DetailSection>
)

export const PatientSection: React.FC<SectionConfig & {
  genderOptions?: { value: string; label: string }[]
}> = ({ lead, onSave, genderOptions }) => (
  <DetailSection icon={HeartPulse} title="Patient Details" accent="emerald">
    <DetailField label="Patient Name" value={lead.patient_name || lead.contact_name} fieldKey="patient_name" onSave={onSave} />
    <DetailField label="Contact Name" value={lead.contact_name} fieldKey="contact_name" onSave={onSave} />
    <DetailField label="Caller is Patient" value={lead.caller_is_patient ? 'Yes' : 'No'} fieldKey="caller_is_patient" fieldType="boolean" onSave={onSave} />
    <DetailField label="Guest Phone" value={lead.contact_phone} fieldKey="contact_phone" onSave={onSave} />
    <DetailField label="Guest Email" value={lead.contact_email} fieldKey="contact_email" onSave={onSave} />
    <DetailField label="Address" value={lead.contact_address} fieldKey="contact_address" onSave={onSave} />
    <DetailField label="City" value={lead.contact_city} fieldKey="contact_city" onSave={onSave} />
    <DetailField label="Home State" value={lead.contact_state} fieldKey="contact_state" onSave={onSave} />
    <DetailField label="Zip" value={lead.contact_zip} fieldKey="contact_zip" onSave={onSave} />
    <DetailField label="Date of Birth" value={lead.patient_dob} fieldKey="patient_dob" fieldType="date" onSave={onSave} />
    <DetailField label="Age" value={lead.patient_age} fieldKey="patient_age" fieldType="number" onSave={onSave} />
    <DetailField label="Birth Sex" value={lead.patient_gender} fieldKey="patient_gender" fieldType="select" options={genderOptions} onSave={onSave} />
    <DetailField label="Marketing Phone" value={lead.marketing_phone} fieldKey="marketing_phone" onSave={onSave} />
    <DetailField label="Company" value={lead.company} fieldKey="company" onSave={onSave} />
  </DetailSection>
)

export const EmergencyContactsSection: React.FC<SectionConfig> = ({ lead, onSave }) => (
  <DetailSection icon={Phone} title="Emergency Contacts" defaultOpen={false} accent="emerald">
    <DetailField label="EC - Name" value={lead.ec1_name} fieldKey="ec1_name" onSave={onSave} />
    <DetailField label="EC2 - Name" value={lead.ec2_name} fieldKey="ec2_name" onSave={onSave} />
    <DetailField label="EC Relationship" value={lead.ec1_relationship} fieldKey="ec1_relationship" onSave={onSave} />
    <DetailField label="EC2 Relationship" value={lead.ec2_relationship} fieldKey="ec2_relationship" onSave={onSave} />
    <DetailField label="EC - Phone" value={lead.ec1_phone} fieldKey="ec1_phone" onSave={onSave} />
    <DetailField label="EC2 Phone" value={lead.ec2_phone} fieldKey="ec2_phone" onSave={onSave} />
    <DetailField label="EC - Email" value={lead.ec1_email} fieldKey="ec1_email" onSave={onSave} />
    <DetailField label="EC2 Email" value={lead.ec2_email} fieldKey="ec2_email" onSave={onSave} />
  </DetailSection>
)

export const InsurancePrimarySection: React.FC<SectionConfig & {
  subscriberOptions?: { value: string; label: string }[]
}> = ({ lead, onSave, subscriberOptions }) => {
  // "Patient is the subscriber" derives from primary_subscriber. Empty or
  // 'self' (any case) ⇒ checked. Anything else (Spouse, Parent, Other) ⇒
  // unchecked, and we reveal the relationship dropdown + subscriber-only
  // fields (employer, DOB).
  const rel = (lead.primary_subscriber || '').toLowerCase()
  const isPatientSubscriber = rel === '' || rel === 'self'

  // Toggle handler:
  //   checked → save 'self'
  //   unchecked → save 'other' (a real picklist value, NOT empty — empty
  //               re-derives back to checked=Yes on the next render).
  // The user then refines via the dropdown that becomes visible.
  const handleSubscriberToggle = async (_key: string, value: any) => {
    const checked = value === true || value === 'true'
    await onSave('primary_subscriber', checked ? 'self' : 'other')
  }

  return (
    <DetailSection icon={ShieldCheck} title="Insurance Detail (Primary)" accent="purple">
      <DetailField label="Insurance Provider" value={lead.insurance_name || lead.insurance_picklist} fieldKey="insurance_name" onSave={onSave} />
      <DetailField
        label="Patient is the Subscriber"
        value={isPatientSubscriber ? 'Yes' : 'No'}
        fieldKey="__patient_is_subscriber"
        fieldType="boolean"
        onSave={handleSubscriberToggle}
      />
      {!isPatientSubscriber && (
        <DetailField label="Subscriber Relationship" value={lead.primary_subscriber} fieldKey="primary_subscriber" fieldType="select" options={subscriberOptions} onSave={onSave} />
      )}
      <DetailField label="Member ID" value={lead.policy_number} fieldKey="policy_number" onSave={onSave} />
      <DetailField label="Group Number" value={lead.group_id} fieldKey="group_id" onSave={onSave} />
      {!isPatientSubscriber && (
        <>
          <DetailField label="Subscriber Employer" value={lead.subscriber_employer} fieldKey="subscriber_employer" onSave={onSave} />
          <DetailField label="Subscriber DOB" value={lead.subscriber_dob} fieldKey="subscriber_dob" fieldType="date" onSave={onSave} />
        </>
      )}
      <DetailField label="VerifyTX Info" value={lead.verify_tx_link} fieldKey="verify_tx_link" onSave={onSave} />
      <DetailField label="Rate" value={lead.rate != null ? `$${lead.rate}` : null} fieldKey="rate" fieldType="number" onSave={onSave} />
      <DetailField label="VOB Status" value={lead.vob_status} fieldKey="vob_status" onSave={onSave} />
      <DetailField label="VOB Complete" value={lead.vob_verified ? 'Yes' : 'No'} fieldKey="vob_verified" fieldType="boolean" onSave={onSave} />
      <DetailField label="Assessment" value={lead.assessment_status} fieldKey="assessment_status" onSave={onSave} />
    </DetailSection>
  )
}

export const InsuranceSecondarySection: React.FC<SectionConfig> = ({ lead, onSave }) => (
  <DetailSection icon={ShieldCheck} title="Secondary Insurance" defaultOpen={false} accent="purple">
    <DetailField label="Insurance Provider" value={lead.sec_insurance_provider} fieldKey="sec_insurance_provider" onSave={onSave} />
    <DetailField label="Subscriber Name" value={lead.sec_subscriber_name} fieldKey="sec_subscriber_name" onSave={onSave} />
    <DetailField label="Member ID" value={lead.sec_member_id} fieldKey="sec_member_id" onSave={onSave} />
    <DetailField label="Group Number" value={lead.sec_group_number} fieldKey="sec_group_number" onSave={onSave} />
    <DetailField label="Subscriber Employer" value={lead.sec_subscriber_employer} fieldKey="sec_subscriber_employer" onSave={onSave} />
    <DetailField label="Subscriber DOB" value={lead.sec_subscriber_dob} fieldKey="sec_subscriber_dob" fieldType="date" onSave={onSave} />
    <DetailField label="Plan Type" value={lead.sec_plan_type} fieldKey="sec_plan_type" onSave={onSave} />
    <DetailField label="Provider Phone" value={lead.sec_provider_phone} fieldKey="sec_provider_phone" onSave={onSave} />
  </DetailSection>
)

export const FinanceSection: React.FC<SectionConfig & {
  paymentTypeOptions?: { value: string; label: string }[]
}> = ({ lead, onSave, teamMemberOptions, resolveUserName, paymentTypeOptions }) => (
  <DetailSection icon={DollarSign} title="HFA / Finance Details" defaultOpen={false} accent="amber">
    <DetailField label="Total Amount Collected" value={lead.total_amount_collected != null ? `$${lead.total_amount_collected}` : null} fieldKey="total_amount_collected" fieldType="number" prefix="$" onSave={onSave} />
    <DetailField label="Billing Account #" value={lead.billing_account_number} fieldKey="billing_account_number" onSave={onSave} />
    <DetailField label="Amount Collected" value={lead.amount_collected != null ? `$${lead.amount_collected}` : null} fieldKey="amount_collected" fieldType="number" prefix="$" onSave={onSave} />
    <DetailField label="Date Processed" value={lead.date_processed} fieldKey="date_processed" fieldType="date" onSave={onSave} />
    <DetailField label="Type of Payment" value={lead.type_of_payment} fieldKey="type_of_payment" fieldType="select" options={paymentTypeOptions} onSave={onSave} />
    <DetailField label="Processed By" value={resolveUserName?.(lead.processed_by_user_id) ?? '\u2014'} fieldKey="processed_by_user_id" fieldType="select" options={teamMemberOptions} onSave={onSave} />
    <DetailField label="Funds Collected" value={lead.funds_collected != null ? `$${lead.funds_collected}` : null} fieldKey="funds_collected" fieldType="number" prefix="$" onSave={onSave} />
    <DetailField label="Deductible" value={lead.deductible != null ? `$${lead.deductible}` : null} fieldKey="deductible" fieldType="number" prefix="$" onSave={onSave} />
    <DetailField label="Deductible Met" value={lead.deductible_met != null ? `$${lead.deductible_met}` : null} fieldKey="deductible_met" fieldType="number" prefix="$" onSave={onSave} />
    <DetailField label="OOP Max" value={lead.out_of_pocket_max != null ? `$${lead.out_of_pocket_max}` : null} fieldKey="out_of_pocket_max" fieldType="number" prefix="$" onSave={onSave} />
    <DetailField label="OOP Met" value={lead.oop_met != null ? `$${lead.oop_met}` : null} fieldKey="oop_met" fieldType="number" prefix="$" onSave={onSave} />
    <DetailField label="Coinsurance %" value={lead.coinsurance_percent != null ? `${lead.coinsurance_percent}%` : null} fieldKey="coinsurance_percent" fieldType="number" suffix="%" onSave={onSave} />
    <DetailField label="Copay" value={lead.copay != null ? `$${lead.copay}` : null} fieldKey="copay" fieldType="number" prefix="$" onSave={onSave} />
    <DetailField label="Financial Notes" value={lead.financial_notes} fieldKey="financial_notes" fieldType="textarea" onSave={onSave} />
  </DetailSection>
)

export const TravelSection: React.FC<SectionConfig & {
  travelTypeOptions?: { value: string; label: string }[]
}> = ({ lead, onSave, travelTypeOptions }) => (
  <DetailSection icon={Plane} title="Travel" defaultOpen={false} accent="cyan">
    <DetailField label="Travel Type" value={lead.travel_type} fieldKey="travel_type" fieldType="select" options={travelTypeOptions} onSave={onSave} />
    <DetailField label="Airport Location" value={lead.airport_location} fieldKey="airport_location" onSave={onSave} />
    <DetailField label="Airline / Flight" value={lead.airline_flight} fieldKey="airline_flight" onSave={onSave} />
    <DetailField label="Flight Route" value={lead.flight_route} fieldKey="flight_route" onSave={onSave} />
    <DetailField label="Departure" value={lead.departure_datetime} fieldKey="departure_datetime" fieldType="date" onSave={onSave} />
    <DetailField label="Arrival" value={lead.arrival_datetime} fieldKey="arrival_datetime" fieldType="date" onSave={onSave} />
    <DetailField label="Appearance Description" value={lead.appearance_description} fieldKey="appearance_description" fieldType="textarea" onSave={onSave} />
    <DetailField label="Travel Notes" value={lead.travel_notes} fieldKey="travel_notes" fieldType="textarea" onSave={onSave} />
    <DetailField label="Flight Cost" value={lead.flight_cost != null ? `$${lead.flight_cost}` : null} fieldKey="flight_cost" fieldType="number" prefix="$" onSave={onSave} />
  </DetailSection>
)

export const AdmitAlertSection: React.FC<SectionConfig & {
  dischargePlanOptions?: { value: string; label: string }[]
  fmlaOptions?: { value: string; label: string }[]
}> = ({ lead, onSave, dischargePlanOptions, fmlaOptions }) => (
  <DetailSection icon={BadgeCheck} title="Admit Alert" defaultOpen={false} accent="emerald">
    <DetailField label="First Name / Last Initial" value={lead.first_name_last_initial} fieldKey="first_name_last_initial" onSave={onSave} />
    <DetailField label="Admit Alert Facility" value={lead.admit_alert_facility} fieldKey="admit_alert_facility" onSave={onSave} />
    <DetailField label="Date of Commitment" value={lead.date_of_commitment} fieldKey="date_of_commitment" fieldType="date" onSave={onSave} />
    <DetailField label="Projected Admit Date" value={lead.projected_admit_datetime} fieldKey="projected_admit_datetime" fieldType="date" onSave={onSave} />
    <DetailField label="Projected LOC" value={lead.projected_loc} fieldKey="projected_loc" onSave={onSave} />
    <DetailField label="Committed Length of Stay" value={lead.committed_length_of_stay} fieldKey="committed_length_of_stay" onSave={onSave} />
    <DetailField label="Projected Discharge Plan" value={lead.projected_discharge_plan} fieldKey="projected_discharge_plan" fieldType="select" options={dischargePlanOptions} onSave={onSave} />
    <DetailField label="Discussed Treatment Plan" value={lead.discussed_treatment_plan} fieldKey="discussed_treatment_plan" fieldType="textarea" onSave={onSave} />
    <DetailField label="How Pt Remaining Insured" value={lead.how_pt_remaining_insured} fieldKey="how_pt_remaining_insured" onSave={onSave} />
    <DetailField label="Needs FMLA / COBRA" value={lead.needs_fmla_cobra} fieldKey="needs_fmla_cobra" fieldType="select" options={fmlaOptions} onSave={onSave} />
    <DetailField label="Special Notes" value={lead.special_notes} fieldKey="special_notes" fieldType="textarea" onSave={onSave} />
  </DetailSection>
)

export const ClinicalSection: React.FC<SectionConfig> = ({ lead, onSave }) => (
  <DetailSection icon={HeartPulse} title="Clinical Information" defaultOpen={false} accent="rose">
    <DetailField label="Substance Usage" value={lead.substance_usage} fieldKey="substance_usage" fieldType="textarea" onSave={onSave} />
    <DetailField label="Prior Treatment" value={lead.prior_treatment} fieldKey="prior_treatment" fieldType="textarea" onSave={onSave} />
    <DetailField label="Medical Issues" value={lead.medical_issues} fieldKey="medical_issues" fieldType="textarea" onSave={onSave} />
    <DetailField label="Psych Issues" value={lead.psych_issues} fieldKey="psych_issues" fieldType="textarea" onSave={onSave} />
    <DetailField label="Current Medications" value={lead.current_medications} fieldKey="current_medications" fieldType="textarea" onSave={onSave} />
    <DetailField label="Current Legal Issues" value={lead.current_legal_issues} fieldKey="current_legal_issues" fieldType="textarea" onSave={onSave} />
  </DetailSection>
)

export const ReferOutSection: React.FC<SectionConfig & {
  willingToTravelOptions?: { value: string; label: string }[]
  saMhOptions?: { value: string; label: string }[]
}> = ({ lead, onSave, willingToTravelOptions, saMhOptions }) => (
  <DetailSection icon={ExternalLink} title="Refer Out / INN Transfer" defaultOpen={false} accent="slate">
    <DetailField label="Is Refer Out" value={lead.is_refer_out != null ? (lead.is_refer_out ? 'Yes' : 'No') : null} fieldKey="is_refer_out" fieldType="boolean" onSave={onSave} />
    <DetailField label="Insurance Type" value={lead.refer_out_insurance_type} fieldKey="refer_out_insurance_type" onSave={onSave} />
    <DetailField label="Willing to Travel" value={lead.willing_to_travel} fieldKey="willing_to_travel" fieldType="select" options={willingToTravelOptions} onSave={onSave} />
    <DetailField label="SA or MH" value={lead.sa_or_mh} fieldKey="sa_or_mh" fieldType="select" options={saMhOptions} onSave={onSave} />
    <DetailField label="Desired LOC" value={lead.desired_loc} fieldKey="desired_loc" onSave={onSave} />
    <DetailField label="Transferred To" value={lead.transferred_to} fieldKey="transferred_to" onSave={onSave} />
    <DetailField label="Refer Out Note" value={lead.refer_out_note} fieldKey="refer_out_note" fieldType="textarea" onSave={onSave} />
  </DetailSection>
)

export const MarketingDataSection: React.FC<SectionConfig> = ({ lead, onSave: _onSave }) => (
  <DetailSection icon={MapPin} title="Marketing / UTM Data" defaultOpen={false} accent="cyan">
    <DetailField label="GCLID" value={lead.gclid} editable={false} />
    <DetailField label="Campaign" value={lead.campaign_name || lead.ad_campaign_name} editable={false} />
    <DetailField label="Ad Group" value={lead.ad_group_name || lead.ad_group_assignment} editable={false} />
    <DetailField label="UTM Source" value={lead.utm_source} editable={false} />
    <DetailField label="UTM Medium" value={lead.utm_medium} editable={false} />
    <DetailField label="UTM Campaign" value={lead.utm_campaign} editable={false} />
    <DetailField label="UTM Term" value={lead.utm_term} editable={false} />
    <DetailField label="UTM Content" value={lead.utm_content} editable={false} />
    <DetailField label="Facebook Lead ID" value={lead.facebook_lead_id} editable={false} />
    <DetailField label="Facebook Click ID" value={lead.facebook_click_id} editable={false} />
    <DetailField label="Landing URL (CTM)" value={lead.landing_url_ctm} editable={false} />
    <DetailField label="Meta Chat URL" value={lead.meta_chat_url} editable={false} />
  </DetailSection>
)
