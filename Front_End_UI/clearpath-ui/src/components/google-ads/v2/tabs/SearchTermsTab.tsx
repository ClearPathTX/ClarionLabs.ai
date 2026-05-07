import { useState } from 'react'
import type { PanelProps } from '../shared/panelOptions'
import { SearchTermsTable } from '../search-terms/SearchTermsTable'
import { KeywordRecommendationsPanel } from '../search-terms/KeywordRecommendationsPanel'

type Network = 'SEARCH' | 'SEARCH_PARTNERS' | 'ALL'

export const SearchTermsTab = (props: PanelProps) => {
  const [network, setNetwork] = useState<Network>('SEARCH')

  return (
    <>
      <div className="gads-sec-head">
        <h2>Recommendations</h2>
        <div className="gads-sec-rule" />
        <p>Auto-detected opportunities &amp; risks</p>
      </div>
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '1fr 1fr',
          gap: 20,
          marginBottom: 28,
        }}
      >
        <KeywordRecommendationsPanel variant="positive" {...props} />
        <KeywordRecommendationsPanel variant="negative" {...props} />
      </div>

      <div className="gads-sec-head">
        <h2>Top converting terms</h2>
        <div className="gads-sec-rule" />
        <p>What user queries actually converted</p>
      </div>
      <SearchTermsTable {...props} convertingOnly />

      <div className="gads-sec-head" style={{ marginTop: 32 }}>
        <h2>All search terms</h2>
        <div className="gads-sec-rule" />
        <div style={{ display: 'flex', gap: 8 }}>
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
      </div>
      <SearchTermsTable {...props} network={network} />
    </>
  )
}
