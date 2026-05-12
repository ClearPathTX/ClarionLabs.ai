import { useState, type ReactNode } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type {
  AnalystBlock,
  ComparisonSummaryBlock,
  FollowUpChip,
  FollowUpChipsBlock,
  HeadlineBlock,
  KeyTakeawaysBlock,
  MessagePart,
  TrendSummaryBlock,
} from '../../types/analystBlocks'
import { BlockDispatcher } from './blocks/BlockDispatcher'
import { CollapsibleBlock } from './blocks/CollapsibleBlock'
import { KeyTakeawaysBlockView } from './blocks/KeyTakeawaysBlockView'
import { MessageActionRow } from './MessageActionRow'
import { MessageChipRow } from './MessageChipRow'
import { TimeWindowChip } from './TimeWindowChip'
import {
  ToolsProgressChip,
  type ToolPhase,
} from './ToolsProgressChip'
import { sortPartsByPyramid } from './blockOrdering'
import { featureFlags } from '../../lib/featureFlags'
import { MessageNoteList } from '../../components/notes/MessageNoteList'
import { MessageNoteComposer } from '../../components/notes/MessageNoteComposer'
import { ShareAnalysisModal } from '../../components/share/ShareAnalysisModal'

export interface AnalystMessage {
  id: string | number
  role: 'user' | 'assistant'
  /** Ordered list of text + block parts, the way the backend emits them. */
  parts: MessagePart[]
  error?: boolean
  timestamp?: string
  toolsStatus?: string | null
  /** Phase 1 Track C — phased tool-call states for the assistant message
   *  while the SSE stream is in-flight. Drives ToolsProgressChip. */
  toolPhases?: ToolPhase[]
  /** Phase 1 Track C — true while the LLM is streaming text (after all
   *  tool fetches complete). Drives the "Analyzing..." pill. */
  analyzing?: boolean
  /** Phase 1 Track C — resolved date range for this user turn, echoed
   *  by the analyst via the time_window SSE event. Drives the
   *  TimeWindowChip under the user message. */
  dateRange?: { start: string; end: string }
  /** Contextual follow-up chips populated after the assistant turn finishes. */
  followUpChips?: string[]
  /** First-message framing line emitted by the backend's intent
   *  classifier ("Let me pull your Google Ads data."). Rendered
   *  immediately under the assistant avatar from t=0 — long before the
   *  deliberate-reveal of structured blocks begins. */
  intentLine?: string
  /** Buffer for blocks + text that arrived during the SSE stream but
   *  haven't been revealed yet. The deliberate-reveal animator drains
   *  this into `parts` with paced timing once `response_complete` fires.
   *  An empty/missing buffer means the message has already played out
   *  (either because reveal finished or this message was persisted from
   *  the DB rather than mid-stream). */
  revealQueue?: MessagePart[]
}

