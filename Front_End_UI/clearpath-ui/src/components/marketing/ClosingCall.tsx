import { useNavigate } from 'react-router-dom'
import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { Btn } from '../auth/AuthPrimitives'
import { useReveal } from './useReveal'

/* ============================================================
 * ClarionLabs · Closing Call
 * ------------------------------------------------------------
 * A single oversized line + demo CTA. The page's final word.
 * Aurora used once more here as the signature accent, then the
 * footer takes over with the colophon. No links, no fluff —
 * the visitor either tries the demo or signs in.
 * ============================================================ */

interface ClosingCallProps {
  onDemoClick: () => void
  isDemoLoading?: boolean
}

export function ClosingCall({ onDemoClick, isDemoLoading }: ClosingCallProps) {
  const { COLOR } = useAuthPalette()
  const navigate = useNavigate()
  const [ref, revealed] = useReveal<HTMLDivElement>()

  return (
    <section
      aria-labelledby="closing-headline"
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(120px, 14vw, 220px) clamp(20px, 4vw, 56px)',
        overflow: 'hidden',
      }}
    >
      <div className="clarion-aurora" aria-hidden />

      <div
        ref={ref}
        className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
        style={{
          position: 'relative',
          zIndex: 1,
          maxWidth: 1100,
          margin: '0 auto',
          display: 'flex',
          flexDirection: 'column',
          gap: 'clamp(32px, 4vw, 56px)',
          textAlign: 'center',
          alignItems: 'center',
        }}
      >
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
          12 / Begin
        </div>
        <h2
          id="closing-headline"
          style={{
            margin: 0,
            fontFamily: FONT.display,
            fontSize: 'clamp(40px, 7vw, 108px)',
            fontWeight: 600,
            letterSpacing: '-0.04em',
            lineHeight: 0.98,
            color: COLOR.ink,
          }}
        >
          Stop reconciling.<br />
          <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>Start moving.</em>
        </h2>
        <p
          style={{
            margin: 0,
            fontFamily: FONT.body,
            fontSize: 'clamp(16px, 1.4vw, 20px)',
            lineHeight: 1.5,
            color: COLOR.inkSoft,
            maxWidth: '54ch',
          }}
        >
          Open the demo. Walk the morning briefing, the Analyst, and the admissions
          queue with seeded data. No signup, no card, ninety seconds in.
        </p>
        <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', justifyContent: 'center' }}>
          <Btn kind="primary" iconRight="arrow-right" onClick={onDemoClick}>
            {isDemoLoading ? 'Loading demo…' : 'Try the interactive demo'}
          </Btn>
          <Btn kind="secondary" onClick={() => navigate('/login')}>
            Sign in
          </Btn>
        </div>
      </div>
    </section>
  )
}

export default ClosingCall
