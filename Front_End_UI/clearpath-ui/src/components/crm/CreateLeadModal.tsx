import React, { useState, useEffect, useMemo } from 'react'
import { AlertCircle, X, UserPlus, Phone, Mail, MapPin, FileText, Building2, Users } from 'lucide-react'
import { z } from 'zod'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../ui/Select'
import { crmApi } from '../../services/crmApi'
import type { LeadCreateRequest, LeadDetail } from '../../services/crmApi'
import { QUALIFYING_FACTORS } from '../../constants/leadEnums'
import DualListbox from './DualListbox'
import { saasApi } from '../../services/saasApi'
import { usePicklists } from '../../hooks/usePicklists'
import {
  phoneSchema,
  emailSchema,
  optionalAddressSchema,
  optionalCitySchema,
  optionalZipSchema,
  optionalStateSchema,
  firstError,
  US_STATE_ABBREVIATIONS,
} from '../../lib/validators'

// Bundle 3 pilot — first form wired to Zod. Composed from the shared
// primitive schemas in `src/lib/validators.ts` so the rules stay
// consistent as we roll out to Contact / Travel / Marketing forms in
// Bundle 5. Every field is individually optional (the QA-reported gap
// is "junk values pass," not "everything is required"); the at-least-
// one-contact-method rule from the old `handleSubmit` is preserved via
// a `refine` on the whole object.
const leadFormSchema = z
  .object({
    contact_name: z
      .string()
      .trim()
      .max(255, 'Name is too long')
      .optional()
      .or(z.literal('')),
    contact_phone: z
      .union([z.literal(''), phoneSchema])
      .optional()
      .transform((v) => (v === '' ? undefined : v)),
    contact_email: z
      .union([z.literal(''), emailSchema])
      .optional()
      .transform((v) => (v === '' ? undefined : v)),
    contact_address: optionalAddressSchema,
    contact_city: optionalCitySchema,
    contact_state: optionalStateSchema,
    contact_zip: optionalZipSchema,
  })
  .refine(
    (data) => !!(data.contact_name && data.contact_name.trim()) || !!data.contact_phone || !!data.contact_email,
    {
      message: 'Provide at least a name, phone number, or email',
      // The error is associated with contact_name so the asterisked field
      // visibly highlights — this is the field most users will fill first.
      path: ['contact_name'],
    },
  )

interface Campaign {
  id: number
  name: string
}

interface CreateLeadModalProps {
  isOpen: boolean
  onClose: () => void
  onSuccess: (lead: LeadDetail) => void
  campaigns?: Campaign[]
  defaultStatus?: string
}

// US_STATES — now sourced from US_STATE_ABBREVIATIONS in lib/validators.ts
// so the dropdown options and the Zod stateSchema enum stay in lockstep.
// Bundle 4 swap (was a 51-entry hardcoded object array; now a const tuple
// of 2-letter codes that doubles as the stateSchema's allowed set).

// LEAD_SOURCES / REFERRAL_SOURCES / ALUMNI_STAGES below are kept as
// fallbacks. The Select components consume the memoized {leadSource,
// referralSource, alumniStage}Options derived from usePicklists() —
// the hardcoded arrays only get rendered before the picklist API
// has resolved on initial mount.
const LEAD_SOURCES_FALLBACK = [
  { value: 'manual', label: 'Manual Entry' },
  { value: 'referral', label: 'Referral' },
  { value: 'phone_call', label: 'Phone Call' },
  { value: 'walk_in', label: 'Walk-In' },
  { value: 'website', label: 'Website Form' },
  { value: 'social_media', label: 'Social Media' },
  { value: 'google_ads', label: 'Google Ads' },
  { value: 'meta_ads', label: 'Meta/Facebook Ads' },
  { value: 'other', label: 'Other' },
]

