/**
 * Phase 7 Track B4 — MessageNoteComposer
 *
 * Collapsed-by-default "Add note" affordance below an assistant message.
 * Click expands to a textarea with Save / Cancel.
 *
 * Auto-save semantics:
 *   When the textarea loses focus AND the trimmed draft is non-empty, we
 *   create the note. This is intentional: the plan calls out low-friction
 *   capture — users should not have to find a Save button. The Save button
 *   exists as a redundant affordance for keyboard users.
 *
 *   On 4xx/5xx the inline error renders and the draft is preserved so the
 *   user can retry without losing what they typed.
 */

import { useEffect, useRef, useState } from 'react'
import { Plus } from 'lucide-react'
import notesApi from '../../services/notesApi'


export interface MessageNoteComposerProps {
  messageId: number
  /**
   * Fired after a successful create. The parent (MessageBubble) bumps a
   * `refreshToken` for `<MessageNoteList>` so the new row appears.
   */
  onCreated?: () => void
}


export function MessageNoteComposer({
  messageId,
  onCreated,
}: MessageNoteComposerProps) {
  const [expanded, setExpanded] = useState(false)
  const [draft, setDraft] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const textareaRef = useRef<HTMLTextAreaElement | null>(null)
  // Guard so a Save button click that steals focus from the textarea
  // doesn't fire BOTH the onBlur autosave AND the onClick handler.
  const inFlightRef = useRef(false)
  // Set true on Cancel's mousedown so the blur autosave skips firing when
  // the user is in the middle of dismissing the composer.
  const suppressBlurRef = useRef(false)

  useEffect(() => {
    if (expanded && textareaRef.current) {
      textareaRef.current.focus()
    }
  }, [expanded])

  const reset = () => {
    setDraft('')
    setError(null)
    setExpanded(false)
  }

  const submit = async (text: string) => {
    if (inFlightRef.current) return
    const trimmed = text.trim()
    if (!trimmed) return
    inFlightRef.current = true
    setSubmitting(true)
    setError(null)
    try {
      await notesApi.createNote(messageId, trimmed)
      reset()
      onCreated?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save note.')
    } finally {
      setSubmitting(false)
      inFlightRef.current = false
    }
  }

  const handleBlur = () => {
    // Cancel's mousedown sets `suppressBlurRef` so this autosave doesn't
    // race the user's explicit dismissal.
    if (suppressBlurRef.current) {
      suppressBlurRef.current = false
      return
    }
    // Auto-save on blur when non-empty. If the draft is empty just collapse.
    if (!draft.trim()) {
      // Don't collapse here — the blur fires when the user clicks the Save
      // button. Let explicit Cancel/Save handle close.
      return
    }
    void submit(draft)
  }

  const handleSave = () => {
    void submit(draft)
  }

  const handleCancel = () => {
    reset()
  }

  if (!expanded) {
    return (
      <div className="cla-msg-note-composer cla-msg-note-composer--collapsed">
        <button
          type="button"
          className="cla-msg-note-add"
          onClick={() => setExpanded(true)}
          aria-label="Add a note to this message"
        >
          <Plus size={11} /> Add note
        </button>
      </div>
    )
  }

  return (
    <div className="cla-msg-note-composer cla-msg-note-composer--expanded">
      <textarea
        ref={textareaRef}
        className="cla-msg-note-textarea"
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={handleBlur}
        rows={3}
        placeholder="Add a note for yourself…"
        aria-label="New note text"
        disabled={submitting}
      />
      <div className="cla-msg-note-edit-actions">
        <button
          type="button"
          className="cla-actbtn"
          onMouseDown={() => {
            suppressBlurRef.current = true
          }}
          onClick={handleCancel}
          disabled={submitting}
        >
          Cancel
        </button>
        <button
          type="button"
          className="cla-actbtn cla-actbtn-primary"
          onClick={handleSave}
          disabled={submitting || !draft.trim()}
        >
          Save
        </button>
      </div>
      {error ? (
        <div className="cla-msg-note-error" role="alert">
          {error}
        </div>
      ) : null}
    </div>
  )
}

export default MessageNoteComposer
