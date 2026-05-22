import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { MarketingLayout } from '../../layouts/MarketingLayout'
import { AnalystSection } from '../../components/marketing/AnalystSection'
import { ClosingCall } from '../../components/marketing/ClosingCall'
import { useReveal } from '../../components/marketing/useReveal'
import { useDemoLogin } from '../../hooks/useDemoLogin'
import { LoginSplash } from '../../components/auth/LoginSplash'

/* ============================================================
 * /product/analyst — AI Analyst deep dive.
 * ------------------------------------------------------------
 * Composition:
 *   01  PageHero            kicker + headline + lede
 *   02  AnalystSection      lifted from the landing — chat mock + bullets
 *   03  HowItThinks         tool-use, grounding, inverted-pyramid output
 *   04  WhereItPullsFrom    real data sources (lifted from analyst_tools.py)
 *   05  WhyDifferent        what Clarion's Analyst is NOT
 *   06  ClosingCall         demo CTA
 *
 * All hard claims map to real product behaviour:
 *   - Tool-use list comes from app/llm/analyst_tools.py
 *   - "Inverted-pyramid" + "cited sources" lifted from
 *     app/routes/analyst_api.py system-prompt assembly
 *   - "Streamed responses" reflects the SSE streaming endpoint
 * ============================================================ */
export const ProductAnalyst = () => {
  return (
    <MarketingLayout>
      <PageHero />
      <AnalystSection />
      <HowItThinks />
      <WhereItPullsFrom />
      <WhyDifferent />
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
      <div className="clarion-aurora" aria-hidden style={{ opacity: 0.65 }} />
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
            AI Analyst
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
            A senior analyst{' '}
            <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
              who reads your account every day.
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
            Ask in plain English. Clarion decides which sources to pull, runs the
            queries, cites the rows it used, and answers takeaway-first. No
            dashboards to learn, no SQL to write, no benchmark hallucination —
            every number traces back to a cell in your account.
          </p>
        </div>
      </div>
    </section>
  )
}

/* ─────────────── 03 · How it thinks ─────────────── */
const THINKING_STEPS = [
  {
    num: '01',
    title: 'Reads your question',
    body: 'Claude classifies intent — single-platform, cross-platform, call-notes, anomaly follow-up. No fixed-template routing; the model picks the path.',
  },
  {
    num: '02',
    title: 'Picks the tools',
    body: 'Eight tools are available: Google Ads, Meta Ads, GA4, Call notes (RAG), Salesforce, Dialer analytics, ad-account discovery, and a structured-takeaway emitter. The model picks the subset it needs.',
  },
  {
    num: '03',
    title: 'Runs the queries',
    body: 'Tools execute against your live data — RLS-scoped to your organization, never cross-tenant. Results stream back into the conversation, summarised and structured.',
  },
  {
    num: '04',
    title: 'Answers takeaway-first',
    body: 'Inverted-pyramid output: the headline number first, then the evidence, then the recommended action. Every claim is paired with the source cell it came from.',
  },
]

function HowItThinks() {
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
            03 /<br />Method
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
              How it actually answers.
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
              No fixed playbook. Claude reads the question, picks the right tools,
              runs the queries against your data, and answers takeaway-first.
            </p>
          </div>
        </div>

        <ol
          style={{
            listStyle: 'none',
            margin: 0,
            padding: 0,
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
            gap: 'clamp(20px, 2vw, 32px)',
          }}
        >
          {THINKING_STEPS.map((s) => (
            <ThinkingCard key={s.num} step={s} />
          ))}
        </ol>
      </div>
    </section>
  )
}

function ThinkingCard({ step }: { step: (typeof THINKING_STEPS)[number] }) {
  const { COLOR } = useAuthPalette()
  const [ref, revealed] = useReveal<HTMLLIElement>()
  return (
    <li
      ref={ref}
      className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        background: COLOR.surface,
        border: `1px solid ${COLOR.hairline}`,
        borderRadius: 14,
        padding: 'clamp(20px, 2vw, 28px)',
        display: 'flex',
        flexDirection: 'column',
        gap: 12,
      }}
    >
      <span
        style={{
          fontFamily: FONT.mono,
          fontSize: 10.5,
          fontWeight: 700,
          letterSpacing: '0.24em',
          color: 'var(--accent)',
        }}
      >
        {step.num}
      </span>
      <div
        style={{
          fontFamily: FONT.sans,
          fontSize: 17,
          fontWeight: 600,
          color: COLOR.ink,
          letterSpacing: '-0.01em',
        }}
      >
        {step.title}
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
        {step.body}
      </p>
    </li>
  )
}

/* ─────────────── 04 · Data sources ─────────────── */
const SOURCES = [
  {
    label: 'Google Ads',
    body: 'Campaign, ad-group, ad, keyword, search-term, and conversion-action rows. Pulled live; no nightly export wait.',
    icon: '/brand/google-ads.svg',
  },
  {
    label: 'Meta Ads',
    body: 'Facebook + Instagram. Campaign, ad-set, ad, and creative-level insights. Same surface, same query depth.',
    icon: '/brand/meta.svg',
  },
  {
    label: 'GA4',
    body: 'Sessions, landing pages, attribution, conversion paths. The "what happened on the site" half of the loop.',
    icon: '/brand/ga4.svg',
  },
  {
    label: 'Call notes',
    body: 'RAG over your CTM transcripts. Ask "why are admissions dropping in Q3?" and Clarion will read the calls.',
    icon: '/brand/ctm.svg',
  },
  {
    label: 'Salesforce',
    body: 'Leads, opportunities, conversion stages. The bottom of the funnel — admits, denials, reasons.',
    icon: '/brand/salesforce.svg',
  },
  {
    label: 'Dialer analytics',
    body: 'Outbound activity, talk time, contact rate, voicemail outcomes. Where the calls actually go.',
    icon: '/brand/phone.svg',
  },
]

