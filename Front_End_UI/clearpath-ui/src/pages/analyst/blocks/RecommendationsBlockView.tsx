import { AlertTriangle, TrendingDown, TrendingUp, Lightbulb } from 'lucide-react'
import type { RecommendationsBlock, Severity } from '../../../types/analystBlocks'
import { PinButton } from '../PinButton'

function severityIcon(sev: Severity, recType: string) {
  if (sev === 'high') return <AlertTriangle size={13} />
  if (recType.includes('reduce') || recType.includes('pause')) return <TrendingDown size={13} />
  if (recType.includes('scale') || recType.includes('budget')) return <TrendingUp size={13} />
  return <Lightbulb size={13} />
}

function severityLabel(sev: Severity): string {
  return sev === 'high' ? 'HI' : sev === 'medium' ? 'MD' : 'LO'
}

export function RecommendationsBlockView({
  block,
  projectId,
  sourceMessageId,
  sourceConversationId,
}: {
  block: RecommendationsBlock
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
        <div className="cla-rec-list">
          {block.items.map((item, idx) => (
            <div
              key={`${item.title}-${idx}`}
              className={`cla-rec cla-rec-${item.severity}`}
            >
              <div className="cla-rec-sev" aria-label={`${item.severity} severity`}>
                {severityIcon(item.severity, item.type)}
              </div>
              <div className="cla-rec-body">
                <div className="cla-rec-title">{item.title}</div>
                <div className="cla-rec-text">{item.body}</div>
                <div className="cla-rec-meta">
                  <span className="cla-rec-meta-chip">{severityLabel(item.severity)}</span>
                  <span className="cla-rec-meta-chip">{item.type.replace(/_/g, ' ')}</span>
                  {item.campaign_name ? (
                    <span className="cla-rec-meta-chip">{item.campaign_name}</span>
                  ) : null}
                  {item.estimated_impact ? (
                    <span className="cla-rec-meta-chip">Impact: {item.estimated_impact}</span>
                  ) : null}
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
