import { useMemo, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { PageBar } from '../SettingsShell'
import { Icon, type IconName } from '../Icon'
import { SetupGate } from '../SetupGate'
import { SetupIntro } from '../SetupIntro'
import { useConnectionStatus, type ConnectablePlatform } from '../useConnectionStatus'
import { RequireCapability } from '../../../components/auth/RequireCapability'
import { useFacilitiesMappingData } from '../facilities/useFacilitiesMappingData'
import { FacilitiesBody } from '../facilities/FacilitiesBody'
import { AdPlatformBody } from '../facilities/AdPlatformBody'
import { MetaPagesBody } from '../facilities/MetaPagesBody'
import { GA4Body } from '../facilities/GA4Body'
import { CTMBody } from '../facilities/CTMBody'
import { SFSourcesBody } from '../facilities/SFSourcesBody'

/**
 * Settings → Facilities (Epic 12 Phase 8a).
 *
 * Studio shell mirroring SalesforceMappingPage. Seven sections handle the full
 * inventory-to-facility mapping graph. Section 01 (Facilities) is implemented;
 * Sections 02-07 ship as stubs and gain real bodies in Chunk B.
 */

type FacilitiesSectionId =
  | 'facilities'
  | 'google'
  | 'meta'
  | 'meta-pages'
  | 'ga4'
  | 'ctm'
  | 'sf-sources'

interface SectionDef {
  id: FacilitiesSectionId
  num: string
  icon: IconName
  iconKind: '' | 'rose' | 'warm'
  name: string
  eyebrow: string
  sub: string
}

const SECTIONS: SectionDef[] = [
  {
    id: 'facilities',
    num: '01',
    icon: 'briefcase',
    iconKind: '',
    name: 'Facilities',
    eyebrow: 'Locations',
    sub: 'Create and manage the facilities inside your organization. The default facility receives any data that has no explicit facility mapping.',
  },
  {
    id: 'google',
    num: '02',
    icon: 'megaphone',
    iconKind: 'warm',
    name: 'Google Ads',
    eyebrow: 'Ad inventory',
    sub: 'Map Google Ads accounts to facilities. For accounts shared across multiple facilities, use campaign-level overrides.',
  },
  {
    id: 'meta',
    num: '03',
    icon: 'megaphone',
    iconKind: 'rose',
    name: 'Meta Ads',
    eyebrow: 'Ad inventory',
    sub: 'Map Meta (Facebook + Instagram) ad accounts to facilities. Supports campaign-level overrides for shared accounts.',
  },
  {
    id: 'meta-pages',
    num: '03b',
    icon: 'funnel',
    iconKind: 'rose',
    name: 'Meta Pages',
    eyebrow: 'Lead source',
    sub: 'Map Facebook pages to facilities. One page = one facility, usually. Meta lead attribution flows page → facility; ad accounts linked to a page inherit the mapping automatically.',
  },
  {
    id: 'ga4',
    num: '04',
    icon: 'activity',
    iconKind: '',
    name: 'Google Analytics',
    eyebrow: 'Web analytics',
    sub: 'Map GA4 properties to facilities. One property per facility is typical.',
  },
  {
    id: 'ctm',
    num: '05',
    icon: 'link',
    iconKind: 'warm',
    name: 'Call Tracking (CTM)',
    eyebrow: 'Call attribution',
    sub: 'Map CallTrackingMetrics tracking numbers to facilities. Each number attributes incoming calls to one facility.',
  },
  {
    id: 'sf-sources',
    num: '06',
    icon: 'tag',
    iconKind: 'rose',
    name: 'Salesforce Sources',
    eyebrow: 'Lead attribution',
    sub: 'Map Salesforce lead source values to facilities. Optional secondary filter for sources that need splitting.',
  },
  // User Access tab removed (Epic 12 Phase 8b). Role + facility scope
  // are now managed in one place on the Team settings page via the
  // Manage Member modal.
]

/**
 * Platform section → the connection it depends on. Facilities is never fully
 * gated (a single-platform org still uses it), but each platform section is
 * only useful once that platform is connected — so we surface a per-section
 * hint rather than a page-level block. Sections with no entry (Facilities,
 * Salesforce Sources) are always available.
 */
const SECTION_CONNECTION: Partial<Record<FacilitiesSectionId, ConnectablePlatform>> = {
  google: 'google_ads',
  meta: 'meta_ads',
  'meta-pages': 'meta_ads',
  ga4: 'ga4',
  ctm: 'ctm',
}

/** Plain-language "about this area" panel for Facilities. */
const FacilitiesIntro = () => (
  <SetupIntro
    area="facilities"
    title="What are Facilities?"
    what={
      <>
        If your organization runs more than one location, this is where you tell Clarion which ad
        accounts, phone numbers, and lead sources belong to which location — so each one gets its
        own clean view of spend and results instead of everything piling into one bucket.
      </>
    }
    why="It lets you compare locations side by side and see how each one is really performing, rather than one blended number that hides the differences."
    ifSkipped="Everything is reported together under your default facility. Totals stay correct — you just can't break results out by location."
    whoNeeds="Only organizations with more than one location. Single-location orgs can skip this entirely."
  />
)

const FACILITIES_EYEBROW = 'Data Setup · Facilities'
const FACILITIES_TAG =
  'Split your organization across locations and route each account, property, and lead source to the ' +
  'right one. Single-location orgs can leave everything on the default facility — add facilities only ' +
  'if you operate more than one.'

type SectionStatus = 'complete' | 'partial' | 'empty'

function statusToRail(status: SectionStatus): 'ok' | 'warn' | 'na' {
  if (status === 'complete') return 'ok'
  if (status === 'partial') return 'warn'
  return 'warn'
}

function statusToBadge(
  status: SectionStatus,
): { kind: 'ok' | 'warn' | 'mute'; label: string; icon: IconName } {
  if (status === 'complete') return { kind: 'ok', label: 'Complete', icon: 'check' }
  if (status === 'partial') return { kind: 'warn', label: 'Incomplete', icon: 'alert' }
  return { kind: 'mute', label: 'Not configured', icon: 'info' }
}

interface FacilitiesPageProps {
  /** Jump to the Connections area — used by per-section dependency hints. */
  onGoToConnections?: () => void
}

export function FacilitiesPage({ onGoToConnections }: FacilitiesPageProps) {
  const data = useFacilitiesMappingData()
  const conn = useConnectionStatus()
  const [activeId, setActiveId] = useState<FacilitiesSectionId>('facilities')

  // ---------------------------------------------------------------------------
  // Per-section status + progress derivation
  // ---------------------------------------------------------------------------

  const { statusMap, progressMap } = useMemo(() => {
    const inv = data.inventory
    const facilityCount = data.facilities.length

    // Each ad-platform / inventory section uses "active items with non-null facility_id"
    // over total active items.
    const tally = <T extends { facility_id: string | null; is_active?: boolean; override_id?: string | null }>(
      rows: T[] | undefined,
      activeFilter = true,
    ): { done: number; total: number } => {
      if (!rows) return { done: 0, total: 0 }
      const considered = activeFilter
        ? rows.filter((r) => r.is_active !== false)
        : rows
      const total = considered.length
      const done = considered.filter(
        (r) => r.facility_id != null || ('override_id' in r && r.override_id != null),
      ).length
      return { done, total }
    }

    const google = tally(inv?.google_accounts)
    const meta = tally(inv?.meta_accounts)
    const metaPages = tally(inv?.meta_pages)
    const ga4 = tally(inv?.ga4_properties)
    const ctm = tally(inv?.ctm_tracking_numbers)
    // SF lead sources don't have is_active, and "done" means override_id is present.
    const sf = (() => {
      const rows = inv?.salesforce_lead_sources ?? []
      const total = rows.length
      const done = rows.filter((r) => r.override_id != null).length
      return { done, total }
    })()

    const fromCoverage = (p: { done: number; total: number }): SectionStatus => {
      if (p.total === 0) return 'empty'
      if (p.done >= p.total) return 'complete'
      if (p.done > 0) return 'partial'
      return 'empty'
    }

    const statusMap: Record<FacilitiesSectionId, SectionStatus> = {
      facilities: facilityCount >= 1 ? 'complete' : 'empty',
      google: fromCoverage(google),
      meta: fromCoverage(meta),
      'meta-pages': fromCoverage(metaPages),
      ga4: fromCoverage(ga4),
      ctm: fromCoverage(ctm),
      'sf-sources': fromCoverage(sf),
    }
    const progressMap: Record<FacilitiesSectionId, { done: number; total: number }> = {
      facilities: { done: facilityCount, total: Math.max(1, facilityCount) },
      google,
      meta,
      'meta-pages': metaPages,
      ga4,
      ctm,
      'sf-sources': sf,
    }
    return { statusMap, progressMap }
  }, [data.facilities, data.inventory])

  // Overall mapping coverage across the five inventory sections only.
  const inventorySections: FacilitiesSectionId[] = ['google', 'meta', 'meta-pages', 'ga4', 'ctm', 'sf-sources']
  const totalItems = inventorySections.reduce((a, id) => a + progressMap[id].total, 0)
  const mappedItems = inventorySections.reduce((a, id) => a + progressMap[id].done, 0)
  const completePct = totalItems > 0 ? Math.round((mappedItems / totalItems) * 100) : 0
  const completeCount = SECTIONS.filter((s) => statusMap[s.id] === 'complete').length
  const unmappedTotal = totalItems - mappedItems

  // Active section context
  const active = SECTIONS.find((s) => s.id === activeId)!
  const activeIdx = SECTIONS.findIndex((s) => s.id === activeId)
  const activeProgress = progressMap[active.id]
  const activeStatus = statusMap[active.id]
  const activeBadge = statusToBadge(activeStatus)

  const goPrev = () => {
    if (activeIdx > 0) setActiveId(SECTIONS[activeIdx - 1].id)
  }
  const goNext = () => {
    if (activeIdx < SECTIONS.length - 1) setActiveId(SECTIONS[activeIdx + 1].id)
  }

  // Ring math for the status strip
  const R = 22
  const C = 2 * Math.PI * R

  // ---------------------------------------------------------------------------
  // Loading / error gates
  // ---------------------------------------------------------------------------

  if (data.loading) {
    return (
      <RequireCapability capability="settings.org.edit" optimistic={false} fallback={<PermissionFallback />}>
        <PageBar
          eyebrow={FACILITIES_EYEBROW}
          title="Facilities"
          tag={FACILITIES_TAG}
        />
        <div
          className="card"
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: 64,
            gap: 12,
          }}
        >
          <Loader2 className="animate-spin" style={{ color: 'var(--accent)' }} />
          <span style={{ color: 'var(--ink-soft)' }}>Loading facilities data…</span>
        </div>
      </RequireCapability>
    )
  }

  if (data.error) {
    return (
      <RequireCapability capability="settings.org.edit" optimistic={false} fallback={<PermissionFallback />}>
        <PageBar
          eyebrow={FACILITIES_EYEBROW}
          title="Facilities"
          tag={FACILITIES_TAG}
        />
        <div className="card">
          <div className="msg error">
            <Icon name="alert" size={14} /> {data.error}
          </div>
          <button className="btn btn-secondary btn-sm" onClick={() => void data.refresh()}>
            <Icon name="refresh" size={14} /> Try again
          </button>
        </div>
      </RequireCapability>
    )
  }

  // ---------------------------------------------------------------------------
  // Main render
  // ---------------------------------------------------------------------------

  return (
    <RequireCapability capability="settings.org.edit" optimistic={false} fallback={<PermissionFallback />}>
      <PageBar
        eyebrow={FACILITIES_EYEBROW}
        title="Facilities"
        tag={FACILITIES_TAG}
        right={
          <button className="btn btn-secondary btn-sm" onClick={() => void data.refresh()}>
            <Icon name="refresh" size={14} /> Refresh
          </button>
        }
      />

      <FacilitiesIntro />

      {/* STATUS STRIP */}
      <div className="sfx-strip">
        <div className="sfx-strip-ring">
          <div className="sfx-ring-mini">
            <svg viewBox="0 0 56 56">
              <circle className="track" cx="28" cy="28" r={R} />
              <circle
                className="fill"
                cx="28"
                cy="28"
                r={R}
                strokeDasharray={C}
                strokeDashoffset={C - (completePct / 100) * C}
              />
            </svg>
            <div className="sfx-ring-mini-pct">{completePct}%</div>
          </div>
          <div>
            <div className="sfx-ring-eye">Overall</div>
            <div className="sfx-ring-val">Mapping coverage</div>
          </div>
        </div>
        <div className="sfx-strip-divider" />
        <div>
          <div className="sfx-stat-eye">Sections complete</div>
          <div className="sfx-stat-val">
            {completeCount}
            <span style={{ color: 'var(--ink-mute)', fontWeight: 500 }}> / {SECTIONS.length}</span>
          </div>
          <div className="sfx-stat-sub">{SECTIONS.length - completeCount} need attention</div>
        </div>
        <div>
          <div className="sfx-stat-eye">Items unmapped</div>
          <div className={`sfx-stat-val${unmappedTotal > 0 ? ' alert' : ''}`}>{unmappedTotal}</div>
          <div className="sfx-stat-sub">Across {inventorySections.length} inventories</div>
        </div>
        <div>
          <div className="sfx-stat-eye">Facilities</div>
          <div className="sfx-stat-val">{data.facilities.length}</div>
          <div className="sfx-stat-sub">
            {data.facilities.filter((f) => f.is_active).length} active
          </div>
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4, alignItems: 'flex-end' }}>
          <div className="sfx-stat-eye">Save status</div>
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 6,
              fontFamily: 'var(--f-mono)',
              fontSize: 11,
              fontWeight: 700,
              letterSpacing: '0.14em',
              color: 'var(--accent)',
            }}
          >
            <span style={{ width: 8, height: 8, borderRadius: '50%', background: 'var(--accent)' }} />
            AUTO-COMMIT
          </div>
          <div className="sfx-stat-sub">Every action commits</div>
        </div>
      </div>

      {/* STUDIO */}
      <div className="sfx-studio">
        {/* Section rail */}
        <aside className="sfx-rail">
          <div className="sfx-rail-head">
            <span className="sfx-rail-eye">Sections</span>
            <span className="sfx-rail-count">{SECTIONS.length}</span>
          </div>
          <div className="sfx-rail-list">
            {SECTIONS.map((s) => {
              const status = statusMap[s.id]
              const p = progressMap[s.id]
              const pct =
                p.total > 0 ? Math.round((p.done / p.total) * 100) : status === 'complete' ? 100 : 0
              const rail = statusToRail(status)
              return (
                <button
                  key={s.id}
                  type="button"
                  className={`sfx-rail-item${activeId === s.id ? ' on' : ''}`}
                  onClick={() => setActiveId(s.id)}
                >
                  <span className="sfx-rail-num">{s.num}</span>
                  <span className="sfx-rail-body">
                    <span className="sfx-rail-name">{s.name}</span>
                    <span className="sfx-rail-meta">
                      <span className="sfx-rail-bar">
                        <div style={{ width: pct + '%' }} />
                      </span>
                      <span className="sfx-rail-pct">
                        {p.total > 0 ? `${p.done}/${p.total}` : status === 'complete' ? 'OK' : '—'}
                      </span>
                    </span>
                  </span>
                  <span className={`sfx-rail-stat ${rail}`}>
                    {rail === 'ok' && <Icon name="check" size={10} />}
                    {rail === 'warn' && <Icon name="alert" size={10} />}
                    {rail === 'na' && <Icon name="x" size={10} />}
                  </span>
                </button>
              )
            })}
          </div>
        </aside>

        {/* Active pane */}
        <div className="sfx-pane">
          <div className="sfx-pane-head">
            <div className={`icon ${active.iconKind}`}>
              <Icon name={active.icon} size={22} />
            </div>
            <div>
              <div className="sfx-pane-eye">
                Section {active.num} · {active.eyebrow}
              </div>
              <h2 className="sfx-pane-title">
                {active.name}
                <span className={`badge badge-${activeBadge.kind}`}>
                  <Icon name={activeBadge.icon} size={10} />
                  {activeBadge.label}
                </span>
              </h2>
              <p className="sfx-pane-sub">{active.sub}</p>
            </div>
            <div>
              <div style={{ textAlign: 'right' }}>
                <div className="sfx-pane-prog-text">
                  {activeProgress.total > 0
                    ? `${activeProgress.done} / ${activeProgress.total}`
                    : activeStatus === 'complete'
                      ? 'Configured'
                      : ''}
                </div>
                <div className="sfx-pane-prog-bar">
                  <div
                    style={{
                      width:
                        activeProgress.total > 0
                          ? (activeProgress.done / activeProgress.total) * 100 + '%'
                          : activeStatus === 'complete'
                            ? '100%'
                            : '0%',
                    }}
                  />
                </div>
              </div>
            </div>
          </div>

          <div className="sfx-pane-body">
            {(() => {
              const dep = SECTION_CONNECTION[active.id]
              if (!dep || !conn.ready || conn.isConnected(dep)) return null
              return (
                <SetupGate
                  service={active.name}
                  action={`map ${active.name} to your facilities`}
                  onGoToConnections={onGoToConnections}
                />
              )
            })()}
            {active.id === 'facilities' && <FacilitiesBody data={data} />}
            {active.id === 'google' && <AdPlatformBody data={data} platform="google" />}
            {active.id === 'meta' && <AdPlatformBody data={data} platform="meta" />}
            {active.id === 'meta-pages' && <MetaPagesBody data={data} />}
            {active.id === 'ga4' && <GA4Body data={data} />}
            {active.id === 'ctm' && <CTMBody data={data} />}
            {active.id === 'sf-sources' && <SFSourcesBody data={data} />}
          </div>

          <div className="sfx-pane-foot">
            <div className="sfx-pane-nav">
              <button className="btn btn-secondary btn-sm" onClick={goPrev} disabled={activeIdx === 0}>
                <Icon name="chevron_l" size={14} /> Previous
              </button>
              <button
                className="btn btn-secondary btn-sm"
                onClick={goNext}
                disabled={activeIdx === SECTIONS.length - 1}
              >
                Next <Icon name="chevron_r" size={14} />
              </button>
            </div>
          </div>
        </div>
      </div>
    </RequireCapability>
  )
}

// ---------------------------------------------------------------------------
// Capability fallback
// ---------------------------------------------------------------------------

function PermissionFallback() {
  return (
    <>
      <PageBar
        eyebrow={FACILITIES_EYEBROW}
        title="Facilities"
        tag="Multi-facility organizations need an admin to manage routing."
      />
      <div className="card">
        <div className="card-head">
          <div className="card-icon">
            <Icon name="alert" size={20} />
          </div>
          <div className="card-titles">
            <div className="card-eyebrow">Permission required</div>
            <h3 className="card-title">Admin or owner only</h3>
            <p className="card-sub">
              Facility management is restricted to organization admins. Ask an admin to add your
              account to a facility role.
            </p>
          </div>
        </div>
      </div>
    </>
  )
}
