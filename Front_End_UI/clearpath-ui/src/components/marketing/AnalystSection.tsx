import React from 'react'
import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { useReveal } from './useReveal'

/* ============================================================
 * ClarionLabs · Analyst Section
 * ------------------------------------------------------------
 * Editorial spread for the AI Analyst. Right column: an animated
 * chat-mock that mirrors the in-product Analyst surface from the
 * reference shot — the user types a question; the answer arrives
 * as a single "Clarion's Read" block with citations and four KPI
 * tiles. Loops indefinitely while the section is in view; pauses
 * when scrolled out, and on prefers-reduced-motion.
 * ============================================================ */

interface Bullet {
  num: string
  title: string
  body: string
}

const BULLETS: Bullet[] = [
  {
    num: '01',
    title: 'Grounded in your account',
    body: 'Trained on your own data — not industry averages.',
  },
  {
    num: '02',
    title: 'Inverted-pyramid responses',
    body: 'Key takeaway first. Evidence after. Cited inline.',
  },
  {
    num: '03',
    title: 'One-click templates',
    body: '"Weekly Friday review" reruns in a single tap.',
  },
  {
    num: '04',
    title: 'Tool-call transparency',
    body: 'You see exactly what data the model pulled to answer.',
  },
]

export function AnalystSection() {
  const { COLOR } = useAuthPalette()
  const [headRef, headRevealed] = useReveal<HTMLDivElement>()
  const [chatRef, chatRevealed] = useReveal<HTMLDivElement>(0.12)

  return (
    <section
      id="analyst"
      aria-labelledby="analyst-headline"
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(96px, 12vw, 180px) clamp(20px, 4vw, 56px)',
        background: COLOR.canvas,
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
            05 /<br />Analyst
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
              Ask the data anything
            </div>
            <h2
              id="analyst-headline"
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
              The questions you used to type{' '}
              <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
                into spreadsheets.
              </em>
            </h2>
          </div>
        </div>

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: '1fr',
            gap: 'clamp(48px, 6vw, 88px)',
            alignItems: 'center',
          }}
        >
          <style>{`
            @media (min-width: 900px) {
              .clarion-analyst-spread {
                grid-template-columns: 1fr 1.25fr !important;
              }
            }
          `}</style>
          <div className="clarion-analyst-spread" style={{ display: 'grid', gridTemplateColumns: '1fr', gap: 'clamp(48px, 6vw, 88px)', alignItems: 'center' }}>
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
                Natural-language questions. Real answers.
                <br />
                Cited sources. No benchmark hallucination.
                <br />
                No generic comps.
              </p>
              <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'flex', flexDirection: 'column', gap: 14 }}>
                {BULLETS.map((b, i) => (
                  <AnalystBullet key={b.num} bullet={b} delay={i * 60} />
                ))}
              </ul>
            </div>

            <ChatMock chatRef={chatRef} revealed={chatRevealed} />
          </div>
        </div>
      </div>
    </section>
  )
}

function AnalystBullet({ bullet, delay }: { bullet: Bullet; delay: number }) {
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
      <span
        style={{
          fontFamily: FONT.mono,
          fontSize: 11,
          fontWeight: 700,
          letterSpacing: '0.22em',
          color: COLOR.inkMute,
          paddingTop: 2,
        }}
      >
        {bullet.num}
      </span>
      <div>
        <div
          style={{
            fontFamily: FONT.sans,
            fontSize: 15,
            fontWeight: 600,
            color: COLOR.ink,
            letterSpacing: '-0.01em',
            marginBottom: 4,
          }}
        >
          {bullet.title}
        </div>
        <div
          style={{
            fontFamily: FONT.body,
            fontSize: 14,
            fontWeight: 400,
            color: COLOR.inkSoft,
            lineHeight: 1.5,
          }}
        >
          {bullet.body}
        </div>
      </div>
    </li>
  )
}

/* ============================================================
 * ChatMock — scripted, looping conversation animation.
 * ------------------------------------------------------------
 * Phases (one full loop ≈ 17s):
 *   typing-q     user types the question char-by-char
 *   pre-answer   pause; "Cited · N Sources" badge fades in
 *   read         "Clarion's Read" panel reveals + body streams
 *   citations    citation pills fade in one by one
 *   kpis         four bottom KPI tiles fade in left → right
 *   hold         full state held briefly
 *   reset        fade out, prepare next cycle
 *
 * The script is data; the renderer maps phase → which blocks
 * render and what fraction of strings has been typed. Pauses
 * while not in viewport and on reduced-motion.
 * ============================================================ */

