import { useState, type ReactNode } from 'react'
import { ChevronRight } from 'lucide-react'

/**
 * Disclosure wrapper for supporting evidence blocks (Top Campaigns,
 * Top Keywords, Underperformers, Data Summary, Methodology, etc.).
 *
 * Collapsed by default so the assistant message reads as Verdict +
 * Headline KPIs + 1 chart, with the rest tucked behind expansion. Power
 * users can open any section; casual users scan the takeaways and move
 * on. This is the "aggressive collapse" knob from the ClickUp ticket.
 *
 * Stateless on the server: open state is purely client-side per-render.
 * Same shape as a `<details>` element but styled to match the analyst
 * token palette and animated softly.
 */

interface CollapsibleBlockProps {
  /** Pill copy ("Top keywords • 10", "Methodology", etc.). */
  label: string
  /** Optional one-line subtitle rendered next to the chevron. */
  hint?: string
  /** Whether the section starts open. Defaults to false. */
  defaultOpen?: boolean
  children: ReactNode
}

export function CollapsibleBlock({
  label,
  hint,
  defaultOpen = false,
  children,
}: CollapsibleBlockProps) {
  const [open, setOpen] = useState(defaultOpen)
  return (
    <div className={`cla-collapsible ${open ? 'is-open' : ''}`}>
      <button
        type="button"
        className="cla-collapsible-toggle"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        <ChevronRight
          size={14}
          className="cla-collapsible-chevron"
          aria-hidden
        />
        <span className="cla-collapsible-label">{label}</span>
        {hint ? <span className="cla-collapsible-hint">{hint}</span> : null}
      </button>
      {open ? <div className="cla-collapsible-body">{children}</div> : null}
    </div>
  )
}
