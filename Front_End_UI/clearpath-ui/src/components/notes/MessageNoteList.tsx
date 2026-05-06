/**
 * Phase 7 Track B4 — MessageNoteList
 *
 * Renders the current user's existing inline notes for a single assistant
 * message. Loads on mount via `notesApi.listNotesForMessage`. Renders
 * nothing when zero notes are present so the assistant message UI stays
 * clean for users who don't annotate.
 *
 * Each row supports:
 *   - In-place edit (textarea swap, Save/Cancel)
 *   - Optimistic delete with a 5s "Undo" toast. Undo re-creates a fresh
 *     row via `createNote` because the API does not currently expose a
 *     true un-delete endpoint. v1 accepts the row-id change.
 *
 * Refresh contract:
 *   The parent (MessageBubble) bumps `refreshToken` whenever the composer
 *   commits a new note. Bumping the token re-runs the load effect.
 */

import { useEffect, useRef, useState } from 'react'
import { Pencil, Trash2, X, Check } from 'lucide-react'
import notesApi, { type MessageNote } from '../../services/notesApi'

const UNDO_WINDOW_MS = 5000


export interface MessageNoteListProps {
  messageId: number
  /** Bumped by the composer when it creates a note — forces a reload. */
  refreshToken?: number
}


function formatTimestamp(ts: string): string {
  if (!ts) return ''
  const d = new Date(ts)
  if (Number.isNaN(d.getTime())) return ''
  const diffMs = Date.now() - d.getTime()
  const m = Math.floor(diffMs / 60000)
  if (m < 1) return 'just now'
  if (m < 60) return `${m}m ago`
  const h = Math.floor(m / 60)
  if (h < 24) return `${h}h ago`
  const days = Math.floor(h / 24)
  if (days < 7) return `${days}d ago`
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}


export function MessageNoteList({
  messageId,
  refreshToken = 0,
}: MessageNoteListProps) {
  const [notes, setNotes] = useState<MessageNote[]>([])
  const [editingId, setEditingId] = useState<number | null>(null)
  const [draftText, setDraftText] = useState('')
  const [error, setError] = useState<string | null>(null)
  // Pending-undo slot: the most-recently-deleted note. The toast is visible
  // while this is non-null.
  const [pendingUndo, setPendingUndo] = useState<MessageNote | null>(null)
  const undoTimerRef = useRef<number | null>(null)

  // Load on mount + whenever the parent bumps `refreshToken`.
  useEffect(() => {
    let cancelled = false
    notesApi
      .listNotesForMessage(messageId)
      .then((rows) => {
        if (cancelled) return
        setNotes(rows)
      })
      .catch((err) => {
        if (cancelled) return
        // eslint-disable-next-line no-console
        console.error('MessageNoteList load failed:', err)
      })
    return () => {
      cancelled = true
    }
  }, [messageId, refreshToken])

  // Clear the undo timer on unmount so we don't leak.
  useEffect(() => {
    return () => {
      if (undoTimerRef.current != null) {
        window.clearTimeout(undoTimerRef.current)
      }
    }
  }, [])

  const beginEdit = (note: MessageNote) => {
    setEditingId(note.id)
    setDraftText(note.note_text)
    setError(null)
  }

  const cancelEdit = () => {
    setEditingId(null)
    setDraftText('')
    setError(null)
  }

  const saveEdit = async (noteId: number) => {
    const text = draftText.trim()
    if (!text) {
      setError('Note cannot be empty.')
      return
    }
    try {
      const updated = await notesApi.updateNote(noteId, text)
      setNotes((prev) =>
        prev.map((n) => (n.id === noteId ? updated : n))
      )
      setEditingId(null)
      setDraftText('')
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save note.')
    }
  }

  const handleDelete = (note: MessageNote) => {
    // Optimistic: drop from the list immediately.
    setNotes((prev) => prev.filter((n) => n.id !== note.id))
    setPendingUndo(note)
    // Fire the server delete in the background. If it fails we leave the
    // optimistic state alone — the user perceives the delete as having
    // happened either way, and on next mount the row will reappear if the
    // delete actually didn't take.
    notesApi.deleteNote(note.id).catch((err) => {
      // eslint-disable-next-line no-console
      console.error('MessageNoteList delete failed:', err)
    })

    if (undoTimerRef.current != null) {
      window.clearTimeout(undoTimerRef.current)
    }
    undoTimerRef.current = window.setTimeout(() => {
      setPendingUndo(null)
      undoTimerRef.current = null
    }, UNDO_WINDOW_MS)
  }

  const handleUndo = async () => {
    if (!pendingUndo) return
    if (undoTimerRef.current != null) {
      window.clearTimeout(undoTimerRef.current)
      undoTimerRef.current = null
    }
    const stash = pendingUndo
    setPendingUndo(null)
    try {
      // The API has no un-delete; we re-create with the same text. The new
      // row gets a fresh id. Acceptable for v1.
      const recreated = await notesApi.createNote(messageId, stash.note_text)
      setNotes((prev) => [...prev, recreated])
    } catch (err) {
      // eslint-disable-next-line no-console
      console.error('MessageNoteList undo (re-create) failed:', err)
      setError('Could not restore the note.')
    }
  }

  if (notes.length === 0 && !pendingUndo) {
    return null
  }

  return (
    <div className="cla-msg-notes" aria-label="Notes on this message">
      {notes.map((note) => {
        const isEditing = editingId === note.id
        return (
          <div key={note.id} className="cla-msg-note">
            <div className="cla-msg-note-head">
              <span className="cla-msg-note-time">
                {formatTimestamp(note.updated_at || note.created_at)}
              </span>
              {!isEditing ? (
                <div className="cla-msg-note-actions">
                  <button
                    type="button"
                    className="cla-iconbtn"
                    aria-label="Edit note"
                    title="Edit note"
                    onClick={() => beginEdit(note)}
                  >
                    <Pencil size={11} />
                  </button>
                  <button
                    type="button"
                    className="cla-iconbtn"
                    aria-label="Delete note"
                    title="Delete note"
                    onClick={() => handleDelete(note)}
                  >
                    <Trash2 size={11} />
                  </button>
                </div>
              ) : null}
            </div>
            {isEditing ? (
              <div className="cla-msg-note-edit">
                <textarea
                  className="cla-msg-note-textarea"
                  value={draftText}
                  onChange={(e) => setDraftText(e.target.value)}
                  rows={3}
                  aria-label="Edit note text"
                  autoFocus
                />
                <div className="cla-msg-note-edit-actions">
                  <button
                    type="button"
                    className="cla-actbtn"
                    onClick={cancelEdit}
                    aria-label="Cancel edit"
                  >
                    <X size={11} /> Cancel
                  </button>
                  <button
                    type="button"
                    className="cla-actbtn cla-actbtn-primary"
                    onClick={() => saveEdit(note.id)}
                    aria-label="Save note"
                    disabled={!draftText.trim()}
                  >
                    <Check size={11} /> Save
                  </button>
                </div>
                {error ? (
                  <div className="cla-msg-note-error" role="alert">
                    {error}
                  </div>
                ) : null}
              </div>
            ) : (
              <div className="cla-msg-note-body">{note.note_text}</div>
            )}
          </div>
        )
      })}

      {pendingUndo ? (
        <div className="cla-msg-note-toast" role="status">
          <span>Note deleted</span>
          <button
            type="button"
            className="cla-msg-note-toast-undo"
            onClick={handleUndo}
          >
            Undo
          </button>
        </div>
      ) : null}
    </div>
  )
}

export default MessageNoteList
