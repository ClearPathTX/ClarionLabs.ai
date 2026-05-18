import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { MarketingLayout } from '../../layouts/MarketingLayout'
import { ConnectedSystems } from '../../components/marketing/ConnectedSystems'
import { ClosingCall } from '../../components/marketing/ClosingCall'
import { useReveal } from '../../components/marketing/useReveal'
import { useDemoLogin } from '../../hooks/useDemoLogin'
import { LoginSplash } from '../../components/auth/LoginSplash'

/* ============================================================
 * /product/connected-systems — integrations deep dive.
 * ------------------------------------------------------------
 * Per-integration breakdown lifted verbatim from
 * Front_End_UI/clearpath-ui/src/pages/saas/SaaSConnections.tsx.
 * These are the live integrations — not aspirational ones.
 * ============================================================ */
export const ProductConnectedSystems = () => {
  return (
    <MarketingLayout>
      <PageHero />
      <ConnectedSystems />
      <IntegrationGrid />
      <DeepClosing />
    </MarketingLayout>
  )
}

/* ─────────────── 01 · Page hero ─────────────── */
function PageHero() {
  const { COLOR } = useAuthPalette()
  return (
    <section
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(120px, 14vw, 200px) clamp(20px, 4vw, 56px) clamp(48px, 6vw, 88px)',
        overflow: 'hidden',
      }}
    >
      <div className="clarion-aurora" aria-hidden style={{ opacity: 0.55 }} />
      <div
        style={{
          position: 'relative',
          zIndex: 1,
          maxWidth: 1280,
          margin: '0 auto',
          display: 'grid',
          gridTemplateColumns: 'minmax(80px, 120px) 1fr',
          gap: 'clamp(20px, 4vw, 56px)',
          alignItems: 'baseline',
        }}
      >
        <div
          style={{
            fontFamily: FONT.mono,
            fontSize: 11,
            fontWeight: 700,
            letterSpacing: '0.26em',
            textTransform: 'uppercase',
            color: COLOR.inkMute,
            lineHeight: 1.4,
          }}
        >
          01 /<br />Product
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 24, maxWidth: 900 }}>
          <span
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 10,
              fontFamily: FONT.mono,
              fontSize: 11,
              fontWeight: 700,
              letterSpacing: '0.26em',
              textTransform: 'uppercase',
              color: 'var(--accent)',
            }}
          >
            <span
              style={{
                width: 7,
                height: 7,
                borderRadius: '50%',
                background: 'var(--accent)',
                boxShadow: '0 0 10px var(--accent)',
              }}
            />
            Connected Systems
          </span>
          <h1
            style={{
              margin: 0,
              fontFamily: FONT.display,
              fontSize: 'clamp(44px, 6.2vw, 92px)',
              fontWeight: 700,
              letterSpacing: '-0.035em',
              lineHeight: 1.02,
              color: COLOR.ink,
            }}
          >
            Six platforms.{' '}
            <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
              One source of truth.
            </em>
          </h1>
          <p
            style={{
              margin: 0,
              fontFamily: FONT.body,
              fontSize: 'clamp(17px, 1.5vw, 21px)',
              fontWeight: 400,
              lineHeight: 1.5,
              color: COLOR.inkSoft,
              maxWidth: '60ch',
              letterSpacing: '-0.005em',
            }}
          >
            Connect once, in minutes. Clarion reconciles ad spend, web behaviour,
            call activity, and CRM outcomes into a single lead-level view — so
            every metric in the product traces back to the same source rows.
          </p>
        </div>
      </div>
    </section>
  )
}

/* ─────────────── 03 · Per-integration detail ─────────────── */
const INTEGRATIONS = [
  {
    group: 'Ad Platforms',
    name: 'Google Ads',
    sub: 'OAuth · MCC + individual accounts',
    icon: '/brand/google-ads.svg',
    pulls: 'Campaigns, ad groups, ads, keywords, search terms, conversion actions, daily spend & performance.',
    cadence: 'Live read on demand; nightly snapshot for trend math.',
  },
  {
    group: 'Ad Platforms',
    name: 'Meta Ads',
    sub: 'OAuth · Facebook & Instagram',
    icon: '/brand/meta.svg',
    pulls: 'Campaigns, ad sets, ads, creatives, daily insights, audience targeting metadata.',
    cadence: 'Live read on demand; nightly snapshot.',
  },
  {
    group: 'Web Analytics',
    name: 'Google Analytics 4',
    sub: 'OAuth · Properties & web data',
    icon: '/brand/ga4.svg',
    pulls: 'Sessions, landing-page performance, attribution paths, conversion events, traffic source mix.',
    cadence: 'Daily property-by-property refresh.',
  },
  {
    group: 'Call Tracking',
    name: 'CallTrackingMetrics · Analytics Sync',
    sub: 'API key · Historical call data',
    icon: '/brand/ctm.svg',
    pulls: 'Historical call activity, source attribution, duration, outcome tagging — for the call-as-conversion math.',
    cadence: 'Nightly backfill plus on-demand fetch.',
  },
  {
    group: 'Call Tracking',
    name: 'CTM → CRM Lead Capture',
    sub: 'Custom · Real-time inbound',
    icon: '/brand/ctm.svg',
    pulls: 'Calls and form submissions land directly in the CRM as leads with full attribution.',
    cadence: 'Real-time webhook.',
  },
  {
    group: 'CRM & Attribution',
    name: 'Salesforce',
    sub: 'OAuth · Leads & opportunities',
    icon: '/brand/salesforce.svg',
    pulls: 'Leads, opportunities, stage transitions, close reasons — the bottom of the funnel.',
    cadence: 'Bi-directional sync; live reads for the Analyst.',
  },
]

