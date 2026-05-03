import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { AnalystBlock, MessagePart } from '../../types/analystBlocks'
import { BlockDispatcher } from './blocks/BlockDispatcher'
import { MessageActionRow } from './MessageActionRow'
import { sortPartsByPyramid } from './blockOrdering'
import { featureFlags } from '../../lib/featureFlags'

export interface AnalystMessage {
  id: string | number
  role: 'user' | 'assistant'
  /** Ordered list of text + block parts, the way the backend emits them. */
  parts: MessagePart[]
  error?: boolean
  timestamp?: string
  toolsStatus?: string | null
  /** Contextual follow-up chips populated after the assistant turn finishes. */
  followUpChips?: string[]
}

interface MessageBubbleProps {
  message: AnalystMessage
  projectId: number | null
  conversationId?: number | null
  /**
   * Persistent (DB) message id. Applied as `data-message-id` to the outer
   * wrapper so ChatStream's deep-link scroll handler can locate the node.
   * Streaming-in-progress messages (string ids) leave this undefined,
   * which is fine — the attribute simply won't render.
   */
  messageId?: number
  /** Callback for the per-message Regenerate button. Only invoked on assistant messages. */
  onRegenerate?: (messageId: string | number) => void
  /** Disabled state for Regenerate (e.g. while a stream is in flight). */
  regenerateDisabled?: boolean
  /** Click handler for follow-up chips — drops chip text into the composer. */
  onChipClick?: (text: string) => void
}

function formatTime(ts?: string): string {
  if (!ts) return ''
  try {
    const d = new Date(ts)
    return d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
  } catch {
    return ''
  }
}

/** Stitch together every text part into a single plain-text string for copy. */
function partsToPlainText(parts: MessagePart[]): string {
  return parts
    .filter((p) => p.kind === 'text')
    .map((p) => (p as { kind: 'text'; text: string }).text)
    .join('\n')
    .trim()
}

export function MessageBubble({
  message,
  projectId,
  conversationId,
  messageId,
  onRegenerate,
  regenerateDisabled,
  onChipClick,
}: MessageBubbleProps) {
  const isUser = message.role === 'user'
  const isAssistant = message.role === 'assistant'

  return (
    <div
      className={`cla-msg ${isUser ? 'cla-msg-user' : 'cla-msg-assistant'}`}
      data-message-id={messageId}
    >
      <div className={`cla-av ${isAssistant ? 'cla-av-clarion' : 'cla-av-user'}`}>
        {isAssistant ? 'C' : 'You'.charAt(0)}
      </div>
      <div className="cla-msg-body">
        <div className="cla-msg-head">
          <b>{isAssistant ? 'Clarion' : 'You'}</b>
          {message.timestamp ? (
            <span className="cla-msg-time">{formatTime(message.timestamp)}</span>
          ) : null}
        </div>
        {isAssistant && message.toolsStatus ? (
          <div className="cla-tools-strip">
            <span className="spin" />
            {message.toolsStatus}
          </div>
        ) : null}
        <div className="cla-msg-prose">
          {(featureFlags.analystPhase2
            ? sortPartsByPyramid(message.parts)
            : message.parts
          ).map((part, idx) => {
            if (part.kind === 'text') {
              if (!part.text) return null
              return (
                <ReactMarkdown key={idx} remarkPlugins={[remarkGfm]}>
                  {part.text}
                </ReactMarkdown>
              )
            }
            const block = part.block as AnalystBlock
            return (
              <BlockDispatcher
                key={block.block_id || idx}
                block={block}
                projectId={projectId}
                sourceMessageId={typeof message.id === 'number' ? message.id : undefined}
                sourceConversationId={conversationId ?? undefined}
              />
            )
          })}
        </div>
        {isAssistant && onRegenerate ? (
          <MessageActionRow
            messageText={partsToPlainText(message.parts)}
            onRegenerate={() => onRegenerate(message.id)}
            regenerateDisabled={regenerateDisabled}
          />
        ) : null}
        {isAssistant && message.followUpChips && message.followUpChips.length > 0 ? (
          <div className="cla-msg-followups">
            {message.followUpChips.map((chip) => (
              <button
                key={chip}
                type="button"
                className="cla-chip"
                onClick={() => onChipClick?.(chip)}
              >
                {chip}
              </button>
            ))}
          </div>
        ) : null}
      </div>
    </div>
  )
}
