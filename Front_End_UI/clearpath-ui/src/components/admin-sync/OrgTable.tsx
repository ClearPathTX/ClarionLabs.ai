import { useState, useMemo, useCallback } from 'react'
import {
  Activity,
  ChevronDown,
  ChevronUp,
  ChevronRight,
  LineChart,
  BarChart3,
} from 'lucide-react'
import { Badge } from '../ui/Badge'
import type { OrgSyncOverview, AdminOrgStatusResponse } from '../../services/analyticsApi'
import { relativeTime } from './helpers'
import type { SortField, SortOrder, PlatformFilter } from './types'
import { OrgDetailPanel } from './OrgDetailPanel'

interface Props {
  organizations: OrgSyncOverview[]
  platformFilter: PlatformFilter
  expandedOrgId: string | null
  orgDetailCache: Record<string, AdminOrgStatusResponse>
  orgDetailLoading: boolean
  onExpandOrg: (orgId: string) => void
}

function orgStatusBadge(status: string) {
  switch (status) {
    case 'healthy':
      return <Badge variant="success">Healthy</Badge>
    case 'syncing':
      return (
        <Badge variant="success">
          <span className="relative flex h-2 w-2 mr-1.5">
            <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-green-400 opacity-75" />
            <span className="relative inline-flex rounded-full h-2 w-2 bg-green-500" />
          </span>
          Syncing
        </Badge>
      )
    case 'failing':
      return <Badge variant="error">Failing</Badge>
    case 'stale':
      return <Badge variant="warning">Stale</Badge>
    case 'warning':
      return <Badge variant="warning">Warning</Badge>
    case 'no_accounts':
      return <Badge variant="default">No Accounts</Badge>
    default:
      return <Badge>{status}</Badge>
  }
}

// Platform status dot: green if connected & healthy, red if failing, gray if not connected
function PlatformDot({ connected, healthy, title }: { connected: boolean; healthy: boolean; title: string }) {
  if (!connected) {
    return <span className="w-2.5 h-2.5 rounded-full bg-gray-700" title={`${title}: not connected`} />
  }
  return (
    <span
      className={`w-2.5 h-2.5 rounded-full ${healthy ? 'bg-green-400' : 'bg-red-400'}`}
      title={`${title}: ${healthy ? 'healthy' : 'issue detected'}`}
    />
  )
}

function SortHeader({
  field,
  label,
  currentField,
  currentOrder,
  onSort,
  align = 'left',
}: {
  field: SortField
  label: string
  currentField: SortField
  currentOrder: SortOrder
  onSort: (field: SortField) => void
  align?: 'left' | 'right' | 'center'
}) {
  const isActive = currentField === field
  const alignClass =
    align === 'right' ? 'justify-end' : align === 'center' ? 'justify-center' : 'justify-start'

  return (
    <th className={`px-4 py-3 text-${align}`}>
      <button
        onClick={() => onSort(field)}
        className={`flex items-center gap-1 ${alignClass} w-full text-xs uppercase tracking-wider font-semibold transition-colors ${
          isActive ? 'text-cyan-400' : 'text-gray-400 hover:text-gray-200'
        }`}
      >
        {label}
        {isActive ? (
          currentOrder === 'asc' ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />
        ) : (
          <ChevronDown className="w-3 h-3 opacity-30" />
        )}
      </button>
    </th>
  )
}

