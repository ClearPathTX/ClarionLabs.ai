import { useNavigate } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'
import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { MarketingLayout } from '../../layouts/MarketingLayout'
import { ClosingCall } from '../../components/marketing/ClosingCall'
import { useReveal } from '../../components/marketing/useReveal'
import { useDemoLogin } from '../../hooks/useDemoLogin'
import { LoginSplash } from '../../components/auth/LoginSplash'

/* ============================================================
 * /product — index of the four product deep pages.
 * ------------------------------------------------------------
 * Lands the visitor on a hub instead of dropping them straight
 * into /product/analyst. Each card is a short pitch + link to
 * the deep page for that surface.
 * ============================================================ */

interface ProductCard {
  num: string
  name: string
  tagline: string
  body: string
  to: string
}

const PRODUCTS: ProductCard[] = [
  {
    num: '01',
    name: 'AI Analyst',
    tagline: 'Ask the data anything. Get a cited answer.',
    body:
      'A tool-using agent that reads your account, picks the right sources, runs the queries, and answers takeaway-first. Six live data sources. No benchmark hallucination.',
    to: '/product/analyst',
  },
  {
    num: '02',
    name: 'Pulse',
    tagline: 'The standup, written overnight.',
    body:
      'Insights paired with recommended actions. What changed in the last 24 hours, why it matters, and what to do — in two minutes of reading.',
    to: '/product/pulse',
  },
  {
    num: '03',
    name: 'SynthReport',
    tagline: 'The board deck, written for you.',
    body:
      'Monthly performance across every channel and funnel stage. Spend, leads, admits, cost per admit, and the transitions between them — captioned, cited, PDF-ready.',
    to: '/product/synth-report',
  },
  {
    num: '04',
    name: 'Connected Systems',
    tagline: 'Six platforms. One source of truth.',
    body:
      'Google Ads, Meta, GA4, CTM, Salesforce — connected once, reconciled into a single lead-level view. Connect in minutes, not weeks.',
    to: '/product/connected-systems',
  },
]

export const ProductIndex = () => {
  return (
    <MarketingLayout>
      <PageHero />
      <ProductGrid />
      <DeepClosing />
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
            Four surfaces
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
            What's inside{' '}
            <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
              Clarion.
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
            Four product surfaces share one stitched dataset. Each one has a
            specific job — answering questions, reading overnight, reporting
            to the board, or keeping the integrations honest. Tap into any.
          </p>
        </div>
      </div>
    </section>
  )
}

/* ─────────────── Grid ─────────────── */
function ProductGrid() {
  const { COLOR } = useAuthPalette()
  return (
    <section
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(64px, 8vw, 128px) clamp(20px, 4vw, 56px) clamp(96px, 12vw, 180px)',
        background: COLOR.surface2,
        borderTop: `1px solid ${COLOR.hairline}`,
        borderBottom: `1px solid ${COLOR.hairline}`,
      }}
    >
      <div
        style={{
          maxWidth: 1280,
          margin: '0 auto',
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))',
          gap: 'clamp(20px, 2.4vw, 40px)',
        }}
      >
        {PRODUCTS.map((p) => (
          <ProductCardView key={p.num} product={p} />
        ))}
      </div>
    </section>
  )
}

function ProductCardView({ product }: { product: ProductCard }) {
  const { COLOR } = useAuthPalette()
  const navigate = useNavigate()
  const [ref, revealed] = useReveal<HTMLDivElement>()
  return (
    <div
      ref={ref}
      className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        background: COLOR.surface,
        border: `1px solid ${COLOR.hairline}`,
        borderRadius: 18,
        padding: 'clamp(28px, 3vw, 44px)',
        display: 'flex',
        flexDirection: 'column',
        gap: 18,
        cursor: 'pointer',
        transition: 'border-color 200ms ease, transform 200ms ease',
      }}
      onClick={() => navigate(product.to)}
      onMouseEnter={(e) => {
        ;(e.currentTarget as HTMLDivElement).style.borderColor = 'var(--accent)'
      }}
      onMouseLeave={(e) => {
        ;(e.currentTarget as HTMLDivElement).style.borderColor = COLOR.hairline
      }}
      role="link"
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          navigate(product.to)
        }
      }}
    >
      <span
        style={{
          fontFamily: FONT.mono,
          fontSize: 11,
          fontWeight: 700,
          letterSpacing: '0.24em',
          color: 'var(--accent)',
        }}
      >
        {product.num}
      </span>
      <h2
        style={{
          margin: 0,
          fontFamily: FONT.display,
          fontSize: 'clamp(24px, 2.4vw, 32px)',
          fontWeight: 600,
          letterSpacing: '-0.02em',
          color: COLOR.ink,
        }}
      >
        {product.name}
      </h2>
      <p
        style={{
          margin: 0,
          fontFamily: FONT.body,
          fontStyle: 'italic',
          fontSize: 'clamp(16px, 1.3vw, 18px)',
          lineHeight: 1.45,
          color: 'var(--accent)',
          fontWeight: 500,
        }}
      >
        {product.tagline}
      </p>
      <p
        style={{
          margin: 0,
          fontFamily: FONT.body,
          fontSize: 14.5,
          lineHeight: 1.6,
          color: COLOR.inkSoft,
        }}
      >
        {product.body}
      </p>
      <span
        style={{
          marginTop: 'auto',
          paddingTop: 12,
          display: 'inline-flex',
          alignItems: 'center',
          gap: 8,
          fontFamily: FONT.sans,
          fontSize: 14,
          fontWeight: 600,
          color: 'var(--accent)',
          letterSpacing: '-0.005em',
        }}
      >
        See the deep dive <ArrowRight size={14} />
      </span>
    </div>
  )
}

/* ─────────────── Closing ─────────────── */
function DeepClosing() {
  const { handleDemoClick, isDemoLoading, showSplash } = useDemoLogin()
  return (
    <>
      <ClosingCall onDemoClick={handleDemoClick} isDemoLoading={isDemoLoading} />
      {showSplash && <LoginSplash />}
    </>
  )
}

export default ProductIndex
