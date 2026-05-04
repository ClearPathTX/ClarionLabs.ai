import { ArrowUp, ArrowDown, Minus } from 'lucide-react'
import type { KpiBlock } from '../../../types/analystBlocks'
import { ConfidenceChip } from '../ConfidenceChip'
import { PinButton } from '../PinButton'
import { SectionHeader } from './SectionHeader'

export function KpiBlockView({
  block,
  projectId,
  projectName,
  sourceMessageId,
  sourceConversationId,
  onViewPinned,
}: {
  block: KpiBlock
  projectId: number | null
  projectName?: string | null
  sourceMessageId?: number
  sourceConversationId?: number
  onViewPinned?: () => void
}) {
  return (
    <div className="cla-block" data-block-id={block.block_id}>
      <SectionHeader
        eyebrow="KEY METRICS"
        title={block.title}
        subtitle={block.subtitle}
        rightSlot={
          <PinButton
            block={block}
            projectId={projectId}
            projectName={projectName}
            sourceMessageId={sourceMessageId}
            sourceConversationId={sourceConversationId}
            onViewPinned={onViewPinned}
          />
        }
      />
      <div className="cla-block-body">
        <div className="cla-kpi-grid">
          {block.items.map((item, idx) => (
            <div key={`${item.label}-${idx}`} className="cla-kpi">
              <span className="cla-kpi-label">{item.label}</span>
              <span className="cla-kpi-value">
                {item.value}
                {item.confidence_reasoning ? (
                  <ConfidenceChip reasoning={item.confidence_reasoning} />
                ) : null}
              </span>
              {item.delta ? (
                <span
                  className={
                    'cla-kpi-delta ' +
                    (item.delta_direction === 'up'
                      ? 'cla-delta-up'
                      : item.delta_direction === 'down'
                        ? 'cla-delta-down'
                        : 'cla-delta-flat')
                  }
                >
                  {item.delta_direction === 'up' ? (
                    <ArrowUp size={10} />
                  ) : item.delta_direction === 'down' ? (
                    <ArrowDown size={10} />
                  ) : (
                    <Minus size={10} />
                  )}
                  {item.delta}
                </span>
              ) : null}
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
