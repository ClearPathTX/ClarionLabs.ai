import { useNavigate } from 'react-router-dom'
import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { Btn } from '../auth/AuthPrimitives'
import { useReveal } from './useReveal'

/* ============================================================
 * ClarionLabs · Pricing
 * ------------------------------------------------------------
 * Four tiers mirrored verbatim from app/core/tiers.py:
 *   - Pro       · $1,500/mo · 6-30 beds
 *   - Business  · $3,500/mo · 30-100 beds (highlighted)
 *   - Operator  · $10,000/mo · 100+ beds
 *   - Enterprise · Custom · contract-negotiated
 *
 * Annual pricing offered at 16.67% off (≈ 2 months free). The
 * page-level "Try the demo" CTA stays at the top; this section
 * is for prospects ready to evaluate the seat.
 * ============================================================ */

interface Tier {
  key: 'pro' | 'business' | 'operator' | 'enterprise'
  name: string
  tagline: string
  monthlyPrice: number    // in dollars
  annualPrice: number     // in dollars (yearly total)
  vobChecks: number
  analystTokens: number   // in millions
  features: string[]
  cta: 'register' | 'sales'
  highlighted?: boolean
}

const TIERS: Tier[] = [
  {
    key: 'pro',
    name: 'Pro',
    tagline: 'For single-location boutique facilities (6–30 beds).',
    monthlyPrice: 1500,
    annualPrice: 15000,
    vobChecks: 250,
    analystTokens: 1,
    features: [
      'Google Ads, Meta Ads, GA4 + CTM dashboards',
      'AI Analyst & SynthReport',
      'Pulse + anomaly detection',
      'Unlimited seats',
      'Email support',
    ],
    cta: 'register',
  },
  {
    key: 'business',
    name: 'Business',
    tagline: 'For mid-size operators (30–100 beds) running real ad spend.',
    monthlyPrice: 3500,
    annualPrice: 35000,
    vobChecks: 1000,
    analystTokens: 5,
    features: [
      'Everything in Pro',
      'SSO (SAML / OIDC)',
      'Audit log access',
      'Priority support (Slack channel)',
      'Onboarding session',
    ],
    cta: 'register',
    highlighted: true,
  },
  {
    key: 'operator',
    name: 'Operator',
    tagline: 'For multi-location operators (100+ beds) with daily team usage.',
    monthlyPrice: 10000,
    annualPrice: 100000,
    vobChecks: 3000,
    analystTokens: 20,
    features: [
      'Everything in Business',
      'Multi-location aggregation in Mission Control',
      'Per-location SynthReport drill-down',
      'Quarterly business review',
    ],
    cta: 'register',
  },
  {
    key: 'enterprise',
    name: 'Enterprise',
    tagline: 'Custom contracts for parent orgs + special integrations.',
    monthlyPrice: 0,
    annualPrice: 0,
    vobChecks: 0,
    analystTokens: 0,
    features: [
      'Everything in Operator',
      'Clarion CRM (early access)',
      'Custom Salesforce / EHR integrations',
      'Dedicated CSM',
      'Custom SLA · Custom data residency',
    ],
    cta: 'sales',
  },
]

export function PricingSection() {
  const { COLOR } = useAuthPalette()
  const [headRef, headRevealed] = useReveal<HTMLDivElement>()
  const navigate = useNavigate()

  return (
    <section
      id="pricing"
      aria-labelledby="pricing-headline"
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(96px, 12vw, 180px) clamp(20px, 4vw, 56px)',
        background: COLOR.surface2,
        borderTop: `1px solid ${COLOR.hairline}`,
        borderBottom: `1px solid ${COLOR.hairline}`,
      }}
    >
      <div style={{ maxWidth: 1280, margin: '0 auto', display: 'flex', flexDirection: 'column', gap: 'clamp(56px, 7vw, 96px)' }}>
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
            08 /<br />Pricing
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
              <span style={{ width: 7, height: 7, borderRadius: '50%', background: 'var(--accent)', boxShadow: '0 0 10px var(--accent)' }} />
              Four tiers · billed monthly or annually
            </div>
            <h2
              id="pricing-headline"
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
              Priced for the bed count{' '}
              <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
                you actually run.
              </em>
            </h2>
            <p
              style={{
                margin: 0,
                fontFamily: FONT.body,
                fontSize: 'clamp(16px, 1.3vw, 19px)',
                lineHeight: 1.55,
                color: COLOR.inkSoft,
                maxWidth: '58ch',
              }}
            >
              Every tier includes the full product. The difference is volume — VOB checks and
              Analyst tokens scale with the size of your operation. Annual billing saves ≈ 2 months.
            </p>
          </div>
        </div>

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(min(260px, 100%), 1fr))',
            gap: 'clamp(16px, 1.6vw, 22px)',
          }}
        >
          {TIERS.map((t, i) => (
            <PricingCard
              key={t.key}
              tier={t}
              delay={i * 80}
              onSelect={() => {
                if (t.cta === 'sales') {
                  window.location.href = 'mailto:sales@clarionlabs.ai?subject=Clarion%20Enterprise%20inquiry'
                } else {
                  navigate('/saas/register')
                }
              }}
            />
          ))}
        </div>

        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            paddingTop: 'clamp(24px, 3vw, 36px)',
            borderTop: `1px solid ${COLOR.hairline}`,
            fontFamily: FONT.mono,
            fontSize: 10,
            fontWeight: 700,
            letterSpacing: '0.22em',
            textTransform: 'uppercase',
            color: COLOR.inkMute,
            gap: 24,
            flexWrap: 'wrap',
          }}
        >
          <span>14-day free trial · No credit card</span>
          <span style={{ color: 'var(--accent)' }}>Overages: VOB $1.00/check · Analyst $25/M tokens</span>
        </div>
      </div>
    </section>
  )
}

