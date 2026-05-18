import React from 'react'
import { useNavigate } from 'react-router-dom'
import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { useTheme } from '../../context/ThemeContext'
import { Btn } from '../auth/AuthPrimitives'
import { ClarionMark } from '../brand/ClarionMark'

/* ============================================================
 * ClarionLabs · Marketing Header — Editorial
 * ------------------------------------------------------------
 * Minimal lockup left, numbered mono nav center, theme toggle
 * + primary CTA right. Transparent over the hero aurora, swaps
 * to a frosted-glass tint with a hairline bottom border once
 * the visitor scrolls past 8px. Numbered sections (01, 02, 03)
 * give the page its editorial rhythm.
 * ============================================================ */

interface MarketingHeaderProps {
  onDemoClick: () => void
  isDemoLoading?: boolean
}

interface NavEntry {
  /** Two-digit section number, in lock-step with the page composition.
   *  Omit for items that aren't anchored sections (e.g. external routes). */
  num?: string
  label: string
  /** Anchor id on the landing page (e.g. 'analyst'). If the visitor is
   *  not on the landing page, the click navigates to "/#{href}". */
  href?: string
  /** Absolute router route. Takes precedence over href when present. */
  route?: string
}

/* Top-level nav. Numbered prefixes echo the editorial frame the rest
 * of the site carries; each entry routes to the matching deep page so
 * the header stays useful from every surface, not just the landing.
 * Pricing carries no number — it's a checkout-adjacent action, not a
 * narrative section. */
const NAV: NavEntry[] = [
  { num: '01', label: 'Product',   route: '/product' },
  { num: '02', label: 'Solutions', route: '/solutions' },
  { num: '03', label: 'Security',  route: '/security' },
  { num: '04', label: 'Customers', route: '/customers' },
  { label: 'Pricing',              route: '/pricing' },
]

