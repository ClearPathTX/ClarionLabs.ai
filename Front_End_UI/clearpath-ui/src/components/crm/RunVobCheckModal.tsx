import React, { useState, useEffect } from 'react'
import { X, Shield, Search, CheckCircle, XCircle, AlertCircle, Loader2, RefreshCw } from 'lucide-react'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../ui/Select'
import { crmApi } from '../../services/crmApi'
import type { LeadDetail, RunVobCheckRequest, RunVobCheckResponse } from '../../services/crmApi'
import { getCoverageStatusUI } from '../../pages/BEN'

interface Payer {
  id: string
  name: string
  states?: string[]
  aliases?: string[]
}

interface RunVobCheckModalProps {
  isOpen: boolean
  onClose: () => void
  lead: LeadDetail
  onSuccess: () => void  // Called after successful VOB check to refresh data
}

export const RunVobCheckModal: React.FC<RunVobCheckModalProps> = ({
  isOpen,
  onClose,
  lead,
  onSuccess
}) => {
  // Form state - pre-filled from lead
  const [firstName, setFirstName] = useState('')
  const [lastName, setLastName] = useState('')
  const [dateOfBirth, setDateOfBirth] = useState('')
  const [gender, setGender] = useState<string>('')

  // Insurance info
  const [payerSearch, setPayerSearch] = useState('')
  const [payers, setPayers] = useState<Payer[]>([])
  const [selectedPayer, setSelectedPayer] = useState<Payer | null>(null)
  const [memberId, setMemberId] = useState('')
  const [groupNumber, setGroupNumber] = useState('')

  // Subscriber info
  const [isSubscriber, setIsSubscriber] = useState(true)
  const [subscriberFirstName, setSubscriberFirstName] = useState('')
  const [subscriberLastName, setSubscriberLastName] = useState('')
  const [subscriberDob, setSubscriberDob] = useState('')
  const [relationship, setRelationship] = useState('self')

  // UI state
  const [isSearching, setIsSearching] = useState(false)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [result, setResult] = useState<RunVobCheckResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [step, setStep] = useState<'form' | 'result'>('form')
  const [isAddingToQueue, setIsAddingToQueue] = useState(false)
  const [addedVobId, setAddedVobId] = useState<string | null>(null)
  const [addQueueError, setAddQueueError] = useState<string | null>(null)

  // Pre-fill from lead data - check multiple sources for each field
  useEffect(() => {
    if (isOpen && lead) {
      // Reset form state first
      setFirstName('')
      setLastName('')
      setDateOfBirth('')
      setGender('')
      setPayerSearch('')
      setMemberId('')
      setGroupNumber('')
      setIsSubscriber(true)
      setRelationship('self')
      setSubscriberFirstName('')
      setSubscriberLastName('')
      setSubscriberDob('')
      setStep('form')
      setResult(null)
      setError(null)
      setSelectedPayer(null)
      setIsAddingToQueue(false)
      setAddedVobId(null)
      setAddQueueError(null)

      // Try multiple sources for patient name
      let name = lead.contact_name || lead.patient_name || ''

      // If no name yet, try first_name_last_initial (e.g., "John D")
      if (!name && lead.first_name_last_initial) {
        name = lead.first_name_last_initial
      }

      // If no name yet, try lead_id if it looks like a name (not a generated ID)
      if (!name && lead.lead_id && !lead.lead_id.startsWith('MANUAL-') && !lead.lead_id.includes('NaN')) {
        // Check if lead_id might be a name (contains letters and spaces, no numbers)
        if (/^[a-zA-Z\s]+$/.test(lead.lead_id.trim())) {
          name = lead.lead_id.trim()
        }
      }

      // Parse name into first/last
      if (name) {
        const nameParts = name.trim().split(' ')
        setFirstName(nameParts[0] || '')
        setLastName(nameParts.slice(1).join(' ') || '')
      }

      // Try to get DOB from lead - check multiple fields
      const dob = lead.patient_dob || lead.subscriber_dob
      if (dob) {
        setDateOfBirth(dob.split('T')[0])
      }

      // Try to get gender
      if (lead.patient_gender) {
        // Map common values to API format (M, F, U)
        const genderLower = lead.patient_gender.toLowerCase()
        if (genderLower === 'male' || genderLower === 'm') {
          setGender('M')
        } else if (genderLower === 'female' || genderLower === 'f') {
          setGender('F')
        } else {
          setGender('U')
        }
      }

      // Pre-fill insurance info - check multiple sources
      const insuranceName = lead.insurance_name || lead.insurance_picklist || ''
      if (insuranceName) {
        setPayerSearch(insuranceName)
      }

      // Member ID can be in policy_number
      if (lead.policy_number) {
        setMemberId(lead.policy_number)
      }

      // Group number
      if (lead.group_id) {
        setGroupNumber(lead.group_id)
      }

      // Check if patient is dependent based on primary_subscriber
      if (lead.primary_subscriber && lead.primary_subscriber.toLowerCase() !== 'self') {
        setIsSubscriber(false)
        setRelationship(lead.primary_subscriber.toLowerCase())
      }

      // Log what we found for debugging
      console.log('VOB Modal pre-fill:', {
        name,
        dob: lead.patient_dob || lead.subscriber_dob,
        insurance: lead.insurance_name,
        policy: lead.policy_number,
        group: lead.group_id,
        lead
      })
    }
    // Dep on lead?.id (not the full lead object) so a parent-triggered
    // lead refetch after a successful VOB check doesn't reset the modal
    // back to the form and eat the result/error view the user is reading.
  }, [isOpen, lead?.id])

  // Search payers
  useEffect(() => {
    const searchPayers = async () => {
      if (payerSearch.length < 2) {
        setPayers([])
        return
      }

      setIsSearching(true)
      try {
        const response = await fetch(
          `${import.meta.env.VITE_API_URL || 'http://localhost:8000'}/ben/payers/search?q=${encodeURIComponent(payerSearch)}&limit=10`,
          {
            headers: {
              'Authorization': `Bearer ${localStorage.getItem('token')}`,
            },
          }
        )
        if (response.ok) {
          const data = await response.json()
          setPayers(data.payers || [])
        }
      } catch (err) {
        console.error('Error searching payers:', err)
      } finally {
        setIsSearching(false)
      }
    }

    const debounce = setTimeout(searchPayers, 300)
    return () => clearTimeout(debounce)
  }, [payerSearch])

  const handleSelectPayer = (payer: Payer) => {
    setSelectedPayer(payer)
    setPayerSearch(payer.name)
    setPayers([])
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()

    if (!selectedPayer) {
      setError('Please select an insurance payer')
      return
    }
    if (!memberId) {
      setError('Please enter a member ID')
      return
    }
    if (!firstName || !lastName) {
      setError('Please enter patient name')
      return
    }
    if (!dateOfBirth) {
      setError('Please enter date of birth')
      return
    }
    if (!groupNumber.trim()) {
      setError('Group number is required')
      return
    }
    // Without subscriber names + relationship, the backend silently falls back
    // to a "self" 270 — payers (Aetna in particular) then validate the member
    // ID and return the primary policyholder, which produces a wrong-name VOB
    // and skewed benefits.
    if (!isSubscriber) {
      if (!subscriberFirstName || !subscriberLastName) {
        setError('Subscriber first and last name are required when patient is a dependent')
        return
      }
      if (relationship === 'self') {
        setError('Choose a relationship (spouse, child, other) when patient is a dependent')
        return
      }
    }

    setIsSubmitting(true)
    setError(null)

    try {
      const request: RunVobCheckRequest = {
        first_name: firstName,
        last_name: lastName,
        date_of_birth: dateOfBirth,
        gender: gender || undefined,
        payer_id: selectedPayer.id,
        payer_name: selectedPayer.name,
        member_id: memberId,
        group_number: groupNumber,
      }

      if (!isSubscriber) {
        request.subscriber_first_name = subscriberFirstName
        request.subscriber_last_name = subscriberLastName
        request.subscriber_dob = subscriberDob || undefined
        request.subscriber_relationship = relationship
      }

      const response = await crmApi.runVobCheck(lead.id, request)

      if (response.success) {
        // Auto-close on success — the result now renders in the lead's B.E.N.
        // panel (and its "View in B.E.N." deep-links to the full verification),
        // so the modal's result view is redundant here.
        onSuccess()
        onClose()
        return
      }

      // Non-success (payer rejection / Stedi error): keep the modal open on the
      // result view so the agent can read the error and correct inputs.
      setResult(response)
      setStep('result')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to run VOB check')
    } finally {
      setIsSubmitting(false)
    }
  }

  // Soft-reset for "Try Again" — clears the result view but preserves form
  // inputs so the user can tweak and re-submit without retyping. The full
  // useEffect reset only fires on isOpen / lead.id changes.
  const handleTryAgain = () => {
    setStep('form')
    setResult(null)
    setError(null)
    setAddedVobId(null)
    setAddQueueError(null)
  }

  // "Add to VOB Queue" — promote the saved eligibility check into a CRMVOBRecord
  // that billers/managers see in the queue. Allowed for any coverage_status
  // including 'Payer Rejected' (real payers reject valid members sometimes;
  // the biller may want to manually verify).
  const handleAddToQueue = async () => {
    if (!result?.check_id || isAddingToQueue || addedVobId) return
    setIsAddingToQueue(true)
    setAddQueueError(null)
    try {
      const vob = await crmApi.addCheckToVobQueue(lead.id, result.check_id)
      setAddedVobId(vob.id)
      onSuccess()
    } catch (err) {
      setAddQueueError(err instanceof Error ? err.message : 'Failed to add VOB to queue')
    } finally {
      setIsAddingToQueue(false)
    }
  }

  if (!isOpen) return null

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      {/* Backdrop */}
      <div className="absolute inset-0 bg-black/60" onClick={onClose} />

      {/* Modal */}
      <div className="relative w-full max-w-2xl max-h-[90vh] overflow-y-auto bg-(--canvas) rounded-2xl border-2 border-(--accent-line) shadow-2xl shadow-(--shadow-sm)">
        {/* Header */}
        <div className="sticky top-0 z-10 flex items-center justify-between px-6 py-4 bg-(--surface)/90 border-b border-(--accent-line)">
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-xl bg-gradient-to-br from-green-500/20 to-emerald-500/10 border border-(--ok-line)">
              <Shield className="w-5 h-5 text-(--ok)" />
            </div>
            <div>
              <h2 className="text-lg font-bold text-(--ink)">Run VOB Check</h2>
              <p className="text-xs text-(--ink-soft)">Verify insurance eligibility via Stedi</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-2 rounded-lg hover:bg-(--surface-3) text-(--ink-soft) hover:text-(--ink) transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Content */}
        <div className="p-6">
          {step === 'form' ? (
            <form onSubmit={handleSubmit} className="space-y-6">
              {/* Patient Information */}
              <div className="space-y-4">
                <h3 className="text-sm font-semibold text-(--accent) uppercase tracking-wider">Patient Information</h3>
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs text-(--ink-soft) mb-1">First Name *</label>
                    <input
                      type="text"
                      value={firstName}
                      onChange={(e) => setFirstName(e.target.value)}
                      className="w-full px-3 py-2 bg-(--surface-2) border border-(--hairline-2)/50 rounded-xl text-(--ink) text-sm focus:border-(--accent)/50 focus:ring-1 focus:ring-(--accent-soft) focus:outline-none"
                      required
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-(--ink-soft) mb-1">Last Name *</label>
                    <input
                      type="text"
                      value={lastName}
                      onChange={(e) => setLastName(e.target.value)}
                      className="w-full px-3 py-2 bg-(--surface-2) border border-(--hairline-2)/50 rounded-xl text-(--ink) text-sm focus:border-(--accent)/50 focus:ring-1 focus:ring-(--accent-soft) focus:outline-none"
                      required
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-(--ink-soft) mb-1">Date of Birth *</label>
                    <input
                      type="date"
                      value={dateOfBirth}
                      onChange={(e) => setDateOfBirth(e.target.value)}
                      className="w-full px-3 py-2 bg-(--surface-2) border border-(--hairline-2)/50 rounded-xl text-(--ink) text-sm focus:border-(--accent)/50 focus:ring-1 focus:ring-(--accent-soft) focus:outline-none"
                      required
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-(--ink-soft) mb-1">Gender</label>
                    <Select value={gender || '__none__'} onValueChange={(val) => setGender(val === '__none__' ? '' : val)}>
                      <SelectTrigger className="w-full px-3 py-2 bg-(--surface-2) border border-(--hairline-2)/50 rounded-xl text-(--ink) text-sm focus:border-(--accent)/50 focus:ring-1 focus:ring-(--accent-soft) focus:outline-none">
                        <SelectValue placeholder="Select..." />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="__none__">Select...</SelectItem>
                        <SelectItem value="M">Male</SelectItem>
                        <SelectItem value="F">Female</SelectItem>
                        <SelectItem value="U">Unknown</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                </div>
              </div>

              {/* Insurance Information */}
              <div className="space-y-4">
                <h3 className="text-sm font-semibold text-(--accent) uppercase tracking-wider">Insurance Information</h3>
                <div className="space-y-4">
                  {/* Payer Search */}
                  <div className="relative">
                    <label className="block text-xs text-(--ink-soft) mb-1">Insurance Payer *</label>
                    <div className="relative">
                      <input
                        type="text"
                        value={payerSearch}
                        onChange={(e) => {
                          setPayerSearch(e.target.value)
                          if (selectedPayer && e.target.value !== selectedPayer.name) {
                            setSelectedPayer(null)
                          }
                        }}
                        placeholder="Search for insurance payer..."
                        className="w-full px-3 py-2 pl-9 bg-(--surface-2) border border-(--hairline-2)/50 rounded-xl text-(--ink) text-sm focus:border-(--accent)/50 focus:ring-1 focus:ring-(--accent-soft) focus:outline-none"
                      />
                      <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-(--ink-mute)" />
                      {isSearching && (
                        <Loader2 className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 text-(--accent) animate-spin" />
                      )}
                    </div>
                    {selectedPayer && (
                      <p className="mt-1 text-xs text-(--ok) flex items-center gap-1">
                        <CheckCircle className="w-3 h-3" /> {selectedPayer.name} selected
                      </p>
                    )}
                    {/* Payer dropdown */}
                    {payers.length > 0 && !selectedPayer && (
                      <div className="absolute z-20 w-full mt-1 bg-(--surface-2) border border-(--hairline-2)/50 rounded-xl shadow-xl max-h-48 overflow-y-auto">
                        {payers.map((payer) => (
                          <button
                            key={payer.id}
                            type="button"
                            onClick={() => handleSelectPayer(payer)}
                            className="w-full px-3 py-2 text-left text-sm text-(--ink-soft) hover:bg-(--surface-3) hover:text-(--ink) transition-colors first:rounded-t-xl last:rounded-b-xl"
                          >
                            {payer.name}
                            {payer.states && payer.states.length > 0 && (
                              <span className="text-xs text-(--ink-mute) ml-2">({payer.states.slice(0, 3).join(', ')})</span>
                            )}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>

                  <div className="grid grid-cols-2 gap-4">
                    <div>
                      <label className="block text-xs text-(--ink-soft) mb-1">Member ID *</label>
                      <input
                        type="text"
                        value={memberId}
                        onChange={(e) => setMemberId(e.target.value)}
                        placeholder="Policy/Member ID"
                        className="w-full px-3 py-2 bg-(--surface-2) border border-(--hairline-2)/50 rounded-xl text-(--ink) text-sm focus:border-(--accent)/50 focus:ring-1 focus:ring-(--accent-soft) focus:outline-none"
                        required
                      />
                    </div>
                    <div>
                      <label className="block text-xs text-(--ink-soft) mb-1">Group Number *</label>
                      <input
                        type="text"
                        value={groupNumber}
                        onChange={(e) => setGroupNumber(e.target.value)}
                        placeholder="Group Number"
                        className="w-full px-3 py-2 bg-(--surface-2) border border-(--hairline-2)/50 rounded-xl text-(--ink) text-sm focus:border-(--accent)/50 focus:ring-1 focus:ring-(--accent-soft) focus:outline-none"
                        required
                      />
                    </div>
                  </div>
                </div>
              </div>

              {/* Subscriber Toggle */}
              <div className="space-y-4">
                <label className="flex items-center gap-3 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={!isSubscriber}
                    onChange={(e) => setIsSubscriber(!e.target.checked)}
                    className="w-4 h-4 rounded border-(--hairline-2) text-(--accent) focus:ring-(--accent)"
                  />
                  <span className="text-sm text-(--ink-soft)">Patient is not the subscriber (dependent)</span>
                </label>

                {!isSubscriber && (
                  <div className="p-4 bg-(--surface-2) rounded-xl border border-(--hairline-2)/30 space-y-4">
                    <h4 className="text-sm font-semibold text-(--ink-soft)">Subscriber Information</h4>
                    <div className="grid grid-cols-2 gap-4">
                      <div>
                        <label className="block text-xs text-(--ink-soft) mb-1">Subscriber First Name *</label>
                        <input
                          type="text"
                          value={subscriberFirstName}
                          onChange={(e) => setSubscriberFirstName(e.target.value)}
                          className="w-full px-3 py-2 bg-(--surface-2) border border-(--hairline-2)/50 rounded-xl text-(--ink) text-sm focus:border-(--accent)/50 focus:ring-1 focus:ring-(--accent-soft) focus:outline-none"
                          required
                        />
                      </div>
                      <div>
                        <label className="block text-xs text-(--ink-soft) mb-1">Subscriber Last Name *</label>
                        <input
                          type="text"
                          value={subscriberLastName}
                          onChange={(e) => setSubscriberLastName(e.target.value)}
                          className="w-full px-3 py-2 bg-(--surface-2) border border-(--hairline-2)/50 rounded-xl text-(--ink) text-sm focus:border-(--accent)/50 focus:ring-1 focus:ring-(--accent-soft) focus:outline-none"
                          required
                        />
                      </div>
                      <div>
                        <label className="block text-xs text-(--ink-soft) mb-1">Subscriber DOB</label>
                        <input
                          type="date"
                          value={subscriberDob}
                          onChange={(e) => setSubscriberDob(e.target.value)}
                          className="w-full px-3 py-2 bg-(--surface-2) border border-(--hairline-2)/50 rounded-xl text-(--ink) text-sm focus:border-(--accent)/50 focus:ring-1 focus:ring-(--accent-soft) focus:outline-none"
                        />
                      </div>
                      <div>
                        <label className="block text-xs text-(--ink-soft) mb-1">Relationship</label>
                        <Select value={relationship} onValueChange={setRelationship}>
                          <SelectTrigger className="w-full px-3 py-2 bg-(--surface-2) border border-(--hairline-2)/50 rounded-xl text-(--ink) text-sm focus:border-(--accent)/50 focus:ring-1 focus:ring-(--accent-soft) focus:outline-none">
                            <SelectValue placeholder="Select relationship" />
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="spouse">Spouse</SelectItem>
                            <SelectItem value="child">Child</SelectItem>
                            <SelectItem value="other">Other</SelectItem>
                          </SelectContent>
                        </Select>
                      </div>
                    </div>
                  </div>
                )}
              </div>

              {/* Error */}
              {error && (
                <div className="p-3 bg-(--crit-soft) border border-(--crit-line) rounded-xl flex items-center gap-2 text-(--crit) text-sm">
                  <AlertCircle className="w-4 h-4 flex-shrink-0" />
                  {error}
                </div>
              )}

              {/* Submit */}
              <div className="flex justify-end gap-3 pt-4 border-t border-(--hairline-2)">
                <button
                  type="button"
                  onClick={onClose}
                  className="px-4 py-2 text-sm font-medium text-(--ink-soft) hover:text-(--ink) transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="inline-flex items-center gap-2 px-6 py-2 bg-gradient-to-r from-green-500 to-emerald-500 hover:from-green-400 hover:to-emerald-400 text-(--ink) font-semibold rounded-xl shadow-lg shadow-green-500/25 disabled:opacity-50 disabled:cursor-not-allowed transition-all"
                >
                  {isSubmitting ? (
                    <>
                      <Loader2 className="w-4 h-4 animate-spin" />
                      Checking...
                    </>
                  ) : (
                    <>
                      <Shield className="w-4 h-4" />
                      Run VOB Check
                    </>
                  )}
                </button>
              </div>
            </form>
          ) : (
            /* Result View */
            <div className="space-y-6">
              {result?.success ? (
                <>
                  {/* Result Banner. Uses the shared getCoverageStatusUI helper so
                      Mixed/Unknown render as amber NEEDS FOLLOW-UP and Payer
                      Rejected (AAA error) renders as red PAYER REJECTED — instead
                      of being collapsed into the binary Active/Inactive that the
                      old inline ternary would produce. */}
                  {(() => {
                    const { label, textColor } = getCoverageStatusUI(result)
                    const isActive = label === 'ACTIVE'
                    const isAmber = textColor === 'text-amber-400'
                    const bg = isActive
                      ? 'bg-gradient-to-r from-green-500/20 to-emerald-500/10 border-(--ok-line)'
                      : isAmber
                      ? 'bg-gradient-to-r from-amber-500/20 to-yellow-500/10 border-(--warn-line)'
                      : 'bg-gradient-to-r from-red-500/20 to-orange-500/10 border-(--crit-line)'
                    const tokenColor = isActive ? 'text-(--ok)' : isAmber ? 'text-(--warn)' : 'text-(--crit)'
                    const Icon = isActive ? CheckCircle : isAmber ? AlertCircle : XCircle
                    return (
                      <div className={`rounded-xl p-4 border-2 ${bg}`}>
                        <div className="flex items-center gap-3">
                          <Icon className={`w-8 h-8 ${tokenColor}`} />
                          <div>
                            <p className={`text-xl font-bold ${tokenColor}`}>{label}</p>
                            <p className="text-sm text-(--ink-soft)">
                              {result.payer_name} • {result.plan_name || 'Plan'}
                            </p>
                          </div>
                        </div>
                      </div>
                    )
                  })()}

                  {/* Payer Rejected — supplementary details. Shows the AAA code
                      and Stedi's resolution hint so the agent knows exactly what
                      to fix (member ID, name, DOB, NPI, etc.) before re-running. */}
                  {(result.coverage_status || '').toLowerCase() === 'payer rejected' && (
                    <div className="p-4 bg-(--crit-soft) border border-(--crit-line) rounded-xl">
                      <div className="flex items-start gap-3">
                        <AlertCircle className="w-4 h-4 text-(--crit) mt-0.5 flex-shrink-0" />
                        <div className="flex-1 space-y-2 text-sm">
                          <p className="text-(--crit) font-medium">
                            {result.payer_error_user_message
                              || result.payer_error_description
                              || 'The payer rejected the eligibility lookup. Verify the entered patient and policy details, then re-run.'}
                          </p>
                          <div className="flex items-center gap-2 flex-wrap text-xs">
                            {result.payer_error_code && (
                              <span className="font-mono px-2 py-0.5 rounded bg-(--crit-soft) text-(--crit)">
                                AAA {result.payer_error_code}
                              </span>
                            )}
                            {result.payer_error_location && (
                              <span className="px-2 py-0.5 rounded bg-navy-700 text-(--ink-soft)">
                                Location: {result.payer_error_location}
                              </span>
                            )}
                          </div>
                          {result.payer_error_resolution && (
                            <details className="text-xs text-(--ink-soft)">
                              <summary className="cursor-pointer text-(--ink-soft) hover:text-(--ink)">
                                Resolution hint from Stedi
                              </summary>
                              <p className="mt-2 whitespace-pre-line pl-2 border-l border-navy-600">
                                {result.payer_error_resolution}
                              </p>
                            </details>
                          )}
                        </div>
                      </div>
                    </div>
                  )}

                  {/*
                    Subscriber-vs-patient mismatch banner. When the 271's
                    subscriber name doesn't share a surname with the entered
                    patient, the policy is most likely held by someone else
                    (parent, spouse). Surfacing this at the moment of
                    verification — the UI used to silently store the entered
                    name and return Active without any indication that the
                    benefits returned belong to a different person on the
                    plan.
                  */}
                  {result.subscriber_name && (() => {
                    // 271 NM103/NM104 segments arrive in two common shapes:
                    //   "LAST, FIRST [MIDDLE]"  (Aetna, BCBS often)
                    //   "FIRST [MIDDLE] LAST [SUFFIX]"
                    // Comma-form: take the part before the comma, then its last
                    // token (handles unusual "LAST FIRST, JR" too). Otherwise
                    // strip a known suffix off the tail before taking the last
                    // token. Without these, "SMITH, JOHN" yields "JOHN" and
                    // "JOHN SMITH JR" yields "JR" — both false-positive mismatches.
                    const SUFFIX_RE = /^(JR|SR|II|III|IV|V|MD|DO|PHD|ESQ)\.?$/i
                    const raw = result.subscriber_name.trim()
                    let surnamePart: string
                    if (raw.includes(',')) {
                      surnamePart = raw.split(',')[0]
                    } else {
                      const tokens = raw.split(/\s+/).filter(t => !SUFFIX_RE.test(t))
                      surnamePart = tokens.length ? tokens.join(' ') : raw
                    }
                    const subscriberLast = surnamePart
                      .trim()
                      .split(/\s+/)
                      .pop()
                      ?.toUpperCase() || ''
                    const enteredLast = lastName.trim().toUpperCase()
                    const mismatch = subscriberLast && enteredLast && subscriberLast !== enteredLast
                    return (
                      <div className={`rounded-xl p-3 border ${
                        mismatch
                          ? 'bg-(--warn-soft) border-(--warn-line)'
                          : 'bg-(--surface-2) border-(--hairline-2)/30'
                      }`}>
                        <div className="flex items-start gap-2">
                          {mismatch && <AlertCircle className="w-4 h-4 text-(--warn) shrink-0 mt-0.5" />}
                          <div className="text-sm">
                            <p className="text-(--ink-soft)">
                              <span className="text-(--ink-mute)">Policy subscriber:</span>{' '}
                              <span className={mismatch ? 'text-(--warn) font-semibold' : 'text-(--ink)'}>
                                {result.subscriber_name}
                              </span>
                            </p>
                            {mismatch && (
                              <p className="text-xs text-(--warn) mt-1">
                                Subscriber surname differs from the entered patient ({lastName}). The policy is likely held by someone other than the patient — confirm the dependent relationship was set correctly.
                              </p>
                            )}
                          </div>
                        </div>
                      </div>
                    )
                  })()}

                  {/* In-Network Benefits Summary */}
                  <div>
                    <p className="text-xs font-semibold text-(--accent) uppercase tracking-wider mb-2">In-Network</p>
                    <div className="grid grid-cols-2 gap-4">
                      <div className="bg-(--surface-2) rounded-xl p-4 border border-(--hairline-2)/30">
                        <p className="text-xs text-(--ink-mute) uppercase tracking-wider mb-1">Deductible Remaining</p>
                        <p className="text-2xl font-bold text-(--accent)">
                          {result.ind_deductible_remaining != null ? `$${result.ind_deductible_remaining.toLocaleString()}` : '—'}
                        </p>
                      </div>
                      <div className="bg-(--surface-2) rounded-xl p-4 border border-(--hairline-2)/30">
                        <p className="text-xs text-(--ink-mute) uppercase tracking-wider mb-1">OOP Remaining</p>
                        <p className="text-2xl font-bold text-(--accent-2)">
                          {result.ind_oop_remaining != null ? `$${result.ind_oop_remaining.toLocaleString()}` : '—'}
                        </p>
                      </div>
                      <div className="bg-(--surface-2) rounded-xl p-4 border border-(--hairline-2)/30">
                        <p className="text-xs text-(--ink-mute) uppercase tracking-wider mb-1">Copay</p>
                        <p className="text-2xl font-bold text-(--ok)">
                          {result.copay_amount != null ? `$${result.copay_amount.toLocaleString()}` : '—'}
                        </p>
                      </div>
                      <div className="bg-(--surface-2) rounded-xl p-4 border border-(--hairline-2)/30">
                        <p className="text-xs text-(--ink-mute) uppercase tracking-wider mb-1">Coinsurance</p>
                        <p className="text-2xl font-bold text-(--warn)">
                          {result.coinsurance_percent != null ? `${result.coinsurance_percent}%` : '—'}
                        </p>
                      </div>
                    </div>
                  </div>

                  {/*
                    Out-of-Network. Always renders a YES/NO header so the
                    biller doesn't have to guess whether the absence of an
                    OON panel means "no OON benefits exist" or "we just
                    didn't parse them." Many Aetna POS plans return OON only
                    at the family level (with `coverageLevelCode: FAM` and
                    `inPlanNetworkIndicatorCode: N`) — the individual fields
                    stay null and a strict-individual check would hide a
                    populated family deductible. Display individual when
                    available, otherwise fall back to family with a
                    "(Family)" label.
                  */}
                  {(() => {
                    const oonDed = result.ind_deductible_oon_remaining ?? result.fam_deductible_oon_remaining
                    const oonDedIsFamily = result.ind_deductible_oon_remaining == null && result.fam_deductible_oon_remaining != null
                    const oonOop = result.ind_oop_oon_remaining ?? result.fam_oop_oon_remaining
                    const oonOopIsFamily = result.ind_oop_oon_remaining == null && result.fam_oop_oon_remaining != null
                    const hasAnyOon = oonDed != null || oonOop != null || result.copay_oon_amount != null || result.coinsurance_oon_percent != null
                    return (
                      <div>
                        <div className="flex items-center justify-between mb-2">
                          <p className="text-xs font-semibold text-orange-400 uppercase tracking-wider">Out-of-Network</p>
                          <span
                            className={`px-2 py-0.5 rounded text-xs font-bold uppercase tracking-wider border ${
                              hasAnyOon
                                ? 'bg-(--ok-soft) text-(--ok) border-(--ok-line)'
                                : 'bg-(--crit-soft) text-(--crit) border-(--crit-line)'
                            }`}
                            title={hasAnyOon ? 'Out-of-network benefits are present on this plan' : 'No out-of-network benefits returned by the payer'}
                          >
                            OON benefits: {hasAnyOon ? 'YES' : 'NO'}
                          </span>
                        </div>
                        {!hasAnyOon && (
                          <p className="text-xs text-(--ink-mute) italic">
                            The payer returned no out-of-network coverage values. This plan likely has no OON benefits, or the payer's eligibility response did not include them.
                          </p>
                        )}
                        {hasAnyOon && (
                        <div className="grid grid-cols-2 gap-4">
                          <div className="bg-navy-800/60 rounded-xl p-4 border border-navy-600/30">
                            <p className="text-xs text-gray-500 uppercase tracking-wider mb-1">
                              Deductible Remaining{oonDedIsFamily && <span className="ml-1 text-gray-600 normal-case">(Family)</span>}
                            </p>
                            <p className="text-2xl font-bold text-cyan-400">
                              {oonDed != null ? `$${oonDed.toLocaleString()}` : '—'}
                            </p>
                          </div>
                          <div className="bg-navy-800/60 rounded-xl p-4 border border-navy-600/30">
                            <p className="text-xs text-gray-500 uppercase tracking-wider mb-1">
                              OOP Remaining{oonOopIsFamily && <span className="ml-1 text-gray-600 normal-case">(Family)</span>}
                            </p>
                            <p className="text-2xl font-bold text-purple-400">
                              {oonOop != null ? `$${oonOop.toLocaleString()}` : '—'}
                            </p>
                          </div>
                          <div className="bg-navy-800/60 rounded-xl p-4 border border-navy-600/30">
                            <p className="text-xs text-gray-500 uppercase tracking-wider mb-1">Copay</p>
                            <p className="text-2xl font-bold text-green-400">
                              {result.copay_oon_amount != null ? `$${result.copay_oon_amount.toLocaleString()}` : '—'}
                            </p>
                          </div>
                          <div className="bg-navy-800/60 rounded-xl p-4 border border-navy-600/30">
                            <p className="text-xs text-gray-500 uppercase tracking-wider mb-1">Coinsurance</p>
                            <p className="text-2xl font-bold text-amber-400">
                              {result.coinsurance_oon_percent != null ? `${result.coinsurance_oon_percent}%` : '—'}
                            </p>
                          </div>
                        </div>
                        )}
                      </div>
                    )
                  })()}

                  {/* Prior Auth */}
                  {result.prior_auth_required !== null && (
                    <div className={`p-4 rounded-xl border ${
                      result.prior_auth_required
                        ? 'bg-(--warn-soft) border-(--warn-line)'
                        : 'bg-(--ok-soft) border-(--ok-line)'
                    }`}>
                      <div className="flex items-center gap-2">
                        <AlertCircle className={`w-5 h-5 ${result.prior_auth_required ? 'text-(--warn)' : 'text-(--ok)'}`} />
                        <span className={`font-semibold ${result.prior_auth_required ? 'text-(--warn)' : 'text-(--ok)'}`}>
                          Prior Authorization: {result.prior_auth_required ? 'Required' : 'Not Required'}
                        </span>
                      </div>
                    </div>
                  )}

                  {/* Add-to-queue action — no VOB record is created until the
                      user explicitly clicks. Replaces the previous behavior
                      where every check auto-routed to the biller queue.
                      Non-Active responses (AAA rejected, Mixed, Unknown,
                      Inactive) also get a "Re-run" affordance — the agent
                      can correct inputs and try again without reopening. */}
                  <div className="space-y-2 pt-2 border-t border-(--hairline-2)">
                    <p className="text-xs text-(--ink-mute) text-center">
                      Eligibility data has been saved to this prospect. Send this VOB to the biller queue, or re-run with corrections.
                    </p>
                    {addedVobId ? (
                      <div className="flex items-center justify-center gap-2 px-4 py-2 rounded-xl bg-(--ok-soft) border border-(--ok-line) text-(--ok) text-sm">
                        <CheckCircle className="w-4 h-4" />
                        Added to VOB Queue
                      </div>
                    ) : (
                      <div className="flex gap-2">
                        {result?.is_active !== true && (
                          <button
                            onClick={handleTryAgain}
                            className="flex-1 inline-flex items-center justify-center gap-2 px-4 py-2 bg-(--surface-3) hover:bg-(--surface-3)/70 text-(--ink-soft) hover:text-(--ink) font-medium rounded-xl border border-(--hairline-2) transition-colors"
                          >
                            <RefreshCw className="w-4 h-4" />
                            Re-run
                          </button>
                        )}
                        <button
                          onClick={handleAddToQueue}
                          disabled={isAddingToQueue}
                          className="flex-1 inline-flex items-center justify-center gap-2 px-4 py-2 bg-gradient-to-r from-green-500 to-emerald-500 hover:from-green-400 hover:to-emerald-400 text-(--ink) font-semibold rounded-xl shadow-lg shadow-green-500/25 disabled:opacity-50 disabled:cursor-not-allowed transition-all"
                        >
                          {isAddingToQueue ? (
                            <>
                              <Loader2 className="w-4 h-4 animate-spin" />
                              Adding…
                            </>
                          ) : (
                            <>
                              <Shield className="w-4 h-4" />
                              Add to VOB Queue
                            </>
                          )}
                        </button>
                      </div>
                    )}
                    {addQueueError && (
                      <div className="px-3 py-2 bg-(--crit-soft) border border-(--crit-line) rounded-xl flex items-center gap-2 text-(--crit) text-xs">
                        <AlertCircle className="w-4 h-4 shrink-0" />
                        {addQueueError}
                      </div>
                    )}
                  </div>
                </>
              ) : (
                /* Error result — Stedi exception or empty payer response.
                   Stays visible (no auto-dismiss) and shows what was
                   submitted so the agent can spot data entry issues
                   without retyping the whole form. */
                <div className="space-y-4">
                  <div className="rounded-xl p-4 border-2 bg-gradient-to-r from-red-500/20 to-orange-500/10 border-(--crit-line)">
                    <div className="flex items-start gap-3">
                      <XCircle className="w-8 h-8 text-(--crit) shrink-0 mt-0.5" />
                      <div className="flex-1">
                        <p className="text-xl font-bold text-(--crit)">VOB Check Failed</p>
                        <p className="text-sm text-(--ink-soft) mt-1">
                          {result?.error_message
                            || 'The eligibility lookup couldn\'t complete. The payer may be temporarily unavailable, or the submitted details may need correction.'}
                        </p>
                      </div>
                    </div>
                  </div>

                  <div className="bg-(--surface-2) rounded-xl p-4 border border-(--hairline-2)/30">
                    <p className="text-xs text-(--ink-mute) uppercase tracking-wider font-semibold mb-2">What you submitted</p>
                    <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
                      <div>
                        <dt className="text-xs text-(--ink-mute)">Patient</dt>
                        <dd className="text-(--ink)">{firstName} {lastName}</dd>
                      </div>
                      <div>
                        <dt className="text-xs text-(--ink-mute)">Date of Birth</dt>
                        <dd className="text-(--ink)">{dateOfBirth || '—'}</dd>
                      </div>
                      <div>
                        <dt className="text-xs text-(--ink-mute)">Payer</dt>
                        <dd className="text-(--ink)">{selectedPayer?.name || '—'}</dd>
                      </div>
                      <div>
                        <dt className="text-xs text-(--ink-mute)">Member ID</dt>
                        <dd className="text-(--ink) font-mono">{memberId || '—'}</dd>
                      </div>
                      {groupNumber && (
                        <div>
                          <dt className="text-xs text-(--ink-mute)">Group #</dt>
                          <dd className="text-(--ink) font-mono">{groupNumber}</dd>
                        </div>
                      )}
                      {!isSubscriber && (
                        <div className="col-span-2">
                          <dt className="text-xs text-(--ink-mute)">Subscriber ({relationship})</dt>
                          <dd className="text-(--ink)">{subscriberFirstName} {subscriberLastName}</dd>
                        </div>
                      )}
                    </dl>
                  </div>

                  <details className="bg-(--surface-2) rounded-xl border border-(--hairline-2)/30">
                    <summary className="cursor-pointer px-4 py-3 text-sm text-(--ink-soft) hover:text-(--ink) select-none">
                      Common causes
                    </summary>
                    <ul className="px-4 pb-4 text-xs text-(--ink-soft) space-y-1.5 list-disc list-inside">
                      <li>Payer endpoint timed out — wait a minute and try again</li>
                      <li>Member ID format mismatch (some payers require a leading prefix)</li>
                      <li>Patient DOB or name doesn't match what the payer has on file</li>
                      <li>Wrong payer selected — confirm the carrier (Aetna vs. Aetna Better Health, etc.)</li>
                      <li>Payer's eligibility service is temporarily down</li>
                    </ul>
                  </details>

                  <div className="flex gap-3 pt-2 border-t border-(--hairline-2)">
                    <button
                      onClick={onClose}
                      className="flex-1 px-4 py-2 bg-(--surface-3) hover:bg-(--surface-3)/70 text-(--ink-soft) hover:text-(--ink) font-medium rounded-xl transition-colors"
                    >
                      Cancel
                    </button>
                    <button
                      onClick={handleTryAgain}
                      className="flex-1 inline-flex items-center justify-center gap-2 px-4 py-2 bg-gradient-to-r from-green-500 to-emerald-500 hover:from-green-400 hover:to-emerald-400 text-(--ink) font-semibold rounded-xl shadow-lg shadow-green-500/25 transition-all"
                    >
                      <RefreshCw className="w-4 h-4" />
                      Try Again
                    </button>
                  </div>
                </div>
              )}

              {/* Close Button */}
              <div className="flex justify-center pt-4 border-t border-(--hairline-2)">
                <button
                  onClick={onClose}
                  className="px-6 py-2 bg-gradient-to-r border border-(--accent-line) text-(--accent) font-medium rounded-xl hover:border-(--accent)/50 transition-all"
                >
                  Close
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

export default RunVobCheckModal
