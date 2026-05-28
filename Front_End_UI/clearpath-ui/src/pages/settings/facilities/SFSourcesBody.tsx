import { useMemo, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { Icon } from '../Icon'
import { useToast } from '../../../components/ui/Toast'
import type { UseFacilitiesMappingDataResult } from './useFacilitiesMappingData'
import { FacilitySelect } from './FacilitySelect'
import { FacilityFirstMapper, type MapperSource } from './FacilityFirstMapper'

interface Props {
  data: UseFacilitiesMappingDataResult
}

/**
 * Section 06 — Salesforce lead-source mapping.
 *
 * SF lead sources are aggregated from `salesforce_leads` (no per-row
 * is_active). Each row's facility dropdown maps to one of:
 *
 *   - createLeadSourceOverride  when override_id was null and a facility is picked
 *   - updateLeadSourceOverride  when override_id exists and a different facility is picked
 *   - deleteLeadSourceOverride  when override_id exists and the user picks "Unmapped"
 *
 * Sorted by lead_count DESC so the high-volume sources surface first.
 */
export function SFSourcesBody({ data }: Props) {
  const toast = useToast()
  const { facilities, inventory } = data

  const activeFacilities = useMemo(
    () => facilities.filter((f) => f.is_active),
    [facilities],
  )

  const facilityNameById = useMemo(() => {
    const m = new Map<string, string>()
    for (const f of facilities) m.set(f.id, f.name)
    return m
  }, [facilities])

  const sortedRows = useMemo(() => {
    const rows = inventory?.salesforce_lead_sources ?? []
    // Sort by combined volume (leads + opportunities) — both contribute
    // attribution weight.
    return [...rows].sort(
      (a, b) =>
        (b.lead_count + b.opportunity_count) -
        (a.lead_count + a.opportunity_count),
    )
  }, [inventory])

  const mappedCount = sortedRows.filter((r) => r.override_id != null).length
  const totalCount = sortedRows.length
  const unmappedCount = totalCount - mappedCount

  const [filter, setFilter] = useState('')
  const filtered = useMemo(() => {
    const lower = filter.trim().toLowerCase()
    if (!lower) return sortedRows
    return sortedRows.filter((r) => r.source_value.toLowerCase().includes(lower))
  }, [sortedRows, filter])

  const [savingValue, setSavingValue] = useState<string | null>(null)
  const [view, setView] = useState<'by-facility' | 'by-source'>('by-facility')

  const mapperSources: MapperSource[] = useMemo(
    () =>
      sortedRows.map((r) => {
        const total = r.lead_count + r.opportunity_count
        const sublineParts: string[] = []
        if (r.lead_count > 0) sublineParts.push(`${r.lead_count.toLocaleString()} lead${r.lead_count === 1 ? '' : 's'}`)
        if (r.opportunity_count > 0) sublineParts.push(`${r.opportunity_count.toLocaleString()} opp${r.opportunity_count === 1 ? '' : 's'}`)
        const badges: string[] = []
        // Tag rows that only appear in opportunities (Purchased List,
        // Partner, Webinar in the internal org's data) so the operator
        // knows the row's data origin at a glance.
        if (r.in_opportunities && !r.in_leads) badges.push('opps only')
        return {
          key: r.source_value,
          label: r.source_value,
          subline: sublineParts.join(' · ') || null,
          volume: total,
          currentFacilityId: r.facility_id,
          badges,
        }
      }),
    [sortedRows],
  )

  // Unified assign-by-key helper for the FacilityFirstMapper. Maps to the
  // existing create/update/delete trio based on current state.
  const assignSfSource = async (sourceValue: string, facilityId: string | null) => {
    const row = sortedRows.find((r) => r.source_value === sourceValue)
    if (!row) return
    if (!row.override_id && facilityId == null) return
    if (!row.override_id && facilityId) {
      await data.createLeadSourceOverride({
        facility_id: facilityId,
        source_value: sourceValue,
      })
      return
    }
    if (row.override_id && facilityId == null) {
      await data.deleteLeadSourceOverride(row.override_id)
      return
    }
    if (row.override_id && facilityId && facilityId !== row.facility_id) {
      await data.updateLeadSourceOverride(row.override_id, { facility_id: facilityId })
    }
  }

  const handleChange = async (
    row: (typeof sortedRows)[number],
    newFacilityId: string,
  ) => {
    setSavingValue(row.source_value)
    try {
      if (!row.override_id && newFacilityId === '') {
        // No-op: was unmapped, still unmapped.
        return
      }
      if (!row.override_id && newFacilityId !== '') {
        // Create new override.
        await data.createLeadSourceOverride({
          facility_id: newFacilityId,
          source_value: row.source_value,
        })
        toast.success(
          `Linked "${row.source_value}" → ${facilityNameById.get(newFacilityId) ?? 'facility'}`,
        )
        return
      }
      if (row.override_id && newFacilityId === '') {
        // Delete the override.
        await data.deleteLeadSourceOverride(row.override_id)
        toast.success(`Unmapped "${row.source_value}"`)
        return
      }
      if (row.override_id && newFacilityId !== '' && newFacilityId !== row.facility_id) {
        // Switch facility.
        await data.updateLeadSourceOverride(row.override_id, { facility_id: newFacilityId })
        toast.success(
          `Updated "${row.source_value}" → ${facilityNameById.get(newFacilityId) ?? 'facility'}`,
        )
        return
      }
      // Same value picked — no-op.
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to update lead source mapping')
    } finally {
      setSavingValue(null)
    }
  }

  if (!inventory) {
    return (
      <div className="card" style={{ padding: 16 }}>
        <span style={{ color: 'var(--ink-mute)' }}>Loading inventory…</span>
      </div>
    )
  }

  if (totalCount === 0) {
    return (
      <div className="card" style={{ padding: 24 }}>
        <div style={{ fontWeight: 600, color: 'var(--ink)', marginBottom: 4 }}>
          No Salesforce lead sources yet
        </div>
        <p style={{ margin: 0, color: 'var(--ink-soft)', fontSize: 13 }}>
          Once Salesforce leads sync, distinct <code>lead_source</code> values will appear here for
          facility mapping. Verify the connection in Settings → Connections.
        </p>
      </div>
    )
  }

  return (
    <div style={{ display: 'grid', gap: 12 }}>
      {/* View toggle + coverage */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <ViewToggle view={view} onChange={setView} />
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 10,
          fontSize: 12,
          color: 'var(--ink-mute)',
        }}
      >
        <span
          style={{
            fontFamily: 'var(--f-mono)',
            fontSize: 11,
            letterSpacing: '0.14em',
            textTransform: 'uppercase',
          }}
        >
          Coverage
        </span>
        <span style={{ color: 'var(--ink-soft)' }}>
          <strong style={{ color: 'var(--ink)' }}>{mappedCount}</strong> / {totalCount} sources
          mapped
        </span>
        {unmappedCount > 0 && (
          <span style={{ color: 'var(--warn, var(--ink-soft))' }}>
            · <strong>{unmappedCount}</strong> unmapped
          </span>
        )}
        </div>
      </div>

      {view === 'by-facility' ? (
        <FacilityFirstMapper
          facilities={facilities}
          sources={mapperSources}
          sourceNoun="lead source"
          onAssign={assignSfSource}
        />
      ) : (
        <>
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
          placeholder="Filter lead sources…"
          aria-label="Filter SF lead sources"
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

      {/* Table */}
      <div className="card" style={{ padding: 0 }}>
        <div role="table" aria-label="Salesforce lead sources">
          <div role="row" style={sfRowStyle(true)}>
            <div role="columnheader">Lead source</div>
            <div role="columnheader" style={{ textAlign: 'right' }}>
              Leads
            </div>
            <div role="columnheader">Facility</div>
          </div>
          {filtered.length === 0 ? (
            <div
              style={{
                padding: 24,
                textAlign: 'center',
                color: 'var(--ink-mute)',
                fontStyle: 'italic',
                fontSize: 13,
              }}
            >
              No sources match "{filter}".
            </div>
          ) : (
            filtered.map((r) => {
              const isSaving = savingValue === r.source_value
              return (
                <div key={r.source_value} role="row" style={sfRowStyle(false)}>
                  <div role="cell">
                    <div
                      style={{
                        fontFamily: 'var(--f-mono)',
                        fontSize: 13,
                        color: 'var(--ink)',
                        fontWeight: 600,
                      }}
                    >
                      {r.source_value || <em style={{ color: 'var(--ink-mute)' }}>(empty)</em>}
                    </div>
                  </div>
                  <div
                    role="cell"
                    style={{
                      textAlign: 'right',
                      fontVariantNumeric: 'tabular-nums',
                      color: 'var(--ink-mute)',
                      fontSize: 12,
                    }}
                  >
                    {r.lead_count.toLocaleString()} leads
                  </div>
                  <div role="cell" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <div style={{ flex: 1 }}>
                      <FacilitySelect
                        value={r.facility_id ?? ''}
                        disabled={isSaving}
                        onChange={(v) => void handleChange(r, v)}
                        ariaLabel={`Facility for ${r.source_value}`}
                        options={activeFacilities.map((f) => ({ value: f.id, label: f.name }))}
                        size="sm"
                      />
                    </div>
                    {isSaving && (
                      <Loader2 size={13} className="animate-spin" style={{ color: 'var(--accent)' }} />
                    )}
                  </div>
                </div>
              )
            })
          )}
        </div>
      </div>
        </>
      )}
    </div>
  )
}

