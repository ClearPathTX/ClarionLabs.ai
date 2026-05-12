import { useEffect, useMemo, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { PageBar } from '../SettingsShell'
import { Icon } from '../Icon'
import { Tooltip } from '../sf/Tooltip'
import { ConnectionsPanel } from '../../saas/SaaSConnections'
import {
  saasApi,
  type ConnectionStatus,
  type ServiceConnection,
  type SalesforceMappingStatusResponse,
} from '../../../services/saasApi'

interface Props {
  /**
   * Optional override — if a parent already has the % handy from
   * `useSalesforceMappingData`, pass it through. Otherwise the page
   * fetches its own status to avoid loading the full mapping data layer
   * just to render one number.
   */
  salesforceMappingPct?: number
  onGoToMapping: () => void
}

/**
 * Derive a single "Mapping x%" rollup from the SF status response.
 *
 * The status endpoint reports multiple sub-completion ratios (fields,
 * lead-stage values, opp-stage values, lead-source values). We weight
 * each section equally so the % matches what a user would expect from
 * the section-status strip on the Salesforce Mapping page. Sections
 * that aren't applicable (no Opportunity object, or no lead-source
 * picklist) are excluded so a user with a Lead-only org doesn't see
 * an artificially-low score.
 */
function computeMappingPct(status: SalesforceMappingStatusResponse | null): number {
  if (!status) return 0
  const parts: number[] = []
  parts.push(status.field_mapping_complete ? 1 : 0)
  if (status.total_picklist_values > 0) {
    parts.push(status.mapped_picklist_values / status.total_picklist_values)
  }
  if (status.has_opportunity_object && status.opp_total_picklist_values > 0) {
    parts.push(status.opp_mapped_picklist_values / status.opp_total_picklist_values)
  }
  if (status.lead_source_total_values > 0) {
    parts.push(status.lead_source_mapped_values / status.lead_source_total_values)
  }
  if (parts.length === 0) return 0
  const avg = parts.reduce((a, b) => a + b, 0) / parts.length
  return Math.round(avg * 100)
}

/* ──────────────────────────────────────────────────────────────────────
 * Service metadata — drives the rendering of each hero card. Keeps the
 * descriptive copy + brand color out of the render path.
 * ──────────────────────────────────────────────────────────────────── */
interface ServiceMeta {
  key: 'salesforce' | 'google_ads' | 'meta_ads' | 'ga4' | 'ctm'
  label: string
  abbrev: string  // logo letters
  logoColor: string
  tagline: string
}

const SERVICE_META: ServiceMeta[] = [
  {
    key: 'google_ads',
    label: 'Google Ads',
    abbrev: 'GA',
    logoColor: '#4285F4',
    tagline: 'Campaign spend, click data, and conversion attribution. Drives the cost side of every ROAS calculation.',
  },
  {
    key: 'meta_ads',
    label: 'Meta Ads',
    abbrev: 'M',
    logoColor: '#1877F2',
    tagline: 'Facebook + Instagram ads — campaigns, creative, audiences. Powers the Meta dashboard and creative refresh recs.',
  },
  {
    key: 'ga4',
    label: 'Google Analytics 4',
    abbrev: 'G4',
    logoColor: '#F9AB00',
    tagline: 'Web sessions, events, and on-site conversion paths. Complements ad-platform data for end-to-end attribution.',
  },
  {
    key: 'ctm',
    label: 'CallTrackingMetrics',
    abbrev: 'CT',
    logoColor: '#FF6B35',
    tagline: 'Inbound call routing, tracking numbers, and recordings. Feeds the Activity dashboard and call-quality analytics.',
  },
]

function formatRelative(iso?: string): string {
  if (!iso) return '—'
  const t = new Date(iso).getTime()
  if (!t) return '—'
  const diff = Math.max(0, Date.now() - t)
  const s = Math.floor(diff / 1000)
  if (s < 60) return `${s}s ago`
  const m = Math.floor(s / 60)
  if (m < 60) return `${m} min ago`
  const h = Math.floor(m / 60)
  if (h < 24) return `${h} hr ago`
  const d = Math.floor(h / 24)
  return `${d}d ago`
}

/* ──────────────────────────────────────────────────────────────────────
 * Hero card for non-Salesforce services.
 * ──────────────────────────────────────────────────────────────────── */
function ServiceHero({ meta, conn, loading }: {
  meta: ServiceMeta
  conn: ServiceConnection | null
  loading: boolean
}) {
  const isConnected = !!conn?.connected
  const isHealthy = isConnected && conn?.healthy !== false

  const stateBadge = (() => {
    if (loading) return <span className="badge badge-mute"><Loader2 size={10} className="animate-spin" /> Checking…</span>
    if (!isConnected) return <span className="badge badge-mute"><span className="dot" /> Not connected</span>
    if (!isHealthy) {
      return (
        <Tooltip
          content={conn?.error_message || 'Last refresh failed. Reconnect from the panel below.'}
          side="bottom"
        >
          <span className="badge badge-warn"><Icon name="alert" size={10} /> Needs attention</span>
        </Tooltip>
      )
    }
    return <span className="badge badge-ok"><span className="dot" /> Active</span>
  })()

  // Build the supporting meta line below the tagline (connected_at + last_refresh).
  const refreshLine = (() => {
    if (loading || !isConnected) return null
    const refresh = conn?.last_refresh
    const connected = conn?.connected_at
    return (
      <div className="conn-hero-meta">
        {connected && (
          <span>
            <span className="conn-hero-meta-eye">Connected</span>
            {formatRelative(connected)}
          </span>
        )}
        {refresh && (
          <span>
            <span className="conn-hero-meta-eye">Last refresh</span>
            {formatRelative(refresh)}
          </span>
        )}
      </div>
    )
  })()

  return (
    <div className="conn-hero-card">
      <div className="conn-hero-logo" style={{ background: meta.logoColor }}>{meta.abbrev}</div>
      <div className="conn-hero-body">
        <div className="conn-hero-name">
          {meta.label}
          {stateBadge}
        </div>
        <div className="conn-hero-sub">{meta.tagline}</div>
        {refreshLine}
      </div>
    </div>
  )
}

export function ConnectionsPage({ salesforceMappingPct, onGoToMapping }: Props) {
  const [allConn, setAllConn] = useState<ConnectionStatus | null>(null)
  const [sfStatus, setSfStatus] = useState<SalesforceMappingStatusResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setErr(null)
    Promise.all([
      saasApi.getConnectionStatus().catch(() => null),
      saasApi.getSalesforceMappingStatus().catch(() => null),
    ])
      .then(([conn, status]) => {
        if (cancelled) return
        setAllConn(conn)
        setSfStatus(status)
      })
      .catch((e) => {
        if (cancelled) return
        setErr(e instanceof Error ? e.message : 'Failed to load connection status')
      })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [])

  const sfConn = allConn?.salesforce || null
  const isConnected = !!sfConn?.connected
  const isHealthy = isConnected && sfConn?.healthy !== false
  const pct = useMemo(() => {
    if (typeof salesforceMappingPct === 'number') {
      return Math.max(0, Math.min(100, Math.round(salesforceMappingPct)))
    }
    return computeMappingPct(sfStatus)
  }, [salesforceMappingPct, sfStatus])

  const mappingBadge = (() => {
    if (!isConnected) return null
    if (pct >= 100) return <span className="badge badge-ok"><Icon name="check" size={10} /> Mapping complete</span>
    return <span className="badge badge-warn"><Icon name="alert" size={10} /> Mapping {pct}%</span>
  })()

  const stateBadge = (() => {
    if (!isConnected) {
      return <span className="badge badge-mute"><span className="dot" /> Not connected</span>
    }
    if (!isHealthy) {
      return (
        <Tooltip
          content={sfConn?.error_message || 'Salesforce reports an error on the last refresh. Reconnect from the panel below.'}
          side="bottom"
        >
          <span className="badge badge-warn"><Icon name="alert" size={10} /> Needs attention</span>
        </Tooltip>
      )
    }
    return <span className="badge badge-ok"><span className="dot" /> Active</span>
  })()

  const ctaLabel = !isConnected
    ? 'Connect Salesforce →'
    : pct < 100
      ? 'Configure mapping →'
      : 'Review mapping →'

  return (
    <>
      <PageBar
        eyebrow="02 · Integrations"
        title="Connections"
        tag="The data sources flowing into Clarion. Salesforce is the most critical — configure mapping under the dedicated tab."
      />

      {err && (
        <div className="msg error" role="alert">
          <Icon name="alert" size={14} /> {err}
        </div>
      )}

      {/* Salesforce hero — anchored at the top because it powers the most reports */}
      <div className="sf-hero-card">
        <div className="sf-hero-logo">SF</div>
        <div style={{ minWidth: 0 }}>
          <div className="sf-hero-name">
            Salesforce
            {loading ? (
              <span className="badge badge-mute"><Loader2 size={10} className="animate-spin" /> Checking…</span>
            ) : (
              <>
                {stateBadge}
                {mappingBadge}
              </>
            )}
          </div>
          <div className="sf-hero-sub">
            Lead, Opportunity, Campaign objects · the most critical connection in Clarion. Configure mapping to power attribution, funnel reporting, and channel ROAS.
          </div>
        </div>
        <div className="sf-hero-progress">
          <div className="sf-hero-progress-eye">MAPPING</div>
          <div className="sf-hero-progress-val">
            {pct}
            <span>%</span>
          </div>
          <div className="sf-hero-bar">
            <div style={{ width: pct + '%' }} />
          </div>
        </div>
        <Tooltip
          content={
            !isConnected
              ? 'Establish the OAuth connection in the panel below first, then come back to map fields.'
              : pct < 100
                ? `Open Salesforce Mapping to finish the remaining ${100 - pct}% of setup.`
                : 'All sections mapped. You can still review and adjust assignments at any time.'
          }
          side="bottom"
          align="end"
        >
          <button
            className="btn btn-primary"
            onClick={onGoToMapping}
            disabled={!isConnected}
          >
            {ctaLabel}
          </button>
        </Tooltip>
      </div>

      {/* Ad platforms + tracking — same hero shape, slimmer (no mapping ring) */}
      <div className="conn-section-eyebrow">Ad platforms &amp; tracking</div>
      <div className="conn-hero-grid">
        {SERVICE_META.map((m) => (
          <ServiceHero
            key={m.key}
            meta={m}
            conn={allConn?.[m.key] || null}
            loading={loading}
          />
        ))}
      </div>

      {/* Embedded ConnectionsPanel — keeps OAuth flows, modals, discovery wiring intact */}
      <div className="settings-connections-classic">
        <ConnectionsPanel />
      </div>
    </>
  )
}
