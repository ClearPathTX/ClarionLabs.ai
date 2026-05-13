import {
  type ChangeEvent,
  type KeyboardEvent,
  type MouseEvent,
  useCallback,
  useEffect,
  useRef,
  useState,
} from 'react'
import { Pencil, Pin, PinOff } from 'lucide-react'
import { conversationApi, type Conversation } from '../../../services/conversationApi'

export interface ThreadRowProps {
  conversation: Conversation
  active: boolean
  onSelect: () => void
  onUpdated: (updated: Conversation) => void
}

/**
 * A single thread entry inside a project group in the left sidebar.
 *
 * Behavior:
 *   - Click anywhere on the row (outside the action cluster / rename input)
 *     selects the thread.
 *   - Hovering the row (or focusing it via keyboard) reveals a 2-button
 *     action cluster on the right: pin/unpin + rename.
 *   - Inline rename is triggered by clicking the pencil, double-clicking the
 *     title, or pressing F2 while the row is focused. Enter / blur commits;
 *     Escape cancels.
 *   - When `is_pinned` is true, a tiny lucide Pin icon replaces the dot at
 *     the left edge so the row is recognizable even outside its bucket.
 *   - Native `title` attribute on the title span gives a free hover tooltip
 *     when the title is truncated by the existing `.cla-thread-title`
 *     ellipsis rule.
 */
export function ThreadRow({ conversation, active, onSelect, onUpdated }: ThreadRowProps) {
  const [isPinned, setIsPinned] = useState<boolean>(conversation.is_pinned)
  const [renaming, setRenaming] = useState<boolean>(false)
  const [renameValue, setRenameValue] = useState<string>(conversation.title)
  const [savingRename, setSavingRename] = useState<boolean>(false)
  const inputRef = useRef<HTMLInputElement | null>(null)

  // Keep local pin state in sync if the parent supplies an updated record.
  useEffect(() => {
    setIsPinned(conversation.is_pinned)
  }, [conversation.is_pinned])

  // When entering rename mode, focus + select all.
  useEffect(() => {
    if (renaming && inputRef.current) {
      inputRef.current.focus()
      inputRef.current.select()
    }
  }, [renaming])

  const enterRename = useCallback(() => {
    setRenameValue(conversation.title)
    setRenaming(true)
  }, [conversation.title])

  const cancelRename = useCallback(() => {
    setRenameValue(conversation.title)
    setRenaming(false)
  }, [conversation.title])

  const commitRename = useCallback(async () => {
    const trimmed = renameValue.trim()
    // Empty string is a no-op cancel; unchanged title also cancels silently.
    if (!trimmed || trimmed === conversation.title) {
      cancelRename()
      return
    }
    setSavingRename(true)
    try {
      const updated = await conversationApi.renameConversation(conversation.id, trimmed)
      onUpdated(updated)
      setRenaming(false)
    } catch (err) {
      console.error('Failed to rename conversation', err)
      // Revert and exit rename mode on failure.
      setRenameValue(conversation.title)
      setRenaming(false)
    } finally {
      setSavingRename(false)
    }
  }, [renameValue, conversation.id, conversation.title, onUpdated, cancelRename])

  const handleTogglePin = useCallback(
    async (e: MouseEvent<HTMLButtonElement>) => {
      e.stopPropagation()
      const next = !isPinned
      // Optimistic flip.
      setIsPinned(next)
      try {
        const updated = await conversationApi.togglePin(conversation.id, next)
        onUpdated(updated)
      } catch (err) {
        console.error('Failed to toggle pin on conversation', err)
        // Revert on failure.
        setIsPinned(!next)
      }
    },
    [isPinned, conversation.id, onUpdated],
  )

  const handleRenameClick = useCallback(
    (e: MouseEvent<HTMLButtonElement>) => {
      e.stopPropagation()
      enterRename()
    },
    [enterRename],
  )

  const handleTitleDoubleClick = useCallback(
    (e: MouseEvent<HTMLSpanElement>) => {
      e.stopPropagation()
      enterRename()
    },
    [enterRename],
  )

  const handleRowKeyDown = useCallback(
    (e: KeyboardEvent<HTMLDivElement>) => {
      if (renaming) return
      if (e.key === 'F2') {
        e.preventDefault()
        e.stopPropagation()
        enterRename()
      } else if (e.key === 'Enter' || e.key === ' ') {
        // Allow keyboard activation of the row itself.
        e.preventDefault()
        onSelect()
      }
    },
    [renaming, enterRename, onSelect],
  )

  const handleInputKeyDown = useCallback(
    (e: KeyboardEvent<HTMLInputElement>) => {
      e.stopPropagation()
      if (e.key === 'Enter') {
        e.preventDefault()
        void commitRename()
      } else if (e.key === 'Escape') {
        e.preventDefault()
        cancelRename()
      }
    },
    [commitRename, cancelRename],
  )

  const handleInputChange = useCallback((e: ChangeEvent<HTMLInputElement>) => {
    setRenameValue(e.target.value)
  }, [])

  const handleInputClick = useCallback((e: MouseEvent<HTMLInputElement>) => {
    e.stopPropagation()
  }, [])

  const handleInputBlur = useCallback(() => {
    if (renaming) {
      void commitRename()
    }
  }, [renaming, commitRename])

  const handleRowClick = useCallback(() => {
    if (renaming) return
    onSelect()
  }, [renaming, onSelect])

  const pinLabel = isPinned ? 'Unpin thread' : 'Pin thread'
  const renameLabel = 'Rename thread'

  return (
    <div
      className={`cla-proj-thread ${active ? 'active' : ''}`}
      onClick={handleRowClick}
      onKeyDown={handleRowKeyDown}
      role="button"
      tabIndex={0}
    >
      {isPinned ? (
        <Pin
          size={10}
          className="cla-thread-pin-mark"
          aria-hidden="true"
        />
      ) : (
        <span className="cla-dot" />
      )}

      {renaming ? (
        <input
          ref={inputRef}
          type="text"
          className="cla-thread-rename-input"
          value={renameValue}
          onChange={handleInputChange}
          onKeyDown={handleInputKeyDown}
          onBlur={handleInputBlur}
          onClick={handleInputClick}
          onDoubleClick={handleInputClick}
          disabled={savingRename}
          aria-label="Rename thread"
        />
      ) : (
        <span
          className="cla-thread-title"
          title={conversation.title}
          onDoubleClick={handleTitleDoubleClick}
        >
          {conversation.title}
        </span>
      )}

      {!renaming && (
        <span className="cla-row-actions" onClick={(e) => e.stopPropagation()}>
          <button
            type="button"
            className={`cla-iconbtn ${isPinned ? 'is-pinned' : ''}`}
            aria-label={pinLabel}
            title={pinLabel}
            onClick={handleTogglePin}
          >
            {isPinned ? <PinOff size={12} /> : <Pin size={12} />}
          </button>
          <button
            type="button"
            className="cla-iconbtn"
            aria-label={renameLabel}
            title={renameLabel}
            onClick={handleRenameClick}
          >
            <Pencil size={12} />
          </button>
        </span>
      )}
    </div>
  )
}
