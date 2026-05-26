import { usePicklists } from '../../hooks/usePicklists'

/**
 * Colored pill that renders a lead_status value next to a prospect's name.
 * Reads the label + Tailwind color class from the org's picklist values via
 * the shared usePicklists cache, so admins editing picklist colors in
 * CRMSettings see the badge update site-wide without a deploy.
 *
 * Falls back gracefully when:
 *   - status is null/empty   → renders nothing (no placeholder noise)
 *   - picklist not loaded    → renders the raw value with a neutral color
 *                              (avoids a layout shift once the cache lands)
 *   - status not in picklist → renders the raw value with a neutral color
 *                              (handles legacy/deleted picklist values)
 */
export interface LeadStatusBadgeProps {
  status: string | null | undefined
  /** Compact variant for table rows; default is the larger detail-header look. */
  size?: 'sm' | 'md'
  /** Extra Tailwind classes (e.g. shrink-0 inside a flex parent). */
  className?: string
}

const NEUTRAL_COLOR = 'bg-slate-500/15 text-slate-300'

export const LeadStatusBadge = ({
  status,
  size = 'md',
  className = '',
}: LeadStatusBadgeProps) => {
  const { getLabel, getColor } = usePicklists()

  if (!status) return null

  const label = getLabel('lead_status', status)
  const color = getColor('lead_status', status) ?? NEUTRAL_COLOR

  // Tighter padding/text for sm so the badge fits cleanly inline with a
  // prospect name in the table without bumping row height.
  const sizing =
    size === 'sm'
      ? 'px-1.5 py-0.5 text-[10px]'
      : 'px-2 py-0.5 text-[11px]'

  return (
    <span
      className={`inline-flex items-center rounded-full font-medium whitespace-nowrap ${sizing} ${color} ${className}`}
      title={`Status: ${label}`}
    >
      {label}
    </span>
  )
}

export default LeadStatusBadge