interface MessageBubbleProps {
  message: AnalystMessage
  projectId: number | null
  projectName?: string | null
  conversationId?: number | null
  /** Phase 10 Track B2 — surfaced in the Share-this-analysis modal as the
   *  PDF document title and the suggested filename slug. */
  conversationTitle?: string | null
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
  /** Phase 5 Track C1 — click handler for backend-emitted typed chips
   *  (FollowUpChip). When unset, the bubble falls back to onChipClick
   *  with the chip's prefilled_query (no DataPointer routing). */
  onTypedChipClick?: (chip: FollowUpChip) => void
  /** Phase 1 Track C — fired when the user adjusts the time-window chip
   *  on a user message; parent re-runs the stream with the new range. */
  onChangeTimeWindow?: (
    messageId: string | number,
    start: string,
    end: string
  ) => void
  /** Disable time-window chip while another stream is in flight. */
  timeWindowDisabled?: boolean
  /** Phase 4 Track C — forwarded to PinButton via BlockDispatcher.
   *  AnalystV3 wires it to open the right rail. */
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

/** Stitch together every text part into a single plain-text string for copy. */
function partsToPlainText(parts: MessagePart[]): string {
  return parts
    .filter((p) => p.kind === 'text')
    .map((p) => (p as { kind: 'text'; text: string }).text)
    .join('\n')
    .trim()
}

/**
 * Decide whether a block should be wrapped in <CollapsibleBlock>. Returns
 * null when the block stays inline (always visible: headline, takeaways,
 * KPI, chart, comparison/trend, conversational frame, follow-up chips).
 * Returns a label/hint pair when the block is supporting evidence that
 * should hide behind a disclosure by default.
 *
 * The aggressive-collapse rule from the ClickUp redesign: only the
 * verdict + headline KPIs + 1 chart are visible at first glance. Tables,
 * recommendations, data summary, and methodology all collapse.
 */
function collapsibleSpec(
  block: AnalystBlock,
): { label: string; hint?: string } | null {
  switch (block.block_type) {
    case 'table': {
      const rows = block.rows?.length ?? 0
      const title = block.title || 'Details'
      return { label: title, hint: rows ? `${rows} rows` : undefined }
    }
    case 'recommendations': {
      const n = block.items?.length ?? 0
      return {
        label: block.title || 'Recommendations',
        hint: n ? `${n} suggested` : undefined,
      }
    }
    case 'data_summary':
      return { label: 'Data sources & freshness' }
    case 'methodology_callout':
      return { label: 'Methodology note' }
    default:
      return null
  }
}

export function MessageBubble({
  message,
  projectId,
  projectName,
  conversationId,
  conversationTitle,
  messageId,
  onRegenerate,
  regenerateDisabled,
  onChipClick,
  onTypedChipClick,
  onChangeTimeWindow,
  timeWindowDisabled,
  onViewPinned,
}: MessageBubbleProps) {
  const isUser = message.role === 'user'
  const isAssistant = message.role === 'assistant'

  // Phase 7 Track B4 — refresh token bumped by the inline-note composer
  // each time it commits a new note. <MessageNoteList> watches it.
  const [notesRefreshToken, setNotesRefreshToken] = useState(0)
  // Phase 10 Track B2 — share-this-analysis modal open state. Only opens
  // for assistant messages with a persisted DB id (numeric).
  const [shareOpen, setShareOpen] = useState(false)

  // Phase 5 Track C1 — prefer the backend-emitted FollowUpChipsBlock
  // over the legacy heuristic (`message.followUpChips`). The block lands
  // in `message.parts` like any other block; we surface it inline below
  // the bubble instead of as a standalone card.
  const backendChips: FollowUpChip[] | null = isAssistant
    ? (() => {
        for (const part of message.parts) {
          if (part.kind !== 'block') continue
          const block = part.block as AnalystBlock
          if (block.block_type === 'follow_up_chips') {
            return (block as FollowUpChipsBlock).chips
          }
        }
        return null
      })()
    : null

  // Phase 1 Track C — if the assistant message has tool phases or an
  // analyzing flag, render the new ToolsProgressChip in place of the
  // legacy single-string strip. Falls back to the legacy strip whenever
  // the new fields are absent (e.g. replay-from-DB messages).
  const hasProgressChip =
    isAssistant &&
    ((message.toolPhases && message.toolPhases.length > 0) ||
      message.analyzing === true)

  // Reserve the top "Clarion's read" slot while the real headline/takeaways
  // block is still being assembled. Without this, KPI/table blocks stream in
  // first and the verdict pops in last, which reads out-of-order. The
  // placeholder occupies the top slot from t=0 and is replaced atomically
  // once the real block arrives.
  const isStreamingAssistant = isAssistant && hasProgressChip
  const hasRealHeadline = isAssistant && message.parts.some((p) => {
    if (p.kind !== 'block') return false
    const t = (p.block as AnalystBlock).block_type
    return t === 'headline' || t === 'takeaways' ||
      t === 'comparison_summary' || t === 'trend_summary'
  })
  const showHeadlinePlaceholder = isStreamingAssistant && !hasRealHeadline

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
        {isAssistant && message.intentLine ? (
          <p className="cla-intent-line">{message.intentLine}</p>
        ) : null}
        {hasProgressChip ? (
          <ToolsProgressChip
            phases={message.toolPhases ?? []}
            analyzing={message.analyzing === true}
          />
        ) : isAssistant && message.toolsStatus ? (
          <div className="cla-tools-strip">
            <span className="spin" />
            {message.toolsStatus}
          </div>
        ) : null}
        <div className="cla-msg-prose">
          {showHeadlinePlaceholder ? (
            <div className="cla-headline cla-headline-placeholder" aria-busy="true">
              <div className="cla-headline-head">
                <span className="cla-headline-eyebrow">
                  CLARION&rsquo;S READ
                  <span className="cla-headline-eyebrow-meta">
                    <span className="cla-headline-skeleton-pill" />
                  </span>
                </span>
              </div>
              <div className="cla-headline-skeleton-title">
                <span className="cla-headline-skeleton-bar" style={{ width: '38%' }} />
                <span className="cla-headline-skeleton-bar" style={{ width: '64%' }} />
              </div>
            </div>
          ) : null}
          {(() => {
            // Hero blocks (headline / comparison_summary / trend_summary)
            // and the takeaways block get merged into a single combined
            // "Clarion's read" slab when both exist in the same response.
            // The hero supplies the visual lede (chart/timeline/punchy
            // number); takeaways supplies the verdict line + bullets.
            // Both render inside one .cla-takeaways card so the user has
            // a single, anchored Clarion's read per response.
            //
            // When only a hero exists with no takeaways: render the hero
            // alone (typical mid-stream, before takeaways arrives). When
            // only takeaways exists with no hero (kpi_check intent
            // typically): render takeaways alone.
            const HERO_TYPES = new Set([
              'headline',
              'comparison_summary',
              'trend_summary',
            ])
            let heroBlock:
              | HeadlineBlock
              | ComparisonSummaryBlock
              | TrendSummaryBlock
              | null = null
            let takeawaysBlock: KeyTakeawaysBlock | null = null
            for (const p of message.parts) {
              if (p.kind !== 'block') continue
              const b = p.block as AnalystBlock
              if (!heroBlock && HERO_TYPES.has(b.block_type)) {
                heroBlock = b as
                  | HeadlineBlock
                  | ComparisonSummaryBlock
                  | TrendSummaryBlock
              } else if (!takeawaysBlock && b.block_type === 'takeaways') {
                takeawaysBlock = b as KeyTakeawaysBlock
              }
            }
            // Filter out the hero (it's either merged into takeaways
            // below, or it's the lone "read" block when no takeaways
            // arrived yet). Also filter takeaways since we render it
            // explicitly via the merged slab.
            const filteredParts = message.parts.filter((p) => {
              if (p.kind !== 'block') return true
              const t = (p.block as AnalystBlock).block_type
              if (HERO_TYPES.has(t)) return false
              if (t === 'takeaways') return false
              return true
            })
            const ordered = featureFlags.analystPhase2
              ? sortPartsByPyramid(filteredParts)
              : filteredParts
            // Build the merged slab. If we have a takeaways block, render
            // it with the hero nested inside. If we only have a hero,
            // render it through the dispatcher (its own card). If
            // neither, nothing.
            const sourceMessageId =
              typeof message.id === 'number' ? message.id : undefined
            let read: ReactNode | null = null
            if (takeawaysBlock) {
              read = (
                <KeyTakeawaysBlockView
                  key={takeawaysBlock.block_id}
                  block={takeawaysBlock}
                  hero={heroBlock}
                  projectId={projectId}
                  sourceMessageId={sourceMessageId}
                  sourceConversationId={conversationId ?? undefined}
                />
              )
            } else if (heroBlock) {
              read = (
                <BlockDispatcher
                  key={heroBlock.block_id}
                  block={heroBlock}
                  projectId={projectId}
                  projectName={projectName}
                  sourceMessageId={sourceMessageId}
                  sourceConversationId={conversationId ?? undefined}
                  onViewPinned={onViewPinned}
                />
              )
            }
            return (
              <>
                {read}
                {ordered.map((part, idx) => {
                  if (part.kind === 'text') {
                    if (!part.text) return null
                    return (
                      <ReactMarkdown key={idx} remarkPlugins={[remarkGfm]}>
                        {part.text}
                      </ReactMarkdown>
                    )
                  }
                  const block = part.block as AnalystBlock
                  const dispatcher = (
                    <BlockDispatcher
                      key={block.block_id || idx}
                      block={block}
                      projectId={projectId}
                      projectName={projectName}
                      sourceMessageId={sourceMessageId}
                      sourceConversationId={conversationId ?? undefined}
                      onViewPinned={onViewPinned}
                    />
                  )
                  const collapse = collapsibleSpec(block)
                  if (!collapse) return dispatcher
                  return (
                    <CollapsibleBlock
                      key={block.block_id || idx}
                      label={collapse.label}
                      hint={collapse.hint}
                    >
                      {dispatcher}
                    </CollapsibleBlock>
                  )
                })}
              </>
            )
          })()}
        </div>
        {isUser && message.dateRange ? (
          <MessageChipRow align="end">
            <TimeWindowChip
              start={message.dateRange.start}
              end={message.dateRange.end}
              onChangeRange={(start, end) =>
                onChangeTimeWindow?.(message.id, start, end)
              }
              disabled={timeWindowDisabled || !onChangeTimeWindow}
            />
          </MessageChipRow>
        ) : null}
        {isAssistant && onRegenerate ? (
          <MessageActionRow
            messageText={partsToPlainText(message.parts)}
            onRegenerate={() => onRegenerate(message.id)}
            regenerateDisabled={regenerateDisabled}
            onShare={
              typeof messageId === 'number'
                ? () => setShareOpen(true)
                : undefined
            }
          />
        ) : null}
        {isAssistant && typeof messageId === 'number' ? (
          <ShareAnalysisModal
            isOpen={shareOpen}
            onClose={() => setShareOpen(false)}
            messageId={messageId}
            message={{
              conversationTitle: conversationTitle || 'Shared analysis',
              projectName: projectName ?? null,
              createdAt: message.timestamp,
              parts: message.parts,
            }}
          />
        ) : null}
        {/* Phase 7 Track B4 — inline notes. Only render once the message is
            persisted (numeric DB id). Streaming-in-progress messages with a
            string id would 404 against the notes API. */}
        {isAssistant && typeof messageId === 'number' ? (
          <>
            <MessageNoteList
              messageId={messageId}
              refreshToken={notesRefreshToken}
            />
            <MessageNoteComposer
              messageId={messageId}
              onCreated={() => setNotesRefreshToken((t) => t + 1)}
            />
          </>
        ) : null}
        {isAssistant && backendChips && backendChips.length > 0 ? (
          <div className="cla-msg-followups">
            {backendChips.map((chip, idx) => (
              <button
                key={`${chip.label}-${idx}`}
                type="button"
                className="cla-chip"
                onClick={() => {
                  if (onTypedChipClick) {
                    onTypedChipClick(chip)
                  } else {
                    // Defensive fallback: parent didn't wire the typed
                    // handler. Drop the prefilled query into the composer
                    // so the click is never a dead end.
                    onChipClick?.(chip.prefilled_query)
                  }
                }}
                title={chip.prefilled_query}
              >
                {chip.label}
              </button>
            ))}
          </div>
        ) : isAssistant && message.followUpChips && message.followUpChips.length > 0 ? (
          // Heuristic fallback (followUpChips.ts). Only renders when the
          // backend did not emit a FollowUpChipsBlock for this message.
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
