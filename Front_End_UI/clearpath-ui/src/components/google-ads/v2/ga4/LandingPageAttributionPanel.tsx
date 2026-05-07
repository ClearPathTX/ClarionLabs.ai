import { useEffect, useState } from 'react'
import { Users, UserCheck, BadgeCheck } from 'lucide-react'
import {
  googleAdsDashboardApi,
  type LandingPageAttributionData,
} from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import { GA4ConnectPrompt } from '../shared/GA4ConnectPrompt'
import { useGA4Status } from '../shared/useGA4Status'
import { buildOptions, type PanelProps } from '../shared/panelOptions'
import { fmtCompact } from '../shared/format'

interface Props extends PanelProps {
  landingPage: string
}

export const LandingPageAttributionPanel = ({ landingPage, ...scope }: Props) => {
  const ga4 = useGA4Status()
  const [data, setData] = useState<LandingPageAttributionData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!landingPage || !ga4.connected || ga4.loading) {
      setLoading(false)
      return
    }
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getLandingPageAttribution(buildOptions(scope), landingPage)
      .then(r => {
        if (!cancelled) setData(r.data)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Landing-page attribution load failed', err)
          setError('Could not load attribution')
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
    landingPage,
    scope.customerId,
    scope.days,
    scope.startDate,
    scope.endDate,
    scope.refreshNonce,
    ga4.connected,
    ga4.loading,
  ])

  if (!ga4.connected && !ga4.loading) {
    return (
      <GA4ConnectPrompt
        compact
        title="Attribution needs GA4"
        description="Connect a GA4 property to see how this landing page's sessions translate into leads, VOB, and admits."
      />
    )
  }

  return (
    <div className="gads-panel">
      <div className="gads-panel-head">
        <div>
          <h3>Funnel: sessions → leads → admits</h3>
          <p>GA4 sessions joined to CRM via GCLID</p>
        </div>
      </div>
      {loading && <PanelLoading height={140} />}
      {error && <PanelError message={error} />}
      {!loading && !error && (!data || data.sessions === 0) && (
        <PanelEmpty
          message="No attributed leads for this landing page in this window."
          hint="Either no sessions reached this URL, or the GCLID handoff to CRM isn't firing."
        />
      )}
      {!loading && !error && data && data.sessions > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 14 }}>
            <FunnelTile
              icon={<Users size={16} />}
              label="Sessions"
              value={fmtCompact(data.sessions)}
              accent="var(--accent)"
            />
            <FunnelTile
              icon={<UserCheck size={16} />}
              label="Leads"
              value={fmtCompact(data.total_leads)}
              accent="var(--accent-2)"
              sub={`${data.session_to_lead_rate.toFixed(2)}% session→lead`}
            />
            <FunnelTile
              icon={<BadgeCheck size={16} />}
              label="VOB verified"
              value={fmtCompact(data.vob_leads)}
              accent="var(--warn)"
            />
            <FunnelTile
              icon={<BadgeCheck size={16} />}
              label="Admits"
              value={fmtCompact(data.admits)}
              accent="var(--ok)"
              sub={`${data.lead_to_admit_rate.toFixed(1)}% lead→admit`}
            />
          </div>
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(3, 1fr)',
              gap: 14,
              fontSize: 12,
              color: 'var(--ink-soft)',
            }}
          >
            <Stat label="Bounce rate" value={`${data.avg_bounce_rate.toFixed(1)}%`} />
            <Stat label="Engagement rate" value={`${data.avg_engagement_rate.toFixed(1)}%`} />
            <Stat
              label="Avg session"
              value={`${data.avg_session_duration.toFixed(0)}s`}
            />
          </div>
        </div>
      )}
    </div>
  )
}

const FunnelTile = ({
  icon,
  label,
  value,
  sub,
  accent,
}: {
  icon: React.ReactNode
  label: string
  value: string
  sub?: string
  accent: string
}) => (
  <div
    style={{
      padding: 14,
      borderRadius: 14,
      background: 'var(--surface-2)',
      border: '1px solid var(--hairline)',
    }}
  >
    <div
      style={{
        display: 'flex',
        gap: 8,
        alignItems: 'center',
        color: accent,
        marginBottom: 8,
      }}
    >
      {icon}
      <span
        style={{
          fontSize: 10.5,
          letterSpacing: '0.14em',
          textTransform: 'uppercase',
          fontWeight: 600,
        }}
      >
        {label}
      </span>
    </div>
    <div className="gads-mono" style={{ fontSize: 22, fontWeight: 600, color: 'var(--ink)' }}>
      {value}
    </div>
    {sub && <div style={{ fontSize: 11, color: 'var(--ink-mute)', marginTop: 4 }}>{sub}</div>}
  </div>
)

const Stat = ({ label, value }: { label: string; value: string }) => (
  <div>
    <div
      style={{
        fontSize: 10.5,
        color: 'var(--ink-mute)',
        letterSpacing: '0.1em',
        textTransform: 'uppercase',
        marginBottom: 2,
      }}
    >
      {label}
    </div>
    <div className="gads-mono" style={{ fontSize: 14, color: 'var(--ink)' }}>
      {value}
    </div>
  </div>
)
