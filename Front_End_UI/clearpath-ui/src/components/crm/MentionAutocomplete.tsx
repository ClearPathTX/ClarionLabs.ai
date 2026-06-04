/**
 * MentionAutocomplete — @ keystroke triggers dropdown of org users/groups.
 *
 * Usage:
 *   <MentionAutocomplete
 *     value={text}
 *     onChange={setText}
 *     placeholder="Share an update…"
 *     rows={2}
 *   />
 *
 * When the user types `@`, a dropdown appears with matching users and team groups.
 * Selecting an item inserts `@Name` into the text.
 */
import { useState, useEffect, useRef, useCallback, useLayoutEffect } from 'react'
import { createPortal } from 'react-dom'
import { AtSign, Users, User } from 'lucide-react'
import { crmApi } from '../../services/crmApi'
import type { TeamMember, TeamGroup } from '../../services/crmApi'

interface MentionAutocompleteProps {
  value: string
  onChange: (value: string) => void
  placeholder?: string
  rows?: number
  className?: string
  disabled?: boolean
  /** Called when Enter is pressed without Shift and mention dropdown is not open */
  onSubmit?: () => void
}

interface MentionOption {
  type: 'user' | 'group'
  id: number
  label: string
  sublabel?: string
}

export default function MentionAutocomplete({
  value,
  onChange,
  placeholder = 'Type a message…',
  rows = 2,
  className = '',
  disabled = false,
  onSubmit,
}: MentionAutocompleteProps) {
  const [showDropdown, setShowDropdown] = useState(false)
  const [query, setQuery] = useState('')
  const [options, setOptions] = useState<MentionOption[]>([])
  const [selectedIndex, setSelectedIndex] = useState(0)
  const [users, setUsers] = useState<TeamMember[]>([])
  const [groups, setGroups] = useState<TeamGroup[]>([])
  const [cursorPos, setCursorPos] = useState(0)
  const [mentionStart, setMentionStart] = useState(-1)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  // Portal positioning — dropdown renders at document.body level (escapes
  // overflow:hidden parents like modals and rounded cards), so we have to
  // compute absolute screen coordinates from the textarea's bounding rect.
  // Re-measured on every show because the textarea may have grown or the
  // page may have scrolled since the previous render.
  const [dropdownRect, setDropdownRect] = useState<{ left: number; top: number; width: number } | null>(null)

  // Load users and groups once
  useEffect(() => {
    crmApi.getTeamMembers().then(setUsers).catch(() => {})
    crmApi.getTeamGroups().then(setGroups).catch(() => {})
  }, [])

  // Measure the textarea position when the dropdown opens. useLayoutEffect
  // so the portal renders at the right spot on its first frame (no flash).
  useLayoutEffect(() => {
    if (!showDropdown || !textareaRef.current) {
      setDropdownRect(null)
      return
    }
    const r = textareaRef.current.getBoundingClientRect()
    setDropdownRect({ left: r.left, top: r.bottom + 4, width: r.width })
  }, [showDropdown, options.length])

  // Filter options based on query
  useEffect(() => {
    if (!showDropdown || !query) {
      setOptions([])
      return
    }
    const q = query.toLowerCase()
    const userOpts: MentionOption[] = users
      .filter((u) => {
        const name = [u.first_name, u.last_name].filter(Boolean).join(' ').toLowerCase()
        return name.includes(q) || u.email.toLowerCase().includes(q)
      })
      .slice(0, 5)
      .map((u) => ({
        type: 'user' as const,
        id: u.user_id,
        label: [u.first_name, u.last_name].filter(Boolean).join(' ') || u.email,
        sublabel: u.email,
      }))

    const groupOpts: MentionOption[] = groups
      .filter((g) => g.is_active && g.name.toLowerCase().includes(q))
      .slice(0, 3)
      .map((g) => ({
        type: 'group' as const,
        id: g.id,
        label: g.name,
        sublabel: `${g.member_count} member${g.member_count !== 1 ? 's' : ''}`,
      }))

    setOptions([...userOpts, ...groupOpts])
    setSelectedIndex(0)
  }, [query, showDropdown, users, groups])

  const handleInput = useCallback(
    (e: React.ChangeEvent<HTMLTextAreaElement>) => {
      const text = e.target.value
      const pos = e.target.selectionStart || 0
      onChange(text)
      setCursorPos(pos)

      // Check if we're in a mention context.
      // Require @ at start of text or after whitespace to avoid triggering on emails.
      const beforeCursor = text.slice(0, pos)
      const atMatch = beforeCursor.match(/(?:^|[\s(])(@[A-Za-z0-9._]*)$/)
      if (atMatch) {
        // atMatch[1] is the @query portion; atMatch[0] may include the leading space
        setMentionStart(pos - atMatch[1].length)
        setQuery(atMatch[1].slice(1)) // strip the @
        setShowDropdown(true)
      } else {
        setShowDropdown(false)
        setQuery('')
      }
    },
    [onChange],
  )

  const insertMention = useCallback(
    (option: MentionOption) => {
      const before = value.slice(0, mentionStart)
      const after = value.slice(cursorPos)
      const mentionText = `@${option.label.replace(/\s+/g, '.')} `
      const newValue = before + mentionText + after
      onChange(newValue)
      setShowDropdown(false)
      setQuery('')

      // Restore focus + cursor position
      setTimeout(() => {
        if (textareaRef.current) {
          const newPos = before.length + mentionText.length
          textareaRef.current.focus()
          textareaRef.current.setSelectionRange(newPos, newPos)
        }
      }, 0)
    },
    [value, mentionStart, cursorPos, onChange],
  )

  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent) => {
      // When dropdown is not open, Enter submits (Shift+Enter for newline)
      if (!showDropdown || options.length === 0) {
        if (e.key === 'Enter' && !e.shiftKey && onSubmit) {
          e.preventDefault()
          onSubmit()
        }
        return
      }

      if (e.key === 'ArrowDown') {
        e.preventDefault()
        setSelectedIndex((i) => Math.min(i + 1, options.length - 1))
      } else if (e.key === 'ArrowUp') {
        e.preventDefault()
        setSelectedIndex((i) => Math.max(i - 1, 0))
      } else if (e.key === 'Enter' || e.key === 'Tab') {
        e.preventDefault()
        insertMention(options[selectedIndex])
      } else if (e.key === 'Escape') {
        setShowDropdown(false)
      }
    },
    [showDropdown, options, selectedIndex, insertMention, onSubmit],
  )

  return (
    <div className="relative">
      <textarea
        ref={textareaRef}
        value={value}
        onChange={handleInput}
        onKeyDown={handleKeyDown}
        placeholder={placeholder}
        rows={rows}
        disabled={disabled}
        className={`w-full px-3 py-2 rounded-lg bg-(--surface) border border-(--hairline-2) text-(--ink) text-sm placeholder-gray-500 focus:outline-none focus:border-(--accent-line) focus:ring-2 focus:ring-(--accent)/50 transition-all resize-none ${className}`}
      />

      {/* Portal-rendered so the dropdown escapes any parent overflow:hidden
          (modal frames, rounded cards, scroll containers). Without this,
          QA reported the dropdown getting clipped flush at the parent edge
          and unreachable from the mouse. z-index 1000 sits above modals. */}
      {showDropdown && options.length > 0 && dropdownRect && createPortal(
        <div
          className="max-h-64 rounded-lg border border-(--hairline-2) bg-(--surface-2)/95 shadow-xl overflow-y-auto"
          style={{
            position: 'fixed',
            left: dropdownRect.left,
            top: dropdownRect.top,
            width: dropdownRect.width,
            zIndex: 1000,
          }}
        >
          {options.map((opt, i) => (
            <button
              key={`${opt.type}-${opt.id}`}
              onMouseDown={(e) => {
                e.preventDefault()
                insertMention(opt)
              }}
              className={`w-full flex items-center gap-2.5 px-3 py-2 text-left text-sm transition-colors ${
                i === selectedIndex
                  ? 'bg-(--accent-soft) text-(--ink)'
                  : 'text-(--ink-soft) hover:bg-(--surface-3)'
              }`}
            >
              <div className={`w-6 h-6 rounded-full flex items-center justify-center shrink-0 ${
                opt.type === 'group'
                  ? 'bg-(--accent-2-soft) border border-(--accent-2-line)'
                  : 'bg-(--accent-soft) border border-(--accent-line)'
              }`}>
                {opt.type === 'group'
                  ? <Users className="w-3 h-3 text-(--accent-2)" />
                  : <User className="w-3 h-3 text-(--accent)" />
                }
              </div>
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium text-[13px]">{opt.label}</div>
                {opt.sublabel && (
                  <div className="truncate text-[11px] text-(--ink-mute)">{opt.sublabel}</div>
                )}
              </div>
              <AtSign className="w-3 h-3 text-(--ink-mute) shrink-0" />
            </button>
          ))}
        </div>,
        document.body,
      )}
    </div>
  )
}
