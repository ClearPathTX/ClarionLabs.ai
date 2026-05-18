import { useNavigate } from 'react-router-dom'
import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { ClarionMark } from '../brand/ClarionMark'

/* ============================================================
 * ClarionLabs · Marketing Footer — Colophon
 * ------------------------------------------------------------
 * Editorial colophon style. Brand + tagline on the left,
 * navigation columns on the right, and a closing mono caps
 * strip with the typesetting note. Reads like the back-page
 * imprint of a print magazine.
 * ============================================================ */

interface MarketingFooterProps {
  onDemoClick: () => void
}

interface FooterLink {
  label: string
  onClick?: () => void
  routerTo?: string
}

export function MarketingFooter({ onDemoClick }: MarketingFooterProps) {
  const { COLOR } = useAuthPalette()
  const navigate = useNavigate()

  const productLinks: FooterLink[] = [
    { label: 'AI Analyst',         routerTo: '/product/analyst' },
    { label: 'Pulse',              routerTo: '/product/pulse' },
    { label: 'SynthReport',        routerTo: '/product/synth-report' },
    { label: 'Connected Systems',  routerTo: '/product/connected-systems' },
    { label: 'Pricing',            routerTo: '/pricing' },
  ]

  const solutionsLinks: FooterLink[] = [
    { label: 'For marketing',      routerTo: '/solutions/marketing-teams' },
    { label: 'For admissions',     routerTo: '/solutions/admissions-teams' },
  ]

  const companyLinks: FooterLink[] = [
    { label: 'Customers',          routerTo: '/customers' },
    { label: 'Security',           routerTo: '/security' },
    { label: 'Contact',            routerTo: '/company/contact' },
  ]

  const resourcesLinks: FooterLink[] = [
    { label: 'Changelog',          routerTo: '/resources/changelog' },
    { label: 'Blog',               routerTo: '/resources/blog' },
    { label: 'Docs',               routerTo: '/resources/docs' },
  ]

  const accountLinks: FooterLink[] = [
    { label: 'Interactive demo', onClick: onDemoClick },
    { label: 'Sign in',          routerTo: '/login' },
    { label: 'Create account',   routerTo: '/saas/register' },
  ]

  const legalLinks: FooterLink[] = [
    { label: 'Business Associate Agreement', routerTo: '/legal/baa' },
    { label: 'Privacy policy',               routerTo: '/privacy' },
    { label: 'Cookie policy',                routerTo: '/cookie-policy' },
  ]

  const linkStyle: React.CSSProperties = {
    fontFamily: FONT.sans,
    fontSize: 13,
    color: COLOR.inkSoft,
    textDecoration: 'none',
    background: 'transparent',
    border: 'none',
    padding: 0,
    cursor: 'pointer',
    textAlign: 'left',
    transition: 'color 160ms ease',
    width: 'fit-content',
  }

  const colHeading: React.CSSProperties = {
    fontFamily: FONT.mono,
    fontSize: 10,
    fontWeight: 700,
    letterSpacing: '0.26em',
    textTransform: 'uppercase',
    color: COLOR.inkMute,
    marginBottom: 18,
  }

  return (
    <footer
      style={{
        position: 'relative',
        width: '100%',
        background: COLOR.canvas,
        borderTop: `1px solid ${COLOR.hairline}`,
        padding: 'clamp(72px, 10vw, 128px) clamp(20px, 4vw, 56px) clamp(28px, 3vw, 44px)',
      }}
    >
      <div style={{ maxWidth: 1280, margin: '0 auto' }}>
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'minmax(260px, 1.6fr) repeat(auto-fit, minmax(160px, 1fr))',
            gap: 'clamp(40px, 4vw, 80px)',
            marginBottom: 'clamp(56px, 6vw, 96px)',
          }}
        >
          {/* Brand column */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
            <div style={{ display: 'inline-flex', alignItems: 'center', gap: 12 }}>
              <ClarionMark size={28} ink={COLOR.ink} accent={'var(--accent-2)'} />
              <span
                style={{
                  fontFamily: FONT.sans,
                  fontSize: 16,
                  fontWeight: 700,
                  letterSpacing: '-0.01em',
                  color: COLOR.ink,
                }}
              >
                ClarionLabs
              </span>
            </div>
            <p
              style={{
                margin: 0,
                fontFamily: FONT.body,
                fontSize: 14,
                lineHeight: 1.55,
                color: COLOR.inkSoft,
                maxWidth: 320,
              }}
            >
              The operating system for behavioral-health marketing. Built for the
              admissions teams who actually run it.
            </p>
            <span
              style={{
                fontFamily: FONT.mono,
                fontSize: 10,
                fontWeight: 600,
                letterSpacing: '0.22em',
                textTransform: 'uppercase',
                color: COLOR.inkMute,
                marginTop: 6,
              }}
            >
              EST · 2025 / Miami, FL
            </span>
          </div>

          <FooterColumn heading="Product"   links={productLinks}   navigate={navigate} linkStyle={linkStyle} colHeading={colHeading} hoverColor={COLOR.ink} />
          <FooterColumn heading="Solutions" links={solutionsLinks} navigate={navigate} linkStyle={linkStyle} colHeading={colHeading} hoverColor={COLOR.ink} />
          <FooterColumn heading="Company"   links={companyLinks}   navigate={navigate} linkStyle={linkStyle} colHeading={colHeading} hoverColor={COLOR.ink} />
          <FooterColumn heading="Resources" links={resourcesLinks} navigate={navigate} linkStyle={linkStyle} colHeading={colHeading} hoverColor={COLOR.ink} />
          <FooterColumn heading="Account"   links={accountLinks}   navigate={navigate} linkStyle={linkStyle} colHeading={colHeading} hoverColor={COLOR.ink} />
          <FooterColumn heading="Legal"     links={legalLinks}     navigate={navigate} linkStyle={linkStyle} colHeading={colHeading} hoverColor={COLOR.ink} />
        </div>

        {/* Colophon strip — typesetting note + tagline echo */}
        <div
          style={{
            paddingTop: 'clamp(24px, 2.4vw, 36px)',
            borderTop: `1px solid ${COLOR.hairline}`,
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: 24,
            flexWrap: 'wrap',
            fontFamily: FONT.mono,
            fontSize: 10,
            fontWeight: 700,
            letterSpacing: '0.26em',
            textTransform: 'uppercase',
            color: COLOR.inkMute,
          }}
        >
          <span>© {new Date().getFullYear()} ClearPath Treatment Solutions</span>
          <span style={{ display: 'inline-flex', gap: 14, alignItems: 'center' }}>
            <span aria-hidden style={{ opacity: 0.45 }}>───</span>
            <span style={{ color: COLOR.inkSoft }}>One signal · Every channel · Every facility</span>
            <span aria-hidden style={{ opacity: 0.45 }}>───</span>
          </span>
          <span>Set in Inter &amp; JetBrains Mono</span>
        </div>
      </div>
    </footer>
  )
}

function FooterColumn({
  heading,
  links,
  navigate,
  linkStyle,
  colHeading,
  hoverColor,
}: {
  heading: string
  links: FooterLink[]
  navigate: ReturnType<typeof useNavigate>
  linkStyle: React.CSSProperties
  colHeading: React.CSSProperties
  hoverColor: string
}) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column' }}>
      <div style={colHeading}>{heading}</div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        {links.map((l) => (
          <button
            key={l.label}
            type="button"
            onClick={() => {
              if (l.routerTo) navigate(l.routerTo)
              else if (l.onClick) l.onClick()
            }}
            style={linkStyle}
            onMouseEnter={(e) => { (e.currentTarget as HTMLButtonElement).style.color = hoverColor }}
            onMouseLeave={(e) => { (e.currentTarget as HTMLButtonElement).style.color = (linkStyle.color as string) }}
          >
            {l.label}
          </button>
        ))}
      </div>
    </div>
  )
}

export default MarketingFooter
