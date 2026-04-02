import { useState, useEffect, useCallback, useMemo } from 'react'
import {
  Check,
  ListChecks,
  AlertTriangle,
  Loader2,
  Sparkles,
  Info,
  Database,
  CheckCircle2,
  BarChart3,
  Tags,
  Plus,
  X,
  ChevronDown,
  ChevronUp,
  Save,
  RefreshCw,
  Undo2,
  Trash2,
} from 'lucide-react'
import { cn } from '../../lib/utils'
import { SearchableSelect, type SearchableSelectOption } from '../../components/ui/SearchableSelect'
import {
  saasApi,
  type SalesforceFieldsResponse,
  type StandardConcept,
  type CurrentMapping,
  type PicklistValuesResponse,
  type StandardStageInfo,
  type SalesforceMappingStatusResponse,
  type LeadSourceGroup,
  type LeadSourceValue,
} from '../../services/saasApi'

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

const STAGE_FUZZY_MAP: Record<string, string> = {
  // New
  // "new" is auto-calculated (total count) — no fuzzy mapping needed
  // Pending VOB
  'pending vob': 'pending_vob',
  vob: 'pending_vob',
  'sent for vob': 'pending_vob',
  // Referred Out (branches off from Pending VOB)
  'referred out': 'referred_out',
  referral: 'referred_out',
  'referred to': 'referred_out',
  // Viable VOB
  'viable vob': 'viable_vob',
  'viable_vob': 'viable_vob',
  'viable vob responsive': 'viable_vob',
  'vob approved': 'viable_vob',
  // Pitched
  pitched: 'pitched',
  'pending admit': 'pitched',
  'pending admission': 'pitched',
  // Admitted
  admitted: 'admitted',
  'closed won': 'admitted',
}

const SOURCE_FUZZY_MAP: Record<string, string> = {
  google: 'google_ads',
  adwords: 'google_ads',
  gclid: 'google_ads',
  'google ads': 'google_ads',
  'google cpc': 'google_ads',
  ppc: 'google_ads',
  facebook: 'meta_ads',
  meta: 'meta_ads',
  instagram: 'meta_ads',
  fbclid: 'meta_ads',
  'meta ads': 'meta_ads',
  'facebook ads': 'meta_ads',
  'fb ads': 'meta_ads',
}

function fuzzyMatchStage(value: string): string {
  const lower = value.toLowerCase().trim()
  if (STAGE_FUZZY_MAP[lower]) return STAGE_FUZZY_MAP[lower]
  for (const [pattern, stage] of Object.entries(STAGE_FUZZY_MAP)) {
    if (lower.includes(pattern) || pattern.includes(lower)) return stage
  }
  return ''
}

function fuzzyMatchSource(value: string): string {
  const lower = value.toLowerCase().trim()
  if (SOURCE_FUZZY_MAP[lower]) return SOURCE_FUZZY_MAP[lower]
  for (const [pattern, group] of Object.entries(SOURCE_FUZZY_MAP)) {
    if (lower.includes(pattern) || pattern.includes(lower)) return group
  }
  return ''
}

// ---------------------------------------------------------------------------
// Section status badge
// ---------------------------------------------------------------------------

function StatusBadge({ status }: { status: 'complete' | 'partial' | 'empty' | 'unavailable' }) {
  if (status === 'complete') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-emerald-500/15 text-emerald-400 border border-emerald-500/20">
        <CheckCircle2 className="w-3 h-3" /> Complete
      </span>
    )
  }
  if (status === 'partial') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-amber-500/15 text-amber-400 border border-amber-500/20">
        <AlertTriangle className="w-3 h-3" /> Incomplete
      </span>
    )
  }
  if (status === 'unavailable') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-gray-500/15 text-gray-500 border border-gray-500/20">
        Not Available
      </span>
    )
  }
  return (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-gray-500/15 text-gray-400 border border-gray-500/20">
      Not Configured
    </span>
  )
}

// ---------------------------------------------------------------------------
// Collapsible Section wrapper
// ---------------------------------------------------------------------------

