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
    // Sources eligible per platform = mapped to that group
    for (const sv of data.campaignEligibleSources) {
      const groupName = data.leadSourceMappings[sv.value] || data.oppLeadSourceMappings[sv.value]
      if (groupName && groups[groupName]) groups[groupName].sources.push(sv.value)
    }
    // Campaigns by platform, sorted by spend desc
    for (const c of data.availableCampaigns) {
      if (groups[c.platform]) groups[c.platform].campaigns.push(c)
    }
    for (const g of Object.values(groups)) {
      g.campaigns.sort((a, b) => (b.spend_30d ?? 0) - (a.spend_30d ?? 0))
    }
    return groups
  }, [data])

  const [selectedSource, setSelectedSource] = useState<{ platform: string; value: string } | null>(null)

  const fmtSpend = (s?: number) =>
    typeof s === 'number' ? `$${s.toLocaleString(undefined, { maximumFractionDigits: 0 })}` : '—'

  const isSourceMappedTo = (sourceValue: string, platform: string, campaignId: string) =>
    (data.campaignMappings[sourceValue] || []).some(
      (m) => m.platform === platform && m.campaign_id === campaignId
    )

  const linkCount = (platform: string, campaignId: string) =>
    Object.values(data.campaignMappings).reduce(
      (sum, infos) => sum + infos.filter((i) => i.platform === platform && i.campaign_id === campaignId).length,
      0
    )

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
              {/* Sources column */}
              <div>
                <div className="cm-side-head">Lead sources ({totalSources})</div>
                <div className="cm-side">
                  {group.sources.length === 0 ? (
                    <div style={{ padding: 12, color: 'var(--ink-mute)', fontSize: 12 }}>
                      No sources mapped to {meta.label} yet.
                    </div>
                  ) : (
                    group.sources.map((sv) => {
                      const linked = (data.campaignMappings[sv] || []).length > 0
                      const sel = selectedSource?.value === sv && selectedSource.platform === p
                      return (
                        <button
                          type="button"
                          key={sv}
                          className={`cm-row${!linked ? ' unmapped' : ''}${sel ? ' selected' : ''}`}
                          onClick={() => setSelectedSource(sel ? null : { platform: p, value: sv })}
                        >
                          <span className="cm-row-name">{sv}</span>
                          <span className={`cm-row-meta ${linked ? 'linked' : 'unm'}`}>
                            {linked ? '● linked' : 'unmapped'}
                          </span>
                        </button>
                      )
                    })
                  )}
                </div>
              </div>

              <div className="cm-arrow">
                <Icon name="arrow_right" size={20} />
              </div>

              {/* Campaigns column */}
              <div>
                <div className="cm-side-head">Campaigns · by spend</div>
                <div className="cm-side">
                  {group.campaigns.length === 0 ? (
                    <div style={{ padding: 12, color: 'var(--ink-mute)', fontSize: 12 }}>
                      No campaigns synced from {meta.label} yet.
                    </div>
                  ) : (
                    group.campaigns.map((c) => {
                      const links = linkCount(p, c.campaign_id)
                      const sel = !!selectedSource && selectedSource.platform === p
                      const isMappedToSelected =
                        sel && isSourceMappedTo(selectedSource!.value, p, c.campaign_id)
                      return (
                        <button
                          type="button"
                          key={c.campaign_id}
                          className={`cm-row${isMappedToSelected ? ' selected' : ''}`}
                          disabled={!sel}
                          onClick={() => {
                            if (!selectedSource) return
                            const sv = selectedSource.value
                            const existing = data.campaignMappings[sv] || []
                            const has = existing.some(
                              (m) => m.platform === p && m.campaign_id === c.campaign_id
                            )
                            const next: CampaignInfoType[] = has
                              ? existing.filter(
                                  (m) => !(m.platform === p && m.campaign_id === c.campaign_id)
                                )
                              : [
                                  ...existing,
                                  { platform: p, campaign_id: c.campaign_id, campaign_name: c.campaign_name },
                                ]
                            data.setCampaignMappings((prev) => {
                              const out = { ...prev }
                              if (next.length === 0) delete out[sv]
                              else out[sv] = next
                              return out
                            })
                          }}
                        >
                          <span className="cm-row-name">{c.campaign_name}</span>
                          <span className="cm-row-spend">{fmtSpend(c.spend_30d)}</span>
                          {links > 0 && <span className="cm-row-meta linked">● {links} linked</span>}
                        </button>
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
        Tip: click a source to select it, then click campaigns on the right to map. Click again to remove.
      </div>
    </>
  )
}
