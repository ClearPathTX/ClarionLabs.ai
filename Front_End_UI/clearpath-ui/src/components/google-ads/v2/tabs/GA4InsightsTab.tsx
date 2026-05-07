import type { PanelProps } from '../shared/panelOptions'
import { useGA4Status } from '../shared/useGA4Status'
import { GA4ConnectPrompt } from '../shared/GA4ConnectPrompt'
import { LandingPagesPanel } from '../ga4/LandingPagesPanel'
import { GeoSessionsPanel } from '../ga4/GeoSessionsPanel'
import { ScrollDepthPanel } from '../ga4/ScrollDepthPanel'
import { HourlyTrafficPanel } from '../ga4/HourlyTrafficPanel'
import { SiteSearchPanel } from '../ga4/SiteSearchPanel'

export const GA4InsightsTab = (props: PanelProps) => {
  const ga4 = useGA4Status()

  if (ga4.loading) {
    return (
      <div className="gads-empty">
        <div>Checking GA4 status…</div>
      </div>
    )
  }

  if (!ga4.connected) {
    return <GA4ConnectPrompt />
  }

  return (
    <>
      <div className="gads-sec-head">
        <h2>Behaviour &amp; engagement</h2>
        <div className="gads-sec-rule" />
        <p>GA4-enriched insights</p>
      </div>
      <LandingPagesPanel {...props} />

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '1fr 1fr',
          gap: 20,
          margin: '28px 0',
        }}
      >
        <GeoSessionsPanel {...props} />
        <ScrollDepthPanel {...props} />
      </div>

      <div className="gads-sec-head">
        <h2>Traffic patterns</h2>
        <div className="gads-sec-rule" />
      </div>
      <HourlyTrafficPanel {...props} />

      <div className="gads-sec-head" style={{ marginTop: 28 }}>
        <h2>Site search</h2>
        <div className="gads-sec-rule" />
      </div>
      <SiteSearchPanel {...props} />
    </>
  )
}
