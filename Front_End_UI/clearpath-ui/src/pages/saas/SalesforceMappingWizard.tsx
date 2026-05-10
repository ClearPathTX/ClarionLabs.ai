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
  Megaphone,
} from 'lucide-react'
import { cn } from '../../lib/utils'
import { SearchableSelect, type SearchableSelectOption } from '../../components/ui/SearchableSelect'
import {
  saasApi,
  type SalesforceFieldsResponse,
  type SalesforceFieldOut,
  type StandardConcept,
  type CurrentMapping,
  type PicklistValuesResponse,
  type StandardStageInfo,
  type SalesforceMappingStatusResponse,
  type LeadSourceGroup,
  type LeadSourceValue,
} from '../../services/saasApi'
import { PipelineStageManager } from '../../components/saas/PipelineStageManager'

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
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-(--ok-soft) text-(--ok) border border-(--ok-line)">
        <CheckCircle2 className="w-3 h-3" /> Complete
      </span>
    )
  }
  if (status === 'partial') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-(--warn-soft) text-(--warn) border border-(--warn-line)">
        <AlertTriangle className="w-3 h-3" /> Incomplete
      </span>
    )
  }
  if (status === 'unavailable') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-(--surface-3) text-(--ink-mute) border border-(--hairline)">
        Not Available
      </span>
    )
  }
  return (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-(--surface-3) text-(--ink-mute) border border-(--hairline)">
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
        ? 'border-(--hairline) bg-(--surface) shadow-lg shadow-black/10'
        : 'border-(--hairline) bg-(--surface) hover:border-(--hairline)/40',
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
          <Icon className="w-5 h-5 text-(--ink)" />
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2.5">
            <h3 className="text-base font-semibold text-(--ink)">{title}</h3>
            <StatusBadge status={status} />
          </div>
          <p className="text-xs text-(--ink-mute) mt-0.5">{description}</p>
        </div>
        {progress && !isDisabled && (
          <div className="hidden sm:flex items-center gap-2 shrink-0">
            <div className="w-20 h-1.5 bg-(--surface-3) rounded-full overflow-hidden">
              <div
                className="h-full bg-(--accent) rounded-full transition-all duration-500"
                style={{ width: `${progress.total > 0 ? (progress.mapped / progress.total) * 100 : 0}%` }}
              />
            </div>
            <span className="text-[11px] text-(--ink-mute) tabular-nums w-12 text-right">
              {progress.mapped}/{progress.total}
            </span>
          </div>
        )}
        {!isDisabled && (
          isOpen ? <ChevronUp className="w-4 h-4 text-(--ink-mute) shrink-0" /> : <ChevronDown className="w-4 h-4 text-(--ink-mute) shrink-0" />
        )}
      </button>

      {/* Content */}
      {isOpen && !isDisabled && (
        <div className="px-5 pb-5 border-t border-(--hairline)">
          <div className="pt-5">
            {children}
          </div>

          {/* Save bar */}
          {onSave && (
            <div className="flex items-center justify-between mt-6 pt-4 border-t border-(--hairline)">
              <div className="text-xs text-(--ink-mute)">
                {dirty ? 'You have unsaved changes' : 'All changes saved'}
              </div>
              <div className="flex items-center gap-2">
                {onUndo && dirty && (
                  <button
                    onClick={onUndo}
                    disabled={saving}
                    className="flex items-center gap-1.5 px-3 py-2 text-sm font-medium rounded-xl bg-(--surface-2) text-(--ink-mute) border border-(--hairline) hover:text-(--ink) hover:border-(--hairline) transition-all"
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
                      ? 'bg-(--accent-soft) text-(--accent) border border-(--accent-line) hover:bg-(--accent-soft)'
                      : 'bg-(--surface-2) text-(--ink-mute) border border-(--hairline) cursor-not-allowed'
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
// Campaign Mapping Panel — campaign-centric UI
// Each campaign is a card; users assign lead sources to it via multi-select.
// ---------------------------------------------------------------------------

type CampaignInfoType = { platform: string; campaign_id: string; campaign_name: string }

// Stop words excluded from auto-match keyword extraction
const CAMPAIGN_STOP_WORDS = new Set([
  'google', 'ads', 'meta', 'facebook', 'instagram', 'campaign', 'landing',
  'page', 'click', 'call', 'extension', 'target', 'branded', 'non', 'the',
  'and', 'for', 'search', 'display', 'lead', 'form', 'to', 'of', 'in', 'a',
])

function extractKeywords(text: string): Set<string> {
  return new Set(
    text.toLowerCase().replace(/[^a-z0-9\s]/g, ' ').split(/\s+/)
      .filter(w => w.length > 2 && !CAMPAIGN_STOP_WORDS.has(w))
  )
}

function CampaignMappingPanel({
  leadSourceValues, leadSourceMappings, availableCampaigns, campaignMappings, setCampaignMappings,
}: {
  leadSourceValues: LeadSourceValue[]
  leadSourceMappings: Record<string, string>
  availableCampaigns: Array<{ campaign_id: string; campaign_name: string; platform: string; status: string | null; spend_30d?: number }>
  campaignMappings: Record<string, CampaignInfoType[]>
  setCampaignMappings: React.Dispatch<React.SetStateAction<Record<string, CampaignInfoType[]>>>
}) {
  const [selectedSources, setSelectedSources] = useState<Set<string>>(new Set())
  const [sourceSearch, setSourceSearch] = useState('')
  const [campaignSearch, setCampaignSearch] = useState('')
  const [expandedCampaign, setExpandedCampaign] = useState<string | null>(null)
  const [activeOnly, setActiveOnly] = useState(true)
  const [autoMatchResult, setAutoMatchResult] = useState<string | null>(null)

  const platforms = [
    { key: 'google_ads', label: 'Google Ads', color: 'bg-(--accent)', activeStatus: 'ENABLED' },
    { key: 'meta_ads', label: 'Meta Ads', color: 'bg-(--accent-2)', activeStatus: 'ACTIVE' },
  ] as const

  // Reverse mapping: campaign_id → [source_values]
  const campaignToSources: Record<string, string[]> = {}
  for (const [sv, infos] of Object.entries(campaignMappings)) {
    for (const info of infos) {
      if (!campaignToSources[info.campaign_id]) campaignToSources[info.campaign_id] = []
      campaignToSources[info.campaign_id].push(sv)
    }
  }

  // Check if a source is already assigned to a specific campaign
  const isAssigned = (sourceValue: string, campaignId: string) =>
    (campaignMappings[sourceValue] || []).some(c => c.campaign_id === campaignId)

  const bulkAssign = (sourceValues: string[], campaign: { campaign_id: string; campaign_name: string; platform: string }) => {
    setCampaignMappings(prev => {
      const next = { ...prev }
      for (const sv of sourceValues) {
        if (!next[sv]) next[sv] = []
        // Don't add duplicate
        if (!next[sv].some(c => c.campaign_id === campaign.campaign_id)) {
          next[sv] = [...next[sv], { platform: campaign.platform, campaign_id: campaign.campaign_id, campaign_name: campaign.campaign_name }]
        }
      }
      return next
    })
    // Keep selection so user can assign same sources to more campaigns
  }

  const unassignSource = (sourceValue: string, campaignId: string) => {
    setCampaignMappings(prev => {
      const next = { ...prev }
      if (next[sourceValue]) {
        next[sourceValue] = next[sourceValue].filter(c => c.campaign_id !== campaignId)
        if (next[sourceValue].length === 0) delete next[sourceValue]
      }
      return next
    })
  }

  const autoMatch = (platformKey: string, platformSources: LeadSourceValue[], platformCampaigns: typeof availableCampaigns) => {
    const unmapped = platformSources.filter(sv => !campaignMappings[sv.value] || campaignMappings[sv.value].length === 0)
    if (unmapped.length === 0) {
      setAutoMatchResult('All sources are already mapped.')
      setTimeout(() => setAutoMatchResult(null), 4000)
      return
    }

    const campKeywords = platformCampaigns.map(c => ({ camp: c, keywords: extractKeywords(c.campaign_name) }))
    let matched = 0

    setCampaignMappings(prev => {
      const next = { ...prev }
      for (const sv of unmapped) {
        const srcKeywords = extractKeywords(sv.value)
        let bestMatch: typeof platformCampaigns[0] | null = null
        let bestScore = 0
        for (const { camp, keywords } of campKeywords) {
          let score = 0
          for (const kw of srcKeywords) { if (keywords.has(kw)) score++ }
          if (score > bestScore) { bestScore = score; bestMatch = camp }
        }
        if (bestMatch && bestScore >= 1) {
          next[sv.value] = [{ platform: platformKey, campaign_id: bestMatch.campaign_id, campaign_name: bestMatch.campaign_name }]
          matched++
        }
      }
      return next
    })

    const unmatched = unmapped.length - matched
    setAutoMatchResult(`Matched ${matched} of ${unmapped.length} sources.${unmatched > 0 ? ` ${unmatched} couldn't be matched — assign manually.` : ' All sources matched!'}`)
    setTimeout(() => setAutoMatchResult(null), 6000)
  }

  // Extract keywords from selected sources for smart suggestions
  const selectedKeywords = useMemo(() => {
    const kws = new Set<string>()
    for (const sv of selectedSources) { extractKeywords(sv).forEach(k => kws.add(k)) }
    return kws
  }, [selectedSources])

  return (
    <div className="space-y-8">
      {platforms.map(platform => {
        const platformSources = leadSourceValues.filter(sv => leadSourceMappings[sv.value] === platform.key)
        const platformCampaigns = availableCampaigns.filter(c => c.platform === platform.key)
        if (platformSources.length === 0 && platformCampaigns.length === 0) return null

        const unmappedCount = platformSources.filter(sv => !campaignMappings[sv.value] || campaignMappings[sv.value].length === 0).length
        const filteredSources = sourceSearch
          ? platformSources.filter(sv => sv.value.toLowerCase().includes(sourceSearch.toLowerCase()))
          : platformSources
        // Filter campaigns: active-only toggle + search + sort by spend
        const activeCampaigns = activeOnly
          ? platformCampaigns.filter(c => c.status === platform.activeStatus)
          : platformCampaigns
        const filteredCampaigns = (campaignSearch
          ? activeCampaigns.filter(c => c.campaign_name.toLowerCase().includes(campaignSearch.toLowerCase()))
          : activeCampaigns
        ).sort((a, b) => (b.spend_30d || 0) - (a.spend_30d || 0))
        const hiddenCount = platformCampaigns.length - activeCampaigns.length
        const selectedCount = [...selectedSources].filter(sv => platformSources.some(u => u.value === sv)).length

        return (
          <div key={platform.key}>
            {/* Platform header */}
            <div className="flex items-center justify-between mb-3">
              <h4 className="text-xs font-semibold text-(--ink-mute) uppercase tracking-wider flex items-center gap-2">
                <span className={`w-2 h-2 rounded-full ${platform.color}`} />
                {platform.label}
                <span className="text-(--ink-mute) font-normal">({platformSources.length} sources, {filteredCampaigns.length} campaigns{hiddenCount > 0 ? `, ${hiddenCount} hidden` : ''})</span>
              </h4>
              <div className="flex items-center gap-2">
                <label className="flex items-center gap-1.5 text-[10px] text-(--ink-mute) cursor-pointer">
                  <input type="checkbox" checked={activeOnly} onChange={e => setActiveOnly(e.target.checked)} className="rounded border-(--hairline) bg-(--surface-2) text-(--accent) focus:ring-(--accent-line) w-3 h-3" />
                  Active only
                </label>
                <button
                  onClick={() => autoMatch(platform.key, platformSources, platformCampaigns)}
                  className="flex items-center gap-1.5 px-3 py-1.5 text-[11px] font-medium rounded-lg bg-(--accent-2-soft) text-(--accent-2) border border-(--accent-2-line) hover:bg-(--accent-2-soft) hover:border-(--accent-2-line) transition-colors"
                >
                  <Sparkles className="w-3 h-3" /> Auto-Match
                </button>
              </div>
            </div>

            {/* Auto-Match feedback */}
            {autoMatchResult && (
              <div className="mb-3 px-3 py-2 rounded-lg bg-(--accent-2-soft) border border-(--accent-2-line) text-xs text-(--accent-2) flex items-center gap-2">
                <Sparkles className="w-3 h-3 flex-shrink-0" /> {autoMatchResult}
              </div>
            )}

            {/* Two-panel layout */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {/* Left Panel: Lead Sources */}
              <div className="rounded-lg border border-(--hairline) bg-(--surface) p-3 max-h-[400px] flex flex-col">
                <div className="text-[10px] text-(--ink-mute) uppercase tracking-wider mb-2">
                  Lead Sources ({platformSources.length}){unmappedCount > 0 && <span className="text-(--warn) ml-1">· {unmappedCount} unmapped</span>}
                </div>
                {platformSources.length > 5 && (
                  <input
                    type="text"
                    placeholder="Filter sources..."
                    value={sourceSearch}
                    onChange={e => setSourceSearch(e.target.value)}
                    className="w-full mb-2 px-2.5 py-1.5 text-xs bg-(--surface-2)/60 border border-(--hairline) rounded-md text-(--ink-soft) placeholder:text-(--ink-mute) focus:border-(--accent) focus:outline-none"
                  />
                )}
                {filteredSources.length > 0 && (
                  <label className="flex items-center gap-2 mb-2 cursor-pointer text-xs text-(--ink-mute) hover:text-(--ink-soft)">
                    <input
                      type="checkbox"
                      checked={selectedCount === filteredSources.length && filteredSources.length > 0}
                      onChange={(e) => {
                        if (e.target.checked) {
                          setSelectedSources(prev => { const next = new Set(prev); filteredSources.forEach(sv => next.add(sv.value)); return next })
                        } else {
                          setSelectedSources(prev => { const next = new Set(prev); filteredSources.forEach(sv => next.delete(sv.value)); return next })
                        }
                      }}
                      className="rounded border-(--hairline) bg-(--surface-2) text-(--accent) focus:ring-(--accent-line) w-3.5 h-3.5"
                    />
                    Select All ({filteredSources.length})
                  </label>
                )}
                <div className="overflow-y-auto flex-1 space-y-0.5">
                  {filteredSources.map(sv => {
                    const assignedCampaigns = campaignMappings[sv.value] || []
                    return (
                      <div key={sv.value} className={`rounded-md transition-colors ${selectedSources.has(sv.value) ? 'bg-(--accent-soft)' : assignedCampaigns.length > 0 ? 'bg-(--surface-2)' : 'hover:bg-(--surface-2)/40'}`}>
                        <label className={`flex items-center gap-2 px-2 py-1.5 cursor-pointer text-xs ${selectedSources.has(sv.value) ? 'text-(--accent)' : assignedCampaigns.length > 0 ? 'text-(--ink-soft)' : 'text-(--ink-mute)'}`}>
                          <input
                            type="checkbox"
                            checked={selectedSources.has(sv.value)}
                            onChange={(e) => {
                              setSelectedSources(prev => { const next = new Set(prev); e.target.checked ? next.add(sv.value) : next.delete(sv.value); return next })
                            }}
                            className="rounded border-(--hairline) bg-(--surface-2) text-(--accent) focus:ring-(--accent-line) w-3.5 h-3.5 flex-shrink-0"
                          />
                          <span className="truncate flex-1" title={sv.value}>{sv.value}</span>
                          {assignedCampaigns.length === 0 && (
                            <span className="text-[9px] text-(--warn)/70 flex-shrink-0">unmapped</span>
                          )}
                        </label>
                        {assignedCampaigns.length > 0 && (
                          <div className="flex flex-wrap gap-1 px-2 pb-1.5 ml-6">
                            {assignedCampaigns.map(c => (
                              <span key={c.campaign_id} className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-(--accent-soft) text-[10px] text-(--accent) border border-(--accent-line) max-w-[200px]">
                                <span className="truncate" title={c.campaign_name}>{c.campaign_name}</span>
                                <button onClick={(e) => { e.preventDefault(); unassignSource(sv.value, c.campaign_id) }} className="text-(--accent)/50 hover:text-(--crit) transition-colors flex-shrink-0">
                                  <X className="w-2.5 h-2.5" />
                                </button>
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    )
                  })}
                  {filteredSources.length === 0 && platformSources.length > 0 && (
                    <div className="text-xs text-(--ink-mute) text-center py-3">No matches for &quot;{sourceSearch}&quot;</div>
                  )}
                </div>
              </div>

              {/* Right Panel: Campaigns */}
              <div className="rounded-lg border border-(--hairline) bg-(--surface) p-3 max-h-[400px] flex flex-col">
                <div className="text-[10px] text-(--ink-mute) uppercase tracking-wider mb-2">
                  Campaigns ({filteredCampaigns.length}){filteredCampaigns.length > 0 && <span className="text-(--ink-mute) ml-1">· sorted by spend</span>}
                </div>
                {activeCampaigns.length > 5 && (
                  <input
                    type="text"
                    placeholder="Filter campaigns..."
                    value={campaignSearch}
                    onChange={e => setCampaignSearch(e.target.value)}
                    className="w-full mb-2 px-2.5 py-1.5 text-xs bg-(--surface-2)/60 border border-(--hairline) rounded-md text-(--ink-soft) placeholder:text-(--ink-mute) focus:border-(--accent) focus:outline-none"
                  />
                )}
                <div className="overflow-y-auto flex-1 space-y-1.5">
                  {filteredCampaigns.map(camp => {
                    const assigned = campaignToSources[camp.campaign_id] || []
                    const isActive = camp.status === platform.activeStatus
                    const isExpanded = expandedCampaign === camp.campaign_id
                    // Smart suggestion: highlight if selected sources share keywords with this campaign
                    const campKws = extractKeywords(camp.campaign_name)
                    const isSuggested = selectedCount > 0 && [...selectedKeywords].some(k => campKws.has(k))
                    return (
                      <div key={camp.campaign_id} className={`rounded-md border transition-colors ${isSuggested ? 'border-(--accent-2-line) bg-(--accent-2-soft) ring-1 ring-(--accent-2-line)' : assigned.length > 0 ? 'border-(--accent-line) bg-(--surface-2)' : 'border-(--hairline) bg-(--surface-2)'}`}>
                        <div className="flex items-center gap-2 px-2.5 py-2 cursor-pointer" onClick={() => setExpandedCampaign(isExpanded ? null : camp.campaign_id)}>
                          <span className={`w-1.5 h-1.5 rounded-full flex-shrink-0 ${isActive ? 'bg-(--ok)' : 'bg-(--ink-mute)'}`} />
                          <div className="flex-1 min-w-0">
                            <span className="text-xs text-(--ink-soft) truncate block" title={camp.campaign_name}>{camp.campaign_name}</span>
                            {(camp.spend_30d || 0) > 0 && <span className="text-[9px] text-(--ink-mute)">${(camp.spend_30d || 0).toLocaleString()} last 30d</span>}
                          </div>
                          {isSuggested && <span className="text-[9px] text-(--accent-2) bg-(--accent-2-soft) px-1.5 py-0.5 rounded flex-shrink-0">suggested</span>}
                          {assigned.length > 0 && (
                            <span className="text-[10px] text-(--accent) bg-(--accent-soft) px-1.5 py-0.5 rounded-full flex-shrink-0">{assigned.length}</span>
                          )}
                          {selectedCount > 0 && (
                            <button
                              onClick={(e) => {
                                e.stopPropagation()
                                const toAssign = [...selectedSources].filter(sv =>
                                  platformSources.some(u => u.value === sv) && !isAssigned(sv, camp.campaign_id)
                                )
                                if (toAssign.length > 0) bulkAssign(toAssign, camp)
                              }}
                              className="flex-shrink-0 text-[10px] font-medium px-2 py-0.5 rounded bg-(--accent-soft) text-(--accent) border border-(--accent-line) hover:bg-(--accent-soft) transition-colors"
                            >
                              + {selectedCount}
                            </button>
                          )}
                          <ChevronDown className={`w-3 h-3 text-(--ink-mute) transition-transform flex-shrink-0 ${isExpanded ? '' : '-rotate-90'}`} />
                        </div>
                        {isExpanded && (
                          <div className="px-2.5 pb-2.5">
                            {assigned.length > 0 ? (
                              <div className="flex flex-wrap gap-1">
                                {assigned.map(sv => (
                                  <span key={sv} className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-(--accent-soft) text-[10px] text-(--accent) border border-(--accent-line)">
                                    <span className="truncate max-w-[150px]" title={sv}>{sv}</span>
                                    <button onClick={() => unassignSource(sv, camp.campaign_id)} className="text-(--accent)/60 hover:text-(--crit) transition-colors">
                                      <X className="w-2.5 h-2.5" />
                                    </button>
                                  </span>
                                ))}
                              </div>
                            ) : (
                              <div className="text-[10px] text-(--ink-mute)">No sources assigned</div>
                            )}
                          </div>
                        )}
                      </div>
                    )
                  })}
                  {platformCampaigns.length === 0 && (
                    <div className="text-xs text-(--ink-mute) text-center py-6">No campaigns found. Connect your {platform.label} account.</div>
                  )}
                </div>
              </div>
            </div>
          </div>
        )
      })}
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
    'lead-buckets': false,
    'opp-stages': false,
    'opp-buckets': false,
    'lead-sources': false,
    'opp-sources': false,
    'campaigns': false,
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
  const [oppPicklistData, setOppPicklistData] = useState<PicklistValuesResponse | null>(null)
  const [oppStageMappings, setOppStageMappings] = useState<Record<string, string>>({})
  const [initialOppStageMappings, setInitialOppStageMappings] = useState<Record<string, string>>({})

  // Lead source mapping state — split per-object so Lead-side and
  // Opp-side can have independent picklist value mappings, mirroring the
  // existing per-object stage mapping pattern.
  const [leadSourceGroups, setLeadSourceGroups] = useState<LeadSourceGroup[]>([])
  // Lead-side
  const [leadSourceValues, setLeadSourceValues] = useState<LeadSourceValue[]>([])
  const [leadSourceMappings, setLeadSourceMappings] = useState<Record<string, string>>({})
  const [initialLeadSourceMappings, setInitialLeadSourceMappings] = useState<Record<string, string>>({})
  const [leadSourceFieldId, setLeadSourceFieldId] = useState<number | null>(null)
  // Opp-side
  const [oppLeadSourceValues, setOppLeadSourceValues] = useState<LeadSourceValue[]>([])
  const [oppLeadSourceMappings, setOppLeadSourceMappings] = useState<Record<string, string>>({})
  const [initialOppLeadSourceMappings, setInitialOppLeadSourceMappings] = useState<Record<string, string>>({})
  const [oppLeadSourceFieldId, setOppLeadSourceFieldId] = useState<number | null>(null)
  // Custom-group CRUD (shared)
  const [showCreateGroup, setShowCreateGroup] = useState(false)
  const [newGroupLabel, setNewGroupLabel] = useState('')
  const [creatingGroup, setCreatingGroup] = useState(false)

  // Campaign mapping state
  const [campaignMappings, setCampaignMappings] = useState<Record<string, CampaignInfoType[]>>({})
  const [initialCampaignMappings, setInitialCampaignMappings] = useState<Record<string, CampaignInfoType[]>>({})
  const [availableCampaigns, setAvailableCampaigns] = useState<Array<{ campaign_id: string; campaign_name: string; platform: string; status: string | null; spend_30d?: number }>>([])

  // Per-section save state
  const [savingSection, setSavingSection] = useState<string | null>(null)
  const [sectionSuccess, setSectionSuccess] = useState<string | null>(null)
  const [sectionError, setSectionError] = useState<string | null>(null)

  // Dirty tracking
  const fieldsDirty = JSON.stringify(fieldMappings) !== JSON.stringify(initialFieldMappings) || sameAsPhone !== initialSameAsPhone
  const stagesDirty = JSON.stringify(stageMappings) !== JSON.stringify(initialStageMappings)
  const oppStagesDirty = JSON.stringify(oppStageMappings) !== JSON.stringify(initialOppStageMappings)
  const sourcesDirty = JSON.stringify(leadSourceMappings) !== JSON.stringify(initialLeadSourceMappings)
  const oppSourcesDirty = JSON.stringify(oppLeadSourceMappings) !== JSON.stringify(initialOppLeadSourceMappings)
  const campaignsDirty = JSON.stringify(campaignMappings) !== JSON.stringify(initialCampaignMappings)

  // ---------------------------------------------------------------------------
  // Load data
  // ---------------------------------------------------------------------------

  const loadData = useCallback(async () => {
    setLoading(true)
    setError(null)
    setDiscoveryPending(false)
    try {
      // Pull fields for both Lead and Opportunity in one call — the wizard
      // now requires per-object stage and lead-source mappings, and dropdowns
      // need to surface fields from the right object for each concept.
      const [fields, status] = await Promise.all([
        saasApi.getSalesforceFields('Lead,Opportunity'),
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

      // Check Opportunity object — opp_stage field ID is now derived from
      // fieldMappings['opp_stage'] so it stays in sync after the user remaps.
      if (status.has_opportunity_object) {
        setHasOppObject(true)
      }

      // Load lead source data — separately for Lead-side and Opp-side so
      // each section has its own picklist values and value→group mappings.
      try {
        // Channel groups are org-wide and shared; fetch once.
        const groups = await saasApi.getLeadSourceGroups()
        setLeadSourceGroups(groups)

        // Lead-side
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
        } catch {
          // No lead-side field mapped yet; section will show its empty-state.
        }

        // Opp-side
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
        } catch {
          // No opp-side field mapped yet; section will show its empty-state.
        }
      } catch {
        // No mapped fields at all
      }

      // Load campaign mapping data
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
      } catch {
        // Campaign data not available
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

  // Stage-mapping field IDs derive from fieldMappings so a save-and-stay
  // flow swaps the picklist immediately when the user remaps the concept.
  const leadStatusFieldId = fieldMappings['lead_status'] ? Number(fieldMappings['lead_status']) : null
  const oppStageFieldId = fieldMappings['opp_stage'] ? Number(fieldMappings['opp_stage']) : null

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

  // Per-concept dropdown options. Each concept declares an object_scope —
  // we surface only the fields that live on that object so the user can't
  // pick e.g. a Lead field for opp_stage. Falls back to all fields when the
  // concept has no scope (legacy rows).
  const getFieldOptionsForConcept = useCallback(
    (concept: StandardConcept | undefined): SearchableSelectOption[] => {
      if (!fieldsData) return []
      const scope = concept?.object_scope || null
      const inScope = (f: SalesforceFieldOut) =>
        scope == null || !f.object_api_name || f.object_api_name === scope
      return fieldsData.fields.filter(inScope).map((f) => ({
        value: String(f.id),
        label: f.field_label || f.field_api_name,
        description: f.field_api_name !== f.field_label ? f.field_api_name : undefined,
        // Custom-vs-standard groups are more useful inside a single object;
        // when concepts are object-scoped we don't need to surface the object
        // name in the group since it's already implied by the row.
        group: f.is_custom ? 'Custom Fields' : 'Standard Fields',
        badge: f.is_custom ? 'Custom' : undefined,
      }))
    },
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

  const oppSourcesStatus: 'complete' | 'partial' | 'empty' | 'unavailable' =
    oppLeadSourceValues.length === 0 ? 'unavailable'
    : oppLeadSourceMappedCount === oppLeadSourceTotalCount && oppLeadSourceTotalCount > 0
    ? 'complete'
    : oppLeadSourceMappedCount > 0 ? 'partial' : 'empty'

  // Campaign mapping status — eligible sources are those in google_ads or meta_ads
  // groups. Pulled from both sides so a value mapped on either side counts.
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
    ...leadSourceValues.filter(sv => campaignEligibleByValue.has(sv.value)),
    ...oppLeadSourceValues.filter(sv =>
      campaignEligibleByValue.has(sv.value) &&
      !leadSourceValues.some(lsv => lsv.value === sv.value)
    ),
  ]
  const campaignMappedCount = Object.keys(campaignMappings).length
  const campaignTotalEligible = campaignEligibleSources.length
  const campaignsStatus: 'complete' | 'partial' | 'empty' | 'unavailable' =
    sourcesStatus !== 'complete' && sourcesStatus !== 'partial' ? 'unavailable'
    : availableCampaigns.length === 0 ? 'unavailable'
    : campaignTotalEligible === 0 ? 'unavailable'
    : campaignMappedCount >= campaignTotalEligible ? 'complete'
    : campaignMappedCount > 0 ? 'partial' : 'empty'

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

  const handleSaveLeadSources = async () => {
    setSavingSection('lead-sources')
    setSectionError(null)
    try {
      const sourceFieldId = leadSourceFieldId
      if (sourceFieldId && Object.keys(leadSourceMappings).length > 0) {
        const payload = Object.entries(leadSourceMappings)
          .filter(([, groupName]) => groupName)
          .map(([sourceValue, groupName]) => {
            const group = leadSourceGroups.find((g) => g.group_name === groupName)
            return { source_value: sourceValue, group_name: groupName, group_label: group?.group_label || groupName }
          })
        await saasApi.saveLeadSourceMappings(sourceFieldId, payload)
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

  const handleSaveOppLeadSources = async () => {
    setSavingSection('opp-sources')
    setSectionError(null)
    try {
      const sourceFieldId = oppLeadSourceFieldId
      if (sourceFieldId && Object.keys(oppLeadSourceMappings).length > 0) {
        const payload = Object.entries(oppLeadSourceMappings)
          .filter(([, groupName]) => groupName)
          .map(([sourceValue, groupName]) => {
            const group = leadSourceGroups.find((g) => g.group_name === groupName)
            return { source_value: sourceValue, group_name: groupName, group_label: group?.group_label || groupName }
          })
        await saasApi.saveLeadSourceMappings(sourceFieldId, payload)
      }
      setInitialOppLeadSourceMappings({ ...oppLeadSourceMappings })
      setSectionSuccess('opp-sources')
      setTimeout(() => setSectionSuccess(null), 3000)
    } catch (err) {
      setSectionError(err instanceof Error ? err.message : 'Failed to save opportunity lead source mappings')
    } finally {
      setSavingSection(null)
    }
  }

  const handleSaveCampaigns = async () => {
    setSavingSection('campaigns')
    setSectionError(null)
    try {
      const payload = Object.entries(campaignMappings).flatMap(([sourceValue, infos]) =>
        infos.map(info => ({
          source_value: sourceValue,
          platform: info.platform,
          campaign_id: info.campaign_id,
          campaign_name: info.campaign_name,
        }))
      )
      await saasApi.saveCampaignMappings(payload)
      setInitialCampaignMappings({ ...campaignMappings })
      setSectionSuccess('campaigns')
      setTimeout(() => setSectionSuccess(null), 3000)
    } catch (err) {
      setSectionError(err instanceof Error ? err.message : 'Failed to save campaign mappings')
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
        <div className="w-12 h-12 rounded-2xl bg-(--accent-soft) flex items-center justify-center">
          <Loader2 className="w-6 h-6 text-(--accent) animate-spin" />
        </div>
        <div className="text-center">
          <p className="text-sm font-medium text-(--ink)">Loading Salesforce data</p>
          <p className="text-xs text-(--ink-mute) mt-1">Fetching fields and current mappings...</p>
        </div>
      </div>
    )
  }

  if (discoveryPending) {
    const timedOut = discoveryAttempts >= 24
    return (
      <div className="flex flex-col items-center justify-center py-16 gap-4">
        <div className="w-12 h-12 rounded-2xl bg-(--accent-soft) flex items-center justify-center">
          {timedOut ? (
            <AlertTriangle className="w-6 h-6 text-(--warn)" />
          ) : (
            <Loader2 className="w-6 h-6 text-(--accent) animate-spin" />
          )}
        </div>
        <div className="text-center max-w-sm">
          <p className="text-sm font-medium text-(--ink)">
            {timedOut ? 'Discovery is taking longer than expected' : 'Discovering your Salesforce fields'}
          </p>
          <p className="text-xs text-(--ink-mute) mt-1">
            {timedOut
              ? 'This can happen with large orgs. You can keep waiting or come back later.'
              : 'Scanning your Salesforce org for available fields. This usually takes 30\u201360 seconds.'}
          </p>
          {!timedOut && (
            <div className="flex items-center justify-center gap-2 mt-3">
              <div className="w-32 h-1 bg-(--surface-2) rounded-full overflow-hidden">
                <div
                  className="h-full bg-(--accent)/60 rounded-full transition-all duration-1000"
                  style={{ width: `${Math.min((discoveryAttempts / 24) * 100, 95)}%` }}
                />
              </div>
            </div>
          )}
          {timedOut && (
            <button
              onClick={() => { setDiscoveryAttempts(0); loadData() }}
              className="mt-3 px-3 py-1.5 text-xs bg-(--accent-soft) text-(--accent) rounded-lg border border-(--accent-line) hover:bg-(--accent-soft) transition-colors"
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
        <div className="w-12 h-12 rounded-2xl bg-(--crit-soft) flex items-center justify-center">
          <AlertTriangle className="w-6 h-6 text-(--crit)" />
        </div>
        <div className="text-center max-w-sm">
          <p className="text-sm font-medium text-(--ink)">Failed to load field data</p>
          <p className="text-xs text-(--ink-mute) mt-1">{error}</p>
          <button
            onClick={loadData}
            className="mt-3 flex items-center gap-1.5 px-3 py-1.5 text-xs bg-(--accent-soft) text-(--accent) rounded-lg border border-(--accent-line) hover:bg-(--accent-soft) transition-colors mx-auto"
          >
            <RefreshCw className="w-3 h-3" /> Retry
          </button>
        </div>
      </div>
    )
  }

  // Completion overview
  const totalSections = [fieldsStatus, stagesStatus, oppStagesStatus, sourcesStatus, campaignsStatus].filter(s => s !== 'unavailable').length
  const completeSections = [fieldsStatus, stagesStatus, oppStagesStatus, sourcesStatus, campaignsStatus].filter(s => s === 'complete').length

  return (
    <div className="space-y-4">
      {/* Overview header */}
      <div className="bg-(--surface) rounded-2xl p-5 border border-(--hairline)">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-4">
            <div className="w-12 h-12 rounded-2xl bg-(--accent) flex items-center justify-center shadow-(--shadow-md)">
              <Database className="w-6 h-6 text-(--ink)" />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-(--ink)">Salesforce Mappings</h2>
              <p className="text-xs text-(--ink-mute) mt-0.5">
                Map your Salesforce fields, pipeline stages, and lead sources to power analytics and reporting.
              </p>
            </div>
          </div>
          <div className="hidden sm:flex items-center gap-3">
            <div className="text-right">
              <p className="text-xs text-(--ink-mute)">Configuration</p>
              <p className="text-sm font-semibold text-(--ink)">{completeSections} / {totalSections} sections</p>
            </div>
            <div className="w-10 h-10 rounded-xl flex items-center justify-center bg-(--surface-3)">
              {completeSections === totalSections ? (
                <CheckCircle2 className="w-5 h-5 text-(--ok)" />
              ) : (
                <span className="text-sm font-bold text-(--accent)">{Math.round((completeSections / totalSections) * 100)}%</span>
              )}
            </div>
          </div>
        </div>

        {mappingStatus?.completed_at && (
          <div className="mt-3 pt-3 border-t border-(--hairline) flex items-center gap-2">
            <CheckCircle2 className="w-3.5 h-3.5 text-(--ok)" />
            <span className="text-xs text-(--ink-mute)">
              Last saved {new Date(mappingStatus.completed_at).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' })}
            </span>
          </div>
        )}
      </div>

      {/* Success message */}
      {sectionSuccess && (
        <div className="flex items-center gap-2 p-3 rounded-xl bg-(--ok-soft) border border-(--ok-line) text-(--ok) text-sm">
          <CheckCircle2 className="w-4 h-4" /> Mappings saved successfully
        </div>
      )}

      {/* Error message */}
      {sectionError && (
        <div className="flex items-center gap-2 p-3 rounded-xl bg-(--crit-soft) border border-(--crit-line) text-(--crit) text-sm">
          <AlertTriangle className="w-4 h-4" /> {sectionError}
          <button onClick={() => setSectionError(null)} className="ml-auto text-(--crit)/60 hover:text-(--crit)">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Section 1: Field Mapping */}
      <MappingSection
        icon={Database}
        iconColor="bg-(--accent)"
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
            <div className="w-1.5 h-1.5 rounded-full bg-(--crit)" />
            <h4 className="text-xs font-semibold text-(--ink-soft) uppercase tracking-wider">Required Fields</h4>
            <span className="text-[10px] text-(--ink-mute) ml-1">
              {requiredConcepts.filter(c => fieldMappings[c.key]).length}/{requiredConcepts.length} mapped
            </span>
          </div>
          <div className="space-y-2.5">
            {requiredConcepts.map((concept) => (
              <FieldMappingRow
                key={concept.key}
                concept={concept}
                fieldOptions={getFieldOptionsForConcept(concept)}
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
            <div className="w-1.5 h-1.5 rounded-full bg-(--ink-mute)" />
            <h4 className="text-xs font-semibold text-(--ink-mute) uppercase tracking-wider">Optional Fields</h4>
            <span className="text-[10px] text-(--ink-mute) ml-1">Enhance data quality</span>
          </div>
          <div className="space-y-2.5">
            {optionalConcepts.map((concept) => (
              <FieldMappingRow
                key={concept.key}
                concept={concept}
                fieldOptions={getFieldOptionsForConcept(concept)}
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
        iconColor="bg-(--accent-2)"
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
          <div className="flex items-center gap-3 py-6 justify-center text-(--ink-mute)">
            <Info className="w-4 h-4" />
            <span className="text-sm">Map the <span className="text-(--ink-soft) font-medium">Lead Status</span> field above to configure stage mappings</span>
          </div>
        )}
      </MappingSection>

      {/* Section 2b: Lead Pipeline Buckets (custom funnel buckets) */}
      <MappingSection
        icon={ListChecks}
        iconColor="bg-(--accent-2)"
        title="Lead Pipeline Buckets"
        description="Customize your Lead funnel — disable predefined stages or add custom buckets like 'Transferred' or 'Not Viable'."
        status="complete"
        isOpen={openSections['lead-buckets']}
        onToggle={() => toggleSection('lead-buckets')}
      >
        <PipelineStageManager scope="Lead" />
      </MappingSection>

      {/* Section 3: Opportunity Stage Mapping */}
      <MappingSection
        icon={BarChart3}
        iconColor="bg-(--warn)"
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
          <div className="flex items-center gap-3 py-6 justify-center text-(--ink-mute)">
            <Info className="w-4 h-4" />
            <span className="text-sm">
              {hasOppObject
                ? <>Map the <span className="text-(--ink-soft) font-medium">Opp Stage</span> field above to configure opportunity stage mappings</>
                : 'Connect a Salesforce org with Opportunities to enable this section'}
            </span>
          </div>
        )}
      </MappingSection>

      {/* Section 3b: Opportunity Pipeline Buckets (custom funnel buckets) */}
      <MappingSection
        icon={BarChart3}
        iconColor="bg-(--warn)"
        title="Opportunity Pipeline Buckets"
        description="Customize your Opportunity funnel — disable predefined stages or add custom buckets independent of the Lead-side configuration."
        status={hasOppObject ? 'complete' : 'unavailable'}
        isOpen={openSections['opp-buckets']}
        onToggle={() => toggleSection('opp-buckets')}
      >
        {hasOppObject ? (
          <PipelineStageManager scope="Opportunity" />
        ) : (
          <div className="flex items-center gap-3 py-6 justify-center text-(--ink-mute)">
            <Info className="w-4 h-4" />
            <span className="text-sm">Connect a Salesforce org with Opportunities to customize Opp buckets</span>
          </div>
        )}
      </MappingSection>

      {/* Section 4a: Lead Source Mapping (Lead object) */}
      <MappingSection
        icon={Tags}
        iconColor="bg-(--ok)"
        title="Lead Source Mapping (Lead object)"
        description={leadSourceValues.length > 0
          ? `Map ${leadSourceTotalCount} Lead-side source values to advertising channel groups`
          : 'Map the Lead.lead_source picklist values to channel groups \u2014 requires Lead Source (Lead object) field mapped above'}
        status={sourcesStatus}
        isOpen={openSections['lead-sources']}
        onToggle={() => toggleSection('lead-sources')}
        progress={leadSourceValues.length > 0 ? { mapped: leadSourceMappedCount, total: leadSourceTotalCount } : undefined}
        saving={savingSection === 'lead-sources'}
        dirty={sourcesDirty}
        onSave={leadSourceValues.length > 0 ? handleSaveLeadSources : undefined}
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
          <div className="flex items-center gap-3 py-6 justify-center text-(--ink-mute)">
            <Info className="w-4 h-4" />
            <span className="text-sm">Map the <span className="text-(--ink-soft) font-medium">Lead Source (Lead object)</span> field above to configure Lead-side channel group mappings</span>
          </div>
        )}
      </MappingSection>

      {/* Section 4b: Lead Source Mapping (Opportunity object) */}
      <MappingSection
        icon={Tags}
        iconColor="bg-(--warn)"
        title="Lead Source Mapping (Opportunity object)"
        description={oppLeadSourceValues.length > 0
          ? `Map ${oppLeadSourceTotalCount} Opportunity-side source values to advertising channel groups`
          : 'Map the Opportunity-side lead source picklist values to channel groups \u2014 requires Lead Source (Opportunity object) field mapped above'}
        status={oppSourcesStatus}
        isOpen={openSections['opp-sources']}
        onToggle={() => toggleSection('opp-sources')}
        progress={oppLeadSourceValues.length > 0 ? { mapped: oppLeadSourceMappedCount, total: oppLeadSourceTotalCount } : undefined}
        saving={savingSection === 'opp-sources'}
        dirty={oppSourcesDirty}
        onSave={oppLeadSourceValues.length > 0 ? handleSaveOppLeadSources : undefined}
        onUndo={oppLeadSourceValues.length > 0 ? () => setOppLeadSourceMappings({ ...initialOppLeadSourceMappings }) : undefined}
      >
        {oppLeadSourceValues.length > 0 ? (
          <LeadSourceMappingTable
            leadSourceValues={oppLeadSourceValues}
            leadSourceGroups={leadSourceGroups}
            leadSourceMappings={oppLeadSourceMappings}
            setLeadSourceMappings={setOppLeadSourceMappings}
            showCreateGroup={showCreateGroup}
            setShowCreateGroup={setShowCreateGroup}
            newGroupLabel={newGroupLabel}
            setNewGroupLabel={setNewGroupLabel}
            creatingGroup={creatingGroup}
            onCreateGroup={handleCreateGroup}
            onDeleteGroup={handleDeleteGroup}
          />
        ) : (
          <div className="flex items-center gap-3 py-6 justify-center text-(--ink-mute)">
            <Info className="w-4 h-4" />
            <span className="text-sm">Map the <span className="text-(--ink-soft) font-medium">Lead Source (Opportunity object)</span> field above to configure Opportunity-side channel group mappings</span>
          </div>
        )}
      </MappingSection>

      {/* Section 5: Campaign Mapping */}
      <MappingSection
        icon={Megaphone}
        iconColor="bg-(--accent-2)"
        title="Campaign Mapping"
        description={campaignsStatus === 'unavailable'
          ? 'Link lead sources to ad campaigns for spend attribution — requires lead source mapping and connected ad accounts'
          : `Link ${campaignTotalEligible} lead sources to specific ad campaigns for spend tracking`}
        status={campaignsStatus}
        isOpen={openSections['campaigns']}
        onToggle={() => toggleSection('campaigns')}
        progress={campaignTotalEligible > 0 ? { mapped: campaignMappedCount, total: campaignTotalEligible } : undefined}
        saving={savingSection === 'campaigns'}
        dirty={campaignsDirty}
        onSave={campaignTotalEligible > 0 ? handleSaveCampaigns : undefined}
        onUndo={campaignTotalEligible > 0 ? () => setCampaignMappings({ ...initialCampaignMappings }) : undefined}
      >
        {campaignsStatus === 'unavailable' ? (
          <div className="flex items-center gap-3 py-6 justify-center text-(--ink-mute)">
            <Info className="w-4 h-4" />
            <span className="text-sm">Complete lead source mapping and connect an ad platform to enable campaign mapping</span>
          </div>
        ) : (
          <CampaignMappingPanel
            // Pass the union of Lead-side + Opp-side values + mappings so the
            // campaign panel attaches campaigns to any source mapped to
            // google_ads/meta_ads from either object. A value present on both
            // sides shows once (deduped by `value`).
            leadSourceValues={(() => {
              const seen = new Set<string>()
              const out: LeadSourceValue[] = []
              for (const sv of [...leadSourceValues, ...oppLeadSourceValues]) {
                if (seen.has(sv.value)) continue
                seen.add(sv.value)
                out.push(sv)
              }
              return out
            })()}
            leadSourceMappings={{ ...oppLeadSourceMappings, ...leadSourceMappings }}
            availableCampaigns={availableCampaigns}
            campaignMappings={campaignMappings}
            setCampaignMappings={setCampaignMappings}
          />
        )}
      </MappingSection>
    </div>
  )
}

// Keep default export for backward compatibility with existing route
export default function SalesforceMappingWizard() {
  return (
    <div className="min-h-screen bg-(--canvas)">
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
        ? 'border-(--ok-line) bg-(--ok-soft)'
        : 'border-(--hairline) bg-(--surface)'
    )}>
      <div className="flex flex-col sm:flex-row sm:items-center gap-3">
        {/* Left: concept info */}
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2">
            {isMapped || (isCallerPhone && sameAsPhone) ? (
              <CheckCircle2 className="w-3.5 h-3.5 text-(--ok) shrink-0" />
            ) : (
              <div className="w-3.5 h-3.5 rounded-full border border-(--hairline-2) shrink-0" />
            )}
            <span className="text-sm font-medium text-(--ink)">{concept.label}</span>
            {concept.required && <span className="text-(--crit) text-[10px]">Required</span>}
          </div>
          <p className="text-[11px] text-(--ink-mute) mt-0.5 ml-5.5 leading-relaxed">{concept.description}</p>
          {autoDetected && !value && (
            <div className="flex items-center gap-1.5 mt-1.5 ml-5.5">
              <Sparkles className="w-3 h-3 text-(--accent)" />
              <span className="text-[11px] text-(--accent)">
                Suggested: {autoDetected.field_label || autoDetected.field_api_name}
                {autoDetected.mapping_confidence != null && (
                  <span className="text-(--accent)/60 ml-1">({Math.round(autoDetected.mapping_confidence * 100)}%)</span>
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
        <div className="mt-3 pt-3 border-t border-(--hairline)">
          <label className="flex items-start gap-2.5 cursor-pointer group">
            <input
              type="checkbox"
              checked={sameAsPhone || false}
              onChange={(e) => onSameAsPhoneChange(e.target.checked)}
              className="mt-0.5 w-4 h-4 rounded border-(--hairline) bg-(--surface-2) text-(--accent) focus:ring-(--accent-line) focus:ring-offset-0"
            />
            <div>
              <span className="text-sm text-(--ink-soft) group-hover:text-(--ink) transition-colors">
                Same as standard Phone field
              </span>
              <p className="text-[11px] text-(--ink-mute) mt-0.5">
                Check this if Lead.Phone already contains the caller's actual phone number
              </p>
            </div>
          </label>

          {!sameAsPhone && (
            <div className="mt-2 flex items-start gap-2 px-3 py-2 rounded-lg bg-(--warn-soft) border border-(--warn-line)">
              <Info className="w-3.5 h-3.5 text-(--warn) shrink-0 mt-0.5" />
              <p className="text-[11px] text-(--warn)/80 leading-relaxed">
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
            ? 'border-(--accent-line) bg-(--accent-soft)'
            : 'border-(--warn-line) bg-(--warn-soft)'
        )}>
          <div className="flex items-center gap-2 mb-2">
            {hasSelection ? (
              <>
                <Sparkles className="w-3.5 h-3.5 text-(--accent)" />
                <span className="text-xs font-semibold text-(--accent) uppercase tracking-wider">
                  {selected.size} selected
                </span>
                <span className="text-[11px] text-(--accent)/60">— now click a stage below to assign</span>
                <button
                  onClick={() => setSelected(new Set())}
                  className="ml-auto text-[11px] text-(--ink-mute) hover:text-(--ink) transition-colors"
                >
                  Clear
                </button>
              </>
            ) : (
              <>
                <AlertTriangle className="w-3.5 h-3.5 text-(--warn)" />
                <span className="text-xs font-semibold text-(--warn) uppercase tracking-wider">
                  Unassigned ({unassigned.length})
                </span>
                <span className="text-[11px] text-(--warn)/50">— click to select, then click a stage</span>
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
                      ? 'bg-(--accent-soft) text-(--accent) border-(--accent-line) ring-1 ring-(--accent-line) shadow-(--shadow-sm)'
                      : 'bg-(--warn-soft) text-(--warn) border-(--warn-line) hover:border-(--warn-line) hover:bg-(--warn-soft)'
                  )}
                >
                  {isSelected && <Check className="w-3 h-3 mr-1 text-(--accent)" />}
                  {pv.label || pv.value}
                </button>
              )
            })}
          </div>
          {unassigned.length > 3 && (
            <div className="flex gap-2 mt-2.5">
              <button
                onClick={() => setSelected(new Set(unassigned.map(pv => pv.value)))}
                className="text-[11px] text-(--ink-mute) hover:text-(--accent) transition-colors"
              >
                Select all
              </button>
            </div>
          )}
        </div>
      )}

      {/* New stage — auto-calculated */}
      {newStageInfo && (
        <div className="rounded-xl border border-(--accent-line) bg-(--accent-soft) overflow-hidden">
          <div className="flex items-center gap-3 px-4 py-3">
            <div className="w-3 h-3 rounded-full shrink-0" style={{ backgroundColor: newStageInfo.color }} />
            <span className="text-sm font-semibold text-(--ink)">{newStageInfo.label}</span>
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium bg-(--accent-soft) text-(--accent) border border-(--accent-line)">
              Auto
            </span>
            <span className="text-[11px] text-(--ink-mute) ml-auto">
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
                ? 'border-(--accent-line) hover:border-(--accent-line) hover:bg-(--accent-soft) cursor-pointer ring-1 ring-transparent hover:ring-(--accent-line)'
                : 'border-(--hairline) bg-(--surface)'
            )}
          >
            {/* Stage header */}
            <div className={cn(
              'flex items-center gap-3 px-4 py-3 border-b border-(--hairline) transition-colors',
              hasSelection ? 'bg-(--surface-2)/40' : 'bg-(--surface-2)'
            )}>
              <div className="w-3 h-3 rounded-full shrink-0" style={{ backgroundColor: typedInfo.color }} />
              <div className="flex-1 min-w-0">
                <span className="text-sm font-semibold text-(--ink)">{typedInfo.label}</span>
              </div>
              {hasSelection && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium bg-(--accent-soft) text-(--accent) border border-(--accent-line)">
                  <Plus className="w-2.5 h-2.5" /> Drop here
                </span>
              )}
              <span className="text-[11px] text-(--ink-mute) tabular-nums shrink-0">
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
                    className="inline-flex items-center gap-1 px-2.5 py-1 text-xs rounded-lg bg-(--surface-3) text-(--ink) border border-(--hairline) hover:border-(--crit-line) hover:bg-(--crit-soft) hover:text-(--crit) transition-colors group cursor-pointer"
                    title="Click to unassign"
                  >
                    {picklistData.values.find(pv => pv.value === val)?.label || val}
                    <X className="w-3 h-3 text-(--ink-mute) group-hover:text-(--crit) transition-colors" />
                  </span>
                ))}
                {assigned.length === 0 && !hasSelection && (
                  <span className="text-xs text-(--ink-mute) italic">No values assigned</span>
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
          <div className="flex items-center gap-2 p-3 rounded-xl border border-(--accent-line) bg-(--accent-soft)">
            <input
              type="text"
              value={newGroupLabel}
              onChange={(e) => setNewGroupLabel(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && onCreateGroup()}
              placeholder="Group name (e.g. Referral, Website, SEO)"
              className="flex-1 px-3 py-1.5 text-sm bg-(--surface) border border-(--hairline) rounded-lg text-(--ink) placeholder-gray-500 focus:outline-none focus:border-(--accent)"
              autoFocus
            />
            <button
              onClick={onCreateGroup}
              disabled={creatingGroup || !newGroupLabel.trim()}
              className="flex items-center gap-1 px-3 py-1.5 text-xs font-medium bg-(--accent-soft) text-(--accent) rounded-lg border border-(--accent-line) hover:bg-(--accent-soft) transition-colors disabled:opacity-50"
            >
              {creatingGroup ? <Loader2 className="w-3 h-3 animate-spin" /> : <Check className="w-3 h-3" />}
              Create
            </button>
            <button
              onClick={() => { setShowCreateGroup(false); setNewGroupLabel('') }}
              className="p-1.5 text-(--ink-mute) hover:text-(--ink) transition-colors"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        ) : (
          <button
            onClick={() => setShowCreateGroup(true)}
            className="flex items-center gap-1.5 px-3 py-2 text-xs text-(--accent) hover:text-(--accent) hover:bg-(--accent-soft) rounded-lg transition-colors border border-transparent hover:border-(--accent-line)"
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
            ? 'border-(--accent-line) bg-(--accent-soft)'
            : 'border-(--warn-line) bg-(--warn-soft)'
        )}>
          <div className="flex items-center gap-2 mb-2">
            {hasSelection ? (
              <>
                <Sparkles className="w-3.5 h-3.5 text-(--accent)" />
                <span className="text-xs font-semibold text-(--accent) uppercase tracking-wider">
                  {selected.size} selected
                </span>
                <span className="text-[11px] text-(--accent)/60">— now click a group below to assign</span>
                <button
                  onClick={() => setSelected(new Set())}
                  className="ml-auto text-[11px] text-(--ink-mute) hover:text-(--ink) transition-colors"
                >
                  Clear
                </button>
              </>
            ) : (
              <>
                <AlertTriangle className="w-3.5 h-3.5 text-(--warn)" />
                <span className="text-xs font-semibold text-(--warn) uppercase tracking-wider">
                  Unassigned ({unassigned.length})
                </span>
                <span className="text-[11px] text-(--warn)/50">— click to select, then click a group</span>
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
                      ? 'bg-(--accent-soft) text-(--accent) border-(--accent-line) ring-1 ring-(--accent-line) shadow-(--shadow-sm)'
                      : 'bg-(--warn-soft) text-(--warn) border-(--warn-line) hover:border-(--warn-line) hover:bg-(--warn-soft)'
                  )}
                >
                  {isSelected && <Check className="w-3 h-3 mr-1 text-(--accent)" />}
                  {sv.value}
                </button>
              )
            })}
          </div>
          {unassigned.length > 3 && (
            <div className="flex gap-2 mt-2.5">
              <button
                onClick={() => setSelected(new Set(unassigned.map(sv => sv.value)))}
                className="text-[11px] text-(--ink-mute) hover:text-(--accent) transition-colors"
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
                ? 'border-(--accent-line) hover:border-(--accent-line) hover:bg-(--accent-soft) cursor-pointer ring-1 ring-transparent hover:ring-(--accent-line)'
                : 'border-(--hairline) bg-(--surface)'
            )}
          >
            <div className={cn(
              'flex items-center gap-3 px-4 py-3 border-b border-(--hairline) transition-colors',
              hasSelection ? 'bg-(--surface-2)/40' : 'bg-(--surface-2)'
            )}>
              <div className="w-3 h-3 rounded-full shrink-0" style={{ backgroundColor: color }} />
              <span className="text-sm font-semibold text-(--ink) flex-1">{group.group_label}</span>
              {hasSelection && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium bg-(--accent-soft) text-(--accent) border border-(--accent-line)">
                  <Plus className="w-2.5 h-2.5" /> Drop here
                </span>
              )}
              {!group.is_default && !hasSelection && (
                <button
                  onClick={(e) => { e.stopPropagation(); onDeleteGroup(group.group_name) }}
                  className="p-1 text-(--ink-mute) hover:text-(--crit) transition-colors rounded-md hover:bg-(--crit-soft)"
                  title="Delete custom group"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              )}
              <span className="text-[11px] text-(--ink-mute) tabular-nums shrink-0">
                {assigned.length} source{assigned.length !== 1 ? 's' : ''}
              </span>
            </div>

            <div className="px-4 py-3">
              <div className="flex flex-wrap gap-1.5">
                {assigned.map(val => (
                  <span
                    key={val}
                    onClick={(e) => { e.stopPropagation(); unassignValue(val) }}
                    className="inline-flex items-center gap-1 px-2.5 py-1 text-xs rounded-lg bg-(--surface-3) text-(--ink) border border-(--hairline) hover:border-(--crit-line) hover:bg-(--crit-soft) hover:text-(--crit) transition-colors group cursor-pointer"
                    title="Click to unassign"
                  >
                    {val}
                    <X className="w-3 h-3 text-(--ink-mute) group-hover:text-(--crit) transition-colors" />
                  </span>
                ))}
                {assigned.length === 0 && !hasSelection && (
                  <span className="text-xs text-(--ink-mute) italic">No values assigned</span>
                )}
              </div>
            </div>
          </div>
        )
      })}
    </div>
  )
}
