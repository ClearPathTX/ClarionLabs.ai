import {
  LineChart,
  BarChart3,
  Cloud,
  Phone,
  Cog,
  CheckCircle2,
  AlertTriangle,
  Clock,
} from 'lucide-react'
import type {
  SyncMonitorOverviewResponse,
  AdminSyncMetrics,
  WorkerStatusResponse,
} from '../../services/analyticsApi'
import type { PlatformFilter } from './types'

interface Props {
  overview: SyncMonitorOverviewResponse | null
  metrics: AdminSyncMetrics | null
  workerStatus: WorkerStatusResponse | null
  activeFilter: PlatformFilter
  onFilterChange: (filter: PlatformFilter) => void
}

interface ServiceCardData {
  key: PlatformFilter
  name: string
  icon: React.ReactNode
  accountCount: number
  failingCount: number
  staleCount: number
  successRate: number | null
  itemsSynced24h: number
  isActive: boolean
}

function formatNumber(n: number): string {
  if (n >= 1000000) return `${(n / 1000000).toFixed(1)}M`
  if (n >= 1000) return `${(n / 1000).toFixed(1)}K`
  return n.toLocaleString()
}

export function ServiceGrid({ overview, metrics, workerStatus, activeFilter, onFilterChange }: Props) {
  if (!overview) return null

  // Aggregate per-service stats from overview
  const services: ServiceCardData[] = []

  // Meta Ads
  const metaOrgs = overview.organizations.filter(o => o.meta_accounts_count > 0)
  services.push({
    key: 'meta_ads',
    name: 'Meta Ads',
    icon: <LineChart className="w-5 h-5" />,
    accountCount: metaOrgs.reduce((s, o) => s + o.meta_accounts_count, 0),
    failingCount: 0, // computed from health data
    staleCount: 0,
    successRate: metrics?.platform_breakdown?.meta_ads?.success_rate ?? null,
    itemsSynced24h: metrics?.platform_breakdown?.meta_ads?.items_synced_24h ?? 0,
    isActive: metaOrgs.length > 0,
  })

  // Google Ads
  const googleOrgs = overview.organizations.filter(o => o.google_accounts_count > 0)
  services.push({
    key: 'google_ads',
    name: 'Google Ads',
    icon: <BarChart3 className="w-5 h-5" />,
    accountCount: googleOrgs.reduce((s, o) => s + o.google_accounts_count, 0),
    failingCount: 0,
    staleCount: 0,
    successRate: metrics?.platform_breakdown?.google_ads?.success_rate ?? null,
    itemsSynced24h: metrics?.platform_breakdown?.google_ads?.items_synced_24h ?? 0,
    isActive: googleOrgs.length > 0,
  })

  // GA4
  const ga4Orgs = overview.organizations.filter(o => o.ga4_accounts_count > 0)
  services.push({
    key: 'ga4',
    name: 'GA4',
    icon: <BarChart3 className="w-5 h-5" />,
    accountCount: ga4Orgs.reduce((s, o) => s + o.ga4_accounts_count, 0),
    failingCount: 0,
    staleCount: 0,
    successRate: metrics?.platform_breakdown?.ga4?.success_rate ?? null,
    itemsSynced24h: metrics?.platform_breakdown?.ga4?.items_synced_24h ?? 0,
    isActive: ga4Orgs.length > 0,
  })

  // Salesforce
  const sfOrgs = overview.organizations.filter(o => o.salesforce_connected)
  const sfUnhealthy = overview.organizations.filter(o => o.salesforce_connected && !o.salesforce_healthy).length
  services.push({
    key: 'salesforce',
    name: 'Salesforce',
    icon: <Cloud className="w-5 h-5" />,
    accountCount: sfOrgs.length,
    failingCount: sfUnhealthy,
    staleCount: 0,
    successRate: metrics?.platform_breakdown?.salesforce?.success_rate ?? null,
    itemsSynced24h: metrics?.platform_breakdown?.salesforce?.items_synced_24h ?? 0,
    isActive: sfOrgs.length > 0,
  })

  // CTM
  const ctmOrgs = overview.organizations.filter(o => o.ctm_connected)
  const ctmUnhealthy = overview.organizations.filter(o => o.ctm_connected && !o.ctm_healthy).length
  services.push({
    key: 'ctm',
    name: 'CTM',
    icon: <Phone className="w-5 h-5" />,
    accountCount: ctmOrgs.length,
    failingCount: ctmUnhealthy,
    staleCount: 0,
    successRate: metrics?.platform_breakdown?.ctm?.success_rate ?? null,
    itemsSynced24h: metrics?.platform_breakdown?.ctm?.items_synced_24h ?? 0,
    isActive: ctmOrgs.length > 0,
  })

  // Worker status card
  const workerCount = workerStatus?.worker_count ?? 0
  const staleBeatTasks = workerStatus?.beat_tasks?.filter(t => t.status === 'stale').length ?? 0
  const totalBeatTasks = workerStatus?.beat_tasks?.length ?? 0
  const healthyBeatTasks = workerStatus?.beat_tasks?.filter(t => t.status === 'healthy').length ?? 0

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
      {services.map((svc) => {
        const isSelected = activeFilter === svc.key
        const hasProblem = svc.failingCount > 0
        const borderColor = isSelected
          ? 'border-cyan-500/50 ring-1 ring-cyan-500/20'
          : hasProblem
            ? 'border-red-500/30 hover:border-red-500/50'
            : 'border-navy-600/30 hover:border-navy-500/40'

        return (
          <button
            key={svc.key}
            onClick={() => onFilterChange(isSelected ? 'all' : svc.key)}
            className={`bg-navy-800/50 border rounded-xl p-4 text-left transition-all ${borderColor}`}
          >
            <div className="flex items-center justify-between mb-2">
              <div className="flex items-center gap-2">
                <span className={svc.isActive ? 'text-gray-300' : 'text-gray-600'}>{svc.icon}</span>
                <span className={`text-sm font-semibold ${svc.isActive ? 'text-white' : 'text-gray-600'}`}>
                  {svc.name}
                </span>
              </div>
              {svc.isActive && (
                svc.failingCount > 0 ? (
                  <AlertTriangle className="w-4 h-4 text-red-400" />
                ) : (
                  <CheckCircle2 className="w-4 h-4 text-green-400" />
                )
              )}
            </div>
            {svc.isActive ? (
              <div className="flex items-center gap-3 text-xs text-gray-400">
                <span>{svc.accountCount} acct{svc.accountCount !== 1 ? 's' : ''}</span>
                {svc.successRate != null && (
                  <span className={svc.successRate >= 95 ? 'text-green-400' : svc.successRate >= 85 ? 'text-yellow-400' : 'text-red-400'}>
                    {svc.successRate.toFixed(0)}%
                  </span>
                )}
                {svc.itemsSynced24h > 0 && (
                  <span>{formatNumber(svc.itemsSynced24h)}/24h</span>
                )}
                {svc.failingCount > 0 && (
                  <span className="text-red-400">{svc.failingCount} failing</span>
                )}
              </div>
            ) : (
              <p className="text-xs text-gray-600">No connections</p>
            )}
          </button>
        )
      })}

      {/* Celery Workers card */}
      <button
        onClick={() => {}} // Workers card doesn't filter, just informational
        className="bg-navy-800/50 border border-navy-600/30 hover:border-navy-500/40 rounded-xl p-4 text-left transition-all cursor-default"
      >
        <div className="flex items-center justify-between mb-2">
          <div className="flex items-center gap-2">
            <Cog className="w-5 h-5 text-gray-300" />
            <span className="text-sm font-semibold text-white">Celery Workers</span>
          </div>
          {staleBeatTasks > 0 ? (
            <AlertTriangle className="w-4 h-4 text-yellow-400" />
          ) : workerCount > 0 ? (
            <CheckCircle2 className="w-4 h-4 text-green-400" />
          ) : (
            <Clock className="w-4 h-4 text-gray-500" />
          )}
        </div>
        <div className="flex items-center gap-3 text-xs text-gray-400">
          <span>{workerCount} worker{workerCount !== 1 ? 's' : ''}</span>
          <span>{healthyBeatTasks}/{totalBeatTasks} tasks ok</span>
          {staleBeatTasks > 0 && (
            <span className="text-yellow-400">{staleBeatTasks} stale</span>
          )}
        </div>
      </button>
    </div>
  )
}
