import React from 'react'

type Accent = 'cyan' | 'emerald' | 'rose' | 'amber' | 'indigo' | 'purple' | 'blue'

const ACCENT_MAP: Record<Accent, { border: string; glow: string; icon: string; bar: string }> = {
  cyan: { border: 'border-navy-700/40', glow: 'shadow-cyan-500/10', icon: 'text-cyan-400', bar: 'bg-cyan-500' },
  emerald: { border: 'border-navy-700/40', glow: 'shadow-emerald-500/10', icon: 'text-emerald-400', bar: 'bg-emerald-500' },
  rose: { border: 'border-navy-700/40', glow: 'shadow-rose-500/10', icon: 'text-rose-400', bar: 'bg-rose-500' },
  amber: { border: 'border-navy-700/40', glow: 'shadow-amber-500/10', icon: 'text-amber-400', bar: 'bg-amber-500' },
  indigo: { border: 'border-navy-700/40', glow: 'shadow-indigo-500/10', icon: 'text-indigo-400', bar: 'bg-indigo-500' },
  purple: { border: 'border-navy-700/40', glow: 'shadow-purple-500/10', icon: 'text-purple-400', bar: 'bg-purple-500' },
  blue: { border: 'border-navy-700/40', glow: 'shadow-blue-500/10', icon: 'text-blue-400', bar: 'bg-blue-500' },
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
      className={`relative rounded-xl border ${a.border} bg-navy-800/50 shadow-lg ${a.glow} overflow-hidden flex flex-col backdrop-blur-sm ${className}`}
    >
      {/* Left accent bar */}
      <div className={`absolute left-0 top-0 bottom-0 w-1 ${a.bar} rounded-l-xl`} />

      {!compact && (title || Icon) && (
        <div className="pl-5 pr-5 pt-5 pb-4 border-b border-navy-700/30">
          <div className="flex items-start gap-3">
            {Icon && (
              <div className="shrink-0 w-9 h-9 rounded-lg bg-navy-700/40 flex items-center justify-center">
                <Icon className={`w-4.5 h-4.5 ${a.icon}`} />
              </div>
            )}
            <div className="min-w-0">
              {title && <h3 className="text-sm font-semibold text-white">{title}</h3>}
              {subtitle && <p className="text-[11px] text-gray-400 mt-0.5 leading-snug">{subtitle}</p>}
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
    className="w-full py-2.5 text-xs text-gray-400 hover:text-white hover:bg-navy-700/30 transition-colors border-t border-navy-700/30 flex items-center justify-center gap-1.5 group"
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
    <div className={`relative rounded-lg border ${a.border} bg-navy-800/40 p-4 overflow-hidden`}>
      <div className={`absolute left-0 top-0 bottom-0 w-0.5 ${a.bar}`} />
      <div className="flex items-center gap-2 mb-2">
        <Icon className={`w-3.5 h-3.5 ${a.icon}`} />
        <span className={`text-[10px] font-medium ${a.icon} opacity-80 uppercase tracking-wider`}>{label}</span>
      </div>
      <p className="text-2xl font-bold text-white">{value}</p>
      {subtext && <p className="text-[10px] text-gray-500 mt-1">{subtext}</p>}
    </div>
  )
}

/** Standard field label used in detail pages */
export const FieldLabel = ({ children }: { children: React.ReactNode }) => (
  <span className="text-xs text-gray-400 uppercase tracking-wider">{children}</span>
)

export default GlassCard
