import { useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type {
  AnalystBlock,
  FollowUpChip,
  FollowUpChipsBlock,
  MessagePart,
} from '../../types/analystBlocks'
import { BlockDispatcher } from './blocks/BlockDispatcher'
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
                projectName={projectName}
                sourceMessageId={typeof message.id === 'number' ? message.id : undefined}
                sourceConversationId={conversationId ?? undefined}
                onViewPinned={onViewPinned}
              />
            )
          })}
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
