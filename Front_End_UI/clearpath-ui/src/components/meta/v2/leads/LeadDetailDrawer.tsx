import { useEffect } from 'react'
import { X } from 'lucide-react'
import type { MetaLead } from '../../../../services/saasApi'

interface Props {
  lead: MetaLead | null
  onClose: () => void
}

const STAGE_LABELS: Record<string, string> = {
  new: 'New',
  contacted: 'Contacted',
  qualified: 'Qualified',
  promoted: 'Admitted',
  archived: 'Disqualified',
  disqualified: 'Disqualified',
  admitted: 'Admitted',
}

const STAGE_PILLS: Record<string, string> = {
  new: 'ma-stage-new',
  contacted: 'ma-stage-contacted',
  qualified: 'ma-stage-scheduled',
  promoted: 'ma-stage-admitted',
  admitted: 'ma-stage-admitted',
  archived: 'ma-stage-disqualified',
  disqualified: 'ma-stage-disqualified',
}

const formatVal = (v: unknown): string => {
  if (v === null || v === undefined) return '—'
  if (Array.isArray(v)) return v.map(x => String(x)).join(', ')
  if (typeof v === 'object') {
    try {
      return JSON.stringify(v)
    } catch {
      return String(v)
    }
  }
  return String(v)
}

const humanizeKey = (k: string): string =>
  k.replace(/_/g, ' ').replace(/\b\w/g, m => m.toUpperCase())

const formatTime = (iso: string | null): string => {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString()
  } catch {
    return iso
  }
}

const Field = ({ label, value }: { label: string; value: string | null }) => (
  <div className="ma-drawer-field">
    <div className="ma-drawer-field-label">{label}</div>
    <div className="ma-drawer-field-value">{value || '—'}</div>
  </div>
)

export const LeadDetailDrawer = ({ lead, onClose }: Props) => {
  useEffect(() => {
    if (!lead) return
    const handler = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', handler)
    return () => document.removeEventListener('keydown', handler)
  }, [lead, onClose])

  if (!lead) return null

  const fullName =
    lead.full_name ||
    `${lead.first_name ?? ''} ${lead.last_name ?? ''}`.trim() ||
    'Unnamed lead'

  const stage = lead.status || 'new'
  const stageLabel = STAGE_LABELS[stage] || stage
  const stagePill = STAGE_PILLS[stage] || 'ma-stage-new'

  const location =
    [lead.city, lead.state, lead.zip_code].filter(Boolean).join(', ') || null

  const formEntries: Array<[string, unknown]> = lead.form_responses
    ? Object.entries(lead.form_responses)
    : []

  return (
    <>
      <div className="ma-drawer-backdrop" onClick={onClose} aria-hidden />
      <aside
        className="ma-drawer"
        role="dialog"
        aria-modal="true"
        aria-label={`Lead details for ${fullName}`}
      >
        <div className="ma-drawer-head">
          <div>
            <div className="ma-drawer-eyebrow">Meta lead</div>
            <h2 className="ma-drawer-title">{fullName}</h2>
            <div style={{ marginTop: 6 }}>
              <span className={`ma-stage-pill ${stagePill}`}>{stageLabel}</span>
            </div>
          </div>
          <button
            type="button"
            className="ma-drawer-close"
            onClick={onClose}
            aria-label="Close"
          >
            <X size={16} />
          </button>
        </div>

        <div className="ma-drawer-body">
          <section className="ma-drawer-section">
            <h3 className="ma-drawer-section-title">Contact</h3>
            <div className="ma-drawer-grid">
              <Field label="Phone" value={lead.phone_number} />
              <Field label="Email" value={lead.email} />
              <Field label="Location" value={location} />
              <Field label="Country" value={lead.country} />
            </div>
          </section>

          <section className="ma-drawer-section">
            <h3 className="ma-drawer-section-title">Attribution</h3>
            <div className="ma-drawer-grid">
              <Field label="Campaign" value={lead.campaign_name} />
              <Field label="Ad set" value={lead.adset_name} />
              <Field label="Ad" value={lead.ad_name} />
              <Field label="Form" value={lead.form_name} />
              <Field
                label="Platform"
                value={lead.platform ? lead.platform.toUpperCase() : null}
              />
              <Field
                label="Submitted"
                value={formatTime(lead.created_time || lead.created_at)}
              />
            </div>
          </section>

          <section className="ma-drawer-section">
            <h3 className="ma-drawer-section-title">Form responses</h3>
            {formEntries.length === 0 ? (
              <div className="ma-drawer-empty">
                No custom form responses captured.
              </div>
            ) : (
              <dl className="ma-drawer-dl">
                {formEntries.map(([k, v]) => (
                  <div key={k} className="ma-drawer-dl-row">
                    <dt>{humanizeKey(k)}</dt>
                    <dd>{formatVal(v)}</dd>
                  </div>
                ))}
              </dl>
            )}
          </section>
        </div>
      </aside>
    </>
  )
}
