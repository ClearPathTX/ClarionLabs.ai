import { useNavigate } from 'react-router-dom'
import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { MarketingLayout } from '../../layouts/MarketingLayout'
import { Btn } from '../../components/auth/AuthPrimitives'

/* ============================================================
 * ResourcesPlaceholder — shared empty-state for /resources/blog
 * and /resources/docs.
 * ------------------------------------------------------------
 * Reserves the URL with a styled placeholder so the navigation
 * works today and we have a real page to publish into when the
 * content exists.
 * ============================================================ */

export interface ResourcesPlaceholderProps {
  num: string
  kicker: string
  headline: string
  headlineEm: string
  lede: string
  /** Optional secondary CTA. The primary always points at contact. */
  ctaLabel?: string
}

export function ResourcesPlaceholder({ num, kicker, headline, headlineEm, lede, ctaLabel }: ResourcesPlaceholderProps) {
  const { COLOR } = useAuthPalette()
  const navigate = useNavigate()
  return (
    <MarketingLayout>
      <section
        style={{
          position: 'relative',
          width: '100%',
          minHeight: 'calc(100vh - 80px)',
          padding: 'clamp(140px, 16vw, 220px) clamp(20px, 4vw, 56px) clamp(96px, 12vw, 180px)',
          display: 'flex',
          alignItems: 'center',
          overflow: 'hidden',
        }}
      >
        <div className="clarion-aurora" aria-hidden style={{ opacity: 0.5 }} />
        <div
          style={{
            position: 'relative',
            zIndex: 1,
            maxWidth: 1280,
            width: '100%',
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
            {num} /<br />Resources
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 28, maxWidth: 760 }}>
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
              {kicker}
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
              {headline}{' '}
              <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
                {headlineEm}
              </em>
            </h1>
            <p
              style={{
                margin: 0,
                fontFamily: FONT.body,
                fontSize: 'clamp(17px, 1.6vw, 22px)',
                fontWeight: 400,
                lineHeight: 1.5,
                color: COLOR.inkSoft,
                letterSpacing: '-0.005em',
              }}
            >
              {lede}
            </p>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 14, alignItems: 'center', paddingTop: 8 }}>
              <Btn kind="primary" iconRight="arrow-right" onClick={() => navigate('/company/contact')}>
                {ctaLabel || 'Talk to the team'}
              </Btn>
              <button
                type="button"
                onClick={() => navigate('/resources/changelog')}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 8,
                  background: 'transparent',
                  border: 'none',
                  padding: '12px 4px',
                  fontFamily: FONT.sans,
                  fontSize: 14,
                  fontWeight: 600,
                  color: COLOR.ink,
                  cursor: 'pointer',
                  letterSpacing: '-0.005em',
                }}
              >
                See what we've shipped →
              </button>
            </div>
          </div>
        </div>
      </section>
    </MarketingLayout>
  )
}

export default ResourcesPlaceholder
