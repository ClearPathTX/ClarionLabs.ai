import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowUpDown, Download } from 'lucide-react'
import {
  googleAdsDashboardApi,
  type CampaignRow,
} from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import {
  buildOptions,
  buildDrillQuery,
  getDashboardBasePath,
  type PanelProps,
} from '../shared/panelOptions'
import { fmtCurrency, fmtCompact, fmtPct, fmtX } from '../shared/format'

type SortKey = 'spend' | 'clicks' | 'impressions' | 'conversions' | 'roas' | 'ctr' | 'pacing_pct'

const statusPill = (status: string | null, pacing: number) => {
  if (status === 'PAUSED') return { cls: 'gads-pill-mute', label: 'Paused' }
  if (status === 'REMOVED' || status === 'ARCHIVED')
    return { cls: 'gads-pill-mute', label: 'Archived' }
  if (pacing < 50) return { cls: 'gads-pill-err', label: 'Under-pacing' }
  if (pacing < 70) return { cls: 'gads-pill-warn', label: 'Slow' }
  if (pacing > 120) return { cls: 'gads-pill-warn', label: 'Over-pacing' }
  return { cls: 'gads-pill-ok', label: 'Healthy' }
}

export const CampaignsTable = (scope: PanelProps) => {
  const navigate = useNavigate()
  const [rows, setRows] = useState<CampaignRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [sortKey, setSortKey] = useState<SortKey>('spend')
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc')
  const [search, setSearch] = useState('')

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getCampaignsTable(buildOptions(scope))
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Campaigns table load failed', err)
          setError('Could not load campaigns')
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    scope.customerId,
    scope.campaignId,
    scope.days,
    scope.startDate,
    scope.endDate,
    scope.refreshNonce,
  ])

  const sorted = useMemo(() => {
    const filtered = search
      ? rows.filter(r => r.campaign_name.toLowerCase().includes(search.toLowerCase()))
      : rows
    const sgn = sortDir === 'desc' ? -1 : 1
    return [...filtered].sort((a, b) => sgn * ((a[sortKey] as number) - (b[sortKey] as number)))
  }, [rows, sortKey, sortDir, search])

  const handleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortDir(d => (d === 'desc' ? 'asc' : 'desc'))
    } else {
      setSortKey(key)
      setSortDir('desc')
    }
  }

  const drillQuery = buildDrillQuery(scope)
  const basePath = getDashboardBasePath()

  const SortHeader = ({ keyName, label }: { keyName: SortKey; label: string }) => (
    <th
      className="r"
      style={{ cursor: 'pointer', userSelect: 'none' }}
      onClick={() => handleSort(keyName)}
    >
      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
        {label}
        <ArrowUpDown size={11} opacity={sortKey === keyName ? 1 : 0.4} />
      </span>
    </th>
  )

  return (
    <div className="gads-panel" style={{ padding: 0, overflow: 'hidden' }}>
      <div
        style={{
          padding: '14px 18px',
          borderBottom: '1px solid var(--hairline)',
          display: 'flex',
          gap: 10,
          alignItems: 'center',
        }}
      >
        <input
          type="text"
          placeholder="Search campaigns…"
          value={search}
          onChange={e => setSearch(e.target.value)}
          className="gads-date-input"
          style={{ width: 280 }}
        />
        <span
          className="gads-table-row-secondary"
          style={{ marginLeft: 'auto' }}
        >
          {sorted.length} campaigns
        </span>
        <button
          className="gads-btn gads-btn-ghost"
          type="button"
          onClick={() =>
            googleAdsDashboardApi.exportCampaignsToCSV(sorted, 'google_ads_campaigns')
          }
        >
          <Download size={14} />
          Export
        </button>
      </div>
      {loading && (
        <div style={{ padding: 22 }}>
          <PanelLoading height={36} rows={6} />
        </div>
      )}
      {error && <PanelError message={error} />}
      {!loading && !error && sorted.length === 0 && <PanelEmpty />}
      {!loading && !error && sorted.length > 0 && (
        <div style={{ overflowX: 'auto' }}>
          <table className="gads-table">
            <thead>
              <tr>
                <th>Campaign</th>
                <th className="r">Status</th>
                <SortHeader keyName="spend" label="Spend" />
                <th className="r">Budget</th>
                <SortHeader keyName="pacing_pct" label="Pacing" />
                <SortHeader keyName="impressions" label="Impr." />
                <SortHeader keyName="clicks" label="Clicks" />
                <SortHeader keyName="ctr" label="CTR" />
                <SortHeader keyName="conversions" label="Conv." />
                <th className="r">CPA</th>
                <SortHeader keyName="roas" label="ROAS" />
              </tr>
            </thead>
            <tbody>
              {sorted.map(r => {
                const pill = statusPill(r.status, r.pacing_pct)
                return (
                  <tr
                    key={r.campaign_id}
                    className="gads-clickable"
                    onClick={() =>
                      navigate(
                        `${basePath}/campaign/${r.campaign_id}?${drillQuery}`,
                      )
                    }
                  >
                    <td>
                      <div className="gads-table-row-primary">
                        <span>{r.campaign_name}</span>
                        <span className="gads-table-row-secondary">
                          {r.channel_type ?? '—'} · {r.bidding_strategy ?? 'Auto'}
                        </span>
                      </div>
                    </td>
                    <td className="r">
                      <span className={`gads-pill ${pill.cls}`}>
                        <span className="gads-chip-dot" />
                        {pill.label}
                      </span>
                    </td>
                    <td className="r gads-mono">{fmtCurrency(r.spend)}</td>
                    <td className="r gads-mono">
                      {r.budget_amount > 0 ? `${fmtCurrency(r.budget_amount)}/d` : '—'}
                    </td>
                    <td className="r gads-mono">
                      {r.pacing_pct > 0 ? `${r.pacing_pct.toFixed(0)}%` : '—'}
                    </td>
                    <td className="r gads-mono">{fmtCompact(r.impressions)}</td>
                    <td className="r gads-mono">{fmtCompact(r.clicks)}</td>
                    <td className="r gads-mono">{fmtPct(r.ctr)}</td>
                    <td className="r gads-mono">{fmtCompact(r.conversions)}</td>
                    <td className="r gads-mono">
                      {r.cost_per_conversion === 0 ? '—' : fmtCurrency(r.cost_per_conversion)}
                    </td>
                    <td className="r gads-mono" style={{ color: 'var(--ok)' }}>
                      {r.roas === 0 ? '—' : fmtX(r.roas)}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
