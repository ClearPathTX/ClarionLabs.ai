import { useMemo, useState } from 'react'
import { Icon } from '../Icon'
import type { UseSalesforceMappingDataResult } from './useSalesforceMappingData'

interface Props {
  data: UseSalesforceMappingDataResult
  kind: 'lead' | 'opp'
}

const KNOWN_COLORS: Record<string, string> = {
  google_ads: '#4285F4',
  meta_ads: '#1877F2',
  other: '#94A3B8',
  direct: '#94A3B8',
  organic: '#34D399',
  referral: '#A78BFA',
}

export function LeadSourceBody({ data, kind }: Props) {
  const [filter, setFilter] = useState('')

  const values = kind === 'lead' ? data.leadSourceValues : data.oppLeadSourceValues
  const mappings = kind === 'lead' ? data.leadSourceMappings : data.oppLeadSourceMappings
  const setMapping = kind === 'lead' ? data.setLeadSourceMapping : data.setOppLeadSourceMapping

  const filtered = useMemo(() => {
    const lower = filter.toLowerCase().trim()
    return values.filter((v) => !lower || v.value.toLowerCase().includes(lower))
  }, [values, filter])

  const unassigned = filtered.filter((v) => !mappings[v.value])
  const byGroup: Record<string, string[]> = {}
  for (const g of data.leadSourceGroups) byGroup[g.group_name] = []
  for (const v of filtered) {
    const g = mappings[v.value]
    if (g && byGroup[g]) byGroup[g].push(v.value)
  }

  return (
    <>
      <div className="src-toolbar">
        <div className="src-search">
          <Icon name="search" size={16} />
          <input
            placeholder="Filter sources…"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            aria-label="Filter sources"
          />
        </div>
      </div>

      {unassigned.length > 0 && (
        <div
          style={{
            marginTop: 14,
            padding: 14,
            background: 'var(--warn-soft)',
            border: '1px dashed var(--warn-line)',
            borderRadius: 'var(--r-lg)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
            <Icon name="alert" size={14} />
            <span
              style={{
                fontFamily: 'var(--f-mono)',
                fontSize: 11,
                fontWeight: 700,
                letterSpacing: '0.18em',
                textTransform: 'uppercase',
                color: 'var(--warn)',
              }}
            >
              Unassigned · {unassigned.length} {unassigned.length === 1 ? 'source' : 'sources'}
            </span>
          </div>
          <div className="ls-chips">
            {unassigned.map((sv) => (
              <select
                key={sv.value}
                className="src-source-chip"
                defaultValue=""
                onChange={(e) => e.target.value && setMapping(sv.value, e.target.value)}
                aria-label={`Assign ${sv.value} to a channel`}
                style={{ background: 'var(--surface)', color: 'var(--warn)', borderColor: 'var(--warn-line)' }}
              >
                <option value="" disabled>{sv.value}</option>
                {data.leadSourceGroups.map((g) => (
                  <option key={g.group_name} value={g.group_name}>→ {g.group_label}</option>
                ))}
              </select>
            ))}
          </div>
        </div>
      )}

      {data.leadSourceGroups.map((g) => (
        <div key={g.group_name} className="src-channel">
          <div className="src-channel-head">
            <div
              className="src-channel-dot"
              style={{ background: KNOWN_COLORS[g.group_name] || 'var(--accent)' }}
            />
            <div className="src-channel-name">{g.group_label}</div>
            <div className="src-channel-count">
              {byGroup[g.group_name]?.length || 0} {(byGroup[g.group_name]?.length || 0) === 1 ? 'source' : 'sources'}
            </div>
          </div>
          <div className="src-channel-body">
            {(byGroup[g.group_name] || []).map((sv) => (
              <span key={sv} className="src-source-chip">
                {sv}
                <button
                  type="button"
                  className="x"
                  aria-label={`Unassign ${sv}`}
                  onClick={() => setMapping(sv, '')}
                >
                  ×
                </button>
              </span>
            ))}
            {(!byGroup[g.group_name] || byGroup[g.group_name].length === 0) && (
              <span style={{ fontSize: 12, color: 'var(--ink-mute)', fontStyle: 'italic' }}>
                No sources mapped to this group yet.
              </span>
            )}
          </div>
        </div>
      ))}
    </>
  )
}
