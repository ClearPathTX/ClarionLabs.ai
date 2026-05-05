import type { TableBlock, CellFormat } from '../../../types/analystBlocks'
import { PinButton } from '../PinButton'
import { SectionHeader } from './SectionHeader'
import { DrillableValue } from './DrillableValue'

function formatCell(value: unknown, fmt?: CellFormat): string {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  if (fmt === 'currency' && typeof value === 'number') {
    return value >= 100
      ? `$${Math.round(value).toLocaleString()}`
      : `$${value.toFixed(2)}`
  }
  if (fmt === 'percent' && typeof value === 'number') {
    return `${value.toFixed(2)}%`
  }
  if (fmt === 'number' && typeof value === 'number') {
    return Number.isInteger(value) ? value.toLocaleString() : value.toFixed(2)
  }
  if (fmt === 'date' && typeof value === 'string') return value
  if (typeof value === 'string' && value.length > 120) return value.slice(0, 117) + '…'
  return String(value)
}

/**
 * Derive a semantic eyebrow label from the block title. Backend titles
 * like "Top Google campaigns by spend" or "Top keywords by spend" follow
 * a stable pattern, so we extract the noun and uppercase it. Falls back
 * to BREAKDOWN.
 */
function eyebrowFromTitle(title: string): string {
  const m = title.match(/top\s+(?:google\s+|meta\s+)?(\w+)/i)
  if (m) return `TOP ${m[1].toUpperCase()}`
  return 'BREAKDOWN'
}

export function TableBlockView({
  block,
  projectId,
  projectName,
  sourceMessageId,
  sourceConversationId,
  onViewPinned,
}: {
  block: TableBlock
  projectId: number | null
  projectName?: string | null
  sourceMessageId?: number
  sourceConversationId?: number
  onViewPinned?: () => void
}) {
  const numericFmts: CellFormat[] = ['currency', 'percent', 'number', 'duration']
  // First text/date column is the row identifier so the analyst knows
  // which row a numeric cell belongs to. Falls back to row index later
  // when no such column exists.
  const idColumn = block.columns.find(
    (c) => c.format === 'text' || c.format === 'date' || c.format === undefined
  )
  return (
    <div className="cla-block" data-block-id={block.block_id}>
      <SectionHeader
        eyebrow={eyebrowFromTitle(block.title)}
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
      <div className="cla-block-body" style={{ overflowX: 'auto' }}>
        <table className="cla-table">
          <thead>
            <tr>
              {block.columns.map((col) => {
                const isNumeric = col.format && numericFmts.includes(col.format)
                const cls = col.align === 'right' || isNumeric ? 'num' : col.align === 'center' ? 'center' : ''
                return (
                  <th key={col.key} className={cls}>
                    {col.label}
                  </th>
                )
              })}
            </tr>
          </thead>
          <tbody>
            {block.rows.map((row, rIdx) => {
              const idRaw = idColumn ? row[idColumn.key] : undefined
              const rowId =
                idRaw !== undefined && idRaw !== null && idRaw !== ''
                  ? String(idRaw)
                  : `row ${rIdx + 1}`
              return (
                <tr key={rIdx}>
                  {block.columns.map((col) => {
                    const isNumeric = col.format && numericFmts.includes(col.format)
                    const cls = col.align === 'right' || isNumeric ? 'num' : col.align === 'center' ? 'center' : ''
                    const display = formatCell(row[col.key], col.format)
                    if (isNumeric && display !== '—') {
                      return (
                        <td key={col.key} className={cls}>
                          <DrillableValue
                            payload={{
                              block_id: block.block_id,
                              message_id: sourceMessageId,
                              value: display,
                              label: `${col.label} · ${rowId}`,
                              format: col.format!,
                              entity_name: rowId,
                              source_block_kind: 'table',
                            }}
                            hideHelp
                          >
                            {display}
                          </DrillableValue>
                        </td>
                      )
                    }
                    return (
                      <td key={col.key} className={cls}>
                        {display}
                      </td>
                    )
                  })}
                </tr>
              )
            })}
          </tbody>
        </table>
        {block.total_rows && block.total_rows > block.rows.length ? (
          <div
            style={{
              padding: '8px 10px 0',
              fontSize: 11,
              color: 'var(--ink-mute)',
              fontFamily: "'JetBrains Mono', monospace",
              letterSpacing: '0.04em',
            }}
          >
            Showing {block.rows.length} of {block.total_rows} rows
          </div>
        ) : null}
      </div>
    </div>
  )
}
