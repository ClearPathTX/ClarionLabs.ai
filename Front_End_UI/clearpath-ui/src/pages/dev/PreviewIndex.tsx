import { Link } from 'react-router-dom'
import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { AuthLockup } from '../../components/auth/AuthLockup'

/* ============================================================
 * Dev preview index — landing page that links to every UI surface
 * shipped this session, with mock data wired so each can be viewed
 * without going through the actual signup / OAuth flow.
 *
 * Mounted at /dev/preview. NOT gated by auth — anyone with the URL
 * can hit it. Each linked surface either uses public routes that
 * happen to render without auth, or has a `?preview=1` shortcut
 * baked into the page so it skips its real data fetch.
 * ============================================================ */

interface PreviewLink {
  group: string
  title: string
  blurb: string
  to: string
  external?: boolean // true for cross-route deep links (vs SPA Link)
}

const PREVIEWS: PreviewLink[] = [
  {
    group: 'Auth — entry pages',
    title: 'Sign in',
    blurb: 'Returning user · split-screen · LiveProductStage on left, form on right.',
    to: '/login',
  },
  {
    group: 'Auth — entry pages',
    title: 'Forgot password (request email)',
    blurb: 'Recovery flow · keyhole glyph · enter email to receive reset link.',
    to: '/forgot-password',
  },
  {
    group: 'Auth — entry pages',
    title: 'Reset password (post-email landing)',
    blurb: 'Where the reset email link lands · expects ?token= · without one shows the expired state.',
    to: '/reset-password',
  },
  {
    group: 'Auth — registration',
    title: 'Sign up · Step 1 (Account)',
    blurb: 'Form fields · live password rules · "Provisioned in 60s · No card required" microline.',
    to: '/saas/register',
  },
  {
    group: 'Auth — registration',
    title: 'Sign up · Step 2 (Connect) · empty state',
    blurb: 'Five-tile picker · all idle · click a tile to attempt OAuth (will 401 in preview).',
    to: '/saas/register?step=2',
  },
  {
    group: 'Auth — registration',
    title: 'Sign up · Step 2 · all 4 tile states',
    blurb: 'Mock state — Meta connecting, Google connected (12 accounts), GA4 idle, Salesforce error, CTM idle.',
    to: '/dev/preview/sign-up-connect',
  },
  {
    group: 'Post-OAuth pickers',
    title: 'Meta Account Picker',
    blurb: 'Business Manager hierarchy · Standalone group · multi-select checkboxes · mock 7 accounts across 2 BMs.',
    to: '/dev/preview/meta-accounts?preview=1',
  },
  {
    group: 'Post-OAuth pickers',
    title: 'Meta Page Picker',
    blurb: 'Connected pages (subscribed) + Available pages · leadgen-forms filter · mock 7 pages.',
    to: '/dev/preview/meta-pages?preview=1',
  },
  {
    group: 'Post-OAuth pickers',
    title: 'AccountPicker primitive (Google Ads + GA4)',
    blurb: 'Shared modal used by SaaSConnections · mock MCC parents + standalone accounts · GA4 properties grouped by account.',
    to: '/dev/preview/account-picker',
  },
]

export const PreviewIndex = () => {
  const { COLOR, ROLE } = useAuthPalette()
  const grouped = PREVIEWS.reduce<Record<string, PreviewLink[]>>((acc, p) => {
    if (!acc[p.group]) acc[p.group] = []
    acc[p.group].push(p)
    return acc
  }, {})

  return (
    <div style={{
      minHeight: '100vh',
      background: 'var(--canvas)',
      color: 'var(--ink)',
      fontFamily: FONT.sans,
    }}>
      <div style={{
        maxWidth: 880,
        margin: '0 auto',
        padding: '40px 32px 64px',
      }}>
        <div style={{ marginBottom: 32, display: 'flex', alignItems: 'center', gap: 14 }}>
          <AuthLockup size="sm" ink="var(--ink)" taglineScale={0} />
          <span style={{
            fontFamily: FONT.mono,
            fontSize: 11, fontWeight: 700, letterSpacing: '0.20em',
            textTransform: 'uppercase', color: COLOR.inkMute,
          }}>
            · Dev Preview
          </span>
        </div>

        <h1 style={{
          margin: 0,
          fontSize: 'clamp(28px, 3vw, 40px)', fontWeight: 700,
          letterSpacing: '-0.025em', lineHeight: 1.1,
          color: COLOR.ink,
        }}>
          UI surfaces shipped this session
        </h1>
        <p style={{
          margin: '12px 0 0',
          fontSize: 14.5, color: COLOR.inkSoft, lineHeight: 1.55,
          maxWidth: 620,
        }}>
          Every redesigned auth + post-OAuth surface is reachable below with fake data wired so you can inspect the visuals without running through OAuth or signup. Click a tile to open it in the same tab.
        </p>

        <div style={{ marginTop: 40, display: 'flex', flexDirection: 'column', gap: 28 }}>
          {Object.entries(grouped).map(([group, items]) => (
            <section key={group}>
              <div style={{
                fontFamily: FONT.mono,
                fontSize: 10, fontWeight: 700, letterSpacing: '0.22em',
                textTransform: 'uppercase', color: ROLE.eyebrow,
                marginBottom: 12,
              }}>{group}</div>
              <div style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))',
                gap: 12,
              }}>
                {items.map((p) => (
                  <Link
                    key={p.to}
                    to={p.to}
                    style={{
                      textDecoration: 'none',
                      padding: '16px 18px',
                      borderRadius: 12,
                      background: COLOR.surface,
                      border: `1px solid ${COLOR.hairline}`,
                      color: COLOR.ink,
                      transition: '160ms ease',
                      display: 'flex', flexDirection: 'column', gap: 6,
                    }}
                    onMouseEnter={(e) => {
                      e.currentTarget.style.borderColor = ROLE.primaryCta
                      e.currentTarget.style.transform = 'translateY(-1px)'
                    }}
                    onMouseLeave={(e) => {
                      e.currentTarget.style.borderColor = COLOR.hairline
                      e.currentTarget.style.transform = 'translateY(0)'
                    }}
                  >
                    <span style={{
                      fontSize: 14.5, fontWeight: 600,
                      letterSpacing: '-0.005em',
                    }}>{p.title}</span>
                    <span style={{
                      fontSize: 12.5, color: COLOR.inkSoft,
                      lineHeight: 1.45,
                    }}>{p.blurb}</span>
                    <span style={{
                      marginTop: 4,
                      fontFamily: FONT.mono,
                      fontSize: 10, fontWeight: 600, letterSpacing: '0.10em',
                      color: COLOR.inkMute,
                      textTransform: 'uppercase',
                      whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
                    }}>{p.to}</span>
                  </Link>
                ))}
              </div>
            </section>
          ))}
        </div>
      </div>
    </div>
  )
}

export default PreviewIndex
