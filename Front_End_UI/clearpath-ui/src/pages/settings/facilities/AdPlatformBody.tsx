import { useMemo, useState, type FormEvent } from 'react'
import { Loader2 } from 'lucide-react'
import { Icon } from '../Icon'
import { useToast } from '../../../components/ui/Toast'
import type {
  GoogleAccountInventory,
  MetaAccountInventory,
} from '../../../services/saasApi'
import type { UseFacilitiesMappingDataResult } from './useFacilitiesMappingData'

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
  const { facilities, inventory, recommendations, campaignOverrides } = data

  // Normalize accounts across platforms into a common row shape.
  type Row = {
    accountId: string
    accountName: string | null
    facilityId: string | null
    isActive: boolean
  }

  const rows: Row[] = useMemo(() => {
    if (!inventory) return []
    if (platform === 'google') {
      return inventory.google_accounts.map((a: GoogleAccountInventory) => ({
        accountId: a.customer_id,
        accountName: a.customer_name,
        facilityId: a.facility_id,
        isActive: a.is_active,
      }))
    }
    return inventory.meta_accounts.map((a: MetaAccountInventory) => ({
      accountId: a.account_id,
      accountName: a.account_name,
      facilityId: a.facility_id,
      isActive: a.is_active,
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
              const ownOverrides = campaignOverrides.filter(
                (o) => o.platform === platform && o.account_id === r.accountId,
              )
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
                      <select
                        value={r.facilityId ?? ''}
                        disabled={isSaving}
                        onChange={(e) =>
                          void handleAssign(r.accountId, r.accountName, e.target.value)
                        }
                        aria-label={`Facility for ${r.accountName ?? r.accountId}`}
                        style={facilitySelectStyle()}
                      >
                        <option value="">Unmapped</option>
                        {activeFacilities.map((f) => (
                          <option key={f.id} value={f.id}>
                            {f.name}
                          </option>
                        ))}
                      </select>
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
                        <span style={{ fontSize: 11, marginLeft: 4 }}>
                          {ownOverrides.length > 0
                            ? `${ownOverrides.length} split${ownOverrides.length === 1 ? '' : 's'}`
                            : 'Split'}
                        </span>
                      </button>
                    </div>
                    <div role="cell">
                      {isSaving ? (
                        <Loader2 size={13} className="animate-spin" style={{ color: 'var(--accent)' }} />
                      ) : rec && !isMappedToRec ? (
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
                      overrides={ownOverrides}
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
// ---------------------------------------------------------------------------

interface CampaignOverridePanelProps {
  data: UseFacilitiesMappingDataResult
  platform: 'google' | 'meta'
  accountId: string
  accountName: string | null
  overrides: UseFacilitiesMappingDataResult['campaignOverrides']
  activeFacilities: UseFacilitiesMappingDataResult['facilities']
  facilityNameById: Map<string, string>
}

function CampaignOverridePanel({
  data,
  platform,
  accountId,
  overrides,
  activeFacilities,
  facilityNameById,
}: CampaignOverridePanelProps) {
  const toast = useToast()
  const [showForm, setShowForm] = useState(false)
  const [campaignId, setCampaignId] = useState('')
  const [campaignName, setCampaignName] = useState('')
  const [facilityId, setFacilityId] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [deletingId, setDeletingId] = useState<string | null>(null)

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    if (!campaignId.trim() || !facilityId) return
    setSubmitting(true)
    try {
      await data.createCampaignOverride({
        facility_id: facilityId,
        platform,
        account_id: accountId,
        campaign_id: campaignId.trim(),
        campaign_name: campaignName.trim() || null,
      })
      toast.success('Override created')
      setCampaignId('')
      setCampaignName('')
      setFacilityId('')
      setShowForm(false)
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to create override')
    } finally {
      setSubmitting(false)
    }
  }

  const handleDelete = async (overrideId: string) => {
    setDeletingId(overrideId)
    try {
      await data.deleteCampaignOverride(overrideId)
      toast.success('Override removed')
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to delete override')
    } finally {
      setDeletingId(null)
    }
  }

  return (
    <div
      style={{
        background: 'var(--surface-2)',
        borderTop: '1px solid var(--hairline)',
        borderBottom: '1px solid var(--hairline)',
        padding: '12px 16px 12px 32px',
      }}
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          marginBottom: 8,
        }}
      >
        <div
          style={{
            fontFamily: 'var(--f-mono)',
            fontSize: 11,
            letterSpacing: '0.14em',
            textTransform: 'uppercase',
            color: 'var(--ink-mute)',
          }}
        >
          Campaign overrides
        </div>
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          onClick={() => setShowForm((s) => !s)}
        >
          <Icon name={showForm ? 'x' : 'plus'} size={12} />
          {showForm ? 'Cancel' : 'Add override'}
        </button>
      </div>

      {overrides.length === 0 && !showForm && (
        <div style={{ color: 'var(--ink-soft)', fontSize: 12, fontStyle: 'italic' }}>
          No campaign-level overrides for this account. Click <strong>+ Add override</strong> to pin
          a specific campaign ID to a facility — useful when one account serves multiple facilities.
        </div>
      )}

      {showForm && (
        <form
          onSubmit={handleSubmit}
          style={{
            display: 'flex',
            gap: 6,
            flexWrap: 'wrap',
            padding: 8,
            background: 'var(--surface-1, var(--surface-2))',
            border: '1px solid var(--hairline)',
            borderRadius: 'var(--r-md)',
            marginBottom: overrides.length > 0 ? 8 : 0,
          }}
        >
          <input
            type="text"
            placeholder="Campaign ID"
            value={campaignId}
            onChange={(e) => setCampaignId(e.target.value)}
            disabled={submitting}
            required
            style={{
              ...textInputStyle(),
              flex: 1,
              minWidth: 140,
              fontFamily: 'var(--f-mono)',
            }}
          />
          <input
            type="text"
            placeholder="Campaign name (optional)"
            value={campaignName}
            onChange={(e) => setCampaignName(e.target.value)}
            disabled={submitting}
            style={{ ...textInputStyle(), flex: 1.5, minWidth: 160 }}
          />
          <select
            value={facilityId}
            onChange={(e) => setFacilityId(e.target.value)}
            disabled={submitting}
            required
            style={{ ...facilitySelectStyle(), minWidth: 140 }}
          >
            <option value="">Pick facility…</option>
            {activeFacilities.map((f) => (
              <option key={f.id} value={f.id}>
                {f.name}
              </option>
            ))}
          </select>
          <button
            type="submit"
            className="btn btn-primary btn-sm"
            disabled={submitting || !campaignId.trim() || !facilityId}
          >
            {submitting ? <Loader2 size={12} className="animate-spin" /> : <Icon name="plus" size={12} />}
            Add
          </button>
        </form>
      )}

      {overrides.length > 0 && (
        <div style={{ display: 'grid', gap: 4 }}>
          {overrides.map((o) => (
            <div
              key={o.id}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 10,
                padding: '6px 10px',
                background: 'var(--surface-1, transparent)',
                border: '1px solid var(--hairline)',
                borderRadius: 'var(--r-sm)',
                fontSize: 12,
              }}
            >
              <span style={{ color: 'var(--ink)', fontWeight: 500 }}>
                {o.campaign_name ?? <em style={{ color: 'var(--ink-mute)' }}>unnamed</em>}
              </span>
              <span style={{ fontFamily: 'var(--f-mono)', fontSize: 11, color: 'var(--ink-mute)' }}>
                {o.campaign_id}
              </span>
              <span style={{ flex: 1, color: 'var(--ink-mute)' }}>→</span>
              <span style={{ color: 'var(--accent)', fontWeight: 600 }}>
                {facilityNameById.get(o.facility_id) ?? 'Unknown facility'}
              </span>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => void handleDelete(o.id)}
                disabled={deletingId === o.id}
                aria-label="Delete override"
                style={{ padding: 2, color: 'var(--danger, #c44)' }}
              >
                {deletingId === o.id ? (
                  <Loader2 size={12} className="animate-spin" />
                ) : (
                  <Icon name="x" size={12} />
                )}
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Shared styles
// ---------------------------------------------------------------------------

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

function facilitySelectStyle(): React.CSSProperties {
  return {
    width: '100%',
    background: 'var(--surface-2)',
    border: '1px solid var(--hairline)',
    borderRadius: 'var(--r-md)',
    color: 'var(--ink)',
    fontSize: 13,
    padding: '6px 8px',
    outline: 'none',
  }
}

function textInputStyle(): React.CSSProperties {
  return {
    background: 'var(--surface-2)',
    border: '1px solid var(--hairline)',
    borderRadius: 'var(--r-md)',
    color: 'var(--ink)',
    fontSize: 13,
    padding: '6px 10px',
    outline: 'none',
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
