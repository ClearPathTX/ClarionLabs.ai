import { Sparkles } from 'lucide-react'
import type { HeadlineBlock } from '../../../types/analystBlocks'
import { PinButton } from '../PinButton'

export function HeadlineBlockView({
  block,
  projectId,
  sourceMessageId,
  sourceConversationId,
}: {
  block: HeadlineBlock
  projectId: number | null
  sourceMessageId?: number
  sourceConversationId?: number
}) {
  return (
    <div className="cla-headline" data-block-id={block.block_id}>
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: 10 }}>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="cla-headline-eyebrow">
            <Sparkles size={11} />
            {block.title}
            {block.date_range ? <span> · {block.date_range}</span> : null}
            {block.confidence ? <span> · {block.confidence} confidence</span> : null}
          </div>
          <div className="cla-headline-title">
            <span className="hl">{block.highlight}</span>
            {block.body ? <span> — {block.body}</span> : null}
          </div>
        </div>
        <PinButton
          block={block}
          projectId={projectId}
          sourceMessageId={sourceMessageId}
          sourceConversationId={sourceConversationId}
        />
      </div>
    </div>
  )
}
