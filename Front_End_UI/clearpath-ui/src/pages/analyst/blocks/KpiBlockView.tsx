import { ArrowUp, ArrowDown, Minus } from 'lucide-react'
import type { KpiBlock } from '../../../types/analystBlocks'
import { PinButton } from '../PinButton'

export function KpiBlockView({
  block,
  projectId,
  sourceMessageId,
  sourceConversationId,
}: {
  block: KpiBlock
  projectId: number | null
  sourceMessageId?: number
  sourceConversationId?: number
}) {
  return (
    <div className="cla-block" data-block-id={block.block_id}>
      <div className="cla-block-head">
        <div>
          <div className="cla-block-title">{block.title}</div>
          {block.subtitle ? <div className="cla-block-sub">{block.subtitle}</div> : null}
        </div>
        <PinButton
          block={block}
          projectId={projectId}
          sourceMessageId={sourceMessageId}
          sourceConversationId={sourceConversationId}
        />
      </div>
      <div className="cla-block-body">
        <div className="cla-kpi-grid">
          {block.items.map((item, idx) => (
            <div key={`${item.label}-${idx}`} className="cla-kpi">
              <span className="cla-kpi-label">{item.label}</span>
              <span className="cla-kpi-value">{item.value}</span>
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
