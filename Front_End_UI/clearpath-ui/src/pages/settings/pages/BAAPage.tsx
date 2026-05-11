import { PageBar } from '../SettingsShell'
import { Icon, type IconName } from '../Icon'

interface Posture { label: string; value: string; icon: IconName }
const POSTURE: Posture[] = [
  { label: 'Encryption at rest', value: 'AES-256 (AWS KMS)', icon: 'shield' },
  { label: 'Encryption in transit', value: 'TLS 1.3 · mTLS for internal', icon: 'shield' },
  { label: 'PHI storage region', value: 'us-east-1 only · no replication', icon: 'settings' },
  { label: 'Audit log retention', value: '7 years · immutable', icon: 'activity' },
  { label: 'Access controls', value: 'RBAC + SCIM enforced', icon: 'user_group' },
  { label: 'Breach notification SLA', value: '24h · primary & secondary contacts', icon: 'alert' },
  { label: 'Sub-processor disclosures', value: '6 listed · last reviewed Apr 2026', icon: 'eye' },
  { label: 'Penetration test', value: 'Q1 2026 · NCC Group · clean', icon: 'check' },
]

const TIMELINE = [
  { date: 'Mar 30, 2026', who: 'Workspace Owner', email: 'owner@example.com', what: 'Counter-signed BAA v2.3', kind: 'sign' as const },
  { date: 'Mar 28, 2026', who: 'Clarion Counsel', email: 'legal@clarionlabs.io', what: 'BAA v2.3 issued', kind: 'issue' as const },
  { date: 'Feb 14, 2026', who: 'Workspace Owner', email: 'owner@example.com', what: 'Sub-processor: Resend added', kind: 'addendum' as const },
  { date: 'Jan 02, 2026', who: 'Compliance Bot', email: 'compliance@clarionlabs.io', what: 'Annual posture review · passed', kind: 'review' as const },
]

const SUBS = [
  { name: 'Amazon Web Services',  use: 'Compute, storage, KMS (us-east-1)',     region: 'US', baa: true },
  { name: 'Anthropic',            use: 'LLM inference (zero-retention)',         region: 'US', baa: true },
  { name: 'Datadog',              use: 'Application performance monitoring',    region: 'US', baa: false },
  { name: 'Resend',               use: 'Transactional email · alerts only',     region: 'US', baa: true },
  { name: 'Stripe',               use: 'Billing & subscription · no PHI',       region: 'US', baa: false },
  { name: 'Cloudflare',           use: 'Edge security, WAF · TLS termination',  region: 'Global', baa: true },
]