export function MarketingHeader({ onDemoClick, isDemoLoading }: MarketingHeaderProps) {
  const { COLOR } = useAuthPalette()
  const { theme, toggleTheme } = useTheme()
  const navigate = useNavigate()
  const [scrolled, setScrolled] = React.useState(false)
  const [isNarrow, setIsNarrow] = React.useState(false)

  React.useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8)
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])

  React.useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return
    const mql = window.matchMedia('(max-width: 900px)')
    const handle = (e: MediaQueryListEvent | MediaQueryList) => setIsNarrow(e.matches)
    handle(mql)
    if (typeof mql.addEventListener === 'function') {
      mql.addEventListener('change', handle as (e: MediaQueryListEvent) => void)
      return () => mql.removeEventListener('change', handle as (e: MediaQueryListEvent) => void)
    }
    mql.addListener(handle as (e: MediaQueryListEvent) => void)
    return () => mql.removeListener(handle as (e: MediaQueryListEvent) => void)
  }, [])

  return (
    <header
      style={{
        position: 'sticky',
        top: 0,
        zIndex: 50,
        width: '100%',
        background: scrolled
          ? theme === 'dark'
            ? 'rgba(12, 26, 48, 0.72)'
            : 'rgba(232, 241, 246, 0.78)'
          : 'transparent',
        backdropFilter: scrolled ? 'blur(16px)' : 'none',
        WebkitBackdropFilter: scrolled ? 'blur(16px)' : 'none',
        borderBottom: scrolled ? `1px solid ${COLOR.hairline}` : '1px solid transparent',
        transition: 'background 220ms ease, border-color 220ms ease, backdrop-filter 220ms ease',
      }}
    >
      <div
        style={{
          maxWidth: 1280,
          margin: '0 auto',
          padding: 'clamp(14px, 1.4vw, 22px) clamp(20px, 4vw, 56px)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 24,
        }}
      >
        {/* Brand lockup — navigates home, or scrolls to top when already there. */}
        <a
          href="/"
          onClick={(e) => {
            e.preventDefault()
            if (typeof window !== 'undefined' && window.location.pathname === '/') {
              window.scrollTo({ top: 0, behavior: 'smooth' })
            } else {
              navigate('/')
            }
          }}
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 12,
            textDecoration: 'none',
            color: COLOR.ink,
            cursor: 'pointer',
          }}
        >
          <ClarionMark size={28} ink={COLOR.ink} accent={'var(--accent-2)'} />
          <span
            style={{
              fontFamily: FONT.sans,
              fontSize: 15,
              fontWeight: 700,
              letterSpacing: '-0.01em',
              color: COLOR.ink,
            }}
          >
            ClarionLabs
          </span>
        </a>

        {/* Numbered nav — collapses below 900px */}
        {!isNarrow && (
          <nav style={{ display: 'flex', alignItems: 'center', gap: 36 }}>
            {NAV.map((n) => (
              <button
                key={n.label}
                type="button"
                onClick={() => {
                  if (n.route) {
                    navigate(n.route)
                    return
                  }
                  if (!n.href) return
                  // If we're on the landing page, scroll. Otherwise navigate
                  // home with the hash so the scroll happens after mount.
                  if (window.location.pathname === '/') {
                    document.getElementById(n.href)?.scrollIntoView({ behavior: 'smooth' })
                  } else {
                    navigate(`/#${n.href}`)
                  }
                }}
                style={{
                  display: 'inline-flex',
                  alignItems: 'baseline',
                  gap: 8,
                  background: 'transparent',
                  border: 'none',
                  padding: '6px 2px',
                  cursor: 'pointer',
                  color: COLOR.inkSoft,
                  transition: 'color 160ms ease',
                  fontFamily: FONT.sans,
                }}
                onMouseEnter={(e) => { (e.currentTarget as HTMLButtonElement).style.color = COLOR.ink }}
                onMouseLeave={(e) => { (e.currentTarget as HTMLButtonElement).style.color = COLOR.inkSoft }}
              >
                {n.num && (
                  <span
                    style={{
                      fontFamily: FONT.mono,
                      fontSize: 10,
                      fontWeight: 700,
                      letterSpacing: '0.22em',
                      color: COLOR.inkMute,
                    }}
                  >
                    {n.num}
                  </span>
                )}
                <span style={{ fontSize: 13, fontWeight: 500 }}>{n.label}</span>
              </button>
            ))}
            <span aria-hidden style={{ width: 1, height: 18, background: COLOR.hairline }} />
            <button
              type="button"
              onClick={() => navigate('/login')}
              style={{
                background: 'transparent',
                border: 'none',
                padding: '6px 2px',
                cursor: 'pointer',
                color: COLOR.inkSoft,
                fontFamily: FONT.sans,
                fontSize: 13,
                fontWeight: 500,
                transition: 'color 160ms ease',
              }}
              onMouseEnter={(e) => { (e.currentTarget as HTMLButtonElement).style.color = COLOR.ink }}
              onMouseLeave={(e) => { (e.currentTarget as HTMLButtonElement).style.color = COLOR.inkSoft }}
            >
              Sign in
            </button>
          </nav>
        )}

        {/* Right cluster */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <button
            type="button"
            onClick={toggleTheme}
            aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
            style={{
              width: 36,
              height: 36,
              display: 'inline-flex',
              alignItems: 'center',
              justifyContent: 'center',
              background: 'transparent',
              border: `1px solid ${COLOR.divider}`,
              borderRadius: 10,
              color: COLOR.inkSoft,
              cursor: 'pointer',
              transition: '160ms ease',
            }}
            onMouseEnter={(e) => {
              ;(e.currentTarget as HTMLButtonElement).style.color = COLOR.ink
              ;(e.currentTarget as HTMLButtonElement).style.borderColor = COLOR.hairline
            }}
            onMouseLeave={(e) => {
              ;(e.currentTarget as HTMLButtonElement).style.color = COLOR.inkSoft
              ;(e.currentTarget as HTMLButtonElement).style.borderColor = COLOR.divider
            }}
          >
            {theme === 'dark' ? <SunIcon /> : <MoonIcon />}
          </button>

          {isNarrow ? (
            <Btn kind="primary" iconRight="arrow-right" onClick={onDemoClick}>
              {isDemoLoading ? 'Loading…' : 'Demo'}
            </Btn>
          ) : (
            <Btn kind="primary" iconRight="arrow-right" onClick={onDemoClick}>
              {isDemoLoading ? 'Loading demo…' : 'Try the demo'}
            </Btn>
          )}
        </div>
      </div>
    </header>
  )
}

function SunIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41" />
    </svg>
  )
}

function MoonIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
    </svg>
  )
}

export default MarketingHeader
