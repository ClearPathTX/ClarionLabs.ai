import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { MarketingLayout } from '../../layouts/MarketingLayout'
import { useReveal } from '../../components/marketing/useReveal'

/* ============================================================
 * /resources/changelog — recent shipping.
 * ------------------------------------------------------------
 * Hand-curated highlights from the engineering log. Each entry
 * tracks back to a real commit on the main branch, summarised
 * for a non-engineering audience. Updated alongside notable
 * releases; smaller fixes roll up into the nearest entry.
 * ============================================================ */

interface Entry {
  date: string
  kind: 'Product' | 'Reliability' | 'Security' | 'Site' | 'Integration'
  title: string
  body: string
}

const ENTRIES: Entry[] = [
  {
    date: '2026-05-18',
    kind: 'Site',
    title: 'Multi-page marketing surface',
    body:
      'Split the single landing page into a real site: deep pages for the AI Analyst, Pulse, SynthReport, and Connected Systems; persona pages for marketing and admissions teams; a dedicated security page; a public BAA viewer; honest customers and contact surfaces.',
  },
  {
    date: '2026-05-17',
    kind: 'Reliability',
    title: 'Meta Lead Access health probe',
    body:
      'When Meta downgrades a Page\'s Lead Access permissions, leads silently stop syncing. We now probe the access state continuously and surface a reassignment banner inside the app the moment the permission slips.',
  },
  {
    date: '2026-05-16',
    kind: 'Site',
    title: 'Internal users route to the new Google Ads dashboard',
    body:
      'Internal accounts now land on the v2 Google Ads dashboard alongside SaaS users; the legacy dashboard is fully retired.',
  },
  {
    date: '2026-05-14',
    kind: 'Integration',
    title: 'Salesforce transfer-only onboarding',
    body:
      'New facilities can onboard against an existing Salesforce instance without pre-mapping every field. Mapping bootstraps on first sync.',
  },
  {
    date: '2026-05-12',
    kind: 'Security',
    title: 'Click-through BAA + starter HIPAA template',
    body:
      'Organizations can sign the Business Associate Agreement directly in Settings. Acceptance is recorded with the exact template version and a SHA-256 fingerprint of the warranty text so disputes have a deterministic record.',
  },
  {
    date: '2026-05-10',
    kind: 'Reliability',
    title: 'Celery staleness alarms + insight digest counters',
    body:
      'Background workers now publish staleness metrics to CloudWatch and emit per-org digest counters, so we see lagging tenants before customers do.',
  },
  {
    date: '2026-05-08',
    kind: 'Product',
    title: 'ML predictions log — A/B testing unblocked',
    body:
      'Every model call is now persisted with its input and output. The registry hardens against empty-pkl-dir failures and falls back loudly instead of silently.',
  },
  {
    date: '2026-05-05',
    kind: 'Product',
    title: 'Tier catalog + Settings → Billing',
    body:
      'Pro, Business, Operator, Enterprise tiers are now defined in a single source-of-truth catalog, surfaced on the Pricing page and on a real in-product Billing screen with grandfather-flag support.',
  },
  {
    date: '2026-05-03',
    kind: 'Reliability',
    title: 'Pulse — guarded funnel writes, 7d default',
    body:
      'Pulse now defaults to a 7-day horizon with explicit count guards on funnel writes, so a single anomalous day can\'t corrupt the morning read.',
  },
  {
    date: '2026-05-01',
    kind: 'Product',
    title: 'VOB parser — 26 typed fields surfaced',
    body:
      'The VOB parser was dropping ~80% of the fields it extracted from policy PDFs. We promoted the remaining 26 fields to typed columns, auto-save parsed PDFs to S3, and surface every field in the lead detail drawer.',
  },
]

const KIND_COLOR: Record<Entry['kind'], string> = {
  Product: 'var(--accent)',
  Reliability: '#7ab2ff',
  Security: '#c4a8ff',
  Site: '#34d39a',
  Integration: '#f59e0b',
}

export const ResourcesChangelog = () => {
  return (
    <MarketingLayout>
      <PageHero />
      <Timeline />
    </MarketingLayout>
  )
}

/* ─────────────── Hero ─────────────── */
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
      <div className="clarion-aurora" aria-hidden style={{ opacity: 0.5 }} />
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
          01 /<br />Changelog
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
            Recent shipping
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
            What we{' '}
            <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
              actually shipped.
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
            A hand-curated record of what landed in the product. Bigger entries
            roll smaller fixes underneath them — every entry maps back to real
            commits on the main branch.
          </p>
        </div>
      </div>
    </section>
  )
}

/* ─────────────── Timeline ─────────────── */
function Timeline() {
  const { COLOR } = useAuthPalette()
  return (
    <section
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(48px, 6vw, 96px) clamp(20px, 4vw, 56px) clamp(96px, 12vw, 180px)',
      }}
    >
      <div style={{ maxWidth: 900, margin: '0 auto', display: 'flex', flexDirection: 'column', gap: 0 }}>
        {ENTRIES.map((e, i) => (
          <EntryRow key={e.date + i} entry={e} />
        ))}
        <div
          style={{
            paddingTop: 32,
            marginTop: 16,
            borderTop: `1px solid ${COLOR.hairline}`,
            fontFamily: FONT.mono,
            fontSize: 11,
            fontWeight: 600,
            letterSpacing: '0.18em',
            textTransform: 'uppercase',
            color: COLOR.inkMute,
          }}
        >
          Earlier entries · Available on request
        </div>
      </div>
    </section>
  )
}

function EntryRow({ entry }: { entry: Entry }) {
  const { COLOR } = useAuthPalette()
  const [ref, revealed] = useReveal<HTMLDivElement>()
  return (
    <article
      ref={ref}
      className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        padding: '28px 0',
        borderTop: `1px solid ${COLOR.hairline}`,
        display: 'grid',
        gridTemplateColumns: 'minmax(110px, 140px) 1fr',
        gap: 'clamp(16px, 2vw, 32px)',
        alignItems: 'baseline',
      }}
    >
      <div
        style={{
          fontFamily: FONT.mono,
          fontSize: 11,
          fontWeight: 700,
          letterSpacing: '0.18em',
          color: COLOR.inkMute,
          paddingTop: 4,
        }}
      >
        {entry.date}
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        <span
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 8,
            alignSelf: 'flex-start',
            padding: '4px 10px',
            borderRadius: 999,
            border: `1px solid ${KIND_COLOR[entry.kind]}55`,
            background: `color-mix(in oklab, ${KIND_COLOR[entry.kind]} 12%, transparent)`,
            fontFamily: FONT.mono,
            fontSize: 9.5,
            fontWeight: 700,
            letterSpacing: '0.18em',
            textTransform: 'uppercase',
            color: KIND_COLOR[entry.kind],
          }}
        >
          {entry.kind}
        </span>
        <h3
          style={{
            margin: 0,
            fontFamily: FONT.display,
            fontSize: 'clamp(20px, 2vw, 26px)',
            fontWeight: 600,
            letterSpacing: '-0.015em',
            color: COLOR.ink,
          }}
        >
          {entry.title}
        </h3>
        <p
          style={{
            margin: 0,
            fontFamily: FONT.body,
            fontSize: 15,
            lineHeight: 1.6,
            color: COLOR.inkSoft,
            maxWidth: '64ch',
          }}
        >
          {entry.body}
        </p>
      </div>
    </article>
  )
}

export default ResourcesChangelog
