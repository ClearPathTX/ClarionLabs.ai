import { useCallback, useEffect, useMemo, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { Icon } from '../Icon'
import { useToast } from '../../../components/ui/Toast'
import {
  saasApi,
  type AccountCampaignRow,
  type GoogleAccountInventory,
  type MetaAccountInventory,
} from '../../../services/saasApi'
import type { UseFacilitiesMappingDataResult } from './useFacilitiesMappingData'
import { FacilitySelect } from './FacilitySelect'

interface Props {
  data: UseFacilitiesMappingDataResult
  platform: 'google' | 'meta'
}

/**
 * Section 02 / 03 — Google Ads & Meta Ads mapping.
 *
 * One row per ad account with:
 *   - Facility dropdown (assignment)
 *   - "Split campaigns" toggle (Zone B for shared accounts)
 *   - Inline recommendation chip (from `data.recommendations.existing_matches`)
 */
export function AdPlatformBody({ data, platform }: Props) {
  const toast = useToast()
  const { facilities, inventory, recommendations } = data

  // Normalize accounts across platforms into a common row shape.
  type Row = {
    accountId: string
    accountName: string | null
    facilityId: string | null
    isActive: boolean
    derivedFacilityIds: string[]
    splitStatus: 'none' | 'partial' | 'full'
  }

  const rows: Row[] = useMemo(() => {
    if (!inventory) return []
    if (platform === 'google') {
      return inventory.google_accounts.map((a: GoogleAccountInventory) => ({
        accountId: a.customer_id,
        accountName: a.customer_name,
        facilityId: a.facility_id,
        isActive: a.is_active,
        derivedFacilityIds: a.derived_facility_ids ?? [],
        splitStatus: a.split_status ?? 'none',
      }))
    }
    return inventory.meta_accounts.map((a: MetaAccountInventory) => ({
      accountId: a.account_id,
      accountName: a.account_name,
      facilityId: a.facility_id,
      isActive: a.is_active,
      derivedFacilityIds: a.derived_facility_ids ?? [],
      splitStatus: a.split_status ?? 'none',
    }))
  }, [inventory, platform])

  const activeFacilities = useMemo(
    () => facilities.filter((f) => f.is_active),
    [facilities],
  )

  // Recommendation lookup by `${platform}/${account_id}`.
  const recByAccount = useMemo(() => {
    const out = new Map<string, { facility_id: string; facility_name: string; score: number }>()
    for (const m of recommendations?.existing_matches ?? []) {
      if (m.platform !== platform) continue
      if (m.score < 0.85) continue
      const key = m.account_id
      // Keep the highest-scoring match per account.
      const prev = out.get(key)
      if (!prev || m.score > prev.score) {
        out.set(key, {
          facility_id: m.facility_id,
          facility_name: m.facility_name,
          score: m.score,
        })
      }
    }
    return out
  }, [recommendations, platform])

  // Filter + counts.
  const [filter, setFilter] = useState('')
  const filteredRows = useMemo(() => {
    const lower = filter.trim().toLowerCase()
    const visible = rows.filter((r) => r.isActive)
    if (!lower) return visible
    return visible.filter((r) => {
      const name = (r.accountName ?? '').toLowerCase()
      return name.includes(lower) || r.accountId.toLowerCase().includes(lower)
    })
  }, [rows, filter])

  const activeRows = rows.filter((r) => r.isActive)
  const mappedCount = activeRows.filter((r) => r.facilityId != null).length
  const totalCount = activeRows.length
  const unmappedCount = totalCount - mappedCount

  // Per-row local state for "saving" + the expanded campaign-override panel.
  const [savingRow, setSavingRow] = useState<string | null>(null)
  const [expandedRow, setExpandedRow] = useState<string | null>(null)

  const facilityNameById = useMemo(() => {
    const m = new Map<string, string>()
    for (const f of facilities) m.set(f.id, f.name)
    return m
  }, [facilities])

  const handleAssign = async (accountId: string, accountName: string | null, value: string) => {
    setSavingRow(accountId)
    try {
      await data.assignAdAccount(platform, accountId, value === '' ? null : value)
      if (value === '') {
        toast.success(`Unmapped ${accountName ?? accountId}`)
      } else {
        toast.success(
          `Linked ${accountName ?? accountId} → ${facilityNameById.get(value) ?? 'facility'}`,
        )
      }
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to reassign account')
    } finally {
      setSavingRow(null)
    }
  }

  const handleApplyRecommendation = async (
    accountId: string,
    accountName: string | null,
    facilityId: string,
    facilityName: string,
  ) => {
    setSavingRow(accountId)
    try {
      await data.assignAdAccount(platform, accountId, facilityId)
      toast.success(`Linked ${accountName ?? accountId} → ${facilityName}`)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to apply recommendation')
    } finally {
      setSavingRow(null)
    }
  }

  const handleRejectRecommendation = async (
    accountId: string,
    accountName: string | null,
    facilityId: string,
  ) => {
    setSavingRow(accountId)
    try {
      await data.dismissExistingMatch({
        platform,
        account_id: accountId,
        facility_id: facilityId,
      })
      toast.success(`Dismissed recommendation for ${accountName ?? accountId}`)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to dismiss recommendation')
    } finally {
      setSavingRow(null)
    }
  }

  // --- New-facility proposals (above the table)
  const proposalsForPlatform = useMemo(() => {
    const out = (recommendations?.new_facility_proposals ?? []).map((p) => ({
      ...p,
      evidence: p.evidence.filter((e) => e.platform === platform),
    }))
    return out.filter((p) => p.evidence.length > 0)
  }, [recommendations, platform])

  const [pendingProposal, setPendingProposal] = useState<string | null>(null)
  const [collapsedProposals, setCollapsedProposals] = useState(false)

  const handleAcceptProposal = async (proposedName: string) => {
    const proposal = proposalsForPlatform.find((p) => p.proposed_name === proposedName)
    if (!proposal) return
    setPendingProposal(proposedName)
    try {
      const result = await data.acceptFacilityProposal({
        proposed_name: proposedName,
        // Send ALL evidence (both platforms) so accepting from the Meta
        // section also pulls in the Google account in the same cluster.
        evidence: (recommendations?.new_facility_proposals ?? [])
          .find((p) => p.proposed_name === proposedName)
          ?.evidence ?? proposal.evidence,
      })
      toast.success(
        `Created ${result.facility.name}` +
          (result.assigned.length
            ? ` and linked ${result.assigned.length} account${result.assigned.length === 1 ? '' : 's'}`
            : ''),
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

  // ---- Empty / pending states ----

  if (!inventory) {
    return (
      <div className="card" style={{ padding: 16 }}>
        <span style={{ color: 'var(--ink-mute)' }}>Loading inventory…</span>
      </div>
    )
  }

  if (totalCount === 0) {
    const label = platform === 'google' ? 'Google Ads' : 'Meta'
    return (
      <div className="card" style={{ padding: 24 }}>
        <div style={{ fontWeight: 600, color: 'var(--ink)', marginBottom: 4 }}>
          No {label} accounts connected
        </div>
        <p style={{ margin: 0, color: 'var(--ink-soft)', fontSize: 13 }}>
          Connect your {label} accounts in Settings → Connections first. They'll show up here for
          facility mapping once they sync.
        </p>
      </div>
    )
  }

  // ---- Main render ----

  const platformLabel = platform === 'google' ? 'Google Ads' : 'Meta Ads'

  return (
    <div style={{ display: 'grid', gap: 12 }}>
      {/* Coverage row */}
      <CoverageRow
        mapped={mappedCount}
        total={totalCount}
        unmapped={unmappedCount}
        noun={platform === 'google' ? 'accounts' : 'ad accounts'}
      />

      {/* New-facility proposals */}
      {proposalsForPlatform.length > 0 && (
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
              {proposalsForPlatform.length} suggested {platformLabel.toLowerCase()}{' '}
              {proposalsForPlatform.length === 1 ? 'facility' : 'facilities'} to create
            </span>
          </button>
          {!collapsedProposals && (
            <div style={{ display: 'grid', gap: 8 }}>
              {proposalsForPlatform.map((p) => {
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
                        {p.evidence.length} {platformLabel} account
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

      {/* Filter */}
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
            placeholder={`Filter ${platformLabel} accounts…`}
            aria-label={`Filter ${platformLabel} accounts`}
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

      {/* Table */}
      <div className="card" style={{ padding: 0 }}>
        <div role="table" aria-label={`${platformLabel} accounts`}>
          <div role="row" style={accountRowStyle(true)}>
            <div role="columnheader">Account</div>
            <div role="columnheader">Facility</div>
            <div role="columnheader" style={{ textAlign: 'center' }}>
              Split
            </div>
            <div role="columnheader">Recommendation</div>
          </div>
          {filteredRows.length === 0 ? (
            <div
              style={{
                padding: 24,
                textAlign: 'center',
                color: 'var(--ink-mute)',
                fontStyle: 'italic',
                fontSize: 13,
              }}
            >
              No accounts match "{filter}".
            </div>
          ) : (
            filteredRows.map((r) => {
              const rec = recByAccount.get(r.accountId)
              const isMappedToRec = rec && r.facilityId === rec.facility_id
              const isExpanded = expandedRow === r.accountId
              const isSaving = savingRow === r.accountId
              return (
                <div key={r.accountId}>
                  <div role="row" style={accountRowStyle(false)}>
                    <div role="cell">
                      <div style={{ fontWeight: 600, color: 'var(--ink)' }}>
                        {r.accountName ?? <em style={{ color: 'var(--ink-mute)' }}>Unnamed</em>}
                      </div>
                      <div
                        style={{
                          fontFamily: 'var(--f-mono)',
                          fontSize: 11,
                          color: 'var(--ink-mute)',
                          marginTop: 2,
                        }}
                      >
                        {r.accountId}
                      </div>
                    </div>
                    <div role="cell">
                      {r.splitStatus === 'full' ? (
                        <SplitBadge
                          derivedFacilityIds={r.derivedFacilityIds}
                          facilityNameById={facilityNameById}
                        />
                      ) : (
                        <FacilitySelect
                          value={r.facilityId ?? ''}
                          disabled={isSaving}
                          onChange={(v) => void handleAssign(r.accountId, r.accountName, v)}
                          ariaLabel={`Facility for ${r.accountName ?? r.accountId}`}
                          options={activeFacilities.map((f) => ({ value: f.id, label: f.name }))}
                          size="sm"
                        />
                      )}
                    </div>
                    <div role="cell" style={{ textAlign: 'center' }}>
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        onClick={() =>
                          setExpandedRow(isExpanded ? null : r.accountId)
                        }
                        title="Split campaigns across facilities"
                        style={{ padding: '2px 8px' }}
                      >
                        <Icon name={isExpanded ? 'chevron_d' : 'chevron_r'} size={12} />
                        <span style={{ fontSize: 11, marginLeft: 4 }}>Split</span>
                      </button>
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
                                r.accountId,
                                r.accountName,
                                rec.facility_id,
                                rec.facility_name,
                              )
                            }
                            style={recommendationChipStyle()}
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
                                r.accountId,
                                r.accountName,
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

                  {/* Zone B — Campaign overrides */}
                  {isExpanded && (
                    <CampaignOverridePanel
                      data={data}
                      platform={platform}
                      accountId={r.accountId}
                      accountName={r.accountName}
                      activeFacilities={activeFacilities}
                      facilityNameById={facilityNameById}
                    />
                  )}
                </div>
              )
            })
          )}
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Campaign-override panel (Zone B, inline below an account row)
//
// Rewritten: lists every campaign on the account from the platform's own
// campaign table, plus shows current override (if any) per row. The user
// just picks a facility in the dropdown to split that campaign to it. No
// more typing campaign IDs blind.
// ---------------------------------------------------------------------------

interface CampaignOverridePanelProps {
  data: UseFacilitiesMappingDataResult
  platform: 'google' | 'meta'
  accountId: string
  accountName: string | null
  activeFacilities: UseFacilitiesMappingDataResult['facilities']
  facilityNameById: Map<string, string>
}

function CampaignOverridePanel({
  data,
  platform,
  accountId,
  accountName,
  activeFacilities,
  facilityNameById,
}: CampaignOverridePanelProps) {
  const toast = useToast()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [campaigns, setCampaigns] = useState<AccountCampaignRow[]>([])
  const [accountFacilityId, setAccountFacilityId] = useState<string | null>(null)
  const [savingCampaignId, setSavingCampaignId] = useState<string | null>(null)
  const [filter, setFilter] = useState('')

  const accountFacilityName = accountFacilityId
    ? facilityNameById.get(accountFacilityId) ?? 'Unknown'
    : 'Unmapped'

  const reload = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await saasApi.listAccountCampaigns(platform, accountId)
      setCampaigns(res.campaigns)
      setAccountFacilityId(res.account_facility_id)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load campaigns')
    } finally {
      setLoading(false)
    }
  }, [platform, accountId])

  useEffect(() => {
    void reload()
  }, [reload])

  // Per-row commit: pick a facility = create override; pick "Inherit" = delete
  // the existing override row (no-op when none exists).
  const handleAssign = async (row: AccountCampaignRow, newFacilityId: string) => {
    const target = newFacilityId || null
    if (target === row.facility_id) return // unchanged

    setSavingCampaignId(row.campaign_id)
    try {
      // Case A: was already overridden — delete the old row first so we
      // don't trip the unique constraint on (platform, account_id, campaign_id).
      if (row.override_id) {
        await data.deleteCampaignOverride(row.override_id)
      }
      // Case B: assigning to a real facility — write the new override.
      if (target) {
        await data.createCampaignOverride({
          facility_id: target,
          platform,
          account_id: accountId,
          campaign_id: row.campaign_id,
          campaign_name: row.campaign_name,
        })
      }
      toast.success(
        target
          ? `${row.campaign_name ?? row.campaign_id} → ${facilityNameById.get(target) ?? 'facility'}`
          : `${row.campaign_name ?? row.campaign_id} now inherits account default`,
      )
      await reload()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to update split')
    } finally {
      setSavingCampaignId(null)
    }
  }

  // Apply a facility to every campaign that matches the filter — handy when
  // a name prefix cleanly partitions an account ("Daylight_*" → Daylight,
  // "Skylight_*" → Skylight).
  const handleBulkAssign = async (facilityId: string) => {
    const targets = visibleCampaigns.filter((c) => c.facility_id !== facilityId)
    if (targets.length === 0) return
    const ok = window.confirm(
      `Move ${targets.length} campaign${targets.length === 1 ? '' : 's'} matching "${filter}" to ${facilityNameById.get(facilityId) ?? 'facility'}?`,
    )
    if (!ok) return
    setSavingCampaignId('__bulk__')
    try {
      for (const row of targets) {
        if (row.override_id) await data.deleteCampaignOverride(row.override_id)
        await data.createCampaignOverride({
          facility_id: facilityId,
          platform,
          account_id: accountId,
          campaign_id: row.campaign_id,
          campaign_name: row.campaign_name,
        })
      }
      toast.success(
        `Moved ${targets.length} campaign${targets.length === 1 ? '' : 's'} to ${facilityNameById.get(facilityId) ?? 'facility'}`,
      )
      await reload()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Bulk assign failed')
    } finally {
      setSavingCampaignId(null)
    }
  }

  const visibleCampaigns = useMemo(() => {
    const q = filter.trim().toLowerCase()
    if (!q) return campaigns
    return campaigns.filter((c) => {
      const hay = `${c.campaign_name ?? ''} ${c.campaign_id}`.toLowerCase()
      return hay.includes(q)
    })
  }, [campaigns, filter])

  const splitCount = campaigns.filter((c) => c.override_id != null).length

  return (
    <div
      style={{
        background: 'var(--surface-2)',
        borderTop: '1px solid var(--hairline)',
        borderBottom: '1px solid var(--hairline)',
        padding: '14px 16px 14px 32px',
      }}
    >
      {/* Header */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 12,
          marginBottom: 10,
        }}
      >
        <div>
          <div
            style={{
              fontFamily: 'var(--f-mono)',
              fontSize: 11,
              letterSpacing: '0.14em',
              textTransform: 'uppercase',
              color: 'var(--ink-mute)',
            }}
          >
            Split account by campaign
          </div>
          <div style={{ fontSize: 12, color: 'var(--ink-soft)', marginTop: 4 }}>
            Each campaign on <strong>{accountName ?? accountId}</strong> inherits{' '}
            <strong>{accountFacilityName}</strong> by default. Pick a different facility on any row
            to route just that campaign elsewhere.
            {campaigns.length > 0 && (
              <>
                {' '}
                <span style={{ color: 'var(--ink-mute)' }}>
                  · {splitCount} of {campaigns.length} currently split
                </span>
              </>
            )}
          </div>
        </div>
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          onClick={() => void reload()}
          disabled={loading}
          aria-label="Reload campaigns"
          style={{ flexShrink: 0 }}
        >
          <Icon name="refresh" size={12} />
          {loading ? 'Loading…' : 'Reload'}
        </button>
      </div>

      {error && (
        <div
          style={{
            padding: 10,
            background: 'var(--danger-soft, rgba(220, 38, 38, 0.1))',
            border: '1px solid var(--danger, #c44)',
            color: 'var(--danger, #c44)',
            borderRadius: 'var(--r-md, 8px)',
            fontSize: 13,
            marginBottom: 8,
          }}
        >
          {error}
        </div>
      )}

      {!loading && !error && campaigns.length === 0 && (
        <div style={{ color: 'var(--ink-soft)', fontSize: 12, fontStyle: 'italic' }}>
          No campaigns found for this account. The platform may not have synced
          this account's campaigns yet, or the account has no campaigns.
        </div>
      )}

      {campaigns.length > 0 && (
        <>
          {/* Filter + bulk-assign */}
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 8 }}>
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 6,
                flex: 1,
                background: 'var(--surface-1, transparent)',
                border: '1px solid var(--hairline)',
                borderRadius: 'var(--r-md, 8px)',
                padding: '4px 8px',
              }}
            >
              <Icon name="search" size={13} />
              <input
                type="text"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
                placeholder="Filter by campaign name or ID…"
                style={{
                  flex: 1,
                  border: 'none',
                  outline: 'none',
                  background: 'transparent',
                  color: 'var(--ink)',
                  fontSize: 12,
                }}
              />
            </div>
            {filter.trim() && visibleCampaigns.length > 0 && (
              <div style={{ minWidth: 220 }}>
                <FacilitySelect
                  value=""
                  onChange={(v) => v && void handleBulkAssign(v)}
                  placeholder={`Bulk-assign ${visibleCampaigns.length} match${visibleCampaigns.length === 1 ? '' : 'es'}…`}
                  unmappedLabel={null}
                  ariaLabel="Bulk assign matching campaigns"
                  options={activeFacilities.map((f) => ({ value: f.id, label: f.name }))}
                  size="sm"
                  disabled={savingCampaignId === '__bulk__'}
                />
              </div>
            )}
          </div>

          {/* Campaign list */}
          <div
            style={{
              display: 'grid',
              gap: 0,
              background: 'var(--surface-1, transparent)',
              border: '1px solid var(--hairline)',
              borderRadius: 'var(--r-md, 8px)',
              overflow: 'hidden',
            }}
          >
            <div
              role="row"
              style={campaignRowStyle(true)}
            >
              <div>Campaign</div>
              <div>Status</div>
              <div>Facility</div>
            </div>
            {visibleCampaigns.map((c) => {
              const isSaving = savingCampaignId === c.campaign_id || savingCampaignId === '__bulk__'
              const isSplit = c.override_id != null
              return (
                <div key={c.campaign_id} role="row" style={campaignRowStyle(false)}>
                  <div style={{ minWidth: 0 }}>
                    <div
                      style={{
                        fontWeight: 500,
                        color: 'var(--ink)',
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                      }}
                    >
                      {c.campaign_name ?? <em style={{ color: 'var(--ink-mute)' }}>unnamed</em>}
                    </div>
                    <div
                      style={{
                        fontFamily: 'var(--f-mono)',
                        fontSize: 10,
                        color: 'var(--ink-mute)',
                        marginTop: 2,
                      }}
                    >
                      {c.campaign_id}
                    </div>
                  </div>
                  <div>
                    <CampaignStatusBadge status={c.status} />
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <FacilitySelect
                        value={c.facility_id ?? ''}
                        onChange={(v) => void handleAssign(c, v)}
                        disabled={isSaving}
                        unmappedLabel={`Inherit (${accountFacilityName})`}
                        ariaLabel={`Facility for ${c.campaign_name ?? c.campaign_id}`}
                        options={activeFacilities.map((f) => ({ value: f.id, label: f.name }))}
                        size="sm"
                      />
                    </div>
                    {isSaving && (
                      <Loader2 size={12} className="animate-spin" style={{ color: 'var(--accent)' }} />
                    )}
                    {isSplit && !isSaving && (
                      <span
                        title="This campaign is pinned to a non-default facility"
                        style={{
                          fontSize: 9,
                          fontWeight: 700,
                          color: 'var(--accent)',
                          padding: '1px 5px',
                          border: '1px solid var(--accent)',
                          borderRadius: 999,
                        }}
                      >
                        SPLIT
                      </span>
                    )}
                  </div>
                </div>
              )
            })}
            {visibleCampaigns.length === 0 && (
              <div
                style={{
                  padding: 12,
                  textAlign: 'center',
                  color: 'var(--ink-mute)',
                  fontSize: 12,
                  fontStyle: 'italic',
                }}
              >
                No campaigns match "{filter}".
              </div>
            )}
          </div>
        </>
      )}
    </div>
  )
}

function campaignRowStyle(isHead: boolean): React.CSSProperties {
  return {
    display: 'grid',
    gridTemplateColumns: '2fr 0.7fr 1.6fr',
    gap: 10,
    padding: '8px 12px',
    alignItems: 'center',
    borderBottom: isHead ? '1px solid var(--hairline)' : '1px solid var(--hairline)',
    background: isHead ? 'var(--surface-2)' : 'transparent',
    fontSize: isHead ? 10 : 12,
    color: isHead ? 'var(--ink-mute)' : 'var(--ink)',
    textTransform: isHead ? 'uppercase' : undefined,
    letterSpacing: isHead ? '0.06em' : undefined,
    fontWeight: isHead ? 600 : undefined,
    fontFamily: isHead ? 'var(--f-mono)' : undefined,
  }
}

function CampaignStatusBadge({ status }: { status: string | null }) {
  const s = (status ?? '').toUpperCase()
  const isActive = s === 'ACTIVE' || s === 'ENABLED' || s === 'SERVING'
  const isPaused = s === 'PAUSED'
  const color = isActive
    ? 'var(--ok, #16a34a)'
    : isPaused
    ? 'var(--warn, #d97706)'
    : 'var(--ink-mute)'
  return (
    <span
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 4,
        fontSize: 10,
        color,
        fontFamily: 'var(--f-mono)',
        letterSpacing: '0.04em',
      }}
    >
      <span
        style={{
          width: 6,
          height: 6,
          borderRadius: '50%',
          background: color,
          flexShrink: 0,
        }}
      />
      {s || 'UNKNOWN'}
    </span>
  )
}

// ---------------------------------------------------------------------------
// Shared styles
// ---------------------------------------------------------------------------

function SplitBadge({
  derivedFacilityIds,
  facilityNameById,
}: {
  derivedFacilityIds: string[]
  facilityNameById: Map<string, string>
}) {
  const names = derivedFacilityIds
    .map((id) => facilityNameById.get(id))
    .filter((n): n is string => Boolean(n))
  const label =
    names.length === 0
      ? 'Split'
      : names.length === 1
      ? `Split → ${names[0]}`
      : `Split across ${names.length} facilities`
  const title = names.join(', ')
  return (
    <div
      title={title}
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 6,
        padding: '6px 10px',
        background: 'transparent',
        border: '1px solid var(--accent)',
        borderRadius: 'var(--r-md, 8px)',
        fontSize: 12,
        color: 'var(--accent)',
        fontWeight: 600,
      }}
    >
      <span
        style={{
          fontFamily: 'var(--f-mono)',
          fontSize: 9,
          letterSpacing: '0.08em',
          background: 'var(--accent)',
          color: 'var(--accent-ink, white)',
          padding: '1px 6px',
          borderRadius: 999,
        }}
      >
        SPLIT
      </span>
      <span
        style={{
          overflow: 'hidden',
          textOverflow: 'ellipsis',
          whiteSpace: 'nowrap',
          maxWidth: 220,
        }}
      >
        {label}
      </span>
    </div>
  )
}

function accountRowStyle(isHead: boolean): React.CSSProperties {
  return {
    display: 'grid',
    gridTemplateColumns: '1.6fr 1.3fr 0.7fr 1.6fr',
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



function recommendationChipStyle(): React.CSSProperties {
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

// ---------------------------------------------------------------------------
// Coverage row (extracted only to be reused by other section bodies later).
// ---------------------------------------------------------------------------

interface CoverageRowProps {
  mapped: number
  total: number
  unmapped: number
  noun: string
}

function CoverageRow({ mapped, total, unmapped, noun }: CoverageRowProps) {
  return (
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
        <strong style={{ color: 'var(--ink)' }}>{mapped}</strong> / {total} {noun} mapped
      </span>
      {unmapped > 0 && (
        <span style={{ color: 'var(--warn, var(--ink-soft))' }}>
          · <strong>{unmapped}</strong> unmapped
        </span>
      )}
    </div>
  )
}
