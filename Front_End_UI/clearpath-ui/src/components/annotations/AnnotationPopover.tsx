/**
 * Phase 8 Track B1 — annotation popover.
 *
 * Shown when an operator clicks one of the ChartAnnotationLayer
 * markers. Renders the annotation label, description, author,
 * category badge, and (only for the author) Edit / Delete buttons.
 *
 * Cross-org-member visibility: read is org-scoped (server-enforced)
 * but edit/delete are author-only. We gate the action buttons on
 * `currentUserId === annotation.author_user_id` so other users in
 * the same org see the annotation but don't see edit affordances.
 */
import type { ReactElement } from 'react'
import { useEffect, useRef } from 'react'
import { Pencil, Trash2, X } from 'lucide-react'
import type { ChartAnnotation } from '../../services/chartAnnotationsApi'
import {
  CATEGORY_COLOR,
  CATEGORY_ICON,
  CATEGORY_LABEL,
} from './ChartAnnotationLayer'


export interface AnnotationPopoverProps {
  annotation: ChartAnnotation
  /** ID of the currently signed-in user — used to gate Edit/Delete.
   *  Pass `null` if the user is unknown (read-only). */
  currentUserId: number | null
  onClose: () => void
  onEdit: (a: ChartAnnotation) => void
  onDelete: (a: ChartAnnotation) => void
  /** Pixel offset relative to the chart container. */
  anchor?: { x: number; y: number }
}


function fmtDate(iso: string): string {
  try {
    const d = new Date(iso)
    if (Number.isNaN(d.getTime())) return iso
    return d.toLocaleDateString(undefined, {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
    })
  } catch {
    return iso
  }
}


export function AnnotationPopover({
  annotation,
  currentUserId,
  onClose,
  onEdit,
  onDelete,
  anchor,
}: AnnotationPopoverProps): ReactElement {
  const ref = useRef<HTMLDivElement>(null)
  const color = CATEGORY_COLOR[annotation.category] ?? CATEGORY_COLOR.other
  const Icon = CATEGORY_ICON[annotation.category] ?? CATEGORY_ICON.other
  const canEdit = currentUserId != null && currentUserId === annotation.author_user_id

  // Outside-click close. Use mousedown so it fires before any inner
  // click handlers, preventing the parent from re-opening on the
  // same gesture.
  useEffect(() => {
    function onMouseDown(e: MouseEvent) {
      if (!ref.current) return
      if (!ref.current.contains(e.target as Node)) {
        onClose()
      }
    }
    document.addEventListener('mousedown', onMouseDown)
    return () => document.removeEventListener('mousedown', onMouseDown)
  }, [onClose])

  const dateLine = annotation.ends_at
    ? `${fmtDate(annotation.starts_at)} → ${fmtDate(annotation.ends_at)}`
    : fmtDate(annotation.starts_at)

  const style: React.CSSProperties = {
    position: 'absolute',
    zIndex: 50,
    minWidth: 240,
    maxWidth: 320,
    background: 'var(--surface-2, #16263d)',
    border: '1px solid var(--hairline, rgba(255,255,255,0.08))',
    borderRadius: 10,
    padding: 12,
    boxShadow: '0 8px 24px rgba(0,0,0,0.32)',
    color: 'var(--ink, #f0f6ff)',
    fontFamily: "'Inter', sans-serif",
    ...(anchor ? { left: anchor.x, top: anchor.y } : { right: 12, top: 12 }),
  }

  return (
    <div
      ref={ref}
      role="dialog"
      aria-label={`Annotation: ${annotation.label}`}
      data-testid="annotation-popover"
      style={style}
    >
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: 8, marginBottom: 8 }}>
        <span
          aria-hidden="true"
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            width: 22,
            height: 22,
            borderRadius: 6,
            background: color,
            color: '#ffffff',
            flexShrink: 0,
          }}
        >
          <Icon size={13} />
        </span>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div
            style={{
              fontSize: 13,
              fontWeight: 600,
              lineHeight: 1.3,
              wordBreak: 'break-word',
            }}
          >
            {annotation.label}
          </div>
          <div
            style={{
              fontSize: 10,
              fontFamily: "'JetBrains Mono', monospace",
              textTransform: 'uppercase',
              letterSpacing: '0.06em',
              color: color,
              marginTop: 2,
            }}
          >
            {CATEGORY_LABEL[annotation.category]}
          </div>
        </div>
        <button
          type="button"
          aria-label="Close annotation popover"
          onClick={onClose}
          style={{
            background: 'transparent',
            border: 'none',
            color: 'var(--ink-mute, rgba(240,246,255,0.5))',
            cursor: 'pointer',
            padding: 2,
            borderRadius: 4,
            display: 'inline-flex',
            alignItems: 'center',
          }}
        >
          <X size={14} />
        </button>
      </div>

      <div
        style={{
          fontSize: 11,
          fontFamily: "'JetBrains Mono', monospace",
          color: 'var(--ink-mute, rgba(240,246,255,0.6))',
          marginBottom: 8,
        }}
      >
        {dateLine}
      </div>

      {annotation.description ? (
        <div
          style={{
            fontSize: 12,
            lineHeight: 1.45,
            color: 'var(--ink-soft, rgba(240,246,255,0.85))',
            whiteSpace: 'pre-wrap',
            wordBreak: 'break-word',
            marginBottom: 8,
          }}
        >
          {annotation.description}
        </div>
      ) : null}

      <div
        style={{
          fontSize: 10,
          color: 'var(--ink-mute, rgba(240,246,255,0.5))',
          fontFamily: "'JetBrains Mono', monospace",
          letterSpacing: '0.04em',
        }}
      >
        Added by user #{annotation.author_user_id}
      </div>

      {canEdit ? (
        <div
          style={{
            display: 'flex',
            gap: 6,
            marginTop: 10,
            paddingTop: 10,
            borderTop: '1px solid var(--hairline, rgba(255,255,255,0.08))',
          }}
        >
          <button
            type="button"
            data-testid="annotation-edit-btn"
            onClick={() => onEdit(annotation)}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 4,
              padding: '4px 10px',
              fontSize: 12,
              borderRadius: 6,
              border: '1px solid var(--hairline, rgba(255,255,255,0.08))',
              background: 'transparent',
              color: 'var(--ink, #f0f6ff)',
              cursor: 'pointer',
            }}
          >
            <Pencil size={12} />
            Edit
          </button>
          <button
            type="button"
            data-testid="annotation-delete-btn"
            onClick={() => onDelete(annotation)}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 4,
              padding: '4px 10px',
              fontSize: 12,
              borderRadius: 6,
              border: '1px solid rgba(239,68,68,0.3)',
              background: 'transparent',
              color: '#ef4444',
              cursor: 'pointer',
            }}
          >
            <Trash2 size={12} />
            Delete
          </button>
        </div>
      ) : null}
    </div>
  )
}

export default AnnotationPopover
