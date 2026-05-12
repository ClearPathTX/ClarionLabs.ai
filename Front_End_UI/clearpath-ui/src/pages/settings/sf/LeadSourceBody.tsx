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
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [showCreate, setShowCreate] = useState(false)
  const [newGroupLabel, setNewGroupLabel] = useState('')
  const [creating, setCreating] = useState(false)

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

  const toggleSelect = (value: string) => {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(value)) next.delete(value)
      else next.add(value)
      return next
    })
  }

  const assignSelectedTo = (groupName: string) => {
    if (selected.size === 0) return
    for (const v of selected) setMapping(v, groupName)
    setSelected(new Set())
  }

  const clearSelection = () => setSelected(new Set())

  const handleCreateGroup = async () => {
    const label = newGroupLabel.trim()
    if (!label) return
    setCreating(true)
    try {
      await data.createGroup(label)
      setNewGroupLabel('')
      setShowCreate(false)
    } finally {
      setCreating(false)
    }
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
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          onClick={() => setShowCreate((s) => !s)}
        >
          <Icon name="plus" size={13} />
          New channel group
        </button>
      </div>

      {showCreate && (
        <div
          style={{
            marginTop: 12,
            padding: 12,
            display: 'flex',
            alignItems: 'center',
            gap: 10,
            background: 'var(--surface-2)',
            border: '1px solid var(--hairline)',
            borderRadius: 'var(--r-md)',
          }}
        >
          <input
            placeholder="Group label (e.g. TikTok Ads)"
            value={newGroupLabel}
            onChange={(e) => setNewGroupLabel(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleCreateGroup()}
            style={{ flex: 1 }}
            aria-label="New group label"
            autoFocus
          />
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={handleCreateGroup}
            disabled={creating || !newGroupLabel.trim()}
          >
            {creating ? 'Creating…' : 'Create'}
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => { setShowCreate(false); setNewGroupLabel('') }}
          >
            Cancel
          </button>
        </div>
      )}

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
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 6 }}>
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
          <div style={{ fontSize: 12, color: 'var(--ink-mute)', marginBottom: 10 }}>
            Click chips to select multiple, then pick a channel below to bulk-assign.
          </div>
          <div className="ls-chips">
            {unassigned.map((sv) => {
              const on = selected.has(sv.value)
              return (
                <button
                  key={sv.value}
                  type="button"
                  className={`ls-chip-select${on ? ' on' : ''}`}
                  onClick={() => toggleSelect(sv.value)}
                  aria-pressed={on}
                >
                  {on && <Icon name="check" size={11} />}
                  {sv.value}
                </button>
              )
            })}
          </div>
        </div>
      )}

      {selected.size > 0 && (
        <div className="ls-bulk-bar">
          <div className="ls-bulk-meta">
            <Icon name="bolt" size={13} />
            <b>{selected.size}</b> selected · assign to →
          </div>
          <div className="ls-bulk-targets">
            {data.leadSourceGroups.map((g) => {
              const color = KNOWN_COLORS[g.group_name] || 'var(--accent)'
              return (
                <button
                  key={g.group_name}
                  type="button"
                  className="ls-bulk-target"
                  onClick={() => assignSelectedTo(g.group_name)}
                  style={{
                    borderColor: `color-mix(in srgb, ${color} 40%, var(--hairline))`,
                    background: `color-mix(in srgb, ${color} 8%, var(--surface))`,
                  }}
                >
                  <span className="ls-funnel-dot" style={{ background: color }} />
                  {g.group_label}
                </button>
              )
            })}
          </div>
          <button type="button" className="ls-bulk-clear" onClick={clearSelection}>
            Clear
          </button>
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
