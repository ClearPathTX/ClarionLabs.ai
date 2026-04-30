import { ShieldCheck, AlertCircle } from 'lucide-react'
import type { DataSummaryBlock } from '../../../types/analystBlocks'
import { PinButton } from '../PinButton'

export function DataSummaryBlockView({
  block,
  projectId,
  sourceMessageId,
  sourceConversationId,
}: {
  block: DataSummaryBlock
  projectId: number | null
  sourceMessageId?: number
  sourceConversationId?: number
}) {
  const hasWarnings = block.warnings && block.warnings.length > 0

  return (
    <div className="cla-block" data-block-id={block.block_id}>
      <div className="cla-block-head">
        <div>
          <div className="cla-block-title" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <ShieldCheck size={13} style={{ color: 'var(--cp-cyan)' }} />
            {block.title}
          </div>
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
        {hasWarnings ? (
          <div
            style={{
              padding: '8px 10px',
              marginBottom: 10,
              borderRadius: 7,
              border: '1px solid rgba(245,158,11,0.3)',
              background: 'rgba(245,158,11,0.06)',
              color: 'var(--cp-warn)',
              fontSize: 12,
              display: 'flex',
              alignItems: 'flex-start',
              gap: 8,
            }}
          >
            <AlertCircle size={13} style={{ marginTop: 2, flexShrink: 0 }} />
            <ul style={{ margin: 0, paddingLeft: 16 }}>
              {block.warnings.map((w, i) => (
                <li key={i}>{w}</li>
              ))}
            </ul>
          </div>
        ) : null}

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
          {block.platforms_queried.map((p) => (
            <span key={p} className="cla-rec-meta-chip" style={{ fontSize: 11 }}>
              {p}
            </span>
          ))}
          {block.date_ranges.length > 0
            ? (
                <span className="cla-rec-meta-chip" style={{ fontSize: 11 }}>
                  {(block.date_ranges[0] as { start?: string; end?: string }).start} →{' '}
                  {(block.date_ranges[0] as { start?: string; end?: string }).end}
                </span>
              )
            : null}
          {block.facilities.map((f) => (
            <span key={f} className="cla-rec-meta-chip" style={{ fontSize: 11 }}>
              {f}
            </span>
          ))}
        </div>

        {block.tools_executed.length > 0 ? (
          <div
            style={{
              marginTop: 8,
              fontSize: 11,
              color: 'var(--cp-text-mute)',
              fontFamily: 'JetBrains Mono, monospace',
            }}
          >
            Tools: {block.tools_executed.join(', ')}
          </div>
        ) : null}
      </div>
    </div>
  )
}