export function OrgTable({
  organizations,
  platformFilter,
  expandedOrgId,
  orgDetailCache,
  orgDetailLoading,
  onExpandOrg,
}: Props) {
  const [sortField, setSortField] = useState<SortField>('failing_accounts')
  const [sortOrder, setSortOrder] = useState<SortOrder>('desc')

  const handleSort = useCallback((field: SortField) => {
    if (sortField === field) {
      setSortOrder(prev => (prev === 'asc' ? 'desc' : 'asc'))
    } else {
      setSortField(field)
      setSortOrder(field === 'failing_accounts' ? 'desc' : 'asc')
    }
  }, [sortField])

  // Filter orgs by platform if a service card is selected
  const filteredOrgs = useMemo(() => {
    if (platformFilter === 'all') return organizations
    return organizations.filter(org => {
      switch (platformFilter) {
        case 'meta_ads': return org.meta_accounts_count > 0
        case 'google_ads': return org.google_accounts_count > 0
        case 'ga4': return org.ga4_accounts_count > 0
        case 'salesforce': return org.salesforce_connected
        case 'ctm': return org.ctm_connected
        default: return true
      }
    })
  }, [organizations, platformFilter])

  const sortedOrgs = useMemo(() => {
    const orgs = [...filteredOrgs]
    orgs.sort((a, b) => {
      let aVal: string | number
      let bVal: string | number

      switch (sortField) {
        case 'organization_name':
          aVal = a.organization_name.toLowerCase()
          bVal = b.organization_name.toLowerCase()
          break
        case 'accounts':
          aVal = a.meta_accounts_count + a.google_accounts_count + a.ga4_accounts_count +
            (a.salesforce_connected ? 1 : 0) + (a.ctm_connected ? 1 : 0)
          bVal = b.meta_accounts_count + b.google_accounts_count + b.ga4_accounts_count +
            (b.salesforce_connected ? 1 : 0) + (b.ctm_connected ? 1 : 0)
          break
        case 'active_jobs':
          aVal = a.active_jobs
          bVal = b.active_jobs
          break
        case 'failing_accounts':
          aVal = a.failing_accounts
          bVal = b.failing_accounts
          break
        case 'last_activity':
          aVal = a.last_activity ? new Date(a.last_activity).getTime() : 0
          bVal = b.last_activity ? new Date(b.last_activity).getTime() : 0
          break
        case 'status': {
          const statusOrder: Record<string, number> = { failing: 0, stale: 1, warning: 2, syncing: 3, healthy: 4, no_accounts: 5 }
          aVal = statusOrder[a.status] ?? 6
          bVal = statusOrder[b.status] ?? 6
          break
        }
        default:
          aVal = 0
          bVal = 0
      }

      if (typeof aVal === 'string') {
        return sortOrder === 'asc' ? aVal.localeCompare(bVal as string) : (bVal as string).localeCompare(aVal)
      }
      return sortOrder === 'asc' ? (aVal as number) - (bVal as number) : (bVal as number) - (aVal as number)
    })
    return orgs
  }, [filteredOrgs, sortField, sortOrder])

  return (
    <div>
      <h2 className="text-lg font-semibold text-white mb-4 flex items-center gap-2">
        <Activity className="w-5 h-5 text-gray-400" />
        Organizations ({filteredOrgs.length})
        {platformFilter !== 'all' && (
          <span className="text-sm text-cyan-400 font-normal ml-2">
            filtered by {platformFilter.replace('_', ' ')}
          </span>
        )}
      </h2>

      <div className="bg-surface/50 border border-navy-600/30 rounded-xl overflow-hidden">
        {sortedOrgs.length === 0 ? (
          <div className="px-6 py-16 text-center text-gray-500">
            No organizations found.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="bg-surface/50 border-b border-navy-700">
                  <th className="w-8 px-4 py-3" />
                  <SortHeader
                    field="organization_name" label="Organization"
                    currentField={sortField} currentOrder={sortOrder} onSort={handleSort}
                  />
                  <th className="px-4 py-3">
                    <span className="text-xs uppercase tracking-wider font-semibold text-gray-400">
                      Services
                    </span>
                  </th>
                  <SortHeader
                    field="active_jobs" label="Active"
                    currentField={sortField} currentOrder={sortOrder} onSort={handleSort} align="right"
                  />
                  <SortHeader
                    field="failing_accounts" label="Issues"
                    currentField={sortField} currentOrder={sortOrder} onSort={handleSort} align="right"
                  />
                  <SortHeader
                    field="last_activity" label="Last Activity"
                    currentField={sortField} currentOrder={sortOrder} onSort={handleSort}
                  />
                  <SortHeader
                    field="status" label="Status"
                    currentField={sortField} currentOrder={sortOrder} onSort={handleSort} align="center"
                  />
                </tr>
              </thead>
              <tbody>
                {sortedOrgs.map(org => {
                  const isExpanded = expandedOrgId === org.organization_id
                  const totalIssues = org.failing_accounts + org.stale_accounts + org.warning_accounts

                  return (
                    <OrgRow
                      key={org.organization_id}
                      org={org}
                      isExpanded={isExpanded}
                      totalIssues={totalIssues}
                      onToggle={() => onExpandOrg(org.organization_id)}
                      orgDetail={orgDetailCache[org.organization_id] ?? null}
                      orgDetailLoading={isExpanded && orgDetailLoading && !orgDetailCache[org.organization_id]}
                    />
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}

function OrgRow({
  org,
  isExpanded,
  totalIssues,
  onToggle,
  orgDetail,
  orgDetailLoading,
}: {
  org: OrgSyncOverview
  isExpanded: boolean
  totalIssues: number
  onToggle: () => void
  orgDetail: AdminOrgStatusResponse | null
  orgDetailLoading: boolean
}) {
  return (
    <>
      <tr
        onClick={onToggle}
        className="border-b border-navy-700/50 hover:bg-navy-700/30 transition-colors cursor-pointer"
      >
        <td className="px-4 py-3">
          {isExpanded ? (
            <ChevronDown className="w-4 h-4 text-cyan-400" />
          ) : (
            <ChevronRight className="w-4 h-4 text-gray-500" />
          )}
        </td>
        <td className="px-4 py-3">
          <span className="text-sm font-medium text-white">{org.organization_name}</span>
        </td>
        <td className="px-4 py-3">
          <div className="flex items-center gap-2">
            {org.meta_accounts_count > 0 && (
              <span className="flex items-center gap-1 text-xs text-indigo-400" title={`${org.meta_accounts_count} Meta`}>
                <LineChart className="w-3.5 h-3.5" />
                <span className="text-gray-500">{org.meta_accounts_count}</span>
              </span>
            )}
            {org.google_accounts_count > 0 && (
              <span className="flex items-center gap-1 text-xs text-blue-400" title={`${org.google_accounts_count} Google`}>
                <BarChart3 className="w-3.5 h-3.5" />
                <span className="text-gray-500">{org.google_accounts_count}</span>
              </span>
            )}
            {org.ga4_accounts_count > 0 && (
              <span className="flex items-center gap-1 text-xs text-orange-400" title={`${org.ga4_accounts_count} GA4`}>
                <BarChart3 className="w-3.5 h-3.5" />
                <span className="text-gray-500">{org.ga4_accounts_count}</span>
              </span>
            )}
            {org.salesforce_connected && (
              <PlatformDot connected={true} healthy={org.salesforce_healthy} title="Salesforce" />
            )}
            {org.ctm_connected && (
              <PlatformDot connected={true} healthy={org.ctm_healthy} title="CTM" />
            )}
            {!org.meta_accounts_count && !org.google_accounts_count && !org.ga4_accounts_count &&
             !org.salesforce_connected && !org.ctm_connected && (
              <span className="text-xs text-gray-600">--</span>
            )}
          </div>
        </td>
        <td className="px-4 py-3 text-right">
          <span className={`text-sm font-mono ${org.active_jobs > 0 ? 'text-blue-400' : 'text-gray-500'}`}>
            {org.active_jobs}
          </span>
        </td>
        <td className="px-4 py-3 text-right">
          {totalIssues > 0 ? (
            <div className="flex items-center justify-end gap-1.5">
              {org.failing_accounts > 0 && (
                <span className="text-sm font-mono text-red-400 font-semibold">{org.failing_accounts}F</span>
              )}
              {org.stale_accounts > 0 && (
                <span className="text-sm font-mono text-yellow-400">{org.stale_accounts}S</span>
              )}
              {org.warning_accounts > 0 && (
                <span className="text-sm font-mono text-orange-400">{org.warning_accounts}W</span>
              )}
            </div>
          ) : (
            <span className="text-sm font-mono text-gray-500">0</span>
          )}
        </td>
        <td className="px-4 py-3">
          <span className="text-xs text-gray-500">{relativeTime(org.last_activity)}</span>
        </td>
        <td className="px-4 py-3 text-center">{orgStatusBadge(org.status)}</td>
      </tr>
      {isExpanded && (
        <tr>
          <td colSpan={7} className="p-0">
            <OrgDetailPanel orgDetail={orgDetail} loading={orgDetailLoading} />
          </td>
        </tr>
      )}
    </>
  )
}
