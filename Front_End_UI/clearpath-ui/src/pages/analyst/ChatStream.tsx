import { useEffect, useRef, useState } from 'react'
import { Folder, Share2, Pin, MoreHorizontal, BookmarkPlus } from 'lucide-react'
import type { Project } from '../../services/projectsApi'
import { conversationApi, type Conversation } from '../../services/conversationApi'
import type {
  AnalystBlock,
  ComparisonSummaryBlock,
  FollowUpChip,
  HeadlineBlock,
  MessagePart,
  TrendSummaryBlock,
} from '../../types/analystBlocks'
import { LensMark } from '../../components/auth/LensMark'
import { MessageBubble, type AnalystMessage } from './MessageBubble'
import { BlockDispatcher } from './blocks/BlockDispatcher'
import { Composer } from './Composer'
import { ShareConversationModal } from '../../components/messaging/ShareConversationModal'
import { SaveAsTemplateModal } from '../../components/templates/SaveAsTemplateModal'
import { useToast } from '../../components/ui/Toast'
import { featureFlags } from '../../lib/featureFlags'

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
  /** Phase 5 Track C1 — handler for backend-emitted typed chips. Forwarded
   *  to MessageBubble; AnalystV3 wires it to handleTypedChipClick. */
  onTypedChipClick?: (chip: FollowUpChip) => void
  /** Per-message regenerate callback wired up by AnalystV3. */
  onRegenerate?: (messageId: string | number) => void
  /** Phase 1 Track C — time-window adjustment on a previous user
   *  message. Replays the turn with the new range. */
  onChangeTimeWindow?: (
    messageId: string | number,
    start: string,
    end: string
  ) => void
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
  /** Phase 4 Track C — forwarded to PinButton via BlockDispatcher.
   *  AnalystV3 wires it to uncollapse the KnowledgeCanvas and scroll to
   *  the new pin. */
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

/**
 * Phase 2 — intent-aware hero selection. Walks the latest assistant
 * message's blocks and prefers, in order:
 *   1. comparison_summary
 *   2. trend_summary
 *   3. headline (legacy hero behavior)
 *
 * KeyTakeaways is intentionally NOT hoisted — the slab + bullet eyebrow
 * IS its own visual focal point, and lifting it out of the message body
 * breaks the "Clarion's read first, then receipts" rhythm we want.
 *
 * Walks message-by-message most-recent → oldest, but within a single
 * message returns the FIRST priority match — so a comparison hero
 * always beats a trend hero in the same message.
 */
