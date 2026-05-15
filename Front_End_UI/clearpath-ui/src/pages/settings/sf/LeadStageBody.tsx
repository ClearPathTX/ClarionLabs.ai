import { Fragment, useState } from 'react'
import { Icon } from '../Icon'
import { Tooltip } from './Tooltip'
import type { UseSalesforceMappingDataResult } from './useSalesforceMappingData'

// Standard Clarion lead pipeline buckets
const STAGE_BUCKETS = [
  { id: 'new',         color: '#6FA8DC', name: 'New',         auto: true },
  { id: 'pending_vob', color: '#F4B942', name: 'Pending VOB' },
  { id: 'viable_vob',  color: '#22B8CF', name: 'Viable VOB' },
  { id: 'pitched',     color: '#A78BFA', name: 'Pitched' },
  { id: 'admitted',    color: '#34D399', name: 'Admitted' },
]

interface Props {
  data: UseSalesforceMappingDataResult
  kind: 'lead'
}

export function LeadStageBody({ data }: Props) {
  const [selected, setSelected] = useState<Set<string>>(new Set())

  if (!data.picklistData) {
    return (
      <div style={{ padding: 40, textAlign: 'center', color: 'var(--ink-soft)' }}>
        Map the Lead Status field in Section 01 first to see picklist values here.
      </div>
    )
  }

  const allValues = data.picklistData.values.map((v) => v.value)
  const mappings = data.stageMappings
  const unassigned = allValues.filter((v) => !mappings[v])

  const bucketValues: Record<string, string[]> = {}
  for (const b of STAGE_BUCKETS) bucketValues[b.id] = []
  for (const v of allValues) {
    const target = mappings[v]
    if (target && bucketValues[target]) bucketValues[target].push(v)
  }

  const toggleSelect = (value: string) => {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(value)) next.delete(value)
      else next.add(value)
      return next
    })
  }

  const assignSelectedTo = (stageId: string) => {
    if (selected.size === 0) return
    for (const v of selected) data.setStageMapping(v, stageId)
    setSelected(new Set())
  }

  const clearSelection = () => setSelected(new Set())

  return (
    <>
      {/* Funnel viz */}
      <div className="ls-funnel">
        {STAGE_BUCKETS.map((b, i) => {
          const count = bucketValues[b.id].length
          const pct = allValues.length > 0 ? (count / allValues.length) * 100 : 0
          return (
            <Fragment key={b.id}>
              <div className="ls-funnel-stage">
                <div className="ls-funnel-cap">
                  <span className="ls-funnel-name">
                    <span className="ls-funnel-dot" style={{ background: b.color }} />
                    {b.name}
                  </span>
                  <span className="ls-funnel-num">{count}</span>
                </div>
                <div className="ls-funnel-bar" style={{ background: `color-mix(in srgb, ${b.color} 18%, transparent)` }}>
                  <div style={{ width: pct + '%', height: '100%', background: b.color, borderRadius: 999 }} />
                </div>
                <div className="ls-funnel-meta">
                  {b.auto ? 'auto' : `${count} ${count === 1 ? 'value' : 'values'}`} · {Math.round(pct)}%
                </div>
              </div>
              {i < STAGE_BUCKETS.length - 1 && (
                <div className="ls-funnel-arrow">
                  <Icon name="arrow_right" size={14} />
                </div>
              )}
            </Fragment>
          )
        })}
      </div>

      {/* Unassigned pool — multi-select chips */}
      {unassigned.length > 0 && (
        <div className="ls-unassigned">
          <div className="ls-unassigned-head">
            <div className="ls-unassigned-title">
              <Icon name="alert" size={14} />
              Unassigned · {unassigned.length} values
              <Tooltip
                content="These Salesforce status values aren't mapped to a Clarion bucket yet. They'll be excluded from funnel + conversion reporting until you assign them."
                side="bottom"
                align="start"
              >
                <span style={{ marginLeft: 4, cursor: 'help', color: 'var(--ink-mute)', display: 'inline-flex' }}>
                  <Icon name="info" size={11} />
                </span>
              </Tooltip>
            </div>
            <div className="ls-unassigned-hint">
              Click chips to select multiple, then pick a bucket below to bulk-assign.
            </div>
          </div>
          <div className="ls-chips">
            {unassigned.map((u) => {
              const on = selected.has(u)
              return (
                <button
                  key={u}
                  type="button"
                  className={`ls-chip-select${on ? ' on' : ''}`}
                  onClick={() => toggleSelect(u)}
                  aria-pressed={on}
                >
                  {on && <Icon name="check" size={11} />}
                  {u}
                </button>
              )
            })}
          </div>
        </div>
      )}

      {/* Bulk-assign action bar — appears when 1+ selected */}
      {selected.size > 0 && (
        <div className="ls-bulk-bar">
          <div className="ls-bulk-meta">
            <Icon name="bolt" size={13} />
            <b>{selected.size}</b> selected · assign to →
          </div>
          <div className="ls-bulk-targets">
            {STAGE_BUCKETS.filter((b) => !b.auto).map((b) => (
              <button
                key={b.id}
                type="button"
                className="ls-bulk-target"
                onClick={() => assignSelectedTo(b.id)}
                style={{
                  borderColor: `color-mix(in srgb, ${b.color} 40%, var(--hairline))`,
                  background: `color-mix(in srgb, ${b.color} 8%, var(--surface))`,
                }}
              >
                <span className="ls-funnel-dot" style={{ background: b.color }} />
                {b.name}
              </button>
            ))}
          </div>
          <button type="button" className="ls-bulk-clear" onClick={clearSelection}>
            Clear
          </button>
        </div>
      )}

      {/* Buckets */}
      <div className="ls-buckets">
        {STAGE_BUCKETS.map((b) => (
          <div key={b.id} className="ls-bucket">
            <div className="ls-bucket-head">
              <div className="ls-bucket-dot" style={{ background: b.color }} />
              <div className="ls-bucket-name">{b.name}</div>
              <div className="ls-bucket-count">
                {b.auto ? '— auto —' : `${bucketValues[b.id].length} ${bucketValues[b.id].length === 1 ? 'value' : 'values'}`}
              </div>
            </div>
            <div className="ls-bucket-chips">
              {b.auto && bucketValues[b.id].length === 0 && (
                <span className="ls-bucket-chip auto">
                  <Icon name="bolt" size={10} /> All leads = New
                </span>
              )}
              {bucketValues[b.id].map((v) => (
                <span key={v} className="ls-bucket-chip">
                  {v}
                  <button
                    type="button"
                    className="x"
                    aria-label={`Remove ${v} from ${b.name}`}
                    onClick={() => data.setStageMapping(v, '')}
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
