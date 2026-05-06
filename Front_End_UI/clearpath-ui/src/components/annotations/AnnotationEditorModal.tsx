/**
 * Phase 8 Track B1 — annotation create/edit modal.
 *
 * Form fields:
 *   - label (required, ≤120 chars)
 *   - description (optional multiline)
 *   - starts_at (datetime, required)
 *   - ends_at (datetime, optional → null = single-point annotation)
 *   - category (radio chips, 6 enum values)
 *   - entity scope ('All' | 'This platform' | 'This entity') —
 *     defaults to whichever bucket the chart's metadata supplies,
 *     and degrades to 'All' when the chart has no platform context.
 *
 * Save calls chartAnnotationsApi.create() (or .update() in edit
 * mode) and bubbles the saved annotation back to the parent so
 * ChartBlockView can re-fetch / refresh its overlay layer.
 */
import type { ReactElement } from 'react'
import { useEffect, useId, useState } from 'react'
import { X } from 'lucide-react'
import chartAnnotationsApi, {
  type ChartAnnotation,
  type AnnotationCategory,
  type AnnotationCreatePayload,
  type AnnotationUpdatePayload,
} from '../../services/chartAnnotationsApi'
import {
  CATEGORY_COLOR,
  CATEGORY_ICON,
  CATEGORY_LABEL,
} from './ChartAnnotationLayer'


const CATEGORY_ORDER: AnnotationCategory[] = [
  'campaign_launch',
  'budget_change',
  'pause',
  'site_event',
  'client_change',
  'other',
]


export type EntityScope = 'all' | 'platform' | 'entity'


export interface AnnotationEditorModalProps {
  isOpen: boolean
  onClose: () => void
  /** Called after a successful create or update with the persisted
   *  row, so the parent can refresh its annotation list. */
  onSaved: (a: ChartAnnotation) => void
  /** When set, the modal opens in edit mode and pre-populates fields
   *  from this row. When undefined, it's a create. */
  initial?: ChartAnnotation | null
  /** Default starts_at when creating — usually the chart's first x. */
  startDefault?: string
  /** Default ends_at when creating — usually the chart's last x.
   *  Pass null/undefined to default to single-point. */
  endDefault?: string | null
  /** Chart's platform context, e.g. 'meta', 'google', 'ctm'. Drives
   *  the 'This platform' radio option. */
  platformDefault?: string | null
  /** Chart's entity context. Drives the 'This entity' radio option. */
  entityTypeDefault?: string | null
  entityIdDefault?: string | null
}


/** Normalize an ISO timestamp to the `YYYY-MM-DDTHH:mm` form an
 *  HTML5 datetime-local input expects. The input's value never
 *  carries timezone info, so we treat the ISO as local. */
function toLocalInput(iso: string | null | undefined): string {
  if (!iso) return ''
  try {
    const d = new Date(iso)
    if (Number.isNaN(d.getTime())) return ''
    const pad = (n: number) => n.toString().padStart(2, '0')
    return (
      `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}` +
      `T${pad(d.getHours())}:${pad(d.getMinutes())}`
    )
  } catch {
    return ''
  }
}


/** Convert datetime-local input (`YYYY-MM-DDTHH:mm`) to an ISO 8601
 *  string. Returns null on empty input. */
function fromLocalInput(local: string): string | null {
  if (!local) return null
  const d = new Date(local)
  if (Number.isNaN(d.getTime())) return null
  return d.toISOString()
}