const QUESTION = 'How did Meta vs Google perform last month?'
interface AnswerPart {
  text: string
  emphasis?: 'accent-italic' | 'bold'
}
const ANSWER_PARTS: AnswerPart[] = [
  { text: 'Google delivered ' },
  { text: '2.3×', emphasis: 'accent-italic' },
  { text: ' the qualified leads per dollar this month. Meta’s creative refresh narrowed the gap by week 4. ' },
  { text: 'Shift $32K from Meta prospecting to Google branded retargeting', emphasis: 'bold' },
  { text: ' to protect the trend.' },
]
const ANSWER_PLAIN = ANSWER_PARTS.map((p) => p.text).join('')
const CITATIONS = [
  { label: 'GOOGLE ADS',   color: '#7ab2ff' },
  { label: 'META ADS',     color: '#c4a8ff' },
  { label: 'SALESFORCE',   color: '#34d39a' },
]
const KPIS = [
  { source: 'GOOGLE · SPEND',  val: '$248K', sub: '-$28.70 CPL',   trend: 'positive' as const },
  { source: 'GOOGLE · ADMITS', val: '11',    sub: '+7 vs Meta',    trend: 'positive' as const },
  { source: 'META · SPEND',    val: '$182K', sub: 'creative refresh', trend: 'neutral' as const },
  { source: 'META · ADMITS',   val: '4',     sub: 'narrowing wk4', trend: 'neutral' as const },
]

type Phase =
  | 'typing-q'
  | 'pre-answer'
  | 'read'
  | 'citations'
  | 'kpis'
  | 'hold'
  | 'reset'

interface ScriptStep {
  phase: Phase
  duration: number
}

const SCRIPT: ScriptStep[] = [
  { phase: 'typing-q',  duration: 2600 },
  { phase: 'pre-answer', duration: 700 },
  { phase: 'read',       duration: 3600 },
  { phase: 'citations',  duration: 1100 },
  { phase: 'kpis',       duration: 1300 },
  { phase: 'hold',       duration: 3200 },
  { phase: 'reset',      duration: 700  },
]

function useChatAnimation(active: boolean) {
  const [stepIndex, setStepIndex] = React.useState(0)
  const [progress, setProgress] = React.useState(0)
  const reducedMotion = useReducedMotion()

  React.useEffect(() => {
    if (!active || reducedMotion) {
      // Lock to 'hold' so the chat reads as a static, completed answer.
      setStepIndex(SCRIPT.findIndex((s) => s.phase === 'hold'))
      setProgress(1)
      return
    }
    let rafId = 0
    let startedAt = performance.now()
    const tick = () => {
      const now = performance.now()
      const elapsed = now - startedAt
      const step = SCRIPT[stepIndex]
      const p = Math.min(elapsed / step.duration, 1)
      setProgress(p)
      if (p >= 1) {
        startedAt = now
        setStepIndex((i) => (i + 1) % SCRIPT.length)
        setProgress(0)
      }
      rafId = requestAnimationFrame(tick)
    }
    rafId = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(rafId)
  }, [active, stepIndex, reducedMotion])

  const phase = SCRIPT[stepIndex].phase
  return { phase, progress, reducedMotion }
}

function useReducedMotion(): boolean {
  const [reduced, setReduced] = React.useState(false)
  React.useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return
    const mql = window.matchMedia('(prefers-reduced-motion: reduce)')
    const handle = (e: MediaQueryListEvent | MediaQueryList) => setReduced(e.matches)
    handle(mql)
    if (typeof mql.addEventListener === 'function') {
      mql.addEventListener('change', handle as (e: MediaQueryListEvent) => void)
      return () => mql.removeEventListener('change', handle as (e: MediaQueryListEvent) => void)
    }
    mql.addListener(handle as (e: MediaQueryListEvent) => void)
    return () => mql.removeListener(handle as (e: MediaQueryListEvent) => void)
  }, [])
  return reduced
}

function easedSlice(text: string, progress: number): string {
  const eased = 1 - Math.pow(1 - progress, 2)
  const cutoff = Math.floor(eased * text.length)
  return text.slice(0, cutoff)
}

/** Stream the answer parts in order, preserving inline emphasis. Each
 * part is fully rendered once its starting character offset is reached. */
