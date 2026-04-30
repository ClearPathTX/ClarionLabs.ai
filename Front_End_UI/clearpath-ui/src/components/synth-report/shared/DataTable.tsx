// Synth Report shared: flat report-style data table.
// Mono small-caps headers, tabular-nums cells, optional sort, optional severity-toned cells,
// optional grouped (tiered) header rows. Visual contract lives in styles/synth-report.css.
import type React from 'react';

export type CellAlign = 'left' | 'right';
export type CellTone = 'good' | 'warn' | 'bad' | 'mute';

export interface DataTableColumn<Row> {
  key: string;
  label: string;
  align?: CellAlign;
  /** Whether the row's cell content is the "primary identifier" (gets `.syn-table-name`).
   *  Only one column should set this; default false. */
  primary?: boolean;
  /** Default cell color for this column ('mute' applies syn-table-num-mute,
   *  otherwise syn-table-num for right-aligned cells). */
  defaultTone?: CellTone;
  /** Set true to render this column as a sortable header. */
  sortable?: boolean;
  /** Optional fixed width in px. */
  width?: number;
  /** Render the cell content for a row. Returns plain text or a ReactNode. */
  render: (row: Row) => React.ReactNode;
  /** Per-cell tone override; overrides defaultTone. Return undefined to fall back. */
  toneFor?: (row: Row) => CellTone | undefined;
  /** Optional column group label. Adjacent columns sharing the same group string
   *  merge into a single grouped header above their individual labels. */
  group?: string;
}

export type SortDir = 'asc' | 'desc';

export interface DataTableProps<Row> {
  columns: DataTableColumn<Row>[];
  rows: Row[];
  /** Stable row identity for React key. */
  rowKey: (row: Row, index: number) => string | number;
  /** Optional row-level click handler; cursor becomes pointer when set. */
  onRowClick?: (row: Row) => void;
  /** Active sort, if the parent owns the sort state. */
  sortBy?: string;
  sortDir?: SortDir;
  /** Called when a sortable header is clicked. Parent decides direction logic. */
  onSort?: (key: string) => void;
  /** Empty-state message when rows.length === 0. Defaults to 'No data'. */
  emptyMessage?: string;
  className?: string;
}

interface GroupSpan {
  label: string | null;
  colSpan: number;
}

function buildGroupSpans<Row>(columns: DataTableColumn<Row>[]): GroupSpan[] {
  const spans: GroupSpan[] = [];
  for (const col of columns) {
    const label = col.group ?? null;
    const last = spans[spans.length - 1];
    if (last && last.label !== null && last.label === label) {
      last.colSpan += 1;
    } else {
      spans.push({ label, colSpan: 1 });
    }
  }
  return spans;
}

function cellClassName<Row>(col: DataTableColumn<Row>, tone: CellTone | undefined): string {
  const classes: string[] = [];
  if (col.primary) {
    classes.push('syn-table-name');
  }
  if (col.align === 'right') {
    if (tone === 'mute') {
      classes.push('syn-table-num-mute');
    } else {
      classes.push('syn-table-num');
    }
  }
  return classes.join(' ');
}

function resolveTone<Row>(col: DataTableColumn<Row>, row: Row): CellTone | undefined {
  if (col.toneFor) {
    const t = col.toneFor(row);
    if (t !== undefined) return t;
  }
  return col.defaultTone;
}

export function DataTable<Row>(props: DataTableProps<Row>): React.JSX.Element {
  const {
    columns,
    rows,
    rowKey,
    onRowClick,
    sortBy,
    sortDir,
    onSort,
    emptyMessage,
    className,
  } = props;

  const hasGroups = columns.some((c) => Boolean(c.group));
  const groupSpans = hasGroups ? buildGroupSpans(columns) : [];

  const tableClasses = ['syn-table'];
  if (hasGroups) tableClasses.push('syn-table-grouped');
  if (className) tableClasses.push(className);

  const colCount = columns.length;
  const isEmpty = rows.length === 0;

  return (
    <div className="syn-table-wrap">
      <table className={tableClasses.join(' ')}>
        <thead>
          {hasGroups && (
            <tr>
              {groupSpans.map((g, i) => {
                if (g.label === null) {
                  // Render an empty placeholder for each ungrouped column.
                  const placeholders: React.JSX.Element[] = [];
                  for (let p = 0; p < g.colSpan; p += 1) {
                    placeholders.push(<th key={`g-empty-${i}-${p}`} className="syn-thgroup" />);
                  }
                  return placeholders;
                }
                return (
                  <th
                    key={`g-${i}-${g.label}`}
                    className="syn-thgroup"
                    colSpan={g.colSpan}
                  >
                    {g.label}
                  </th>
                );
              })}
            </tr>
          )}
          <tr>
            {columns.map((col) => {
              const isNum = col.align === 'right';
              const isSorted = Boolean(col.sortable && sortBy === col.key);
              const headerClasses: string[] = [];
              if (isNum) headerClasses.push('syn-th-num');
              if (col.sortable) headerClasses.push('syn-table-sortable');
              if (isSorted) headerClasses.push('on');

              const style: React.CSSProperties | undefined =
                col.width !== undefined ? { width: col.width } : undefined;

              const handleClick = col.sortable && onSort
                ? () => onSort(col.key)
                : undefined;

              const indicator = isSorted ? (sortDir === 'asc' ? ' ↑' : ' ↓') : '';

              return (
                <th
                  key={col.key}
                  className={headerClasses.join(' ') || undefined}
                  style={style}
                  onClick={handleClick}
                  scope="col"
                >
                  {col.label}
                  {indicator}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {isEmpty ? (
            <tr>
              <td colSpan={colCount} className="syn-empty">
                {emptyMessage ?? 'No data'}
              </td>
            </tr>
          ) : (
            rows.map((row, idx) => {
              const key = rowKey(row, idx);
              const handleClick = onRowClick ? () => onRowClick(row) : undefined;
              return (
                <tr
                  key={key}
                  onClick={handleClick}
                  data-clickable={onRowClick ? 'true' : undefined}
                >
                  {columns.map((col) => {
                    const tone = resolveTone(col, row);
                    const cls = cellClassName(col, tone);
                    const value = col.render(row);
                    const needsToneSpan = tone === 'good' || tone === 'warn' || tone === 'bad';
                    const cellContent = needsToneSpan ? (
                      <span className={`syn-tone-${tone}`}>{value}</span>
                    ) : (
                      value
                    );
                    return (
                      <td key={col.key} className={cls || undefined}>
                        {cellContent}
                      </td>
                    );
                  })}
                </tr>
              );
            })
          )}
        </tbody>
      </table>
    </div>
  );
}
