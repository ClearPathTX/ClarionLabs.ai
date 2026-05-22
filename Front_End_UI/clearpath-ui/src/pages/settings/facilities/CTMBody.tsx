import { useMemo, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { Icon } from '../Icon'
import { useToast } from '../../../components/ui/Toast'
import type { UseFacilitiesMappingDataResult } from './useFacilitiesMappingData'

interface Props {
  data: UseFacilitiesMappingDataResult
}

/**
 * Section 05 — CTM (CallTrackingMetrics) tracking numbers mapping.
 *
 * Many CTM rows arrive with empty `name`. Cascade through
 * name → source_name → formatted_number → phone_number for display.
 */
export function CTMBody({ data }: Props) {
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

  const allRows = inventory?.ctm_tracking_numbers ?? []
  const activeRows = useMemo(() => allRows.filter((r) => r.is_active), [allRows])

  const displayName = (r: (typeof activeRows)[number]) =>
    r.name?.trim() ||
    r.source_name?.trim() ||
    r.formatted_number?.trim() ||
    r.phone_number

  const subLine = (r: (typeof activeRows)[number]) => {
    const phone = r.formatted_number?.trim() || r.phone_number
    const source = r.source_name?.trim()
    return source ? `${phone} · ${source}` : phone
  }

  const mappedCount = activeRows.filter((r) => r.facility_id != null).length
  const totalCount = activeRows.length
  const unmappedCount = totalCount - mappedCount

  const [filter, setFilter] = useState('')
  const filtered = useMemo(() => {
    const lower = filter.trim().toLowerCase()
    if (!lower) return activeRows
    return activeRows.filter(
      (r) =>
        displayName(r).toLowerCase().includes(lower) ||
        r.phone_number.toLowerCase().includes(lower) ||
        (r.source_name ?? '').toLowerCase().includes(lower),
    )
  }, [activeRows, filter])

  const [savingId, setSavingId] = useState<string | null>(null)

  const handleAssign = async (
    ctmNumberId: string,
    label: string,
    value: string,
  ) => {
    setSavingId(ctmNumberId)
    try {
      await data.assignAdAccount('ctm', ctmNumberId, value === '' ? null : value)
      if (value === '') {
        toast.success(`Unmapped ${label}`)
      } else {
        toast.success(`Linked ${label} → ${facilityNameById.get(value) ?? 'facility'}`)
      }
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to reassign tracking number')
    } finally {
      setSavingId(null)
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
          No CTM tracking numbers connected
        </div>
        <p style={{ margin: 0, color: 'var(--ink-soft)', fontSize: 13 }}>
          Connect your CallTrackingMetrics account in Settings → Connections first. Tracking numbers
          appear here after the first sync.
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
          <strong style={{ color: 'var(--ink)' }}>{mappedCount}</strong> / {totalCount} numbers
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
          placeholder="Filter tracking numbers…"
          aria-label="Filter CTM tracking numbers"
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
        <div role="table" aria-label="CTM tracking numbers">
          <div role="row" style={ctmRowStyle(true)}>
            <div role="columnheader">Tracking number</div>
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
              No tracking numbers match "{filter}".
            </div>
          ) : (
            filtered.map((r) => {
              const label = displayName(r)
              const isSaving = savingId === r.ctm_number_id
              return (
                <div key={r.ctm_number_id} role="row" style={ctmRowStyle(false)}>
                  <div role="cell">
                    <div style={{ fontWeight: 600, color: 'var(--ink)' }}>{label}</div>
                    <div
                      style={{
                        fontFamily: 'var(--f-mono)',
                        fontSize: 11,
                        color: 'var(--ink-mute)',
                        marginTop: 2,
                      }}
                    >
                      {subLine(r)}
                    </div>
                  </div>
                  <div role="cell" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <select
                      value={r.facility_id ?? ''}
                      disabled={isSaving}
                      onChange={(e) => void handleAssign(r.ctm_number_id, label, e.target.value)}
                      aria-label={`Facility for ${label}`}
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

function ctmRowStyle(isHead: boolean): React.CSSProperties {
  return {
    display: 'grid',
    gridTemplateColumns: '2fr 1.3fr',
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
