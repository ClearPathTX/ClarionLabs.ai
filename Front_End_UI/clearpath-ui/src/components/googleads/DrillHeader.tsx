import { Link } from 'react-router-dom'
import { ChevronRight, ArrowLeft, TrendingUp, TrendingDown, DollarSign, MousePointerClick, CheckCircle2, Activity } from 'lucide-react'
import { formatCurrency, formatNumber } from '../../lib/utils'
import type { GoogleAdsKPIs } from '../../services/googleAdsDashboardApi'

export interface Crumb {
  label: string
  to?: string
}

interface DrillHeaderProps {
  breadcrumb: Crumb[]
  title: string
  subtitle?: string
  kpis?: GoogleAdsKPIs | null
  backTo?: string
}

const DeltaBadge = ({ delta, hasBaseline }: { delta: number; hasBaseline: boolean }) => {
  if (!hasBaseline) {
    return <div className="text-xs font-medium text-slate-500">—</div>
  }
  const positive = delta >= 0
  const color = positive ? 'text-emerald-400' : 'text-rose-400'
  const Icon = positive ? TrendingUp : TrendingDown
  return (
    <div className={`flex items-center gap-1 text-xs font-medium ${color}`}>
      <Icon className="w-3 h-3" />
      {Math.abs(delta).toFixed(1)}%
    </div>
  )
}

const KpiTile = ({
  label,
  value,
  delta,
  prevValue,
  icon: Icon,
  format = 'number',
}: {
  label: string
  value: number
  delta: number
  prevValue: number
  icon: React.ComponentType<{ className?: string }>
  format?: 'number' | 'currency' | 'percent' | 'x'
}) => {
  const display =
    format === 'currency' ? formatCurrency(value)
    : format === 'percent' ? `${value.toFixed(2)}%`
    : format === 'x' ? `${value.toFixed(2)}x`
    : formatNumber(Math.round(value))
  // No WoW comparison when prior window was empty — avoids a misleading "0%".
  const hasBaseline = prevValue !== 0 || delta !== 0
  return (
    <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4 backdrop-blur-sm">
      <div className="flex items-start justify-between mb-2">
        <Icon className="w-5 h-5 text-cyan-400" />
        <DeltaBadge delta={delta} hasBaseline={hasBaseline} />
      </div>
      <div className="text-xs text-slate-400 uppercase tracking-wider">{label}</div>
      <div className="text-2xl font-bold text-slate-100 mt-1 font-mono">{display}</div>
    </div>
  )
}

export const DrillHeader = ({ breadcrumb, title, subtitle, kpis, backTo }: DrillHeaderProps) => {
  const back = backTo ?? breadcrumb[breadcrumb.length - 2]?.to ?? '/google-ads-dashboard'
  return (
    <div className="space-y-4 mb-6">
      <div className="flex items-center gap-2 text-xs text-slate-400">
        <Link
          to={back}
          className="inline-flex items-center gap-1 text-slate-300 hover:text-cyan-300 transition-colors"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          Back
        </Link>
        <span className="mx-1 text-slate-600">·</span>
        {breadcrumb.map((c, i) => {
          const isLast = i === breadcrumb.length - 1
          return (
            <span key={i} className="inline-flex items-center gap-1.5">
              {i > 0 && <ChevronRight className="w-3 h-3 text-slate-600" />}
              {c.to && !isLast ? (
                <Link to={c.to} className="hover:text-cyan-300 transition-colors">
                  {c.label}
                </Link>
              ) : (
                <span className={isLast ? 'text-cyan-300 font-medium' : ''}>{c.label}</span>
              )}
            </span>
          )
        })}
      </div>

      <div>
        <h1 className="text-2xl font-semibold text-slate-100">{title}</h1>
        {subtitle && <p className="text-sm text-slate-400 mt-1">{subtitle}</p>}
      </div>

      {kpis && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <KpiTile label="Spend" value={kpis.spend.value} delta={kpis.spend.delta} prevValue={kpis.spend.prev_value} icon={DollarSign} format="currency" />
          <KpiTile label="Clicks" value={kpis.clicks.value} delta={kpis.clicks.delta} prevValue={kpis.clicks.prev_value} icon={MousePointerClick} />
          <KpiTile label="Conversions" value={kpis.conversions.value} delta={kpis.conversions.delta} prevValue={kpis.conversions.prev_value} icon={CheckCircle2} />
          <KpiTile label="Cost / Conv" value={kpis.cost_per_conversion.value} delta={kpis.cost_per_conversion.delta} prevValue={kpis.cost_per_conversion.prev_value} icon={Activity} format="currency" />
        </div>
      )}
    </div>
  )
}
