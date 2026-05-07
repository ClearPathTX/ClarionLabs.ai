import React from 'react'

/* ============================================================
 * GlassCard — tokenized against Clarion design system.
 * The "Glass" name is historical; cards are now solid surfaces
 * with a left accent bar. Light/dark resolves via the global
 * cascade (see clarion-tokens.css).
 * ============================================================ */

type Accent = 'cyan' | 'emerald' | 'rose' | 'amber' | 'indigo' | 'purple' | 'blue'

// Each accent maps to a token role. Decorative-but-categorical
// colors (indigo, purple, blue) reuse semantic tokens rather than
// inventing new ones — keeps the palette aligned with the rest of
// the app while preserving column-to-column distinction.
const ACCENT_MAP: Record<Accent, { icon: string; bar: string }> = {
  cyan:    { icon: 'text-(--accent)',   bar: 'bg-(--accent)' },
  emerald: { icon: 'text-(--ok)',       bar: 'bg-(--ok)' },
  rose:    { icon: 'text-(--accent-2)', bar: 'bg-(--accent-2)' },
  amber:   { icon: 'text-(--warn)',     bar: 'bg-(--warn)' },
  indigo:  { icon: 'text-(--accent-2)', bar: 'bg-(--accent-2)' },
  purple:  { icon: 'text-(--accent-2)', bar: 'bg-(--accent-2)' },
  blue:    { icon: 'text-(--accent)',   bar: 'bg-(--accent)' },
}

interface GlassCardProps {
  /** Card title */
  title?: string
  /** Subtitle shown under the title */
  subtitle?: string
  /** Icon component rendered in the header */
  icon?: React.ComponentType<{ className?: string }>
  /** Accent color theme */
  accent?: Accent
  /** Card content */
  children: React.ReactNode
  /** Footer content (rendered below the card body with a top border) */
  footer?: React.ReactNode
  /** Additional CSS classes on the outer wrapper */
  className?: string
  /** If true, renders without the header (icon + title + subtitle) */
  compact?: boolean
}

export const GlassCard = ({
  title,
  subtitle,
  icon: Icon,
  accent = 'cyan',
  children,
  footer,
  className = '',
  compact = false,
}: GlassCardProps) => {
  const a = ACCENT_MAP[accent]

  return (
    <div
      className={`relative rounded-xl border border-(--hairline) bg-(--surface) shadow-(--shadow-sm) overflow-hidden flex flex-col ${className}`}
    >
      {/* Left accent bar */}
      <div className={`absolute left-0 top-0 bottom-0 w-1 ${a.bar} rounded-l-xl`} />

      {!compact && (title || Icon) && (
        <div className="pl-5 pr-5 pt-5 pb-4 border-b border-(--hairline)">
          <div className="flex items-start gap-3">
            {Icon && (
              <div className="shrink-0 w-9 h-9 rounded-lg bg-(--surface-3) flex items-center justify-center">
                <Icon className={`w-4.5 h-4.5 ${a.icon}`} />
              </div>
            )}
            <div className="min-w-0">
              {title && <h3 className="text-sm font-semibold text-(--ink)">{title}</h3>}
              {subtitle && <p className="text-[11px] text-(--ink-soft) mt-0.5 leading-snug">{subtitle}</p>}
            </div>
          </div>
        </div>
      )}
      <div className="flex-1 pl-5 pr-5 py-4">{children}</div>
      {footer}
    </div>
  )
}

/** Clickable footer link for GlassCards (e.g. "View Opportunities →") */
export const GlassCardFooterLink = ({
  label,
  onClick,
}: {
  label: string
  onClick: () => void
}) => (
  <button
    onClick={onClick}
    className="w-full py-2.5 text-xs text-(--ink-soft) hover:text-(--ink) hover:bg-(--surface-2) transition-colors border-t border-(--hairline) flex items-center justify-center gap-1.5 group"
  >
    {label}
    <svg
      className="w-3.5 h-3.5 transition-transform group-hover:translate-x-0.5"
      fill="none"
      viewBox="0 0 24 24"
      strokeWidth={2}
      stroke="currentColor"
    >
      <path strokeLinecap="round" strokeLinejoin="round" d="M13.5 4.5 21 12m0 0-7.5 7.5M21 12H3" />
    </svg>
  </button>
)

/** Stat widget card (used in dashboards for KPI tiles) */
export const StatCard = ({
  label,
  value,
  icon: Icon,
  accent = 'cyan',
  subtext,
}: {
  label: string
  value: string | number
  icon: React.ComponentType<{ className?: string }>
  accent?: Accent
  subtext?: string
}) => {
  const a = ACCENT_MAP[accent]
  return (
    <div className="relative rounded-lg border border-(--hairline) bg-(--surface) p-4 overflow-hidden">
      <div className={`absolute left-0 top-0 bottom-0 w-0.5 ${a.bar}`} />
      <div className="flex items-center gap-2 mb-2">
        <Icon className={`w-3.5 h-3.5 ${a.icon}`} />
        <span className={`text-[10px] font-medium ${a.icon} opacity-80 uppercase tracking-wider`}>{label}</span>
      </div>
      <p className="text-2xl font-bold text-(--ink)">{value}</p>
      {subtext && <p className="text-[10px] text-(--ink-mute) mt-1">{subtext}</p>}
    </div>
  )
}

/** Standard field label used in detail pages */
export const FieldLabel = ({ children }: { children: React.ReactNode }) => (
  <span className="text-xs text-(--ink-mute) uppercase tracking-wider">{children}</span>
)

export default GlassCard
