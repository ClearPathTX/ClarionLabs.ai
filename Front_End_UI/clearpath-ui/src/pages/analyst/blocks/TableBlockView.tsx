import type { TableBlock, CellFormat } from '../../../types/analystBlocks'
import { PinButton } from '../PinButton'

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

export function TableBlockView({
  block,
  projectId,
  sourceMessageId,
  sourceConversationId,
}: {
  block: TableBlock
  projectId: number | null
  sourceMessageId?: number
  sourceConversationId?: number
}) {
  const numericFmts: CellFormat[] = ['currency', 'percent', 'number']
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
            {block.rows.map((row, rIdx) => (
              <tr key={rIdx}>
                {block.columns.map((col) => {
                  const isNumeric = col.format && numericFmts.includes(col.format)
                  const cls = col.align === 'right' || isNumeric ? 'num' : col.align === 'center' ? 'center' : ''
                  return (
                    <td key={col.key} className={cls}>
                      {formatCell(row[col.key], col.format)}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
        {block.total_rows && block.total_rows > block.rows.length ? (
          <div
            style={{
              padding: '8px 10px 0',
              fontSize: 11,
              color: 'var(--cp-text-mute)',
            }}
          >
            Showing {block.rows.length} of {block.total_rows} rows
          </div>
        ) : null}
      </div>
    </div>
  )
}
