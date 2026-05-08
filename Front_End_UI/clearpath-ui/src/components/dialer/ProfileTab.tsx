import type { RepSessionStatus } from '../../services/dialerAdminApi'

interface ProfileTabProps {
  rep: RepSessionStatus
}

const StatusPill = ({ status }: { status: string | undefined }) => {
  if (status === 'running') return <span className="dialer-pill dialer-pill-ok">Active</span>
  if (status === 'paused')  return <span className="dialer-pill dialer-pill-warn">Paused</span>
  return <span className="dialer-pill dialer-pill-mute">Stopped</span>
}

export const ProfileTab = ({ rep }: ProfileTabProps) => {
  const sessionDuration = rep.started_at
    ? Math.floor((new Date().getTime() - new Date(rep.started_at).getTime()) / 60000)
    : 0
  const hours = Math.floor(sessionDuration / 60)
  const minutes = sessionDuration % 60

  return (
    <>
      <section className="dialer-panel">
        <div className="dialer-panel-head">
          <div className="dialer-panel-title">Contact Information</div>
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <Row label="Email" value={rep.email || 'Not available'} mono />
          <Row label="Transfer Phone" value={rep.transfer_phone || 'Not set'} mono />
          <Row
            label="Last Login"
            value={rep.last_login ? new Date(rep.last_login).toLocaleString() : 'Never'}
          />
        </div>
      </section>

      <section className="dialer-panel">
        <div className="dialer-panel-head">
          <div className="dialer-panel-title">Assigned Facilities</div>
        </div>
        {rep.facilities && rep.facilities.length > 0 ? (
          <div className="dialer-chip-row">
            {rep.facilities.map((facility) => (
              <span key={facility} className="dialer-chip active" style={{ cursor: 'default' }}>
                {facility}
              </span>
            ))}
          </div>
        ) : (
          <p style={{ color: 'var(--ink-mute)', margin: 0 }}>No facilities assigned</p>
        )}
      </section>

      <section className="dialer-panel">
        <div className="dialer-panel-head">
          <div className="dialer-panel-title">Session Information</div>
        </div>
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(2, 1fr)',
            gap: 12,
          }}
        >
          <MetaCell label="Status">
            <StatusPill status={rep.dialer_status} />
          </MetaCell>
          <MetaCell label="Session Duration">
            <span className="dialer-num" style={{ fontSize: 16, color: 'var(--ink)' }}>
              {hours > 0 ? `${hours}h ${minutes}m` : `${minutes}m`}
            </span>
          </MetaCell>
          <MetaCell label="Login Status">
            <span className={rep.is_logged_in ? 'dialer-pill dialer-pill-ok' : 'dialer-pill dialer-pill-mute'}>
              {rep.is_logged_in ? 'Logged In' : 'Logged Out'}
            </span>
          </MetaCell>
          <MetaCell label="Availability">
            <span className={rep.is_available ? 'dialer-pill dialer-pill-ok' : 'dialer-pill dialer-pill-crit'}>
              {rep.is_available ? 'Available' : 'Unavailable'}
            </span>
          </MetaCell>
          {rep.started_at && (
            <MetaCell label="Session Started" full>
              <span style={{ color: 'var(--ink)' }}>{new Date(rep.started_at).toLocaleString()}</span>
            </MetaCell>
          )}
          {rep.stats_reset_at && (
            <MetaCell label="Stats Reset" full>
              <span style={{ color: 'var(--ink)' }}>{new Date(rep.stats_reset_at).toLocaleString()}</span>
            </MetaCell>
          )}
        </div>
      </section>
    </>
  )
}

const Row = ({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) => (
  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
    <span style={{ color: 'var(--ink-mute)', fontSize: 13 }}>{label}:</span>
    <span
      style={{
        color: 'var(--ink)',
        fontSize: 13,
        fontFamily: mono ? 'var(--f-mono)' : 'var(--f-body)',
        fontVariantNumeric: 'tabular-nums',
      }}
    >
      {value}
    </span>
  </div>
)

const MetaCell = ({
  label,
  children,
  full = false,
}: {
  label: string
  children: React.ReactNode
  full?: boolean
}) => (
  <div
    style={{
      display: 'flex',
      flexDirection: 'column',
      gap: 6,
      gridColumn: full ? '1 / -1' : undefined,
    }}
  >
    <span className="dialer-field-label">{label}</span>
    {children}
  </div>
)
