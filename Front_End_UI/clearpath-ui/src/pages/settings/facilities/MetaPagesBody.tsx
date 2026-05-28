import { useMemo, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { Icon } from '../Icon'
import { useToast } from '../../../components/ui/Toast'
import type { MetaPageInventory } from '../../../services/saasApi'
import type { UseFacilitiesMappingDataResult } from './useFacilitiesMappingData'
import { FacilitySelect } from './FacilitySelect'

interface Props {
  data: UseFacilitiesMappingDataResult
}

/**
 * Section 03b — Meta Pages mapping (Epic 12 Phase 8a follow-up).
 *
 * Pages are the canonical per-facility unit on the Meta side — one
 * Facebook page = one brand. Recommendations now cluster from page
 * names; the accept endpoint stamps the page plus any Meta ad accounts
 * whose leads flowed through it.
 */
export function MetaPagesBody({ data }: Props) {
  const toast = useToast()
  const { facilities, inventory, recommendations } = data

  const pages: MetaPageInventory[] = useMemo(
    () => inventory?.meta_pages ?? [],
    [inventory],
  )

  const activeFacilities = useMemo(
    () => facilities.filter((f) => f.is_active),
    [facilities],
  )

  // Recommendation lookup by page_id (for the per-row chip).
  const recByPage = useMemo(() => {
    const out = new Map<string, { facility_id: string; facility_name: string; score: number }>()
    for (const m of recommendations?.existing_matches ?? []) {
      if (m.platform !== 'meta_page') continue
      if (m.score < 0.85) continue
      const prev = out.get(m.account_id)
      if (!prev || m.score > prev.score) {
        out.set(m.account_id, {
          facility_id: m.facility_id,
          facility_name: m.facility_name,
          score: m.score,
        })
      }
    }
    return out
  }, [recommendations])

  // Proposals — meta_page evidence only.
  const proposals = useMemo(() => {
    const out = (recommendations?.new_facility_proposals ?? []).map((p) => ({
      ...p,
      evidence: p.evidence.filter((e) => e.platform === 'meta_page'),
    }))
    return out.filter((p) => p.evidence.length > 0)
  }, [recommendations])

  const [filter, setFilter] = useState('')
  const [savingId, setSavingId] = useState<string | null>(null)
  const [pendingProposal, setPendingProposal] = useState<string | null>(null)
  const [collapsedProposals, setCollapsedProposals] = useState(false)

  const filteredPages = useMemo(() => {
    const lower = filter.trim().toLowerCase()
    const visible = pages.filter((p) => p.is_active)
    if (!lower) return visible
    return visible.filter((p) => (p.page_name ?? '').toLowerCase().includes(lower))
  }, [pages, filter])

  const activePages = pages.filter((p) => p.is_active)
  const mapped = activePages.filter((p) => p.facility_id != null).length
  const total = activePages.length
  const unmapped = total - mapped

  const facilityNameById = useMemo(() => {
    const m = new Map<string, string>()
    for (const f of facilities) m.set(f.id, f.name)
    return m
  }, [facilities])

  const handleAssign = async (
    pageId: string,
    pageName: string | null,
    value: string,
  ) => {
    setSavingId(pageId)
    try {
      await data.assignAdAccount('meta_page', pageId, value === '' ? null : value)
      if (value === '') {
        toast.success(`Unmapped ${pageName ?? pageId}`)
      } else {
        toast.success(
          `Linked ${pageName ?? pageId} → ${facilityNameById.get(value) ?? 'facility'}`,
        )
      }
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to reassign page')
    } finally {
      setSavingId(null)
    }
  }

  const handleApplyRecommendation = async (
    pageId: string,
    pageName: string | null,
    facilityId: string,
    facilityName: string,
  ) => {
    setSavingId(pageId)
    try {
      await data.assignAdAccount('meta_page', pageId, facilityId)
      toast.success(`Linked ${pageName ?? pageId} → ${facilityName}`)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to apply recommendation')
    } finally {
      setSavingId(null)
    }
  }

  const handleRejectRecommendation = async (
    pageId: string,
    pageName: string | null,
    facilityId: string,
  ) => {
    setSavingId(pageId)
    try {
      await data.dismissExistingMatch({
        platform: 'meta_page',
        account_id: pageId,
        facility_id: facilityId,
      })
      toast.success(`Dismissed recommendation for ${pageName ?? pageId}`)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to dismiss recommendation')
    } finally {
      setSavingId(null)
    }
  }

  const handleAcceptProposal = async (proposedName: string) => {
    const fullProposal = (recommendations?.new_facility_proposals ?? []).find(
      (p) => p.proposed_name === proposedName,
    )
    if (!fullProposal) return
    setPendingProposal(proposedName)
    try {
      const result = await data.acceptFacilityProposal({
        proposed_name: proposedName,
        // Send ALL evidence (cross-platform) so the accept stamps
        // pages + Google + derives meta ad accounts in one shot.
        evidence: fullProposal.evidence.map((e) => ({
          platform: e.platform,
          account_id: e.account_id,
        })),
      })
      const totalStamped = result.assigned.length + (result.derived_meta_account_assignments ?? 0)
      toast.success(
        totalStamped > 0
          ? `Created ${result.facility.name} and linked ${totalStamped} item${totalStamped === 1 ? '' : 's'}`
          : `Created ${result.facility.name}`,
      )
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to create facility')
    } finally {
      setPendingProposal(null)
    }
  }

  const handleRejectProposal = async (proposedName: string) => {
    setPendingProposal(proposedName)
    try {
      await data.dismissNewProposal({ proposed_name: proposedName })
      toast.success(`Dismissed "${proposedName}"`)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to dismiss proposal')
    } finally {
      setPendingProposal(null)
    }
  }

  if (!inventory) {
    return (
      <div className="card" style={{ padding: 16 }}>
        <span style={{ color: 'var(--ink-mute)' }}>Loading inventory…</span>
      </div>
    )
  }

  if (total === 0) {
    return (
      <div className="card" style={{ padding: 24 }}>
        <div style={{ fontWeight: 600, color: 'var(--ink)', marginBottom: 4 }}>
          No Facebook pages connected
        </div>
        <p style={{ margin: 0, color: 'var(--ink-soft)', fontSize: 13 }}>
          Connect Facebook pages in Settings → Connections → Meta. Pages drive
          per-facility attribution on the Meta side — leads from a page
          inherit that page's facility automatically.
        </p>
      </div>
    )
  }

  return (
    <div style={{ display: 'grid', gap: 12 }}>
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
          <strong style={{ color: 'var(--ink)' }}>{mapped}</strong> / {total} pages mapped
        </span>
        {unmapped > 0 && (
          <span style={{ color: 'var(--warn, var(--ink-soft))' }}>
            · <strong>{unmapped}</strong> unmapped
          </span>
        )}
      </div>

      {proposals.length > 0 && (
        <div className="card" style={{ padding: 14 }}>
          <button
            type="button"
            onClick={() => setCollapsedProposals(!collapsedProposals)}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 6,
              background: 'transparent',
              border: 'none',
              padding: 0,
              cursor: 'pointer',
              color: 'var(--ink)',
              fontSize: 13,
              fontWeight: 600,
              marginBottom: collapsedProposals ? 0 : 10,
            }}
          >
            <Icon name={collapsedProposals ? 'chevron_r' : 'chevron_d'} size={12} />
            <Icon name="sparkle" size={13} />
            <span>
              {proposals.length} suggested facilit{proposals.length === 1 ? 'y' : 'ies'} to create
              from your pages
            </span>
          </button>
          {!collapsedProposals && (
            <div style={{ display: 'grid', gap: 8 }}>
              {proposals.map((p) => {
                const pending = pendingProposal === p.proposed_name
                return (
                  <div
                    key={p.proposed_name}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: 10,
                      padding: '8px 10px',
                      borderRadius: 'var(--r-md)',
                      background: 'var(--surface-2)',
                      border: '1px solid var(--hairline)',
                    }}
                  >
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ fontWeight: 600, color: 'var(--ink)', fontSize: 13 }}>
                        {p.proposed_name}
                      </div>
                      <div
                        style={{
                          color: 'var(--ink-mute)',
                          fontSize: 11,
                          marginTop: 2,
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          whiteSpace: 'nowrap',
                        }}
                        title={p.evidence.map((e) => e.account_name).join(', ')}
                      >
                        {p.evidence.length} page
                        {p.evidence.length === 1 ? '' : 's'}: {p.evidence.map((e) => e.account_name).join(', ')}
                      </div>
                    </div>
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={pending}
                      onClick={() => void handleAcceptProposal(p.proposed_name)}
                      style={{
                        background: 'var(--accent)',
                        color: 'var(--accent-ink, white)',
                        border: 'none',
                        padding: '4px 12px',
                        borderRadius: 'var(--r-md)',
                        fontSize: 12,
                        fontWeight: 600,
                        cursor: pending ? 'not-allowed' : 'pointer',
                        opacity: pending ? 0.6 : 1,
                      }}
                    >
                      {pending ? <Loader2 size={12} className="animate-spin" /> : 'Create facility'}
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm btn-ghost"
                      disabled={pending}
                      onClick={() => void handleRejectProposal(p.proposed_name)}
                      title="Don't suggest this again"
                      style={{
                        padding: '4px 10px',
                        fontSize: 12,
                        color: 'var(--ink-mute)',
                        cursor: pending ? 'not-allowed' : 'pointer',
                      }}
                    >
                      Reject
                    </button>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      )}

      <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 8,
            flex: 1,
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
            placeholder="Filter Facebook pages…"
            aria-label="Filter Facebook pages"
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
      </div>

      <div className="card" style={{ padding: 0 }}>
        <div role="table" aria-label="Facebook pages">
          <div role="row" style={pageRowStyle(true)}>
            <div role="columnheader">Page</div>
            <div role="columnheader">Facility</div>
            <div role="columnheader">Recommendation</div>
          </div>
          {filteredPages.length === 0 ? (
            <div
              style={{
                padding: 24,
                textAlign: 'center',
                color: 'var(--ink-mute)',
                fontStyle: 'italic',
                fontSize: 13,
              }}
            >
              No pages match "{filter}".
            </div>
          ) : (
            filteredPages.map((p) => {
              const rec = recByPage.get(p.page_id)
              const isMappedToRec = rec && p.facility_id === rec.facility_id
              const isSaving = savingId === p.page_id
              return (
                <div key={p.page_id} role="row" style={pageRowStyle(false)}>
                  <div role="cell">
                    <div style={{ fontWeight: 600, color: 'var(--ink)' }}>
                      {p.page_name ?? <em style={{ color: 'var(--ink-mute)' }}>Unnamed</em>}
                    </div>
                    <div
                      style={{
                        fontFamily: 'var(--f-mono)',
                        fontSize: 11,
                        color: 'var(--ink-mute)',
                        marginTop: 2,
                      }}
                    >
                      {p.page_id}
                    </div>
                  </div>
                  <div role="cell">
                    <FacilitySelect
                      value={p.facility_id ?? ''}
                      disabled={isSaving}
                      onChange={(v) => void handleAssign(p.page_id, p.page_name, v)}
                      ariaLabel={`Facility for ${p.page_name ?? p.page_id}`}
                      options={activeFacilities.map((f) => ({ value: f.id, label: f.name }))}
                      size="sm"
                    />
                  </div>
                  <div role="cell">
                    {isSaving ? (
                      <Loader2 size={13} className="animate-spin" style={{ color: 'var(--accent)' }} />
                    ) : rec && !isMappedToRec ? (
                      <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                        <button
                          type="button"
                          onClick={() =>
                            void handleApplyRecommendation(
                              p.page_id,
                              p.page_name,
                              rec.facility_id,
                              rec.facility_name,
                            )
                          }
                          style={chipStyle()}
                          title={`Confidence ${Math.round(rec.score * 100)}%`}
                        >
                          <Icon name="sparkle" size={11} />
                          <span>
                            Looks like <strong>{rec.facility_name}</strong> — apply
                          </span>
                          <span style={{ fontFamily: 'var(--f-mono)', fontSize: 10, opacity: 0.75 }}>
                            {Math.round(rec.score * 100)}%
                          </span>
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            void handleRejectRecommendation(
                              p.page_id,
                              p.page_name,
                              rec.facility_id,
                            )
                          }
                          title="Don't suggest this again"
                          style={{
                            background: 'transparent',
                            border: 'none',
                            color: 'var(--ink-mute)',
                            cursor: 'pointer',
                            padding: '2px 4px',
                            fontSize: 11,
                          }}
                        >
                          ✕
                        </button>
                      </div>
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

function pageRowStyle(isHead: boolean): React.CSSProperties {
  return {
    display: 'grid',
    gridTemplateColumns: '1.4fr 1.1fr 1.3fr',
    gap: 12,
    padding: '10px 14px',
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


function chipStyle(): React.CSSProperties {
  return {
    display: 'inline-flex',
    alignItems: 'center',
    gap: 6,
    background: 'transparent',
    border: '1px solid var(--accent)',
    color: 'var(--accent)',
    borderRadius: 'var(--r-md)',
    padding: '4px 8px',
    fontSize: 11,
    fontFamily: 'var(--f-sans, inherit)',
    cursor: 'pointer',
    whiteSpace: 'nowrap',
  }
}
