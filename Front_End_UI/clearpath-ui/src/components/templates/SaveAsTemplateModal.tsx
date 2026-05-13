/**
 * SaveAsTemplateModal — Phase 7 Track B1.
 *
 * Opened from the AnalystV3 conversation header overflow menu. The flow:
 *
 *   1. On open, calls `templatesApi.saveConversationAsTemplate(conversationId)`
 *      to fetch the server-prepared draft. The backend already extracts a
 *      reasonable name + replaces detected absolute date strings with the
 *      `{{date_range}}` placeholder; the user is in editor seat so we hand
 *      them the draft pre-filled rather than starting blank.
 *   2. The user edits `name`, `seed_message`, and the `default_params.
 *      date_range` preset. We surface a small inline hint when the backend
 *      detected a date range and substituted it — that's the cue that
 *      changing the date_range preset will re-run with that range applied.
 *   3. Save → `templatesApi.createTemplate({...})` carrying
 *      `source_conversation_id` + `source_message_id` from the draft so the
 *      backend can stitch attribution.
 *
 * On success we close, fire `onSaved(template)` so the parent can refresh
 * the sidebar's templates list, and show a toast through the surrounding
 * `useToast` host.
 *
 * Styling resolves through Clarion design tokens — no hardcoded colors.
 */
import { useEffect, useState } from 'react'
import { X, AlertCircle, BookmarkPlus, Loader2 } from 'lucide-react'
import { createPortal } from 'react-dom'
import templatesApi, {
  type SaveAsTemplateDraft,
  type Template,
  type DateRangePreset,
} from '../../services/templatesApi'

const DATE_RANGE_OPTIONS: Array<{ value: DateRangePreset; label: string }> = [
  { value: 'last_7_days', label: 'Last 7 days' },
  { value: 'last_14_days', label: 'Last 14 days' },
  { value: 'last_30_days', label: 'Last 30 days' },
  { value: 'this_month', label: 'This month' },
  { value: 'last_month', label: 'Last month' },
  { value: 'this_quarter', label: 'This quarter' },
]

export interface SaveAsTemplateModalProps {
  isOpen: boolean
  onClose: () => void
  /** Source conversation. May be null when the modal is opened from the
   *  recurring-prompts banner (no specific conversation — the prompt
   *  came from clustering across many). When null, `seedOverride` must
   *  be provided. */
  conversationId: number | null
  /** Optional callback so parents can refresh the sidebar list etc. The
   *  parent can also key off this to fire its own toast. */
  onSaved?: (template: Template) => void
  /** When set, the modal SKIPS the per-conversation draft fetch and
   *  uses this string as the seed message. Name defaults to the first
   *  ~40 chars of the seed. Used by the recurring-prompts banner where
   *  there's no single source conversation to ground the save. */
  seedOverride?: string
  /** Optional injection point for tests so we can pre-feed a draft instead
   *  of mounting the API. NOT for production callers. */
  __testDraft?: SaveAsTemplateDraft
}

