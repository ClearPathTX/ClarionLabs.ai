import { useRef, useEffect } from 'react'
import { Send, StopCircle } from 'lucide-react'

interface ComposerProps {
  value: string
  onChange: (v: string) => void
  onSend: () => void
  onStop: () => void
  isStreaming: boolean
  disabled?: boolean
  placeholder?: string
  chips?: string[]
  onChipClick?: (chip: string) => void
}

export function Composer({
  value,
  onChange,
  onSend,
  onStop,
  isStreaming,
  disabled,
  placeholder = 'Ask about campaigns, leads, keywords…',
  chips,
  onChipClick,
}: ComposerProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null)

  // Auto-grow the textarea up to the CSS max-height.
  useEffect(() => {
    const el = textareaRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 140)}px`
  }, [value])

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      if (!disabled && !isStreaming && value.trim()) onSend()
    }
  }

  return (
    <div className="cla-composer-wrap">
      {chips && chips.length > 0 ? (
        <div className="cla-composer-chips">
          {chips.map((chip) => (
            <button
              key={chip}
              type="button"
              className="cla-chip"
              onClick={() => onChipClick?.(chip)}
              disabled={isStreaming}
            >
              {chip}
            </button>
          ))}
        </div>
      ) : null}
      <div className="cla-composer">
        <textarea
          ref={textareaRef}
          className="cla-composer-input"
          placeholder={placeholder}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={handleKeyDown}
          rows={1}
          disabled={disabled}
        />
        {isStreaming ? (
          <button
            type="button"
            className="cla-composer-stop"
            onClick={onStop}
            aria-label="Stop generation"
            title="Stop"
          >
            <StopCircle size={16} />
          </button>
        ) : (
          <button
            type="button"
            className="cla-composer-send"
            onClick={onSend}
            disabled={disabled || !value.trim()}
            aria-label="Send"
            title="Send"
          >
            <Send size={15} />
          </button>
        )}
      </div>
    </div>
  )
}
