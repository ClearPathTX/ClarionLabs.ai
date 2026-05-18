import { useNavigate } from 'react-router-dom'
import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { MarketingLayout } from '../../layouts/MarketingLayout'
import { Btn } from '../../components/auth/AuthPrimitives'

/* ============================================================
 * /legal/baa — public-facing BAA viewer.
 * ------------------------------------------------------------
 * Mirrors the v1.0 template authored in
 * app/services/baa_template.py. Kept in sync manually — the
 * version label below must match BAA_TEMPLATE_V1.version. The
 * binding click-through version lives in the in-product flow at
 * Settings → BAA (Customer side); this page is for prospects who
 * want to read the paperwork before signing up.
 *
 * Counsel-review notice is surfaced verbatim from the source.
 * ============================================================ */

const VERSION = '1.0'
const EFFECTIVE_LABEL = 'On execution'
const COUNSEL_NOTICE =
  'This is a starter HIPAA BAA template. Review with your counsel before binding production use.'

interface Section {
  heading: string
  body: string
}

const SECTIONS: Section[] = [
  {
    heading: '1. Definitions',
    body:
      'Terms used but not otherwise defined in this Business Associate Agreement ("BAA") have the meaning given to them in the HIPAA Privacy, Security, Breach Notification, and Enforcement Rules at 45 CFR Parts 160 and 164. "Covered Entity" and "Business Associate" have the meanings given in 45 CFR § 160.103. "Protected Health Information" ("PHI") has the meaning given in 45 CFR § 160.103, limited to PHI that Business Associate creates, receives, maintains, or transmits on behalf of Customer in connection with the Services.',
  },
  {
    heading: '2. Permitted Uses and Disclosures of PHI',
    body:
      'Business Associate may use or disclose PHI only as necessary to perform the Services described in the underlying agreement between the parties, as Required by Law, or for the proper management and administration of Business Associate. Business Associate will not use or disclose PHI in a manner that would violate Subpart E of 45 CFR Part 164 if done by Customer, except as expressly permitted under this BAA. Business Associate may de-identify PHI in accordance with 45 CFR § 164.514(a)-(c) and use the resulting de-identified data for service improvement and analytics.',
  },
  {
    heading: '3. Safeguards',
    body:
      'Business Associate will implement administrative, physical, and technical safeguards that reasonably and appropriately protect the confidentiality, integrity, and availability of PHI as required by Subpart C of 45 CFR Part 164 (the Security Rule). These safeguards include, at minimum: encryption of PHI at rest (AES-256) and in transit (TLS 1.3); role-based access controls with least-privilege defaults; immutable audit logging retained for at least seven (7) years; workforce training; and documented incident response procedures. The current technical posture is published on the Settings → BAA page within the Services.',
  },
  {
    heading: '4. Breach Notification',
    body:
      'Following discovery of a Breach of Unsecured PHI, Business Associate will notify Customer without unreasonable delay and in no event later than sixty (60) calendar days after discovery, in accordance with 45 CFR § 164.410. Notice will include, to the extent known: the identification of each individual whose Unsecured PHI was, or is reasonably believed to have been, accessed, acquired, used, or disclosed; a description of the nature and timing of the Breach; the types of Unsecured PHI involved; the steps individuals should take to protect themselves; and the steps Business Associate is taking to investigate, mitigate, and prevent recurrence.',
  },
  {
    heading: '5. Subcontractor Flow-Down',
    body:
      'Business Associate will enter into a written agreement with each Subcontractor that creates, receives, maintains, or transmits PHI on behalf of Business Associate, requiring the Subcontractor to agree to substantially the same restrictions and conditions that apply to Business Associate under this BAA. The current list of Subcontractors ("Sub-processors") is published on the Settings → BAA page and is updated with thirty (30) days\' advance notice of any material change.',
  },
  {
    heading: '6. Access, Amendment, and Accounting',
    body:
      'To the extent Business Associate maintains PHI in a Designated Record Set, Business Associate will: (a) provide access to such PHI in the time and manner designated by Customer to enable Customer to meet its obligations under 45 CFR § 164.524; (b) make amendments to PHI as directed by Customer pursuant to 45 CFR § 164.526; and (c) document and make available the information required for Customer to provide an accounting of disclosures under 45 CFR § 164.528.',
  },
  {
    heading: '7. Term and Termination',
    body:
      'This BAA is effective on the date of acceptance recorded by the Services and continues until the underlying services agreement terminates, at which point this BAA terminates automatically. Either party may terminate this BAA for cause upon written notice if the other party has materially breached its obligations and fails to cure the breach within thirty (30) days of receiving notice. Customer may terminate the underlying services agreement immediately if Business Associate\'s material breach is not curable.',
  },
  {
    heading: '8. Return or Destruction of PHI',
    body:
      'Upon termination of this BAA, Business Associate will, if feasible, return or destroy all PHI received from Customer, or created or received by Business Associate on behalf of Customer, and retain no copies. If return or destruction is infeasible (for example, where PHI exists in immutable backups), Business Associate will extend the protections of this BAA to the retained PHI and limit further use and disclosure to the purposes that make return or destruction infeasible, for as long as such PHI is maintained.',
  },
  {
    heading: '9. Indemnification',
    body:
      'Each party will indemnify, defend, and hold the other harmless from and against any third-party claims, liabilities, damages, and reasonable costs (including attorneys\' fees) arising out of or relating to that party\'s breach of this BAA or violation of HIPAA, to the extent caused by that party\'s negligent or willful acts or omissions. The aggregate liability of each party under this BAA is subject to any limitation of liability set forth in the underlying services agreement, except that nothing in this BAA limits a party\'s liability for indemnification of third-party claims arising from a HIPAA Breach.',
  },
  {
    heading: '10. Amendments and Governing Law',
    body:
      'The parties will amend this BAA from time to time as necessary to comply with changes in HIPAA or other applicable law. Business Associate may publish updated versions of this BAA through the Services with thirty (30) days\' advance notice; continued use of the Services after the notice period constitutes acceptance of the updated version. This BAA is governed by the laws of the State of Texas, without regard to its conflicts-of-law principles, and venue lies exclusively in the state or federal courts located in Travis County, Texas.',
  },
]

