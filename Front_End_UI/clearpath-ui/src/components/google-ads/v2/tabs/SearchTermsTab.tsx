import { useState } from 'react'
import type { PanelProps } from '../shared/panelOptions'
import {
  SearchTermsTable,
  type SearchTermsLens,
} from '../search-terms/SearchTermsTable'
import {
  RecsHeroBand,
  type RecsByTermMap,
} from '../search-terms/RecsHeroBand'

type Network = 'SEARCH' | 'SEARCH_PARTNERS' | 'ALL'

/**
 * Search Terms tab — recs-first hero + unified explorer.
 *
 * Replaces the previous 3-section layout (recommendations + top-converting
 * + all-terms) which read as three lists of the same shape. The new shape:
 *
 *   1. RecsHeroBand: KPI summary + collapsible action cards. Answers
 *      "what should I do this week" without forcing the user into a table.
 *      Reuses KeywordRecommendationsPanel inside the drill-open state, so
 *      dismiss/restore/copy/csv all keep working.
 *
 *   2. One SearchTermsTable, lens-driven via chip-row at the top
 *      (All / Converting / Wasted / Has rec). Rows that are also recs get
 *      a green ADD / orange BLOCK chip in a new Clarion column, so the
 *      explorer reveals Clarion's verdict inline instead of segregating it.
 */
export const SearchTermsTab = (props: PanelProps) => {
  const [network, setNetwork] = useState<Network>('SEARCH')
  const [lens, setLens] = useState<SearchTermsLens>('all')
  const [recsByTerm, setRecsByTerm] = useState<RecsByTermMap | null>(null)

  return (
    <>
      {/* Hero — disappears entirely when the account has zero recs (the
       *  RecsHeroBand component renders null in that case). */}
      <RecsHeroBand {...props} onRecsLoaded={setRecsByTerm} />

      {/* Unified explorer */}
      <div className="gads-sec-head">
        <h2>Search terms</h2>
        <div className="gads-sec-rule" />
        <p>Every query that triggered an ad</p>
      </div>

      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 6,
          marginBottom: 12,
          flexWrap: 'wrap',
        }}
      >
        {(
          [
            ['all', 'All'],
            ['converting', 'Converting'],
            ['wasted', 'Wasted'],
            ['recs', 'Has rec'],
          ] as Array<[SearchTermsLens, string]>
        ).map(([v, l]) => {
          const disabled = v === 'recs' && (!recsByTerm || recsByTerm.size === 0)
          return (
            <button
              key={v}
              type="button"
              className={`gads-btn ${lens === v ? 'gads-btn-primary' : 'gads-btn-ghost'}`}
              onClick={() => !disabled && setLens(v)}
              disabled={disabled}
              style={disabled ? { opacity: 0.45, cursor: 'not-allowed' } : undefined}
              title={disabled ? 'No recommendations on this account yet' : undefined}
            >
              {l}
              {v === 'recs' && recsByTerm && recsByTerm.size > 0 && (
                <span style={{ marginLeft: 4, opacity: 0.7 }}>· {recsByTerm.size}</span>
              )}
            </button>
          )
        })}
        <div style={{ flex: 1 }} />
        {/* Network selector — only meaningful for the 'all' lens since the
         *  converting endpoint already aggregates across networks. */}
        {lens === 'all' && (
          <div style={{ display: 'flex', gap: 6 }}>
            {(['SEARCH', 'SEARCH_PARTNERS', 'ALL'] as const).map(n => (
              <button
                key={n}
                type="button"
                className={`gads-btn ${network === n ? 'gads-btn-primary' : 'gads-btn-ghost'}`}
                onClick={() => setNetwork(n)}
              >
                {n === 'SEARCH'
                  ? 'Search'
                  : n === 'SEARCH_PARTNERS'
                    ? 'Partners'
                    : 'All networks'}
              </button>
            ))}
          </div>
        )}
      </div>

      <SearchTermsTable
        {...props}
        lens={lens}
        network={network}
        recsByTerm={recsByTerm ?? undefined}
      />
    </>
  )
}
