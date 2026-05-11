import { Fragment } from 'react'
import { Icon } from '../Icon'
import type { UseSalesforceMappingDataResult } from './useSalesforceMappingData'

interface Props {
  data: UseSalesforceMappingDataResult
}

export function OppStageBody({ data }: Props) {
  if (!data.hasOppObject) {
    return (
      <div style={{ padding: 40, textAlign: 'center', color: 'var(--ink-soft)' }}>
        Connect a Salesforce org with the Opportunity object exposed.
      </div>
    )
  }
  if (!data.oppPicklistData) {
    return (
      <div style={{ padding: 40, textAlign: 'center', color: 'var(--ink-soft)' }}>
        Map the Opportunity Stage field in Section 01 first to see picklist values here.
      </div>
    )
  }

  const allValues = data.oppPicklistData.values.map((v) => v.value)
  const mappings = data.oppStageMappings
  const standardStages = data.oppPicklistData.standard_stages
  const stageKeys = Object.entries(standardStages)
    .sort((a, b) => a[1].order - b[1].order)
    .map(([key, info]) => ({ id: key, ...info }))

  const unassigned = allValues.filter((v) => !mappings[v])
  const bucketValues: Record<string, string[]> = {}
  for (const s of stageKeys) bucketValues[s.id] = []
  for (const v of allValues) {
    const target = mappings[v]
    if (target && bucketValues[target]) bucketValues[target].push(v)
  }

  return (
    <>
      <div className="ls-funnel">
        {stageKeys.map((b, i) => {
          const count = bucketValues[b.id].length
          const pct = allValues.length > 0 ? (count / allValues.length) * 100 : 0
          return (
            <Fragment key={b.id}>
              <div className="ls-funnel-stage">
                <div className="ls-funnel-cap">
                  <span className="ls-funnel-name">
                    <span className="ls-funnel-dot" style={{ background: b.color }} />
                    {b.label}
                  </span>
                  <span className="ls-funnel-num">{count}</span>
                </div>
                <div className="ls-funnel-bar" style={{ background: `color-mix(in srgb, ${b.color} 18%, transparent)` }}>
                  <div style={{ width: pct + '%', height: '100%', background: b.color, borderRadius: 999 }} />
                </div>
                <div className="ls-funnel-meta">
                  {count} {count === 1 ? 'value' : 'values'} · {Math.round(pct)}%
                </div>
              </div>
              {i < stageKeys.length - 1 && (
                <div className="ls-funnel-arrow">
                  <Icon name="arrow_right" size={14} />
                </div>
              )}
            </Fragment>
          )
        })}
      </div>

      {unassigned.length > 0 && (
        <div className="ls-unassigned">
          <div className="ls-unassigned-head">
            <div className="ls-unassigned-title">
              <Icon name="alert" size={14} />
              Unassigned · {unassigned.length} values
            </div>
            <div className="ls-unassigned-hint">Pick a stage from each chip's dropdown.</div>
          </div>
          <div className="ls-chips">
            {unassigned.map((u) => (
              <select
                key={u}
                className="ls-chip"
                defaultValue=""
                onChange={(e) => e.target.value && data.setOppStageMapping(u, e.target.value)}
                aria-label={`Assign ${u}`}
              >
                <option value="" disabled>{u}</option>
                {stageKeys.map((b) => (
                  <option key={b.id} value={b.id}>→ {b.label}</option>
                ))}
              </select>
            ))}
          </div>
        </div>
      )}

      <div className="ls-buckets">
        {stageKeys.map((b) => (
          <div key={b.id} className="ls-bucket">
            <div className="ls-bucket-head">
              <div className="ls-bucket-dot" style={{ background: b.color }} />
              <div className="ls-bucket-name">{b.label}</div>
              <div className="ls-bucket-count">
                {bucketValues[b.id].length} {bucketValues[b.id].length === 1 ? 'value' : 'values'}
              </div>
            </div>
            <div className="ls-bucket-chips">
              {bucketValues[b.id].map((v) => (
                <span key={v} className="ls-bucket-chip">
                  {v}
                  <button
                    type="button"
                    className="x"
                    aria-label={`Remove ${v}`}
                    onClick={() => data.setOppStageMapping(v, '')}
                  >
                    ×
                  </button>
                </span>
              ))}
            </div>
          </div>
        ))}
      </div>
    </>
  )
}
