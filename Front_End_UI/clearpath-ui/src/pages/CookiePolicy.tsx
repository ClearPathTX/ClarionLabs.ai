import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowLeft } from 'lucide-react'
import { CookieConsentBanner } from '../components/CookieConsentBanner'
import { ClarionLockup } from '../components/brand/ClarionWordmark'
import { COLOR, FONT, ROLE } from '../lib/clarion-tokens'

const eyebrowStyle: React.CSSProperties = {
  fontFamily: FONT.mono,
  fontSize: 10.5,
  fontWeight: 700,
  letterSpacing: '0.22em',
  textTransform: 'uppercase',
  color: ROLE.eyebrow,
}

const sectionH2: React.CSSProperties = {
  margin: '0 0 16px',
  fontFamily: FONT.sans,
  fontSize: 22,
  fontWeight: 700,
  letterSpacing: '-0.015em',
  color: COLOR.ink,
}

const cardStyle: React.CSSProperties = {
  background: COLOR.cardBg,
  border: `1px solid ${COLOR.hairline}`,
  borderRadius: 16,
  padding: 22,
}

const tableLabelCell: React.CSSProperties = {
  paddingTop: 8,
  paddingBottom: 8,
  paddingRight: 16,
  color: COLOR.ink,
  fontWeight: 500,
}

const tableBodyCell: React.CSSProperties = {
  paddingTop: 8,
  paddingBottom: 8,
  paddingRight: 16,
  color: COLOR.inkSoft,
}

interface CookieRow {
  cookie: string
  purpose: string
  duration: string
}

interface CookieCategoryProps {
  title: string
  description: string
  rows: CookieRow[]
  alwaysOn?: boolean
}

