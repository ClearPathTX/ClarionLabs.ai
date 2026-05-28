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
 * Section 05 — CTM tracking-source mapping.
 *
 * Rows come from `call_level_data.tracking_source` (the labels CTM emits
 * on each call event). The phone number is shown as context but isn't the
 * row's identity — sources are how operators reason about CTM routing
 * ("Google Ads CTC", "Maple Moon Website").
 *
 * Mappings are stored in `ctm_source_facility_mappings` keyed by
 * (organization_id, tracking_source).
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

  const rows = inventory?.ctm_tracking_numbers ?? []
  const mappedCount = rows.filter((r) => r.facility_id != null).length
  const totalCount = rows.length
  const unmappedCount = totalCount - mappedCount

  const [filter, setFilter] = useState('')
  const filtered = useMemo(() => {
    const lower = filter.trim().toLowerCase()
    if (!lower) return rows
    return rows.filter(
      (r) =>
        r.tracking_source.toLowerCase().includes(lower) ||
        (r.sample_phone ?? '').toLowerCase().includes(lower),
    )
  }, [rows, filter])

  const [savingSource, setSavingSource] = useState<string | null>(null)
  const [view, setView] = useState<'by-facility' | 'by-source'>('by-facility')

  const mapperSources: MapperSource[] = useMemo(
    () =>
      rows.map((r) => ({
        key: r.tracking_source,
        label: r.tracking_source,
        subline: r.sample_phone ? `most recent: ${formatPhone(r.sample_phone)}` : null,
        volume: r.call_count,
        currentFacilityId: r.facility_id,
      })),
    [rows],
  )

  const handleAssign = async (trackingSource: string, value: string) => {
    setSavingSource(trackingSource)
    try {
      await data.setCtmSourceFacility(trackingSource, value === '' ? null : value)
      if (value === '') {
        toast.success(`Unmapped "${trackingSource}"`)
      } else {
        toast.success(
          `Linked "${trackingSource}" → ${facilityNameById.get(value) ?? 'facility'}`,
        )
      }
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to map tracking source')
    } finally {
      setSavingSource(null)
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
          No CTM tracking sources yet
        </div>
        <p style={{ margin: 0, color: 'var(--ink-soft)', fontSize: 13 }}>
          Rows here come from the call event stream. Once your CTM account
          receives calls, each distinct tracking-source label will appear
          here and you can map it to a facility.
        </p>
      </div>
    )
  }

  return (
    <div style={{ display: 'grid', gap: 12 }}>
      {/* View toggle + coverage row */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 12,
          flexWrap: 'wrap',
        }}
      >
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
          sourceNoun="tracking source"
          onAssign={(sourceKey, facilityId) =>
            data.setCtmSourceFacility(sourceKey, facilityId)
          }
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
          placeholder="Filter by source or number…"
          aria-label="Filter CTM tracking sources"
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
        <div role="table" aria-label="CTM tracking sources">
          <div role="row" style={ctmRowStyle(true)}>
            <div role="columnheader">Tracking source</div>
            <div role="columnheader">Calls</div>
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
              const isSaving = savingSource === r.tracking_source
              return (
                <div key={r.tracking_source} role="row" style={ctmRowStyle(false)}>
                  <div role="cell" style={{ minWidth: 0 }}>
                    <div
                      style={{
                        fontWeight: 600,
                        color: 'var(--ink)',
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                      }}
                      title={r.tracking_source}
                    >
                      {r.tracking_source}
                    </div>
                    {r.sample_phone && (
                      <div
                        style={{
                          fontFamily: 'var(--f-mono)',
                          fontSize: 11,
                          color: 'var(--ink-mute)',
                          marginTop: 2,
                        }}
                      >
                        most recent: {formatPhone(r.sample_phone)}
                      </div>
                    )}
                  </div>
                  <div role="cell" style={{ fontSize: 12, color: 'var(--ink-mute)' }}>
                    {r.call_count > 0 ? (
                      <>
                        <span style={{ color: 'var(--ink)', fontWeight: 600 }}>
                          {r.call_count.toLocaleString()}
                        </span>{' '}
                        <span style={{ fontSize: 11 }}>
                          {r.call_count === 1 ? 'call' : 'calls'}
                          {r.last_call_at && <> · last {formatDate(r.last_call_at)}</>}
                        </span>
                      </>
                    ) : (
                      <em style={{ color: 'var(--ink-mute)' }}>no calls yet</em>
                    )}
                  </div>
                  <div role="cell" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <div style={{ flex: 1 }}>
                      <FacilitySelect
                        value={r.facility_id ?? ''}
                        disabled={isSaving}
                        onChange={(v) => void handleAssign(r.tracking_source, v)}
                        ariaLabel={`Facility for ${r.tracking_source}`}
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

function formatPhone(raw: string): string {
  // Best-effort pretty format for +1 numbers; pass through otherwise.
  const digits = raw.replace(/\D/g, '')
  if (digits.length === 11 && digits.startsWith('1')) {
    return `(${digits.slice(1, 4)}) ${digits.slice(4, 7)}-${digits.slice(7)}`
  }
  if (digits.length === 10) {
    return `(${digits.slice(0, 3)}) ${digits.slice(3, 6)}-${digits.slice(6)}`
  }
  return raw
}

function formatDate(iso: string): string {
  try {
    const d = new Date(iso)
    return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
  } catch {
    return iso
  }
}

function ctmRowStyle(isHead: boolean): React.CSSProperties {
  return {
    display: 'grid',
    gridTemplateColumns: '2fr 1.1fr 1.3fr',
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
