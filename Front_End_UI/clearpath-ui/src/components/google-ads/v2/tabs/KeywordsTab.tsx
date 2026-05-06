import type { PanelProps } from '../shared/panelOptions'
import { KeywordsTable } from '../keywords/KeywordsTable'
import { QualityScoreDistribution } from '../keywords/QualityScoreDistribution'
import { QualityScoreTrend } from '../keywords/QualityScoreTrend'
import { MatchTypePerformance } from '../keywords/MatchTypePerformance'

export const KeywordsTab = (props: PanelProps) => {
  return (
    <>
      <div className="gads-sec-head">
        <h2>Quality score</h2>
        <div className="gads-sec-rule" />
        <p>Distribution today &amp; trend over time</p>
      </div>
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '1fr 1fr',
          gap: 20,
          marginBottom: 28,
        }}
      >
        <QualityScoreDistribution {...props} />
        <QualityScoreTrend {...props} />
      </div>

      <div className="gads-sec-head">
        <h2>Match-type performance</h2>
        <div className="gads-sec-rule" />
      </div>
      <div style={{ marginBottom: 28 }}>
        <MatchTypePerformance {...props} />
      </div>

      <div className="gads-sec-head">
        <h2>All keywords</h2>
        <div className="gads-sec-rule" />
        <p>Sortable, searchable, exportable</p>
      </div>
      <KeywordsTable {...props} />
    </>
  )
}
