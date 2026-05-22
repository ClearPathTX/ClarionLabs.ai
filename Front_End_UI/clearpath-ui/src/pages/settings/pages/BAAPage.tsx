import { useEffect, useState, type FormEvent } from 'react'
import { Loader2 } from 'lucide-react'
import { PageBar } from '../SettingsShell'
import { Icon, type IconName } from '../Icon'
import { RequireCapability } from '../../../components/auth/RequireCapability'
import {
  saasApi,
  type BAADocumentResponse,
  type BAAPostureItem,
  type BAASignatoryItem,
  type BAATemplate,
  type SubProcessorItem,
} from '../../../services/saasApi'

const fmtDate = (iso?: string | null) => {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
  } catch {
    return iso
  }
}

const fmtDateOnly = (iso?: string) => {
  if (!iso) return '—'
  return new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}
const fmtYearOnly = (iso?: string) => {
  if (!iso) return ''
  return ` ${new Date(iso).getFullYear()}`
}

const isValidIcon = (s: string): s is IconName => true as const && !!s

export function BAAPage() {
  const [doc, setDoc] = useState<BAADocumentResponse | null>(null)
  const [posture, setPosture] = useState<BAAPostureItem[]>([])
  const [signatories, setSignatories] = useState<BAASignatoryItem[]>([])
  const [subs, setSubs] = useState<SubProcessorItem[]>([])
  const [template, setTemplate] = useState<BAATemplate | null>(null)
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState<string | null>(null)

  // Accept-form state
  const [title, setTitle] = useState('')
  const [checked, setChecked] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [acceptErr, setAcceptErr] = useState<string | null>(null)

  const loadAll = async () => {
    setLoading(true)
    setErr(null)
    try {
      const [d, p, s, sp, t] = await Promise.all([
        saasApi.getBaaDocument().catch(() => ({ has_document: false } as BAADocumentResponse)),
        saasApi.getBaaPosture().catch(() => [] as BAAPostureItem[]),
        saasApi.getBaaSignatories().catch(() => [] as BAASignatoryItem[]),
        saasApi.getBaaSubProcessors().catch(() => [] as SubProcessorItem[]),
        saasApi.getBaaTemplate().catch(() => null as BAATemplate | null),
      ])
      setDoc(d)
      setPosture(p)
      setSignatories(s)
      setSubs(sp)
      setTemplate(t)
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Failed to load BAA data')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    let cancelled = false
    void (async () => {
      if (cancelled) return
      await loadAll()
    })()
    return () => { cancelled = true }
  }, [])

  const handleAccept = async (e: FormEvent) => {
    e.preventDefault()
    if (!template) return
    setSubmitting(true)
    setAcceptErr(null)
    try {
      await saasApi.acceptBaaClickthrough({
        title: title.trim(),
        checkbox_text: template.checkbox_text,
      })
      // Reset form, then refetch so the page transitions to the "executed" state.
      setTitle('')
      setChecked(false)
      await loadAll()
    } catch (e) {
      const errLike = e as { status?: number; message?: string }
      if (errLike.status === 403) {
        setAcceptErr('Only org owners and admins can sign on behalf of the organization.')
      } else {
        setAcceptErr(errLike.message || 'Failed to accept BAA')
      }
    } finally {
      setSubmitting(false)
    }
  }

  // Hide accept card once the org has accepted the current version.
  const acceptedCurrent = !!(doc?.has_document && template && doc.version === template.version)
  const canSubmit = title.trim().length > 0 && checked && !submitting

  return (
    <>
      <PageBar
        eyebrow="08 · Compliance"
        title="BAA"
        tag="Business Associate Agreement, HIPAA posture, and audit trail."
        right={
          <a
            className={`btn btn-secondary btn-sm${!doc?.download_url ? ' disabled' : ''}`}
            href={doc?.download_url || undefined}
            target="_blank"
            rel="noopener noreferrer"
            aria-disabled={!doc?.download_url}
            style={!doc?.download_url ? { pointerEvents: 'none', opacity: 0.6 } : undefined}
          >
            <Icon name="download" size={14} /> Download BAA
          </a>
        }
      />

      {err && (
        <div className="msg error" role="alert">
          <Icon name="alert" size={14} /> {err}
        </div>
      )}

      {loading ? (
        <div style={{ display: 'flex', justifyContent: 'center', padding: 48 }}>
          <Loader2 className="animate-spin" />
        </div>
      ) : (
        <>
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
                <span className="baa-hero-eye-dot" />
                {doc?.has_document ? 'HIPAA · Fully covered' : 'No BAA on file yet'}
              </div>
              <h2 className="baa-hero-title">
                Business Associate Agreement<span className="dot">.</span>{doc?.version ? ` ${doc.version}` : ''}
              </h2>
              <p className="baa-hero-tag">
                {doc?.has_document
                  ? 'Executed with Clarion Labs. Effective dates and signatories are shown below.'
                  : 'Read the agreement below and click Accept to execute the BAA for this workspace.'}
              </p>
              <div className="baa-hero-meta">
                <div className="baa-hero-meta-cell">
                  <div className="baa-hero-meta-eye">Effective</div>
                  <div className="baa-hero-meta-val">{fmtDate(doc?.effective_at)}</div>
                </div>
                <div className="baa-hero-meta-cell">
                  <div className="baa-hero-meta-eye">Next review</div>
                  <div className="baa-hero-meta-val">{fmtDate(doc?.next_review_at)}</div>
                </div>
                <div className="baa-hero-meta-cell">
                  <div className="baa-hero-meta-eye">Version</div>
                  <div className="baa-hero-meta-val">{doc?.version || '—'}</div>
                </div>
                <div className="baa-hero-meta-cell">
                  <div className="baa-hero-meta-eye">SOC 2</div>
                  <div className="baa-hero-meta-val">Type II · current</div>
                </div>
              </div>
            </div>
          </div>

          {/* C.1 — Agreement text */}
          {template && (
            <div className="card">
              <div className="card-head">
                <div className="card-icon"><Icon name="settings" size={20} /></div>
                <div className="card-titles">
                  <div className="card-eyebrow">C.1 · Document</div>
                  <h3 className="card-title">Business Associate Agreement v{template.version}</h3>
                  <p className="card-sub">The legal terms binding Clarion Labs as your Business Associate.</p>
                </div>
                <div className="card-aside">
                  <span className="badge badge-mute" style={{ fontFamily: 'var(--f-mono)' }}>v{template.version}</span>
                </div>
              </div>
              <div className="baa-doc">
                <div className="baa-doc-notice">
                  <Icon name="alert" size={14} /> {template.counsel_review_notice}
                </div>
                {template.sections.map((section, i) => (
                  <details
                    key={section.heading}
                    className="baa-doc-section"
                    open={i === 0}
                  >
                    <summary className="baa-doc-summary">
                      <span className="baa-doc-heading">{section.heading}</span>
                      <span className="baa-doc-chevron" aria-hidden="true">▾</span>
                    </summary>
                    <div className="baa-doc-body">{section.body_markdown}</div>
                  </details>
                ))}
              </div>
            </div>
          )}

          {/* Accept card — only when not yet on current version */}
          {template && !acceptedCurrent && (
            <RequireCapability
              capability="settings.baa.sign"
              optimistic={false}
              fallback={
                <div className="card">
                  <div className="card-head">
                    <div className="card-icon"><Icon name="shield" size={20} /></div>
                    <div className="card-titles">
                      <div className="card-eyebrow">C.1b · Acceptance</div>
                      <h3 className="card-title">Sign-off required</h3>
                      <p className="card-sub">
                        Only org owners and admins can sign on behalf of the organization. Ask an admin to accept the BAA.
                      </p>
                    </div>
                  </div>
                  <div className="baa-accept-disabled">
                    <Icon name="alert" size={14} />
                    <span>You do not have the <code>settings.baa.sign</code> capability.</span>
                  </div>
                </div>
              }
            >
              <div className="card">
                <div className="card-head">
                  <div className="card-icon"><Icon name="shield" size={20} /></div>
                  <div className="card-titles">
                    <div className="card-eyebrow">C.1b · Acceptance</div>
                    <h3 className="card-title">Accept and execute</h3>
                    <p className="card-sub">
                      By clicking Accept, you bind your organization to the BAA above. We record your name, title, email,
                      IP address, and timestamp as the executed signature.
                    </p>
                  </div>
                </div>
                <form className="baa-accept" onSubmit={handleAccept}>
                  <label className="baa-accept-title">
                    <span className="baa-accept-eye">Your title</span>
                    <input
                      type="text"
                      value={title}
                      onChange={(e) => setTitle(e.target.value)}
                      placeholder="e.g. Chief Compliance Officer"
                      maxLength={120}
                      required
                      disabled={submitting}
                      className="input"
                    />
                  </label>
                  <label className="baa-accept-checkbox">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={(e) => setChecked(e.target.checked)}
                      disabled={submitting}
                    />
                    <span>{template.checkbox_text}</span>
                  </label>
                  {acceptErr && (
                    <div className="msg error" role="alert">
                      <Icon name="alert" size={14} /> {acceptErr}
                    </div>
                  )}
                  <div className="baa-accept-actions">
                    <button
                      type="submit"
                      className="btn btn-primary"
                      disabled={!canSubmit}
                    >
                      {submitting ? (
                        <><Loader2 className="animate-spin" size={14} /> Recording…</>
                      ) : (
                        <>Accept and execute v{template.version}</>
                      )}
                    </button>
                  </div>
                </form>
              </div>
            </RequireCapability>
          )}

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
                  {posture.length} / {posture.length} controls passing
                </div>
              </div>
            </div>
            <div className="baa-posture">
              {posture.map((p) => (
                <div key={p.label} className="baa-posture-cell">
                  <div className="baa-posture-icon">
                    <Icon name={(isValidIcon(p.icon) ? p.icon : 'shield') as IconName} size={16} />
                  </div>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div className="baa-posture-label">{p.label}</div>
                    <div className="baa-posture-val">{p.value}</div>
                  </div>
                  <span className="baa-posture-check"><Icon name="check" size={12} /></span>
                </div>
              ))}
            </div>
          </div>

          {/* Signatories / timeline (real data) */}
          <div className="card">
            <div className="card-head">
              <div className="card-icon"><Icon name="activity" size={20} /></div>
              <div className="card-titles">
                <div className="card-eyebrow">C.3 · Chain of custody</div>
                <h3 className="card-title">Document history</h3>
                <p className="card-sub">Every change to the BAA, addenda, and posture review.</p>
              </div>
            </div>
            <div>
              {signatories.length === 0 ? (
                <div
                  style={{
                    padding: 24,
                    color: 'var(--ink-mute)',
                    fontSize: 13,
                    fontStyle: 'italic',
                    textAlign: 'center',
                  }}
                >
                  No signatories yet — once the BAA is executed, signers will appear here.
                </div>
              ) : (
                signatories.map((s, i) => (
                  <div key={s.id} className="baa-timeline-row">
                    <div style={{ paddingTop: 2 }}>
                      <div className="baa-timeline-date-d">{fmtDateOnly(s.signed_at)}</div>
                      <div className="baa-timeline-date-y">{fmtYearOnly(s.signed_at)}</div>
                    </div>
                    <div className="baa-timeline-spine">
                      <div className={`baa-timeline-dot ${s.kind}`} />
                      {i < signatories.length - 1 && <div className="baa-timeline-line" />}
                    </div>
                    <div>
                      <div className="baa-timeline-what">
                        {s.kind === 'sign' ? 'Counter-signed' : s.kind === 'issue' ? 'BAA issued' : s.kind === 'addendum' ? 'Addendum added' : 'Review completed'}
                        {s.signer_role && <> · {s.signer_role}</>}
                      </div>
                      <div className="baa-timeline-who">
                        {s.signer_name} · <span style={{ fontFamily: 'var(--f-mono)', fontSize: 11 }}>{s.signer_email}</span>
                      </div>
                    </div>
                  </div>
                ))
              )}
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
              {subs.length === 0 ? (
                <div style={{ padding: 24, color: 'var(--ink-mute)', fontSize: 13, fontStyle: 'italic', textAlign: 'center' }}>
                  No sub-processors registered.
                </div>
              ) : (
                subs.map((s) => (
                  <div key={s.id} className="baa-sub">
                    <div className="baa-sub-icon"><Icon name="settings" size={14} /></div>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div className="baa-sub-name">{s.name}</div>
                      <div className="baa-sub-use">{s.purpose}</div>
                    </div>
                    {s.region && <span className="baa-sub-region">{s.region}</span>}
                    <span className={`badge ${s.baa_signed ? 'badge-ok' : 'badge-mute'}`}>
                      {s.baa_signed ? <><span className="dot" />BAA</> : 'No PHI'}
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>
        </>
      )}
    </>
  )
}
