import type { HeadlineBlock } from '../../../types/analystBlocks'
import { ConfidenceChip } from '../ConfidenceChip'
import { PinButton } from '../PinButton'

/**
 * Hero answer card — the first thing the user sees on every assistant
 * response. Mirrors the `.pulse-hero` luminous-teal treatment used by
 * Pulse and Command. The eyebrow uses the `.pulse-eyebrow` dash-line
 * variant rather than the dot pattern, since the headline is the page's
 * primary surface and earns the bigger eyebrow rhythm.
 */
export function HeadlineBlockView({
  block,
  projectId,
  projectName,
  sourceMessageId,
  sourceConversationId,
  onViewPinned,
}: {
  block: HeadlineBlock
  projectId: number | null
  projectName?: string | null
  sourceMessageId?: number
  sourceConversationId?: number
  onViewPinned?: () => void
}) {
  const confidenceTone =
    block.confidence === 'high' ? 'good' : block.confidence === 'low' ? 'warn' : 'info'

  return (
    <div className="cla-headline" data-block-id={block.block_id}>
      <div className="cla-headline-head">
        <div style={{ flex: 1, minWidth: 0 }}>
          <span className="cla-headline-eyebrow">
            CLARION&rsquo;S READ
            {(block.date_range || block.confidence) ? (
              <span className="cla-headline-eyebrow-meta">
                {block.date_range ? <span>{block.date_range}</span> : null}
                {block.date_range && block.confidence ? <span> · </span> : null}
                {block.confidence ? (
                  <span className="cla-pill-status" data-tone={confidenceTone}>
                    {block.confidence} confidence
                  </span>
                ) : null}
              </span>
            ) : null}
          </span>
        </div>
        <PinButton
          block={block}
          projectId={projectId}
          projectName={projectName}
          sourceMessageId={sourceMessageId}
          sourceConversationId={sourceConversationId}
          onViewPinned={onViewPinned}
        />
      </div>
      <h2 className="cla-headline-title">
        <span className="hl">
          {block.highlight}
          {block.confidence_reasoning ? (
            <ConfidenceChip reasoning={block.confidence_reasoning} size="md" />
          ) : null}
        </span>
        {block.body ? <span> &mdash; {block.body}</span> : null}
      </h2>
    </div>
  )
}
