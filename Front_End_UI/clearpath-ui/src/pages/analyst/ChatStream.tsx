import { useEffect, useRef, useState } from 'react'
import { Folder, Share2, Pin, BookmarkPlus } from 'lucide-react'
import type { Project } from '../../services/projectsApi'
import { conversationApi, type Conversation } from '../../services/conversationApi'
import type { FollowUpChip } from '../../types/analystBlocks'
import { LensMark } from '../../components/auth/LensMark'
import { MessageBubble, type AnalystMessage } from './MessageBubble'
import { Composer } from './Composer'
import { ShareConversationModal } from '../../components/messaging/ShareConversationModal'
import { SaveAsTemplateModal } from '../../components/templates/SaveAsTemplateModal'
import { RecurringPromptBanner } from './RecurringPromptBanner'
import { useToast } from '../../components/ui/Toast'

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
  const [shareOpen, setShareOpen] = useState(false)
  const [pinBusy, setPinBusy] = useState(false)
  const [saveTemplateOpen, setSaveTemplateOpen] = useState(false)
  // Set when the user clicks "Save as template" on a recurring-prompt
  // banner. Causes the modal to skip the per-conversation draft fetch
  // and use this string as the seed. Cleared on modal close.
  const [recurringSeed, setRecurringSeed] = useState<string | null>(null)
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
          {/* Promoted from the overflow menu — templates' main growth
              lever is discovery, so the action lives next to Pin/Share
              where new users will see it. Still requires an existing
              conversationId (can't template a fresh empty thread). */}
          <button
            type="button"
            className="cla-iconbtn"
            title="Save as template — re-run this analysis later, manually or on a schedule"
            disabled={!conversationId}
            onClick={() => {
              if (conversationId == null) return
              setSaveTemplateOpen(true)
            }}
            data-testid="conversation-save-as-template-btn"
            aria-label="Save as template"
          >
            <BookmarkPlus size={14} />
          </button>
          {/* Conversation overflow menu currently has no actions —
              Save as Template was promoted out to a visible iconbtn
              above so first-time users discover the feature. Wrapper
              kept (commented out) so future actions can re-add a menu
              without re-wiring the click-outside handler. */}
        </div>
      </div>

      {/* Phase 7 Track A3 — recurring-prompts banner. Mounts only when
          the backend detects a candidate prompt the user hasn't already
          templated or dismissed this session. Quietly unmounts when
          there's nothing to suggest. Click → opens the SaveAsTemplate
          modal with the detected prompt pre-filled as the seed. */}
      <RecurringPromptBanner
        onSavePrompt={(p) => {
          setRecurringSeed(p.representative_text)
          setSaveTemplateOpen(true)
        }}
      />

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

        {messages.map((msg) => {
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
          if (msg.parts.length === 0 && !hasWaitContext) return null
          return (
            <MessageBubble
              key={msg.id}
              message={msg}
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
          conversationSubtitle={
            messages.length > 0
              ? `${messages.filter((m) => m.role === 'assistant').length} response${
                  messages.filter((m) => m.role === 'assistant').length === 1
                    ? ''
                    : 's'
                } · ${messages.length} message${messages.length === 1 ? '' : 's'}`
              : null
          }
          anchorMessageId={(() => {
            // Public share-link rows require a message_id today (the
            // schema is per-message). Anchor to the LATEST assistant
            // message that has a persisted DB id (numeric). The public
            // page renders the whole conversation, not just this one
            // message — the anchor is only the row's FK.
            for (let i = messages.length - 1; i >= 0; i--) {
              const m = messages[i]
              if (m.role === 'assistant' && typeof m.id === 'number') {
                return m.id
              }
            }
            return null
          })()}
          messages={messages
            .filter((m) => m.role === 'assistant')
            .map((m) => ({
              conversationTitle: conversationTitle ?? '',
              projectName: project?.name ?? null,
              createdAt: m.timestamp,
              parts: m.parts,
            }))}
        />
      ) : null}

      {/* The modal renders for either path: a normal conversation-scoped
          save, or the recurring-prompts-banner override path (where
          conversationId may be null but recurringSeed is set). */}
      {(conversationId != null || recurringSeed != null) ? (
        <SaveAsTemplateModal
          isOpen={saveTemplateOpen}
          onClose={() => {
            setSaveTemplateOpen(false)
            setRecurringSeed(null)
          }}
          conversationId={conversationId}
          seedOverride={recurringSeed ?? undefined}
          onSaved={() => {
            toast.success('Saved as template — visible in the sidebar.')
            onConversationUpdated?.()
          }}
        />
      ) : null}
    </main>
  )
}
