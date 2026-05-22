import React from 'react'
import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { useReveal } from './useReveal'

/* ============================================================
 * ClarionLabs · Pulse Section
 * ------------------------------------------------------------
 * Editorial spread for the in-product Pulse surface. Right
 * column: copy + bullets. Left column: an in-product Pulse mock
 * that matches the latest reference — chrome with "Pulse ·
 * Overnight Read" + "7 Insights · 6 Actions" summary, four
 * source tabs with count chips, then a two-column Insights vs
 * Recommended Actions grid with two cards each.
 *
 * The mock pulls its surface/ink colors from the active theme so
 * it adapts to light or dark — a fixed dark canvas read as a
 * broken theme in light mode rather than as a screenshot.
 * ============================================================ */

interface Bullet {
  num: string
  title: string
  body: string
}

const BULLETS: Bullet[] = [
  {
    num: '01',
    title: 'Insights & recommended actions',
    body: 'Clarion reads your account overnight and surfaces what changed — paired with the next action and its expected impact.',
  },
  {
    num: '02',
    title: 'Sub-15-second read',
    body: 'Designed to replace the standup. Spend, voice, opportunity — one paragraph, every morning.',
  },
  {
    num: '03',
    title: 'One tap to ask why',
    body: 'Every card has an "Ask Clarion" handle. The model already has the context — you just confirm intent.',
  },
]

export function PulseSection() {
  const { COLOR } = useAuthPalette()
  const [headRef, headRevealed] = useReveal<HTMLDivElement>()
  const [cardRef, cardRevealed] = useReveal<HTMLDivElement>(0.12)

  return (
    <section
      id="pulse"
      aria-labelledby="pulse-headline"
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(96px, 12vw, 180px) clamp(20px, 4vw, 56px)',
        background: COLOR.surface2,
        borderTop: `1px solid ${COLOR.hairline}`,
        borderBottom: `1px solid ${COLOR.hairline}`,
      }}
    >
      <div style={{ maxWidth: 1280, margin: '0 auto', display: 'flex', flexDirection: 'column', gap: 'clamp(48px, 6vw, 96px)' }}>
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
            06 /<br />Pulse
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 20, maxWidth: 900 }}>
            <div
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
              The overnight read
            </div>
            <h2
              id="pulse-headline"
              style={{
                margin: 0,
                fontFamily: FONT.display,
                fontSize: 'clamp(36px, 5.6vw, 80px)',
                fontWeight: 700,
                letterSpacing: '-0.035em',
                lineHeight: 1.02,
                color: COLOR.ink,
              }}
            >
              The standup,{' '}
              <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
                replaced by a paragraph.
              </em>
            </h2>
          </div>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr', gap: 'clamp(48px, 6vw, 88px)', alignItems: 'center' }}>
          <style>{`
            @media (min-width: 900px) {
              .clarion-pulse-spread {
                grid-template-columns: 1.45fr 1fr !important;
              }
            }
          `}</style>
          <div className="clarion-pulse-spread" style={{ display: 'grid', gridTemplateColumns: '1fr', gap: 'clamp(48px, 6vw, 88px)', alignItems: 'center' }}>
            <PulseMock cardRef={cardRef} revealed={cardRevealed} />

            <div style={{ display: 'flex', flexDirection: 'column', gap: 28, maxWidth: 520 }}>
              <p
                style={{
                  margin: 0,
                  fontFamily: FONT.display,
                  fontStyle: 'italic',
                  fontSize: 'clamp(22px, 2.4vw, 28px)',
                  fontWeight: 500,
                  letterSpacing: '-0.01em',
                  lineHeight: 1.4,
                  color: COLOR.ink,
                  paddingLeft: 16,
                  borderLeft: `1px solid var(--accent)`,
                }}
              >
                Open Pulse. Read the line. Move.
              </p>
              <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'flex', flexDirection: 'column', gap: 14 }}>
                {BULLETS.map((b, i) => (
                  <Row key={b.num} bullet={b} delay={i * 60} />
                ))}
              </ul>
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}

