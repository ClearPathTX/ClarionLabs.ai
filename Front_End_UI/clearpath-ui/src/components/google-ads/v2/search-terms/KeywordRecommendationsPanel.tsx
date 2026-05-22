import { useCallback, useEffect, useRef, useState } from 'react'
import { Copy, Download, Lightbulb, RotateCcw, ShieldX, Trash2 } from 'lucide-react'
import {
  googleAdsDashboardApi,
  type KeywordRecommendation,
  type NegativeKeywordRecommendation,
} from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import type { PanelProps } from '../shared/panelOptions'
import { fmtCompact, fmtCurrency } from '../shared/format'

interface Props extends PanelProps {
  variant: 'positive' | 'negative'
}

type RecRow = KeywordRecommendation | NegativeKeywordRecommendation

/** A single toast entry shown in the inline strip at the panel bottom.
 *  Each click on dismiss/restore pushes one with `undo` populated; copy/CSV
 *  actions push one with `undo: null` (no button rendered). Auto-expires
 *  after 4 seconds. */
interface UndoEntry {
  /** Unique key so multiple toasts can stack. */
  key: number
  /** Display label, e.g. `Dismissed "rehab tampa fl"`. */
  label: string
  /** Reverse action — null for info-only toasts (copy / CSV). */
  undo: (() => void) | null
}

const UNDO_TIMEOUT_MS = 4000