// Stage fallback — used only while picklist API is loading.
// Matches the canonical Stage list from CRM_CLIENT_FEEDBACK F1+F9
// (client-supplied 2026-05-27). Pending VOB is the default first stage.
const LEAD_STAGES_FALLBACK = [
  { value: 'pending_vob', label: 'Pending VOB' },
  { value: 'needs_followup', label: 'Needs F/U' },
  { value: 'needs_assessment', label: 'Needs Assessment' },
  { value: 'approved_for_admission', label: 'Approved for Admission' },
  { value: 'pending_admit', label: 'Pending Admit' },
  { value: 'rebook', label: 'Rebook' },
  { value: 'admitted', label: 'Admitted' },
  { value: 'referred_out', label: 'Referred Out' },
  { value: 'long_term_follow_up', label: 'Long Term Follow Up' },
]

// Hardcoded fallback — used only while picklist API is loading
const DISPOSITIONS_FALLBACK = [
  { value: '', label: '--None--' },
  { value: 'no_answer', label: 'No Answer' },
  { value: 'left_voicemail', label: 'Left Voicemail' },
  { value: 'contacted', label: 'Contacted' },
  { value: 'callback_scheduled', label: 'Callback Scheduled' },
  { value: 'not_interested', label: 'Not Interested' },
  { value: 'wrong_number', label: 'Wrong Number' },
  { value: 'spam', label: 'Spam / Robocall' },
  { value: 'duplicate', label: 'Duplicate Record' },
  { value: 'qualified', label: 'Qualified' },
  { value: 'appointment_set', label: 'Appointment Set' },
  { value: 'admitted', label: 'Admitted' },
]

const REFERRAL_SOURCES_FALLBACK = [
  { value: '', label: '--None--' },
  { value: 'family', label: 'Family Member' },
  { value: 'friend', label: 'Friend' },
  { value: 'professional', label: 'Professional Referral' },
  { value: 'alumni', label: 'Alumni' },
  { value: 'healthcare', label: 'Healthcare Provider' },
  { value: 'therapist', label: 'Therapist/Counselor' },
  { value: 'insurance', label: 'Insurance Company' },
  { value: 'other', label: 'Other' },
]

const ALUMNI_STAGES_FALLBACK = [
  { value: '', label: '--None--' },
  { value: 'active', label: 'Active Alumni' },
  { value: '30_day', label: '30-Day Follow-up' },
  { value: '60_day', label: '60-Day Follow-up' },
  { value: '90_day', label: '90-Day Follow-up' },
  { value: '6_month', label: '6-Month Follow-up' },
  { value: '1_year', label: '1-Year Follow-up' },
  { value: 'inactive', label: 'Inactive' },
]