function StreamingAnswer({ progress, active }: { progress: number; active: boolean }) {
  // Active = phase === 'read'; otherwise render full.
  const cutoff = active ? Math.floor((1 - Math.pow(1 - progress, 2)) * ANSWER_PLAIN.length) : ANSWER_PLAIN.length
  let consumed = 0
  return (
    <>
      {ANSWER_PARTS.map((p, i) => {
        const start = consumed
        const end = start + p.text.length
        consumed = end
        if (cutoff <= start) return null
        const visible = p.text.slice(0, Math.max(0, cutoff - start))
        if (p.emphasis === 'accent-italic') {
          return (
            <em
              key={i}
              style={{
                fontStyle: 'italic',
                fontWeight: 600,
                color: 'var(--accent)',
              }}
            >
              {visible}
            </em>
          )
        }
        if (p.emphasis === 'bold') {
          return (
            <strong key={i} style={{ fontWeight: 700, color: 'rgba(240,246,255,0.96)' }}>
              {visible}
            </strong>
          )
        }
        return <span key={i}>{visible}</span>
      })}
      {active && cutoff < ANSWER_PLAIN.length && (
        <span
          aria-hidden
          style={{
            display: 'inline-block',
            width: 7,
            height: 13,
            marginLeft: 2,
            verticalAlign: 'middle',
            background: 'var(--accent)',
            animation: 'clarion-caret-blink 1.0s steps(1) infinite',
          }}
        />
      )}
    </>
  )
}

