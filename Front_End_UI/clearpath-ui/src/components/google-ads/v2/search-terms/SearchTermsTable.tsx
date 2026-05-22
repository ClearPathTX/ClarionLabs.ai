import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { AlertTriangle, ArrowDown, ArrowUp, Download } from 'lucide-react'
import {
  googleAdsDashboardApi,
  type SearchTermRow,
} from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import {
  buildOptions,
  buildDrillQuery,
  getDashboardBasePath,
  type PanelProps,
} from '../shared/panelOptions'
import { fmtCurrency, fmtCompact, fmtPct } from '../shared/format'
import type { RecsByTermMap } from './RecsHeroBand'

/** Which slice of search terms is being shown. The first three drive the
 *  network fetch; the fourth is a client-side filter on top of `all`. */
export type SearchTermsLens = 'all' | 'converting' | 'wasted' | 'recs'

interface Props extends PanelProps {
  network?: 'SEARCH' | 'SEARCH_PARTNERS' | 'YOUTUBE' | 'ALL'
  /** New unified prop — see SearchTermsLens. Defaults to 'all'. */
  lens?: SearchTermsLens
  /** Deprecated: kept for GoogleAdsCampaignDetail. If true, equivalent to lens='converting'. */
  convertingOnly?: boolean
  /** Optional map from search_term (lowercased) → 'opportunity' | 'negative'.
   *  When provided, rows that are also recs get a chip in a new Clarion column. */
  recsByTerm?: RecsByTermMap
}

export const SearchTermsTable = ({
  network = 'SEARCH',
  lens: lensProp,
  convertingOnly,
  recsByTerm,
  ...scope
}: Props) => {
  // Reconcile legacy `convertingOnly` into the new lens prop without breaking
  // GoogleAdsCampaignDetail, which still passes it. The new tab uses `lens`.
  const lens: SearchTermsLens = lensProp ?? (convertingOnly ? 'converting' : 'all')
  const navigate = useNavigate()
  const basePath = getDashboardBasePath()
  const drillQuery = buildDrillQuery(scope)
  const [rows, setRows] = useState<SearchTermRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [showWastedOnly, setShowWastedOnly] = useState(false)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    // 'converting' uses the dedicated endpoint; everything else fetches the
    // full list and applies a client-side slice (so the lens chips switch
    // instantly within the 'all' dataset).
    const promise = lens === 'converting'
      ? googleAdsDashboardApi.getSearchTermsConverting(buildOptions(scope))
      : googleAdsDashboardApi.getSearchTerms(buildOptions(scope), network)
    promise
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Search terms load failed', err)
          setError('Could not load search terms')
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
    network,
    lens,
  ])

  const filtered = useMemo(() => {
    let f = rows
    if (search) f = f.filter(r => r.search_term.toLowerCase().includes(search.toLowerCase()))
    if (showWastedOnly || lens === 'wasted') f = f.filter(r => r.is_wasted)
    if (lens === 'recs' && recsByTerm) {
      f = f.filter(r => recsByTerm.has(r.search_term.toLowerCase()))
    }
    return f
  }, [rows, search, showWastedOnly, lens, recsByTerm])

  const wastedCount = rows.filter(r => r.is_wasted).length

  return (
    <div className="gads-panel" style={{ padding: 0, overflow: 'hidden' }}>
      <div
        style={{
          padding: '14px 18px',
          borderBottom: '1px solid var(--hairline)',
          display: 'flex',
          gap: 10,
          alignItems: 'center',
          flexWrap: 'wrap',
        }}
      >
        <input
          type="text"
          placeholder="Search terms…"
          value={search}
          onChange={e => setSearch(e.target.value)}
          className="gads-date-input"
          style={{ width: 240 }}
        />
        {/* Inline "wasted" toggle is only useful when the parent doesn't already
         *  drive the lens. With the new lens prop in play, the parent's chip-row
         *  owns this toggle and we'd just be duplicating it. */}
        {lensProp === undefined && !convertingOnly && wastedCount > 0 && (
          <button
            className={`gads-btn ${showWastedOnly ? 'gads-btn-primary' : 'gads-btn-ghost'}`}
            type="button"
            onClick={() => setShowWastedOnly(v => !v)}
          >
            <AlertTriangle size={14} />
            {wastedCount} wasted
          </button>
        )}
        <span className="gads-table-row-secondary" style={{ marginLeft: 'auto' }}>
          {filtered.length} terms
        </span>
        <button
          className="gads-btn gads-btn-ghost"
          type="button"
          onClick={() => googleAdsDashboardApi.exportSearchTermsToCSV(filtered)}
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
                <th>Search term</th>
                <th>Matched keyword</th>
                <th>Network</th>
                <th className="r">Impr.</th>
                <th className="r">Clicks</th>
                <th className="r">CTR</th>
                <th className="r">Cost</th>
                <th className="r">Conv.</th>
                <th className="r">CPA</th>
                {recsByTerm && <th className="r">Clarion</th>}
              </tr>
            </thead>
            <tbody>
              {filtered.map((r, i) => {
                const rec = recsByTerm?.get(r.search_term.toLowerCase()) ?? null
                return (
                  <tr
                    key={`${r.search_term}-${i}`}
                    className="gads-clickable"
                    style={r.is_wasted ? { background: 'var(--crit-soft)' } : undefined}
                    onClick={() => {
                      const p = new URLSearchParams(drillQuery)
                      p.set('term', r.search_term)
                      navigate(`${basePath}/search-term?${p.toString()}`)
                    }}
                  >
                    <td className="gads-table-row-primary">
                      {r.is_wasted && (
                        <AlertTriangle
                          size={12}
                          style={{ color: 'var(--crit)', marginRight: 6, verticalAlign: 'middle' }}
                        />
                      )}
                      {r.search_term}
                    </td>
                    <td>
                      <span className="gads-table-row-secondary">{r.matched_keyword ?? '—'}</span>
                    </td>
                    <td>
                      <span className="gads-pill gads-pill-mute">
                        {r.ad_network_type === 'SEARCH_PARTNERS' ? 'Partners' : 'Search'}
                      </span>
                    </td>
                    <td className="r gads-mono">{fmtCompact(r.impressions)}</td>
                    <td className="r gads-mono">{fmtCompact(r.clicks)}</td>
                    <td className="r gads-mono">{fmtPct(r.ctr)}</td>
                    <td className="r gads-mono">{fmtCurrency(r.cost)}</td>
                    <td className="r gads-mono">{fmtCompact(r.conversions)}</td>
                    <td className="r gads-mono">
                      {r.cost_per_conversion === 0 ? '—' : fmtCurrency(r.cost_per_conversion)}
                    </td>
                    {recsByTerm && (
                      <td className="r">
                        {rec === 'opportunity' ? (
                          <span
                            className="gads-pill gads-pill-ok"
                            style={{ display: 'inline-flex', alignItems: 'center', gap: 3 }}
                          >
                            <ArrowUp size={10} /> ADD
                          </span>
                        ) : rec === 'negative' ? (
                          <span
                            className="gads-pill gads-pill-warn"
                            style={{ display: 'inline-flex', alignItems: 'center', gap: 3 }}
                          >
                            <ArrowDown size={10} /> BLOCK
                          </span>
                        ) : null}
                      </td>
                    )}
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
