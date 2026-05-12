import { useMemo, useState } from 'react'
import { Icon } from '../Icon'
import type { UseSalesforceMappingDataResult, CampaignInfoType } from './useSalesforceMappingData'

const PLATFORM_META: Record<string, { color: string; label: string }> = {
  google_ads: { color: '#4285F4', label: 'Google Ads' },
  meta_ads: { color: '#1877F2', label: 'Meta Ads' },
}

interface Props {
  data: UseSalesforceMappingDataResult
}

export function CampaignBody({ data }: Props) {
  const platforms = useMemo(() => {
    const groups: Record<string, { sources: string[]; campaigns: typeof data.availableCampaigns }> = {
      google_ads: { sources: [], campaigns: [] },
      meta_ads: { sources: [], campaigns: [] },
    }
    for (const sv of data.campaignEligibleSources) {
      const groupName = data.leadSourceMappings[sv.value] || data.oppLeadSourceMappings[sv.value]
      if (groupName && groups[groupName]) groups[groupName].sources.push(sv.value)
    }
    for (const c of data.availableCampaigns) {
      if (groups[c.platform]) groups[c.platform].campaigns.push(c)
    }
    for (const g of Object.values(groups)) {
      g.campaigns.sort((a, b) => (b.spend_30d ?? 0) - (a.spend_30d ?? 0))
    }
    return groups
  }, [data])

  // Reverse map: `${platform}|${campaign_id}` → array of source values mapped to it.
  // Computed once per campaignMappings change so per-row lookups are O(1).
  const reverseMap = useMemo(() => {
    const out: Record<string, string[]> = {}
    for (const [sv, infos] of Object.entries(data.campaignMappings)) {
      for (const m of infos) {
        const key = `${m.platform}|${m.campaign_id}`
        if (!out[key]) out[key] = []
        out[key].push(sv)
      }
    }
    return out
  }, [data.campaignMappings])

  const [selectedSource, setSelectedSource] = useState<{ platform: string; value: string } | null>(null)
  const [expandedCampaign, setExpandedCampaign] = useState<string | null>(null)

  const fmtSpend = (s?: number) =>
    typeof s === 'number' ? `$${s.toLocaleString(undefined, { maximumFractionDigits: 0 })}` : '—'

  const isSourceMappedTo = (sourceValue: string, platform: string, campaignId: string) =>
    (data.campaignMappings[sourceValue] || []).some(
      (m) => m.platform === platform && m.campaign_id === campaignId
    )

  const removeLink = (sourceValue: string, platform: string, campaignId: string) => {
    const existing = data.campaignMappings[sourceValue] || []
    const next = existing.filter((m) => !(m.platform === platform && m.campaign_id === campaignId))
    data.setCampaignMappings((prev) => {
      const out = { ...prev }
      if (next.length === 0) delete out[sourceValue]
      else out[sourceValue] = next
      return out
    })
  }

  const toggleLink = (sourceValue: string, platform: string, campaign: { campaign_id: string; campaign_name: string }) => {
    const existing = data.campaignMappings[sourceValue] || []
    const has = existing.some((m) => m.platform === platform && m.campaign_id === campaign.campaign_id)
    const next: CampaignInfoType[] = has
      ? existing.filter((m) => !(m.platform === platform && m.campaign_id === campaign.campaign_id))
      : [...existing, { platform, campaign_id: campaign.campaign_id, campaign_name: campaign.campaign_name }]
    data.setCampaignMappings((prev) => {
      const out = { ...prev }
      if (next.length === 0) delete out[sourceValue]
      else out[sourceValue] = next
      return out
    })
  }

  return (
    <>
      {(['google_ads', 'meta_ads'] as const).map((p) => {
        const meta = PLATFORM_META[p]
        const group = platforms[p]
        if (!group) return null
        const totalSources = group.sources.length
        const unmapped = group.sources.filter((sv) => !(data.campaignMappings[sv]?.length)).length

        return (
          <div key={p} className="cm-panel">
            <div className="cm-panel-head">
              <div className="cm-platform-dot" style={{ background: meta.color }} />
              <div className="cm-platform-name">{meta.label}</div>
              <div className="cm-platform-meta">
                {totalSources} {totalSources === 1 ? 'source' : 'sources'} ·{' '}
                {group.campaigns.length} {group.campaigns.length === 1 ? 'campaign' : 'campaigns'}
                {unmapped > 0 && (
                  <>
                    {' '}· <span style={{ color: 'var(--warn)' }}>{unmapped} unmapped</span>
                  </>
                )}
              </div>
            </div>

            <div className="cm-grid">
              {/* Sources column — each source row shows its linked campaign chips inline */}
              <div>
                <div className="cm-side-head">Lead sources ({totalSources})</div>
                <div className="cm-side">
                  {group.sources.length === 0 ? (
                    <div style={{ padding: 12, color: 'var(--ink-mute)', fontSize: 12 }}>
                      No sources mapped to {meta.label} yet.
                    </div>
                  ) : (
                    group.sources.map((sv) => {
                      const linkedCampaigns = (data.campaignMappings[sv] || []).filter(
                        (m) => m.platform === p
                      )
                      const linked = linkedCampaigns.length > 0
                      const sel = selectedSource?.value === sv && selectedSource.platform === p
                      return (
                        <div key={sv} className={`cm-source${sel ? ' selected' : ''}${!linked ? ' unmapped' : ''}`}>
                          <button
                            type="button"
                            className="cm-source-head"
                            onClick={() => setSelectedSource(sel ? null : { platform: p, value: sv })}
                            aria-expanded={sel}
                          >
                            <span className="cm-row-name">{sv}</span>
                            <span className={`cm-row-meta ${linked ? 'linked' : 'unm'}`}>
                              {linked ? `● ${linkedCampaigns.length} ${linkedCampaigns.length === 1 ? 'campaign' : 'campaigns'}` : 'unmapped'}
                            </span>
                          </button>
                          {linkedCampaigns.length > 0 && (
                            <div className="cm-source-links">
                              {linkedCampaigns.map((m) => (
                                <span key={m.campaign_id} className="cm-link-chip" title={m.campaign_name}>
                                  {m.campaign_name}
                                  <button
                                    type="button"
                                    className="x"
                                    aria-label={`Unlink ${m.campaign_name} from ${sv}`}
                                    onClick={(e) => {
                                      e.stopPropagation()
                                      removeLink(sv, p, m.campaign_id)
                                    }}
                                  >
                                    ×
                                  </button>
                                </span>
                              ))}
                            </div>
                          )}
                        </div>
                      )
                    })
                  )}
                </div>
              </div>

              <div className="cm-arrow">
                <Icon name="arrow_right" size={20} />
              </div>

              {/* Campaigns column — each campaign shows its linked sources when expanded */}
              <div>
                <div className="cm-side-head">Campaigns · by spend</div>
                <div className="cm-side">
                  {group.campaigns.length === 0 ? (
                    <div style={{ padding: 12, color: 'var(--ink-mute)', fontSize: 12 }}>
                      No campaigns synced from {meta.label} yet.
                    </div>
                  ) : (
                    group.campaigns.map((c) => {
                      const key = `${p}|${c.campaign_id}`
                      const linkedSources = reverseMap[key] || []
                      const isMappedToSelected =
                        !!selectedSource &&
                        selectedSource.platform === p &&
                        isSourceMappedTo(selectedSource.value, p, c.campaign_id)
                      const expanded = expandedCampaign === c.campaign_id
                      const canClickToMap = !!selectedSource && selectedSource.platform === p
                      return (
                        <div
                          key={c.campaign_id}
                          className={`cm-campaign${isMappedToSelected ? ' selected' : ''}${expanded ? ' expanded' : ''}`}
                        >
                          <div className="cm-campaign-head">
                            <button
                              type="button"
                              className="cm-campaign-main"
                              disabled={!canClickToMap}
                              onClick={() => {
                                if (!selectedSource) return
                                toggleLink(selectedSource.value, p, c)
                              }}
                              title={canClickToMap
                                ? (isMappedToSelected ? 'Click to unlink' : 'Click to map selected source')
                                : 'Select a source on the left first'}
                            >
                              <span className="cm-row-name">{c.campaign_name}</span>
                              <span className="cm-row-spend">{fmtSpend(c.spend_30d)}</span>
                              {linkedSources.length > 0 && (
                                <span className="cm-row-meta linked">
                                  ● {linkedSources.length} {linkedSources.length === 1 ? 'source' : 'sources'}
                                </span>
                              )}
                            </button>
                            <button
                              type="button"
                              className="cm-campaign-toggle"
                              onClick={() => setExpandedCampaign(expanded ? null : c.campaign_id)}
                              aria-label={expanded ? 'Hide linked sources' : 'Show linked sources'}
                              aria-expanded={expanded}
                            >
                              <Icon name={expanded ? 'chevron' : 'chevron_r'} size={14} />
                            </button>
                          </div>
                          {expanded && (
                            <div className="cm-campaign-sources">
                              {linkedSources.length === 0 ? (
                                <div className="cm-empty">No sources mapped to this campaign yet.</div>
                              ) : (
                                linkedSources.map((sv) => (
                                  <span key={sv} className="cm-link-chip">
                                    {sv}
                                    <button
                                      type="button"
                                      className="x"
                                      aria-label={`Unlink ${sv} from ${c.campaign_name}`}
                                      onClick={() => removeLink(sv, p, c.campaign_id)}
                                    >
                                      ×
                                    </button>
                                  </span>
                                ))
                              )}
                            </div>
                          )}
                        </div>
                      )
                    })
                  )}
                </div>
              </div>
            </div>
          </div>
        )
      })}

      <div
        style={{
          padding: 12,
          background: 'var(--surface-2)',
          border: '1px dashed var(--divider)',
          borderRadius: 'var(--r-md)',
          fontSize: 12,
          color: 'var(--ink-mute)',
        }}
      >
        Tip: click a source on the left to select it, then click campaigns on the right to map / unmap.
        Click the chevron on any campaign row to see which sources are mapped to it.
      </div>
    </>
  )
}
