import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Loader2 } from 'lucide-react'
import {
  DndContext,
  KeyboardSensor,
  PointerSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
  type DragEndEvent,
} from '@dnd-kit/core'

import { PageBar } from '../SettingsShell'
import { Icon } from '../Icon'
import { RequireCapability } from '../../../components/auth/RequireCapability'
import { useToast } from '../../../components/ui/Toast'
import {
  saasApi,
  type FacilityCampaignOverrideCreate,
  type FacilityGoalMetric,
  type FacilityGoalPeriod,
  type FacilityGoalSummary,
  type TenantFacility,
} from '../../../services/saasApi'

const GOAL_METRICS: { value: FacilityGoalMetric; label: string }[] = [
  { value: 'cpl', label: 'CPL (lower is better)' },
  { value: 'spend_cap', label: 'Spend cap' },
  { value: 'leads_target', label: 'Leads target' },
  { value: 'admit_rate', label: 'Admit rate' },
  { value: 'conversion_rate', label: 'Conversion rate' },
]

const GOAL_PERIODS: FacilityGoalPeriod[] = ['weekly', 'monthly', 'quarterly']

/**
 * FacilitiesPage — Settings → Facilities admin.
 *
 * Epic 12 Phase 2b. Drives the tenant-tier `facilities` table via
 * `/saas/facilities/*` (see `app/routes/saas_facilities_api.py`).
 *
 * Sections:
 *   F.1 — Your Facilities. CRUD table: create / rename / promote
 *         default / archive. The default row is sticky-pinned at top.
 *   F.2 — Assign Accounts. A drag-drop board where ad accounts (Meta /
 *         Google) live in an unassigned pool and can be dropped on a
 *         facility card. This calls the backend `PATCH
 *         /accounts/{platform}/{account_id}` endpoint.
 *   F.3 — Shared Account Overrides. Lets an admin pin one campaign on
 *         a shared account to a single facility (the campaign-level
 *         override path consumed by FacilityResolver).
 *
 * Account data for F.2 is fetched from the existing connections
 * endpoint shape. Because the connection inventory lives in a separate
 * surface (`ConnectionsPage`), we render a derived "unassigned pool"
 * directly from `listTenantFacilities()` — accounts without a facility
 * are not enumerated server-side here. Callers can therefore manage
 * known accounts that already report into a facility; the
 * Connections page remains the source of truth for adding accounts.
 */
