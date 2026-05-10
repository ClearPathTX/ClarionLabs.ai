import { useEffect, useMemo, useState } from 'react'
import { Sparkles } from 'lucide-react'
import {
  metaAdsApi,
  type AgeGenderHeatmap,
} from '../../../../services/metaAdsApi'

interface Props {
  accountId?: string
  days: number
  placement?: string
  device?: string
  refreshNonce?: number
}

export const AgeGenderPyramid = ({
  accountId,
  days,
  placement,
  device,
  refreshNonce,
}: Props) => {
  const [rows, setRows] = useState<AgeGenderHeatmap[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    const opts = {
      account_id: accountId || undefined,
      days,
      ...(placement && placement !== 'all' ? { placement } : {}),
      ...(device && device !== 'all' ? { device } : {}),
    } as Parameters<typeof metaAdsApi.getAgeGenderHeatmap>[0]
    metaAdsApi
      .getAgeGenderHeatmap(opts)
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Age-gender heatmap load failed', err)
        setError('Could not load demographics')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, placement, device, refreshNonce])

  // The heatmap endpoint returns male_cpl + female_cpl per age group. To
  // render a pyramid, we treat the *inverse* of CPL as relative efficiency
  // share — cheaper leads bars wider. It's a reasonable proxy for "which
  // cohort is leaning most into leads" without requiring a separate query.
  const pyramid = useMemo(() => {
    if (rows.length === 0) return { buckets: [] as Array<{ age: string; women: number; men: number }>, max: 0 }
    const withCpl = rows.filter(r => r.male_cpl > 0 || r.female_cpl > 0)
    const buckets = withCpl.map(r => {
      const winv = r.female_cpl > 0 ? 1 / r.female_cpl : 0
      const minv = r.male_cpl > 0 ? 1 / r.male_cpl : 0
      return { age: r.age_group, women: winv, men: minv }
    })
    const totalShare = buckets.reduce((acc, b) => acc + b.women + b.men, 0)
    if (totalShare === 0) return { buckets, max: 0 }
    // Convert to percent of total
    const normalised = buckets.map(b => ({
      age: b.age,
      women: (b.women / totalShare) * 100,
      men: (b.men / totalShare) * 100,
    }))
    const max = Math.max(...normalised.flatMap(b => [b.women, b.men, 0.01]))
    return { buckets: normalised, max }
  }, [rows])

  const insight = useMemo(() => {
    if (pyramid.buckets.length === 0) return null
    // Winning bucket = highest women share
    const topWomen = pyramid.buckets
      .slice()
      .sort((a, b) => b.women - a.women)[0]
    if (!topWomen || topWomen.women < 10) return null
    return `${topWomen.women.toFixed(0)}% of leads skew women in the ${topWomen.age} bucket — a concentrated cohort worth a dedicated campaign.`
  }, [pyramid])

  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div>
          <h3>Age × gender</h3>
          <p>Share of efficient leads · {days}d</p>
        </div>
        <div style={{ display: 'flex', gap: 14, fontSize: 11, color: 'var(--ink-soft)' }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
            <span
              style={{
                width: 10,
                height: 10,
                background: 'var(--accent-2)',
                borderRadius: 2,
              }}
            />
            Women
          </span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
            <span
              style={{
                width: 10,
                height: 10,
                background: 'var(--accent)',
                borderRadius: 2,
              }}
            />
            Men
          </span>
        </div>
      </div>

      {loading && (
        <div style={{ padding: '24px 0', color: 'var(--ink-mute)', fontSize: 13 }}>
          Loading…
        </div>
      )}
      {error && !loading && (
        <div style={{ padding: '24px 0', color: 'var(--crit)', fontSize: 13 }}>
          {error}
        </div>
      )}
      {!loading && !error && pyramid.buckets.length === 0 && (
        <div style={{ padding: '24px 0', color: 'var(--ink-mute)', fontSize: 13 }}>
          No demographic breakdown in this window.
        </div>
      )}

      {!loading && pyramid.buckets.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {pyramid.buckets.map(b => (
            <div
              key={b.age}
              style={{
                display: 'grid',
                gridTemplateColumns: '1fr 54px 1fr',
                alignItems: 'center',
                gap: 8,
                fontSize: 11,
              }}
            >
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'flex-end',
                  alignItems: 'center',
                  gap: 8,
                }}
              >
                <span
                  className="ma-mono"
                  style={{
                    color: 'var(--accent)',
                    minWidth: 38,
                    textAlign: 'right',
                  }}
                >
                  {b.men.toFixed(1)}%
                </span>
                <div
                  style={{
                    height: 18,
                    width: `${(b.men / pyramid.max) * 100}%`,
                    background:
                      'linear-gradient(90deg, var(--accent), var(--mod-meta))',
                    borderRadius: '3px 0 0 3px',
                  }}
                />
              </div>
              <div
                style={{
                  textAlign: 'center',
                  color: 'var(--ink)',
                  fontSize: 12,
                  fontFamily: "'JetBrains Mono', monospace",
                }}
              >
                {b.age}
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <div
                  style={{
                    height: 18,
                    width: `${(b.women / pyramid.max) * 100}%`,
                    background:
                      'linear-gradient(90deg, var(--accent-2-line), var(--accent-2))',
                    borderRadius: '0 3px 3px 0',
                  }}
                />
                <span className="ma-mono" style={{ color: 'var(--accent-2)' }}>
                  {b.women.toFixed(1)}%
                </span>
              </div>
            </div>
          ))}
        </div>
      )}

      {!loading && insight && (
        <div className="ma-ai-note">
          <span style={{ color: 'var(--accent)', display: 'inline-flex' }}>
            <Sparkles size={13} />
          </span>
          <div>{insight}</div>
        </div>
      )}
    </div>
  )
}
