import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { AnalystBlock, MessagePart } from '../../types/analystBlocks'
import { BlockDispatcher } from './blocks/BlockDispatcher'

export interface AnalystMessage {
  id: string | number
  role: 'user' | 'assistant'
  /** Ordered list of text + block parts, the way the backend emits them. */
  parts: MessagePart[]
  error?: boolean
  timestamp?: string
  toolsStatus?: string | null
}

interface MessageBubbleProps {
  message: AnalystMessage
  projectId: number | null
  projectName?: string | null
  conversationId?: number | null
  /** Forwarded to PinButton via BlockDispatcher — opens the right rail. */
  onViewPinned?: () => void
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

export function MessageBubble({
  message,
  projectId,
  projectName,
  conversationId,
  onViewPinned,
}: MessageBubbleProps) {
  const isUser = message.role === 'user'
  const isAssistant = message.role === 'assistant'

  return (
    <div className={`cla-msg ${isUser ? 'cla-msg-user' : 'cla-msg-assistant'}`}>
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
          {message.parts.map((part, idx) => {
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
                projectName={projectName}
                sourceMessageId={typeof message.id === 'number' ? message.id : undefined}
                sourceConversationId={conversationId ?? undefined}
                onViewPinned={onViewPinned}
              />
            )
          })}
        </div>
      </div>
    </div>
  )
}
