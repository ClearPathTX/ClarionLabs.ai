import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  saasApi,
  type SalesforceFieldsResponse,
  type SalesforceFieldOut,
  type StandardConcept,
  type CurrentMapping,
  type PicklistValuesResponse,
  type SalesforceMappingStatusResponse,
  type LeadSourceGroup,
  type LeadSourceValue,
  type PipelineStage,
  type PipelineStageScope,
  type CreatePipelineStageInput,
  type UpdatePipelineStageInput,
  type ReorderPipelineStagesItem,
} from '../../../services/saasApi'

// Mirrors the constants/helpers used by the existing wizard so behavior stays in sync.
const STAGE_FUZZY_MAP: Record<string, string> = {
  'pending vob': 'pending_vob', vob: 'pending_vob', 'sent for vob': 'pending_vob',
  'viable vob': 'viable_vob', viable_vob: 'viable_vob', 'viable vob responsive': 'viable_vob', 'vob approved': 'viable_vob',
  pitched: 'pitched', 'pending admit': 'pitched', 'pending admission': 'pitched',
  admitted: 'admitted', 'closed won': 'admitted',
}
const SOURCE_FUZZY_MAP: Record<string, string> = {
  google: 'google_ads', adwords: 'google_ads', gclid: 'google_ads',
  'google ads': 'google_ads', 'google cpc': 'google_ads', ppc: 'google_ads',
  facebook: 'meta_ads', meta: 'meta_ads', instagram: 'meta_ads', fbclid: 'meta_ads',
  'meta ads': 'meta_ads', 'facebook ads': 'meta_ads', 'fb ads': 'meta_ads',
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

export type CampaignInfoType = { platform: string; campaign_id: string; campaign_name: string }

export type SectionStatus = 'complete' | 'partial' | 'empty' | 'unavailable'

export type SfSectionId =
  | 'fields' | 'lead-stages' | 'lead-buckets' | 'opp-stages' | 'opp-buckets'
  | 'lead-sources' | 'opp-sources' | 'campaigns'

export interface UseSalesforceMappingDataResult {
  // Status
  loading: boolean
  error: string | null
  discoveryPending: boolean
  discoveryAttempts: number
  hasOppObject: boolean
  refresh: () => Promise<void>

  // Reference data
  fieldsData: SalesforceFieldsResponse | null
  picklistData: PicklistValuesResponse | null
  oppPicklistData: PicklistValuesResponse | null
  leadSourceGroups: LeadSourceGroup[]
  leadSourceValues: LeadSourceValue[]
  oppLeadSourceValues: LeadSourceValue[]
  availableCampaigns: Array<{ campaign_id: string; campaign_name: string; platform: string; status: string | null; spend_30d?: number }>

  // Editable mappings
  fieldMappings: Record<string, string>
  setFieldMapping: (concept: string, fieldId: string) => void
  sameAsPhone: boolean
  setSameAsPhone: (v: boolean) => void

  stageMappings: Record<string, string>
  setStageMapping: (sourceValue: string, stage: string) => void

  oppStageMappings: Record<string, string>
  setOppStageMapping: (sourceValue: string, stage: string) => void

  leadSourceMappings: Record<string, string>
  setLeadSourceMapping: (sourceValue: string, group: string) => void

  oppLeadSourceMappings: Record<string, string>
  setOppLeadSourceMapping: (sourceValue: string, group: string) => void

  campaignMappings: Record<string, CampaignInfoType[]>
  setCampaignMappings: React.Dispatch<React.SetStateAction<Record<string, CampaignInfoType[]>>>

  // Dirty flags
  fieldsDirty: boolean
  stagesDirty: boolean
  oppStagesDirty: boolean
  sourcesDirty: boolean
  oppSourcesDirty: boolean
  campaignsDirty: boolean

  // Per-section save handlers
  savingSection: string | null
  sectionSuccess: string | null
  sectionError: string | null
  saveFields: () => Promise<void>
  saveStages: () => Promise<void>
  saveOppStages: () => Promise<void>
  saveLeadSources: () => Promise<void>
  saveOppLeadSources: () => Promise<void>
  saveCampaigns: () => Promise<void>

  // Reset (undo) handlers
  resetFields: () => void
  resetStages: () => void
  resetOppStages: () => void
  resetLeadSources: () => void
  resetOppLeadSources: () => void
  resetCampaigns: () => void

  // Group CRUD
  createGroup: (label: string) => Promise<void>
  deleteGroup: (groupName: string) => Promise<void>

  // Pipeline-stage CRUD (lead + opportunity buckets)
  leadPipelineStages: PipelineStage[]
  oppPipelineStages: PipelineStage[]
  pipelineStagesLoading: boolean
  createPipelineStage: (input: CreatePipelineStageInput) => Promise<PipelineStage>
  updatePipelineStage: (stageId: number, input: UpdatePipelineStageInput) => Promise<PipelineStage>
  deletePipelineStage: (stageId: number) => Promise<void>
  reorderPipelineStages: (scope: PipelineStageScope, items: ReorderPipelineStagesItem[]) => Promise<void>

  // Derived
  requiredConcepts: StandardConcept[]
  optionalConcepts: StandardConcept[]
  getFieldOptionsForConcept: (concept: StandardConcept | undefined) => SalesforceFieldOut[]
  getAutoDetectedInfo: (concept: string) => CurrentMapping | undefined
  stageMappedCount: number
  stageTotalCount: number
  oppStageMappedCount: number
  oppStageTotalCount: number
  leadSourceMappedCount: number
  leadSourceTotalCount: number
  oppLeadSourceMappedCount: number
  oppLeadSourceTotalCount: number
  fieldsStatus: SectionStatus
  stagesStatus: SectionStatus
  oppStagesStatus: SectionStatus
  sourcesStatus: SectionStatus
  oppSourcesStatus: SectionStatus
  campaignsStatus: SectionStatus
  campaignEligibleSources: LeadSourceValue[]
  campaignMappedCount: number
  campaignTotalEligible: number
  mappingStatus: SalesforceMappingStatusResponse | null
}

/**
 * Shared Salesforce mapping data layer for the redesigned Settings studio.
 *
 * Mirrors the behavior of `SalesforceMappingPanel` (saas/SalesforceMappingWizard.tsx)
 * without modifying it, so the existing /saas/settings wizard keeps working.
 * Future refactor: have both consume this hook.
 */
export function useSalesforceMappingData(): UseSalesforceMappingDataResult {
  // --- Loading / discovery state ---
  const [fieldsData, setFieldsData] = useState<SalesforceFieldsResponse | null>(null)
  const [picklistData, setPicklistData] = useState<PicklistValuesResponse | null>(null)
  const [oppPicklistData, setOppPicklistData] = useState<PicklistValuesResponse | null>(null)
  const [mappingStatus, setMappingStatus] = useState<SalesforceMappingStatusResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [discoveryPending, setDiscoveryPending] = useState(false)
  const [discoveryAttempts, setDiscoveryAttempts] = useState(0)
  const [hasOppObject, setHasOppObject] = useState(false)

  // --- Editable state ---
  const [fieldMappings, setFieldMappings] = useState<Record<string, string>>({})
  const [initialFieldMappings, setInitialFieldMappings] = useState<Record<string, string>>({})
  const [sameAsPhone, setSameAsPhone] = useState(false)
  const [initialSameAsPhone, setInitialSameAsPhone] = useState(false)

  const [stageMappings, setStageMappings] = useState<Record<string, string>>({})
  const [initialStageMappings, setInitialStageMappings] = useState<Record<string, string>>({})

  const [oppStageMappings, setOppStageMappings] = useState<Record<string, string>>({})
  const [initialOppStageMappings, setInitialOppStageMappings] = useState<Record<string, string>>({})

  const [leadSourceGroups, setLeadSourceGroups] = useState<LeadSourceGroup[]>([])
  const [leadSourceValues, setLeadSourceValues] = useState<LeadSourceValue[]>([])
  const [leadSourceMappings, setLeadSourceMappings] = useState<Record<string, string>>({})
  const [initialLeadSourceMappings, setInitialLeadSourceMappings] = useState<Record<string, string>>({})
  const [leadSourceFieldId, setLeadSourceFieldId] = useState<number | null>(null)

  const [oppLeadSourceValues, setOppLeadSourceValues] = useState<LeadSourceValue[]>([])
  const [oppLeadSourceMappings, setOppLeadSourceMappings] = useState<Record<string, string>>({})
  const [initialOppLeadSourceMappings, setInitialOppLeadSourceMappings] = useState<Record<string, string>>({})
  const [oppLeadSourceFieldId, setOppLeadSourceFieldId] = useState<number | null>(null)

  const [campaignMappings, setCampaignMappings] = useState<Record<string, CampaignInfoType[]>>({})
  const [initialCampaignMappings, setInitialCampaignMappings] = useState<Record<string, CampaignInfoType[]>>({})
  const [availableCampaigns, setAvailableCampaigns] = useState<UseSalesforceMappingDataResult['availableCampaigns']>([])

  // Pipeline-stage CRUD state (lead + opp buckets)
  const [leadPipelineStages, setLeadPipelineStages] = useState<PipelineStage[]>([])
  const [oppPipelineStages, setOppPipelineStages] = useState<PipelineStage[]>([])
  const [pipelineStagesLoading, setPipelineStagesLoading] = useState(false)

  const [savingSection, setSavingSection] = useState<string | null>(null)
  const [sectionSuccess, setSectionSuccess] = useState<string | null>(null)
  const [sectionError, setSectionError] = useState<string | null>(null)

  // --- Dirty flags ---
  const fieldsDirty =
    JSON.stringify(fieldMappings) !== JSON.stringify(initialFieldMappings) ||
    sameAsPhone !== initialSameAsPhone
  const stagesDirty = JSON.stringify(stageMappings) !== JSON.stringify(initialStageMappings)
  const oppStagesDirty = JSON.stringify(oppStageMappings) !== JSON.stringify(initialOppStageMappings)
  const sourcesDirty = JSON.stringify(leadSourceMappings) !== JSON.stringify(initialLeadSourceMappings)
  const oppSourcesDirty = JSON.stringify(oppLeadSourceMappings) !== JSON.stringify(initialOppLeadSourceMappings)
  const campaignsDirty = JSON.stringify(campaignMappings) !== JSON.stringify(initialCampaignMappings)

  // --- Initial load ---
  const loadData = useCallback(async () => {
    setLoading(true)
    setError(null)
    setDiscoveryPending(false)
    try {
      const [fields, status] = await Promise.all([
        saasApi.getSalesforceFields('Lead,Opportunity'),
        saasApi.getSalesforceMappingStatus(),
      ])
      setFieldsData(fields)
      setMappingStatus(status)
      setDiscoveryAttempts(0)

      const initFM: Record<string, string> = {}
      for (const cm of fields.current_mappings) initFM[cm.concept] = String(cm.field_id)
      setFieldMappings(initFM)
      setInitialFieldMappings(initFM)

      const callerMapping = fields.current_mappings.find((m) => m.concept === 'caller_phone')
      const phoneMapping = fields.current_mappings.find((m) => m.concept === 'phone')
      const samePhone = !!(callerMapping && phoneMapping && callerMapping.field_id === phoneMapping.field_id)
      setSameAsPhone(samePhone)
      setInitialSameAsPhone(samePhone)

      if (status.has_opportunity_object) setHasOppObject(true)

      try {
        const groups = await saasApi.getLeadSourceGroups()
        setLeadSourceGroups(groups)
        try {
          const leadResp = await saasApi.getLeadSourceValues('lead_source')
          setLeadSourceValues(leadResp.values)
          setLeadSourceFieldId(leadResp.source_field_id ?? null)
          const init: Record<string, string> = {}
          for (const sv of leadResp.values) {
            if (sv.mapped_to) init[sv.value] = sv.mapped_to.group_name
            else {
              const fuzzy = fuzzyMatchSource(sv.value)
              if (fuzzy) init[sv.value] = fuzzy
            }
          }
          setLeadSourceMappings(init)
          setInitialLeadSourceMappings(init)
        } catch { /* empty state */ }
        try {
          const oppResp = await saasApi.getLeadSourceValues('opp_lead_source')
          setOppLeadSourceValues(oppResp.values)
          setOppLeadSourceFieldId(oppResp.source_field_id ?? null)
          const init: Record<string, string> = {}
          for (const sv of oppResp.values) {
            if (sv.mapped_to) init[sv.value] = sv.mapped_to.group_name
            else {
              const fuzzy = fuzzyMatchSource(sv.value)
              if (fuzzy) init[sv.value] = fuzzy
            }
          }
          setOppLeadSourceMappings(init)
          setInitialOppLeadSourceMappings(init)
        } catch { /* empty state */ }
      } catch { /* no mapped fields */ }

      // Pipeline stages — load both scopes; failure on one shouldn't block the other
      setPipelineStagesLoading(true)
      try {
        const [leadStages, oppStages] = await Promise.all([
          saasApi.getPipelineStages('Lead').catch(() => []),
          saasApi.getPipelineStages('Opportunity').catch(() => []),
        ])
        setLeadPipelineStages(leadStages)
        setOppPipelineStages(oppStages)
      } finally {
        setPipelineStagesLoading(false)
      }

      try {
        const [existingCM, campaignsResp] = await Promise.all([
          saasApi.getCampaignMappings(),
          saasApi.getAvailableCampaigns(),
        ])
        setAvailableCampaigns(campaignsResp.campaigns)
        const initCM: Record<string, CampaignInfoType[]> = {}
        for (const m of existingCM.mappings) {
          if (!initCM[m.source_value]) initCM[m.source_value] = []
          initCM[m.source_value].push({ platform: m.platform, campaign_id: m.campaign_id, campaign_name: m.campaign_name })
        }
        setCampaignMappings(initCM)
        setInitialCampaignMappings(initCM)
      } catch { /* no campaigns */ }
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to load Salesforce field data'
      if (msg.toLowerCase().includes('not found') || msg.toLowerCase().includes('discovery')) {
        setDiscoveryPending(true)
        setDiscoveryAttempts((p) => p + 1)
      } else {
        setError(msg)
      }
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { loadData() }, [loadData])

  useEffect(() => {
    if (!discoveryPending || discoveryAttempts >= 24) return
    const t = setTimeout(() => loadData(), 5000)
    return () => clearTimeout(t)
  }, [discoveryPending, discoveryAttempts, loadData])

  const leadStatusFieldId = fieldMappings['lead_status'] ? Number(fieldMappings['lead_status']) : null
  const oppStageFieldId = fieldMappings['opp_stage'] ? Number(fieldMappings['opp_stage']) : null

  useEffect(() => {
    if (!leadStatusFieldId) { setPicklistData(null); return }
    let cancelled = false
    saasApi.getSalesforcePicklistValues(leadStatusFieldId).then((data) => {
      if (cancelled) return
      setPicklistData(data)
      const init: Record<string, string> = {}
      for (const pv of data.values) {
        if (pv.mapped_to) init[pv.value] = pv.mapped_to
        else {
          const fuzzy = fuzzyMatchStage(pv.value)
          if (fuzzy) init[pv.value] = fuzzy
        }
      }
      setStageMappings(init)
      setInitialStageMappings(init)
    }).catch(() => { /* no picklist */ })
    return () => { cancelled = true }
  }, [leadStatusFieldId])

  useEffect(() => {
    if (!oppStageFieldId || !hasOppObject) { setOppPicklistData(null); return }
    let cancelled = false
    saasApi.getSalesforcePicklistValues(oppStageFieldId).then((data) => {
      if (cancelled) return
      setOppPicklistData(data)
      const init: Record<string, string> = {}
      for (const pv of data.values) {
        if (pv.mapped_to) init[pv.value] = pv.mapped_to
        else {
          const fuzzy = fuzzyMatchStage(pv.value)
          if (fuzzy) init[pv.value] = fuzzy
        }
      }
      setOppStageMappings(init)
      setInitialOppStageMappings(init)
    }).catch(() => { /* no opp picklist */ })
    return () => { cancelled = true }
  }, [oppStageFieldId, hasOppObject])

  // --- Setters ---
  const setFieldMapping = useCallback((concept: string, fieldId: string) => {
    setFieldMappings((p) => ({ ...p, [concept]: fieldId }))
  }, [])
  const setStageMapping = useCallback((sv: string, stage: string) => {
    setStageMappings((p) => ({ ...p, [sv]: stage }))
  }, [])
  const setOppStageMapping = useCallback((sv: string, stage: string) => {
    setOppStageMappings((p) => ({ ...p, [sv]: stage }))
  }, [])
  const setLeadSourceMapping = useCallback((sv: string, group: string) => {
    setLeadSourceMappings((p) => ({ ...p, [sv]: group }))
  }, [])
  const setOppLeadSourceMapping = useCallback((sv: string, group: string) => {
    setOppLeadSourceMappings((p) => ({ ...p, [sv]: group }))
  }, [])

  // --- Derived ---
  const requiredConcepts = useMemo(
    () => fieldsData?.standard_concepts.filter((c) => c.required) || [],
    [fieldsData]
  )
  const optionalConcepts = useMemo(
    () => fieldsData?.standard_concepts.filter((c) => !c.required) || [],
    [fieldsData]
  )

  const getFieldOptionsForConcept = useCallback(
    (concept: StandardConcept | undefined): SalesforceFieldOut[] => {
      if (!fieldsData) return []
      const scope = concept?.object_scope || null
      return fieldsData.fields.filter(
        (f) => scope == null || !f.object_api_name || f.object_api_name === scope
      )
    },
    [fieldsData]
  )

  const getAutoDetectedInfo = useCallback(
    (concept: string): CurrentMapping | undefined =>
      fieldsData?.current_mappings.find((m) => m.concept === concept && m.is_auto_mapped),
    [fieldsData]
  )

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
  const oppLeadSourceMappedCount = Object.values(oppLeadSourceMappings).filter((v) => v).length
  const oppLeadSourceTotalCount = oppLeadSourceValues.length

  const fieldsMappedCount = Object.values(fieldMappings).filter((v) => v).length
  const fieldsStatus: SectionStatus = requiredComplete
    ? 'complete'
    : fieldsMappedCount > 0 ? 'partial' : 'empty'

  const stagesStatus: SectionStatus = !picklistData
    ? 'unavailable'
    : stageMappedCount === stageTotalCount && stageTotalCount > 0
      ? 'complete'
      : stageMappedCount > 0 ? 'partial' : 'empty'

  const oppStagesStatus: SectionStatus =
    !hasOppObject ? 'unavailable'
    : !oppPicklistData ? 'unavailable'
    : oppStageMappedCount === oppStageTotalCount && oppStageTotalCount > 0
      ? 'complete'
      : oppStageMappedCount > 0 ? 'partial' : 'empty'

  const sourcesStatus: SectionStatus =
    leadSourceValues.length === 0 ? 'unavailable'
    : leadSourceMappedCount === leadSourceTotalCount && leadSourceTotalCount > 0
      ? 'complete'
      : leadSourceMappedCount > 0 ? 'partial' : 'empty'

  const oppSourcesStatus: SectionStatus =
    oppLeadSourceValues.length === 0 ? 'unavailable'
    : oppLeadSourceMappedCount === oppLeadSourceTotalCount && oppLeadSourceTotalCount > 0
      ? 'complete'
      : oppLeadSourceMappedCount > 0 ? 'partial' : 'empty'

  const campaignEligibleByValue = new Map<string, true>()
  for (const sv of leadSourceValues) {
    const g = leadSourceMappings[sv.value]
    if (g === 'google_ads' || g === 'meta_ads') campaignEligibleByValue.set(sv.value, true)
  }
  for (const sv of oppLeadSourceValues) {
    const g = oppLeadSourceMappings[sv.value]
    if (g === 'google_ads' || g === 'meta_ads') campaignEligibleByValue.set(sv.value, true)
  }
  const campaignEligibleSources: LeadSourceValue[] = [
    ...leadSourceValues.filter((sv) => campaignEligibleByValue.has(sv.value)),
    ...oppLeadSourceValues.filter((sv) =>
      campaignEligibleByValue.has(sv.value) && !leadSourceValues.some((lsv) => lsv.value === sv.value)
    ),
  ]
  const campaignMappedCount = Object.keys(campaignMappings).length
  const campaignTotalEligible = campaignEligibleSources.length
  const campaignsStatus: SectionStatus =
    sourcesStatus !== 'complete' && sourcesStatus !== 'partial' ? 'unavailable'
    : availableCampaigns.length === 0 ? 'unavailable'
    : campaignTotalEligible === 0 ? 'unavailable'
    : campaignMappedCount >= campaignTotalEligible ? 'complete'
    : campaignMappedCount > 0 ? 'partial' : 'empty'

  // --- Save handlers ---
  const saveFields = async () => {
    setSavingSection('fields'); setSectionError(null)
    try {
      const payload = Object.entries(fieldMappings)
        .filter(([, v]) => v)
        .map(([concept, fieldId]) => ({ field_id: Number(fieldId), mapped_to_standard: concept }))
      await saasApi.saveSalesforceFieldMappings(payload, sameAsPhone)
      await saasApi.completeSalesforceMapping()
      setInitialFieldMappings({ ...fieldMappings })
      setInitialSameAsPhone(sameAsPhone)
      setSectionSuccess('fields')
      setTimeout(() => setSectionSuccess(null), 3000)
    } catch (err) {
      setSectionError(err instanceof Error ? err.message : 'Failed to save field mappings')
    } finally { setSavingSection(null) }
  }

  const saveStages = async () => {
    setSavingSection('lead-stages'); setSectionError(null)
    try {
      if (leadStatusFieldId && Object.keys(stageMappings).length > 0) {
        const payload = Object.entries(stageMappings)
          .filter(([, v]) => v)
          .map(([sv, st]) => ({ source_value: sv, standard_stage: st }))
        await saasApi.saveSalesforceStageMappings(leadStatusFieldId, payload)
      }
      setInitialStageMappings({ ...stageMappings })
      setSectionSuccess('lead-stages'); setTimeout(() => setSectionSuccess(null), 3000)
    } catch (err) {
      setSectionError(err instanceof Error ? err.message : 'Failed to save lead stage mappings')
    } finally { setSavingSection(null) }
  }

  const saveOppStages = async () => {
    setSavingSection('opp-stages'); setSectionError(null)
    try {
      if (oppStageFieldId && Object.keys(oppStageMappings).length > 0) {
        const payload = Object.entries(oppStageMappings)
          .filter(([, v]) => v)
          .map(([sv, st]) => ({ source_value: sv, standard_stage: st }))
        await saasApi.saveSalesforceStageMappings(oppStageFieldId, payload)
      }
      setInitialOppStageMappings({ ...oppStageMappings })
      setSectionSuccess('opp-stages'); setTimeout(() => setSectionSuccess(null), 3000)
    } catch (err) {
      setSectionError(err instanceof Error ? err.message : 'Failed to save opportunity stage mappings')
    } finally { setSavingSection(null) }
  }

  const saveLeadSources = async () => {
    setSavingSection('lead-sources'); setSectionError(null)
    try {
      if (leadSourceFieldId && Object.keys(leadSourceMappings).length > 0) {
        const payload = Object.entries(leadSourceMappings)
          .filter(([, v]) => v)
          .map(([sv, gn]) => {
            const g = leadSourceGroups.find((gr) => gr.group_name === gn)
            return { source_value: sv, group_name: gn, group_label: g?.group_label || gn }
          })
        await saasApi.saveLeadSourceMappings(leadSourceFieldId, payload)
      }
      setInitialLeadSourceMappings({ ...leadSourceMappings })
      setSectionSuccess('lead-sources'); setTimeout(() => setSectionSuccess(null), 3000)
    } catch (err) {
      setSectionError(err instanceof Error ? err.message : 'Failed to save lead source mappings')
    } finally { setSavingSection(null) }
  }

  const saveOppLeadSources = async () => {
    setSavingSection('opp-sources'); setSectionError(null)
    try {
      if (oppLeadSourceFieldId && Object.keys(oppLeadSourceMappings).length > 0) {
        const payload = Object.entries(oppLeadSourceMappings)
          .filter(([, v]) => v)
          .map(([sv, gn]) => {
            const g = leadSourceGroups.find((gr) => gr.group_name === gn)
            return { source_value: sv, group_name: gn, group_label: g?.group_label || gn }
          })
        await saasApi.saveLeadSourceMappings(oppLeadSourceFieldId, payload)
      }
      setInitialOppLeadSourceMappings({ ...oppLeadSourceMappings })
      setSectionSuccess('opp-sources'); setTimeout(() => setSectionSuccess(null), 3000)
    } catch (err) {
      setSectionError(err instanceof Error ? err.message : 'Failed to save opportunity lead source mappings')
    } finally { setSavingSection(null) }
  }

  const saveCampaigns = async () => {
    setSavingSection('campaigns'); setSectionError(null)
    try {
      const payload = Object.entries(campaignMappings).flatMap(([sv, infos]) =>
        infos.map((i) => ({
          source_value: sv,
          platform: i.platform,
          campaign_id: i.campaign_id,
          campaign_name: i.campaign_name,
        }))
      )
      await saasApi.saveCampaignMappings(payload)
      setInitialCampaignMappings({ ...campaignMappings })
      setSectionSuccess('campaigns'); setTimeout(() => setSectionSuccess(null), 3000)
    } catch (err) {
      setSectionError(err instanceof Error ? err.message : 'Failed to save campaign mappings')
    } finally { setSavingSection(null) }
  }

  // --- Reset handlers ---
  const resetFields = () => { setFieldMappings({ ...initialFieldMappings }); setSameAsPhone(initialSameAsPhone) }
  const resetStages = () => setStageMappings({ ...initialStageMappings })
  const resetOppStages = () => setOppStageMappings({ ...initialOppStageMappings })
  const resetLeadSources = () => setLeadSourceMappings({ ...initialLeadSourceMappings })
  const resetOppLeadSources = () => setOppLeadSourceMappings({ ...initialOppLeadSourceMappings })
  const resetCampaigns = () => setCampaignMappings({ ...initialCampaignMappings })

  // --- Group CRUD ---
  const createGroup = async (label: string) => {
    const trimmed = label.trim()
    if (!trimmed) return
    const slug = trimmed.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '')
    const result = await saasApi.createLeadSourceGroup(slug, trimmed)
    setLeadSourceGroups((p) => [...p, result.group])
  }

  const deleteGroup = async (groupName: string) => {
    await saasApi.deleteLeadSourceGroup(groupName)
    setLeadSourceGroups((p) => p.filter((g) => g.group_name !== groupName))
    setLeadSourceMappings((p) => {
      const next = { ...p }
      for (const [k, v] of Object.entries(next)) if (v === groupName) delete next[k]
      return next
    })
    setOppLeadSourceMappings((p) => {
      const next = { ...p }
      for (const [k, v] of Object.entries(next)) if (v === groupName) delete next[k]
      return next
    })
  }

  // --- Pipeline-stage CRUD ---
  // Splice a stage into the right scope's list (kept in display_order).
  const upsertStageLocal = (stage: PipelineStage) => {
    const setter = stage.object_scope === 'Lead' ? setLeadPipelineStages : setOppPipelineStages
    setter((prev) => {
      const filtered = prev.filter((s) => s.id !== stage.id)
      const next = [...filtered, stage]
      next.sort((a, b) => a.display_order - b.display_order)
      return next
    })
  }

  const createPipelineStage = async (input: CreatePipelineStageInput): Promise<PipelineStage> => {
    const created = await saasApi.createPipelineStage(input)
    upsertStageLocal(created)
    return created
  }

  const updatePipelineStage = async (stageId: number, input: UpdatePipelineStageInput): Promise<PipelineStage> => {
    const updated = await saasApi.updatePipelineStage(stageId, input)
    upsertStageLocal(updated)
    return updated
  }

  const deletePipelineStage = async (stageId: number): Promise<void> => {
    await saasApi.deletePipelineStage(stageId)
    setLeadPipelineStages((p) => p.filter((s) => s.id !== stageId))
    setOppPipelineStages((p) => p.filter((s) => s.id !== stageId))
  }

  const reorderPipelineStages = async (
    scope: PipelineStageScope,
    items: ReorderPipelineStagesItem[],
  ): Promise<void> => {
    const result = await saasApi.reorderPipelineStages(scope, items)
    if (scope === 'Lead') setLeadPipelineStages(result)
    else setOppPipelineStages(result)
  }

  return {
    loading, error, discoveryPending, discoveryAttempts, hasOppObject, refresh: loadData,
    fieldsData, picklistData, oppPicklistData, leadSourceGroups, leadSourceValues, oppLeadSourceValues,
    availableCampaigns,
    fieldMappings, setFieldMapping, sameAsPhone, setSameAsPhone,
    stageMappings, setStageMapping,
    oppStageMappings, setOppStageMapping,
    leadSourceMappings, setLeadSourceMapping,
    oppLeadSourceMappings, setOppLeadSourceMapping,
    campaignMappings, setCampaignMappings,
    fieldsDirty, stagesDirty, oppStagesDirty, sourcesDirty, oppSourcesDirty, campaignsDirty,
    savingSection, sectionSuccess, sectionError,
    saveFields, saveStages, saveOppStages, saveLeadSources, saveOppLeadSources, saveCampaigns,
    resetFields, resetStages, resetOppStages, resetLeadSources, resetOppLeadSources, resetCampaigns,
    createGroup, deleteGroup,
    leadPipelineStages, oppPipelineStages, pipelineStagesLoading,
    createPipelineStage, updatePipelineStage, deletePipelineStage, reorderPipelineStages,
    requiredConcepts, optionalConcepts, getFieldOptionsForConcept, getAutoDetectedInfo,
    stageMappedCount, stageTotalCount, oppStageMappedCount, oppStageTotalCount,
    leadSourceMappedCount, leadSourceTotalCount, oppLeadSourceMappedCount, oppLeadSourceTotalCount,
    fieldsStatus, stagesStatus, oppStagesStatus, sourcesStatus, oppSourcesStatus, campaignsStatus,
    campaignEligibleSources, campaignMappedCount, campaignTotalEligible, mappingStatus,
  }
}