export const KeywordRecommendationsPanel = ({ variant, ...scope }: Props) => {
  const [posRows, setPosRows] = useState<KeywordRecommendation[]>([])
  const [negRows, setNegRows] = useState<NegativeKeywordRecommendation[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [showArchived, setShowArchived] = useState(false)
  const [undoStack, setUndoStack] = useState<UndoEntry[]>([])
  const undoKeyRef = useRef(0)

  const isPositive = variant === 'positive'
  const status = showArchived ? 'archived' : 'pending'

  // Load the appropriate list whenever scope / variant / status changes.
  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    const promise = isPositive
      ? googleAdsDashboardApi.getSearchTermRecommendations(
          {
            customer_id: scope.customerId || undefined,
            campaign_id: scope.campaignId || undefined,
          },
          status,
        )
      : googleAdsDashboardApi.getSearchTermNegativeRecommendations(
          {
            customer_id: scope.customerId || undefined,
            campaign_id: scope.campaignId || undefined,
          },
          status,
        )
    promise
      .then(r => {
        if (cancelled) return
        if (isPositive) setPosRows(r as KeywordRecommendation[])
        else setNegRows(r as NegativeKeywordRecommendation[])
      })
      .catch(err => {
        if (!cancelled) {
          console.error(`${variant} recs load failed`, err)
          setError('Could not load recommendations')
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [variant, isPositive, status, scope.customerId, scope.campaignId, scope.refreshNonce])

  const rows: RecRow[] = isPositive ? posRows : negRows
  const rowCount = rows.length

  // ---------------------------------------------------------------------
  // Toolbar actions
  // ---------------------------------------------------------------------
  const handleCopyAll = useCallback(async () => {
    if (rows.length === 0) return
    const lines = rows.map(r => r.search_term).join('\n')
    try {
      await navigator.clipboard.writeText(lines)
      pushUndo({
        label: `Copied ${rows.length} search term${rows.length === 1 ? '' : 's'}`,
        undo: null,
      })
    } catch (e) {
      console.warn('clipboard write failed', e)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows])

  const handleExportCsv = useCallback(() => {
    if (rows.length === 0) return
    if (isPositive) {
      googleAdsDashboardApi.exportKeywordRecsToCSV(rows as KeywordRecommendation[])
    } else {
      googleAdsDashboardApi.exportNegativeRecsToCSV(rows as NegativeKeywordRecommendation[])
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows, isPositive])

  // ---------------------------------------------------------------------
  // Per-row mutate — optimistic update + undo toast
  // ---------------------------------------------------------------------
  const pushUndo = (entry: Omit<UndoEntry, 'key'>) => {
    const key = ++undoKeyRef.current
    const full: UndoEntry = { ...entry, key }
    setUndoStack(prev => [...prev, full])
    setTimeout(() => {
      setUndoStack(prev => prev.filter(e => e.key !== key))
    }, UNDO_TIMEOUT_MS)
  }

  const dismissOne = async (row: RecRow) => {
    // Optimistic: remove row from local state immediately
    if (isPositive) {
      setPosRows(prev => prev.filter(r => r.id !== row.id))
    } else {
      setNegRows(prev => prev.filter(r => r.id !== row.id))
    }
    try {
      if (isPositive) {
        await googleAdsDashboardApi.dismissKeywordRec(row.id)
      } else {
        await googleAdsDashboardApi.dismissNegativeKeywordRec(row.id)
      }
      pushUndo({
        label: `Dismissed "${row.search_term}"`,
        undo: () => restoreOne(row),
      })
    } catch (err) {
      console.error('dismiss failed', err)
      // Rollback the optimistic removal so the row reappears
      if (isPositive) {
        setPosRows(prev => [...prev, row as KeywordRecommendation])
      } else {
        setNegRows(prev => [...prev, row as NegativeKeywordRecommendation])
      }
      setError('Failed to dismiss — try again')
      setTimeout(() => setError(null), 3000)
    }
  }

  const restoreOne = async (row: RecRow) => {
    // Optimistic: remove from current view (pending OR archived; in either
    // case the row leaves the visible list because its status flipped).
    if (isPositive) {
      setPosRows(prev => prev.filter(r => r.id !== row.id))
    } else {
      setNegRows(prev => prev.filter(r => r.id !== row.id))
    }
    try {
      if (isPositive) {
        await googleAdsDashboardApi.restoreKeywordRec(row.id)
      } else {
        await googleAdsDashboardApi.restoreNegativeKeywordRec(row.id)
      }
      pushUndo({
        label: `Restored "${row.search_term}"`,
        undo: () => dismissOne(row),
      })
    } catch (err) {
      console.error('restore failed', err)
      if (isPositive) {
        setPosRows(prev => [...prev, row as KeywordRecommendation])
      } else {
        setNegRows(prev => [...prev, row as NegativeKeywordRecommendation])
      }
      setError('Failed to restore — try again')
      setTimeout(() => setError(null), 3000)
    }
  }

  // ---------------------------------------------------------------------
  // Render
  // ---------------------------------------------------------------------
  const Icon = isPositive ? Lightbulb : ShieldX
  const accent = isPositive ? 'var(--ok)' : 'var(--warn)'
  const accentSoft = isPositive ? 'var(--ok-soft)' : 'var(--warn-soft)'

  return (
    <div className="gads-panel" style={{ padding: 0, overflow: 'hidden' }}>
      <div
        className="gads-panel-head"
        style={{
          padding: '20px 22px 14px',
          borderBottom: '1px solid var(--hairline)',
          display: 'flex',
          alignItems: 'center',
          gap: 12,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flex: 1, minWidth: 0 }}>
          <div
            style={{
              width: 30,
              height: 30,
              borderRadius: 8,
              background: accentSoft,
              color: accent,
              display: 'grid',
              placeItems: 'center',
              flexShrink: 0,
            }}
          >
            <Icon size={15} />
          </div>
          <div style={{ minWidth: 0 }}>
            <h3>
              {isPositive ? 'Add as keywords' : 'Add as negatives'}
              {showArchived && (
                <span style={{ color: 'var(--ink-mute)', fontWeight: 400, marginLeft: 6 }}>
                  (dismissed)
                </span>
              )}
            </h3>
            <p>
              {isPositive
                ? 'High-converting search terms not yet bid on'
                : 'Wasteful terms — block them with negatives'}
            </p>
          </div>
        </div>
        <ToolbarButton
          onClick={handleCopyAll}
          disabled={rowCount === 0}
          title="Copy search terms to clipboard"
        >
          <Copy size={12} />
          Copy
        </ToolbarButton>
        <ToolbarButton
          onClick={handleExportCsv}
          disabled={rowCount === 0}
          title="Download as CSV"
        >
          <Download size={12} />
          CSV
        </ToolbarButton>
        <ToolbarButton
          onClick={() => setShowArchived(v => !v)}
          active={showArchived}
          title={showArchived ? 'Hide dismissed' : 'Show dismissed'}
        >
          {showArchived ? 'Hide dismissed' : 'Show dismissed'}
        </ToolbarButton>
      </div>

      {loading && (
        <div style={{ padding: 22 }}>
          <PanelLoading height={36} rows={4} />
        </div>
      )}
      {error && <PanelError message={error} />}
      {!loading && !error && rowCount === 0 && (
        <PanelEmpty
          message={
            showArchived
              ? 'No dismissed recommendations.'
              : isPositive
                ? "No keyword recommendations yet — they'll appear once enough converting traffic accumulates."
                : 'No negative recommendations — your search terms look healthy.'
          }
        />
      )}
      {!loading && !error && rowCount > 0 && isPositive && (
        <PositiveTable
          rows={posRows}
          showArchived={showArchived}
          onRowAction={r => (showArchived ? restoreOne(r) : dismissOne(r))}
        />
      )}
      {!loading && !error && rowCount > 0 && !isPositive && (
        <NegativeTable
          rows={negRows}
          showArchived={showArchived}
          onRowAction={r => (showArchived ? restoreOne(r) : dismissOne(r))}
        />
      )}

      {undoStack.length > 0 && <UndoStrip stack={undoStack} />}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Toolbar button — small, ghost-style chip that fits the panel head row
// ---------------------------------------------------------------------------
const ToolbarButton = ({
  onClick,
  disabled,
  active,
  title,
  children,
}: {
  onClick: () => void
  disabled?: boolean
  active?: boolean
  title?: string
  children: React.ReactNode
}) => (
  <button
    type="button"
    onClick={onClick}
    disabled={disabled}
    title={title}
    style={{
      display: 'inline-flex',
      alignItems: 'center',
      gap: 4,
      padding: '5px 9px',
      fontSize: 11,
      color: disabled
        ? 'var(--ink-mute)'
        : active
          ? 'var(--ink, #e6edf3)'
          : 'var(--ink-soft, #b8c1cc)',
      background: active ? 'var(--surface-2, rgba(30,58,95,0.25))' : 'transparent',
      border: '1px solid var(--hairline, rgba(30,58,95,0.45))',
      borderRadius: 6,
      cursor: disabled ? 'not-allowed' : 'pointer',
      opacity: disabled ? 0.55 : 1,
      letterSpacing: '0.02em',
      whiteSpace: 'nowrap',
    }}
  >
    {children}
  </button>
)

// ---------------------------------------------------------------------------
// Per-row action — trash (when pending) / undo (when archived)
// ---------------------------------------------------------------------------
const RowActionButton = ({
  showArchived,
  onClick,
}: {
  showArchived: boolean
  onClick: () => void
}) => {
  const Icon = showArchived ? RotateCcw : Trash2
  const label = showArchived ? 'Restore' : 'Dismiss'
  return (
    <button
      type="button"
      onClick={e => {
        e.stopPropagation()
        onClick()
      }}
      title={label}
      aria-label={label}
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        justifyContent: 'center',
        width: 26,
        height: 26,
        padding: 0,
        background: 'transparent',
        border: '1px solid var(--hairline, rgba(30,58,95,0.45))',
        borderRadius: 6,
        color: 'var(--ink-mute, #8b95a5)',
        cursor: 'pointer',
        transition: 'color 120ms, border-color 120ms, background 120ms',
      }}
      onMouseEnter={e => {
        e.currentTarget.style.color = showArchived ? 'var(--ok)' : 'var(--warn)'
        e.currentTarget.style.borderColor = showArchived ? 'var(--ok)' : 'var(--warn)'
      }}
      onMouseLeave={e => {
        e.currentTarget.style.color = 'var(--ink-mute, #8b95a5)'
        e.currentTarget.style.borderColor = 'var(--hairline, rgba(30,58,95,0.45))'
      }}
    >
      <Icon size={13} />
    </button>
  )
}

// ---------------------------------------------------------------------------
// Tables — split into typed sub-components so columns can diverge cleanly
// ---------------------------------------------------------------------------
const PositiveTable = ({
  rows,
  showArchived,
  onRowAction,
}: {
  rows: KeywordRecommendation[]
  showArchived: boolean
  onRowAction: (r: KeywordRecommendation) => void
}) => (
  <table className="gads-table">
    <thead>
      <tr>
        <th>Search term</th>
        <th>Campaign</th>
        <th className="r">Match</th>
        <th className="r">Conf.</th>
        <th className="r">Score</th>
        <th className="r">Vol.</th>
        <th className="r">Conv.</th>
        <th className="r">Cost</th>
        <th className="r">Est. impact</th>
        <th className="r" style={{ width: 36 }} />
      </tr>
    </thead>
    <tbody>
      {rows.map(r => (
        <tr key={r.id}>
          <td className="gads-table-row-primary">{r.search_term}</td>
          <td>
            <span className="gads-table-row-secondary">{r.campaign_name}</span>
          </td>
          <td className="r">
            <span className="gads-pill gads-pill-mute">
              {r.recommended_match_type ?? '—'}
            </span>
          </td>
          <td className="r gads-mono">{r.confidence.toFixed(2)}</td>
          <td className="r gads-mono" style={{ color: 'var(--ok)', fontWeight: 600 }}>
            {r.opportunity_score.toFixed(0)}
          </td>
          <td className="r gads-mono">{fmtCompact(r.volume)}</td>
          <td className="r gads-mono">{r.conversions}</td>
          <td className="r gads-mono">{fmtCurrency(r.cost)}</td>
          <td className="r gads-mono" style={{ color: 'var(--ok)' }}>
            +{fmtCurrency(r.estimated_monthly_impact)}/mo
          </td>
          <td className="r">
            <RowActionButton
              showArchived={showArchived}
              onClick={() => onRowAction(r)}
            />
          </td>
        </tr>
      ))}
    </tbody>
  </table>
)

const NegativeTable = ({
  rows,
  showArchived,
  onRowAction,
}: {
  rows: NegativeKeywordRecommendation[]
  showArchived: boolean
  onRowAction: (r: NegativeKeywordRecommendation) => void
}) => (
  <table className="gads-table">
    <thead>
      <tr>
        <th>Search term</th>
        <th>Campaign</th>
        <th>Reason</th>
        <th className="r">Conf.</th>
        <th className="r">Risk</th>
        <th className="r">Clicks</th>
        <th className="r">Cost</th>
        <th className="r">Est. savings</th>
        <th className="r" style={{ width: 36 }} />
      </tr>
    </thead>
    <tbody>
      {rows.map(r => (
        <tr key={r.id}>
          <td className="gads-table-row-primary">{r.search_term}</td>
          <td>
            <span className="gads-table-row-secondary">{r.campaign_name}</span>
          </td>
          <td>
            <span className="gads-pill gads-pill-mute">
              {(r.reason ?? '').replace(/_/g, ' ')}
            </span>
          </td>
          <td className="r gads-mono">{r.confidence.toFixed(2)}</td>
          <td className="r gads-mono" style={{ color: 'var(--warn)', fontWeight: 600 }}>
            {r.risk_score.toFixed(0)}
          </td>
          <td className="r gads-mono">{r.clicks}</td>
          <td className="r gads-mono">{fmtCurrency(r.cost)}</td>
          <td className="r gads-mono" style={{ color: 'var(--ok)' }}>
            +{fmtCurrency(r.estimated_monthly_savings)}/mo
          </td>
          <td className="r">
            <RowActionButton
              showArchived={showArchived}
              onClick={() => onRowAction(r)}
            />
          </td>
        </tr>
      ))}
    </tbody>
  </table>
)

// ---------------------------------------------------------------------------
// Inline undo toast strip — stacks at the bottom of the panel
// ---------------------------------------------------------------------------
const UndoStrip = ({ stack }: { stack: UndoEntry[] }) => (
  <div
    style={{
      borderTop: '1px solid var(--hairline)',
      padding: '8px 14px',
      display: 'flex',
      flexDirection: 'column',
      gap: 4,
      background: 'var(--surface-2, rgba(30,58,95,0.10))',
    }}
  >
    {stack.map(e => (
      <div
        key={e.key}
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          fontSize: 11.5,
          color: 'var(--ink-soft, #b8c1cc)',
        }}
      >
        <span>{e.label}</span>
        {e.undo && (
          <button
            type="button"
            onClick={e.undo}
            style={{
              fontSize: 11,
              color: 'var(--accent, #0080ff)',
              background: 'transparent',
              border: 'none',
              cursor: 'pointer',
              padding: 0,
              textDecoration: 'underline',
            }}
          >
            Undo
          </button>
        )}
      </div>
    ))}
  </div>
)
