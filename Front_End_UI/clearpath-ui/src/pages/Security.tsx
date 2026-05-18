import { useNavigate } from 'react-router-dom'
import { FONT, useAuthPalette } from '../lib/clarion-tokens'
import { MarketingLayout } from '../layouts/MarketingLayout'
import { useReveal } from '../components/marketing/useReveal'

/* ============================================================
 * /security — security & compliance posture.
 * ------------------------------------------------------------
 * Composition:
 *   01  PageHero               kicker + headline + lede
 *   02  ComplianceGrid         HIPAA, PHI encryption, audit retention
 *   03  RLSExplainer           how row-level security works at the DB
 *   04  PerTenantML            ML models are per-org, not cross-tenant
 *   05  Documents              links to BAA, Privacy, Terms
 *
 * Hard claims lifted verbatim from:
 *   - app/services/baa_template.py        (AES-256, TLS 1.3, 7-year audit, 60-day breach)
 *   - app/db/session.py                   (RLS activation via SET ROLE app_user)
 *   - app/ml/model_registry.py            (per-org model isolation)
 *   - Front_End_UI/.../public/privacy.html (HIPAA-aligned safeguards)
 *
 * Deliberately omits SOC 2 — no audit report or date exists in the
 * repo, so claiming it would be the kind of unbacked claim this
 * page exists to avoid.
 * ============================================================ */
export const Security = () => {
  return (
    <MarketingLayout>
      <PageHero />
      <ComplianceGrid />
      <RLSExplainer />
      <PerTenantML />
      <Documents />
    </MarketingLayout>
  )
}

/* ─────────────── 01 · Page hero ─────────────── */
function PageHero() {
  const { COLOR } = useAuthPalette()
  return (
    <section
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(120px, 14vw, 200px) clamp(20px, 4vw, 56px) clamp(48px, 6vw, 88px)',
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
          01 /<br />Posture
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 24, maxWidth: 900 }}>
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
            Security & Compliance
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
            HIPAA-aligned{' '}
            <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
              from the database up.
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
            PHI is encrypted at rest and in transit. Tenant isolation is enforced
            by PostgreSQL row-level security, not by application code. ML models
            train on your account alone. Below: how each guarantee is actually
            implemented.
          </p>
        </div>
      </div>
    </section>
  )
}

/* ─────────────── 02 · Compliance grid ─────────────── */
const COMPLIANCE = [
  {
    num: '01',
    title: 'PHI encryption',
    body: 'AES-256 at rest. TLS 1.3 in transit. No customer PHI ever stored in cleartext, on disk or in transit between services.',
    source: 'BAA §3 · Safeguards',
  },
  {
    num: '02',
    title: '7-year audit retention',
    body: 'Every PHI access is logged and retained for at least seven years. Immutable; admins cannot delete or modify entries after write.',
    source: 'BAA §3 · Safeguards',
  },
  {
    num: '03',
    title: '60-day breach notification',
    body: 'If a reportable breach of unsecured PHI occurs, Clarion notifies covered entities without unreasonable delay and no later than 60 days from discovery.',
    source: 'BAA §4 · Breach Notification',
  },
  {
    num: '04',
    title: 'Role-based access',
    body: 'PHI access is gated by RBAC. Every action — view, export, modification — is attributed to a named user, not a service account.',
    source: 'BAA §3 · Safeguards',
  },
  {
    num: '05',
    title: 'Subcontractor flow-down',
    body: 'Any subcontractor handling PHI signs a BAA with at least the same restrictions Clarion has with you. No exceptions.',
    source: 'BAA §5 · Subcontractors',
  },
  {
    num: '06',
    title: 'Return or destruction',
    body: 'On termination Clarion will return or destroy all PHI per the terms of the BAA. If neither is feasible we continue to protect it under the same safeguards.',
    source: 'BAA §7 · Return / Destruction',
  },
]

function ComplianceGrid() {
  const { COLOR } = useAuthPalette()
  const [headRef, headRevealed] = useReveal<HTMLDivElement>()
  return (
    <section
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(96px, 12vw, 180px) clamp(20px, 4vw, 56px)',
        background: COLOR.surface2,
        borderTop: `1px solid ${COLOR.hairline}`,
      }}
    >
      <div
        style={{
          maxWidth: 1280,
          margin: '0 auto',
          display: 'flex',
          flexDirection: 'column',
          gap: 'clamp(48px, 6vw, 88px)',
        }}
      >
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
            02 /<br />HIPAA
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16, maxWidth: 900 }}>
            <h2
              style={{
                margin: 0,
                fontFamily: FONT.display,
                fontSize: 'clamp(32px, 4.6vw, 64px)',
                fontWeight: 700,
                letterSpacing: '-0.03em',
                lineHeight: 1.05,
                color: COLOR.ink,
              }}
            >
              HIPAA, line by line.
            </h2>
            <p
              style={{
                margin: 0,
                fontFamily: FONT.body,
                fontSize: 'clamp(16px, 1.3vw, 19px)',
                lineHeight: 1.55,
                color: COLOR.inkSoft,
                maxWidth: '64ch',
              }}
            >
              Six commitments from the BAA, written plainly. Each cites the
              section of the agreement it comes from.
            </p>
          </div>
        </div>

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))',
            gap: 'clamp(20px, 2vw, 32px)',
          }}
        >
          {COMPLIANCE.map((c) => (
            <ComplianceCard key={c.num} card={c} />
          ))}
        </div>
      </div>
    </section>
  )
}

