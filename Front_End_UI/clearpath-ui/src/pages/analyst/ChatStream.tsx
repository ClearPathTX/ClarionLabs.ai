import { useEffect, useRef } from 'react'
import { Folder, Share2, MoreHorizontal, Pin } from 'lucide-react'
import type { Project } from '../../services/projectsApi'
import type { AnalystBlock, HeadlineBlock, MessagePart } from '../../types/analystBlocks'
import { LensMark } from '../../components/auth/LensMark'
import { MessageBubble, type AnalystMessage } from './MessageBubble'
import { BlockDispatcher } from './blocks/BlockDispatcher'
import { Composer } from './Composer'

interface ChatStreamProps {
  project: Project | null
  conversationTitle: string | null
  conversationId: number | null
  messages: AnalystMessage[]
  input: string
  onInputChange: (v: string) => void
  onSend: () => void
  onStop: () => void
  isStreaming: boolean
  suggestionChips: string[]
  onChipClick: (chip: string) => void
  /** Forwarded to PinButton via BlockDispatcher — wired by AnalystV3 to
   *  uncollapse the KnowledgeCanvas and scroll to the new pin. */
  onViewPinned?: () => void
}

function findHeroHeadline(messages: AnalystMessage[]): {
  block: HeadlineBlock
  messageId: string | number
} | null {
  // Walk most-recent → oldest, skipping the message currently being streamed
  // until it has a headline.
  for (let i = messages.length - 1; i >= 0; i--) {
    const msg = messages[i]
    if (msg.role !== 'assistant') continue
    for (const part of msg.parts) {
      if (part.kind !== 'block') continue
      const block = part.block as AnalystBlock
      if (block.block_type === 'headline') {
        return { block: block as HeadlineBlock, messageId: msg.id }
      }
    }
  }
  return null
}

function extractPartsExcludingHero(
  msg: AnalystMessage,
  heroBlockId?: string
): MessagePart[] {
  if (!heroBlockId) return msg.parts
  // Only the first headline block of the latest assistant message is lifted
  // to the hero slot; subsequent headline blocks render inline.
  return msg.parts.filter(
    (p) => p.kind !== 'block' || (p.block as AnalystBlock).block_id !== heroBlockId
  )
}

export function ChatStream({
  project,
  conversationTitle,
  conversationId,
  messages,
  input,
  onInputChange,
  onSend,
  onStop,
  isStreaming,
  suggestionChips,
  onChipClick,
  onViewPinned,
}: ChatStreamProps) {
  const streamRef = useRef<HTMLDivElement>(null)

  // Auto-scroll to the bottom as new content streams in.
  useEffect(() => {
    const el = streamRef.current
    if (!el) return
    el.scrollTop = el.scrollHeight
  }, [messages])

  const hero = findHeroHeadline(messages)
  const heroBlockId = hero?.block.block_id

  return (
    <main className="cla-chat">
      <div className="cla-chat-head">
        <div className="cla-chat-hdleft">
          {/* Brand lockup lives here — always visible since the chat
              column never collapses. The animated LensMark + gradient
              wordmark is the analyst surface's identity moment. */}
          <div className="cla-chat-brand">
            <LensMark animated size={26} ink="var(--ink)" />
            <span className="cla-brand-wordmark">Clarion</span>
          </div>
          <span className="cla-chat-brand-sep" aria-hidden />
          <div className="cla-chat-crumb">
            <span className="cla-chat-crumb-eyebrow">
              <Folder size={11} style={{ marginRight: 6 }} />
              {project?.name ? 'Project' : 'Inbox'}
            </span>
            <b>{project?.name ?? 'Unsorted'}</b>
            {conversationTitle ? (
              <>
                <span className="cla-chat-crumb-sep">/</span>
                <span style={{ color: 'var(--ink)', fontWeight: 500 }}>
                  {conversationTitle}
                </span>
              </>
            ) : null}
          </div>
        </div>
        <div className="cla-chat-hdright">
          <button className="cla-actbtn" title="Pin conversation" disabled={!conversationId}>
            <Pin size={12} /> Pin
          </button>
          <button className="cla-iconbtn" title="Share" disabled={!conversationId}>
            <Share2 size={14} />
          </button>
          <button className="cla-iconbtn" title="More">
            <MoreHorizontal size={14} />
          </button>
        </div>
      </div>

      <div ref={streamRef} className="cla-chat-stream">
        {messages.length === 0 && !isStreaming ? (
          <div className="cla-chat-empty">
            <div className="cla-chat-empty-inner">
              <h3>
                {project
                  ? `How can I help with ${project.name}?`
                  : 'What do you want to dig into?'}
              </h3>
              <p>
                Ask about campaigns, leads, keywords, CPL, the Salesforce funnel, call patterns —
                Clarion pulls live data from every source you&rsquo;ve connected.
              </p>
            </div>
          </div>
        ) : null}

        {hero ? (
          <div style={{ marginBottom: 22 }}>
            <BlockDispatcher
              block={hero.block}
              projectId={project?.id ?? null}
              projectName={project?.name ?? null}
              sourceMessageId={
                typeof hero.messageId === 'number' ? hero.messageId : undefined
              }
              sourceConversationId={conversationId ?? undefined}
              onViewPinned={onViewPinned}
            />
          </div>
        ) : null}

        {messages.map((msg) => {
          const partsToRender = extractPartsExcludingHero(msg, heroBlockId)
          if (partsToRender.length === 0 && !msg.toolsStatus) return null
          return (
            <MessageBubble
              key={msg.id}
              message={{ ...msg, parts: partsToRender }}
              projectId={project?.id ?? null}
              projectName={project?.name ?? null}
              conversationId={conversationId}
              onViewPinned={onViewPinned}
            />
          )
        })}
      </div>

      <Composer
        value={input}
        onChange={onInputChange}
        onSend={onSend}
        onStop={onStop}
        isStreaming={isStreaming}
        chips={messages.length === 0 ? suggestionChips : []}
        onChipClick={onChipClick}
        placeholder={
          project
            ? `Ask about ${project.name}…`
            : 'Ask about campaigns, leads, keywords…'
        }
      />
    </main>
  )
}