export function FacilitiesPage() {
  const toast = useToast()
  const [facilities, setFacilities] = useState<TenantFacility[]>([])
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState<string | null>(null)

  // F.1 — create form
  const [newName, setNewName] = useState('')
  const [newSlug, setNewSlug] = useState('')
  const [creating, setCreating] = useState(false)

  // F.3 — override modal state
  const [overrideOpen, setOverrideOpen] = useState(false)
  const [overrideForm, setOverrideForm] = useState<FacilityCampaignOverrideCreate>({
    facility_id: '',
    platform: 'meta',
    account_id: '',
    campaign_id: '',
    campaign_name: '',
  })
  const [overrideSubmitting, setOverrideSubmitting] = useState(false)

  // F.4 — per-facility goals (Phase 5.5)
  const [goalsByFacility, setGoalsByFacility] = useState<
    Record<string, Record<string, FacilityGoalSummary>>
  >({})

  const refresh = useCallback(async () => {
    setLoading(true)
    setErr(null)
    try {
      const [rows, goals] = await Promise.all([
        saasApi.listTenantFacilities(),
        saasApi.getCurrentFacilityGoals().catch(() => ({})),
      ])
      setFacilities(rows)
      setGoalsByFacility(goals as Record<string, Record<string, FacilityGoalSummary>>)
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Failed to load facilities')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  // Phase 4.7 — when arriving from an "unmapped campaign" notification,
  // ?open_override=<platform>:<account_id>:<campaign_id> auto-opens the
  // override modal pre-filled with the new campaign so the admin can map
  // it with one click.
  const [searchParams, setSearchParams] = useSearchParams()
  useEffect(() => {
    const raw = searchParams.get('open_override')
    if (!raw) return
    const parts = raw.split(':')
    if (parts.length < 3) return
    const [platform, account_id, ...campaignParts] = parts
    const campaign_id = campaignParts.join(':')
    if (!platform || !account_id || !campaign_id) return
    setOverrideForm((prev) => ({
      ...prev,
      platform: (platform === 'google' ? 'google' : 'meta') as 'google' | 'meta',
      account_id,
      campaign_id,
      campaign_name: prev.campaign_name || '',
    }))
    setOverrideOpen(true)
    // Strip the param so a remount or back-nav doesn't reopen the modal.
    const next = new URLSearchParams(searchParams)
    next.delete('open_override')
    setSearchParams(next, { replace: true })
  }, [searchParams, setSearchParams])

  const defaultFacility = useMemo(
    () => facilities.find((f) => f.is_default) ?? null,
    [facilities],
  )

  // -------------------------------------------------------------------------
  // CRUD handlers
  // -------------------------------------------------------------------------

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault()
    if (!newName.trim()) return
    setCreating(true)
    try {
      await saasApi.createTenantFacility({
        name: newName.trim(),
        slug: newSlug.trim() || undefined,
      })
      toast.success(`Created facility "${newName.trim()}"`)
      setNewName('')
      setNewSlug('')
      await refresh()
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
      await saasApi.updateTenantFacility(fac.id, { name: next.trim() })
      toast.success(`Renamed to "${next.trim()}"`)
      await refresh()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to rename facility')
    }
  }

  const handlePromoteDefault = async (fac: TenantFacility) => {
    if (fac.is_default) return
    try {
      await saasApi.updateTenantFacility(fac.id, { is_default: true })
      toast.success(`"${fac.name}" is now the default`)
      await refresh()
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
      await saasApi.archiveTenantFacility(fac.id)
      toast.success(`Archived "${fac.name}"`)
      await refresh()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to archive')
    }
  }

  // -------------------------------------------------------------------------
  // Drag-drop assignment (F.2)
  // -------------------------------------------------------------------------

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),
    useSensor(KeyboardSensor),
  )

  const handleDragEnd = async (event: DragEndEvent) => {
    const { active, over } = event
    if (!over) return
    // Drag payload IDs look like "meta:act_123" or "google:1234567890";
    // drop targets look like "facility:<uuid>" or "facility:unassigned".
    const draggedId = String(active.id)
    const dropId = String(over.id)
    const [platform, accountId] = draggedId.split(':', 2)
    if (!platform || !accountId) return
    if (!dropId.startsWith('facility:')) return
    const targetFacility = dropId.slice('facility:'.length)
    const facilityId = targetFacility === 'unassigned' ? null : targetFacility

    try {
      await saasApi.reassignAdAccountFacility(
        platform as 'meta' | 'google',
        accountId,
        facilityId,
      )
      toast.success(
        facilityId
          ? `Reassigned ${platform} account ${accountId}`
          : `Cleared facility from ${platform} account ${accountId}`,
      )
      await refresh()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to reassign account')
    }
  }

  // -------------------------------------------------------------------------
  // Campaign override modal (F.3)
  // -------------------------------------------------------------------------

  const openOverrideModal = () => {
    setOverrideForm({
      facility_id: defaultFacility?.id ?? facilities[0]?.id ?? '',
      platform: 'meta',
      account_id: '',
      campaign_id: '',
      campaign_name: '',
    })
    setOverrideOpen(true)
  }

  const handleOverrideSubmit = async (e: FormEvent) => {
    e.preventDefault()
    if (!overrideForm.facility_id || !overrideForm.account_id || !overrideForm.campaign_id) {
      toast.error('Facility, account, and campaign are required.')
      return
    }
    setOverrideSubmitting(true)
    try {
      await saasApi.createFacilityCampaignOverride({
        ...overrideForm,
        campaign_name: overrideForm.campaign_name || null,
      })
      toast.success('Override saved.')
      setOverrideOpen(false)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to save override')
    } finally {
      setOverrideSubmitting(false)
    }
  }

  // -------------------------------------------------------------------------
  // Render
  // -------------------------------------------------------------------------

  return (
    <RequireCapability
      capability="settings.org.edit"
      optimistic={false}
      fallback={
        <>
          <PageBar
            eyebrow="0F · Facilities"
            title="Manage Facilities"
            tag="Multi-facility organizations need an admin to manage routing."
          />
          <div className="card">
            <div className="card-head">
              <div className="card-icon"><Icon name="alert" size={20} /></div>
              <div className="card-titles">
                <div className="card-eyebrow">F.0 · Permission required</div>
                <h3 className="card-title">Admin or owner only</h3>
                <p className="card-sub">
                  Facility management is restricted to organization admins. Ask an admin
                  to add your account to a facility role.
                </p>
              </div>
            </div>
          </div>
        </>
      }
    >
      <PageBar
        eyebrow="0F · Facilities"
        title="Manage Facilities"
        tag="Create facilities, assign ad accounts, and split shared campaigns."
        right={
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={openOverrideModal}
            disabled={facilities.length === 0}
          >
            <Icon name="shuffle" size={14} /> Shared account override
          </button>
        }
      />

      {err && (
        <div className="msg error" role="alert">
          <Icon name="alert" size={14} /> {err}
        </div>
      )}

      {/* F.1 — Your Facilities */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon"><Icon name="cog" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">F.1 · Roster</div>
            <h3 className="card-title">Your Facilities</h3>
            <p className="card-sub">
              Each facility owns its leads, accounts, and team. The default
              facility anchors new inserts.
            </p>
          </div>
          <div className="card-aside">
            <span className="badge badge-mute">
              {facilities.length} total
            </span>
          </div>
        </div>

        {loading ? (
          <div style={{ display: 'flex', justifyContent: 'center', padding: 32 }}>
            <Loader2 className="animate-spin" />
          </div>
        ) : (
          <div className="facility-table" role="table" aria-label="Facilities">
            <div
              className="facility-row facility-row-head"
              role="row"
              style={facilityRowStyle(true)}
            >
              <div role="columnheader">Name</div>
              <div role="columnheader">Slug</div>
              <div role="columnheader" style={{ textAlign: 'right' }}>Users</div>
              <div role="columnheader" style={{ textAlign: 'right' }}>Accounts</div>
              <div role="columnheader">State</div>
              <div role="columnheader" style={{ textAlign: 'right' }}>Actions</div>
            </div>

            {facilities.length === 0 ? (
              <div style={{ padding: 24, color: 'var(--ink-mute)', fontSize: 13, fontStyle: 'italic', textAlign: 'center' }}>
                No facilities yet — create one below.
              </div>
            ) : (
              facilities.map((fac) => (
                <div
                  key={fac.id}
                  className="facility-row"
                  role="row"
                  style={facilityRowStyle(false)}
                >
                  <div role="cell">
                    <div style={{ fontWeight: 600, color: 'var(--ink)' }}>{fac.name}</div>
                    {!fac.is_active && (
                      <div style={{ fontSize: 11, color: 'var(--ink-mute)', fontStyle: 'italic' }}>
                        Archived
                      </div>
                    )}
                  </div>
                  <div role="cell" style={{ fontFamily: 'var(--f-mono)', fontSize: 12, color: 'var(--ink-mute)' }}>
                    {fac.slug}
                  </div>
                  <div role="cell" style={{ textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>
                    {fac.user_count}
                  </div>
                  <div role="cell" style={{ textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>
                    {fac.google_account_count + fac.meta_account_count}
                  </div>
                  <div role="cell">
                    {fac.is_default ? (
                      <span className="badge badge-ok"><span className="dot" />Default</span>
                    ) : fac.is_active ? (
                      <span className="badge badge-mute">Active</span>
                    ) : (
                      <span className="badge badge-mute" style={{ opacity: 0.6 }}>Archived</span>
                    )}
                  </div>
                  <div role="cell" style={{ display: 'flex', gap: 6, justifyContent: 'flex-end' }}>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      onClick={() => handleRename(fac)}
                    >
                      Rename
                    </button>
                    {!fac.is_default && fac.is_active && (
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        onClick={() => handlePromoteDefault(fac)}
                      >
                        Set default
                      </button>
                    )}
                    {!fac.is_default && (
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        style={{ color: 'var(--negative, #c44)' }}
                        onClick={() => handleArchive(fac)}
                        disabled={!fac.is_active}
                      >
                        Archive
                      </button>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        )}

        <form onSubmit={handleCreate} style={{ display: 'flex', gap: 8, marginTop: 16, flexWrap: 'wrap' }}>
          <input
            className="input"
            type="text"
            placeholder="Facility name"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            maxLength={255}
            required
            disabled={creating}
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
          <button type="submit" className="btn btn-primary btn-sm" disabled={creating || !newName.trim()}>
            {creating ? <><Loader2 size={14} className="animate-spin" /> Creating…</> : '+ Add facility'}
          </button>
        </form>
      </div>

      {/* F.2 — Assign Accounts (drag-drop scaffolding) */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon"><Icon name="link" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">F.2 · Assignments</div>
            <h3 className="card-title">Ad accounts → Facility</h3>
            <p className="card-sub">
              Drag an ad account card onto a facility to bind it.
              Accounts that haven't been onboarded yet appear on the Connections page.
            </p>
          </div>
        </div>

        <DndContext sensors={sensors} onDragEnd={handleDragEnd}>
          <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 2fr)', gap: 16 }}>
            {/* Unassigned pool — empty in the MVP. The drag layer is wired
                so when accounts surface in this column from a future iteration
                they're already droppable onto the facility cards. */}
            <DropZone
              droppableId="facility:unassigned"
              title="Unassigned"
              hint="Accounts not yet bound to a facility."
            />
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: 12 }}>
              {facilities
                .filter((f) => f.is_active)
                .map((fac) => (
                  <FacilityDropCard key={fac.id} facility={fac} />
                ))}
            </div>
          </div>
        </DndContext>
      </div>

      {/* F.3 — Shared Account Overrides (modal trigger lives in PageBar right slot) */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon warm"><Icon name="shuffle" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">F.3 · Shared accounts</div>
            <h3 className="card-title">Campaign-level overrides</h3>
            <p className="card-sub">
              When one Meta or Google account runs campaigns for multiple
              facilities, pin specific campaigns to a facility here. Reads
              hitting that campaign route to the override instead of the
              account-level default.
            </p>
          </div>
        </div>
        <div style={{ padding: 16, color: 'var(--ink-mute)', fontSize: 13 }}>
          Use the <strong>Shared account override</strong> button in the page
          header to add a new override.
        </div>
      </div>

      {/* F.4 — Per-facility goals (Epic 12 Phase 5.5) */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon ok"><Icon name="target" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">F.4 · Goals</div>
            <h3 className="card-title">Per-facility targets</h3>
            <p className="card-sub">
              Set a target for each metric per facility. Targets appear on
              the benchmark dashboard and the analyst uses them when
              answering "are we on track?" questions.
            </p>
          </div>
        </div>
        <div style={{ padding: 16, display: 'grid', gap: 12 }}>
          {facilities.map((f) => (
            <FacilityGoalsRow
              key={f.id}
              facility={f}
              current={goalsByFacility[f.id] ?? {}}
              onChanged={() => void refresh()}
            />
          ))}
        </div>
      </div>

      {/* Modal */}
      {overrideOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="override-dialog-title"
          style={modalBackdropStyle}
          onClick={(e) => {
            if (e.target === e.currentTarget) setOverrideOpen(false)
          }}
        >
          <div style={modalCardStyle}>
            <header style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
              <h3 id="override-dialog-title" style={{ margin: 0, fontSize: 16, fontWeight: 600 }}>
                Add shared-account override
              </h3>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                aria-label="Close"
                onClick={() => setOverrideOpen(false)}
              >
                ×
              </button>
            </header>
            <form onSubmit={handleOverrideSubmit} style={{ display: 'grid', gap: 12 }}>
              <label style={fieldLabelStyle}>
                <span>Facility</span>
                <select
                  className="input"
                  value={overrideForm.facility_id}
                  onChange={(e) =>
                    setOverrideForm((s) => ({ ...s, facility_id: e.target.value }))
                  }
                  required
                >
                  <option value="" disabled>Select facility…</option>
                  {facilities
                    .filter((f) => f.is_active)
                    .map((f) => (
                      <option key={f.id} value={f.id}>{f.name}</option>
                    ))}
                </select>
              </label>
              <label style={fieldLabelStyle}>
                <span>Platform</span>
                <select
                  className="input"
                  value={overrideForm.platform}
                  onChange={(e) =>
                    setOverrideForm((s) => ({ ...s, platform: e.target.value as 'meta' | 'google' }))
                  }
                >
                  <option value="meta">Meta</option>
                  <option value="google">Google</option>
                </select>
              </label>
              <label style={fieldLabelStyle}>
                <span>Account ID</span>
                <input
                  className="input"
                  type="text"
                  value={overrideForm.account_id}
                  onChange={(e) =>
                    setOverrideForm((s) => ({ ...s, account_id: e.target.value }))
                  }
                  placeholder={overrideForm.platform === 'meta' ? 'act_1234567890' : '1234567890'}
                  required
                />
              </label>
              <label style={fieldLabelStyle}>
                <span>Campaign ID</span>
                <input
                  className="input"
                  type="text"
                  value={overrideForm.campaign_id}
                  onChange={(e) =>
                    setOverrideForm((s) => ({ ...s, campaign_id: e.target.value }))
                  }
                  required
                />
              </label>
              <label style={fieldLabelStyle}>
                <span>Campaign name (optional)</span>
                <input
                  className="input"
                  type="text"
                  value={overrideForm.campaign_name ?? ''}
                  onChange={(e) =>
                    setOverrideForm((s) => ({ ...s, campaign_name: e.target.value }))
                  }
                />
              </label>
              <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', marginTop: 8 }}>
                <button
                  type="button"
                  className="btn btn-ghost"
                  onClick={() => setOverrideOpen(false)}
                  disabled={overrideSubmitting}
                >
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={overrideSubmitting}>
                  {overrideSubmitting ? <><Loader2 size={14} className="animate-spin" /> Saving…</> : 'Save override'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </RequireCapability>
  )
}

// ---------------------------------------------------------------------------
// Drop-zone helpers
// ---------------------------------------------------------------------------

function FacilityDropCard({ facility }: { facility: TenantFacility }) {
  const { isOver, setNodeRef } = useDroppable({ id: `facility:${facility.id}` })
  return (
    <div
      ref={setNodeRef}
      style={{
        border: `1px dashed ${isOver ? 'var(--accent)' : 'var(--hairline)'}`,
        background: isOver ? 'color-mix(in srgb, var(--accent) 8%, transparent)' : 'var(--surface)',
        borderRadius: 'var(--r-md)',
        padding: 12,
        transition: 'background 120ms, border-color 120ms',
      }}
    >
      <div style={{ fontWeight: 600, color: 'var(--ink)', fontSize: 13 }}>{facility.name}</div>
      <div style={{ fontFamily: 'var(--f-mono)', fontSize: 11, color: 'var(--ink-mute)', marginTop: 2 }}>
        {facility.slug}
      </div>
      <div style={{ marginTop: 8, fontSize: 11, color: 'var(--ink-mute)' }}>
        {facility.google_account_count + facility.meta_account_count} accounts ·{' '}
        {facility.user_count} users
      </div>
    </div>
  )
}

function DropZone({
  droppableId,
  title,
  hint,
}: {
  droppableId: string
  title: string
  hint: string
}) {
  const { isOver, setNodeRef } = useDroppable({ id: droppableId })
  return (
    <div
      ref={setNodeRef}
      style={{
        border: `1px dashed ${isOver ? 'var(--accent)' : 'var(--hairline)'}`,
        background: isOver ? 'color-mix(in srgb, var(--accent) 8%, transparent)' : 'transparent',
        borderRadius: 'var(--r-md)',
        padding: 16,
        minHeight: 200,
        transition: 'background 120ms, border-color 120ms',
      }}
    >
      <div style={{ fontWeight: 600, fontSize: 12, textTransform: 'uppercase', letterSpacing: '0.06em', color: 'var(--ink-mute)' }}>
        {title}
      </div>
      <div style={{ fontSize: 12, color: 'var(--ink-mute)', marginTop: 4 }}>{hint}</div>
    </div>
  )
}

// Reusable draggable account card — exported for tests / future surface.
export function DraggableAccountCard({
  platform,
  accountId,
  label,
}: {
  platform: 'meta' | 'google'
  accountId: string
  label: string
}) {
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({
    id: `${platform}:${accountId}`,
  })
  return (
    <div
      ref={setNodeRef}
      {...attributes}
      {...listeners}
      style={{
        border: '1px solid var(--hairline)',
        background: 'var(--surface)',
        borderRadius: 'var(--r-md)',
        padding: 10,
        cursor: 'grab',
        opacity: isDragging ? 0.5 : 1,
      }}
    >
      <div style={{ fontWeight: 600, fontSize: 13 }}>{label}</div>
      <div style={{ fontFamily: 'var(--f-mono)', fontSize: 11, color: 'var(--ink-mute)' }}>
        {platform} · {accountId}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// F.4 — per-facility goals row (Epic 12 Phase 5.5)
// ---------------------------------------------------------------------------

function FacilityGoalsRow({
  facility,
  current,
  onChanged,
}: {
  facility: TenantFacility
  current: Record<string, FacilityGoalSummary>
  onChanged: () => void
}) {
  const { showToast } = useToast()
  const [open, setOpen] = useState(false)
  const [draftMetric, setDraftMetric] = useState<FacilityGoalMetric>('cpl')
  const [draftValue, setDraftValue] = useState('')
  const [draftPeriod, setDraftPeriod] = useState<FacilityGoalPeriod>('monthly')
  const [saving, setSaving] = useState(false)

  const existingMetrics = Object.keys(current)

  const handleSave = async () => {
    const v = parseFloat(draftValue)
    if (!Number.isFinite(v) || v < 0) {
      showToast('Enter a non-negative target value', { type: 'error' })
      return
    }
    setSaving(true)
    try {
      await saasApi.createFacilityGoal(facility.id, {
        metric: draftMetric,
        target_value: v,
        period: draftPeriod,
      })
      showToast(`Goal set for ${facility.name}`, { type: 'success' })
      setDraftValue('')
      setOpen(false)
      onChanged()
    } catch (e) {
      showToast(
        e instanceof Error ? e.message : 'Failed to save goal',
        { type: 'error' },
      )
    } finally {
      setSaving(false)
    }
  }

  const handleClear = async (metric: string) => {
    const summary = current[metric]
    if (!summary) return
    if (!window.confirm(`Clear ${metric} goal for ${facility.name}?`)) return
    try {
      await saasApi.deleteFacilityGoal(facility.id, summary.goal_id)
      showToast('Goal cleared', { type: 'success' })
      onChanged()
    } catch (e) {
      showToast(
        e instanceof Error ? e.message : 'Failed to clear goal',
        { type: 'error' },
      )
    }
  }

  return (
    <div
      style={{
        border: '1px solid var(--hairline)',
        background: 'var(--surface)',
        borderRadius: 'var(--r-md)',
        padding: 12,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <div style={{ fontWeight: 600, fontSize: 13 }}>
          {facility.name}
          {facility.is_default && (
            <span style={{ marginLeft: 8, fontSize: 11, color: 'var(--ink-mute)' }}>
              · default
            </span>
          )}
        </div>
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          onClick={() => setOpen((o) => !o)}
        >
          {open ? 'Cancel' : '+ Set goal'}
        </button>
      </div>

      {/* Current goals */}
      {existingMetrics.length > 0 && (
        <div style={{ marginTop: 10, display: 'grid', gap: 6 }}>
          {existingMetrics.map((metric) => {
            const summary = current[metric]
            return (
              <div
                key={metric}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  fontSize: 12,
                  color: 'var(--ink-mute)',
                  padding: '4px 8px',
                  background: 'var(--surface-2)',
                  borderRadius: 'var(--r-sm)',
                }}
              >
                <span>
                  <strong style={{ color: 'var(--ink)' }}>{metric}</strong>: target{' '}
                  {summary.target_value} per {summary.period}
                </span>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => void handleClear(metric)}
                  style={{ color: 'var(--danger)' }}
                >
                  Clear
                </button>
              </div>
            )
          })}
        </div>
      )}

      {open && (
        <div
          style={{
            marginTop: 12,
            padding: 10,
            border: '1px solid var(--accent-line)',
            borderRadius: 'var(--r-sm)',
            display: 'grid',
            gap: 8,
          }}
        >
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 8 }}>
            <select
              className="input input-sm"
              value={draftMetric}
              onChange={(e) => setDraftMetric(e.target.value as FacilityGoalMetric)}
            >
              {GOAL_METRICS.map((m) => (
                <option key={m.value} value={m.value}>
                  {m.label}
                </option>
              ))}
            </select>
            <input
              className="input input-sm"
              type="number"
              step="0.01"
              min="0"
              placeholder="Target value"
              value={draftValue}
              onChange={(e) => setDraftValue(e.target.value)}
            />
            <select
              className="input input-sm"
              value={draftPeriod}
              onChange={(e) => setDraftPeriod(e.target.value as FacilityGoalPeriod)}
            >
              {GOAL_PERIODS.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => void handleSave()}
              disabled={saving}
            >
              {saving ? 'Saving…' : 'Save goal'}
            </button>
          </div>
          {existingMetrics.includes(draftMetric) && (
            <div style={{ fontSize: 11, color: 'var(--warn)' }}>
              Note: Saving will replace the current goal for this metric.
              The old target will be archived in history.
            </div>
          )}
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Inline style helpers (kept terse — settings-redesign.css doesn't ship a
// `.facility-*` selector set yet; styling stays scoped to this page)
// ---------------------------------------------------------------------------

function facilityRowStyle(isHead: boolean): React.CSSProperties {
  return {
    display: 'grid',
    gridTemplateColumns: '1.4fr 1fr 0.6fr 0.7fr 0.8fr 1.2fr',
    gap: 12,
    padding: '10px 12px',
    borderBottom: '1px solid var(--hairline)',
    alignItems: 'center',
    fontSize: 13,
    color: isHead ? 'var(--ink-mute)' : 'var(--ink)',
    textTransform: isHead ? 'uppercase' : undefined,
    fontWeight: isHead ? 600 : undefined,
    letterSpacing: isHead ? '0.04em' : undefined,
  }
}

const modalBackdropStyle: React.CSSProperties = {
  position: 'fixed',
  inset: 0,
  background: 'rgba(0,0,0,0.4)',
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
  zIndex: 1000,
  padding: 16,
}

const modalCardStyle: React.CSSProperties = {
  background: 'var(--surface)',
  border: '1px solid var(--hairline)',
  borderRadius: 'var(--r-lg)',
  padding: 20,
  maxWidth: 480,
  width: '100%',
  boxShadow: '0 12px 32px rgba(0,0,0,0.2)',
}

const fieldLabelStyle: React.CSSProperties = {
  display: 'grid',
  gap: 4,
  fontSize: 12,
  fontWeight: 500,
  color: 'var(--ink)',
}
