import { useMemo, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { Icon } from '../Icon'
import { useToast } from '../../../components/ui/Toast'
import type { UseFacilitiesMappingDataResult } from './useFacilitiesMappingData'

interface Props {
  data: UseFacilitiesMappingDataResult
}

/**
 * Section 04 — GA4 properties mapping.
 *
 * Simpler than the ad-platform sections: no campaign overrides, one row
 * per property with a facility dropdown. The backend recommendation
 * engine only covers Google/Meta today, so no chips here — keep the
 * column reserved for future expansion (graceful pass-through).
 */
export function GA4Body({ data }: Props) {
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

  const allRows = inventory?.ga4_properties ?? []
  const activeRows = useMemo(() => allRows.filter((p) => p.is_active), [allRows])

  const mappedCount = activeRows.filter((r) => r.facility_id != null).length
  const totalCount = activeRows.length
  const unmappedCount = totalCount - mappedCount

  const [filter, setFilter] = useState('')
  const filtered = useMemo(() => {
    const lower = filter.trim().toLowerCase()
    if (!lower) return activeRows
    return activeRows.filter(
      (r) =>
        (r.property_name ?? '').toLowerCase().includes(lower) ||
        r.property_id.toLowerCase().includes(lower),
    )
  }, [activeRows, filter])

  const [savingId, setSavingId] = useState<string | null>(null)

  const handleAssign = async (
    propertyId: string,
    propertyName: string | null,
    value: string,
  ) => {
    setSavingId(propertyId)
    try {
      await data.assignAdAccount('ga4', propertyId, value === '' ? null : value)
      if (value === '') {
        toast.success(`Unmapped ${propertyName ?? propertyId}`)
      } else {
        toast.success(
          `Linked ${propertyName ?? propertyId} → ${facilityNameById.get(value) ?? 'facility'}`,
        )
      }
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to reassign property')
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
          No GA4 properties connected
        </div>
        <p style={{ margin: 0, color: 'var(--ink-soft)', fontSize: 13 }}>
          Connect your Google Analytics 4 properties in Settings → Connections first. They'll appear
          here once they finish syncing.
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
          <strong style={{ color: 'var(--ink)' }}>{mappedCount}</strong> / {totalCount} properties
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
          placeholder="Filter GA4 properties…"
          aria-label="Filter GA4 properties"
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
        <div role="table" aria-label="GA4 properties">
          <div role="row" style={ga4RowStyle(true)}>
            <div role="columnheader">Property</div>
            <div role="columnheader">Facility</div>
            <div role="columnheader">Recommendation</div>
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
              No properties match "{filter}".
            </div>
          ) : (
            filtered.map((p) => {
              const isSaving = savingId === p.property_id
              return (
                <div key={p.property_id} role="row" style={ga4RowStyle(false)}>
                  <div role="cell">
                    <div style={{ fontWeight: 600, color: 'var(--ink)' }}>
                      {p.property_name ?? <em style={{ color: 'var(--ink-mute)' }}>Unnamed</em>}
                    </div>
                    <div
                      style={{
                        fontFamily: 'var(--f-mono)',
                        fontSize: 11,
                        color: 'var(--ink-mute)',
                        marginTop: 2,
                      }}
                    >
                      {p.property_id}
                    </div>
                  </div>
                  <div role="cell">
                    <select
                      value={p.facility_id ?? ''}
                      disabled={isSaving}
                      onChange={(e) =>
                        void handleAssign(p.property_id, p.property_name, e.target.value)
                      }
                      aria-label={`Facility for ${p.property_name ?? p.property_id}`}
                      style={{
                        width: '100%',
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
                  </div>
                  <div role="cell">
                    {isSaving ? (
                      <Loader2 size={13} className="animate-spin" style={{ color: 'var(--accent)' }} />
                    ) : (
                      <span style={{ color: 'var(--ink-mute)', fontSize: 12 }}>—</span>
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

function ga4RowStyle(isHead: boolean): React.CSSProperties {
  return {
    display: 'grid',
    gridTemplateColumns: '2fr 1.3fr 1.4fr',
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
