import { useState } from 'react'
import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { MarketingLayout } from '../../layouts/MarketingLayout'
import { Btn } from '../../components/auth/AuthPrimitives'

/* ============================================================
 * /company/contact — sales contact + form.
 * ------------------------------------------------------------
 * Phase 1: form composes a pre-filled mailto: to keep the
 * surface honest and avoid spinning up a new public endpoint
 * for a low-volume sales-inquiry path. Phase 2 will wire the
 * form to a real backend submission if/when volume justifies.
 *
 * Real contact details lifted from:
 *   - app/services/email_service.py            (support email)
 *   - app/routes/saas_baa_api.py + privacy.html (business address)
 * ============================================================ */

const SALES_EMAIL = 'sales@clarionlabs.ai'
const SUPPORT_EMAIL = 'support@clarionlabs.ai'
const ADDRESS = '1150 NW 72nd Ave, Tower 1 Ste 455 #16269 · Miami, FL 33126'

export const CompanyContact = () => {
  const { COLOR } = useAuthPalette()

  return (
    <MarketingLayout>
      <section
        style={{
          position: 'relative',
          width: '100%',
          padding: 'clamp(120px, 14vw, 200px) clamp(20px, 4vw, 56px) clamp(96px, 12vw, 180px)',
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
            01 /<br />Contact
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 48, maxWidth: 760 }}>
            <Header />
            <ContactGrid />
            <ContactForm />
          </div>
        </div>
      </section>
    </MarketingLayout>
  )
}

/* ─────────────── Header ─────────────── */
function Header() {
  const { COLOR } = useAuthPalette()
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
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
        Talk to the team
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
        Not ready for a demo?{' '}
        <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
          Talk first.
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
          letterSpacing: '-0.005em',
        }}
      >
        Tell us what you're trying to fix at your facility. We'll write back
        within a business day with a straight answer — even if the answer is
        "Clarion isn't the right fit yet."
      </p>
    </div>
  )
}

/* ─────────────── Contact details ─────────────── */
function ContactGrid() {
  const { COLOR } = useAuthPalette()
  const items = [
    { label: 'Sales',   value: SALES_EMAIL,   href: `mailto:${SALES_EMAIL}` },
    { label: 'Support', value: SUPPORT_EMAIL, href: `mailto:${SUPPORT_EMAIL}` },
    { label: 'Mail',    value: ADDRESS,       href: undefined },
  ]
  return (
    <div
      style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
        gap: 'clamp(16px, 2vw, 32px)',
        paddingTop: 24,
        borderTop: `1px solid ${COLOR.hairline}`,
      }}
    >
      {items.map((it) => (
        <div key={it.label} style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <span
            style={{
              fontFamily: FONT.mono,
              fontSize: 10,
              fontWeight: 700,
              letterSpacing: '0.24em',
              textTransform: 'uppercase',
              color: COLOR.inkMute,
            }}
          >
            {it.label}
          </span>
          {it.href ? (
            <a
              href={it.href}
              style={{
                fontFamily: FONT.sans,
                fontSize: 16,
                fontWeight: 500,
                color: COLOR.ink,
                textDecoration: 'none',
                letterSpacing: '-0.005em',
              }}
            >
              {it.value}
            </a>
          ) : (
            <span
              style={{
                fontFamily: FONT.sans,
                fontSize: 14,
                fontWeight: 500,
                color: COLOR.ink,
                lineHeight: 1.4,
                letterSpacing: '-0.005em',
              }}
            >
              {it.value}
            </span>
          )}
        </div>
      ))}
    </div>
  )
}

/* ─────────────── Contact form (mailto) ─────────────── */
function ContactForm() {
  const { COLOR } = useAuthPalette()
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [facility, setFacility] = useState('')
  const [role, setRole] = useState('')
  const [message, setMessage] = useState('')

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    const subject = `Sales inquiry from ${name || 'website'}`
    const body = [
      `Name: ${name}`,
      `Email: ${email}`,
      `Facility: ${facility}`,
      `Role: ${role}`,
      '',
      message,
    ].join('\n')
    window.location.href =
      `mailto:${SALES_EMAIL}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`
  }

  return (
    <form
      onSubmit={handleSubmit}
      style={{
        display: 'flex',
        flexDirection: 'column',
        gap: 20,
        paddingTop: 24,
        borderTop: `1px solid ${COLOR.hairline}`,
      }}
    >
      <div
        style={{
          fontFamily: FONT.mono,
          fontSize: 10,
          fontWeight: 700,
          letterSpacing: '0.24em',
          textTransform: 'uppercase',
          color: COLOR.inkMute,
        }}
      >
        Or send us a note
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 16 }}>
        <Field label="Your name"    value={name}     onChange={setName}     required />
        <Field label="Email"        value={email}    onChange={setEmail}    type="email" required />
        <Field label="Facility"     value={facility} onChange={setFacility} />
        <Field label="Role / title" value={role}     onChange={setRole} />
      </div>

      <label style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        <span
          style={{
            fontFamily: FONT.mono,
            fontSize: 10,
            fontWeight: 700,
            letterSpacing: '0.22em',
            textTransform: 'uppercase',
            color: COLOR.inkMute,
          }}
        >
          What are you trying to fix?
        </span>
        <textarea
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          rows={5}
          required
          style={{
            background: COLOR.surface,
            border: `1px solid ${COLOR.hairline}`,
            borderRadius: 10,
            padding: '14px 16px',
            fontFamily: FONT.body,
            fontSize: 15,
            lineHeight: 1.5,
            color: COLOR.ink,
            resize: 'vertical',
            outline: 'none',
          }}
          onFocus={(e) => (e.currentTarget.style.borderColor = 'var(--accent)')}
          onBlur={(e) => (e.currentTarget.style.borderColor = COLOR.hairline)}
        />
      </label>

      <div style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap', paddingTop: 8 }}>
        <Btn kind="primary" iconRight="arrow-right" type="submit">
          Send message
        </Btn>
        <span
          style={{
            fontFamily: FONT.mono,
            fontSize: 11,
            fontWeight: 600,
            letterSpacing: '0.18em',
            textTransform: 'uppercase',
            color: COLOR.inkMute,
          }}
        >
          Opens your mail client
        </span>
      </div>
    </form>
  )
}

function Field({
  label,
  value,
  onChange,
  type = 'text',
  required = false,
}: {
  label: string
  value: string
  onChange: (v: string) => void
  type?: string
  required?: boolean
}) {
  const { COLOR } = useAuthPalette()
  return (
    <label style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <span
        style={{
          fontFamily: FONT.mono,
          fontSize: 10,
          fontWeight: 700,
          letterSpacing: '0.22em',
          textTransform: 'uppercase',
          color: COLOR.inkMute,
        }}
      >
        {label}
        {required ? ' *' : ''}
      </span>
      <input
        type={type}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        required={required}
        style={{
          background: COLOR.surface,
          border: `1px solid ${COLOR.hairline}`,
          borderRadius: 10,
          padding: '12px 14px',
          fontFamily: FONT.body,
          fontSize: 15,
          color: COLOR.ink,
          outline: 'none',
        }}
        onFocus={(e) => (e.currentTarget.style.borderColor = 'var(--accent)')}
        onBlur={(e) => (e.currentTarget.style.borderColor = COLOR.hairline)}
      />
    </label>
  )
}

export default CompanyContact