function Row({ bullet, delay }: { bullet: Bullet; delay: number }) {
  const { COLOR } = useAuthPalette()
  const [ref, revealed] = useReveal<HTMLLIElement>()
  return (
    <li
      ref={ref}
      className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        display: 'grid',
        gridTemplateColumns: '36px 1fr',
        gap: 16,
        padding: '14px 0',
        borderBottom: `1px solid ${COLOR.hairline}`,
        transitionDelay: `${delay}ms`,
      }}
    >
      <span style={{ fontFamily: FONT.mono, fontSize: 11, fontWeight: 700, letterSpacing: '0.22em', color: COLOR.inkMute, paddingTop: 2 }}>
        {bullet.num}
      </span>
      <div>
        <div style={{ fontFamily: FONT.sans, fontSize: 15, fontWeight: 600, color: COLOR.ink, letterSpacing: '-0.01em', marginBottom: 4 }}>
          {bullet.title}
        </div>
        <div style={{ fontFamily: FONT.body, fontSize: 14, fontWeight: 400, color: COLOR.inkSoft, lineHeight: 1.5 }}>
          {bullet.body}
        </div>
      </div>
    </li>
  )
}

/* ============================================================
 * PulseMock — the in-product screenshot
 * ------------------------------------------------------------
 * Matches the latest Pulse reference shot:
 *   - chrome:  "Pulse · Overnight Read" + "7 Insights · 6 Actions"
 *   - tabs:    Google Ads (13, active), Meta Ads (13), Salesforce (8), Calls (5)
 *   - body:    Insights · 6 column (Critical + Trend cards)
 *              Recommended Actions · 6 column (P1 cards, This Week)
 *
 * Dark canvas, no grid background (cleaner than before).
 * ============================================================ */

const TABS = [
  { label: 'Google Ads',  count: 13, active: true  },
  { label: 'Meta Ads',    count: 13, active: false },
  { label: 'Salesforce',  count: 8,  active: false },
  { label: 'Calls',       count: 5,  active: false },
]

interface InsightCardData {
  tone: 'critical' | 'trend'
  source: string
  title: string
  body: string
}

const INSIGHTS: InsightCardData[] = [
  {
    tone: 'critical',
    source: 'GOOGLE',
    title: 'Spend collapsed 57% — one active campaign carrying all load',
    body: 'Total spend fell from $291K to $124K over 30 days. Any disruption leaves no pipeline coverage.',
  },
  {
    tone: 'trend',
    source: 'GOOGLE',
    title: 'QLR up 18% on branded retargeting',
    body: '',
  },
]

interface ActionCardData {
  priority: string
  when: string
  title: string
  impact?: string
}

const ACTIONS: ActionCardData[] = [
  {
    priority: 'P1',
    when: 'THIS WEEK',
    title: 'Build a reactivation plan for the paused 12-Step campaign',
    impact:
      'Restores redundancy and prevents pipeline collapse if the active campaign trips.',
  },
  {
    priority: 'P1',
    when: 'THIS WEEK',
    title: 'Audit active conversion actions — exclude micro-events',
    impact: '',
  },
]

