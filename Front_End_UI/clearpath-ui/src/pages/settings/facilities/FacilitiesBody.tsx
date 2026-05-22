import { useMemo, useState, type FormEvent } from 'react'
import { Loader2 } from 'lucide-react'
import { Icon } from '../Icon'
import { useToast } from '../../../components/ui/Toast'
import type { TenantFacility } from '../../../services/saasApi'
import type { UseFacilitiesMappingDataResult } from './useFacilitiesMappingData'

interface Props {
  data: UseFacilitiesMappingDataResult
}

/**
 * Section 01 — Facilities roster + recommendations.
 *
 * Owns:
 *   - Create / rename / set-default / archive
 *   - Inline create form
 *   - "Suggested facilities from your ad accounts" block fed by
 *     `data.recommendations`
 *
 * The drag-drop assignment surface from the old FacilitiesPage is intentionally
 * gone — Section 02+ owns per-platform mapping.
 */
export function FacilitiesBody({ data }: Props) {
  const toast = useToast()
  const { facilities, inventory, recommendations } = data

  // Build per-facility inventory counts from the inventory snapshot.
  const invCountsByFacility = useMemo(() => {
    const map = new Map<string, { google: number; meta: number; ga4: number; ctm: number; sf: number }>()
    if (!inventory) return map
    const bump = (fid: string | null, key: 'google' | 'meta' | 'ga4' | 'ctm' | 'sf') => {
      if (!fid) return
      const slot = map.get(fid) ?? { google: 0, meta: 0, ga4: 0, ctm: 0, sf: 0 }
      slot[key] += 1
      map.set(fid, slot)
    }
    inventory.google_accounts.forEach((a) => bump(a.facility_id, 'google'))
    inventory.meta_accounts.forEach((a) => bump(a.facility_id, 'meta'))
    inventory.ga4_properties.forEach((a) => bump(a.facility_id, 'ga4'))
    inventory.ctm_tracking_numbers.forEach((a) => bump(a.facility_id, 'ctm'))
    inventory.salesforce_lead_sources.forEach((a) => bump(a.facility_id, 'sf'))
    return map
  }, [inventory])

  // --- Create form state
  const [newName, setNewName] = useState('')
  const [newSlug, setNewSlug] = useState('')
  const [creating, setCreating] = useState(false)

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault()
    if (!newName.trim()) return
    setCreating(true)
    try {
      await data.createFacility({ name: newName.trim(), slug: newSlug.trim() || undefined })
      toast.success(`Created facility "${newName.trim()}"`)
      setNewName('')
      setNewSlug('')
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to create facility')
    } finally {
      setCreating(false)
    }
  }

  const handleRename = async (fac: TenantFacility) => {
    const next = window.prompt(`Rename "${fac.name}" to:`, fac.name)
    if (next === null || next.trim() === '' || next.trim() === fac.name) return
    try {
      await data.updateFacility(fac.id, { name: next.trim() })
      toast.success(`Renamed to "${next.trim()}"`)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to rename facility')
    }
  }

  const handlePromoteDefault = async (fac: TenantFacility) => {
    if (fac.is_default) return
    try {
      await data.updateFacility(fac.id, { is_default: true })
      toast.success(`"${fac.name}" is now the default`)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to set default')
    }
  }

  const handleArchive = async (fac: TenantFacility) => {
    if (fac.is_default) {
      toast.error('Cannot archive the default facility — promote another first.')
      return
    }
    if (!window.confirm(`Archive "${fac.name}"? This hides it from lists but keeps history.`)) {
      return
    }
    try {
      await data.archiveFacility(fac.id)
      toast.success(`Archived "${fac.name}"`)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to archive')
    }
  }

  // --- Recommendation handlers

  const handleCreateFromProposal = async (proposedName: string) => {
    try {
      await data.createFacility({ name: proposedName })
      toast.success(`Created "${proposedName}"`)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to create facility')
    }
  }

  const handleApplyExisting = async (
    platform: 'google' | 'meta',
    accountId: string,
    facilityId: string,
    facilityName: string,
    accountName: string,
  ) => {
    try {
      await data.assignAdAccount(platform, accountId, facilityId)
      toast.success(`Linked ${accountName} → ${facilityName}`)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to apply recommendation')
    }
  }

  const proposals = recommendations?.new_facility_proposals ?? []
  const matches = recommendations?.existing_matches ?? []
  const hasRecs = proposals.length > 0 || matches.length > 0

  return (
    <div style={{ display: 'grid', gap: 16 }}>
      {/* ---------------------------------------------------------------
       * Roster table
       * --------------------------------------------------------------- */}
      <div className="card" style={{ padding: 0 }}>
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '12px 16px',
            borderBottom: '1px solid var(--hairline)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span
              style={{
                fontFamily: 'var(--f-mono)',
                fontSize: 11,
                letterSpacing: '0.14em',
                textTransform: 'uppercase',
                color: 'var(--ink-mute)',
              }}
            >
              Roster
            </span>
            <span className="badge badge-mute">{facilities.length} total</span>
          </div>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={() => {
              const el = document.getElementById('facility-create-input') as HTMLInputElement | null
              el?.focus()
            }}
          >
            <Icon name="plus" size={13} /> New facility
          </button>
        </div>

        {facilities.length === 0 ? (
          <div
            style={{
              padding: 32,
              textAlign: 'center',
              color: 'var(--ink-mute)',
              fontStyle: 'italic',
              fontSize: 13,
            }}
          >
            No facilities yet — create one below.
          </div>
        ) : (
          <div role="table" aria-label="Facilities">
            <div role="row" style={facilityRowStyle(true)}>
              <div role="columnheader">Name</div>
              <div role="columnheader">Slug</div>
              <div role="columnheader">Inventory</div>
              <div role="columnheader" style={{ textAlign: 'right' }}>
                Users
              </div>
              <div role="columnheader" style={{ textAlign: 'right' }}>
                Actions
              </div>
            </div>
            {facilities.map((fac) => {
              const inv = invCountsByFacility.get(fac.id) ?? { google: 0, meta: 0, ga4: 0, ctm: 0, sf: 0 }
              return (
                <div key={fac.id} role="row" style={facilityRowStyle(false)}>
                  <div role="cell">
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                      <span style={{ fontWeight: 600, color: 'var(--ink)' }}>{fac.name}</span>
                      {fac.is_default && (
                        <span className="badge badge-ok">
                          <span className="dot" />
                          Default
                        </span>
                      )}
                      {!fac.is_active && (
                        <span className="badge badge-mute" style={{ opacity: 0.7 }}>
                          Archived
                        </span>
                      )}
                    </div>
                  </div>
                  <div
                    role="cell"
                    style={{ fontFamily: 'var(--f-mono)', fontSize: 12, color: 'var(--ink-mute)' }}
                  >
                    {fac.slug}
                  </div>
                  <div role="cell">
                    <InventoryChips inv={inv} />
                  </div>
                  <div
                    role="cell"
                    style={{
                      textAlign: 'right',
                      fontVariantNumeric: 'tabular-nums',
                      color: 'var(--ink-soft)',
                    }}
                  >
                    {fac.user_count}
                  </div>
                  <div role="cell" style={{ display: 'flex', gap: 6, justifyContent: 'flex-end' }}>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      onClick={() => void handleRename(fac)}
                    >
                      Rename
                    </button>
                    {!fac.is_default && fac.is_active && (
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        onClick={() => void handlePromoteDefault(fac)}
                      >
                        Set default
                      </button>
                    )}
                    {!fac.is_default && (
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        style={{ color: 'var(--danger, #c44)' }}
                        onClick={() => void handleArchive(fac)}
                        disabled={!fac.is_active}
                      >
                        Archive
                      </button>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        )}

        {/* Inline create form */}
        <form
          onSubmit={handleCreate}
          style={{
            display: 'flex',
            gap: 8,
            padding: 12,
            borderTop: '1px solid var(--hairline)',
            background: 'var(--surface-2)',
            flexWrap: 'wrap',
          }}
        >
          <input
            id="facility-create-input"
            className="input"
            type="text"
            placeholder="Facility name"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            maxLength={255}
            disabled={creating}
            required
            style={{ flex: 1, minWidth: 200 }}
          />
          <input
            className="input"
            type="text"
            placeholder="slug (optional)"
            value={newSlug}
            onChange={(e) => setNewSlug(e.target.value)}
            maxLength={255}
            disabled={creating}
            style={{ flex: 1, minWidth: 160, fontFamily: 'var(--f-mono)' }}
          />
          <button
            type="submit"
            className="btn btn-primary btn-sm"
            disabled={creating || !newName.trim()}
          >
            {creating ? (
              <>
                <Loader2 size={13} className="animate-spin" /> Creating…
              </>
            ) : (
              <>
                <Icon name="plus" size={13} /> Add
              </>
            )}
          </button>
        </form>
      </div>

      {/* ---------------------------------------------------------------
       * Recommendations
       * --------------------------------------------------------------- */}
      {hasRecs && (
        <div className="card" style={{ padding: 0 }}>
          <div style={{ padding: '12px 16px', borderBottom: '1px solid var(--hairline)' }}>
            <div
              style={{
                fontFamily: 'var(--f-mono)',
                fontSize: 11,
                letterSpacing: '0.14em',
                textTransform: 'uppercase',
                color: 'var(--ink-mute)',
              }}
            >
              Suggestions
            </div>
            <div style={{ fontWeight: 600, color: 'var(--ink)', marginTop: 2 }}>
              Suggested facilities from your ad accounts
            </div>
            <p
              style={{
                margin: '4px 0 0',
                fontSize: 12,
                color: 'var(--ink-soft)',
              }}
            >
              Based on naming patterns across your connected Google &amp; Meta accounts.
            </p>
          </div>

          {proposals.length > 0 && (
            <div style={{ padding: '8px 0' }}>
              {proposals.map((p, idx) => (
                <div
                  key={`prop-${idx}-${p.proposed_name}`}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    padding: '10px 16px',
                    gap: 12,
                  }}
                >
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontWeight: 600, color: 'var(--ink)' }}>
                      Create <span style={{ fontFamily: 'var(--f-mono)' }}>"{p.proposed_name}"</span>
                    </div>
                    <div
                      style={{
                        fontSize: 12,
                        color: 'var(--ink-mute)',
                        marginTop: 2,
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                      }}
                    >
                      {p.evidence.length} account
                      {p.evidence.length === 1 ? '' : 's'}:{' '}
                      {p.evidence
                        .slice(0, 3)
                        .map((ev) => `${ev.platform}/${ev.account_name}`)
                        .join(' · ')}
                      {p.evidence.length > 3 ? ' …' : ''}
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => void handleCreateFromProposal(p.proposed_name)}
                  >
                    <Icon name="plus" size={12} /> Create
                  </button>
                </div>
              ))}
            </div>
          )}

          {matches.length > 0 && (
            <div
              style={{
                padding: '8px 0',
                borderTop: proposals.length > 0 ? '1px solid var(--hairline)' : undefined,
              }}
            >
              {matches.map((m, idx) => (
                <div
                  key={`match-${idx}-${m.account_id}`}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    padding: '10px 16px',
                    gap: 12,
                  }}
                >
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontWeight: 600, color: 'var(--ink)' }}>
                      <span style={{ fontFamily: 'var(--f-mono)' }}>{m.account_name}</span> looks like{' '}
                      <span style={{ fontFamily: 'var(--f-mono)' }}>{m.facility_name}</span>
                    </div>
                    <div style={{ fontSize: 12, color: 'var(--ink-mute)', marginTop: 2 }}>
                      {m.platform} · score {Math.round(m.score * 100)}%
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() =>
                      void handleApplyExisting(
                        m.platform,
                        m.account_id,
                        m.facility_id,
                        m.facility_name,
                        m.account_name,
                      )
                    }
                  >
                    <Icon name="check" size={12} /> Apply
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Small bits
// ---------------------------------------------------------------------------

function InventoryChips({
  inv,
}: {
  inv: { google: number; meta: number; ga4: number; ctm: number; sf: number }
}) {
  const chips: Array<{ label: string; count: number }> = [
    { label: 'Google', count: inv.google },
    { label: 'Meta', count: inv.meta },
    { label: 'GA4', count: inv.ga4 },
    { label: 'CTM', count: inv.ctm },
    { label: 'SF', count: inv.sf },
  ].filter((c) => c.count > 0)

  if (chips.length === 0) {
    return (
      <span style={{ fontSize: 12, color: 'var(--ink-mute)', fontStyle: 'italic' }}>
        nothing mapped
      </span>
    )
  }

  return (
    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
      {chips.map((c) => (
        <span
          key={c.label}
          style={{
            fontFamily: 'var(--f-mono)',
            fontSize: 11,
            color: 'var(--ink-soft)',
            background: 'var(--surface-2)',
            border: '1px solid var(--hairline)',
            borderRadius: 'var(--r-sm)',
            padding: '2px 6px',
          }}
        >
          {c.count} {c.label}
        </span>
      ))}
    </div>
  )
}

function facilityRowStyle(isHead: boolean): React.CSSProperties {
  return {
    display: 'grid',
    gridTemplateColumns: '1.3fr 0.9fr 1.4fr 0.5fr 1.1fr',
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