function findHeroBlock(messages: AnalystMessage[]): {
  block: HeadlineBlock | ComparisonSummaryBlock | TrendSummaryBlock
  messageId: string | number
} | null {
  for (let i = messages.length - 1; i >= 0; i--) {
    const msg = messages[i]
    if (msg.role !== 'assistant') continue

    let comparison: ComparisonSummaryBlock | null = null
    let trend: TrendSummaryBlock | null = null
    let headline: HeadlineBlock | null = null

    for (const part of msg.parts) {
      if (part.kind !== 'block') continue
      const block = part.block as AnalystBlock
      if (block.block_type === 'comparison_summary' && !comparison) {
        comparison = block as ComparisonSummaryBlock
      } else if (block.block_type === 'trend_summary' && !trend) {
        trend = block as TrendSummaryBlock
      } else if (block.block_type === 'headline' && !headline) {
        headline = block as HeadlineBlock
      }
    }

    if (comparison) return { block: comparison, messageId: msg.id }
    if (trend) return { block: trend, messageId: msg.id }
    if (headline) return { block: headline, messageId: msg.id }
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
  onTypedChipClick,
  onRegenerate,
  onChangeTimeWindow,
  composerBanner,
  onConversationUpdated,
  pendingScrollMessageIdRef,
  onViewPinned,
}: ChatStreamProps) {
  const streamRef = useRef<HTMLDivElement>(null)
  const overflowMenuRef = useRef<HTMLDivElement>(null)
  const [shareOpen, setShareOpen] = useState(false)
  const [pinBusy, setPinBusy] = useState(false)
  const [overflowOpen, setOverflowOpen] = useState(false)
  const [saveTemplateOpen, setSaveTemplateOpen] = useState(false)
  // Whether the user is "stuck to the bottom" — auto-scroll respects this.
  // Flipped false when the user scrolls up while content is streaming.
  const [stuckToBottom, setStuckToBottom] = useState(true)
  const toast = useToast()

  // Track whether the user is near the bottom (within ~120px). Only then do
  // we auto-scroll on new content. Otherwise leave them anchored where they
  // are and show a "↓ jump to latest" pill they can click to catch up.
  useEffect(() => {
    const el = streamRef.current
    if (!el) return
    const onScroll = () => {
      const distanceFromBottom =
        el.scrollHeight - el.scrollTop - el.clientHeight
      setStuckToBottom(distanceFromBottom < 120)
    }
    el.addEventListener('scroll', onScroll, { passive: true })
    return () => el.removeEventListener('scroll', onScroll)
  }, [])

  // Auto-scroll to the bottom as new content streams in — only if the user
  // is already near the bottom. Suppressed when a deep-link message scroll
  // is pending so the user lands on the matched message instead of getting
  // yanked to the bottom.
  useEffect(() => {
    const el = streamRef.current
    if (!el) return
    if (pendingScrollMessageIdRef?.current != null) return
    if (!stuckToBottom) return
    el.scrollTop = el.scrollHeight
  }, [messages, pendingScrollMessageIdRef, stuckToBottom])

  const jumpToLatest = () => {
    const el = streamRef.current
    if (!el) return
    el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' })
    setStuckToBottom(true)
  }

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

  const hero = featureFlags.analystPhase2
    ? findHeroBlock(messages)
    : findHeroHeadline(messages)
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

  // Close the overflow menu when the user clicks outside or presses Escape.
  // Mounted only while the menu is open so the document listener is cheap.
  useEffect(() => {
    if (!overflowOpen) return
    const onPointer = (e: MouseEvent) => {
      const node = overflowMenuRef.current
      if (node && !node.contains(e.target as Node)) {
        setOverflowOpen(false)
      }
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOverflowOpen(false)
    }
    document.addEventListener('mousedown', onPointer)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onPointer)
      document.removeEventListener('keydown', onKey)
    }
  }, [overflowOpen])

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
          <div ref={overflowMenuRef} className="cla-conv-overflow-wrap">
            <button
              type="button"
              className="cla-iconbtn"
              title="More actions"
              aria-haspopup="menu"
              aria-expanded={overflowOpen}
              disabled={!conversationId}
              onClick={() => setOverflowOpen((v) => !v)}
              data-testid="conversation-overflow-btn"
            >
              <MoreHorizontal size={14} />
            </button>
            {overflowOpen ? (
              <div
                className="cla-conv-overflow-menu"
                role="menu"
                data-testid="conversation-overflow-menu"
              >
                <button
                  type="button"
                  className="cla-conv-overflow-item"
                  role="menuitem"
                  disabled={!conversationId}
                  onClick={() => {
                    setOverflowOpen(false)
                    if (conversationId == null) return
                    setSaveTemplateOpen(true)
                  }}
                  data-testid="conversation-save-as-template-item"
                >
                  <BookmarkPlus size={12} aria-hidden="true" />
                  <span>Save as template</span>
                </button>
              </div>
            ) : null}
          </div>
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
          // Keep the bubble visible during the wait state even when no
          // parts have rendered yet — the intent line, tool-progress
          // chips, and analyzing/synthesis pill all live above the
          // parts and are meaningful on their own. Without this guard
          // an assistant message can return null between the time
          // toolsStatus is cleared and the first part lands.
          const hasWaitContext =
            !!msg.toolsStatus ||
            !!msg.intentLine ||
            (msg.toolPhases && msg.toolPhases.length > 0) ||
            msg.analyzing === true ||
            (msg.revealQueue && msg.revealQueue.length > 0)
          if (partsToRender.length === 0 && !hasWaitContext) return null
          return (
            <MessageBubble
              key={msg.id}
              message={{ ...msg, parts: partsToRender }}
              messageId={typeof msg.id === 'number' ? msg.id : undefined}
              projectId={project?.id ?? null}
              projectName={project?.name ?? null}
              conversationId={conversationId}
              conversationTitle={conversationTitle}
              onRegenerate={onRegenerate}
              regenerateDisabled={isStreaming}
              onChipClick={onChipClick}
              onTypedChipClick={onTypedChipClick}
              onChangeTimeWindow={onChangeTimeWindow}
              timeWindowDisabled={isStreaming}
              onViewPinned={onViewPinned}
            />
          )
        })}
      </div>

      {/* Jump-to-latest pill — only shown when the user is scrolled up while
          new content is streaming in. Clicking smooth-scrolls them back to
          the bottom and re-engages the auto-scroll. */}
      {!stuckToBottom && isStreaming ? (
        <button
          type="button"
          className="cla-jump-to-latest"
          onClick={jumpToLatest}
          aria-label="Jump to latest"
        >
          ↓ New content
        </button>
      ) : null}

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

      {conversationId != null ? (
        <SaveAsTemplateModal
          isOpen={saveTemplateOpen}
          onClose={() => setSaveTemplateOpen(false)}
          conversationId={conversationId}
          onSaved={() => {
            toast.success('Saved as template — visible in the sidebar.')
            // Bumping the sidebar refreshToken is owned by AnalystV3; the
            // existing onConversationUpdated hook re-pulls thread state and
            // is the closest analogue. The TemplatesSection polls on its
            // own `refreshToken` from the same parent, so AnalystV3 will
            // wire that in via the next refresh tick.
            onConversationUpdated?.()
          }}
        />
      ) : null}
    </main>
  )
}