export function AnnotationEditorModal({
  isOpen,
  onClose,
  onSaved,
  initial = null,
  startDefault,
  endDefault,
  platformDefault,
  entityTypeDefault,
  entityIdDefault,
}: AnnotationEditorModalProps): ReactElement | null {
  const titleId = useId()
  const isEdit = initial != null

  const [label, setLabel] = useState('')
  const [description, setDescription] = useState('')
  const [startsAt, setStartsAt] = useState('')
  const [endsAt, setEndsAt] = useState('')
  const [category, setCategory] = useState<AnnotationCategory>('other')
  const [scope, setScope] = useState<EntityScope>('all')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Determine which scope options are reachable from the chart's
  // metadata. 'platform' needs a known platform; 'entity' needs both
  // entity_type AND entity_id. The radio renders unreachable options
  // as disabled so the user understands why they can't pick them.
  const canScopePlatform = !!platformDefault
  const canScopeEntity = !!entityTypeDefault && !!entityIdDefault

  // (Re-)seed form whenever the modal opens or `initial` changes.
  useEffect(() => {
    if (!isOpen) return
    if (initial) {
      setLabel(initial.label)
      setDescription(initial.description ?? '')
      setStartsAt(toLocalInput(initial.starts_at))
      setEndsAt(toLocalInput(initial.ends_at))
      setCategory(initial.category)
      // Reverse-derive scope from the persisted row.
      if (initial.entity_id) setScope('entity')
      else if (initial.platform) setScope('platform')
      else setScope('all')
    } else {
      setLabel('')
      setDescription('')
      setStartsAt(toLocalInput(startDefault))
      setEndsAt(toLocalInput(endDefault))
      setCategory('other')
      // Default scope: prefer the most specific bucket the chart
      // gives us context for, since that's the most common create case.
      if (canScopeEntity) setScope('entity')
      else if (canScopePlatform) setScope('platform')
      else setScope('all')
    }
    setError(null)
    setSubmitting(false)
  }, [
    isOpen,
    initial,
    startDefault,
    endDefault,
    canScopePlatform,
    canScopeEntity,
  ])

  if (!isOpen) return null

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    if (!label.trim()) {
      setError('Label is required')
      return
    }
    if (label.length > 120) {
      setError('Label must be 120 characters or fewer')
      return
    }
    const startIso = fromLocalInput(startsAt)
    if (!startIso) {
      setError('Start date is required')
      return
    }
    const endIso = fromLocalInput(endsAt) // null when blank → single-point
    if (endIso && new Date(endIso).getTime() < new Date(startIso).getTime()) {
      setError('End must be after start')
      return
    }

    // Translate scope → (platform, entity_type, entity_id).
    let platform: string | null = null
    let entity_type: string | null = null
    let entity_id: string | null = null
    if (scope === 'platform') {
      platform = platformDefault ?? null
    } else if (scope === 'entity') {
      platform = platformDefault ?? null
      entity_type = entityTypeDefault ?? null
      entity_id = entityIdDefault ?? null
    }

    setSubmitting(true)
    try {
      let saved: ChartAnnotation
      if (isEdit && initial) {
        const patch: AnnotationUpdatePayload = {
          label: label.trim(),
          description: description.trim() || null,
          starts_at: startIso,
          ends_at: endIso,
          platform,
          entity_type,
          entity_id,
          category,
        }
        saved = await chartAnnotationsApi.update(initial.id, patch)
      } else {
        const body: AnnotationCreatePayload = {
          label: label.trim(),
          description: description.trim() || null,
          starts_at: startIso,
          ends_at: endIso,
          platform,
          entity_type,
          entity_id,
          category,
        }
        saved = await chartAnnotationsApi.create(body)
      }
      onSaved(saved)
      onClose()
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to save annotation'
      setError(msg)
    } finally {
      setSubmitting(false)
    }
  }

  const overlayStyle: React.CSSProperties = {
    position: 'fixed',
    inset: 0,
    background: 'rgba(0,0,0,0.55)',
    backdropFilter: 'blur(2px)',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    zIndex: 100,
  }
  const modalStyle: React.CSSProperties = {
    width: 'min(520px, 92vw)',
    maxHeight: '90vh',
    overflow: 'auto',
    background: 'var(--surface-2, #16263d)',
    border: '1px solid var(--hairline, rgba(255,255,255,0.08))',
    borderRadius: 12,
    padding: 20,
    color: 'var(--ink, #f0f6ff)',
    fontFamily: "'Inter', sans-serif",
    boxShadow: '0 16px 48px rgba(0,0,0,0.5)',
  }
  const labelStyle: React.CSSProperties = {
    display: 'block',
    fontSize: 11,
    textTransform: 'uppercase',
    letterSpacing: '0.08em',
    fontFamily: "'JetBrains Mono', monospace",
    color: 'var(--ink-mute, rgba(240,246,255,0.5))',
    marginBottom: 6,
  }
  const inputStyle: React.CSSProperties = {
    width: '100%',
    padding: '8px 10px',
    fontSize: 13,
    background: 'var(--surface, #0b1525)',
    border: '1px solid var(--hairline, rgba(255,255,255,0.08))',
    borderRadius: 6,
    color: 'var(--ink, #f0f6ff)',
    fontFamily: "'Inter', sans-serif",
    boxSizing: 'border-box',
  }

  return (
    <div
      style={overlayStyle}
      onClick={(e) => {
        // Close on backdrop click, but not on inner clicks.
        if (e.target === e.currentTarget) onClose()
      }}
      data-testid="annotation-editor-overlay"
    >
      <form
        style={modalStyle}
        onSubmit={handleSubmit}
        role="dialog"
        aria-labelledby={titleId}
        data-testid="annotation-editor-modal"
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            marginBottom: 16,
          }}
        >
          <h2
            id={titleId}
            style={{ margin: 0, fontSize: 16, fontWeight: 600 }}
          >
            {isEdit ? 'Edit annotation' : 'New annotation'}
          </h2>
          <button
            type="button"
            aria-label="Close"
            onClick={onClose}
            style={{
              background: 'transparent',
              border: 'none',
              color: 'var(--ink-mute, rgba(240,246,255,0.5))',
              cursor: 'pointer',
              padding: 4,
              borderRadius: 4,
              display: 'inline-flex',
            }}
          >
            <X size={16} />
          </button>
        </div>

        <div style={{ marginBottom: 14 }}>
          <label htmlFor={`${titleId}-label`} style={labelStyle}>
            Label *
          </label>
          <input
            id={`${titleId}-label`}
            type="text"
            value={label}
            maxLength={120}
            onChange={(e) => setLabel(e.target.value)}
            placeholder="Budget paused for review"
            style={inputStyle}
            required
          />
          <div
            style={{
              fontSize: 10,
              color: 'var(--ink-mute, rgba(240,246,255,0.5))',
              textAlign: 'right',
              marginTop: 2,
              fontFamily: "'JetBrains Mono', monospace",
            }}
          >
            {label.length} / 120
          </div>
        </div>

        <div style={{ marginBottom: 14 }}>
          <label htmlFor={`${titleId}-desc`} style={labelStyle}>
            Description
          </label>
          <textarea
            id={`${titleId}-desc`}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            rows={3}
            placeholder="What happened, why it mattered, who decided…"
            style={{ ...inputStyle, resize: 'vertical', minHeight: 64 }}
          />
        </div>

        <div style={{ display: 'flex', gap: 10, marginBottom: 14 }}>
          <div style={{ flex: 1 }}>
            <label htmlFor={`${titleId}-start`} style={labelStyle}>
              Starts *
            </label>
            <input
              id={`${titleId}-start`}
              type="datetime-local"
              value={startsAt}
              onChange={(e) => setStartsAt(e.target.value)}
              style={inputStyle}
              required
            />
          </div>
          <div style={{ flex: 1 }}>
            <label htmlFor={`${titleId}-end`} style={labelStyle}>
              Ends (blank = single point)
            </label>
            <input
              id={`${titleId}-end`}
              type="datetime-local"
              value={endsAt}
              onChange={(e) => setEndsAt(e.target.value)}
              style={inputStyle}
            />
          </div>
        </div>

        <div style={{ marginBottom: 14 }}>
          <span style={labelStyle}>Category</span>
          <div
            role="radiogroup"
            aria-label="Category"
            style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}
          >
            {CATEGORY_ORDER.map((cat) => {
              const Icon = CATEGORY_ICON[cat]
              const checked = category === cat
              return (
                <label
                  key={cat}
                  data-testid={`category-${cat}`}
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 4,
                    padding: '5px 10px',
                    borderRadius: 999,
                    border: `1px solid ${checked ? CATEGORY_COLOR[cat] : 'var(--hairline, rgba(255,255,255,0.08))'}`,
                    background: checked ? `${CATEGORY_COLOR[cat]}26` : 'transparent',
                    color: checked ? CATEGORY_COLOR[cat] : 'var(--ink-soft, rgba(240,246,255,0.85))',
                    fontSize: 12,
                    cursor: 'pointer',
                    transition: 'all 120ms ease',
                  }}
                >
                  <input
                    type="radio"
                    name="annotation-category"
                    value={cat}
                    checked={checked}
                    onChange={() => setCategory(cat)}
                    style={{ position: 'absolute', opacity: 0, pointerEvents: 'none' }}
                  />
                  <Icon size={11} />
                  {CATEGORY_LABEL[cat]}
                </label>
              )
            })}
          </div>
        </div>

        <div style={{ marginBottom: 14 }}>
          <span style={labelStyle}>Scope</span>
          <div
            role="radiogroup"
            aria-label="Entity scope"
            style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}
          >
            {([
              { id: 'all', label: 'All', enabled: true },
              {
                id: 'platform',
                label: platformDefault
                  ? `This platform (${platformDefault})`
                  : 'This platform',
                enabled: canScopePlatform,
              },
              {
                id: 'entity',
                label: 'This entity',
                enabled: canScopeEntity,
              },
            ] as Array<{ id: EntityScope; label: string; enabled: boolean }>).map(
              (opt) => {
                const checked = scope === opt.id
                return (
                  <label
                    key={opt.id}
                    data-testid={`scope-${opt.id}`}
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 4,
                      padding: '5px 10px',
                      borderRadius: 999,
                      border: `1px solid ${checked ? 'var(--accent, #00c3b4)' : 'var(--hairline, rgba(255,255,255,0.08))'}`,
                      background: checked ? 'var(--accent-soft, rgba(0,195,180,0.12))' : 'transparent',
                      color: !opt.enabled
                        ? 'var(--ink-mute, rgba(240,246,255,0.4))'
                        : checked
                          ? 'var(--accent, #00c3b4)'
                          : 'var(--ink-soft, rgba(240,246,255,0.85))',
                      fontSize: 12,
                      cursor: opt.enabled ? 'pointer' : 'not-allowed',
                      opacity: opt.enabled ? 1 : 0.55,
                    }}
                  >
                    <input
                      type="radio"
                      name="annotation-scope"
                      value={opt.id}
                      checked={checked}
                      disabled={!opt.enabled}
                      onChange={() => setScope(opt.id)}
                      style={{ position: 'absolute', opacity: 0, pointerEvents: 'none' }}
                    />
                    {opt.label}
                  </label>
                )
              }
            )}
          </div>
        </div>

        {error ? (
          <div
            role="alert"
            data-testid="annotation-editor-error"
            style={{
              fontSize: 12,
              color: '#ef4444',
              marginBottom: 12,
              padding: '6px 10px',
              background: 'rgba(239,68,68,0.08)',
              border: '1px solid rgba(239,68,68,0.3)',
              borderRadius: 6,
            }}
          >
            {error}
          </div>
        ) : null}

        <div
          style={{
            display: 'flex',
            justifyContent: 'flex-end',
            gap: 8,
            marginTop: 8,
          }}
        >
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            style={{
              padding: '8px 14px',
              fontSize: 13,
              border: '1px solid var(--hairline, rgba(255,255,255,0.08))',
              background: 'transparent',
              color: 'var(--ink, #f0f6ff)',
              borderRadius: 6,
              cursor: 'pointer',
            }}
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={submitting}
            data-testid="annotation-save-btn"
            style={{
              padding: '8px 14px',
              fontSize: 13,
              border: '1px solid var(--accent-line, rgba(0,195,180,0.4))',
              background: 'var(--accent-soft, rgba(0,195,180,0.12))',
              color: 'var(--accent, #00c3b4)',
              borderRadius: 6,
              cursor: submitting ? 'wait' : 'pointer',
              fontWeight: 600,
            }}
          >
            {submitting ? 'Saving…' : isEdit ? 'Save changes' : 'Create annotation'}
          </button>
        </div>
      </form>
    </div>
  )
}

export default AnnotationEditorModal