function WhereItPullsFrom() {
  const { COLOR } = useAuthPalette()
  const [headRef, headRevealed] = useReveal<HTMLDivElement>()
  return (
    <section
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(96px, 12vw, 180px) clamp(20px, 4vw, 56px)',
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
            04 /<br />Sources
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
              Where the answers come from.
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
              Six live data sources, queried directly. Every citation in an
              Analyst answer points back to one of these.
            </p>
          </div>
        </div>

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))',
            gap: 'clamp(20px, 2vw, 32px)',
          }}
        >
          {SOURCES.map((s) => (
            <SourceCard key={s.label} source={s} />
          ))}
        </div>
      </div>
    </section>
  )
}

function SourceCard({ source }: { source: (typeof SOURCES)[number] }) {
  const { COLOR } = useAuthPalette()
  const [ref, revealed] = useReveal<HTMLDivElement>()
  return (
    <div
      ref={ref}
      className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        background: COLOR.surface,
        border: `1px solid ${COLOR.hairline}`,
        borderRadius: 14,
        padding: 'clamp(20px, 2vw, 28px)',
        display: 'flex',
        flexDirection: 'column',
        gap: 14,
      }}
    >
      <div
        style={{
          width: 36,
          height: 36,
          borderRadius: 10,
          background: COLOR.surface2,
          border: `1px solid ${COLOR.hairline}`,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
        }}
      >
        <img
          src={source.icon}
          alt=""
          width={20}
          height={20}
          style={{ display: 'block' }}
          onError={(e) => {
            // Fall back gracefully if the brand asset is missing.
            ;(e.currentTarget as HTMLImageElement).style.display = 'none'
          }}
        />
      </div>
      <div
        style={{
          fontFamily: FONT.sans,
          fontSize: 17,
          fontWeight: 600,
          color: COLOR.ink,
          letterSpacing: '-0.01em',
        }}
      >
        {source.label}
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
        {source.body}
      </p>
    </div>
  )
}

/* ─────────────── 05 · Why different ─────────────── */
const CONTRAST = [
  {
    not: 'Not a chatbot wrapped around a dashboard.',
    is: 'Tool-using agent that runs queries against your live data and cites the rows it used.',
  },
  {
    not: 'Not trained on industry benchmarks.',
    is: 'Grounded only in your account. No "industry-average" hallucinations — every claim is from your data.',
  },
  {
    not: 'Not generic — it knows treatment-center marketing.',
    is: 'Understands VOB stages, call-as-conversion, the 14-day decision window, admissions funnels.',
  },
]

function WhyDifferent() {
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
            05 /<br />Contrast
          </div>
          <h2
            style={{
              margin: 0,
              fontFamily: FONT.display,
              fontSize: 'clamp(32px, 4.6vw, 64px)',
              fontWeight: 700,
              letterSpacing: '-0.03em',
              lineHeight: 1.05,
              color: COLOR.ink,
              maxWidth: 900,
            }}
          >
            What it is not.
          </h2>
        </div>

        <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 20 }}>
          {CONTRAST.map((c, i) => (
            <ContrastRow key={i} row={c} />
          ))}
        </ul>
      </div>
    </section>
  )
}

function ContrastRow({ row }: { row: (typeof CONTRAST)[number] }) {
  const { COLOR } = useAuthPalette()
  const [ref, revealed] = useReveal<HTMLLIElement>()
  return (
    <li
      ref={ref}
      className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        display: 'grid',
        gridTemplateColumns: '1fr 1fr',
        gap: 'clamp(20px, 3vw, 48px)',
        padding: '20px 0',
        borderTop: `1px solid ${COLOR.hairline}`,
        alignItems: 'baseline',
      }}
    >
      <div
        style={{
          fontFamily: FONT.body,
          fontSize: 'clamp(15px, 1.3vw, 18px)',
          color: COLOR.inkMute,
          textDecoration: 'line-through',
          textDecorationColor: 'color-mix(in oklab, var(--ink) 24%, transparent)',
          lineHeight: 1.45,
        }}
      >
        {row.not}
      </div>
      <div
        style={{
          fontFamily: FONT.body,
          fontSize: 'clamp(15px, 1.3vw, 18px)',
          color: COLOR.ink,
          fontWeight: 500,
          lineHeight: 1.45,
        }}
      >
        {row.is}
      </div>
    </li>
  )
}

/* ─────────────── 06 · Closing CTA ─────────────── */
/* MarketingLayout already owns the header/footer demo wiring; for the
 * page-body closing CTA we bind a second useDemoLogin instance and
 * render its own LoginSplash so the click here surfaces a splash too.
 * Two useDemoLogin instances can coexist safely — each owns its own
 * local state and the actual session writes are idempotent. */
function DeepClosing() {
  const { handleDemoClick, isDemoLoading, showSplash } = useDemoLogin()
  return (
    <>
      <ClosingCall onDemoClick={handleDemoClick} isDemoLoading={isDemoLoading} />
      {showSplash && <LoginSplash />}
    </>
  )
}

export default ProductAnalyst