function ComplianceCard({ card }: { card: (typeof COMPLIANCE)[number] }) {
  const { COLOR } = useAuthPalette()
  const [ref, revealed] = useReveal<HTMLDivElement>()
  return (
    <div
      ref={ref}
      className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        background: COLOR.surface,
        border: `1px solid ${COLOR.hairline}`,
        borderRadius: 14,
        padding: 'clamp(20px, 2vw, 28px)',
        display: 'flex',
        flexDirection: 'column',
        gap: 12,
      }}
    >
      <span
        style={{
          fontFamily: FONT.mono,
          fontSize: 10.5,
          fontWeight: 700,
          letterSpacing: '0.24em',
          color: 'var(--accent)',
        }}
      >
        {card.num}
      </span>
      <div
        style={{
          fontFamily: FONT.sans,
          fontSize: 17,
          fontWeight: 600,
          color: COLOR.ink,
          letterSpacing: '-0.01em',
        }}
      >
        {card.title}
      </div>
      <p
        style={{
          margin: 0,
          fontFamily: FONT.body,
          fontSize: 14,
          lineHeight: 1.55,
          color: COLOR.inkSoft,
        }}
      >
        {card.body}
      </p>
      <span
        style={{
          marginTop: 'auto',
          paddingTop: 12,
          borderTop: `1px solid ${COLOR.hairline}`,
          fontFamily: FONT.mono,
          fontSize: 10,
          fontWeight: 700,
          letterSpacing: '0.22em',
          color: COLOR.inkMute,
          textTransform: 'uppercase',
        }}
      >
        {card.source}
      </span>
    </div>
  )
}

/* ─────────────── 03 · RLS explainer ─────────────── */
function RLSExplainer() {
  const { COLOR } = useAuthPalette()
  const [headRef, headRevealed] = useReveal<HTMLDivElement>()
  return (
    <section
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(96px, 12vw, 180px) clamp(20px, 4vw, 56px)',
      }}
    >
      <div
        style={{
          maxWidth: 1280,
          margin: '0 auto',
          display: 'grid',
          gridTemplateColumns: 'minmax(80px, 120px) 1fr',
          gap: 'clamp(20px, 4vw, 56px)',
          alignItems: 'baseline',
        }}
      >
        <div
          ref={headRef}
          className={`clarion-reveal${headRevealed ? ' is-revealed' : ''}`}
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
          03 /<br />Isolation
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 28, maxWidth: 760 }}>
          <h2
            style={{
              margin: 0,
              fontFamily: FONT.display,
              fontSize: 'clamp(32px, 4.6vw, 64px)',
              fontWeight: 700,
              letterSpacing: '-0.03em',
              lineHeight: 1.05,
              color: COLOR.ink,
            }}
          >
            Tenant isolation, enforced by Postgres.
          </h2>
          <p
            style={{
              margin: 0,
              fontFamily: FONT.body,
              fontSize: 'clamp(16px, 1.4vw, 20px)',
              lineHeight: 1.55,
              color: COLOR.inkSoft,
            }}
          >
            Most multi-tenant SaaS enforces tenant boundaries in application
            code — a layer of <code>WHERE org_id = ?</code> clauses sprinkled
            through the API. Miss one and you have a data leak.
          </p>
          <p
            style={{
              margin: 0,
              fontFamily: FONT.body,
              fontSize: 'clamp(16px, 1.4vw, 20px)',
              lineHeight: 1.55,
              color: COLOR.inkSoft,
            }}
          >
            Clarion enforces isolation at the database. Every connection runs as
            a restricted Postgres role (<code>app_user</code>) under row-level
            security policies. The application can't read another organization's
            rows even if a developer forgot a WHERE clause. The protection is
            structural, not procedural.
          </p>
          <pre
            aria-hidden
            style={{
              margin: 0,
              padding: '20px 24px',
              background: COLOR.surface,
              border: `1px solid ${COLOR.hairline}`,
              borderRadius: 12,
              fontFamily: FONT.mono,
              fontSize: 13,
              lineHeight: 1.6,
              color: COLOR.inkSoft,
              overflow: 'auto',
            }}
          >
            <code>
              {`-- Every request begins by activating the tenant role.
SET ROLE app_user;
SET LOCAL app.org_id = '<caller-org-uuid>';

-- The policy on each PHI table enforces:
CREATE POLICY org_isolation ON leads
  USING (organization_id = current_setting('app.org_id')::uuid);`}
            </code>
          </pre>
          <p
            style={{
              margin: 0,
              fontFamily: FONT.body,
              fontSize: 14,
              color: COLOR.inkMute,
              fontStyle: 'italic',
            }}
          >
            See app/db/session.py for the activation logic.
          </p>
        </div>
      </div>
    </section>
  )
}