const slugify = (heading: string) =>
  heading.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')

export const LegalBAA = () => {
  return (
    <MarketingLayout>
      <PageHero />
      <SectionsList />
      <ClosingNote />
    </MarketingLayout>
  )
}

/* ─────────────── Hero ─────────────── */
function PageHero() {
  const { COLOR } = useAuthPalette()
  const navigate = useNavigate()
  return (
    <section
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(120px, 14vw, 200px) clamp(20px, 4vw, 56px) clamp(48px, 6vw, 88px)',
        overflow: 'hidden',
      }}
    >
      <div className="clarion-aurora" aria-hidden style={{ opacity: 0.45 }} />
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
          01 /<br />Legal
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 28, maxWidth: 900 }}>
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
            Business Associate Agreement · v{VERSION}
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
            The BAA,{' '}
            <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
              before you sign.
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
            Read the full agreement Clarion offers as a Business Associate to
            our customers. The binding version is presented in-product at
            Settings → BAA; this page is for legal teams and operators who
            want to read it before creating an account.
          </p>
          <div
            style={{
              padding: '16px 20px',
              background: COLOR.surface,
              border: `1px solid ${COLOR.hairline}`,
              borderRadius: 10,
              fontFamily: FONT.mono,
              fontSize: 11,
              fontWeight: 700,
              letterSpacing: '0.16em',
              textTransform: 'uppercase',
              color: COLOR.inkMute,
              lineHeight: 1.55,
              maxWidth: 720,
            }}
          >
            <span style={{ color: 'var(--accent)' }}>Counsel review</span> ·{' '}
            {COUNSEL_NOTICE}
          </div>
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 14,
              flexWrap: 'wrap',
              fontFamily: FONT.mono,
              fontSize: 10.5,
              fontWeight: 600,
              letterSpacing: '0.22em',
              textTransform: 'uppercase',
              color: COLOR.inkMute,
              paddingTop: 8,
            }}
          >
            <span>Version · {VERSION}</span>
            <span style={{ opacity: 0.4 }}>/</span>
            <span>Effective · {EFFECTIVE_LABEL}</span>
            <span style={{ opacity: 0.4 }}>/</span>
            <span>{SECTIONS.length} sections</span>
          </div>
          <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'center', paddingTop: 8 }}>
            <Btn kind="primary" iconRight="arrow-right" onClick={() => navigate('/company/contact')}>
              Request the binding version
            </Btn>
            <button
              type="button"
              onClick={() => navigate('/security')}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 8,
                background: 'transparent',
                border: 'none',
                padding: '12px 4px',
                fontFamily: FONT.sans,
                fontSize: 14,
                fontWeight: 600,
                color: COLOR.ink,
                cursor: 'pointer',
                letterSpacing: '-0.005em',
              }}
            >
              See the security posture →
            </button>
          </div>
        </div>
      </div>
    </section>
  )
}