function MappingSection({
  icon: Icon,
  iconColor,
  title,
  description,
  status,
  isOpen,
  onToggle,
  progress,
  saving,
  dirty,
  onSave,
  onUndo,
  children,
}: {
  icon: React.ComponentType<{ className?: string }>
  iconColor: string
  title: string
  description: string
  status: 'complete' | 'partial' | 'empty' | 'unavailable'
  isOpen: boolean
  onToggle: () => void
  progress?: { mapped: number; total: number }
  saving?: boolean
  dirty?: boolean
  onSave?: () => void
  onUndo?: () => void
  children: React.ReactNode
}) {
  const isDisabled = status === 'unavailable'

  return (
    <div className={cn(
      'rounded-2xl border transition-all duration-200',
      isOpen
        ? 'border-navy-600/50 bg-gradient-to-br from-navy-800/80 to-navy-900/50 shadow-lg shadow-black/10'
        : 'border-navy-700/30 bg-navy-900/30 hover:border-navy-600/40',
      isDisabled && 'opacity-50'
    )}>
      {/* Header */}
      <button
        onClick={isDisabled ? undefined : onToggle}
        disabled={isDisabled}
        className={cn(
          'w-full flex items-center gap-4 p-5 text-left transition-colors',
          !isDisabled && 'cursor-pointer'
        )}
      >
        <div className={cn('w-10 h-10 rounded-xl flex items-center justify-center shrink-0', iconColor)}>
          <Icon className="w-5 h-5 text-white" />
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2.5">
            <h3 className="text-base font-semibold text-white">{title}</h3>
            <StatusBadge status={status} />
          </div>
          <p className="text-xs text-gray-400 mt-0.5">{description}</p>
        </div>
        {progress && !isDisabled && (
          <div className="hidden sm:flex items-center gap-2 shrink-0">
            <div className="w-20 h-1.5 bg-navy-700/50 rounded-full overflow-hidden">
              <div
                className="h-full bg-gradient-to-r from-cyan-500 to-blue-500 rounded-full transition-all duration-500"
                style={{ width: `${progress.total > 0 ? (progress.mapped / progress.total) * 100 : 0}%` }}
              />
            </div>
            <span className="text-[11px] text-gray-500 tabular-nums w-12 text-right">
              {progress.mapped}/{progress.total}
            </span>
          </div>
        )}
        {!isDisabled && (
          isOpen ? <ChevronUp className="w-4 h-4 text-gray-500 shrink-0" /> : <ChevronDown className="w-4 h-4 text-gray-500 shrink-0" />
        )}
      </button>

      {/* Content */}
      {isOpen && !isDisabled && (
        <div className="px-5 pb-5 border-t border-navy-700/30">
          <div className="pt-5">
            {children}
          </div>

          {/* Save bar */}
          {onSave && (
            <div className="flex items-center justify-between mt-6 pt-4 border-t border-navy-700/30">
              <div className="text-xs text-gray-500">
                {dirty ? 'You have unsaved changes' : 'All changes saved'}
              </div>
              <div className="flex items-center gap-2">
                {onUndo && dirty && (
                  <button
                    onClick={onUndo}
                    disabled={saving}
                    className="flex items-center gap-1.5 px-3 py-2 text-sm font-medium rounded-xl bg-navy-800/50 text-gray-400 border border-navy-700/30 hover:text-white hover:border-navy-600/50 transition-all"
                  >
                    <Undo2 className="w-3.5 h-3.5" /> Undo
                  </button>
                )}
                <button
                  onClick={onSave}
                  disabled={saving || !dirty}
                  className={cn(
                    'flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded-xl transition-all',
                    dirty
                      ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/30 hover:bg-cyan-500/30'
                      : 'bg-navy-800/50 text-gray-500 border border-navy-700/30 cursor-not-allowed'
                  )}
                >
                  {saving ? (
                    <><Loader2 className="w-3.5 h-3.5 animate-spin" /> Saving...</>
                  ) : (
                    <><Save className="w-3.5 h-3.5" /> Save Changes</>
                  )}
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Main Component (exported as SalesforceMappingPanel for settings tab)
// ---------------------------------------------------------------------------

export function SalesforceMappingPanel() {
  // Section open state
  const [openSections, setOpenSections] = useState<Record<string, boolean>>({
    fields: true,
    'lead-stages': false,
    'opp-stages': false,
    'lead-sources': false,
  })

  const toggleSection = (key: string) => {
    setOpenSections(prev => ({ ...prev, [key]: !prev[key] }))
  }

  // Data state
  const [fieldsData, setFieldsData] = useState<SalesforceFieldsResponse | null>(null)
  const [picklistData, setPicklistData] = useState<PicklistValuesResponse | null>(null)
  const [mappingStatus, setMappingStatus] = useState<SalesforceMappingStatusResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [discoveryPending, setDiscoveryPending] = useState(false)
  const [discoveryAttempts, setDiscoveryAttempts] = useState(0)

  // Field mapping state
  const [fieldMappings, setFieldMappings] = useState<Record<string, string>>({})
  const [initialFieldMappings, setInitialFieldMappings] = useState<Record<string, string>>({})
  const [sameAsPhone, setSameAsPhone] = useState(false)
  const [initialSameAsPhone, setInitialSameAsPhone] = useState(false)

  // Lead stage mapping state
  const [stageMappings, setStageMappings] = useState<Record<string, string>>({})
  const [initialStageMappings, setInitialStageMappings] = useState<Record<string, string>>({})

  // Opportunity stage mapping state
  const [hasOppObject, setHasOppObject] = useState(false)
  const [oppStageFieldId, setOppStageFieldId] = useState<number | null>(null)
  const [oppPicklistData, setOppPicklistData] = useState<PicklistValuesResponse | null>(null)
  const [oppStageMappings, setOppStageMappings] = useState<Record<string, string>>({})
  const [initialOppStageMappings, setInitialOppStageMappings] = useState<Record<string, string>>({})

  // Lead source mapping state
  const [leadSourceGroups, setLeadSourceGroups] = useState<LeadSourceGroup[]>([])
  const [leadSourceValues, setLeadSourceValues] = useState<LeadSourceValue[]>([])
  const [leadSourceMappings, setLeadSourceMappings] = useState<Record<string, string>>({})
  const [initialLeadSourceMappings, setInitialLeadSourceMappings] = useState<Record<string, string>>({})
  const [showCreateGroup, setShowCreateGroup] = useState(false)
  const [newGroupLabel, setNewGroupLabel] = useState('')
  const [creatingGroup, setCreatingGroup] = useState(false)

  // Per-section save state
  const [savingSection, setSavingSection] = useState<string | null>(null)
  const [sectionSuccess, setSectionSuccess] = useState<string | null>(null)
  const [sectionError, setSectionError] = useState<string | null>(null)

  // Dirty tracking
  const fieldsDirty = JSON.stringify(fieldMappings) !== JSON.stringify(initialFieldMappings) || sameAsPhone !== initialSameAsPhone
  const stagesDirty = JSON.stringify(stageMappings) !== JSON.stringify(initialStageMappings)
  const oppStagesDirty = JSON.stringify(oppStageMappings) !== JSON.stringify(initialOppStageMappings)
  const sourcesDirty = JSON.stringify(leadSourceMappings) !== JSON.stringify(initialLeadSourceMappings)

  // ---------------------------------------------------------------------------
  // Load data
  // ---------------------------------------------------------------------------

  const loadData = useCallback(async () => {
    setLoading(true)
    setError(null)
    setDiscoveryPending(false)
    try {
      const [fields, status] = await Promise.all([
        saasApi.getSalesforceFields('Lead'),
        saasApi.getSalesforceMappingStatus(),
      ])
      setFieldsData(fields)
      setMappingStatus(status)
      setDiscoveryAttempts(0)

      // Pre-populate field mappings
      const initialMappings: Record<string, string> = {}
      for (const cm of fields.current_mappings) {
        initialMappings[cm.concept] = String(cm.field_id)
      }
      setFieldMappings(initialMappings)
      setInitialFieldMappings(initialMappings)

      // Check same-as-phone
      const callerMapping = fields.current_mappings.find((m) => m.concept === 'caller_phone')
      const phoneMapping = fields.current_mappings.find((m) => m.concept === 'phone')
      const samePhone = !!(callerMapping && phoneMapping && callerMapping.field_id === phoneMapping.field_id)
      setSameAsPhone(samePhone)
      setInitialSameAsPhone(samePhone)

      // Check Opportunity object + opp_stage field ID
      if (status.has_opportunity_object) {
        setHasOppObject(true)
      }
      if (status.opp_stage_field_id) {
        setOppStageFieldId(status.opp_stage_field_id)
      }

      // Load lead source data
      try {
        const [groups, sourcesResp] = await Promise.all([
          saasApi.getLeadSourceGroups(),
          saasApi.getLeadSourceValues(),
        ])
        setLeadSourceGroups(groups)
        setLeadSourceValues(sourcesResp.values)

        const initialSourceMappings: Record<string, string> = {}
        for (const sv of sourcesResp.values) {
          if (sv.mapped_to) {
            initialSourceMappings[sv.value] = sv.mapped_to.group_name
          } else {
            const fuzzy = fuzzyMatchSource(sv.value)
            if (fuzzy) initialSourceMappings[sv.value] = fuzzy
          }
        }
        setLeadSourceMappings(initialSourceMappings)
        setInitialLeadSourceMappings(initialSourceMappings)
      } catch {
        // No lead source field mapped
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to load Salesforce field data'
      if (msg.toLowerCase().includes('not found') || msg.toLowerCase().includes('discovery')) {
        setDiscoveryPending(true)
        setDiscoveryAttempts((prev) => prev + 1)
      } else {
        setError(msg)
      }
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadData()
  }, [loadData])

  // Auto-retry when discovery is pending
  useEffect(() => {
    if (!discoveryPending || discoveryAttempts >= 24) return
    const timer = setTimeout(() => loadData(), 5000)
    return () => clearTimeout(timer)
  }, [discoveryPending, discoveryAttempts, loadData])

  // Load picklist values when lead_status field is selected
  const leadStatusFieldId = fieldMappings['lead_status'] ? Number(fieldMappings['lead_status']) : null

  useEffect(() => {
    if (!leadStatusFieldId) {
      setPicklistData(null)
      return
    }
    const loadPicklist = async () => {
      try {
        const data = await saasApi.getSalesforcePicklistValues(leadStatusFieldId)
        setPicklistData(data)
        const initial: Record<string, string> = {}
        for (const pv of data.values) {
          if (pv.mapped_to) {
            initial[pv.value] = pv.mapped_to
          } else {
            const fuzzy = fuzzyMatchStage(pv.value)
            if (fuzzy) initial[pv.value] = fuzzy
          }
        }
        setStageMappings(initial)
        setInitialStageMappings(initial)
      } catch {
        // No picklist values
      }
    }
    loadPicklist()
  }, [leadStatusFieldId])

  // Load Opportunity stage picklist (oppStageFieldId comes from status response)
  useEffect(() => {
    if (!oppStageFieldId || !hasOppObject) {
      setOppPicklistData(null)
      return
    }
    const loadOppPicklist = async () => {
      try {
        const data = await saasApi.getSalesforcePicklistValues(oppStageFieldId)
        setOppPicklistData(data)
        const initial: Record<string, string> = {}
        for (const pv of data.values) {
          if (pv.mapped_to) {
            initial[pv.value] = pv.mapped_to
          } else {
            const fuzzy = fuzzyMatchStage(pv.value)
            if (fuzzy) initial[pv.value] = fuzzy
          }
        }
        setOppStageMappings(initial)
        setInitialOppStageMappings(initial)
      } catch {
        // No opp stage picklist
      }
    }
    loadOppPicklist()
  }, [oppStageFieldId, hasOppObject])

  // ---------------------------------------------------------------------------
  // Derived state
  // ---------------------------------------------------------------------------

  const requiredConcepts = useMemo(
    () => fieldsData?.standard_concepts.filter((c) => c.required) || [],
    [fieldsData]
  )
  const optionalConcepts = useMemo(
    () => fieldsData?.standard_concepts.filter((c) => !c.required) || [],
    [fieldsData]
  )

  const fieldOptions: SearchableSelectOption[] = useMemo(() => {
    if (!fieldsData) return []
    return fieldsData.fields.map((f) => ({
      value: String(f.id),
      label: `${f.field_label || f.field_api_name}`,
      description: f.field_api_name !== f.field_label ? f.field_api_name : undefined,
      group: f.is_custom ? 'Custom Fields' : 'Standard Fields',
      badge: f.is_custom ? 'Custom' : undefined,
    }))
  }, [fieldsData])

  const requiredComplete = useMemo(() => {
    if (sameAsPhone) return !!fieldMappings['lead_status']
    return requiredConcepts.every((c) => !!fieldMappings[c.key])
  }, [requiredConcepts, fieldMappings, sameAsPhone])

  const stageMappedCount = Object.values(stageMappings).filter((v) => v && v !== 'unmapped').length
  const stageTotalCount = picklistData?.values.length || 0
  const oppStageMappedCount = Object.values(oppStageMappings).filter((v) => v && v !== 'unmapped').length
  const oppStageTotalCount = oppPicklistData?.values.length || 0
  const leadSourceMappedCount = Object.values(leadSourceMappings).filter((v) => v).length
  const leadSourceTotalCount = leadSourceValues.length

  // Section statuses
  const fieldsMappedCount = Object.values(fieldMappings).filter(v => v).length
  const fieldsTotalRequired = requiredConcepts.length
  const fieldsStatus: 'complete' | 'partial' | 'empty' = requiredComplete
    ? 'complete'
    : fieldsMappedCount > 0 ? 'partial' : 'empty'

  const stagesStatus: 'complete' | 'partial' | 'empty' | 'unavailable' = !picklistData
    ? 'unavailable'
    : stageMappedCount === stageTotalCount && stageTotalCount > 0
    ? 'complete'
    : stageMappedCount > 0 ? 'partial' : 'empty'

  const oppStagesStatus: 'complete' | 'partial' | 'empty' | 'unavailable' =
    !hasOppObject ? 'unavailable'
    : !oppPicklistData ? 'unavailable'
    : oppStageMappedCount === oppStageTotalCount && oppStageTotalCount > 0
    ? 'complete'
    : oppStageMappedCount > 0 ? 'partial' : 'empty'

  const sourcesStatus: 'complete' | 'partial' | 'empty' | 'unavailable' =
    leadSourceValues.length === 0 ? 'unavailable'
    : leadSourceMappedCount === leadSourceTotalCount && leadSourceTotalCount > 0
    ? 'complete'
    : leadSourceMappedCount > 0 ? 'partial' : 'empty'

  // ---------------------------------------------------------------------------
  // Helpers
  // ---------------------------------------------------------------------------

  function getAutoDetectedInfo(concept: string): CurrentMapping | undefined {
    return fieldsData?.current_mappings.find((m) => m.concept === concept && m.is_auto_mapped)
  }

  // ---------------------------------------------------------------------------
  // Per-section save handlers
  // ---------------------------------------------------------------------------

  const handleSaveFields = async () => {
    setSavingSection('fields')
    setSectionError(null)
    try {
      const payload = Object.entries(fieldMappings)
        .filter(([, fieldId]) => fieldId)
        .map(([concept, fieldId]) => ({ field_id: Number(fieldId), mapped_to_standard: concept }))
      await saasApi.saveSalesforceFieldMappings(payload, sameAsPhone)
      await saasApi.completeSalesforceMapping()
      setInitialFieldMappings({ ...fieldMappings })
      setInitialSameAsPhone(sameAsPhone)
      setSectionSuccess('fields')
      setTimeout(() => setSectionSuccess(null), 3000)
    } catch (err) {
      setSectionError(err instanceof Error ? err.message : 'Failed to save field mappings')
    } finally {
      setSavingSection(null)
    }
  }

  const handleSaveStages = async () => {
    setSavingSection('lead-stages')
    setSectionError(null)
    try {
      if (leadStatusFieldId && Object.keys(stageMappings).length > 0) {
        const payload = Object.entries(stageMappings)
          .filter(([, stage]) => stage)
          .map(([sourceValue, standardStage]) => ({ source_value: sourceValue, standard_stage: standardStage }))
        await saasApi.saveSalesforceStageMappings(leadStatusFieldId, payload)
      }
      setInitialStageMappings({ ...stageMappings })
      setSectionSuccess('lead-stages')
      setTimeout(() => setSectionSuccess(null), 3000)
    } catch (err) {
      setSectionError(err instanceof Error ? err.message : 'Failed to save lead stage mappings')
    } finally {
      setSavingSection(null)
    }
  }

  const handleSaveOppStages = async () => {
    setSavingSection('opp-stages')
    setSectionError(null)
    try {
      if (oppStageFieldId && Object.keys(oppStageMappings).length > 0) {
        const payload = Object.entries(oppStageMappings)
          .filter(([, stage]) => stage)
          .map(([sourceValue, standardStage]) => ({ source_value: sourceValue, standard_stage: standardStage }))
        await saasApi.saveSalesforceStageMappings(oppStageFieldId, payload)
      }
      setInitialOppStageMappings({ ...oppStageMappings })
      setSectionSuccess('opp-stages')
      setTimeout(() => setSectionSuccess(null), 3000)
    } catch (err) {
      setSectionError(err instanceof Error ? err.message : 'Failed to save opportunity stage mappings')
    } finally {
      setSavingSection(null)
    }
  }

  const handleSaveSources = async () => {
    setSavingSection('lead-sources')
    setSectionError(null)
    try {
      const leadSourceFieldId = fieldMappings['lead_source'] ? Number(fieldMappings['lead_source']) : null
      if (leadSourceFieldId && Object.keys(leadSourceMappings).length > 0) {
        const payload = Object.entries(leadSourceMappings)
          .filter(([, groupName]) => groupName)
          .map(([sourceValue, groupName]) => {
            const group = leadSourceGroups.find((g) => g.group_name === groupName)
            return { source_value: sourceValue, group_name: groupName, group_label: group?.group_label || groupName }
          })
        await saasApi.saveLeadSourceMappings(leadSourceFieldId, payload)
      }
      setInitialLeadSourceMappings({ ...leadSourceMappings })
      setSectionSuccess('lead-sources')
      setTimeout(() => setSectionSuccess(null), 3000)
    } catch (err) {
      setSectionError(err instanceof Error ? err.message : 'Failed to save lead source mappings')
    } finally {
      setSavingSection(null)
    }
  }

  const handleCreateGroup = async () => {
    if (!newGroupLabel.trim()) return
    setCreatingGroup(true)
    try {
      const slug = newGroupLabel.trim().toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '')
      const result = await saasApi.createLeadSourceGroup(slug, newGroupLabel.trim())
      setLeadSourceGroups((prev) => [...prev, result.group])
      setNewGroupLabel('')
      setShowCreateGroup(false)
    } catch (err) {
      console.error('Failed to create group:', err)
    } finally {
      setCreatingGroup(false)
    }
  }

  const handleDeleteGroup = async (groupName: string) => {
    try {
      await saasApi.deleteLeadSourceGroup(groupName)
      setLeadSourceGroups((prev) => prev.filter((g) => g.group_name !== groupName))
      // Unassign any values that were in the deleted group
      setLeadSourceMappings((prev) => {
        const next = { ...prev }
        for (const [k, v] of Object.entries(next)) {
          if (v === groupName) delete next[k]
        }
        return next
      })
    } catch (err) {
      console.error('Failed to delete group:', err)
    }
  }

  const handleFieldChange = useCallback(
    (concept: string, fieldId: string) => {
      setFieldMappings((prev) => ({ ...prev, [concept]: fieldId }))
    },
    []
  )

  // ---------------------------------------------------------------------------
  // Render
  // ---------------------------------------------------------------------------

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center py-16 gap-4">
        <div className="w-12 h-12 rounded-2xl bg-cyan-500/10 flex items-center justify-center">
          <Loader2 className="w-6 h-6 text-cyan-400 animate-spin" />
        </div>
        <div className="text-center">
          <p className="text-sm font-medium text-white">Loading Salesforce data</p>
          <p className="text-xs text-gray-500 mt-1">Fetching fields and current mappings...</p>
        </div>
      </div>
    )
  }

  if (discoveryPending) {
    const timedOut = discoveryAttempts >= 24
    return (
      <div className="flex flex-col items-center justify-center py-16 gap-4">
        <div className="w-12 h-12 rounded-2xl bg-cyan-500/10 flex items-center justify-center">
          {timedOut ? (
            <AlertTriangle className="w-6 h-6 text-amber-400" />
          ) : (
            <Loader2 className="w-6 h-6 text-cyan-400 animate-spin" />
          )}
        </div>
        <div className="text-center max-w-sm">
          <p className="text-sm font-medium text-white">
            {timedOut ? 'Discovery is taking longer than expected' : 'Discovering your Salesforce fields'}
          </p>
          <p className="text-xs text-gray-500 mt-1">
            {timedOut
              ? 'This can happen with large orgs. You can keep waiting or come back later.'
              : 'Scanning your Salesforce org for available fields. This usually takes 30\u201360 seconds.'}
          </p>
          {!timedOut && (
            <div className="flex items-center justify-center gap-2 mt-3">
              <div className="w-32 h-1 bg-navy-800 rounded-full overflow-hidden">
                <div
                  className="h-full bg-cyan-500/60 rounded-full transition-all duration-1000"
                  style={{ width: `${Math.min((discoveryAttempts / 24) * 100, 95)}%` }}
                />
              </div>
            </div>
          )}
          {timedOut && (
            <button
              onClick={() => { setDiscoveryAttempts(0); loadData() }}
              className="mt-3 px-3 py-1.5 text-xs bg-cyan-500/20 text-cyan-300 rounded-lg border border-cyan-500/30 hover:bg-cyan-500/30 transition-colors"
            >
              Keep Waiting
            </button>
          )}
        </div>
      </div>
    )
  }

  if (error) {
    return (
      <div className="flex flex-col items-center justify-center py-16 gap-4">
        <div className="w-12 h-12 rounded-2xl bg-red-500/10 flex items-center justify-center">
          <AlertTriangle className="w-6 h-6 text-red-400" />
        </div>
        <div className="text-center max-w-sm">
          <p className="text-sm font-medium text-white">Failed to load field data</p>
          <p className="text-xs text-gray-500 mt-1">{error}</p>
          <button
            onClick={loadData}
            className="mt-3 flex items-center gap-1.5 px-3 py-1.5 text-xs bg-cyan-500/20 text-cyan-300 rounded-lg border border-cyan-500/30 hover:bg-cyan-500/30 transition-colors mx-auto"
          >
            <RefreshCw className="w-3 h-3" /> Retry
          </button>
        </div>
      </div>
    )
  }

  // Completion overview
  const totalSections = [fieldsStatus, stagesStatus, oppStagesStatus, sourcesStatus].filter(s => s !== 'unavailable').length
  const completeSections = [fieldsStatus, stagesStatus, oppStagesStatus, sourcesStatus].filter(s => s === 'complete').length

  return (
    <div className="space-y-4">
      {/* Overview header */}
      <div className="bg-gradient-to-br from-navy-800/80 to-navy-900/50 rounded-2xl p-5 border border-navy-700/30">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-4">
            <div className="w-12 h-12 rounded-2xl bg-gradient-to-br from-blue-500 to-indigo-600 flex items-center justify-center shadow-lg shadow-blue-500/20">
              <Database className="w-6 h-6 text-white" />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-white">Salesforce Mappings</h2>
              <p className="text-xs text-gray-400 mt-0.5">
                Map your Salesforce fields, pipeline stages, and lead sources to power analytics and reporting.
              </p>
            </div>
          </div>
          <div className="hidden sm:flex items-center gap-3">
            <div className="text-right">
              <p className="text-xs text-gray-500">Configuration</p>
              <p className="text-sm font-semibold text-white">{completeSections} / {totalSections} sections</p>
            </div>
            <div className="w-10 h-10 rounded-xl flex items-center justify-center bg-navy-700/50">
              {completeSections === totalSections ? (
                <CheckCircle2 className="w-5 h-5 text-emerald-400" />
              ) : (
                <span className="text-sm font-bold text-cyan-400">{Math.round((completeSections / totalSections) * 100)}%</span>
              )}
            </div>
          </div>
        </div>

        {mappingStatus?.completed_at && (
          <div className="mt-3 pt-3 border-t border-navy-700/30 flex items-center gap-2">
            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
            <span className="text-xs text-gray-400">
              Last saved {new Date(mappingStatus.completed_at).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' })}
            </span>
          </div>
        )}
      </div>

      {/* Success message */}
      {sectionSuccess && (
        <div className="flex items-center gap-2 p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-emerald-400 text-sm">
          <CheckCircle2 className="w-4 h-4" /> Mappings saved successfully
        </div>
      )}

      {/* Error message */}
      {sectionError && (
        <div className="flex items-center gap-2 p-3 rounded-xl bg-red-500/10 border border-red-500/20 text-red-400 text-sm">
          <AlertTriangle className="w-4 h-4" /> {sectionError}
          <button onClick={() => setSectionError(null)} className="ml-auto text-red-400/60 hover:text-red-400">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Section 1: Field Mapping */}
      <MappingSection
        icon={Database}
        iconColor="bg-gradient-to-br from-cyan-500 to-blue-600"
        title="Field Mapping"
        description="Map Salesforce fields to standard concepts for call matching and lead tracking"
        status={fieldsStatus}
        isOpen={openSections['fields']}
        onToggle={() => toggleSection('fields')}
        progress={{ mapped: fieldsMappedCount, total: fieldsTotalRequired + optionalConcepts.length }}
        saving={savingSection === 'fields'}
        dirty={fieldsDirty}
        onSave={handleSaveFields}
        onUndo={() => { setFieldMappings({ ...initialFieldMappings }); setSameAsPhone(initialSameAsPhone) }}
      >
        {/* Required fields */}
        <div className="mb-6">
          <div className="flex items-center gap-2 mb-3">
            <div className="w-1.5 h-1.5 rounded-full bg-red-400" />
            <h4 className="text-xs font-semibold text-gray-300 uppercase tracking-wider">Required Fields</h4>
            <span className="text-[10px] text-gray-500 ml-1">
              {requiredConcepts.filter(c => fieldMappings[c.key]).length}/{requiredConcepts.length} mapped
            </span>
          </div>
          <div className="space-y-2.5">
            {requiredConcepts.map((concept) => (
              <FieldMappingRow
                key={concept.key}
                concept={concept}
                fieldOptions={fieldOptions}
                value={fieldMappings[concept.key] || ''}
                onChange={(v) => handleFieldChange(concept.key, v)}
                autoDetected={getAutoDetectedInfo(concept.key)}
                sameAsPhone={concept.key === 'caller_phone' ? sameAsPhone : undefined}
                onSameAsPhoneChange={concept.key === 'caller_phone' ? setSameAsPhone : undefined}
              />
            ))}
          </div>
        </div>

        {/* Optional fields */}
        <div>
          <div className="flex items-center gap-2 mb-3">
            <div className="w-1.5 h-1.5 rounded-full bg-gray-500" />
            <h4 className="text-xs font-semibold text-gray-400 uppercase tracking-wider">Optional Fields</h4>
            <span className="text-[10px] text-gray-600 ml-1">Enhance data quality</span>
          </div>
          <div className="space-y-2.5">
            {optionalConcepts.map((concept) => (
              <FieldMappingRow
                key={concept.key}
                concept={concept}
                fieldOptions={fieldOptions}
                value={fieldMappings[concept.key] || ''}
                onChange={(v) => handleFieldChange(concept.key, v)}
                autoDetected={getAutoDetectedInfo(concept.key)}
              />
            ))}
          </div>
        </div>
      </MappingSection>

      {/* Section 2: Lead Stage Mapping */}
      <MappingSection
        icon={ListChecks}
        iconColor="bg-gradient-to-br from-violet-500 to-purple-600"
        title="Lead Stage Mapping"
        description={picklistData
          ? `Map ${stageTotalCount} lead status values to standardized pipeline stages`
          : 'Map lead_status picklist values to funnel stages \u2014 requires lead_status field mapped above'}
        status={stagesStatus}
        isOpen={openSections['lead-stages']}
        onToggle={() => toggleSection('lead-stages')}
        progress={picklistData ? { mapped: stageMappedCount, total: stageTotalCount } : undefined}
        saving={savingSection === 'lead-stages'}
        dirty={stagesDirty}
        onSave={picklistData ? handleSaveStages : undefined}
        onUndo={picklistData ? () => setStageMappings({ ...initialStageMappings }) : undefined}
      >
        {picklistData ? (
          <StageMappingTable
            picklistData={picklistData}
            stageMappings={stageMappings}
            setStageMappings={setStageMappings}

          />
        ) : (
          <div className="flex items-center gap-3 py-6 justify-center text-gray-500">
            <Info className="w-4 h-4" />
            <span className="text-sm">Map the <span className="text-gray-300 font-medium">Lead Status</span> field above to configure stage mappings</span>
          </div>
        )}
      </MappingSection>

      {/* Section 3: Opportunity Stage Mapping */}
      <MappingSection
        icon={BarChart3}
        iconColor="bg-gradient-to-br from-amber-500 to-orange-600"
        title="Opportunity Stage Mapping"
        description={hasOppObject
          ? `Map ${oppStageTotalCount} opportunity stage values to standardized pipeline stages`
          : 'No Opportunity object found in your Salesforce org'}
        status={oppStagesStatus}
        isOpen={openSections['opp-stages']}
        onToggle={() => toggleSection('opp-stages')}
        progress={oppPicklistData ? { mapped: oppStageMappedCount, total: oppStageTotalCount } : undefined}
        saving={savingSection === 'opp-stages'}
        dirty={oppStagesDirty}
        onSave={oppPicklistData ? handleSaveOppStages : undefined}
        onUndo={oppPicklistData ? () => setOppStageMappings({ ...initialOppStageMappings }) : undefined}
      >
        {oppPicklistData ? (
          <StageMappingTable
            picklistData={oppPicklistData}
            stageMappings={oppStageMappings}
            setStageMappings={setOppStageMappings}

          />
        ) : (
          <div className="flex items-center gap-3 py-6 justify-center text-gray-500">
            <Info className="w-4 h-4" />
            <span className="text-sm">
              {hasOppObject
                ? <>Map the <span className="text-gray-300 font-medium">Opp Stage</span> field above to configure opportunity stage mappings</>
                : 'Connect a Salesforce org with Opportunities to enable this section'}
            </span>
          </div>
        )}
      </MappingSection>

      {/* Section 4: Lead Source Mapping */}
      <MappingSection
        icon={Tags}
        iconColor="bg-gradient-to-br from-emerald-500 to-teal-600"
        title="Lead Source Mapping"
        description={leadSourceValues.length > 0
          ? `Map ${leadSourceTotalCount} lead source values to advertising channel groups`
          : 'Map lead_source values to channel groups \u2014 requires lead_source field mapped above'}
        status={sourcesStatus}
        isOpen={openSections['lead-sources']}
        onToggle={() => toggleSection('lead-sources')}
        progress={leadSourceValues.length > 0 ? { mapped: leadSourceMappedCount, total: leadSourceTotalCount } : undefined}
        saving={savingSection === 'lead-sources'}
        dirty={sourcesDirty}
        onSave={leadSourceValues.length > 0 ? handleSaveSources : undefined}
        onUndo={leadSourceValues.length > 0 ? () => setLeadSourceMappings({ ...initialLeadSourceMappings }) : undefined}
      >
        {leadSourceValues.length > 0 ? (
          <LeadSourceMappingTable
            leadSourceValues={leadSourceValues}
            leadSourceGroups={leadSourceGroups}
            leadSourceMappings={leadSourceMappings}
            setLeadSourceMappings={setLeadSourceMappings}
            showCreateGroup={showCreateGroup}
            setShowCreateGroup={setShowCreateGroup}
            newGroupLabel={newGroupLabel}
            setNewGroupLabel={setNewGroupLabel}
            creatingGroup={creatingGroup}
            onCreateGroup={handleCreateGroup}
            onDeleteGroup={handleDeleteGroup}
          />
        ) : (
          <div className="flex items-center gap-3 py-6 justify-center text-gray-500">
            <Info className="w-4 h-4" />
            <span className="text-sm">Map the <span className="text-gray-300 font-medium">Lead Source</span> field above to configure channel group mappings</span>
          </div>
        )}
      </MappingSection>
    </div>
  )
}

// Keep default export for backward compatibility with existing route
export default function SalesforceMappingWizard() {
  return (
    <div className="min-h-screen bg-navy-950">
      <div className="max-w-4xl mx-auto px-4 sm:px-6 py-8">
        <SalesforceMappingPanel />
      </div>
    </div>
  )
}

// =============================================================================
// Field Mapping Row
// =============================================================================

function FieldMappingRow({
  concept,
  fieldOptions,
  value,
  onChange,
  autoDetected,
  sameAsPhone,
  onSameAsPhoneChange,
}: {
  concept: StandardConcept
  fieldOptions: SearchableSelectOption[]
  value: string
  onChange: (value: string) => void
  autoDetected?: CurrentMapping
  sameAsPhone?: boolean
  onSameAsPhoneChange?: React.Dispatch<React.SetStateAction<boolean>>
}) {
  const isCallerPhone = concept.key === 'caller_phone'
  const isDisabledBySameAsPhone = isCallerPhone && sameAsPhone
  const isMapped = !!value && !isDisabledBySameAsPhone

  return (
    <div className={cn(
      'rounded-xl border px-4 py-3 transition-colors',
      isMapped || (isCallerPhone && sameAsPhone)
        ? 'border-emerald-500/15 bg-emerald-500/5'
        : 'border-navy-600/20 bg-navy-900/20'
    )}>
      <div className="flex flex-col sm:flex-row sm:items-center gap-3">
        {/* Left: concept info */}
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2">
            {isMapped || (isCallerPhone && sameAsPhone) ? (
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
            ) : (
              <div className="w-3.5 h-3.5 rounded-full border border-gray-600 shrink-0" />
            )}
            <span className="text-sm font-medium text-white">{concept.label}</span>
            {concept.required && <span className="text-red-400 text-[10px]">Required</span>}
          </div>
          <p className="text-[11px] text-gray-500 mt-0.5 ml-5.5 leading-relaxed">{concept.description}</p>
          {autoDetected && !value && (
            <div className="flex items-center gap-1.5 mt-1.5 ml-5.5">
              <Sparkles className="w-3 h-3 text-cyan-400" />
              <span className="text-[11px] text-cyan-400">
                Suggested: {autoDetected.field_label || autoDetected.field_api_name}
                {autoDetected.mapping_confidence != null && (
                  <span className="text-cyan-500/60 ml-1">({Math.round(autoDetected.mapping_confidence * 100)}%)</span>
                )}
              </span>
            </div>
          )}
        </div>

        {/* Right: field selector */}
        <div className="sm:w-64 shrink-0">
          <SearchableSelect
            options={fieldOptions}
            value={isDisabledBySameAsPhone ? '' : value}
            onChange={onChange}
            placeholder="Select field..."
            disabled={isDisabledBySameAsPhone}
          />
        </div>
      </div>

      {/* Caller phone: same as Phone checkbox */}
      {isCallerPhone && onSameAsPhoneChange && (
        <div className="mt-3 pt-3 border-t border-navy-700/20">
          <label className="flex items-start gap-2.5 cursor-pointer group">
            <input
              type="checkbox"
              checked={sameAsPhone || false}
              onChange={(e) => onSameAsPhoneChange(e.target.checked)}
              className="mt-0.5 w-4 h-4 rounded border-navy-500 bg-navy-800 text-cyan-500 focus:ring-cyan-500/30 focus:ring-offset-0"
            />
            <div>
              <span className="text-sm text-gray-300 group-hover:text-white transition-colors">
                Same as standard Phone field
              </span>
              <p className="text-[11px] text-gray-600 mt-0.5">
                Check this if Lead.Phone already contains the caller's actual phone number
              </p>
            </div>
          </label>

          {!sameAsPhone && (
            <div className="mt-2 flex items-start gap-2 px-3 py-2 rounded-lg bg-amber-500/5 border border-amber-500/10">
              <Info className="w-3.5 h-3.5 text-amber-400 shrink-0 mt-0.5" />
              <p className="text-[11px] text-amber-300/80 leading-relaxed">
                Which field stores the patient's phone number? This is often a custom field
                like "Patient Phone" \u2014 it may not be the standard Phone field.
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

// =============================================================================
// Stage Mapping — group-by-stage with multi-select chips
// =============================================================================

function StageMappingTable({
  picklistData,
  stageMappings,
  setStageMappings,
}: {
  picklistData: PicklistValuesResponse
  stageMappings: Record<string, string>
  setStageMappings: React.Dispatch<React.SetStateAction<Record<string, string>>>
}) {
  // Selected chips waiting to be assigned to a stage
  const [selected, setSelected] = useState<Set<string>>(new Set())

  const orderedStages = useMemo(() => {
    return Object.entries(picklistData.standard_stages)
      .filter(([k]) => k !== 'unmapped' && k !== 'new')
      .sort(([, a], [, b]) => a.order - b.order)
  }, [picklistData.standard_stages])

  const newStageInfo = picklistData.standard_stages['new']

  const valuesByStage = useMemo(() => {
    const map: Record<string, string[]> = {}
    for (const [stageKey] of orderedStages) map[stageKey] = []
    map['unmapped'] = []
    for (const pv of picklistData.values) {
      const assigned = stageMappings[pv.value] || 'unmapped'
      if (!map[assigned]) map[assigned] = []
      map[assigned].push(pv.value)
    }
    return map
  }, [orderedStages, picklistData.values, stageMappings])

  const unassigned = useMemo(() => {
    return picklistData.values.filter(pv => !stageMappings[pv.value] || stageMappings[pv.value] === 'unmapped')
  }, [picklistData.values, stageMappings])

  const toggleSelect = (value: string) => {
    setSelected(prev => {
      const next = new Set(prev)
      if (next.has(value)) next.delete(value)
      else next.add(value)
      return next
    })
  }

  const assignSelectedToStage = (stage: string) => {
    if (selected.size === 0) return
    setStageMappings(prev => {
      const next = { ...prev }
      for (const v of selected) next[v] = stage
      return next
    })
    setSelected(new Set())
  }

  const unassignValue = (value: string) => {
    setStageMappings(prev => {
      const next = { ...prev }
      delete next[value]
      return next
    })
  }

  const hasSelection = selected.size > 0

  return (
    <div className="space-y-3">
      {/* Unassigned pool */}
      {unassigned.length > 0 && (
        <div className={cn(
          'rounded-xl border p-4 transition-colors',
          hasSelection
            ? 'border-cyan-500/30 bg-cyan-500/5'
            : 'border-amber-500/20 bg-amber-500/5'
        )}>
          <div className="flex items-center gap-2 mb-2">
            {hasSelection ? (
              <>
                <Sparkles className="w-3.5 h-3.5 text-cyan-400" />
                <span className="text-xs font-semibold text-cyan-300 uppercase tracking-wider">
                  {selected.size} selected
                </span>
                <span className="text-[11px] text-cyan-400/60">— now click a stage below to assign</span>
                <button
                  onClick={() => setSelected(new Set())}
                  className="ml-auto text-[11px] text-gray-400 hover:text-white transition-colors"
                >
                  Clear
                </button>
              </>
            ) : (
              <>
                <AlertTriangle className="w-3.5 h-3.5 text-amber-400" />
                <span className="text-xs font-semibold text-amber-300 uppercase tracking-wider">
                  Unassigned ({unassigned.length})
                </span>
                <span className="text-[11px] text-amber-200/50">— click to select, then click a stage</span>
              </>
            )}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {unassigned.map(pv => {
              const isSelected = selected.has(pv.value)
              return (
                <button
                  key={pv.value}
                  onClick={() => toggleSelect(pv.value)}
                  className={cn(
                    'inline-flex items-center px-2.5 py-1.5 text-xs rounded-lg border transition-all duration-150',
                    isSelected
                      ? 'bg-cyan-500/20 text-cyan-200 border-cyan-500/40 ring-1 ring-cyan-500/30 shadow-sm shadow-cyan-500/10'
                      : 'bg-amber-500/10 text-amber-200 border-amber-500/20 hover:border-amber-400/40 hover:bg-amber-500/15'
                  )}
                >
                  {isSelected && <Check className="w-3 h-3 mr-1 text-cyan-400" />}
                  {pv.label || pv.value}
                </button>
              )
            })}
          </div>
          {unassigned.length > 3 && (
            <div className="flex gap-2 mt-2.5">
              <button
                onClick={() => setSelected(new Set(unassigned.map(pv => pv.value)))}
                className="text-[11px] text-gray-400 hover:text-cyan-300 transition-colors"
              >
                Select all
              </button>
            </div>
          )}
        </div>
      )}

      {/* New stage — auto-calculated */}
      {newStageInfo && (
        <div className="rounded-xl border border-blue-500/15 bg-blue-500/5 overflow-hidden">
          <div className="flex items-center gap-3 px-4 py-3">
            <div className="w-3 h-3 rounded-full shrink-0" style={{ backgroundColor: newStageInfo.color }} />
            <span className="text-sm font-semibold text-white">{newStageInfo.label}</span>
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium bg-blue-500/15 text-blue-300 border border-blue-500/20">
              Auto
            </span>
            <span className="text-[11px] text-gray-400 ml-auto">
              All leads count as new — this equals your total count
            </span>
          </div>
        </div>
      )}

      {/* Stage cards */}
      {orderedStages.map(([stageKey, stageInfo]) => {
        const assigned = valuesByStage[stageKey] || []
        const typedInfo = stageInfo as StandardStageInfo

        return (
          <div
            key={stageKey}
            onClick={() => hasSelection && assignSelectedToStage(stageKey)}
            className={cn(
              'w-full rounded-xl border overflow-hidden text-left transition-all duration-150',
              hasSelection
                ? 'border-cyan-500/30 hover:border-cyan-400/50 hover:bg-cyan-500/5 cursor-pointer ring-1 ring-transparent hover:ring-cyan-500/20'
                : 'border-navy-600/20 bg-navy-900/20'
            )}
          >
            {/* Stage header */}
            <div className={cn(
              'flex items-center gap-3 px-4 py-3 border-b border-navy-700/20 transition-colors',
              hasSelection ? 'bg-navy-800/40' : 'bg-navy-800/30'
            )}>
              <div className="w-3 h-3 rounded-full shrink-0" style={{ backgroundColor: typedInfo.color }} />
              <div className="flex-1 min-w-0">
                <span className="text-sm font-semibold text-white">{typedInfo.label}</span>
              </div>
              {hasSelection && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium bg-cyan-500/15 text-cyan-300 border border-cyan-500/20">
                  <Plus className="w-2.5 h-2.5" /> Drop here
                </span>
              )}
              <span className="text-[11px] text-gray-500 tabular-nums shrink-0">
                {assigned.length} value{assigned.length !== 1 ? 's' : ''}
              </span>
            </div>

            {/* Assigned chips */}
            <div className="px-4 py-3">
              <div className="flex flex-wrap gap-1.5">
                {assigned.map(val => (
                  <span
                    key={val}
                    onClick={(e) => { e.stopPropagation(); unassignValue(val) }}
                    className="inline-flex items-center gap-1 px-2.5 py-1 text-xs rounded-lg bg-navy-700/40 text-white border border-navy-600/30 hover:border-red-500/40 hover:bg-red-500/10 hover:text-red-300 transition-colors group cursor-pointer"
                    title="Click to unassign"
                  >
                    {picklistData.values.find(pv => pv.value === val)?.label || val}
                    <X className="w-3 h-3 text-gray-500 group-hover:text-red-400 transition-colors" />
                  </span>
                ))}
                {assigned.length === 0 && !hasSelection && (
                  <span className="text-xs text-gray-600 italic">No values assigned</span>
                )}
              </div>
            </div>
          </div>
        )
      })}
    </div>
  )
}

// =============================================================================
// Lead Source Mapping — group-by-channel with multi-select chips
// =============================================================================

function LeadSourceMappingTable({
  leadSourceValues,
  leadSourceGroups,
  leadSourceMappings,
  setLeadSourceMappings,
  showCreateGroup,
  setShowCreateGroup,
  newGroupLabel,
  setNewGroupLabel,
  creatingGroup,
  onCreateGroup,
  onDeleteGroup,
}: {
  leadSourceValues: LeadSourceValue[]
  leadSourceGroups: LeadSourceGroup[]
  leadSourceMappings: Record<string, string>
  setLeadSourceMappings: React.Dispatch<React.SetStateAction<Record<string, string>>>
  showCreateGroup: boolean
  setShowCreateGroup: React.Dispatch<React.SetStateAction<boolean>>
  newGroupLabel: string
  setNewGroupLabel: React.Dispatch<React.SetStateAction<string>>
  creatingGroup: boolean
  onCreateGroup: () => void
  onDeleteGroup: (groupName: string) => void
}) {
  const [selected, setSelected] = useState<Set<string>>(new Set())

  const sortedGroups = useMemo(() => {
    return [...leadSourceGroups].sort((a, b) => a.display_order - b.display_order)
  }, [leadSourceGroups])

  const valuesByGroup = useMemo(() => {
    const map: Record<string, string[]> = {}
    for (const g of sortedGroups) map[g.group_name] = []
    map['_unassigned'] = []
    for (const sv of leadSourceValues) {
      const assigned = leadSourceMappings[sv.value]
      if (assigned && map[assigned]) {
        map[assigned].push(sv.value)
      } else {
        map['_unassigned'].push(sv.value)
      }
    }
    return map
  }, [sortedGroups, leadSourceValues, leadSourceMappings])

  const unassigned = useMemo(() => {
    return leadSourceValues.filter(sv => !leadSourceMappings[sv.value])
  }, [leadSourceValues, leadSourceMappings])

  const toggleSelect = (value: string) => {
    setSelected(prev => {
      const next = new Set(prev)
      if (next.has(value)) next.delete(value)
      else next.add(value)
      return next
    })
  }

  const assignSelectedToGroup = (group: string) => {
    if (selected.size === 0) return
    setLeadSourceMappings(prev => {
      const next = { ...prev }
      for (const v of selected) next[v] = group
      return next
    })
    setSelected(new Set())
  }

  const unassignValue = (value: string) => {
    setLeadSourceMappings(prev => {
      const next = { ...prev }
      delete next[value]
      return next
    })
  }

  const GROUP_COLORS: Record<string, string> = {
    google_ads: '#4285f4',
    meta_ads: '#0081fb',
    other: '#6b7280',
  }

  const hasSelection = selected.size > 0

  return (
    <div className="space-y-3">
      {/* Create custom group */}
      <div>
        {showCreateGroup ? (
          <div className="flex items-center gap-2 p-3 rounded-xl border border-cyan-500/20 bg-cyan-500/5">
            <input
              type="text"
              value={newGroupLabel}
              onChange={(e) => setNewGroupLabel(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && onCreateGroup()}
              placeholder="Group name (e.g. Referral, Website, SEO)"
              className="flex-1 px-3 py-1.5 text-sm bg-navy-900/50 border border-navy-600/50 rounded-lg text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500/50"
              autoFocus
            />
            <button
              onClick={onCreateGroup}
              disabled={creatingGroup || !newGroupLabel.trim()}
              className="flex items-center gap-1 px-3 py-1.5 text-xs font-medium bg-cyan-500/20 text-cyan-300 rounded-lg border border-cyan-500/30 hover:bg-cyan-500/30 transition-colors disabled:opacity-50"
            >
              {creatingGroup ? <Loader2 className="w-3 h-3 animate-spin" /> : <Check className="w-3 h-3" />}
              Create
            </button>
            <button
              onClick={() => { setShowCreateGroup(false); setNewGroupLabel('') }}
              className="p-1.5 text-gray-500 hover:text-white transition-colors"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        ) : (
          <button
            onClick={() => setShowCreateGroup(true)}
            className="flex items-center gap-1.5 px-3 py-2 text-xs text-cyan-400 hover:text-cyan-300 hover:bg-cyan-500/10 rounded-lg transition-colors border border-transparent hover:border-cyan-500/20"
          >
            <Plus className="w-3.5 h-3.5" />
            Create Custom Channel Group
          </button>
        )}
      </div>

      {/* Unassigned pool */}
      {unassigned.length > 0 && (
        <div className={cn(
          'rounded-xl border p-4 transition-colors',
          hasSelection
            ? 'border-cyan-500/30 bg-cyan-500/5'
            : 'border-amber-500/20 bg-amber-500/5'
        )}>
          <div className="flex items-center gap-2 mb-2">
            {hasSelection ? (
              <>
                <Sparkles className="w-3.5 h-3.5 text-cyan-400" />
                <span className="text-xs font-semibold text-cyan-300 uppercase tracking-wider">
                  {selected.size} selected
                </span>
                <span className="text-[11px] text-cyan-400/60">— now click a group below to assign</span>
                <button
                  onClick={() => setSelected(new Set())}
                  className="ml-auto text-[11px] text-gray-400 hover:text-white transition-colors"
                >
                  Clear
                </button>
              </>
            ) : (
              <>
                <AlertTriangle className="w-3.5 h-3.5 text-amber-400" />
                <span className="text-xs font-semibold text-amber-300 uppercase tracking-wider">
                  Unassigned ({unassigned.length})
                </span>
                <span className="text-[11px] text-amber-200/50">— click to select, then click a group</span>
              </>
            )}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {unassigned.map(sv => {
              const isSelected = selected.has(sv.value)
              return (
                <button
                  key={sv.value}
                  onClick={() => toggleSelect(sv.value)}
                  className={cn(
                    'inline-flex items-center px-2.5 py-1.5 text-xs rounded-lg border transition-all duration-150',
                    isSelected
                      ? 'bg-cyan-500/20 text-cyan-200 border-cyan-500/40 ring-1 ring-cyan-500/30 shadow-sm shadow-cyan-500/10'
                      : 'bg-amber-500/10 text-amber-200 border-amber-500/20 hover:border-amber-400/40 hover:bg-amber-500/15'
                  )}
                >
                  {isSelected && <Check className="w-3 h-3 mr-1 text-cyan-400" />}
                  {sv.value}
                </button>
              )
            })}
          </div>
          {unassigned.length > 3 && (
            <div className="flex gap-2 mt-2.5">
              <button
                onClick={() => setSelected(new Set(unassigned.map(sv => sv.value)))}
                className="text-[11px] text-gray-400 hover:text-cyan-300 transition-colors"
              >
                Select all
              </button>
            </div>
          )}
        </div>
      )}

      {/* Group cards */}
      {sortedGroups.map(group => {
        const assigned = valuesByGroup[group.group_name] || []
        const color = GROUP_COLORS[group.group_name] || '#a78bfa'

        return (
          <div
            key={group.group_name}
            onClick={() => hasSelection && assignSelectedToGroup(group.group_name)}
            className={cn(
              'w-full rounded-xl border overflow-hidden text-left transition-all duration-150',
              hasSelection
                ? 'border-cyan-500/30 hover:border-cyan-400/50 hover:bg-cyan-500/5 cursor-pointer ring-1 ring-transparent hover:ring-cyan-500/20'
                : 'border-navy-600/20 bg-navy-900/20'
            )}
          >
            <div className={cn(
              'flex items-center gap-3 px-4 py-3 border-b border-navy-700/20 transition-colors',
              hasSelection ? 'bg-navy-800/40' : 'bg-navy-800/30'
            )}>
              <div className="w-3 h-3 rounded-full shrink-0" style={{ backgroundColor: color }} />
              <span className="text-sm font-semibold text-white flex-1">{group.group_label}</span>
              {hasSelection && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium bg-cyan-500/15 text-cyan-300 border border-cyan-500/20">
                  <Plus className="w-2.5 h-2.5" /> Drop here
                </span>
              )}
              {!group.is_default && !hasSelection && (
                <button
                  onClick={(e) => { e.stopPropagation(); onDeleteGroup(group.group_name) }}
                  className="p-1 text-gray-600 hover:text-red-400 transition-colors rounded-md hover:bg-red-500/10"
                  title="Delete custom group"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              )}
              <span className="text-[11px] text-gray-500 tabular-nums shrink-0">
                {assigned.length} source{assigned.length !== 1 ? 's' : ''}
              </span>
            </div>

            <div className="px-4 py-3">
              <div className="flex flex-wrap gap-1.5">
                {assigned.map(val => (
                  <span
                    key={val}
                    onClick={(e) => { e.stopPropagation(); unassignValue(val) }}
                    className="inline-flex items-center gap-1 px-2.5 py-1 text-xs rounded-lg bg-navy-700/40 text-white border border-navy-600/30 hover:border-red-500/40 hover:bg-red-500/10 hover:text-red-300 transition-colors group cursor-pointer"
                    title="Click to unassign"
                  >
                    {val}
                    <X className="w-3 h-3 text-gray-500 group-hover:text-red-400 transition-colors" />
                  </span>
                ))}
                {assigned.length === 0 && !hasSelection && (
                  <span className="text-xs text-gray-600 italic">No values assigned</span>
                )}
              </div>
            </div>
          </div>
        )
      })}
    </div>
  )
}