function CookieCategory({ title, description, rows, alwaysOn }: CookieCategoryProps) {
  return (
    <div style={cardStyle}>
      <div style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: 12,
        marginBottom: 12,
      }}>
        <div style={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: 10,
        }}>
          <span style={{
            width: 7,
            height: 7,
            borderRadius: '50%',
            background: ROLE.indicator,
            boxShadow: `0 0 10px ${ROLE.indicator}`,
            animation: 'auth-pulse 2.4s ease-in-out infinite',
          }} />
          <span style={eyebrowStyle}>{title}</span>
        </div>
        <span style={{
          fontFamily: FONT.mono,
          fontSize: 9.5,
          fontWeight: 700,
          letterSpacing: '0.20em',
          textTransform: 'uppercase',
          color: alwaysOn ? ROLE.indicator : COLOR.inkMute,
          padding: '4px 10px',
          borderRadius: 999,
          background: alwaysOn ? 'var(--accent-soft)' : 'rgba(255,255,255,0.04)',
          border: `1px solid ${alwaysOn ? 'var(--accent-line)' : COLOR.hairline}`,
        }}>
          {alwaysOn ? 'Always on' : 'Requires consent'}
        </span>
      </div>
      <p style={{
        margin: '0 0 14px',
        color: COLOR.inkSoft,
        fontSize: 14,
        lineHeight: 1.55,
      }}>
        {description}
      </p>
      <div style={{ overflowX: 'auto' }}>
        <table style={{
          width: '100%',
          fontSize: 13,
          borderCollapse: 'collapse',
          fontFamily: FONT.sans,
        }}>
          <thead>
            <tr style={{ borderBottom: `1px solid ${COLOR.hairline}` }}>
              <th style={{
                paddingBottom: 10,
                textAlign: 'left',
                fontFamily: FONT.mono,
                fontSize: 9.5,
                fontWeight: 700,
                letterSpacing: '0.20em',
                textTransform: 'uppercase',
                color: COLOR.inkMute,
              }}>Cookie</th>
              <th style={{
                paddingBottom: 10,
                textAlign: 'left',
                fontFamily: FONT.mono,
                fontSize: 9.5,
                fontWeight: 700,
                letterSpacing: '0.20em',
                textTransform: 'uppercase',
                color: COLOR.inkMute,
              }}>Purpose</th>
              <th style={{
                paddingBottom: 10,
                textAlign: 'left',
                fontFamily: FONT.mono,
                fontSize: 9.5,
                fontWeight: 700,
                letterSpacing: '0.20em',
                textTransform: 'uppercase',
                color: COLOR.inkMute,
              }}>Duration</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, idx) => (
              <tr key={row.cookie} style={{
                borderBottom: idx === rows.length - 1 ? 'none' : `1px solid ${COLOR.hairline}`,
              }}>
                <td style={tableLabelCell}>{row.cookie}</td>
                <td style={tableBodyCell}>{row.purpose}</td>
                <td style={tableBodyCell}>{row.duration}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

export const CookiePolicy = () => {
  const navigate = useNavigate()
  const [showManageCookies, setShowManageCookies] = useState(false)

  return (
    <div style={{
      minHeight: '100vh',
      background: COLOR.canvas,
      color: COLOR.ink,
      fontFamily: FONT.sans,
    }}>
      {/* Header */}
      <div style={{
        borderBottom: `1px solid ${COLOR.hairline}`,
        background: 'rgba(13,28,52,0.4)',
        backdropFilter: 'blur(14px)',
        WebkitBackdropFilter: 'blur(14px)',
      }}>
        <div style={{
          maxWidth: 1024,
          margin: '0 auto',
          padding: '18px 24px',
          display: 'flex',
          alignItems: 'center',
          gap: 18,
        }}>
          <button
            onClick={() => navigate(-1)}
            aria-label="Back"
            style={{
              background: 'transparent',
              border: 'none',
              color: COLOR.inkMute,
              cursor: 'pointer',
              padding: 6,
              display: 'inline-flex',
              transition: '160ms ease',
            }}
            onMouseEnter={(e) => { e.currentTarget.style.color = COLOR.ink }}
            onMouseLeave={(e) => { e.currentTarget.style.color = COLOR.inkMute }}
          >
            <ArrowLeft className="w-5 h-5" />
          </button>
          <ClarionLockup markSize={28} wordSize={20} />
        </div>
      </div>

      {/* Content */}
      <div style={{
        maxWidth: 1024,
        margin: '0 auto',
        padding: '56px 24px',
      }}>
        <div style={{ marginBottom: 32 }}>
          <span style={eyebrowStyle}>Cookie policy</span>
          <h1 style={{
            margin: '10px 0 8px',
            fontFamily: FONT.sans,
            fontSize: 44,
            fontWeight: 700,
            letterSpacing: '-0.03em',
            lineHeight: 1.05,
            color: COLOR.ink,
          }}>
            How we use cookies.
          </h1>
          <p style={{
            margin: 0,
            color: COLOR.inkMute,
            fontSize: 13,
            fontFamily: FONT.mono,
            fontWeight: 600,
            letterSpacing: '0.16em',
            textTransform: 'uppercase',
          }}>
            Effective · March 23, 2026
          </p>
        </div>

        <div style={{
          display: 'flex',
          flexDirection: 'column',
          gap: 32,
          color: COLOR.inkSoft,
          fontSize: 15,
          lineHeight: 1.6,
        }}>
          <p style={{ margin: 0 }}>
            ClarionLabs uses cookies and similar technologies on our platform. This policy explains
            what cookies are, how we use them, and how you can manage your preferences.
          </p>

          {/* Section 1 */}
          <section>
            <h2 style={sectionH2}>What are cookies?</h2>
            <p style={{ margin: 0 }}>
              Cookies are small text files stored on your device when you visit a website. They help
              the website remember your preferences and improve your browsing experience. Cookies may
              be set by the website you are visiting (&ldquo;first-party cookies&rdquo;) or by third
              parties (&ldquo;third-party cookies&rdquo;).
            </p>
          </section>

          {/* Section 2 */}
          <section>
            <h2 style={sectionH2}>Types of cookies we use</h2>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
              <CookieCategory
                title="Strictly necessary"
                description="Essential for the platform to function. These cannot be disabled."
                alwaysOn
                rows={[
                  { cookie: 'Auth token', purpose: 'Maintains your login session', duration: '7 days' },
                  { cookie: 'CLEARPATH_STICKY', purpose: 'Server session consistency', duration: 'Session' },
                  { cookie: 'Cookie consent', purpose: 'Stores your cookie preferences', duration: '1 year' },
                ]}
              />
              <CookieCategory
                title="Analytics"
                description="Help us understand how visitors interact with our platform."
                rows={[
                  { cookie: 'Usage analytics', purpose: 'Page views, feature adoption, performance', duration: '30 days' },
                  { cookie: 'Error tracking', purpose: 'Error reports via Sentry', duration: 'Session' },
                ]}
              />
              <CookieCategory
                title="Marketing"
                description="Used to deliver relevant advertising and measure campaign effectiveness."
                rows={[
                  { cookie: 'Meta Pixel', purpose: 'Meta ad conversion tracking', duration: '90 days' },
                  { cookie: 'Google Ads', purpose: 'Google ad conversion tracking', duration: '90 days' },
                ]}
              />
            </div>
          </section>

          {/* Section 3 */}
          <section>
            <h2 style={sectionH2}>Managing your preferences</h2>
            <p style={{ margin: '0 0 16px' }}>
              You can change your cookie preferences at any time by clicking the button below or
              the &ldquo;Manage cookies&rdquo; link in the footer of any page.
            </p>
            <button
              onClick={() => setShowManageCookies(true)}
              style={{
                background: ROLE.primaryCta,
                color: COLOR.inkOnTeal,
                border: 'none',
                borderRadius: 10,
                padding: '12px 18px',
                fontFamily: FONT.sans,
                fontSize: 14,
                fontWeight: 600,
                letterSpacing: '-0.005em',
                cursor: 'pointer',
                transition: '160ms ease',
              }}
              onMouseEnter={(e) => { e.currentTarget.style.filter = 'brightness(1.08)' }}
              onMouseLeave={(e) => { e.currentTarget.style.filter = 'none' }}
            >
              Manage cookie preferences
            </button>
          </section>

          {/* Section 4 */}
          <section>
            <h2 style={sectionH2}>Third-party cookies</h2>
            <p style={{ margin: 0 }}>
              We use services from third-party providers that may set cookies on your device,
              including Sentry (error tracking), Meta/Facebook (advertising measurement), and
              Google (advertising measurement). These providers have their own privacy and cookie
              policies.
            </p>
          </section>

          {/* Section 5 */}
          <section>
            <h2 style={sectionH2}>GDPR &amp; CCPA compliance</h2>
            <p style={{ margin: '0 0 12px' }}>
              <span style={{ color: ROLE.eyebrow, fontWeight: 600 }}>EU/EEA residents (GDPR):</span>{' '}
              We obtain explicit consent before setting analytics or marketing cookies. You have
              the right to withdraw consent at any time.
            </p>
            <p style={{ margin: 0 }}>
              <span style={{ color: ROLE.eyebrow, fontWeight: 600 }}>California residents (CCPA):</span>{' '}
              You have the right to know what personal information is collected via cookies and to
              opt out of the sale of personal information. We do not sell personal information
              collected through cookies.
            </p>
          </section>

          {/* Section 6 */}
          <section>
            <h2 style={sectionH2}>Contact us</h2>
            <p style={{ margin: 0 }}>
              If you have questions about this Cookie Policy, contact us at{' '}
              <a
                href="mailto:privacy@clarionlabs.ai"
                style={{
                  color: ROLE.link,
                  textDecoration: 'none',
                  fontWeight: 600,
                }}
              >
                privacy@clarionlabs.ai
              </a>.
            </p>
          </section>
        </div>

        {/* Footer */}
        <div style={{
          marginTop: 56,
          paddingTop: 24,
          borderTop: `1px solid ${COLOR.hairline}`,
          textAlign: 'center',
          color: COLOR.inkMute,
          fontSize: 12,
          fontFamily: FONT.mono,
          fontWeight: 600,
          letterSpacing: '0.16em',
          textTransform: 'uppercase',
        }}>
          &copy; {new Date().getFullYear()} ClearPath Treatment Solutions
        </div>
      </div>

      {/* Manage Cookies overlay */}
      {showManageCookies && (
        <CookieConsentBanner forceOpen onClose={() => setShowManageCookies(false)} />
      )}
    </div>
  )
}
