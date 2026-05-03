import { useEffect, useState } from 'react'
import {
  metaAdsApi,
  type DeviceBreakdownResponse,
} from '../../../../services/metaAdsApi'
import { formatCurrency, formatNumber } from '../../../../lib/utils'
import { MADonut } from '../primitives'

interface Props {
  accountId?: string
  days: number
  placement?: string
  device?: string
  refreshNonce?: number
}

/**
 * Device + OS performance breakdown.
 *
 * Backend: GET /meta/demographics/device — currently NOT implemented. The
 * `MetaAdsInsightsDemographics.impression_device` and `device_platform`
 * columns exist but no aggregation route surfaces them yet. This panel
 * renders an empty-state until the route lands.
 *
 * TODO(backend): add /meta/demographics/device that aggregates by
 * impression_device (mobile/desktop/tablet) and device_platform (iOS/Android/etc).
 * Then drop the stub branch in `metaAdsApi.getDeviceBreakdown`.
 */
export const DeviceOSBreakdownPanel = ({
  accountId,
  days,
  placement,
  device,
  refreshNonce,
}: Props) => {
  const [data, setData] = useState<DeviceBreakdownResponse>({ devices: [], os_rows: [] })
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    if (!accountId) {
      setData({ devices: [], os_rows: [] })
      setLoading(false)
      return
    }
    setLoading(true)
    setError(null)
    metaAdsApi
      .getDeviceBreakdown({
        account_id: accountId,
        days,
        placement,
        device,
      })
      .then(res => {
        if (!cancelled) {
          setData(res ?? { devices: [], os_rows: [] })
        }
      })
      .catch(err => {
        if (cancelled) return
        console.error('Device breakdown load failed', err)
        setError('Could not load device performance')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, placement, device, refreshNonce])

  const totalLeads = data.devices.reduce((acc, d) => acc + (d.leads || 0), 0)
  const top = data.devices[0]

  const renderEmpty = (msg: string) => (
    <div
      style={{
        padding: '24px 0',
        color: 'var(--ink-mute, #8b95a5)',
        fontSize: 13,
        textAlign: 'center',
      }}
    >
      {msg}
    </div>
  )

  return (
    <div className="meta-slab ma-panel" style={{ marginTop: 28 }}>
      <div className="meta-slab-head ma-panel-head">
        <div>
          <div className="meta-eyebrow ma-eyebrow">DEVICE &amp; OS</div>
          <h3>Performance by device</h3>
          <p>Mobile vs desktop · iOS vs Android · last {days} days</p>
        </div>
      </div>

      {!accountId && renderEmpty('Select an account to view device breakdown')}
      {accountId && loading && renderEmpty('Loading device performance…')}
      {accountId && !loading && error && (
        <div style={{ padding: '24px 0', color: 'var(--crit, #ff8a8a)', fontSize: 13 }}>
          {error}
        </div>
      )}
      {accountId &&
        !loading &&
        !error &&
        data.devices.length === 0 &&
        data.os_rows.length === 0 &&
        renderEmpty(
          'Device breakdown not yet available — backend endpoint pending. (TODO: /meta/demographics/device)',
        )}

      {accountId && !loading && !error && (data.devices.length > 0 || data.os_rows.length > 0) && (
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1.4fr', gap: 24 }}>
          {/* Donut + device list */}
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 16 }}>
            <MADonut
              value={top?.percentage ?? 0}
              max={100}
              size={104}
              label={`${(top?.percentage ?? 0).toFixed(0)}%`}
              sub={top?.device ?? 'DEVICE'}
            />
            <div style={{ width: '100%', display: 'flex', flexDirection: 'column', gap: 8 }}>
              {data.devices.map(d => (
                <div
                  key={d.device}
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    fontSize: 12,
                    color: 'var(--ink-soft, #b8c1cc)',
                    paddingBottom: 6,
                    borderBottom: '1px solid var(--hairline, rgba(30,58,95,0.25))',
                  }}
                >
                  <span style={{ textTransform: 'capitalize' }}>{d.device}</span>
                  <span style={{ fontFamily: "'JetBrains Mono', monospace" }}>
                    {formatNumber(d.leads)} leads ·{' '}
                    {totalLeads
                      ? `${((d.leads / totalLeads) * 100).toFixed(0)}%`
                      : '—'}
                  </span>
                </div>
              ))}
            </div>
          </div>

          {/* OS table */}
          <div>
            <table className="meta-table ma-table" style={{ width: '100%' }}>
              <thead>
                <tr>
                  <th>OS</th>
                  <th className="r">Spend</th>
                  <th className="r">Leads</th>
                  <th className="r">CPL</th>
                  <th className="r">CTR</th>
                </tr>
              </thead>
              <tbody>
                {data.os_rows.map(os => (
                  <tr key={os.os}>
                    <td>{os.os}</td>
                    <td className="r" style={{ fontFamily: "'JetBrains Mono', monospace" }}>
                      {formatCurrency(os.spend)}
                    </td>
                    <td className="r" style={{ fontFamily: "'JetBrains Mono', monospace" }}>
                      {formatNumber(os.leads)}
                    </td>
                    <td className="r" style={{ fontFamily: "'JetBrains Mono', monospace" }}>
                      {formatCurrency(os.cpl)}
                    </td>
                    <td className="r" style={{ fontFamily: "'JetBrains Mono', monospace" }}>
                      {(os.ctr * 100).toFixed(2)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}