function PricingCard({ tier, delay, onSelect }: { tier: Tier; delay: number; onSelect: () => void }) {
  const { COLOR } = useAuthPalette()
  const [ref, revealed] = useReveal<HTMLDivElement>()
  const isCustom = tier.cta === 'sales'

  return (
    <div
      ref={ref}
      className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        position: 'relative',
        background: tier.highlighted ? COLOR.surface : COLOR.surface,
        border: tier.highlighted ? `1px solid var(--accent)` : `1px solid ${COLOR.hairline}`,
        borderRadius: 20,
        padding: 'clamp(24px, 2.6vw, 36px)',
        display: 'flex',
        flexDirection: 'column',
        gap: 22,
        boxShadow: tier.highlighted ? 'var(--shadow-lg)' : 'var(--shadow-sm)',
        transitionDelay: `${delay}ms`,
      }}
    >
      {tier.highlighted && (
        <span
          style={{
            position: 'absolute',
            top: -10,
            left: 24,
            padding: '4px 10px',
            background: 'var(--accent)',
            color: 'var(--accent-ink)',
            borderRadius: 999,
            fontFamily: FONT.mono,
            fontSize: 9,
            fontWeight: 700,
            letterSpacing: '0.22em',
            textTransform: 'uppercase',
          }}
        >
          Most chosen
        </span>
      )}

      {/* Tier header */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        <h3
          style={{
            margin: 0,
            fontFamily: FONT.display,
            fontSize: 'clamp(22px, 2.2vw, 28px)',
            fontWeight: 600,
            letterSpacing: '-0.02em',
            color: COLOR.ink,
          }}
        >
          {tier.name}
        </h3>
        <p
          style={{
            margin: 0,
            fontFamily: FONT.body,
            fontSize: 13,
            lineHeight: 1.45,
            color: COLOR.inkSoft,
          }}
        >
          {tier.tagline}
        </p>
      </div>

      {/* Price */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        {isCustom ? (
          <span
            style={{
              fontFamily: FONT.display,
              fontSize: 'clamp(36px, 4.4vw, 48px)',
              fontWeight: 700,
              letterSpacing: '-0.035em',
              lineHeight: 1,
              color: COLOR.ink,
            }}
          >
            Custom
          </span>
        ) : (
          <div style={{ display: 'flex', alignItems: 'baseline', gap: 8 }}>
            <span
              style={{
                fontFamily: FONT.display,
                fontSize: 'clamp(36px, 4.4vw, 48px)',
                fontWeight: 700,
                letterSpacing: '-0.035em',
                lineHeight: 1,
                color: COLOR.ink,
              }}
            >
              ${tier.monthlyPrice.toLocaleString()}
            </span>
            <span
              style={{
                fontFamily: FONT.mono,
                fontSize: 11,
                fontWeight: 600,
                letterSpacing: '0.16em',
                textTransform: 'uppercase',
                color: COLOR.inkMute,
              }}
            >
              / mo
            </span>
          </div>
        )}
        <span
          style={{
            fontFamily: FONT.mono,
            fontSize: 10,
            fontWeight: 600,
            letterSpacing: '0.18em',
            textTransform: 'uppercase',
            color: COLOR.inkMute,
          }}
        >
          {isCustom ? 'Contract-negotiated' : `or $${tier.annualPrice.toLocaleString()}/yr (≈ 2 months free)`}
        </span>
      </div>

      {/* Volume rows */}
      {!isCustom && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8, padding: '14px 0', borderTop: `1px solid ${COLOR.hairline}`, borderBottom: `1px solid ${COLOR.hairline}` }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12 }}>
            <span style={{ fontFamily: FONT.mono, fontSize: 10, fontWeight: 700, letterSpacing: '0.20em', textTransform: 'uppercase', color: COLOR.inkMute }}>
              VOB checks
            </span>
            <span style={{ fontFamily: FONT.sans, fontSize: 14, fontWeight: 600, color: COLOR.ink, letterSpacing: '-0.005em' }}>
              {tier.vobChecks.toLocaleString()} / mo
            </span>
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12 }}>
            <span style={{ fontFamily: FONT.mono, fontSize: 10, fontWeight: 700, letterSpacing: '0.20em', textTransform: 'uppercase', color: COLOR.inkMute }}>
              Analyst tokens
            </span>
            <span style={{ fontFamily: FONT.sans, fontSize: 14, fontWeight: 600, color: COLOR.ink, letterSpacing: '-0.005em' }}>
              {tier.analystTokens}M / mo
            </span>
          </div>
        </div>
      )}

      {/* Feature list */}
      <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'flex', flexDirection: 'column', gap: 10, flex: 1 }}>
        {tier.features.map((f) => (
          <li key={f} style={{ display: 'flex', alignItems: 'flex-start', gap: 10 }}>
            <span
              aria-hidden
              style={{
                marginTop: 7,
                flexShrink: 0,
                width: 5,
                height: 5,
                borderRadius: '50%',
                background: 'var(--accent)',
              }}
            />
            <span style={{ fontFamily: FONT.body, fontSize: 13, lineHeight: 1.5, color: COLOR.inkSoft }}>
              {f}
            </span>
          </li>
        ))}
      </ul>

      {/* CTA */}
      <div style={{ paddingTop: 4 }}>
        <Btn
          kind={tier.highlighted ? 'primary' : 'secondary'}
          full
          iconRight="arrow-right"
          onClick={onSelect}
        >
          {isCustom ? 'Talk to sales' : 'Start free trial'}
        </Btn>
      </div>
    </div>
  )
}

export default PricingSection