/* ─────────────── Sections list ─────────────── */
function SectionsList() {
  const { COLOR } = useAuthPalette()
  return (
    <section
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(48px, 6vw, 96px) clamp(20px, 4vw, 56px) clamp(96px, 12vw, 180px)',
        background: COLOR.surface2,
        borderTop: `1px solid ${COLOR.hairline}`,
        borderBottom: `1px solid ${COLOR.hairline}`,
      }}
    >
      <div
        style={{
          maxWidth: 1280,
          margin: '0 auto',
          display: 'grid',
          gridTemplateColumns: 'minmax(220px, 280px) minmax(0, 1fr)',
          gap: 'clamp(32px, 4vw, 64px)',
          alignItems: 'start',
        }}
      >
        {/* Sticky TOC */}
        <aside style={{ position: 'sticky', top: 96, alignSelf: 'start' }}>
          <div
            style={{
              fontFamily: FONT.mono,
              fontSize: 10,
              fontWeight: 700,
              letterSpacing: '0.26em',
              textTransform: 'uppercase',
              color: COLOR.inkMute,
              marginBottom: 18,
            }}
          >
            Contents
          </div>
          <ol style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 10 }}>
            {SECTIONS.map((s) => (
              <li key={s.heading}>
                <a
                  href={`#${slugify(s.heading)}`}
                  style={{
                    fontFamily: FONT.sans,
                    fontSize: 13,
                    color: COLOR.inkSoft,
                    textDecoration: 'none',
                    display: 'block',
                    transition: 'color 160ms ease',
                  }}
                  onMouseEnter={(e) => ((e.currentTarget as HTMLAnchorElement).style.color = COLOR.ink)}
                  onMouseLeave={(e) => ((e.currentTarget as HTMLAnchorElement).style.color = COLOR.inkSoft)}
                >
                  {s.heading}
                </a>
              </li>
            ))}
          </ol>
        </aside>

        {/* Sections */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 0 }}>
          {SECTIONS.map((s) => (
            <article
              key={s.heading}
              id={slugify(s.heading)}
              style={{
                padding: '32px 0',
                borderTop: `1px solid ${COLOR.hairline}`,
                scrollMarginTop: 96,
              }}
            >
              <h3
                style={{
                  margin: 0,
                  marginBottom: 14,
                  fontFamily: FONT.display,
                  fontSize: 'clamp(22px, 2.2vw, 30px)',
                  fontWeight: 600,
                  letterSpacing: '-0.015em',
                  color: COLOR.ink,
                }}
              >
                {s.heading}
              </h3>
              <p
                style={{
                  margin: 0,
                  fontFamily: FONT.body,
                  fontSize: 15.5,
                  lineHeight: 1.7,
                  color: COLOR.inkSoft,
                  maxWidth: '70ch',
                }}
              >
                {s.body}
              </p>
            </article>
          ))}
        </div>
      </div>
    </section>
  )
}

/* ─────────────── Closing note ─────────────── */
function ClosingNote() {
  const { COLOR } = useAuthPalette()
  return (
    <section
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(64px, 8vw, 128px) clamp(20px, 4vw, 56px)',
      }}
    >
      <div
        style={{
          maxWidth: 900,
          margin: '0 auto',
          fontFamily: FONT.body,
          fontSize: 14,
          lineHeight: 1.6,
          color: COLOR.inkMute,
          fontStyle: 'italic',
        }}
      >
        This page reproduces the text of the BAA template authored at
        <code style={{ fontFamily: FONT.mono, fontSize: 12, color: COLOR.inkSoft, padding: '0 6px' }}>
          app/services/baa_template.py
        </code>
        — the same source the in-product Settings → BAA click-through reads
        from. The version label, effective-date treatment, and section count
        are kept in lock-step; any change to the template will bump the
        version and be reflected here.
      </div>
    </section>
  )
}

export default LegalBAA