function ViewToggle({
  view,
  onChange,
}: {
  view: 'by-facility' | 'by-source'
  onChange: (v: 'by-facility' | 'by-source') => void
}) {
  return (
    <div
      style={{
        display: 'inline-flex',
        background: 'var(--surface-2)',
        border: '1px solid var(--hairline)',
        borderRadius: 'var(--r-md)',
        padding: 2,
      }}
    >
      {(['by-facility', 'by-source'] as const).map((v) => (
        <button
          key={v}
          type="button"
          onClick={() => onChange(v)}
          style={{
            padding: '4px 10px',
            fontSize: 12,
            fontWeight: 600,
            background: view === v ? 'var(--surface-1, white)' : 'transparent',
            color: view === v ? 'var(--ink)' : 'var(--ink-mute)',
            border: 'none',
            borderRadius: 'var(--r-sm, 4px)',
            cursor: 'pointer',
          }}
        >
          {v === 'by-facility' ? 'By facility' : 'By source'}
        </button>
      ))}
    </div>
  )
}

function sfRowStyle(isHead: boolean): React.CSSProperties {
  return {
    display: 'grid',
    gridTemplateColumns: '1.8fr 0.8fr 1.3fr',
    gap: 12,
    padding: '10px 16px',
    borderBottom: '1px solid var(--hairline)',
    alignItems: 'center',
    fontSize: isHead ? 11 : 13,
    color: isHead ? 'var(--ink-mute)' : 'var(--ink)',
    textTransform: isHead ? 'uppercase' : undefined,
    fontWeight: isHead ? 600 : undefined,
    letterSpacing: isHead ? '0.04em' : undefined,
    fontFamily: isHead ? 'var(--f-mono)' : undefined,
  }
}