function PulseMock({ cardRef, revealed }: { cardRef: React.RefObject<HTMLDivElement | null>; revealed: boolean }) {
  // Theme-aware in-product palette so the mock looks intentional
  // in both light and dark themes.
  const { COLOR } = useAuthPalette()
  const bg        = COLOR.canvas
  const panel     = COLOR.surface
  const hairline  = COLOR.hairline
  const hairline2 = COLOR.divider
  const ink       = COLOR.ink
  const inkSoft   = COLOR.inkSoft
  const inkMute   = COLOR.inkMute
  const teal      = 'var(--accent)'

  return (
    <div
      ref={cardRef}
      className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        position: 'relative',
        background: bg,
        border: `1px solid ${hairline2}`,
        borderRadius: 18,
        padding: 'clamp(20px, 2.4vw, 32px)',
        boxShadow: 'var(--shadow-lg)',
        display: 'flex',
        flexDirection: 'column',
        gap: 16,
        overflow: 'hidden',
        minHeight: 520,
      }}
    >
      {/* Chrome */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
          <div style={{ display: 'flex', gap: 6 }}>
            <span style={{ width: 10, height: 10, borderRadius: '50%', background: hairline2 }} />
            <span style={{ width: 10, height: 10, borderRadius: '50%', background: hairline2 }} />
            <span style={{ width: 10, height: 10, borderRadius: '50%', background: hairline2 }} />
          </div>
          <span
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 8,
              fontFamily: FONT.mono,
              fontSize: 10,
              fontWeight: 700,
              letterSpacing: '0.22em',
              textTransform: 'uppercase',
              color: teal,
            }}
          >
            <span
              style={{
                width: 6,
                height: 6,
                borderRadius: '50%',
                background: teal,
                boxShadow: `0 0 10px ${teal}`,
              }}
            />
            Pulse · Overnight Read
          </span>
        </div>
        <span
          style={{
            fontFamily: FONT.mono,
            fontSize: 10,
            fontWeight: 700,
            letterSpacing: '0.20em',
            textTransform: 'uppercase',
            color: inkMute,
            whiteSpace: 'nowrap',
          }}
        >
          7 Insights · 6 Actions
        </span>
      </div>

      {/* Main card */}
      <div
        style={{
          background: panel,
          border: `1px solid ${hairline}`,
          borderRadius: 14,
          padding: 'clamp(16px, 1.8vw, 22px)',
          display: 'flex',
          flexDirection: 'column',
          gap: 14,
          backdropFilter: 'blur(6px)',
          WebkitBackdropFilter: 'blur(6px)',
        }}
      >
        {/* Tabs */}
        <div style={{ display: 'flex', alignItems: 'baseline', gap: 18, borderBottom: `1px solid ${hairline}`, paddingBottom: 8, flexWrap: 'wrap' }}>
          {TABS.map((t) => (
            <div
              key={t.label}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 7,
                paddingBottom: 4,
                borderBottom: t.active ? `2px solid ${teal}` : '2px solid transparent',
              }}
            >
              <span
                style={{
                  fontFamily: FONT.sans,
                  fontSize: 13,
                  fontWeight: t.active ? 700 : 500,
                  color: t.active ? ink : inkSoft,
                  letterSpacing: '-0.005em',
                }}
              >
                {t.label}
              </span>
              <span
                style={{
                  fontFamily: FONT.mono,
                  fontSize: 9,
                  fontWeight: 700,
                  letterSpacing: '0.08em',
                  color: t.active ? teal : inkMute,
                  padding: '2px 7px',
                  background: t.active
                    ? 'color-mix(in oklab, var(--accent) 14%, transparent)'
                    : panel,
                  border: `1px solid ${
                    t.active
                      ? 'color-mix(in oklab, var(--accent) 36%, transparent)'
                      : hairline
                  }`,
                  borderRadius: 4,
                  lineHeight: 1.4,
                }}
              >
                {t.count}
              </span>
            </div>
          ))}
        </div>

        {/* Column headers */}
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 14 }}>
          <span
            style={{
              fontFamily: FONT.mono,
              fontSize: 9,
              fontWeight: 700,
              letterSpacing: '0.26em',
              textTransform: 'uppercase',
              color: inkMute,
            }}
          >
            Insights · 6
          </span>
          <span
            style={{
              fontFamily: FONT.mono,
              fontSize: 9,
              fontWeight: 700,
              letterSpacing: '0.26em',
              textTransform: 'uppercase',
              color: inkMute,
            }}
          >
            Recommended Actions · 6
          </span>
        </div>

        {/* Two-column body */}
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          {/* Insights column */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {INSIGHTS.map((insight, i) => (
              <InsightCard key={i} insight={insight} ink={ink} inkSoft={inkSoft} inkMute={inkMute} hairline={hairline} />
            ))}
          </div>

          {/* Actions column */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {ACTIONS.map((action, i) => (
              <ActionCard key={i} action={action} ink={ink} inkSoft={inkSoft} inkMute={inkMute} hairline={hairline} />
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}

function InsightCard({
  insight,
  ink,
  inkSoft,
  inkMute,
  hairline,
}: {
  insight: InsightCardData
  ink: string
  inkSoft: string
  inkMute: string
  hairline: string
}) {
  const toneAccent = insight.tone === 'critical' ? '#ff4789' : '#34d39a'
  return (
    <div
      style={{
        display: 'flex',
        background: 'color-mix(in oklab, var(--ink) 3%, transparent)',
        borderRadius: 8,
        overflow: 'hidden',
        border: `1px solid ${hairline}`,
      }}
    >
      <span aria-hidden style={{ width: 3, background: toneAccent, flexShrink: 0 }} />
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10, padding: '12px 14px', flex: 1 }}>
        <div style={{ display: 'flex', gap: 6 }}>
          <span
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 5,
              fontFamily: FONT.mono,
              fontSize: 8.5,
              fontWeight: 700,
              letterSpacing: '0.18em',
              textTransform: 'uppercase',
              color: toneAccent,
              padding: '3px 7px',
              background: `${toneAccent}1f`,
              border: `1px solid ${toneAccent}44`,
              borderRadius: 4,
            }}
          >
            <span style={{ width: 4, height: 4, borderRadius: '50%', background: toneAccent }} />
            {insight.tone}
          </span>
          <span
            style={{
              fontFamily: FONT.mono,
              fontSize: 8.5,
              fontWeight: 700,
              letterSpacing: '0.16em',
              color: inkMute,
              padding: '3px 7px',
              background: 'transparent',
              border: `1px solid ${hairline}`,
              borderRadius: 4,
            }}
          >
            {insight.source}
          </span>
        </div>
        <div
          style={{
            fontFamily: FONT.sans,
            fontSize: 12,
            fontWeight: 600,
            color: ink,
            lineHeight: 1.35,
            letterSpacing: '-0.005em',
          }}
        >
          {insight.title}
        </div>
        {insight.body && (
          <div
            style={{
              fontFamily: FONT.body,
              fontSize: 11,
              fontWeight: 400,
              color: inkSoft,
              lineHeight: 1.5,
            }}
          >
            {insight.body}
          </div>
        )}
      </div>
    </div>
  )
}

