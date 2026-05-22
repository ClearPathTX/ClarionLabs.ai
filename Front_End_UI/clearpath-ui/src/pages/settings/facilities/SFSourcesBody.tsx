import { useMemo, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { Icon } from '../Icon'
import { useToast } from '../../../components/ui/Toast'
import type { UseFacilitiesMappingDataResult } from './useFacilitiesMappingData'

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
    return [...rows].sort((a, b) => b.lead_count - a.lead_count)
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
      {/* Coverage row */}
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
                    <select
                      value={r.facility_id ?? ''}
                      disabled={isSaving}
                      onChange={(e) => void handleChange(r, e.target.value)}
                      aria-label={`Facility for ${r.source_value}`}
                      style={{
                        flex: 1,
                        background: 'var(--surface-2)',
                        border: '1px solid var(--hairline)',
                        borderRadius: 'var(--r-md)',
                        color: 'var(--ink)',
                        fontSize: 13,
                        padding: '6px 8px',
                        outline: 'none',
                      }}
                    >
                      <option value="">Unmapped</option>
                      {activeFacilities.map((f) => (
                        <option key={f.id} value={f.id}>
                          {f.name}
                        </option>
                      ))}
                    </select>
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