export function SaveAsTemplateModal({
  isOpen,
  onClose,
  conversationId,
  onSaved,
  seedOverride,
  __testDraft,
}: SaveAsTemplateModalProps) {
  const [draft, setDraft] = useState<SaveAsTemplateDraft | null>(null)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [seedMessage, setSeedMessage] = useState('')
  const [dateRange, setDateRange] = useState<DateRangePreset>('last_7_days')
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Fetch the draft when the modal opens.
  useEffect(() => {
    if (!isOpen) {
      // Reset state for the next open so stale draft doesn't flash.
      setDraft(null)
      setName('')
      setDescription('')
      setSeedMessage('')
      setDateRange('last_7_days')
      setError(null)
      return
    }
    if (__testDraft) {
      setDraft(__testDraft)
      setName(__testDraft.name)
      setSeedMessage(__testDraft.seed_message)
      return
    }
    if (seedOverride) {
      // Recurring-prompts path — no source conversation. Synthesize a
      // draft from the override text. Name defaults to the first ~40
      // chars; user can edit before saving. source_*_id stay null
      // because the prompt doesn't trace back to a single message.
      const generatedName =
        seedOverride.length > 40
          ? seedOverride.slice(0, 37) + '…'
          : seedOverride
      const synthetic: SaveAsTemplateDraft = {
        name: generatedName,
        seed_message: seedOverride,
        detected_date_range: null,
        source_conversation_id: 0,
        source_message_id: 0,
      }
      setDraft(synthetic)
      setName(generatedName)
      setSeedMessage(seedOverride)
      return
    }
    if (conversationId == null) {
      // No conversation + no override = nothing to seed. Surface a
      // clear error rather than 404'ing the API.
      setError('No source conversation available.')
      return
    }
    let cancelled = false
    setLoading(true)
    setError(null)
    void (async () => {
      try {
        const d = await templatesApi.saveConversationAsTemplate(conversationId)
        if (cancelled) return
        setDraft(d)
        setName(d.name)
        setSeedMessage(d.seed_message)
      } catch (err) {
        if (!cancelled) {
          setError(
            err instanceof Error
              ? err.message
              : 'Could not load template draft. Try again.'
          )
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [isOpen, conversationId, seedOverride, __testDraft])

  if (!isOpen) return null

  const handleSave = async () => {
    if (draft == null) return
    if (!name.trim() || !seedMessage.trim()) return
    setSaving(true)
    setError(null)
    try {
      const t = await templatesApi.createTemplate({
        name: name.trim(),
        description: description.trim() || null,
        seed_message: seedMessage.trim(),
        default_params: { date_range: dateRange },
        // Synthetic drafts from the recurring-prompts banner use 0 as a
        // sentinel — those clusters don't trace back to a single source
        // message, so omit the source_*_id keys entirely.
        source_conversation_id:
          draft.source_conversation_id > 0 ? draft.source_conversation_id : null,
        source_message_id:
          draft.source_message_id > 0 ? draft.source_message_id : null,
      })
      onSaved?.(t)
      onClose()
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Failed to save template.'
      )
    } finally {
      setSaving(false)
    }
  }

  const detectedHint = draft?.detected_date_range
    ? `We detected ${draft.detected_date_range} in the message and replaced it with {{date_range}}.`
    : null

  // Wrap the portal content in `.cla` so the existing
  // `.cla .cla-templates-modal-*` selectors in analyst-v3.css match. The
  // modal is portaled into <body>, which has no `.cla` ancestor — without
  // this wrapper the modal renders unstyled (raw form fields stacked at
  // the bottom of the page).
  const modal = (
    <div className="cla">
    <div
      className="cla-templates-modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="Save as template"
      data-testid="save-as-template-modal"
      onClick={onClose}
    >
      <div
        className="cla-templates-modal"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="cla-templates-modal-head">
          <div className="cla-templates-modal-title">
            <BookmarkPlus size={16} aria-hidden="true" />
            <span>Save as template</span>
          </div>
          <button
            type="button"
            className="cla-iconbtn"
            onClick={onClose}
            aria-label="Close"
          >
            <X size={14} />
          </button>
        </div>

        {loading ? (
          <div className="cla-templates-modal-body">
            <div className="cla-templates-modal-loading">
              <Loader2 size={14} className="cla-templates-spin" /> Preparing
              draft…
            </div>
          </div>
        ) : draft == null ? (
          <div className="cla-templates-modal-body">
            <div
              className="cla-templates-detail-error"
              role="alert"
              data-testid="save-as-template-error"
            >
              <AlertCircle size={14} aria-hidden="true" />
              <span>{error ?? 'Could not load template draft.'}</span>
            </div>
          </div>
        ) : (
          <div className="cla-templates-modal-body">
            <label className="cla-templates-modal-field">
              <span className="cla-templates-detail-label">Name</span>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="cla-templates-detail-name-input"
                data-testid="save-as-template-name"
                aria-label="Template name"
              />
            </label>

            <label className="cla-templates-modal-field">
              <span className="cla-templates-detail-label">
                Description (optional)
              </span>
              <textarea
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                rows={2}
                className="cla-templates-detail-textarea"
                data-testid="save-as-template-description"
                placeholder="What is this template for? (helps future you find it later)"
                aria-label="Template description"
              />
            </label>

            <label className="cla-templates-modal-field">
              <span className="cla-templates-detail-label">Seed message</span>
              <textarea
                value={seedMessage}
                onChange={(e) => setSeedMessage(e.target.value)}
                rows={5}
                className="cla-templates-detail-textarea"
                data-testid="save-as-template-seed"
                aria-label="Template seed message"
              />
              {detectedHint ? (
                <span
                  className="cla-templates-modal-hint"
                  data-testid="save-as-template-detected-hint"
                >
                  {detectedHint}
                </span>
              ) : null}
            </label>

            <label className="cla-templates-modal-field">
              <span className="cla-templates-detail-label">Date range</span>
              <select
                value={dateRange}
                onChange={(e) =>
                  setDateRange(e.target.value as DateRangePreset)
                }
                className="cla-templates-modal-select"
                data-testid="save-as-template-date-range"
                aria-label="Default date range"
              >
                {DATE_RANGE_OPTIONS.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            </label>

            {error ? (
              <div
                className="cla-templates-detail-error"
                role="alert"
                data-testid="save-as-template-error"
              >
                <AlertCircle size={14} aria-hidden="true" />
                <span>{error}</span>
              </div>
            ) : null}
          </div>
        )}

        <div className="cla-templates-modal-foot">
          <button
            type="button"
            className="cla-actbtn"
            onClick={onClose}
            disabled={saving}
          >
            Cancel
          </button>
          <button
            type="button"
            className="cla-actbtn cla-actbtn-primary"
            onClick={handleSave}
            disabled={
              saving ||
              draft == null ||
              !name.trim() ||
              !seedMessage.trim()
            }
            data-testid="save-as-template-save-btn"
          >
            {saving ? 'Saving…' : 'Save template'}
          </button>
        </div>
      </div>
    </div>
    </div>
  )

  // Render through a portal so the backdrop sits above the chat header.
  if (typeof document === 'undefined') return modal
  return createPortal(modal, document.body)
}

export default SaveAsTemplateModal
