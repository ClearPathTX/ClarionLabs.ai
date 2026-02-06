import type { RepSessionStatus } from '../../services/dialerAdminApi'

interface ProfileTabProps {
  rep: RepSessionStatus
}

export const ProfileTab = ({ rep }: ProfileTabProps) => {
  const sessionDuration = rep.started_at
    ? Math.floor((new Date().getTime() - new Date(rep.started_at).getTime()) / 60000)
    : 0

  const hours = Math.floor(sessionDuration / 60)
  const minutes = sessionDuration % 60

  return (
    <div className="space-y-6">
      {/* Contact Info */}
      <div className="bg-navy-700/30 rounded-lg p-6 border border-navy-600/20">
        <h3 className="text-lg font-semibold text-cyan-400 mb-4">Contact Information</h3>
        <div className="space-y-3">
          <div className="flex justify-between items-center">
            <span className="text-gray-500">Email:</span>
            <span className="text-blue-400 font-mono">{rep.email || 'Not available'}</span>
          </div>
          <div className="flex justify-between items-center">
            <span className="text-gray-500">Transfer Phone:</span>
            <span className="text-blue-400 font-mono">{rep.transfer_phone || 'Not set'}</span>
          </div>
          <div className="flex justify-between items-center">
            <span className="text-gray-500">Last Login:</span>
            <span className="text-blue-400">
              {rep.last_login ? new Date(rep.last_login).toLocaleString() : 'Never'}
            </span>
          </div>
        </div>
      </div>

      {/* Assigned Facilities */}
      <div className="bg-navy-700/30 rounded-lg p-6 border border-navy-600/20">
        <h3 className="text-lg font-semibold text-cyan-400 mb-4">Assigned Facilities</h3>
        {rep.facilities && rep.facilities.length > 0 ? (
          <div className="flex flex-wrap gap-2">
            {rep.facilities.map(facility => (
              <span
                key={facility}
                className="px-4 py-2 bg-cyan-500/20 text-cyan-400 border border-cyan-500/30 rounded-full text-sm"
              >
                {facility}
              </span>
            ))}
          </div>
        ) : (
          <p className="text-gray-500">No facilities assigned</p>
        )}
      </div>

      {/* Session Info */}
      <div className="bg-navy-700/30 rounded-lg p-6 border border-navy-600/20">
        <h3 className="text-lg font-semibold text-cyan-400 mb-4">Session Information</h3>
        <div className="grid grid-cols-2 gap-4">
          <div>
            <p className="text-gray-500 text-sm mb-1">Status</p>
            <p className="text-lg font-semibold">
              {rep.dialer_status === 'running' ? (
                <span className="text-green-400">🟢 Active</span>
              ) : rep.dialer_status === 'paused' ? (
                <span className="text-yellow-400">🟡 Paused</span>
              ) : (
                <span className="text-gray-400">⚫ Stopped</span>
              )}
            </p>
          </div>
          <div>
            <p className="text-gray-500 text-sm mb-1">Session Duration</p>
            <p className="text-lg font-semibold text-blue-400">
              {hours > 0 ? `${hours}h ${minutes}m` : `${minutes}m`}
            </p>
          </div>
          <div>
            <p className="text-gray-500 text-sm mb-1">Login Status</p>
            <p className="text-lg font-semibold text-green-400">
              {rep.is_logged_in ? '✓ Logged In' : '✗ Logged Out'}
            </p>
          </div>
          <div>
            <p className="text-gray-500 text-sm mb-1">Availability</p>
            <p className="text-lg font-semibold text-green-400">
              {rep.is_available ? '✓ Available' : '✗ Unavailable'}
            </p>
          </div>
          {rep.started_at && (
            <div className="col-span-2">
              <p className="text-gray-500 text-sm mb-1">Session Started</p>
              <p className="text-blue-400">{new Date(rep.started_at).toLocaleString()}</p>
            </div>
          )}
          {rep.stats_reset_at && (
            <div className="col-span-2">
              <p className="text-gray-500 text-sm mb-1">Stats Reset</p>
              <p className="text-blue-400">{new Date(rep.stats_reset_at).toLocaleString()}</p>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