/* ─────────────── 04 · Per-tenant ML ─────────────── */
function PerTenantML() {
  const { COLOR } = useAuthPalette()
  const [headRef, headRevealed] = useReveal<HTMLDivElement>()
  return (
    <section
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(96px, 12vw, 180px) clamp(20px, 4vw, 56px)',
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
          gridTemplateColumns: 'minmax(80px, 120px) 1fr',
          gap: 'clamp(20px, 4vw, 56px)',
          alignItems: 'baseline',
        }}
      >
        <div
          ref={headRef}
          className={`clarion-reveal${headRevealed ? ' is-revealed' : ''}`}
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
          04 /<br />ML
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 28, maxWidth: 760 }}>
          <h2
            style={{
              margin: 0,
              fontFamily: FONT.display,
              fontSize: 'clamp(32px, 4.6vw, 64px)',
              fontWeight: 700,
              letterSpacing: '-0.03em',
              lineHeight: 1.05,
              color: COLOR.ink,
            }}
          >
            Models that train on your account, not the industry.
          </h2>
          <p
            style={{
              margin: 0,
              fontFamily: FONT.body,
              fontSize: 'clamp(16px, 1.4vw, 20px)',
              lineHeight: 1.55,
              color: COLOR.inkSoft,
            }}
          >
            Every ML model in Clarion — anomaly detection, conversion-likelihood
            scoring, call-outcome classification — is trained per organization.
            Your data is not used to train models for other tenants. Their data
            doesn't influence the predictions you see.
          </p>
          <p
            style={{
              margin: 0,
              fontFamily: FONT.body,
              fontSize: 'clamp(16px, 1.4vw, 20px)',
              lineHeight: 1.55,
              color: COLOR.inkSoft,
            }}
          >
            The model registry stores artefacts keyed by{' '}
            <code>organization_id</code> and the feedback-driven training loop
            filters every batch by tenant before it ever reaches a training
            step. This isn't policy — it's how the code is written.
          </p>
        </div>
      </div>
    </section>
  )
}

/* ─────────────── 05 · Documents ─────────────── */
const DOCS = [
  { label: 'Business Associate Agreement', sub: 'Template v1.0 — counsel review pending', to: '/legal/baa' },
  { label: 'Privacy Policy', sub: 'Last updated March 2026', to: '/privacy' },
  { label: 'Cookie Policy', sub: 'How we use cookies', to: '/cookie-policy' },
]

function Documents() {
  const { COLOR } = useAuthPalette()
  const navigate = useNavigate()
  const [headRef, headRevealed] = useReveal<HTMLDivElement>()
  return (
    <section
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(96px, 12vw, 180px) clamp(20px, 4vw, 56px)',
      }}
    >
      <div
        style={{
          maxWidth: 1280,
          margin: '0 auto',
          display: 'flex',
          flexDirection: 'column',
          gap: 'clamp(40px, 5vw, 64px)',
        }}
      >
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
            05 /<br />Documents
          </div>
          <h2
            style={{
              margin: 0,
              fontFamily: FONT.display,
              fontSize: 'clamp(32px, 4.6vw, 64px)',
              fontWeight: 700,
              letterSpacing: '-0.03em',
              lineHeight: 1.05,
              color: COLOR.ink,
            }}
          >
            Read the paperwork.
          </h2>
        </div>

        <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 0 }}>
          {DOCS.map((d) => (
            <li
              key={d.label}
              style={{
                borderTop: `1px solid ${COLOR.hairline}`,
              }}
            >
              <button
                type="button"
                onClick={() => navigate(d.to)}
                style={{
                  display: 'grid',
                  gridTemplateColumns: '1fr auto',
                  alignItems: 'center',
                  gap: 24,
                  width: '100%',
                  padding: '24px 0',
                  background: 'transparent',
                  border: 'none',
                  textAlign: 'left',
                  cursor: 'pointer',
                  color: COLOR.ink,
                  transition: 'color 160ms ease',
                }}
                onMouseEnter={(e) => {
                  ;(e.currentTarget as HTMLButtonElement).style.color = 'var(--accent)'
                }}
                onMouseLeave={(e) => {
                  ;(e.currentTarget as HTMLButtonElement).style.color = COLOR.ink
                }}
              >
                <div>
                  <div
                    style={{
                      fontFamily: FONT.display,
                      fontSize: 'clamp(20px, 2vw, 28px)',
                      fontWeight: 600,
                      letterSpacing: '-0.015em',
                    }}
                  >
                    {d.label}
                  </div>
                  <div
                    style={{
                      marginTop: 4,
                      fontFamily: FONT.mono,
                      fontSize: 11,
                      fontWeight: 600,
                      letterSpacing: '0.18em',
                      textTransform: 'uppercase',
                      color: COLOR.inkMute,
                    }}
                  >
                    {d.sub}
                  </div>
                </div>
                <span
                  style={{
                    fontFamily: FONT.mono,
                    fontSize: 14,
                    color: COLOR.inkMute,
                  }}
                >
                  →
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    </section>
  )
}

export default Security