function IntegrationGrid() {
  const { COLOR } = useAuthPalette()
  const [headRef, headRevealed] = useReveal<HTMLDivElement>()
  return (
    <section
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(96px, 12vw, 180px) clamp(20px, 4vw, 56px)',
        background: COLOR.surface2,
        borderTop: `1px solid ${COLOR.hairline}`,
        borderBottom: `1px solid ${COLOR.hairline}`,
      }}
    >
      <div
        style={{
          maxWidth: 1280,
          margin: '0 auto',
          display: 'flex',
          flexDirection: 'column',
          gap: 'clamp(48px, 6vw, 88px)',
        }}
      >
        <div
          ref={headRef}
          className={`clarion-reveal${headRevealed ? ' is-revealed' : ''}`}
          style={{
            display: 'grid',
            gridTemplateColumns: 'minmax(80px, 120px) 1fr',
            gap: 'clamp(20px, 4vw, 56px)',
            alignItems: 'baseline',
          }}
        >
          <div
            style={{
              fontFamily: FONT.mono,
              fontSize: 11,
              fontWeight: 700,
              letterSpacing: '0.26em',
              textTransform: 'uppercase',
              color: COLOR.inkMute,
              lineHeight: 1.4,
            }}
          >
            03 /<br />Integrations
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16, maxWidth: 900 }}>
            <h2
              style={{
                margin: 0,
                fontFamily: FONT.display,
                fontSize: 'clamp(32px, 4.6vw, 64px)',
                fontWeight: 700,
                letterSpacing: '-0.03em',
                lineHeight: 1.05,
                color: COLOR.ink,
              }}
            >
              What we connect to, in detail.
            </h2>
            <p
              style={{
                margin: 0,
                fontFamily: FONT.body,
                fontSize: 'clamp(16px, 1.3vw, 19px)',
                lineHeight: 1.55,
                color: COLOR.inkSoft,
                maxWidth: '64ch',
              }}
            >
              Six live integrations. What we read, how often we read it, and
              what it does for you once it's connected.
            </p>
          </div>
        </div>

        <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 0 }}>
          {INTEGRATIONS.map((it) => (
            <IntegrationRow key={it.name} it={it} />
          ))}
        </ul>
      </div>
    </section>
  )
}

function IntegrationRow({ it }: { it: (typeof INTEGRATIONS)[number] }) {
  const { COLOR } = useAuthPalette()
  const [ref, revealed] = useReveal<HTMLLIElement>()
  return (
    <li
      ref={ref}
      className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        display: 'grid',
        gridTemplateColumns: 'minmax(56px, 72px) minmax(180px, 1.4fr) minmax(220px, 2fr) minmax(160px, 1fr)',
        gap: 'clamp(16px, 2vw, 32px)',
        padding: 'clamp(20px, 2vw, 32px) 0',
        borderTop: `1px solid ${COLOR.hairline}`,
        alignItems: 'center',
      }}
    >
      <div
        style={{
          width: 56,
          height: 56,
          borderRadius: 12,
          background: COLOR.surface,
          border: `1px solid ${COLOR.hairline}`,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
        }}
      >
        <img
          src={it.icon}
          alt=""
          width={28}
          height={28}
          style={{ display: 'block' }}
          onError={(e) => {
            ;(e.currentTarget as HTMLImageElement).style.display = 'none'
          }}
        />
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
        <span
          style={{
            fontFamily: FONT.mono,
            fontSize: 10,
            fontWeight: 700,
            letterSpacing: '0.22em',
            textTransform: 'uppercase',
            color: 'var(--accent)',
          }}
        >
          {it.group}
        </span>
        <span
          style={{
            fontFamily: FONT.sans,
            fontSize: 17,
            fontWeight: 600,
            color: COLOR.ink,
            letterSpacing: '-0.01em',
          }}
        >
          {it.name}
        </span>
        <span
          style={{
            fontFamily: FONT.mono,
            fontSize: 11,
            fontWeight: 600,
            letterSpacing: '0.16em',
            color: COLOR.inkMute,
          }}
        >
          {it.sub}
        </span>
      </div>
      <p
        style={{
          margin: 0,
          fontFamily: FONT.body,
          fontSize: 14,
          lineHeight: 1.55,
          color: COLOR.inkSoft,
        }}
      >
        {it.pulls}
      </p>
      <span
        style={{
          fontFamily: FONT.mono,
          fontSize: 11,
          fontWeight: 600,
          letterSpacing: '0.18em',
          textTransform: 'uppercase',
          color: COLOR.ink,
        }}
      >
        {it.cadence}
      </span>
    </li>
  )
}

/* ─────────────── 04 · Closing ─────────────── */
function DeepClosing() {
  const { handleDemoClick, isDemoLoading, showSplash } = useDemoLogin()
  return (
    <>
      <ClosingCall onDemoClick={handleDemoClick} isDemoLoading={isDemoLoading} />
      {showSplash && <LoginSplash />}
    </>
  )
}

export default ProductConnectedSystems
