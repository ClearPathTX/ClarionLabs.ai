import type { ConnectionHealthResponse } from '../../services/analyticsApi'

interface Props {
  healthData: ConnectionHealthResponse
}

export function ConnectionHealthBar({ healthData }: Props) {
  if (healthData.total_accounts === 0) return null

  const segments = [
    { count: healthData.healthy, color: 'bg-green-400', label: 'Healthy', textColor: 'text-green-300' },
    { count: healthData.warning, color: 'bg-orange-400', label: 'Warning', textColor: 'text-orange-300' },
    { count: healthData.stale, color: 'bg-yellow-400', label: 'Stale', textColor: 'text-yellow-300' },
    { count: healthData.failing, color: 'bg-red-400', label: 'Failing', textColor: 'text-red-300' },
    { count: healthData.inactive, color: 'bg-gray-500', label: 'Inactive', textColor: 'text-gray-400' },
  ].filter(s => s.count > 0)

  return (
    <div className="bg-navy-800/30 border border-navy-700/30 rounded-xl p-4">
      <div className="flex items-center gap-4 flex-wrap">
        <span className="text-xs font-semibold text-gray-400 uppercase tracking-wider">
          Connection Health
        </span>

        {segments.map(seg => (
          <div key={seg.label} className="flex items-center gap-1.5">
            <div className={`w-2.5 h-2.5 rounded-full ${seg.color}`} />
            <span className={`text-sm ${seg.textColor}`}>
              {seg.count} {seg.label}
            </span>
          </div>
        ))}

        {/* Visual bar */}
        <div className="flex-1 min-w-[200px]">
          <div className="flex h-2 rounded-full overflow-hidden bg-navy-700">
            {segments.map(seg => (
              <div
                key={seg.label}
                className={`${seg.color} transition-all`}
                style={{ width: `${(seg.count / healthData.total_accounts) * 100}%` }}
              />
            ))}
          </div>
        </div>
        <span className="text-xs text-gray-500">{healthData.total_accounts} total</span>
      </div>
    </div>
  )
}
