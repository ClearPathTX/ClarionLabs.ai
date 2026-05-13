import { useState } from 'react'
import { Copy, Check, RotateCcw, Share2 } from 'lucide-react'
import { PinButton } from './PinButton'
import type { AnalystBlock } from '../../types/analystBlocks'

/**
 * Per-assistant-message action row: Copy, Regenerate, Pin, Share.
 *
 * Visibility is hover-driven on the parent `.cla-msg` (group-hover style).
 * Touch devices fall back to a persistent always-on row via `@media (hover: none)`.
 *
 * Phase 10 Track B2 — adds the Share button at the END of the row (after
 * the primary actions). Share is deliberate, not primary, so it sits last.
 */
interface MessageActionRowProps {
  messageText: string
  onRegenerate: () => void
  /** When true, regenerate is disabled (mid-stream, etc.). */
  regenerateDisabled?: boolean
  /** Optional artifact metadata to pass through to <PinButton />. */
  pinBlock?: AnalystBlock
  pinProjectId?: number | null
  pinSourceMessageId?: number
  pinSourceConversationId?: number
  /** Phase 10 Track B2 — opens the Share-this-analysis modal. Hidden when
   *  the message has no DB id yet (still streaming) — share links can't
   *  be issued for a transient message. */
  onShare?: () => void
}

export function MessageActionRow({
  messageText,
  onRegenerate,
  regenerateDisabled,
  pinBlock,
  pinProjectId,
  pinSourceMessageId,
  pinSourceConversationId,
  onShare,
}: MessageActionRowProps) {
  const [copyStatus, setCopyStatus] = useState<'idle' | 'copied'>('idle')

  const handleCopy = () => {
    const setCopiedTransient = () => {
      setCopyStatus('copied')
      setTimeout(() => setCopyStatus('idle'), 1200)
    }

    const copyWithFallback = () => {
      // Fallback that works on HTTP / non-secure contexts.
      const textArea = document.createElement('textarea')
      textArea.value = messageText
      textArea.style.position = 'fixed'
      textArea.style.left = '-9999px'
      textArea.style.top = '0'
      document.body.appendChild(textArea)
      textArea.focus()
      textArea.select()
      try {
        document.execCommand('copy')
        setCopiedTransient()
      } catch (err) {
        // eslint-disable-next-line no-console
        console.error('Copy failed:', err)
      }
      document.body.removeChild(textArea)
    }

    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard
        .writeText(messageText)
        .then(setCopiedTransient)
        .catch(() => copyWithFallback())
    } else {
      copyWithFallback()
    }
  }

  return (
    <div className="cla-msg-actions" role="toolbar" aria-label="Message actions">
      <button
        type="button"
        className="cla-iconbtn"
        title={copyStatus === 'copied' ? 'Copied' : 'Copy message'}
        aria-label="Copy message"
        onClick={handleCopy}
      >
        {copyStatus === 'copied' ? <Check size={13} /> : <Copy size={13} />}
      </button>
      <button
        type="button"
        className="cla-iconbtn"
        title="Regenerate response"
        aria-label="Regenerate response"
        onClick={onRegenerate}
        disabled={regenerateDisabled}
      >
        <RotateCcw size={13} />
      </button>
      {pinBlock ? (
        <PinButton
          block={pinBlock}
          projectId={pinProjectId ?? null}
          sourceMessageId={pinSourceMessageId}
          sourceConversationId={pinSourceConversationId}
        />
      ) : null}
      {onShare ? (
        <button
          type="button"
          className="cla-iconbtn"
          title="Share this analysis"
          aria-label="Share this analysis"
          onClick={onShare}
          data-testid="message-share-btn"
        >
          <Share2 size={13} />
        </button>
      ) : null}
    </div>
  )
}