export function BAAPage() {
  return (
    <>
      <PageBar
        eyebrow="08 · Compliance"
        title="BAA"
        tag="Business Associate Agreement, HIPAA posture, and audit trail."
        preview
        right={
          <>
            <button className="btn btn-secondary btn-sm" disabled>
              <Icon name="download" size={14} /> Download BAA
            </button>
          </>
        }
      />

      {/* HERO */}
      <div className="baa-hero">
        <svg viewBox="0 0 120 140" width={100} height={120} aria-hidden="true">
          <defs>
            <linearGradient id="baaShield" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="var(--accent)" />
              <stop offset="100%" stopColor="var(--accent-2)" />
            </linearGradient>
          </defs>
          <path d="M60 8 L 108 28 L 108 70 Q 108 110 60 132 Q 12 110 12 70 L 12 28 Z" fill="url(#baaShield)" opacity={0.16} />
          <path d="M60 8 L 108 28 L 108 70 Q 108 110 60 132 Q 12 110 12 70 L 12 28 Z" fill="none" stroke="url(#baaShield)" strokeWidth={2.5} />
          <path d="M44 70 L 56 82 L 80 56" stroke="var(--accent)" strokeWidth={4} fill="none" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        <div className="baa-hero-body">
          <div className="baa-hero-eye">
            <span className="baa-hero-eye-dot" /> HIPAA · Fully covered
          </div>
          <h2 className="baa-hero-title">
            Business Associate Agreement<span className="dot">.</span> v2.3
          </h2>
          <p className="baa-hero-tag">
            Executed with Clarion Labs. Effective dates and signatories are shown below.
          </p>
          <div className="baa-hero-meta">
            <div className="baa-hero-meta-cell">
              <div className="baa-hero-meta-eye">Effective</div>
              <div className="baa-hero-meta-val">Mar 30, 2026</div>
            </div>
            <div className="baa-hero-meta-cell">
              <div className="baa-hero-meta-eye">Next review</div>
              <div className="baa-hero-meta-val">Mar 30, 2027</div>
            </div>
            <div className="baa-hero-meta-cell">
              <div className="baa-hero-meta-eye">Version</div>
              <div className="baa-hero-meta-val">v2.3</div>
            </div>
            <div className="baa-hero-meta-cell">
              <div className="baa-hero-meta-eye">SOC 2</div>
              <div className="baa-hero-meta-val">Type II · current</div>
            </div>
          </div>
        </div>
      </div>

      {/* Signatories */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon"><Icon name="user" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">C.1 · Signatories</div>
            <h3 className="card-title">Authorized parties</h3>
            <p className="card-sub">Counter-signed by both organizations. Notify Clarion legal to update authorized signers.</p>
          </div>
        </div>
        <div className="baa-sigs">
          <div className="baa-sig">
            <div className="baa-sig-eye">Covered Entity</div>
            <div className="baa-sig-name">Your Workspace</div>
            <div className="baa-sig-meta">Owner</div>
            <div className="baa-sig-mail">owner@example.com</div>
            <div className="baa-sig-script">Workspace Owner</div>
            <div className="baa-sig-date">Signed Mar 30, 2026</div>
          </div>
          <div className="baa-sig-link">
            <svg viewBox="0 0 80 24" width={80} height={24} aria-hidden="true">
              <path d="M0 12 L 80 12" stroke="var(--hairline)" strokeWidth={1.5} strokeDasharray="3 3" />
              <circle cx={40} cy={12} r={7} fill="var(--accent-soft)" stroke="var(--accent)" strokeWidth={1.5} />
            </svg>
            <div style={{ fontFamily: 'var(--f-mono)', fontSize: 9, fontWeight: 700, letterSpacing: '0.18em', color: 'var(--accent)', textTransform: 'uppercase', marginTop: 6 }}>
              Counter-signed
            </div>
          </div>
          <div className="baa-sig">
            <div className="baa-sig-eye">Business Associate</div>
            <div className="baa-sig-name">Clarion Labs Inc.</div>
            <div className="baa-sig-meta">General Counsel</div>
            <div className="baa-sig-mail">legal@clarionlabs.io</div>
            <div className="baa-sig-script">Clarion Counsel</div>
            <div className="baa-sig-date">Signed Mar 28, 2026</div>
          </div>
        </div>
      </div>

      {/* Posture */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon"><Icon name="shield" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">C.2 · Posture</div>
            <h3 className="card-title">Security &amp; privacy controls</h3>
            <p className="card-sub">The technical &amp; organizational safeguards that back the BAA.</p>
          </div>
          <div className="card-aside">
            <div style={{ fontFamily: 'var(--f-mono)', fontSize: 10.5, letterSpacing: '0.2em', textTransform: 'uppercase', fontWeight: 700, color: 'var(--accent)' }}>
              {POSTURE.length} / {POSTURE.length} controls passing
            </div>
          </div>
        </div>
        <div className="baa-posture">
          {POSTURE.map((p) => (
            <div key={p.label} className="baa-posture-cell">
              <div className="baa-posture-icon"><Icon name={p.icon} size={16} /></div>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div className="baa-posture-label">{p.label}</div>
                <div className="baa-posture-val">{p.value}</div>
              </div>
              <span className="baa-posture-check"><Icon name="check" size={12} /></span>
            </div>
          ))}
        </div>
      </div>

      {/* Timeline */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon"><Icon name="activity" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">C.3 · Chain of custody</div>
            <h3 className="card-title">Document history</h3>
            <p className="card-sub">Every change to the BAA, addenda, sub-processor list, and posture review.</p>
          </div>
        </div>
        <div>
          {TIMELINE.map((l, i) => (
            <div key={i} className="baa-timeline-row">
              <div style={{ paddingTop: 2 }}>
                <div className="baa-timeline-date-d">{l.date.split(',')[0]}</div>
                <div className="baa-timeline-date-y">{l.date.split(',')[1]}</div>
              </div>
              <div className="baa-timeline-spine">
                <div className={`baa-timeline-dot ${l.kind}`} />
                {i < TIMELINE.length - 1 && <div className="baa-timeline-line" />}
              </div>
              <div>
                <div className="baa-timeline-what">{l.what}</div>
                <div className="baa-timeline-who">
                  {l.who} · <span style={{ fontFamily: 'var(--f-mono)', fontSize: 11 }}>{l.email}</span>
                </div>
              </div>
              <div>
                <button className="btn btn-ghost btn-sm" disabled>
                  View<Icon name="chevron_r" size={12} />
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Sub-processors */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon warm"><Icon name="user_group" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">C.4 · Sub-processors</div>
            <h3 className="card-title">Disclosed third parties</h3>
            <p className="card-sub">Vendors that may process PHI on behalf of Clarion. You're notified 30 days before any change.</p>
          </div>
        </div>
        <div>
          {SUBS.map((s) => (
            <div key={s.name} className="baa-sub">
              <div className="baa-sub-icon"><Icon name="settings" size={14} /></div>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div className="baa-sub-name">{s.name}</div>
                <div className="baa-sub-use">{s.use}</div>
              </div>
              <span className="baa-sub-region">{s.region}</span>
              <span className={`badge ${s.baa ? 'badge-ok' : 'badge-mute'}`}>
                {s.baa ? <><span className="dot" />BAA</> : 'No PHI'}
              </span>
            </div>
          ))}
        </div>
      </div>
    </>
  )
}
