/**
 * FacilityFilterBanner — subtle notice when the local override differs
 * from the global facility selector.
 *
 * Renders nothing when scope matches global (the common case). Renders
 * a thin accent-bordered pill at the top of the view when a per-view
 * filter is active, so the user can't lose track of being in a narrowed
 * state during a screenshot/share/forget-and-misread.
 *
 * The "Clear filter" action calls `setOverride(null)` which removes the
 * `?facility=` URL param and falls back to the global scope.
 */
import { useFacilityFilter } from '../../hooks/useFacilityFilter'

interface FacilityFilterBannerProps {
  className?: string
  /** Optional inline style overrides for layout adjustments. */
  style?: React.CSSProperties
}

export function FacilityFilterBanner({
  className = '',
  style,
}: FacilityFilterBannerProps) {
  const { isOverride, effectiveLabel, globalLabel, setOverride } = useFacilityFilter()

  if (!isOverride) return null

  return (
    <div
      role="status"
      aria-live="polite"
      className={className}
      style={{
        display: 'flex',
        alignItems: 'center',
        gap: 10,
        padding: '8px 12px',
        background: 'rgba(0, 195, 180, 0.08)',
        border: '1px solid var(--accent)',
        borderRadius: 'var(--r-md, 8px)',
        fontSize: 12,
        color: 'var(--ink)',
        ...style,
      }}
    >
      <span style={{ display: 'inline-flex', color: 'var(--accent)' }} aria-hidden>
        <FilterIcon />
      </span>
      <span style={{ flex: 1, minWidth: 0 }}>
        Filtered to <strong style={{ color: 'var(--accent)' }}>{effectiveLabel}</strong>
        <span style={{ color: 'var(--ink-mute)' }}>
          {' '}
          · your global view is <strong style={{ color: 'var(--ink)' }}>{globalLabel}</strong>
        </span>
      </span>
      <button
        type="button"
        onClick={() => setOverride(null)}
        aria-label="Clear facility filter"
        style={{
          padding: '4px 10px',
          fontSize: 12,
          fontWeight: 600,
          color: 'var(--accent)',
          background: 'transparent',
          border: '1px solid var(--accent)',
          borderRadius: 'var(--r-md, 6px)',
          cursor: 'pointer',
          whiteSpace: 'nowrap',
        }}
      >
        Clear filter
      </button>
    </div>
  )
}

function FilterIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden>
      <path
        d="M2 2h10l-3.6 4.5V12L5.6 10.5V6.5L2 2z"
        stroke="currentColor"
        strokeWidth="1.4"
        fill="none"
        strokeLinejoin="round"
      />
    </svg>
  )
}
