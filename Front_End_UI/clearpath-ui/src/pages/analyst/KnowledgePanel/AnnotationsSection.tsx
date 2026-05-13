/**
 * AnnotationsSection — Phase 8 Day 4 add-on.
 *
 * Right-rail "Annotations" section listing all the org's chart
 * annotations (most-recent first) so users have a central place to
 * review, edit, or delete events they've marked across charts. Without
 * this, annotations were findable only by re-opening the chart they
 * were attached to, which made review-of-existing-work tedious.
 *
 * Behavior:
 *  - Polls `chartAnnotationsApi.list({ limit: 50 })` on mount and on
 *    `refreshToken` bump.
 *  - Click a row → AnnotationEditorModal opens for that annotation
 *    (author-only; non-authors see a read-only message at the bottom
 *    of the modal — covered by the modal's own gating).
 *  - Hover a row → delete icon appears (author-only). Click → confirm
 *    dialog → DELETE → list refreshes.
 *  - Author non-editable rows still surface in the list so users can
 *    see what their teammates marked.
 *
 * Author-name + category color come straight from the API response
 * (the backend resolves user names via _format_user_display_name).
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Tag, Trash2, AlertCircle, Loader2 } from 'lucide-react'
import chartAnnotationsApi, {
  type ChartAnnotation,
} from '../../../services/chartAnnotationsApi'
import {
  CATEGORY_COLOR,
  CATEGORY_ICON,
  CATEGORY_LABEL,
} from '../../../components/annotations/ChartAnnotationLayer'
import AnnotationEditorModal from '../../../components/annotations/AnnotationEditorModal'

export interface AnnotationsSectionProps {
  /** Currently signed-in user id. Used to gate Edit / Delete rows; non-
   *  authors see the row but no action buttons. */
  currentUserId: number | null
  /** Parent bumps this to force a refresh after external mutations
   *  (e.g. a new annotation just created on a chart). */
  refreshToken?: number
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

function fmtRelative(iso: string): string {
  const ms = Date.now() - new Date(iso).getTime()
  if (Number.isNaN(ms)) return ''
  const min = Math.round(ms / 60000)
  if (min < 1) return 'just now'
  if (min < 60) return `${min}m ago`
  const hr = Math.round(min / 60)
  if (hr < 24) return `${hr}h ago`
  const d = Math.round(hr / 24)
  if (d < 30) return `${d}d ago`
  const mo = Math.round(d / 30)
  return `${mo}mo ago`
}

