import { AlertCircle } from 'lucide-react'
import type { DataSummaryBlock } from '../../../types/analystBlocks'
import { PinButton } from '../PinButton'
import { SectionHeader } from './SectionHeader'

export function DataSummaryBlockView({
  block,
  projectId,
  projectName,
  sourceMessageId,
  sourceConversationId,
  onViewPinned,
}: {
  block: DataSummaryBlock
  projectId: number | null
  projectName?: string | null
  sourceMessageId?: number
  sourceConversationId?: number
  onViewPinned?: () => void
}) {
  const hasWarnings = block.warnings && block.warnings.length > 0

  return (
    <div className="cla-block" data-block-id={block.block_id}>
      <SectionHeader
        eyebrow="DATA SOURCES"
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
        {hasWarnings ? (
          <div
            className="cla-pill-status"
            data-tone="warn"
            style={{
              alignSelf: 'flex-start',
              padding: '8px 10px',
              fontSize: 11,
              letterSpacing: '0.04em',
              textTransform: 'none',
              fontFamily: "'Inter', sans-serif",
              fontWeight: 500,
              display: 'flex',
              alignItems: 'flex-start',
              gap: 8,
              maxWidth: '100%',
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
            <span key={p} className="cla-rec-meta-chip">
              {p}
            </span>
          ))}
          {block.date_ranges.length > 0 ? (
            <span className="cla-rec-meta-chip">
              {(block.date_ranges[0] as { start?: string; end?: string }).start} →{' '}
              {(block.date_ranges[0] as { start?: string; end?: string }).end}
            </span>
          ) : null}
          {block.facilities.map((f) => (
            <span key={f} className="cla-rec-meta-chip">
              {f}
            </span>
          ))}
        </div>

        {block.tools_executed.length > 0 ? (
          <div
            style={{
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: 10.5,
              color: 'var(--ink-mute)',
              letterSpacing: '0.04em',
            }}
          >
            <span style={{ color: 'var(--ink-soft)' }}>Tools:</span>{' '}
            {block.tools_executed.join(', ')}
          </div>
        ) : null}
      </div>
    </div>
  )
}