const CreateLeadModal: React.FC<CreateLeadModalProps> = ({
  isOpen,
  onClose,
  onSuccess,
  campaigns = [],
  defaultStatus,
}) => {
  // Org-configurable dropdown options sourced from the picklist API.
  // Each falls back to the hardcoded array while the picklist call is
  // in flight (avoids an empty Select on first paint). Bundle 4 expanded
  // this beyond `disposition` so every dropdown stays in lockstep with
  // CRM admin edits.
  const { getOptions } = usePicklists()
  const dispositionOptions = useMemo(() => {
    const opts = getOptions('disposition')
    if (opts.length > 0) {
      return [{ value: '', label: '--None--' }, ...opts.map(o => ({ value: o.value, label: o.label }))]
    }
    return DISPOSITIONS_FALLBACK
  }, [getOptions])
  const leadSourceOptions = useMemo(() => {
    const opts = getOptions('lead_source')
    return opts.length > 0
      ? opts.map(o => ({ value: o.value, label: o.label }))
      : LEAD_SOURCES_FALLBACK
  }, [getOptions])
  const referralSourceOptions = useMemo(() => {
    const opts = getOptions('referral_source')
    if (opts.length > 0) {
      return [{ value: '', label: '--None--' }, ...opts.map(o => ({ value: o.value, label: o.label }))]
    }
    return REFERRAL_SOURCES_FALLBACK
  }, [getOptions])
  const alumniStageOptions = useMemo(() => {
    const opts = getOptions('alumni_stage')
    if (opts.length > 0) {
      return [{ value: '', label: '--None--' }, ...opts.map(o => ({ value: o.value, label: o.label }))]
    }
    return ALUMNI_STAGES_FALLBACK
  }, [getOptions])

  // Stage options — wired to picklist API as of 2026-05-27 (CRM_CLIENT_FEEDBACK F1).
  // Falls back to the canonical list while the picklist call is in flight.
  // Closes audit finding H6 — CreateLeadModal previously had a stale hardcoded
  // status list.
  const leadStageOptions = useMemo(() => {
    const opts = getOptions('lead_status')
    return opts.length > 0
      ? opts.map(o => ({ value: o.value, label: o.label }))
      : LEAD_STAGES_FALLBACK
  }, [getOptions])

  // Dynamic facility list (scoped to user's assigned facilities)
  const [facilityOptions, setFacilityOptions] = useState<{ value: string; label: string }[]>([{ value: '', label: '--None--' }])

  useEffect(() => {
    if (isOpen) {
      crmApi.getMyFacilities().then(names => {
        setFacilityOptions([
          { value: '', label: '--None--' },
          ...names.map(n => ({ value: n, label: n })),
        ])
      }).catch(() => {})
    }
  }, [isOpen])

  // Lead Information
  const [leadSource, setLeadSource] = useState('manual')
  const [status, setStatus] = useState(defaultStatus || 'pending_vob')
  const [leadStatusFlag, setLeadStatusFlag] = useState<'none' | 'red' | 'yellow' | 'green'>('none')
  const [disposition, setDisposition] = useState('')
  const [facility, setFacility] = useState('')
  const [referredBy, setReferredBy] = useState('')
  const [alumniStage, setAlumniStage] = useState('')
  const [campaignId, setCampaignId] = useState<string>('')

  // Call/Chat Info
  const [callNote, setCallNote] = useState('')
  const [chatId, setChatId] = useState('')
  const [hotlistNote, setHotlistNote] = useState('')
  const [isHotlist, setIsHotlist] = useState(false)

  // Form Tracking
  const [isForm, setIsForm] = useState(false)
  const [formName, setFormName] = useState('')

  // Opt-in
  const [emailOptIn, setEmailOptIn] = useState(false)

  // Contact Information
  const [contactName, setContactName] = useState('')
  const [contactPhone, setContactPhone] = useState('')
  const [contactEmail, setContactEmail] = useState('')
  const [contactAddress, setContactAddress] = useState('')
  const [contactCity, setContactCity] = useState('')
  const [contactState, setContactState] = useState('')
  const [contactZip, setContactZip] = useState('')
  const [notes, setNotes] = useState('')

  // Patient-Inquiry fields (Salesforce parity — migration 115)
  const [qualifyingFactors, setQualifyingFactors] = useState<string[]>([])
  const [howDidYouHear, setHowDidYouHear] = useState('')

  // Current user for Lead Owner display
  const currentUser = saasApi.getUser()
  const leadOwnerName =
    currentUser
      ? `${currentUser.first_name ?? ''} ${currentUser.last_name ?? ''}`.trim() || currentUser.email
      : 'Unassigned'

  // UI state
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // Per-field validation errors. Keyed by the schema field name
  // (contact_name, contact_phone, ...) so it lines up with the LeadCreateRequest
  // shape. Cleared on submit-attempt and on each keystroke for the
  // affected field.
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})

  // Reset form when modal closes
  useEffect(() => {
    if (!isOpen) {
      setLeadSource('manual')
      setStatus(defaultStatus || 'pending_vob')
      setLeadStatusFlag('none')
      setDisposition('')
      setFacility('')
      setReferredBy('')
      setAlumniStage('')
      setCampaignId('')
      setCallNote('')
      setChatId('')
      setHotlistNote('')
      setIsHotlist(false)
      setIsForm(false)
      setFormName('')
      setEmailOptIn(false)
      setContactName('')
      setContactPhone('')
      setContactEmail('')
      setContactAddress('')
      setContactCity('')
      setContactState('')
      setContactZip('')
      setNotes('')
      setQualifyingFactors([])
      setHowDidYouHear('')
      setError(null)
      setFieldErrors({})
    }
  }, [isOpen])

  if (!isOpen) return null

  // Tailwind class helpers — kept inline because they only matter to this
  // modal. baseInputClass mirrors the existing per-input styling so the
  // diff stays surgical; the only addition is the red-border swap when
  // fieldErrors[name] is set.
  const inputClass = (fieldName: string): string => {
    const base = 'w-full bg-(--surface-2) rounded-lg px-3 py-2 text-(--ink) text-sm placeholder-gray-500 focus:outline-none focus:ring-2'
    return fieldErrors[fieldName]
      ? `${base} border border-(--crit) focus:ring-(--crit)/40`
      : `${base} border border-(--hairline-2) focus:ring-(--accent)/50`
  }

  const FieldError = ({ name }: { name: string }) =>
    fieldErrors[name] ? (
      <div role="alert" className="mt-1 flex items-center gap-1 text-xs text-(--crit)">
        <AlertCircle className="w-3 h-3 flex-shrink-0" />
        <span>{fieldErrors[name]}</span>
      </div>
    ) : null

  // Clear a field's error as the user fixes it. Used on every onChange
  // for fields tracked by the Zod schema so the red state is dismissed
  // when the user is actively repairing the value.
  const clearFieldError = (fieldName: string) => {
    if (!fieldErrors[fieldName]) return
    setFieldErrors((prev) => {
      const next = { ...prev }
      delete next[fieldName]
      return next
    })
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setFieldErrors({})

    // Zod schema validation — covers individual field formats AND the
    // "at least one contact method" rule via the refine on the schema.
    const parseResult = leadFormSchema.safeParse({
      contact_name: contactName,
      contact_phone: contactPhone,
      contact_email: contactEmail,
      contact_address: contactAddress,
      contact_city: contactCity,
      contact_state: contactState,
      contact_zip: contactZip,
    })
    if (!parseResult.success) {
      const errors = firstError(parseResult)
      setFieldErrors(errors)
      // Surface the at-least-one-method message at the top banner too
      // since contact_name's inline error isn't where users naturally
      // look when they've left every contact field blank.
      const refineMsg = errors.contact_name
      if (refineMsg && !contactName && !contactPhone && !contactEmail) {
        setError(refineMsg)
      }
      return
    }
    const validated = parseResult.data

    setLoading(true)
    try {
      const selectedCampaign = campaigns.find(c => c.id === Number(campaignId))

      const leadData: LeadCreateRequest = {
        lead_source: leadSource,
        campaign_id: campaignId ? Number(campaignId) : undefined,
        campaign_name: selectedCampaign?.name,
        status,
        contact_name: validated.contact_name || undefined,
        contact_phone: validated.contact_phone,
        contact_email: validated.contact_email,
        contact_address: validated.contact_address,
        contact_city: validated.contact_city,
        contact_state: validated.contact_state,
        contact_zip: validated.contact_zip,
        notes: notes || undefined,
        // Salesforce-like fields
        lead_status_flag: leadStatusFlag,
        disposition: disposition || undefined,
        facility_name: facility || undefined,
        referred_by: referredBy || undefined,
        referral_source: referredBy || undefined,
        alumni_followup_stage: alumniStage || undefined,
        call_note: callNote || undefined,
        chat_id: chatId || undefined,
        hotlist_note: hotlistNote || undefined,
        is_hotlist: isHotlist,
        is_form: isForm,
        form_name: formName || undefined,
        email_opt_in: emailOptIn,
        // Patient-Inquiry fields
        qualifying_factors: qualifyingFactors.length ? qualifyingFactors : undefined,
        how_did_you_hear: howDidYouHear || undefined,
      }

      const newLead = await crmApi.createLead(leadData)
      onSuccess(newLead)
      onClose()
    } catch (err) {
      console.error('Error creating lead:', err)
      setError(err instanceof Error ? err.message : 'Failed to create prospect')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
      <div className="bg-(--surface) rounded-lg border border-(--accent-line) shadow-2xl shadow-(--shadow-md) w-[90vw] max-w-4xl max-h-[90vh] flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between p-6 border-b border-(--hairline-2) bg-(--surface) shrink-0">
          <div className="flex items-center gap-3">
            <div className="p-2 bg-(--accent-soft) rounded-lg">
              <UserPlus className="h-5 w-5 text-(--accent)" />
            </div>
            <div>
              <h2 className="text-xl font-bold text-(--ink)">New Prospect: Patient Inquiry</h2>
              <p className="text-xs text-(--crit)">* = Required Information</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-2 hover:bg-(--surface-3) rounded-lg transition-colors"
          >
            <X className="h-5 w-5 text-(--ink-soft)" />
          </button>
        </div>

        {/* Form */}
        <form onSubmit={handleSubmit} className="flex flex-col flex-1 min-h-0">
          {/* Scrollable body */}
          <div className="flex-1 overflow-y-auto p-6 space-y-6">
          {/* Error display — inside scroll container so it won't push footer off-screen */}
          {error && (
            <div className="p-4 bg-(--crit-soft) border border-(--crit)/50 rounded-lg">
              <p className="text-(--crit) text-sm">{error}</p>
            </div>
          )}

          {/* Lead Information Section */}
          <div className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline-2)">
            <h3 className="text-lg font-semibold text-(--ink) mb-4 flex items-center gap-2">
              <FileText className="h-4 w-4 text-(--accent)" />
              Lead Information
            </h3>

            {/* Lead Owner (read-only current user) */}
            <div className="mb-4 grid grid-cols-[140px_1fr] items-center gap-2 text-sm">
              <span className="text-(--ink-soft)">Lead Owner</span>
              <span className="inline-flex items-center gap-2 text-(--accent)">
                <Users className="h-4 w-4" />
                {leadOwnerName}
              </span>
            </div>

            {/* Qualifying Factors — dual listbox (Available ↔ Chosen) */}
            <div className="mb-4">
              <label className="block text-sm font-medium text-(--ink-soft) mb-2">
                Qualifying Factors
              </label>
              <DualListbox
                options={QUALIFYING_FACTORS}
                value={qualifyingFactors}
                onChange={setQualifyingFactors}
              />
              <p className="mt-1 text-xs text-(--ink-mute)">
                Select all that apply (double-click to move).
              </p>
            </div>

            {/* How did you hear about us? */}
            <div className="mb-4">
              <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                How did you hear about us?
              </label>
              <input
                type="text"
                value={howDidYouHear}
                onChange={(e) => setHowDidYouHear(e.target.value)}
                placeholder="Free-text answer"
                className="w-full bg-(--surface-2) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-(--accent)/50"
              />
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {/* Left Column */}
              <div className="space-y-4">
                {/* Lead Source */}
                <div>
                  <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                    Lead Source
                  </label>
                  <Select value={leadSource} onValueChange={(val) => setLeadSource(val)}>
                    <SelectTrigger className="w-full bg-(--surface-2) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50">
                      <SelectValue placeholder="Select source" />
                    </SelectTrigger>
                    <SelectContent>
                      {leadSourceOptions.map((source) => (
                        <SelectItem key={source.value} value={source.value}>
                          {source.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>

                {/* Call Note */}
                <div>
                  <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                    Call Note
                  </label>
                  <textarea
                    value={callNote}
                    onChange={(e) => setCallNote(e.target.value)}
                    rows={2}
                    className="w-full bg-(--surface-2) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-(--accent)/50 resize-none"
                    placeholder="Notes from calls..."
                  />
                </div>

                {/* Chat ID */}
                <div>
                  <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                    Chat ID
                  </label>
                  <input
                    type="text"
                    value={chatId}
                    onChange={(e) => setChatId(e.target.value)}
                    className="w-full bg-(--surface-2) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-(--accent)/50"
                    placeholder="Chat/Conversation ID"
                  />
                </div>

                {/* Lead Status Flag */}
                <div>
                  <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                    Stage Flag
                  </label>
                  <div className="flex items-center gap-3 mt-1">
                    <button
                      type="button"
                      onClick={() => setLeadStatusFlag('red')}
                      className={`w-6 h-6 rounded-full bg-(--crit) border-2 ${leadStatusFlag === 'red' ? 'border-white scale-110' : 'border-transparent'} transition-all`}
                    />
                    <button
                      type="button"
                      onClick={() => setLeadStatusFlag('yellow')}
                      className={`w-6 h-6 rounded-full bg-(--warn-soft) border-2 ${leadStatusFlag === 'yellow' ? 'border-white scale-110' : 'border-transparent'} transition-all`}
                    />
                    <button
                      type="button"
                      onClick={() => setLeadStatusFlag('green')}
                      className={`w-6 h-6 rounded-full bg-(--ok) border-2 ${leadStatusFlag === 'green' ? 'border-white scale-110' : 'border-transparent'} transition-all`}
                    />
                    <button
                      type="button"
                      onClick={() => setLeadStatusFlag('none')}
                      className={`px-2 py-1 text-xs rounded ${leadStatusFlag === 'none' ? 'bg-gray-600 text-(--ink)' : 'bg-gray-700/50 text-(--ink-soft)'}`}
                    >
                      None
                    </button>
                  </div>
                </div>

                {/* Opt-in to email */}
                <div className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    id="emailOptIn"
                    checked={emailOptIn}
                    onChange={(e) => setEmailOptIn(e.target.checked)}
                    className="h-4 w-4 rounded border-(--hairline-2) text-(--accent) focus:ring-(--accent)"
                  />
                  <label htmlFor="emailOptIn" className="text-sm text-(--ink-soft)">
                    Opt-in to email communications
                  </label>
                </div>
              </div>

              {/* Right Column */}
              <div className="space-y-4">
                {/* Lead Status — hidden when creating a prospect (status is locked) */}
                {!defaultStatus && (
                <div>
                  <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                    <span className="text-(--crit)">*</span> Stage
                  </label>
                  <Select value={status} onValueChange={(val) => setStatus(val)}>
                    <SelectTrigger className="w-full bg-(--surface-2) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50">
                      <SelectValue placeholder="Select status" />
                    </SelectTrigger>
                    <SelectContent>
                      {leadStageOptions.map((s) => (
                        <SelectItem key={s.value} value={s.value}>
                          {s.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                )}

                {/* Disposition */}
                <div>
                  <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                    Disposition
                  </label>
                  <Select value={disposition} onValueChange={(val) => setDisposition(val)}>
                    <SelectTrigger className="w-full bg-(--surface-2) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50">
                      <SelectValue placeholder="Select disposition" />
                    </SelectTrigger>
                    <SelectContent>
                      {dispositionOptions.map((d) => (
                        <SelectItem key={d.value} value={d.value}>
                          {d.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>

                {/* Facility */}
                <div>
                  <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                    <Building2 className="h-4 w-4 inline mr-1" />
                    Facility
                  </label>
                  <Select value={facility} onValueChange={(val) => setFacility(val)}>
                    <SelectTrigger className="w-full bg-(--surface-2) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50">
                      <SelectValue placeholder="Select facility" />
                    </SelectTrigger>
                    <SelectContent>
                      {facilityOptions.map((f) => (
                        <SelectItem key={f.value} value={f.value}>
                          {f.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>

                {/* Referred By */}
                <div>
                  <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                    Referred By
                  </label>
                  <Select value={referredBy} onValueChange={(val) => setReferredBy(val)}>
                    <SelectTrigger className="w-full bg-(--surface-2) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50">
                      <SelectValue placeholder="Select referral source" />
                    </SelectTrigger>
                    <SelectContent>
                      {referralSourceOptions.map((r) => (
                        <SelectItem key={r.value} value={r.value}>
                          {r.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>

                {/* Hotlist Note */}
                <div>
                  <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                    Hotlist Note
                  </label>
                  <textarea
                    value={hotlistNote}
                    onChange={(e) => setHotlistNote(e.target.value)}
                    rows={2}
                    className="w-full bg-(--surface-2) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-(--accent)/50 resize-none"
                    placeholder="Priority prospect notes..."
                  />
                </div>

                {/* Alumni F/U Stage */}
                <div>
                  <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                    Alumni F/U Stage
                  </label>
                  <Select value={alumniStage} onValueChange={(val) => setAlumniStage(val)}>
                    <SelectTrigger className="w-full bg-(--surface-2) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50">
                      <SelectValue placeholder="Select stage" />
                    </SelectTrigger>
                    <SelectContent>
                      {alumniStageOptions.map((a) => (
                        <SelectItem key={a.value} value={a.value}>
                          {a.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
              </div>
            </div>
          </div>

          {/* Patient/Contact Information Section */}
          <div className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline-2)">
            <h3 className="text-lg font-semibold text-(--ink) mb-4 flex items-center gap-2">
              <Users className="h-4 w-4 text-(--accent)" />
              Patient Information
            </h3>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                  <span className="text-(--crit)">*</span> Full Name
                </label>
                <input
                  type="text"
                  value={contactName}
                  onChange={(e) => { setContactName(e.target.value); clearFieldError('contact_name') }}
                  placeholder="John Smith"
                  aria-invalid={fieldErrors.contact_name ? 'true' : undefined}
                  className={inputClass('contact_name')}
                />
                <FieldError name="contact_name" />
              </div>

              <div>
                <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                  <Phone className="h-4 w-4 inline mr-1" />
                  <span className="text-(--crit)">*</span> Phone Number
                </label>
                <input
                  type="tel"
                  value={contactPhone}
                  onChange={(e) => { setContactPhone(e.target.value); clearFieldError('contact_phone') }}
                  placeholder="(555) 123-4567"
                  aria-invalid={fieldErrors.contact_phone ? 'true' : undefined}
                  className={inputClass('contact_phone')}
                />
                <FieldError name="contact_phone" />
              </div>

              <div className="md:col-span-2">
                <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                  <Mail className="h-4 w-4 inline mr-1" />
                  <span className="text-(--crit)">*</span> Email Address
                </label>
                <input
                  type="email"
                  value={contactEmail}
                  onChange={(e) => { setContactEmail(e.target.value); clearFieldError('contact_email') }}
                  placeholder="john@example.com"
                  aria-invalid={fieldErrors.contact_email ? 'true' : undefined}
                  className={inputClass('contact_email')}
                />
                <FieldError name="contact_email" />
              </div>
            </div>

            {/* Address Section */}
            <div className="mt-4 space-y-4">
              <div>
                <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                  <MapPin className="h-4 w-4 inline mr-1" />
                  Street Address
                </label>
                <input
                  type="text"
                  value={contactAddress}
                  onChange={(e) => { setContactAddress(e.target.value); clearFieldError('contact_address') }}
                  placeholder="123 Main St"
                  aria-invalid={fieldErrors.contact_address ? 'true' : undefined}
                  className={inputClass('contact_address')}
                />
                <FieldError name="contact_address" />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-4">
                <div className="sm:col-span-2">
                  <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                    City
                  </label>
                  <input
                    type="text"
                    value={contactCity}
                    onChange={(e) => { setContactCity(e.target.value); clearFieldError('contact_city') }}
                    placeholder="City"
                    aria-invalid={fieldErrors.contact_city ? 'true' : undefined}
                    className={inputClass('contact_city')}
                  />
                  <FieldError name="contact_city" />
                </div>

                <div>
                  <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                    State
                  </label>
                  <Select value={contactState || '__none__'} onValueChange={(val) => { setContactState(val === '__none__' ? '' : val); clearFieldError('contact_state') }}>
                    <SelectTrigger
                      aria-invalid={fieldErrors.contact_state ? 'true' : undefined}
                      className={inputClass('contact_state')}
                    >
                      <SelectValue placeholder="--" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="__none__">--</SelectItem>
                      {US_STATE_ABBREVIATIONS.map((code) => (
                        <SelectItem key={code} value={code}>
                          {code}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <FieldError name="contact_state" />
                </div>

                <div>
                  <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                    ZIP Code
                  </label>
                  <input
                    type="text"
                    value={contactZip}
                    onChange={(e) => { setContactZip(e.target.value); clearFieldError('contact_zip') }}
                    placeholder="12345"
                    maxLength={10}
                    aria-invalid={fieldErrors.contact_zip ? 'true' : undefined}
                    className={inputClass('contact_zip')}
                  />
                  <FieldError name="contact_zip" />
                </div>
              </div>
            </div>

            {/* Notes */}
            <div className="mt-4">
              <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                Additional Notes
              </label>
              <textarea
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Add any additional notes about this prospect..."
                rows={3}
                className="w-full bg-(--surface-2) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-(--accent)/50 resize-none"
              />
            </div>
          </div>

          </div>{/* end scrollable body */}

          {/* Actions — always visible outside scroll area */}
          <div className="flex justify-end gap-3 px-6 py-4 border-t border-(--hairline-2) bg-(--surface) shrink-0">
            <button
              type="button"
              onClick={onClose}
              disabled={loading}
              className="px-5 py-2.5 text-(--ink-soft) hover:text-(--ink) hover:bg-(--surface-3) rounded-lg transition-colors"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={(e) => {
                handleSubmit(e as any).then(() => {
                  // Reset entire form for new entry
                  setLeadSource('manual')
                  setStatus(defaultStatus || 'pending_vob')
                  setLeadStatusFlag('none')
                  setDisposition('')
                  setFacility('')
                  setReferredBy('')
                  setAlumniStage('')
                  setCampaignId('')
                  setCallNote('')
                  setChatId('')
                  setHotlistNote('')
                  setIsHotlist(false)
                  setIsForm(false)
                  setFormName('')
                  setEmailOptIn(false)
                  setContactName('')
                  setContactPhone('')
                  setContactEmail('')
                  setContactAddress('')
                  setContactCity('')
                  setContactState('')
                  setContactZip('')
                  setNotes('')
                  setQualifyingFactors([])
                  setHowDidYouHear('')
                  setError(null)
                })
              }}
              disabled={loading}
              className="px-5 py-2.5 bg-(--surface-3) hover:bg-(--surface-3) text-(--ink) font-medium rounded-lg transition-all"
            >
              Save & New
            </button>
            <button
              type="submit"
              disabled={loading}
              className="px-5 py-2.5 bg-(--accent) hover:from-cyan-400 hover:to-blue-400 text-(--ink) font-medium rounded-lg transition-all flex items-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {loading ? (
                <>
                  <div className="h-4 w-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                  Creating...
                </>
              ) : (
                <>
                  <UserPlus className="h-4 w-4" />
                  Save
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

export default CreateLeadModal
