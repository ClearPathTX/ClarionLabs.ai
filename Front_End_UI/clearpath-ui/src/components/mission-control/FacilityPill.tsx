import { McIcon } from './McIcon'

/* ============================================================
 * FacilityPill — tiny inline label marking which facility an
 * insight / anomaly / brief belongs to, in the per-facility
 * Pulse + Command Center breakdown.
 *
 * Renders nothing when `facility` is null/undefined (org-level
 * or unattributed item, or an org-level-only org) so callers
 * can drop it in unconditionally:
 *
 *   <FacilityPill facility={item.facility} />
 * ============================================================ */

export interface FacilityPillProps {
  facility?: { id: string; name: string } | null
  className?: string
}

export function FacilityPill({ facility, className }: FacilityPillProps) {
  if (!facility?.name) return null
  return (
    <span
      className={`mc-facility-pill${className ? ` ${className}` : ''}`}
      title={`Facility: ${facility.name}`}
    >
      <McIcon name="map-pin" className="mc-facility-pill-icon" size={11} />
      <span className="mc-facility-pill-name">{facility.name}</span>
    </span>
  )
}

export default FacilityPill
