import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Download } from 'lucide-react'
import {
  googleAdsDashboardApi,
  type KeywordRow,
} from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import {
  buildOptions,
  buildDrillQuery,
  getDashboardBasePath,
  type PanelProps,
} from '../shared/panelOptions'
import { fmtCurrency, fmtCompact, fmtPct } from '../shared/format'

const qsColor = (qs: number | null): string => {
  if (qs === null) return 'var(--ink-mute)'
  if (qs >= 8) return 'var(--ok)'
  if (qs >= 5) return 'var(--warn)'
  return 'var(--crit)'
}

export const KeywordsTable = (scope: PanelProps) => {
  const navigate = useNavigate()
  const basePath = getDashboardBasePath()
  const drillQuery = buildDrillQuery(scope)
  const [rows, setRows] = useState<KeywordRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [search, setSearch] = useState('')

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getKeywords(buildOptions(scope))
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Keywords load failed', err)
          setError('Could not load keywords')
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
    scope.adGroupId,
    scope.days,
    scope.startDate,
    scope.endDate,
    scope.refreshNonce,
  ])

  const filtered = useMemo(
    () =>
      search
        ? rows.filter(r => r.keyword_text.toLowerCase().includes(search.toLowerCase()))
        : rows,
    [rows, search],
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
          placeholder="Search keywords…"
          value={search}
          onChange={e => setSearch(e.target.value)}
          className="gads-date-input"
          style={{ width: 280 }}
        />
        <span className="gads-table-row-secondary" style={{ marginLeft: 'auto' }}>
          {filtered.length} keywords
        </span>
        <button
          className="gads-btn gads-btn-ghost"
          type="button"
          onClick={() => googleAdsDashboardApi.exportKeywordsToCSV(filtered)}
        >
          <Download size={14} />
          Export
        </button>
      </div>
      {loading && (
        <div style={{ padding: 22 }}>
          <PanelLoading height={32} rows={8} />
        </div>
      )}
      {error && <PanelError message={error} />}
      {!loading && !error && filtered.length === 0 && <PanelEmpty />}
      {!loading && !error && filtered.length > 0 && (
        <div style={{ overflowX: 'auto' }}>
          <table className="gads-table">
            <thead>
              <tr>
                <th>Keyword</th>
                <th>Match</th>
                <th>Ad group</th>
                <th className="r">QS</th>
                <th className="r">Spend</th>
                <th className="r">Impr.</th>
                <th className="r">Clicks</th>
                <th className="r">CTR</th>
                <th className="r">CPC</th>
                <th className="r">Conv.</th>
                <th className="r">CPA</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((r, i) => (
                <tr
                  key={`${r.keyword_text}-${i}`}
                  className="gads-clickable"
                  onClick={() => {
                    const p = new URLSearchParams(drillQuery)
                    p.set('text', r.keyword_text)
                    if (r.match_type) p.set('match_type', r.match_type)
                    navigate(`${basePath}/keyword?${p.toString()}`)
                  }}
                >
                  <td className="gads-table-row-primary">{r.keyword_text}</td>
                  <td>
                    <span className="gads-pill gads-pill-mute">{r.match_type ?? '—'}</span>
                  </td>
                  <td>
                    <span className="gads-table-row-secondary">{r.ad_group_name ?? '—'}</span>
                  </td>
                  <td
                    className="r gads-mono"
                    style={{ color: qsColor(r.quality_score), fontWeight: 600 }}
                  >
                    {r.quality_score ?? '—'}
                  </td>
                  <td className="r gads-mono">{fmtCurrency(r.cost)}</td>
                  <td className="r gads-mono">{fmtCompact(r.impressions)}</td>
                  <td className="r gads-mono">{fmtCompact(r.clicks)}</td>
                  <td className="r gads-mono">{fmtPct(r.ctr)}</td>
                  <td className="r gads-mono">
                    {r.cpc === 0 ? '—' : `$${r.cpc.toFixed(2)}`}
                  </td>
                  <td className="r gads-mono">{fmtCompact(r.conversions)}</td>
                  <td className="r gads-mono">
                    {r.cost_per_conversion === 0 ? '—' : fmtCurrency(r.cost_per_conversion)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
