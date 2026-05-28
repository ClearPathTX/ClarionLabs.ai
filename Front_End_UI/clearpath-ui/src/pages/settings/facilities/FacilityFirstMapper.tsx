import { useMemo, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { Icon } from '../Icon'
import type { TenantFacility } from '../../../services/saasApi'

/**
 * Generic "pick a facility, then check the sources that belong to it"
 * picker. Used by both the CTM section (tracking sources) and the SF
 * lead-source section, since both share the same flow.
 *
 * Renders:
 *   - Left rail: facility list with per-facility "X mapped" badge
 *   - Right pane (when a facility is selected):
 *       • Auto-suggestions strip (fuzzy-matched sources, pre-checked)
 *       • Available column   — every source NOT on this facility
 *       • Assigned column    — every source currently on this facility
 *       • Bulk Save bar      — applies all checked add/remove ops
 */

export interface MapperSource {
  /** Stable unique key (CTM tracking_source string, SF source_value, etc.) */
  key: string
  /** Display label shown to the operator. */
  label: string
  /** Optional sub-line of context (e.g. phone number, lead count). */
  subline?: string | null
  /** Optional numeric volume used for sorting (call_count, lead_count). */
  volume?: number
  /** Current facility this source is assigned to. null = unmapped. */
  currentFacilityId: string | null
  /**
   * Optional small badges shown next to the label (origin hints, etc.).
   * Each badge is a short string like "opps only" — kept generic so any
   * source type can pass context-specific tags.
   */
  badges?: string[]
}

interface FacilityFirstMapperProps {
  /** All facilities (we filter to active internally). */
  facilities: TenantFacility[]
  /** All sources (we group them by current facility internally). */
  sources: MapperSource[]
  /** Singular noun for the source ("tracking source", "lead source"). */
  sourceNoun: string
  /**
   * Per-source assign callback. `facilityId=null` clears the assignment.
   * Returns a promise that resolves when the mutation is committed; the
   * mapper batches calls with Promise.all and awaits all before refreshing.
   */
  onAssign: (sourceKey: string, facilityId: string | null) => Promise<void>
}

export function FacilityFirstMapper({
  facilities,
  sources,
  sourceNoun,
  onAssign,
}: FacilityFirstMapperProps) {
  const activeFacilities = useMemo(
    () => facilities.filter((f) => f.is_active),
    [facilities],
  )

  const facilityNameById = useMemo(() => {
    const m = new Map<string, string>()
    for (const f of facilities) m.set(f.id, f.name)
    return m
  }, [facilities])

  const sourcesByFacility = useMemo(() => {
    const m = new Map<string | 'unmapped', MapperSource[]>()
    for (const s of sources) {
      const k = s.currentFacilityId ?? 'unmapped'
      const list = m.get(k) ?? []
      list.push(s)
      m.set(k, list)
    }
    return m
  }, [sources])

  const totalUnmapped = sourcesByFacility.get('unmapped')?.length ?? 0

  // Pre-select the facility with the most unmapped-volume waiting for it.
  // Falls back to the first active facility.
  const [selectedFacilityId, setSelectedFacilityId] = useState<string>(
    () => activeFacilities[0]?.id ?? '',
  )
  const selectedFacility = activeFacilities.find((f) => f.id === selectedFacilityId)

  // Filter + selection state for the right pane.
  const [filter, setFilter] = useState('')
  const [pendingAdds, setPendingAdds] = useState<Set<string>>(new Set())
  const [pendingRemoves, setPendingRemoves] = useState<Set<string>>(new Set())
  const [saving, setSaving] = useState(false)

  // Reset pending operations whenever the selected facility changes.
  // (We don't preserve them across facilities — a checked source on
  // Flagler shouldn't carry over to Peak Path.)
  const resetPending = () => {
    setPendingAdds(new Set())
    setPendingRemoves(new Set())
    setFilter('')
  }

  const selectFacility = (id: string) => {
    setSelectedFacilityId(id)
    resetPending()
  }

  // Fuzzy match: does the source label look like it belongs to this facility?
  // Mirrors the substring-containment scoring used by the facility-
  // recommendation service (≥0.85 = strong match) but is conservative
  // here since we're auto-checking the boxes.
  const isLikelyMatch = (sourceLabel: string, facilityName: string): boolean => {
    const norm = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim()
    const sl = norm(sourceLabel)
    const fl = norm(facilityName)
    if (!sl || !fl) return false
    // Source label contains every word of the facility name (allowing extras).
    const facWords = fl.split(/\s+/).filter((w) => w.length > 2)
    if (facWords.length === 0) return false
    return facWords.every((w) => sl.includes(w))
  }

  // Sources broken into "available" (everything not on this facility) +
  // "assigned" (currently on this facility), filtered by the search query.
  const { available, assigned, suggestions } = useMemo(() => {
    const q = filter.trim().toLowerCase()
    const matchFilter = (s: MapperSource) =>
      !q || s.label.toLowerCase().includes(q) || s.key.toLowerCase().includes(q)

    const sorted = [...sources].sort(
      (a, b) => (b.volume ?? 0) - (a.volume ?? 0),
    )

    const assigned: MapperSource[] = []
    const available: MapperSource[] = []
    for (const s of sorted) {
      if (s.currentFacilityId === selectedFacilityId) {
        if (matchFilter(s)) assigned.push(s)
      } else {
        if (matchFilter(s)) available.push(s)
      }
    }

    // Suggestions: sources NOT on this facility but whose label fuzzy-
    // matches the selected facility's name. Includes "currently on
    // another facility" cases (operator may want to re-assign).
    let suggestions: MapperSource[] = []
    if (selectedFacility) {
      suggestions = available.filter((s) =>
        isLikelyMatch(s.label, selectedFacility.name),
      )
    }
    return { available, assigned, suggestions }
  }, [sources, selectedFacilityId, selectedFacility, filter])

  // Auto-check suggestions when a facility is first opened, but only the
  // first time per selection — re-checking on every render would steal
  // the operator's intent.
  const [autoSelectedFor, setAutoSelectedFor] = useState<string | null>(null)
  if (autoSelectedFor !== selectedFacilityId && selectedFacilityId && suggestions.length > 0) {
    setAutoSelectedFor(selectedFacilityId)
    setPendingAdds(new Set(suggestions.map((s) => s.key)))
  } else if (autoSelectedFor !== selectedFacilityId) {
    setAutoSelectedFor(selectedFacilityId)
  }

  const toggleAdd = (key: string) => {
    setPendingAdds((s) => {
      const next = new Set(s)
      next.has(key) ? next.delete(key) : next.add(key)
      return next
    })
  }

  const toggleRemove = (key: string) => {
    setPendingRemoves((s) => {
      const next = new Set(s)
      next.has(key) ? next.delete(key) : next.add(key)
      return next
    })
  }

  const totalPending = pendingAdds.size + pendingRemoves.size

  const handleSave = async () => {
    if (totalPending === 0) return
    setSaving(true)
    try {
      const ops: Promise<void>[] = []
      pendingAdds.forEach((k) => {
        ops.push(onAssign(k, selectedFacilityId))
      })
      pendingRemoves.forEach((k) => {
        ops.push(onAssign(k, null))
      })
      await Promise.all(ops)
      resetPending()
    } finally {
      setSaving(false)
    }
  }

  // --- Render ---

  if (activeFacilities.length === 0) {
    return (
      <div className="card" style={{ padding: 24 }}>
        <div style={{ fontWeight: 600, color: 'var(--ink)', marginBottom: 4 }}>
          No facilities to map to
        </div>
        <p style={{ margin: 0, color: 'var(--ink-soft)', fontSize: 13 }}>
          Create a facility in Section 01 before mapping {sourceNoun}s.
        </p>
      </div>
    )
  }

  return (
    <div
      style={{
        display: 'grid',
        // minmax(0, …) lets grid tracks shrink past their min-content width
        // so the right pane doesn't push the whole grid past its container.
        gridTemplateColumns: 'minmax(220px, 240px) minmax(0, 1fr)',
        gap: 12,
        minWidth: 0,
        width: '100%',
      }}
    >
      {/* ---------- Left rail: facility list ---------- */}
      <div className="card" style={{ padding: 0, overflow: 'hidden', alignSelf: 'start', minWidth: 0 }}>
        <div
          style={{
            padding: '10px 14px',
            borderBottom: '1px solid var(--hairline)',
            background: 'var(--surface-2)',
            fontFamily: 'var(--f-mono)',
            fontSize: 10,
            letterSpacing: '0.14em',
            textTransform: 'uppercase',
            color: 'var(--ink-mute)',
          }}
        >
          Facilities
        </div>
        <div style={{ maxHeight: 600, overflowY: 'auto' }}>
          {/* Unmapped pseudo-row */}
          <FacilityRailRow
            label={`Unmapped (${totalUnmapped})`}
            sublabel={`${sourceNoun}s with no facility`}
            count={totalUnmapped}
            selected={false}
            onClick={() => {}}
            disabled
            isUnmapped
          />
          {activeFacilities.map((f) => {
            const count = sourcesByFacility.get(f.id)?.length ?? 0
            return (
              <FacilityRailRow
                key={f.id}
                label={f.name}
                sublabel={`${count} mapped`}
                count={count}
                selected={f.id === selectedFacilityId}
                onClick={() => selectFacility(f.id)}
              />
            )
          })}
        </div>
      </div>

      {/* ---------- Right pane: source picker for selected facility ---------- */}
      <div style={{ display: 'grid', gap: 12, minWidth: 0 }}>
        {selectedFacility ? (
          <>
            <div style={{ display: 'flex', alignItems: 'baseline', gap: 12, flexWrap: 'wrap' }}>
              <div style={{ fontSize: 18, fontWeight: 700, color: 'var(--ink)' }}>
                {selectedFacility.name}
              </div>
              <div style={{ fontSize: 12, color: 'var(--ink-mute)' }}>
                <strong style={{ color: 'var(--ink)' }}>{assigned.length}</strong> {sourceNoun}
                {assigned.length === 1 ? '' : 's'} assigned
                {suggestions.length > 0 && (
                  <>
                    {' · '}
                    <span style={{ color: 'var(--accent)' }}>
                      <Icon name="sparkle" size={11} /> {suggestions.length} suggested
                    </span>
                  </>
                )}
              </div>
            </div>

            {/* Filter */}
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                background: 'var(--surface-2)',
                border: '1px solid var(--hairline)',
                borderRadius: 'var(--r-md)',
                padding: '6px 10px',
              }}
            >
              <Icon name="search" size={14} />
              <input
                type="text"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
                placeholder={`Filter ${sourceNoun}s by name…`}
                aria-label={`Filter ${sourceNoun}s`}
                style={{
                  flex: 1,
                  border: 'none',
                  background: 'transparent',
                  outline: 'none',
                  fontSize: 13,
                  color: 'var(--ink)',
                }}
              />
            </div>

            {/* Two columns */}
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1fr)',
                gap: 12,
                minWidth: 0,
              }}
            >
              {/* Available */}
              <SourceColumn
                title={`Available ${sourceNoun}s`}
                empty={available.length === 0}
                emptyText={
                  filter
                    ? `No ${sourceNoun}s match "${filter}".`
                    : `Every ${sourceNoun} is already assigned somewhere.`
                }
              >
                {available.map((s) => {
                  const isSuggested = suggestions.some((x) => x.key === s.key)
                  const checked = pendingAdds.has(s.key)
                  const currentOwner =
                    s.currentFacilityId && s.currentFacilityId !== selectedFacilityId
                      ? facilityNameById.get(s.currentFacilityId)
                      : null
                  return (
                    <SourceRow
                      key={s.key}
                      label={s.label}
                      subline={s.subline}
                      volume={s.volume}
                      checked={checked}
                      onToggle={() => toggleAdd(s.key)}
                      isSuggested={isSuggested}
                      currentOwner={currentOwner ?? undefined}
                      dimmed={!!currentOwner && !checked}
                      badges={s.badges}
                    />
                  )
                })}
              </SourceColumn>

              {/* Assigned to this facility */}
              <SourceColumn
                title={`Assigned to ${selectedFacility.name}`}
                empty={assigned.length === 0}
                emptyText={`No ${sourceNoun}s assigned yet. Check sources on the left, then click Save.`}
              >
                {assigned.map((s) => (
                  <SourceRow
                    key={s.key}
                    label={s.label}
                    subline={s.subline}
                    volume={s.volume}
                    checked={!pendingRemoves.has(s.key)}
                    onToggle={() => toggleRemove(s.key)}
                    isAssigned
                    badges={s.badges}
                  />
                ))}
              </SourceColumn>
            </div>

            {/* Save bar */}
            {totalPending > 0 && (
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 12,
                  padding: '10px 14px',
                  background: 'var(--surface-2)',
                  border: '1px solid var(--accent)',
                  borderRadius: 'var(--r-md)',
                }}
              >
                <div style={{ fontSize: 13, color: 'var(--ink)' }}>
                  <strong>{pendingAdds.size}</strong> to add
                  {pendingRemoves.size > 0 && (
                    <>
                      {' · '}
                      <strong>{pendingRemoves.size}</strong> to remove
                    </>
                  )}
                </div>
                <div style={{ flex: 1 }} />
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={resetPending}
                  disabled={saving}
                >
                  Reset
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => void handleSave()}
                  disabled={saving}
                  style={{
                    background: 'var(--accent)',
                    color: 'var(--accent-ink, white)',
                    border: 'none',
                    padding: '6px 14px',
                    borderRadius: 'var(--r-md)',
                    fontSize: 13,
                    fontWeight: 600,
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 6,
                    cursor: saving ? 'not-allowed' : 'pointer',
                    opacity: saving ? 0.6 : 1,
                  }}
                >
                  {saving && <Loader2 size={12} className="animate-spin" />}
                  Save {totalPending} change{totalPending === 1 ? '' : 's'}
                </button>
              </div>
            )}
          </>
        ) : (
          <div className="card" style={{ padding: 24 }}>
            <div style={{ color: 'var(--ink-mute)', fontSize: 13 }}>
              Pick a facility on the left to start mapping {sourceNoun}s.
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Internal bits
// ---------------------------------------------------------------------------

function FacilityRailRow({
  label,
  sublabel,
  count,
  selected,
  onClick,
  disabled,
  isUnmapped,
}: {
  label: string
  sublabel: string
  count: number
  selected: boolean
  onClick: () => void
  disabled?: boolean
  isUnmapped?: boolean
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      style={{
        width: '100%',
        display: 'flex',
        alignItems: 'center',
        gap: 10,
        padding: '10px 14px',
        background: selected ? 'rgba(0,195,180,0.08)' : 'transparent',
        border: 'none',
        borderLeft: `3px solid ${selected ? 'var(--accent)' : 'transparent'}`,
        borderBottom: '1px solid var(--hairline)',
        cursor: disabled ? 'default' : 'pointer',
        textAlign: 'left',
      }}
    >
      <div style={{ flex: 1, minWidth: 0 }}>
        <div
          style={{
            fontWeight: 600,
            color: selected ? 'var(--accent)' : isUnmapped ? 'var(--ink-mute)' : 'var(--ink)',
            fontSize: 13,
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
            fontStyle: isUnmapped ? 'italic' : undefined,
          }}
        >
          {label}
        </div>
        <div style={{ fontSize: 11, color: 'var(--ink-mute)', marginTop: 2 }}>{sublabel}</div>
      </div>
      <span
        style={{
          fontFamily: 'var(--f-mono)',
          fontSize: 11,
          padding: '2px 8px',
          borderRadius: 999,
          background: count > 0 ? 'var(--surface-2)' : 'transparent',
          color: count > 0 ? 'var(--ink)' : 'var(--ink-mute)',
          border: '1px solid var(--hairline)',
        }}
      >
        {count}
      </span>
    </button>
  )
}

function SourceColumn({
  title,
  empty,
  emptyText,
  children,
}: {
  title: string
  empty: boolean
  emptyText: string
  children: React.ReactNode
}) {
  return (
    <div className="card" style={{ padding: 0, display: 'flex', flexDirection: 'column', minWidth: 0 }}>
      <div
        style={{
          padding: '10px 14px',
          borderBottom: '1px solid var(--hairline)',
          background: 'var(--surface-2)',
          fontFamily: 'var(--f-mono)',
          fontSize: 10,
          letterSpacing: '0.14em',
          textTransform: 'uppercase',
          color: 'var(--ink-mute)',
        }}
      >
        {title}
      </div>
      <div style={{ maxHeight: 520, overflowY: 'auto', padding: 4 }}>
        {empty ? (
          <div
            style={{
              padding: 20,
              fontSize: 12,
              color: 'var(--ink-mute)',
              fontStyle: 'italic',
              textAlign: 'center',
            }}
          >
            {emptyText}
          </div>
        ) : (
          children
        )}
      </div>
    </div>
  )
}

function SourceRow({
  label,
  subline,
  volume,
  checked,
  onToggle,
  isSuggested,
  isAssigned,
  currentOwner,
  dimmed,
  badges,
}: {
  label: string
  subline?: string | null
  volume?: number
  checked: boolean
  onToggle: () => void
  isSuggested?: boolean
  isAssigned?: boolean
  currentOwner?: string
  dimmed?: boolean
  badges?: string[]
}) {
  return (
    <label
      style={{
        display: 'flex',
        alignItems: 'flex-start',
        gap: 10,
        padding: '8px 10px',
        cursor: 'pointer',
        borderRadius: 'var(--r-md)',
        opacity: dimmed && !checked ? 0.6 : 1,
        background: checked
          ? isAssigned
            ? 'transparent'
            : 'rgba(0,195,180,0.08)'
          : 'transparent',
      }}
    >
      <input
        type="checkbox"
        checked={checked}
        onChange={onToggle}
        style={{ marginTop: 2, flexShrink: 0 }}
      />
      <div style={{ flex: 1, minWidth: 0 }}>
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 6,
            flexWrap: 'wrap',
          }}
        >
          <span
            style={{
              fontSize: 13,
              fontWeight: 500,
              color: 'var(--ink)',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
            }}
            title={label}
          >
            {label}
          </span>
          {isSuggested && (
            <span
              style={{
                fontSize: 9,
                fontWeight: 700,
                color: 'var(--accent)',
                border: '1px solid var(--accent)',
                padding: '1px 5px',
                borderRadius: 999,
                letterSpacing: '0.05em',
              }}
            >
              MATCH
            </span>
          )}
          {currentOwner && (
            <span
              style={{
                fontSize: 10,
                color: 'var(--ink-mute)',
                background: 'var(--surface-2)',
                border: '1px solid var(--hairline)',
                padding: '1px 6px',
                borderRadius: 999,
              }}
              title={`Currently mapped to ${currentOwner}`}
            >
              on {currentOwner}
            </span>
          )}
          {(badges ?? []).map((b) => (
            <span
              key={b}
              style={{
                fontSize: 9,
                fontWeight: 600,
                color: 'var(--ink-mute)',
                background: 'var(--surface-2)',
                border: '1px solid var(--hairline)',
                padding: '1px 5px',
                borderRadius: 999,
                letterSpacing: '0.05em',
                textTransform: 'uppercase',
              }}
            >
              {b}
            </span>
          ))}
        </div>
        {(subline || volume != null) && (
          <div style={{ fontSize: 11, color: 'var(--ink-mute)', marginTop: 2 }}>
            {volume != null && volume > 0 && (
              <span>{volume.toLocaleString()} {volume === 1 ? 'event' : 'events'}</span>
            )}
            {subline && volume != null && volume > 0 ? ' · ' : ''}
            {subline}
          </div>
        )}
      </div>
    </label>
  )
}
