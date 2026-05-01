import type { MouseEvent, ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { ChevronDown } from 'lucide-react'

/* ============================================================
 * Breadcrumb — dumb renderer for the global nav.
 * ------------------------------------------------------------
 * Renders an ordered list of crumbs separated by the typographic
 * single-right-pointing-angle-quote `›` (U+203A). Each crumb is
 * either a clickable link (when `path` is set) or plain text
 * (the last crumb / current page).
 *
 * One crumb may carry a `caret` boolean — that's the active-module
 * crumb. It renders a small chevron-down after the label, calls
 * `onCaretClick` when the whole crumb is pressed, and reflects
 * `caretExpanded` via aria-expanded so a11y readers see the menu
 * state. The menu itself (ModuleSwitcher) is mounted by the
 * caller — Breadcrumb is purely visual.
 * ============================================================ */

export interface BreadcrumbItem {
  /** Text shown in the crumb. */
  label: string
  /** When set, the crumb becomes a clickable link to this path.
   *  Omit on the last (current-page) crumb. */
  path?: string
  /** Marks this crumb as the active-module switcher trigger.
   *  Renders a small chevron-down after the label and routes
   *  clicks to `onCaretClick` instead of navigating. */
  caret?: boolean
  /** When `caret` is true: the menu's open state, threaded back
   *  to aria-expanded so SR users hear "expanded / collapsed". */
  caretExpanded?: boolean
  /** When `caret` is true: invoked on click. */
  onCaretClick?: (e: MouseEvent<HTMLButtonElement>) => void
}

export interface BreadcrumbProps {
  items: BreadcrumbItem[]
  /** Optional class on the root `<nav>`. */
  className?: string
  /** When true, prepend a non-clickable spacer before the first crumb.
   *  (Used by GlobalNav when ClarionMark sits to the left of the trail.) */
  leadingSpacer?: ReactNode
}

export function Breadcrumb({ items, className = '', leadingSpacer }: BreadcrumbProps) {
  const navigate = useNavigate()

  return (
    <nav
      className={`global-breadcrumb ${className}`.trim()}
      aria-label="Breadcrumb"
    >
      {leadingSpacer}
      <ol className="global-breadcrumb-list">
        {items.map((item, i) => {
          const isLast = i === items.length - 1
          const isCaret = !!item.caret

          return (
            <li key={`${item.label}-${i}`} className="global-breadcrumb-item">
              {i > 0 && (
                <span aria-hidden className="global-breadcrumb-sep">›</span>
              )}

              {isCaret ? (
                <button
                  type="button"
                  className={`global-breadcrumb-crumb global-breadcrumb-crumb-active${
                    item.caretExpanded ? ' is-open' : ''
                  }`}
                  aria-haspopup="menu"
                  aria-expanded={!!item.caretExpanded}
                  onClick={item.onCaretClick}
                >
                  <span className="global-breadcrumb-crumb-label">{item.label}</span>
                  <ChevronDown
                    className="global-breadcrumb-caret"
                    size={12}
                    aria-hidden
                  />
                </button>
              ) : item.path && !isLast ? (
                <button
                  type="button"
                  className="global-breadcrumb-crumb global-breadcrumb-crumb-link"
                  onClick={() => navigate(item.path!)}
                >
                  {item.label}
                </button>
              ) : (
                <span
                  className={`global-breadcrumb-crumb global-breadcrumb-crumb-current`}
                  aria-current={isLast ? 'page' : undefined}
                >
                  {item.label}
                </span>
              )}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}

export default Breadcrumb
