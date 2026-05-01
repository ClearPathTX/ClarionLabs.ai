import type { ReactNode } from 'react'

/**
 * Shared eyebrow + title row used by every analyst response block and the
 * three Knowledge canvas sections. Mirrors the `.syn-slab .syn-eyebrow`
 * dot+halo pattern used across SynthReport / Pulse / Command so the analyst
 * surface stays in lockstep with the rest of the system.
 */
interface SectionHeaderProps {
  /** UPPERCASE small-caps label rendered with the teal dot + halo prefix.
   * Pick a semantic value per block kind (CLARION'S READ, KEY METRICS,
   * DATA SOURCES, etc.) — keep the wording stable so users build pattern
   * recognition across responses. */
  eyebrow: string
  /** Block title in normal case. Pass `null` to render an eyebrow-only
   * header (used by Knowledge canvas section labels). */
  title?: string | null
  /** Optional subtitle line under the title. */
  subtitle?: string | null
  /** Right-aligned slot — typically a PinButton or icon-button group. */
  rightSlot?: ReactNode
}

export function SectionHeader({
  eyebrow,
  title,
  subtitle,
  rightSlot,
}: SectionHeaderProps) {
  return (
    <div className="cla-block-head">
      <div className="cla-block-head-l">
        <span className="cla-eyebrow">{eyebrow}</span>
        {title ? <h3 className="cla-block-title">{title}</h3> : null}
        {subtitle ? <p className="cla-block-sub">{subtitle}</p> : null}
      </div>
      {rightSlot ? <div className="cla-block-head-r">{rightSlot}</div> : null}
    </div>
  )
}
