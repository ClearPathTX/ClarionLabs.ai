import { useEffect, useMemo, useState } from 'react'
import {
  ResponsiveContainer,
  LineChart,
  Line,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
} from 'recharts'
import {
  metaAdsApi,
  type MetaAd,
  type VideoRetentionResponse,
} from '../../../../services/metaAdsApi'
import { MASelect } from '../primitives'

interface Props {
  accountId?: string
  days: number
  placement?: string
  device?: string
  refreshNonce?: number
}

/**
 * Video retention curve.
 *
 * Backend: GET /meta/creative/video-retention — returns p25/p50/p75/p100 +
 * thruplay rates for a single ad (or aggregate when ad_id is omitted).
 *
 * Stage labels from the backend: "3-second", "25%", "50%", "75%", "100%",
 * "Thruplay".
 */
export const VideoRetentionCurve = ({
  accountId,
  days,
  placement,
  device,
  refreshNonce,
}: Props) => {
  const [ads, setAds] = useState<MetaAd[]>([])
  const [adsLoading, setAdsLoading] = useState(true)
  const [selectedAd, setSelectedAd] = useState<string>('')
  const [retention, setRetention] = useState<VideoRetentionResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  // Fetch the top ads to populate the picker.
  useEffect(() => {
    let cancelled = false
    if (!accountId) {
      setAds([])
      setAdsLoading(false)
      return
    }
    setAdsLoading(true)
    metaAdsApi
      .getTopAdsByLeads({ account_id: accountId, days, placement, device }, 25)
      .then(data => {
        if (cancelled) return
        const list = Array.isArray(data) ? data : []
        // Prefer video ads if media_type is exposed; otherwise show all.
        const videoFirst = [...list].sort((a, b) => {
          const av = a.media_type === 'video' ? 0 : 1
          const bv = b.media_type === 'video' ? 0 : 1
          return av - bv
        })
        setAds(videoFirst)
        if (videoFirst.length > 0 && !selectedAd) {
          setSelectedAd(videoFirst[0].ad_id)
        }
      })
      .catch(err => {
        if (cancelled) return
        console.error('Top ads load failed (video retention)', err)
        setAds([])
      })
      .finally(() => {
        if (!cancelled) setAdsLoading(false)
      })
    return () => {
      cancelled = true
    }
    // selectedAd intentionally not in deps — we only auto-pick on first load.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [accountId, days, placement, device, refreshNonce])

  // Fetch retention curve for the chosen ad (or aggregate).
  useEffect(() => {
    let cancelled = false
    if (!accountId) {
      setRetention(null)
      setLoading(false)
      return
    }
    setLoading(true)
    setError(null)
    metaAdsApi
      .getVideoRetention({
        account_id: accountId,
        days,
        placement,
        device,
        ad_id: selectedAd || undefined,
      })
      .then(data => {
        if (!cancelled) setRetention(data)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Video retention load failed', err)
        setError('Could not load video retention')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, placement, device, selectedAd, refreshNonce])

  const chartData = useMemo(() => {
    if (!retention?.curve) return []
    // Map stages to sequential positions on x-axis: 3-sec → 25 → 50 → 75 → 100 → Thruplay
    return retention.curve.map(p => ({
      stage: p.stage,
      retention: Number(p.retention_pct?.toFixed(2)) || 0,
      count: Math.round(p.count || 0),
    }))
  }, [retention])

  const adOptions = useMemo(
    () => [
      { value: '', label: 'All video ads (aggregate)' },
      ...ads.map(a => ({
        value: a.ad_id,
        label: `${a.ad_name?.slice(0, 56) ?? a.ad_id}${a.media_type === 'video' ? ' · video' : ''}`,
      })),
    ],
    [ads],
  )

  const totalImpressions = retention?.impressions ?? 0
  const noVideoData =
    !loading && !error && (!retention || retention.impressions === 0 || chartData.length === 0)

  return (
    <div className="meta-slab ma-panel" style={{ marginTop: 28 }}>
      <div className="meta-slab-head ma-panel-head">
        <div>
          <div className="meta-eyebrow ma-eyebrow">VIDEO RETENTION</div>
          <h3>Viewer drop-off curve</h3>
          <p>
            % of impressions retained at each milestone · last {days} days
            {totalImpressions > 0 && (
              <> · {totalImpressions.toLocaleString()} impressions</>
            )}
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <MASelect
            value={selectedAd}
            onChange={setSelectedAd}
            options={adOptions}
            ariaLabel="Choose ad for retention curve"
          />
        </div>
      </div>

      {!accountId && (
        <div style={{ height: 220, display: 'grid', placeItems: 'center', color: 'var(--ink-mute, #8b95a5)', fontSize: 13 }}>
          Select an account to view video retention
        </div>
      )}

      {accountId && (loading || adsLoading) && (
        <div style={{ height: 220, display: 'grid', placeItems: 'center', color: 'var(--ink-mute, #8b95a5)', fontSize: 13 }}>
          Loading retention curve…
        </div>
      )}

      {accountId && !loading && error && (
        <div style={{ height: 220, display: 'grid', placeItems: 'center', color: 'var(--crit, #ff8a8a)', fontSize: 13 }}>
          {error}
        </div>
      )}

      {accountId && !loading && !error && noVideoData && (
        <div style={{ height: 220, display: 'grid', placeItems: 'center', color: 'var(--ink-mute, #8b95a5)', fontSize: 13, textAlign: 'center', padding: '0 24px' }}>
          No video impressions in this window. The selected ad may be image/carousel only,
          or the date range has no video plays.
        </div>
      )}

      {accountId && !loading && !error && chartData.length > 0 && retention && retention.impressions > 0 && (
        <>
          <div style={{ width: '100%', height: 240 }}>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={chartData} margin={{ top: 12, right: 16, bottom: 8, left: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                <XAxis
                  dataKey="stage"
                  stroke="var(--ink-mute, #8b95a5)"
                  fontSize={11}
                  tickLine={false}
                  axisLine={{ stroke: 'var(--hairline, rgba(30,58,95,0.4))' }}
                />
                <YAxis
                  stroke="var(--ink-mute, #8b95a5)"
                  fontSize={11}
                  tickLine={false}
                  axisLine={{ stroke: 'var(--hairline, rgba(30,58,95,0.4))' }}
                  tickFormatter={(v: number) => `${v}%`}
                  domain={[0, 'auto']}
                />
                <Tooltip
                  contentStyle={{
                    background: 'rgba(10,14,20,0.95)',
                    border: '1px solid var(--hairline-2, rgba(0,230,230,0.4))',
                    borderRadius: 8,
                    color: 'var(--ink, #e6edf3)',
                    fontSize: 12,
                  }}
                  formatter={(value: number, _name: string, item) => {
                    const count = (item?.payload as { count?: number })?.count
                    return [
                      `${value.toFixed(1)}% (${count?.toLocaleString() ?? '—'})`,
                      'Retained',
                    ]
                  }}
                />
                <Line
                  type="monotone"
                  dataKey="retention"
                  stroke="var(--accent, #0080ff)"
                  strokeWidth={2.5}
                  dot={{ r: 4, fill: 'var(--accent, #0080ff)', stroke: 'var(--canvas, #0a0e14)', strokeWidth: 2 }}
                  activeDot={{ r: 6 }}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>

          <div
            style={{
              marginTop: 16,
              display: 'grid',
              gridTemplateColumns: 'repeat(3, 1fr)',
              gap: 12,
            }}
          >
            <RetentionStat label="Hook rate" value={retention.hook_rate} hint="3-sec / impressions" />
            <RetentionStat label="Hold rate" value={retention.hold_rate} hint="thruplay / 3-sec" />
            <RetentionStat label="Thruplay rate" value={retention.thruplay_rate} hint="thruplay / impressions" />
          </div>
        </>
      )}
    </div>
  )
}

const RetentionStat = ({
  label,
  value,
  hint,
}: {
  label: string
  value: number
  hint: string
}) => (
  <div
    style={{
      padding: '12px 14px',
      borderRadius: 12,
      border: '1px solid var(--hairline, rgba(30,58,95,0.35))',
      background: 'var(--surface, rgba(21,27,35,0.5))',
    }}
  >
    <div
      style={{
        fontSize: 10.5,
        color: 'var(--ink-mute, #8b95a5)',
        letterSpacing: '0.12em',
        textTransform: 'uppercase',
      }}
    >
      {label}
    </div>
    <div
      style={{
        marginTop: 4,
        fontSize: 22,
        fontFamily: "'JetBrains Mono', monospace",
        color: 'var(--ink, #fff)',
        fontWeight: 600,
      }}
    >
      {(value || 0).toFixed(1)}%
    </div>
    <div
      style={{
        marginTop: 2,
        fontSize: 10.5,
        color: 'var(--ink-mute, #8b95a5)',
      }}
    >
      {hint}
    </div>
  </div>
)
