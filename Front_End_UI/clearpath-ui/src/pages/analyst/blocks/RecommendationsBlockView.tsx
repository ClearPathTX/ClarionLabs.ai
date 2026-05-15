import { AlertTriangle, TrendingDown, TrendingUp, Lightbulb } from 'lucide-react'
import type { RecommendationsBlock, Severity } from '../../../types/analystBlocks'
import { PinButton } from '../PinButton'
import { SectionHeader } from './SectionHeader'
import { DrillableValue } from './DrillableValue'

function severityIcon(sev: Severity, recType: string) {
  if (sev === 'high') return <AlertTriangle size={13} />
  if (recType.includes('reduce') || recType.includes('pause')) return <TrendingDown size={13} />
  if (recType.includes('scale') || recType.includes('budget')) return <TrendingUp size={13} />
  return <Lightbulb size={13} />
}

function severityLabel(sev: Severity): string {
  return sev === 'high' ? 'HI' : sev === 'medium' ? 'MD' : 'LO'
}

function severityTone(sev: Severity): 'bad' | 'warn' | 'good' {
  return sev === 'high' ? 'bad' : sev === 'medium' ? 'warn' : 'good'
}

export function RecommendationsBlockView({
  block,
  projectId,
  projectName,
  sourceMessageId,
  sourceConversationId,
  onViewPinned,
}: {
  block: RecommendationsBlock
  projectId: number | null
  projectName?: string | null
  sourceMessageId?: number
  sourceConversationId?: number
  onViewPinned?: () => void
}) {
  return (
    <div className="cla-block" data-block-id={block.block_id}>
      <SectionHeader
        eyebrow="RECOMMENDED ACTIONS"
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
                  <span className="cla-pill-status" data-tone={severityTone(item.severity)}>
                    {severityLabel(item.severity)}
                  </span>
                  <span className="cla-rec-meta-chip">{item.type.replace(/_/g, ' ')}</span>
                  {item.campaign_name ? (
                    <span className="cla-rec-meta-chip">{item.campaign_name}</span>
                  ) : null}
                  {item.estimated_impact ? (
                    <DrillableValue
                      className="cla-rec-meta-chip"
                      payload={{
                        block_id: block.block_id,
                        message_id: sourceMessageId,
                        value: item.estimated_impact,
                        label: `${item.title} · estimated impact`,
                        format: 'number',
                        entity_type: item.campaign_id ? 'campaign' : undefined,
                        entity_id: item.campaign_id,
                        entity_name: item.campaign_name,
                        source_block_kind: 'recommendations',
                      }}
                    >
                      Impact: {item.estimated_impact}
                    </DrillableValue>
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
