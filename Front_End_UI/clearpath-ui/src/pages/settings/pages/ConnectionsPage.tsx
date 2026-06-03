import { useEffect, useMemo, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { PageBar } from '../SettingsShell'
import { SetupIntro } from '../SetupIntro'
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
 *
 * Logos here intentionally match the connection cards in `SaaSConnections`
 * (the same brand SVGs + stroke glyphs) so the upper hero strip and the
 * lower per-account cards read as one surface, not two parallel systems.
 * Backgrounds use the same soft accent tokens as the bottom cards so the
 * tiles share visual texture rather than parallel solid-color silhouettes.
 * ──────────────────────────────────────────────────────────────────── */
interface ServiceMeta {
  key: 'salesforce' | 'google_ads' | 'meta_ads' | 'ga4' | 'ctm'
  label: string
  /** Background tint token (matches bottom card `bgColor`). */
  tileBg: string
  /** Glyph color token (only used when the logo is a stroke SVG). */
  tileFg: string
  /** Logo node — brand SVGs render full-color over the tint, stroke glyphs use currentColor. */
  logo: React.ReactNode
  tagline: string
}

const SERVICE_META: ServiceMeta[] = [
  {
    key: 'google_ads',
    label: 'Google Ads',
    tileBg: 'var(--accent-soft)',
    tileFg: 'var(--accent)',
    logo: <img src="/brand/google-ads.svg" alt="" width={26} height={26} />,
    tagline: 'Campaign spend, click data, and conversion attribution. Drives the cost side of every ROAS calculation.',
  },
  {
    key: 'meta_ads',
    label: 'Meta Ads',
    tileBg: 'var(--accent-2-soft)',
    tileFg: 'var(--accent-2)',
    logo: <img src="/brand/meta.svg" alt="" width={26} height={26} />,
    tagline: 'Facebook + Instagram ads — campaigns, creative, audiences. Powers the Meta dashboard and creative refresh recs.',
  },
  {
    key: 'ga4',
    label: 'Google Analytics 4',
    tileBg: 'var(--warn-soft)',
    tileFg: 'var(--warn)',
    logo: (
      <svg width="26" height="26" viewBox="0 0 24 24" fill="none"
        stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <rect x="14" y="3" width="6" height="18" rx="2" />
        <rect x="9" y="10" width="6" height="11" rx="2" />
        <rect x="4" y="15" width="6" height="6" rx="2" />
      </svg>
    ),
    tagline: 'Web sessions, events, and on-site conversion paths. Complements ad-platform data for end-to-end attribution.',
  },
  {
    key: 'ctm',
    label: 'CallTrackingMetrics',
    tileBg: 'var(--ok-soft)',
    tileFg: 'var(--ok)',
    logo: (
      <svg width="26" height="26" viewBox="0 0 24 24" fill="none"
        stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <path d="M5 4h4l2 5-3 2a11 11 0 0 0 5 5l2-3 5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2z" />
      </svg>
    ),
    tagline: 'Inbound call routing, tracking numbers, and recordings. Feeds the Activity dashboard and call-quality analytics.',
  },
]

/**
 * Salesforce hero uses the same stroke-glyph cloud the SF connection card uses,
 * rendered on the same tinted-soft tile shape as the other heroes.
 */
const SF_HERO_TILE_BG = 'var(--accent-soft)'
const SF_HERO_TILE_FG = 'var(--accent)'
const SfHeroLogo = () => (
  <svg width="26" height="26" viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <path d="M5 14a4 4 0 0 1 4-4 5 5 0 0 1 9 0 4 4 0 1 1 .5 8H6a3 3 0 0 1-1-5.8" />
  </svg>
)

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

  // Build the supporting meta line below the tagline (connected_at + last data sync).
  // Prefer `last_data_sync_at` (real "when did data last arrive") over
  // `last_refresh` (OAuth token rotation — meaningless to end users).
  const refreshLine = (() => {
    if (loading || !isConnected) return null
    const lastSync = conn?.last_data_sync_at
    const connected = conn?.connected_at
    return (
      <div className="conn-hero-meta">
        {connected && (
          <span>
            <span className="conn-hero-meta-eye">Connected</span>
            {formatRelative(connected)}
          </span>
        )}
        {lastSync ? (
          <span>
            <span className="conn-hero-meta-eye">Last sync</span>
            {formatRelative(lastSync)}
          </span>
        ) : (
          <span>
            <span className="conn-hero-meta-eye">Last sync</span>
            <span className="conn-hero-meta-pending">Awaiting first sync</span>
          </span>
        )}
      </div>
    )
  })()

  return (
    <div className="conn-hero-card">
      <div
        className="conn-hero-logo"
        style={{ background: meta.tileBg, color: meta.tileFg }}
      >
        {meta.logo}
      </div>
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
        eyebrow="Data Setup · Connections"
        title="Connections"
        tag="The data sources flowing into Clarion. Everything else in Data Setup builds on what you connect here."
      />

      <SetupIntro
        area="connections"
        title="What are Connections?"
        what={
          <>
            This is where you link the tools your marketing already runs on — Google Ads, Meta,
            Google Analytics, your call tracking, and Salesforce — so Clarion can pull your spend,
            leads, and results into one place automatically.
          </>
        }
        why="Nothing in Clarion works until data is flowing. Your dashboards, reports, and the AI Analyst all read from these connections."
        ifSkipped="Dashboards and reports stay empty, and the other Data Setup areas have nothing to work with."
        whoNeeds="Everyone. Connect at least the platforms you advertise on."
      />

      {err && (
        <div className="msg error" role="alert">
          <Icon name="alert" size={14} /> {err}
        </div>
      )}

      {/* Salesforce hero — anchored at the top because it powers the most reports */}
      <div className="sf-hero-card">
        <div
          className="sf-hero-logo"
          style={{ background: SF_HERO_TILE_BG, color: SF_HERO_TILE_FG }}
        >
          <SfHeroLogo />
        </div>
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