export function AnnotationsSection({
  currentUserId,
  refreshToken,
}: AnnotationsSectionProps) {
  const [annotations, setAnnotations] = useState<ChartAnnotation[]>([])
  const [loaded, setLoaded] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [editing, setEditing] = useState<ChartAnnotation | null>(null)
  // Per-row deletion in-flight state so we can disable the trash icon
  // and show a spinner while the DELETE request is in flight.
  const [deletingId, setDeletingId] = useState<number | null>(null)
  // Bump this to force the section to re-fetch after an internal
  // mutation (edit save, delete). Combined with the external
  // `refreshToken` prop.
  const [internalRefresh, setInternalRefresh] = useState(0)

  const fetchAnnotations = useCallback(async () => {
    setError(null)
    try {
      const rows = await chartAnnotationsApi.list(50)
      setAnnotations(rows)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load annotations.')
    } finally {
      setLoaded(true)
    }
  }, [])

  useEffect(() => {
    void fetchAnnotations()
  }, [fetchAnnotations, refreshToken, internalRefresh])

  const handleDelete = async (annotation: ChartAnnotation) => {
    if (!window.confirm(`Delete "${annotation.label}"? This cannot be undone.`)) {
      return
    }
    setDeletingId(annotation.id)
    try {
      await chartAnnotationsApi.delete(annotation.id)
      setInternalRefresh((n) => n + 1)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete.')
    } finally {
      setDeletingId(null)
    }
  }

  const handleEditSaved = () => {
    setEditing(null)
    setInternalRefresh((n) => n + 1)
  }

  // Group by month for readability when there's a lot.
  const groups = useMemo(() => {
    const byMonth = new Map<string, ChartAnnotation[]>()
    for (const ann of annotations) {
      const d = new Date(ann.starts_at)
      const key = `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, '0')}`
      const list = byMonth.get(key) ?? []
      list.push(ann)
      byMonth.set(key, list)
    }
    return Array.from(byMonth.entries())
      .sort((a, b) => (a[0] < b[0] ? 1 : -1))
      .map(([key, items]) => ({
        key,
        label: new Date(`${key}-01T00:00:00Z`).toLocaleDateString(undefined, {
          month: 'long',
          year: 'numeric',
        }),
        items,
      }))
  }, [annotations])

  return (
    <>
      <div className="cla-know-section" data-testid="annotations-section">
        <div className="cla-know-section-label">
          <Tag size={12} aria-hidden />
          <span>Annotations</span>
          {annotations.length > 0 ? (
            <span className="cla-know-section-count">{annotations.length}</span>
          ) : null}
        </div>

        {error ? (
          <div className="cla-know-anns-error" role="alert">
            <AlertCircle size={12} aria-hidden /> {error}
          </div>
        ) : null}

        {!loaded ? (
          <div className="cla-know-anns-loading">
            <Loader2 size={12} className="cla-spin" aria-hidden /> Loading…
          </div>
        ) : annotations.length === 0 ? (
          <div className="cla-know-anns-empty">
            No annotations yet. Click on a chart's data point to add one.
          </div>
        ) : (
          <div className="cla-know-anns">
            {groups.map((group) => (
              <div key={group.key} className="cla-know-anns-group">
                <div className="cla-know-anns-group-head">{group.label}</div>
                <ul className="cla-know-anns-list" role="list">
                  {group.items.map((ann) => {
                    const color =
                      CATEGORY_COLOR[ann.category] ?? CATEGORY_COLOR.other
                    const Icon =
                      CATEGORY_ICON[ann.category] ?? CATEGORY_ICON.other
                    const isAuthor =
                      currentUserId != null &&
                      currentUserId === ann.author_user_id
                    const isDeleting = deletingId === ann.id
                    return (
                      <li
                        key={ann.id}
                        className="cla-know-anns-row"
                        data-author={isAuthor ? 'true' : 'false'}
                      >
                        <button
                          type="button"
                          className="cla-know-anns-row-main"
                          onClick={() => isAuthor && setEditing(ann)}
                          disabled={!isAuthor}
                          title={
                            isAuthor
                              ? 'Edit this annotation'
                              : `Author-only: ${ann.author_name}`
                          }
                        >
                          <span
                            className="cla-know-anns-icon"
                            aria-hidden
                            style={{ background: color }}
                          >
                            <Icon size={11} />
                          </span>
                          <span className="cla-know-anns-body">
                            <span className="cla-know-anns-label">
                              {ann.label}
                            </span>
                            <span className="cla-know-anns-meta">
                              {fmtDate(ann.starts_at)}
                              {ann.ends_at ? ` → ${fmtDate(ann.ends_at)}` : ''}
                              {' · '}
                              {CATEGORY_LABEL[ann.category]}
                              {' · '}
                              {ann.author_name}
                              {' · '}
                              {fmtRelative(ann.updated_at)}
                            </span>
                          </span>
                        </button>
                        {isAuthor ? (
                          <button
                            type="button"
                            className="cla-know-anns-delete"
                            onClick={() => handleDelete(ann)}
                            disabled={isDeleting}
                            title="Delete annotation"
                            aria-label={`Delete ${ann.label}`}
                          >
                            {isDeleting ? (
                              <Loader2 size={11} className="cla-spin" />
                            ) : (
                              <Trash2 size={11} />
                            )}
                          </button>
                        ) : null}
                      </li>
                    )
                  })}
                </ul>
              </div>
            ))}
          </div>
        )}
      </div>

      {editing ? (
        <AnnotationEditorModal
          isOpen={!!editing}
          onClose={() => setEditing(null)}
          onSaved={handleEditSaved}
          initial={editing}
          platformDefault={editing.platform ?? null}
          entityTypeDefault={editing.entity_type ?? null}
          entityIdDefault={editing.entity_id ?? null}
        />
      ) : null}
    </>
  )
}

export default AnnotationsSection
