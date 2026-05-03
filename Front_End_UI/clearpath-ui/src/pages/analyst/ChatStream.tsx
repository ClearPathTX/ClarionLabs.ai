import { useEffect, useRef, useState } from 'react'
import { Folder, Share2, Pin } from 'lucide-react'
import type { Project } from '../../services/projectsApi'
import { conversationApi, type Conversation } from '../../services/conversationApi'
import type { AnalystBlock, HeadlineBlock, MessagePart } from '../../types/analystBlocks'
import { LensMark } from '../../components/auth/LensMark'
import { MessageBubble, type AnalystMessage } from './MessageBubble'
import { BlockDispatcher } from './blocks/BlockDispatcher'
import { Composer } from './Composer'
import { ShareConversationModal } from '../../components/messaging/ShareConversationModal'

interface ChatStreamProps {
  project: Project | null
  conversationTitle: string | null
  conversationId: number | null
  /** Full conversation record so we can read `is_pinned` for the header pin button. */
  currentConversation?: Conversation | null
  messages: AnalystMessage[]
  input: string
  onInputChange: (v: string) => void
  onSend: () => void
  onStop: () => void
  isStreaming: boolean
  suggestionChips: string[]
  onChipClick: (chip: string) => void
  /** Per-message regenerate callback wired up by AnalystV3. */
  onRegenerate?: (messageId: string | number) => void
  /** Banner / notice rendered immediately above the composer (e.g. error retry). */
  composerBanner?: React.ReactNode
  /** Fired after a successful conversation patch so the parent can refresh sidebar lists. */
  onConversationUpdated?: () => void
  /**
   * Phase 3 (FE-C) deep-link target. When set (typically by a search-result
   * click), ChatStream scrolls the matching `[data-message-id]` node into
   * view, flashes it, and clears the ref. One-shot.
   */
  pendingScrollMessageIdRef?: React.MutableRefObject<number | null>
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
  currentConversation,
  messages,
  input,
  onInputChange,
  onSend,
  onStop,
  isStreaming,
  suggestionChips,
  onChipClick,
  onRegenerate,
  composerBanner,
  onConversationUpdated,
  pendingScrollMessageIdRef,
}: ChatStreamProps) {
  const streamRef = useRef<HTMLDivElement>(null)
  const [shareOpen, setShareOpen] = useState(false)
  const [pinBusy, setPinBusy] = useState(false)

  // Auto-scroll to the bottom as new content streams in. Suppressed when a
  // deep-link message scroll is pending so the user lands on the matched
  // message instead of getting yanked to the bottom.
  useEffect(() => {
    const el = streamRef.current
    if (!el) return
    if (pendingScrollMessageIdRef?.current != null) return
    el.scrollTop = el.scrollHeight
  }, [messages, pendingScrollMessageIdRef])

  // ── Deep-link scroll-to-message (FE-C) ──────────────────────────────
  // After messages render for the active conversation, if a target id was
  // stashed by AnalystV3, find the matching `[data-message-id]` node,
  // scroll it into view, and flash it briefly. The ref is cleared after
  // consumption so subsequent renders don't re-trigger the scroll. The
  // small setTimeout gives the DOM a beat to lay out blocks/markdown
  // before we measure positions.
  useEffect(() => {
    const target = pendingScrollMessageIdRef?.current
    if (target == null) return
    if (messages.length === 0) return
    // Only consume when the target message is actually present in the
    // current message list — otherwise the conversation might still be
    // loading and we should wait one more render.
    const exists = messages.some((m) => m.id === target)
    if (!exists) return
    const handle = window.setTimeout(() => {
      const node = streamRef.current?.querySelector<HTMLElement>(
        `[data-message-id="${target}"]`
      )
      if (!node) return
      node.scrollIntoView({ block: 'center', behavior: 'smooth' })
      node.classList.add('cla-msg-flash')
      window.setTimeout(() => {
        node.classList.remove('cla-msg-flash')
      }, 1500)
    }, 100)
    if (pendingScrollMessageIdRef) {
      pendingScrollMessageIdRef.current = null
    }
    return () => window.clearTimeout(handle)
  }, [messages, pendingScrollMessageIdRef])

  const hero = findHeroHeadline(messages)
  const heroBlockId = hero?.block.block_id
  const isPinned = currentConversation?.is_pinned ?? false

  const handleTogglePin = async () => {
    if (conversationId == null || pinBusy) return
    setPinBusy(true)
    try {
      await conversationApi.togglePin(conversationId, !isPinned)
      onConversationUpdated?.()
    } catch (err) {
      // eslint-disable-next-line no-console
      console.error('Toggle pin failed:', err)
    } finally {
      setPinBusy(false)
    }
  }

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
          <button
            type="button"
            className={`cla-actbtn${isPinned ? ' cla-actbtn-primary' : ''}`}
            title={isPinned ? 'Unpin conversation' : 'Pin conversation'}
            disabled={!conversationId || pinBusy}
            onClick={handleTogglePin}
          >
            <Pin
              size={12}
              fill={isPinned ? 'currentColor' : 'none'}
              strokeWidth={isPinned ? 2.2 : 1.8}
            />
            {isPinned ? 'Pinned' : 'Pin'}
          </button>
          <button
            type="button"
            className="cla-iconbtn"
            title="Share"
            disabled={!conversationId}
            onClick={() => setShareOpen(true)}
          >
            <Share2 size={14} />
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
              sourceMessageId={
                typeof hero.messageId === 'number' ? hero.messageId : undefined
              }
              sourceConversationId={conversationId ?? undefined}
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
              messageId={typeof msg.id === 'number' ? msg.id : undefined}
              projectId={project?.id ?? null}
              conversationId={conversationId}
              onRegenerate={onRegenerate}
              regenerateDisabled={isStreaming}
              onChipClick={onChipClick}
            />
          )
        })}
      </div>

      {composerBanner}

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

      {conversationId != null ? (
        <ShareConversationModal
          isOpen={shareOpen}
          onClose={() => setShareOpen(false)}
          conversationId={conversationId}
          conversationTitle={conversationTitle ?? ''}
        />
      ) : null}
    </main>
  )
}