function ChatMock({ chatRef, revealed }: { chatRef: React.RefObject<HTMLDivElement | null>; revealed: boolean }) {
  const { phase, progress, reducedMotion } = useChatAnimation(revealed)

  // Dark in-product palette — does not flip with theme.
  const darkBg = '#0a1628'
  const darkPanel = '#111f33'
  const darkInk = 'rgba(240,246,255,0.92)'
  const darkInkSoft = 'rgba(240,246,255,0.72)'
  const darkInkMute = 'rgba(240,246,255,0.36)'
  const darkHairline = 'rgba(255,255,255,0.08)'

  // Derive what's visible per phase.
  const typingQ = phase === 'typing-q'
  const showCaret = typingQ
  const questionText = reducedMotion || !typingQ ? QUESTION : easedSlice(QUESTION, progress)
  const showSourcesBadge = !typingQ
  const showReadPanel =
    phase === 'read' || phase === 'citations' || phase === 'kpis' || phase === 'hold'
  const showCitations = phase === 'citations' || phase === 'kpis' || phase === 'hold'
  const showKpis = phase === 'kpis' || phase === 'hold'
  const citationsVisible = reducedMotion
    ? CITATIONS.length
    : phase === 'citations'
    ? Math.ceil(progress * CITATIONS.length)
    : showCitations
    ? CITATIONS.length
    : 0
  const kpisVisible = reducedMotion
    ? KPIS.length
    : phase === 'kpis'
    ? Math.ceil(progress * KPIS.length)
    : showKpis
    ? KPIS.length
    : 0

  return (
    <div
      ref={chatRef}
      className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        position: 'relative',
        background: darkBg,
        border: `1px solid ${darkHairline}`,
        borderRadius: 18,
        padding: 'clamp(20px, 2.4vw, 32px)',
        boxShadow: 'var(--shadow-lg)',
        display: 'flex',
        flexDirection: 'column',
        gap: 16,
        maxWidth: 620,
        width: '100%',
        justifySelf: 'center',
        minHeight: 480, // Reserve vertical room so layout doesn't reflow.
      }}
    >
      {/* Window chrome */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
          <div style={{ display: 'flex', gap: 6 }}>
            <span style={{ width: 10, height: 10, borderRadius: '50%', background: 'rgba(255,255,255,0.18)' }} />
            <span style={{ width: 10, height: 10, borderRadius: '50%', background: 'rgba(255,255,255,0.18)' }} />
            <span style={{ width: 10, height: 10, borderRadius: '50%', background: 'rgba(255,255,255,0.18)' }} />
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
              color: 'var(--accent)',
            }}
          >
            <span
              style={{
                width: 6,
                height: 6,
                borderRadius: '50%',
                background: 'var(--accent)',
                boxShadow: '0 0 10px var(--accent)',
              }}
            />
            Analyst · Live session
          </span>
        </div>
        <span
          style={{
            fontFamily: FONT.mono,
            fontSize: 10,
            fontWeight: 600,
            letterSpacing: '0.16em',
            textTransform: 'uppercase',
            color: darkInkMute,
          }}
        >
          Nov 1 → Nov 30
        </span>
      </div>

      {/* User question */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 14,
          padding: '14px 16px',
          background: darkPanel,
          border: `1px solid ${darkHairline}`,
          borderRadius: 12,
        }}
      >
        <span
          aria-hidden
          style={{
            width: 22,
            height: 22,
            borderRadius: '50%',
            background: 'var(--accent-soft)',
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            flexShrink: 0,
          }}
        >
          <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="var(--accent)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M12 2v6M12 16v6M2 12h6M16 12h6" />
          </svg>
        </span>
        <span
          style={{
            fontFamily: FONT.sans,
            fontSize: 14,
            fontWeight: 500,
            color: darkInk,
            letterSpacing: '-0.005em',
            flex: 1,
            minWidth: 0,
            display: 'inline-flex',
            alignItems: 'center',
          }}
        >
          {questionText || <span style={{ color: darkInkMute }}>Ask the data…</span>}
          {showCaret && (
            <span
              style={{
                display: 'inline-block',
                width: 8,
                height: 14,
                marginLeft: 2,
                verticalAlign: 'middle',
                background: 'var(--accent)',
                animation: 'clarion-caret-blink 1.0s steps(1) infinite',
              }}
            />
          )}
        </span>
        <span
          style={{
            fontFamily: FONT.mono,
            fontSize: 9,
            fontWeight: 700,
            letterSpacing: '0.22em',
            textTransform: 'uppercase',
            color: showSourcesBadge ? 'var(--accent)' : darkInkMute,
            whiteSpace: 'nowrap',
            opacity: showSourcesBadge ? 1 : 0.5,
            transition: 'opacity 240ms ease, color 240ms ease',
          }}
        >
          {showSourcesBadge ? 'Cited · 3 Sources' : 'Typing'}
        </span>
      </div>

      {/* Clarion's Read panel */}
      {showReadPanel && (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'auto 1fr',
            gap: 0,
            background: 'rgba(0,195,180,0.05)',
            border: `1px solid rgba(0,195,180,0.30)`,
            borderRadius: 12,
            overflow: 'hidden',
            animation: 'clarion-fadein 320ms ease both',
          }}
        >
          <span aria-hidden style={{ width: 3, background: 'var(--accent)' }} />
          <div style={{ padding: '14px 18px', display: 'flex', flexDirection: 'column', gap: 12 }}>
            <span
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 8,
                fontFamily: FONT.mono,
                fontSize: 9,
                fontWeight: 700,
                letterSpacing: '0.24em',
                textTransform: 'uppercase',
                color: 'var(--accent)',
              }}
            >
              <span
                style={{
                  width: 6,
                  height: 6,
                  borderRadius: '50%',
                  background: 'var(--accent)',
                  boxShadow: '0 0 10px var(--accent)',
                }}
              />
              Clarion's Read
            </span>
            <p
              style={{
                margin: 0,
                fontFamily: FONT.body,
                fontSize: 14,
                fontWeight: 400,
                color: darkInkSoft,
                lineHeight: 1.55,
                letterSpacing: '-0.005em',
              }}
            >
              <StreamingAnswer progress={progress} active={phase === 'read'} />
            </p>
            {showCitations && (
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', paddingTop: 4 }}>
                {CITATIONS.slice(0, citationsVisible).map((c) => (
                  <span
                    key={c.label}
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 6,
                      padding: '4px 10px',
                      background: 'rgba(255,255,255,0.04)',
                      border: '1px solid rgba(255,255,255,0.12)',
                      borderRadius: 4,
                      fontFamily: FONT.mono,
                      fontSize: 9,
                      fontWeight: 700,
                      letterSpacing: '0.20em',
                      textTransform: 'uppercase',
                      color: darkInkSoft,
                      animation: 'clarion-fadein 280ms ease both',
                    }}
                  >
                    <span
                      style={{
                        width: 5,
                        height: 5,
                        borderRadius: '50%',
                        background: c.color,
                        boxShadow: `0 0 6px ${c.color}`,
                      }}
                    />
                    {c.label}
                  </span>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Bottom 4-up KPI tiles */}
      {showKpis && (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(4, 1fr)',
            gap: 8,
            padding: '14px 16px',
            background: darkPanel,
            border: `1px solid ${darkHairline}`,
            borderRadius: 12,
          }}
        >
          {KPIS.map((k, i) => {
            const visible = i < kpisVisible
            const trendColor = k.trend === 'positive' ? 'var(--accent)' : darkInkMute
            return (
              <div
                key={k.source}
                style={{
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 4,
                  opacity: visible ? 1 : 0,
                  transform: visible ? 'translateY(0)' : 'translateY(6px)',
                  transition: `opacity 320ms ease ${i * 60}ms, transform 320ms ease ${i * 60}ms`,
                }}
              >
                <span
                  style={{
                    fontFamily: FONT.mono,
                    fontSize: 8,
                    fontWeight: 700,
                    letterSpacing: '0.20em',
                    textTransform: 'uppercase',
                    color: darkInkMute,
                  }}
                >
                  {k.source}
                </span>
                <span
                  style={{
                    fontFamily: FONT.display,
                    fontSize: 22,
                    fontWeight: 700,
                    letterSpacing: '-0.025em',
                    color: darkInk,
                    lineHeight: 1.05,
                  }}
                >
                  {k.val}
                </span>
                <span
                  style={{
                    fontFamily: FONT.sans,
                    fontSize: 11,
                    fontWeight: 500,
                    color: trendColor,
                    letterSpacing: '-0.005em',
                  }}
                >
                  {k.sub}
                </span>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}

export default AnalystSection
