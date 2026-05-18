import { useNavigate } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'
import { FONT, useAuthPalette } from '../lib/clarion-tokens'
import { MarketingLayout } from '../layouts/MarketingLayout'
import { Btn } from '../components/auth/AuthPrimitives'

/* ============================================================
 * /customers — honest empty-state.
 * ------------------------------------------------------------
 * Clarion is in early access. There are no named customers or
 * approved testimonials in the repo; this page tells the truth
 * about that and routes interested buyers to /company/contact.
 *
 * In a future phase, when named customer stories exist, this
 * page will become a real case-study grid. For now it's a single
 * deliberate screen.
 * ============================================================ */
export const Customers = () => {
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
        <div className="clarion-aurora" aria-hidden style={{ opacity: 0.55 }} />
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
            01 /<br />Customers
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 32, maxWidth: 760 }}>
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
              Early Access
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
              No fake logos.{' '}
              <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
                Yet.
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
              Clarion is in early access with a small group of partner
              facilities. We're not publishing case studies until they're real,
              signed, and the numbers have settled. If you want to be one of
              the named customers on this page later, the conversation starts
              now.
            </p>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 14, alignItems: 'center', paddingTop: 8 }}>
              <Btn kind="primary" iconRight="arrow-right" onClick={() => navigate('/company/contact')}>
                Talk to the team
              </Btn>
              <button
                type="button"
                onClick={() => navigate('/product/analyst')}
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
                See the product instead <ArrowRight size={14} />
              </button>
            </div>
            <p
              style={{
                margin: 0,
                marginTop: 24,
                fontFamily: FONT.mono,
                fontSize: 11,
                fontWeight: 600,
                letterSpacing: '0.22em',
                textTransform: 'uppercase',
                color: COLOR.inkMute,
                paddingTop: 24,
                borderTop: `1px solid ${COLOR.hairline}`,
              }}
            >
              No anonymized "240-bed network" testimonials. No SOC 2 logo before the audit.
            </p>
          </div>
        </div>
      </section>
    </MarketingLayout>
  )
}

export default Customers
