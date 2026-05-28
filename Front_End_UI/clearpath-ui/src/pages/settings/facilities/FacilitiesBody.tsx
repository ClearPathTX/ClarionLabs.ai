import { useMemo, useState, type FormEvent } from 'react'
import { Loader2 } from 'lucide-react'
import { Icon } from '../Icon'
import { useToast } from '../../../components/ui/Toast'
import type { TenantFacility } from '../../../services/saasApi'
import type { UseFacilitiesMappingDataResult } from './useFacilitiesMappingData'
import { FacilitySelect } from './FacilitySelect'

interface Props {
  data: UseFacilitiesMappingDataResult
}

/**
 * Section 01 — Facilities roster + recommendations.
 *
 * Owns:
 *   - Create / rename / set-default / archive
 *   - Inline create form
 *   - "Suggested facilities from your connected sources" block fed by
 *     `data.recommendations` (clusters Facebook pages + Google Ads accounts)
 *
 * The drag-drop assignment surface from the old FacilitiesPage is intentionally
 * gone — Section 02+ owns per-platform mapping.
 */
export function FacilitiesBody({ data }: Props) {
  const toast = useToast()
  const { facilities, inventory, recommendations } = data

  // Build per-facility inventory counts from the inventory snapshot.
  //
  // Ad-account-with-splits attribution rule:
  //   - split_status='none':    count toward account.facility_id only
  //   - split_status='partial': count toward account.facility_id (covers
  //                             the inheriting campaigns) AND every
  //                             derived_facility_id (covers the overridden
  //                             campaigns). An account with both halves
  //                             active shows on multiple facilities here.
  //   - split_status='full':    count toward derived_facility_ids only;
  //                             nothing inherits the account-level default,
  //                             so showing that facility as having the
  //                             account is misleading (the gap you saw).
  const invCountsByFacility = useMemo(() => {
    const map = new Map<string, { google: number; meta: number; ga4: number; ctm: number; sf: number }>()
    if (!inventory) return map
    const bump = (fid: string | null | undefined, key: 'google' | 'meta' | 'ga4' | 'ctm' | 'sf') => {
      if (!fid) return
      const slot = map.get(fid) ?? { google: 0, meta: 0, ga4: 0, ctm: 0, sf: 0 }
      slot[key] += 1
      map.set(fid, slot)
    }

    inventory.google_accounts.forEach((a) => {
      if (a.split_status === 'full') {
        a.derived_facility_ids.forEach((fid) => bump(fid, 'google'))
      } else if (a.split_status === 'partial') {
        bump(a.facility_id, 'google')
        a.derived_facility_ids.forEach((fid) => bump(fid, 'google'))
      } else {
        bump(a.facility_id, 'google')
      }
    })
    inventory.meta_accounts.forEach((a) => {
      if (a.split_status === 'full') {
        a.derived_facility_ids.forEach((fid) => bump(fid, 'meta'))
      } else if (a.split_status === 'partial') {
        bump(a.facility_id, 'meta')
        a.derived_facility_ids.forEach((fid) => bump(fid, 'meta'))
      } else {
        bump(a.facility_id, 'meta')
      }
    })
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

  // Archive flow uses a custom modal so the operator can choose what
  // happens to dependent ad-accounts / overrides on the archived facility.
  const [archiveTarget, setArchiveTarget] = useState<TenantFacility | null>(null)

  const handleArchiveRequest = (fac: TenantFacility) => {
    setArchiveTarget(fac)
  }

  const handleArchiveConfirm = async (
    fac: TenantFacility,
    reassignTo: string | undefined,
  ) => {
    try {
      const result = await data.archiveFacility(fac.id, { reassignTo })
      const moved = Object.entries(result.moved_counts ?? {})
        .filter(([, n]) => (n as number) > 0)
        .reduce((sum, [, n]) => sum + (n as number), 0)
      if (moved > 0) {
        toast.success(`Archived "${fac.name}" — moved ${moved} record${moved === 1 ? '' : 's'}`)
      } else {
        toast.success(`Archived "${fac.name}"`)
      }
      setArchiveTarget(null)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to archive')
    }
  }

  // --- Recommendation handlers

  const handleCreateFromProposal = async (proposedName: string) => {
    // Find the proposal in the current recommendations so we can pass its
    // evidence to the accept endpoint. Without evidence the endpoint just
    // creates an empty facility — which is what was happening before and
    // left accounts stranded on the default facility.
    const proposal = (recommendations?.new_facility_proposals ?? []).find(
      (p) => p.proposed_name === proposedName,
    )
    try {
      if (proposal && proposal.evidence.length > 0) {
        const result = await data.acceptFacilityProposal({
          proposed_name: proposedName,
          evidence: proposal.evidence.map((e) => ({
            platform: e.platform,
            account_id: e.account_id,
          })),
        })
        const assigned = result.assigned.length
        toast.success(
          assigned > 0
            ? `Created "${proposedName}" and linked ${assigned} account${assigned === 1 ? '' : 's'}`
            : `Created "${proposedName}"`,
        )
      } else {
        // Proposal has no evidence rows (rare — would happen if all evidence
        // had been individually dismissed). Fall back to a plain create.
        await data.createFacility({ name: proposedName })
        toast.success(`Created "${proposedName}"`)
      }
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to create facility')
    }
  }

  const handleApplyExisting = async (
    platform: 'google' | 'meta' | 'meta_page',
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
                    {fac.is_active && (
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        style={{ color: 'var(--danger, #c44)' }}
                        onClick={() => handleArchiveRequest(fac)}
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
              Suggested facilities from your connected sources
            </div>
            <p
              style={{
                margin: '4px 0 0',
                fontSize: 12,
                color: 'var(--ink-soft)',
              }}
            >
              Based on naming patterns across your Facebook pages and Google Ads accounts.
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
                      {p.evidence.length} source{p.evidence.length === 1 ? '' : 's'}:{' '}
                      {p.evidence
                        .slice(0, 3)
                        .map((ev) => `${platformLabel(ev.platform)}/${ev.account_name}`)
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
                      {platformLabel(m.platform)} · score {Math.round(m.score * 100)}%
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

      {archiveTarget && (
        <ArchiveFacilityModal
          facility={archiveTarget}
          facilities={facilities}
          inventoryCounts={invCountsByFacility.get(archiveTarget.id)}
          onCancel={() => setArchiveTarget(null)}
          onConfirm={(reassignTo) => void handleArchiveConfirm(archiveTarget, reassignTo)}
        />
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

function platformLabel(platform: string): string {
  switch (platform) {
    case 'google':
      return 'Google'
    case 'meta':
      return 'Meta'
    case 'meta_page':
      return 'Facebook page'
    default:
      return platform
  }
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

// ---------------------------------------------------------------------------
// Archive modal — lets the operator choose what happens to dependent rows.
// ---------------------------------------------------------------------------

// 'unmapped' = set facility_id=NULL on dependents (org-attributed)
// 'pick'     = move dependents to a specific other facility
type ReassignMode = 'unmapped' | 'pick'

interface ArchiveFacilityModalProps {
  facility: TenantFacility
  facilities: TenantFacility[]
  inventoryCounts?: { google: number; meta: number; ga4: number; ctm: number; sf: number }
  onCancel: () => void
  onConfirm: (reassignTo: string | undefined) => void
}

function ArchiveFacilityModal({
  facility,
  facilities,
  inventoryCounts,
  onCancel,
  onConfirm,
}: ArchiveFacilityModalProps) {
  const totalDeps = inventoryCounts
    ? inventoryCounts.google + inventoryCounts.meta + inventoryCounts.ga4 + inventoryCounts.ctm + inventoryCounts.sf
    : 0
  const pickableFacilities = facilities.filter(
    (f) => f.is_active && f.id !== facility.id,
  )

  const [mode, setMode] = useState<ReassignMode>('unmapped')
  const [pickedId, setPickedId] = useState<string>(pickableFacilities[0]?.id ?? '')
  const [submitting, setSubmitting] = useState(false)

  const handleConfirm = () => {
    if (mode === 'pick' && !pickedId) return
    setSubmitting(true)
    // 'unmapped' → undefined (backend nulls the FKs); 'pick' → target id.
    const reassignTo = mode === 'pick' ? pickedId : undefined
    onConfirm(reassignTo)
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      style={{
        position: 'fixed',
        inset: 0,
        background: 'rgba(0,0,0,0.6)',
        zIndex: 9999,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 16,
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) onCancel()
      }}
    >
      <div
        style={{
          maxWidth: 520,
          width: '100%',
          maxHeight: '90vh',
          overflowY: 'auto',
          padding: 24,
          background: 'var(--surface-1, #ffffff)',
          color: 'var(--ink, #111827)',
          border: '1px solid var(--hairline, #e5e7eb)',
          borderRadius: 12,
          boxShadow: '0 20px 50px rgba(0,0,0,0.30)',
          display: 'grid',
          gap: 16,
        }}
      >
        <div>
          <div style={{ fontSize: 16, fontWeight: 700, color: 'var(--ink)' }}>
            Archive “{facility.name}”
          </div>
          <p style={{ margin: '6px 0 0', fontSize: 13, color: 'var(--ink-soft)' }}>
            Historical leads, calls, and reports stay attributed to this facility.
            {totalDeps > 0
              ? ` Decide what to do with the ${totalDeps} mapped record${totalDeps === 1 ? '' : 's'}.`
              : ' This facility has no current mappings.'}
          </p>
        </div>

        {inventoryCounts && totalDeps > 0 && (
          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              gap: 6,
              fontSize: 11,
              color: 'var(--ink-mute)',
            }}
          >
            {inventoryCounts.google > 0 && <span>{inventoryCounts.google} Google</span>}
            {inventoryCounts.meta > 0 && <span>· {inventoryCounts.meta} Meta</span>}
            {inventoryCounts.ga4 > 0 && <span>· {inventoryCounts.ga4} GA4</span>}
            {inventoryCounts.ctm > 0 && <span>· {inventoryCounts.ctm} CTM</span>}
            {inventoryCounts.sf > 0 && <span>· {inventoryCounts.sf} SF source{inventoryCounts.sf === 1 ? '' : 's'}</span>}
          </div>
        )}

        <div style={{ display: 'grid', gap: 8 }}>
          <label style={modalOptionStyle(mode === 'unmapped')}>
            <input
              type="radio"
              name="archive-mode"
              checked={mode === 'unmapped'}
              onChange={() => setMode('unmapped')}
            />
            <div>
              <div style={{ fontWeight: 600, color: 'var(--ink)' }}>
                Make org-level (Recommended)
              </div>
              <div style={{ fontSize: 12, color: 'var(--ink-mute)' }}>
                Accounts and mappings become unmapped (attributed to the org
                as a whole) and resurface in the recommendation engine so you
                can re-bucket them.
              </div>
            </div>
          </label>

          {pickableFacilities.length > 0 && (
            <label style={modalOptionStyle(mode === 'pick')}>
              <input
                type="radio"
                name="archive-mode"
                checked={mode === 'pick'}
                onChange={() => setMode('pick')}
              />
              <div style={{ flex: 1 }}>
                <div style={{ fontWeight: 600, color: 'var(--ink)' }}>
                  Move everything to another facility
                </div>
                <div style={{ marginTop: 6 }}>
                  <FacilitySelect
                    value={pickedId}
                    onChange={setPickedId}
                    disabled={mode !== 'pick'}
                    ariaLabel="Reassign accounts to which facility"
                    placeholder="Pick facility…"
                    unmappedLabel={null}
                    options={pickableFacilities.map((f) => ({ value: f.id, label: f.name }))}
                    size="sm"
                  />
                </div>
              </div>
            </label>
          )}
        </div>

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
          <button
            type="button"
            className="btn btn-ghost"
            onClick={onCancel}
            disabled={submitting}
          >
            Cancel
          </button>
          <button
            type="button"
            className="btn"
            onClick={handleConfirm}
            disabled={submitting || (mode === 'pick' && !pickedId)}
            style={{
              background: 'var(--danger, #c44)',
              color: 'white',
              border: 'none',
              padding: '6px 14px',
              borderRadius: 'var(--r-md)',
              fontSize: 13,
              fontWeight: 600,
              cursor: submitting ? 'not-allowed' : 'pointer',
              opacity: submitting ? 0.6 : 1,
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
            }}
          >
            {submitting && <Loader2 size={12} className="animate-spin" />}
            Archive
          </button>
        </div>
      </div>
    </div>
  )
}

function modalOptionStyle(active: boolean): React.CSSProperties {
  return {
    display: 'flex',
    alignItems: 'flex-start',
    gap: 10,
    padding: '12px 14px',
    border: `1px solid ${active ? 'var(--accent, #14b8a6)' : 'var(--hairline, #e5e7eb)'}`,
    background: active
      ? 'rgba(20, 184, 166, 0.08)'
      : 'var(--surface-2, #f9fafb)',
    borderRadius: 8,
    cursor: 'pointer',
  }
}