function ActionCard({
  action,
  ink,
  inkSoft,
  inkMute,
  hairline,
}: {
  action: ActionCardData
  ink: string
  inkSoft: string
  inkMute: string
  hairline: string
}) {
  return (
    <div
      style={{
        display: 'flex',
        background: 'color-mix(in oklab, var(--ink) 3%, transparent)',
        borderRadius: 8,
        overflow: 'hidden',
        border: `1px solid ${hairline}`,
      }}
    >
      <span aria-hidden style={{ width: 3, background: '#ff4789', flexShrink: 0 }} />
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10, padding: '12px 14px', flex: 1 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
          <span
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 5,
              fontFamily: FONT.mono,
              fontSize: 8.5,
              fontWeight: 700,
              letterSpacing: '0.18em',
              textTransform: 'uppercase',
              color: '#ff4789',
              padding: '3px 7px',
              background: 'rgba(255,71,137,0.12)',
              border: '1px solid rgba(255,71,137,0.32)',
              borderRadius: 4,
            }}
          >
            <span style={{ width: 4, height: 4, borderRadius: '50%', background: '#ff4789' }} />
            {action.priority}
          </span>
          <span
            style={{
              fontFamily: FONT.mono,
              fontSize: 8.5,
              fontWeight: 700,
              letterSpacing: '0.18em',
              textTransform: 'uppercase',
              color: inkMute,
            }}
          >
            {action.when}
          </span>
        </div>
        <div
          style={{
            fontFamily: FONT.sans,
            fontSize: 12,
            fontWeight: 600,
            color: ink,
            lineHeight: 1.35,
            letterSpacing: '-0.005em',
          }}
        >
          {action.title}
        </div>
        {action.impact && (
          <div
            style={{
              fontFamily: FONT.body,
              fontSize: 11,
              fontWeight: 400,
              color: inkSoft,
              lineHeight: 1.5,
            }}
          >
            {action.impact}
          </div>
        )}
      </div>
    </div>
  )
}

export default PulseSection
