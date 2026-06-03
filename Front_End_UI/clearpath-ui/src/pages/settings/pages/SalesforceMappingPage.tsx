import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Loader2 } from 'lucide-react'
import { PageBar } from '../SettingsShell'
import { Icon, type IconName } from '../Icon'
import { SetupGate } from '../SetupGate'
import { SetupIntro } from '../SetupIntro'
import { useConnectionStatus } from '../useConnectionStatus'
import { useSalesforceMappingData, type SectionStatus, type SfSectionId } from '../sf/useSalesforceMappingData'
import { FieldMappingBody } from '../sf/FieldMappingBody'
import { LeadStageBody } from '../sf/LeadStageBody'
import { OppStageBody } from '../sf/OppStageBody'
import { LeadSourceBody } from '../sf/LeadSourceBody'
import { CampaignBody } from '../sf/CampaignBody'
import { NotAvailableBody } from '../sf/NotAvailableBody'
import { PipelineBucketsBody } from '../sf/PipelineBucketsBody'

interface SectionDef {
  id: SfSectionId
  num: string
  icon: IconName
  iconKind: '' | 'rose' | 'warm'
  name: string
  eyebrow: string
  sub: string
  requires?: string
}

const SECTIONS: SectionDef[] = [
  { id: 'fields',        num: '01', icon: 'database',  iconKind: '',     name: 'Field Mapping',
    eyebrow: 'Core schema',
    sub: "Map Salesforce fields to standard Clarion concepts. Without these, attribution and funnel reporting won't work." },
  { id: 'lead-stages',   num: '02', icon: 'funnel',    iconKind: 'rose', name: 'Lead Stage Mapping',
    eyebrow: 'Lead funnel',
    sub: "Bucket your Lead status values into Clarion's standard pipeline stages." },
  { id: 'lead-buckets',  num: '03', icon: 'bucket',    iconKind: 'rose', name: 'Lead Pipeline Buckets',
    eyebrow: 'Lead funnel structure',
    sub: "Customize the Lead funnel itself. Disable predefined stages or add custom buckets." },
  { id: 'opp-stages',    num: '04', icon: 'funnel',    iconKind: 'warm', name: 'Opportunity Stage Mapping',
    eyebrow: 'Opportunity funnel',
    sub: "Bucket your Opportunity stage values into Clarion's standard opportunity stages." },
  { id: 'opp-buckets',   num: '05', icon: 'bucket',    iconKind: 'warm', name: 'Opportunity Pipeline Buckets',
    eyebrow: 'Opp funnel structure',
    sub: "Customize the Opportunity funnel — disable predefined stages or add custom buckets." },
  { id: 'lead-sources',  num: '06', icon: 'tag',       iconKind: '',     name: 'Lead Source (Lead object)',
    eyebrow: 'Channel attribution',
    sub: 'Group Lead-side source values into advertising channel groups.' },
  { id: 'opp-sources',   num: '07', icon: 'tag',       iconKind: 'warm', name: 'Lead Source (Opportunity)',
    eyebrow: 'Opp attribution',
    sub: 'Map Opportunity-side lead source picklist values to channel groups.',
    requires: 'Field 05' },
  { id: 'campaigns',     num: '08', icon: 'megaphone', iconKind: 'rose', name: 'Campaign Mapping',
    eyebrow: 'Spend tracking',
    sub: 'Link lead sources to specific ad campaigns for spend tracking.' },
]

function statusToBadge(status: SectionStatus): { kind: 'ok' | 'warn' | 'mute'; label: string; icon: IconName } | null {
  if (status === 'complete') return { kind: 'ok', label: 'Complete', icon: 'check' }
  if (status === 'partial') return { kind: 'warn', label: 'Incomplete', icon: 'alert' }
  if (status === 'unavailable') return { kind: 'mute', label: 'Not available', icon: 'x' }
  return { kind: 'mute', label: 'Not configured', icon: 'info' }
}

function statusToRail(status: SectionStatus): 'ok' | 'warn' | 'na' {
  if (status === 'complete') return 'ok'
  if (status === 'unavailable') return 'na'
  return 'warn'
}

interface SalesforceMappingPageProps {
  /** Jump to the Connections area — used by the dependency gate. */
  onGoToConnections?: () => void
}

/** Purpose copy shown on every render state — the "why this matters". */
const SF_EYEBROW = 'Data Setup · Salesforce'
const SF_TAG =
  'Translate your Salesforce fields, stages, and lead sources into the concepts Clarion reports on. ' +
  'Attribution, funnel velocity, and channel ROAS are all computed from these mappings.'

/** Plain-language "about this area" panel — shared across render states. */
const SfIntro = () => (
  <SetupIntro
    area="salesforce"
    title="What is Salesforce Mapping?"
    what={
      <>
        Every Salesforce setup is a little different — you name your fields and stages your own way.
        Mapping is simply telling Clarion which of <em>your</em> Salesforce fields means what: which
        one is the lead's source, which marks them as a real opportunity, which means they were admitted.
      </>
    }
    why="It's how Clarion connects ad spend to actual results — so you can see which channels bring in leads that become admits, not just clicks."
    ifSkipped="Funnel reports, channel ROAS, and lead attribution can't be calculated and will show up blank or wrong."
    whoNeeds="Any organization that tracks leads or admissions in Salesforce."
  />
)

export function SalesforceMappingPage({ onGoToConnections }: SalesforceMappingPageProps) {
  const data = useSalesforceMappingData()
  const conn = useConnectionStatus()
  const [activeId, setActiveId] = useState<SfSectionId>('fields')
  const [searchParams, setSearchParams] = useSearchParams()

  // Post-OAuth welcome banner. Backend redirects land here with
  // `?salesforce=connected` (also set by `SalesforceMappingLanding`). We show
  // a one-time banner that survives until the user dismisses it OR navigates
  // away, then strip the query param so refresh doesn't re-trigger.
  const [showWelcome, setShowWelcome] = useState<boolean>(
    () => searchParams.get('salesforce') === 'connected',
  )
  useEffect(() => {
    if (showWelcome && searchParams.get('salesforce') === 'connected') {
      // Strip the query param so a hard refresh doesn't keep firing the banner.
      const next = new URLSearchParams(searchParams)
      next.delete('salesforce')
      setSearchParams(next, { replace: true })
    }
  }, [showWelcome, searchParams, setSearchParams])

  // Status map per section
  const statusMap: Record<SfSectionId, SectionStatus> = {
    'fields':       data.fieldsStatus,
    'lead-stages':  data.stagesStatus,
    'lead-buckets': data.stagesStatus === 'unavailable' ? 'unavailable' : 'complete',
    'opp-stages':   data.oppStagesStatus,
    'opp-buckets':  data.oppStagesStatus === 'unavailable' ? 'unavailable' : 'complete',
    'lead-sources': data.sourcesStatus,
    'opp-sources':  data.oppSourcesStatus,
    'campaigns':    data.campaignsStatus,
  }
  const progressMap: Record<SfSectionId, { done: number; total: number }> = {
    'fields':       { done: Object.values(data.fieldMappings).filter(Boolean).length, total: data.requiredConcepts.length },
    'lead-stages':  { done: data.stageMappedCount, total: data.stageTotalCount },
    'lead-buckets': { done: 0, total: 0 },
    'opp-stages':   { done: data.oppStageMappedCount, total: data.oppStageTotalCount },
    'opp-buckets':  { done: 0, total: 0 },
    'lead-sources': { done: data.leadSourceMappedCount, total: data.leadSourceTotalCount },
    'opp-sources':  { done: data.oppLeadSourceMappedCount, total: data.oppLeadSourceTotalCount },
    'campaigns':    { done: data.campaignMappedCount, total: data.campaignTotalEligible },
  }

  const totalSections = SECTIONS.filter((s) => statusMap[s.id] !== 'unavailable')
  const completePct = totalSections.length > 0
    ? Math.round(
        (totalSections.reduce((sum, s) => {
          const p = progressMap[s.id]
          if (p.total === 0) return sum + (statusMap[s.id] === 'complete' ? 1 : 0)
          return sum + Math.min(1, p.done / p.total)
        }, 0) / totalSections.length) * 100
      )
    : 0
  const completeCount = totalSections.filter((s) => statusMap[s.id] === 'complete').length
  const incompleteCount = totalSections.filter((s) => statusMap[s.id] === 'partial' || statusMap[s.id] === 'empty').length
  const unmapped = SECTIONS.reduce((a, s) => {
    const p = progressMap[s.id]
    return a + Math.max(0, p.total - p.done)
  }, 0)

  const active = SECTIONS.find((s) => s.id === activeId)!
  const activeIdx = SECTIONS.findIndex((s) => s.id === activeId)
  const activeProgress = progressMap[active.id]
  const activeStatus = statusMap[active.id]
  const activeBadge = statusToBadge(activeStatus)

  const goPrev = () => {
    for (let i = activeIdx - 1; i >= 0; i--) {
      if (statusMap[SECTIONS[i].id] !== 'unavailable') { setActiveId(SECTIONS[i].id); return }
    }
  }
  const goNext = () => {
    for (let i = activeIdx + 1; i < SECTIONS.length; i++) {
      if (statusMap[SECTIONS[i].id] !== 'unavailable') { setActiveId(SECTIONS[i].id); return }
    }
  }

  // Ring math for the status strip
  const R = 22
  const C = 2 * Math.PI * R

  // Dirty + save router for the active section
  const sectionSaveInfo: Record<SfSectionId, { dirty: boolean; saving: boolean; save: () => Promise<void>; reset: () => void }> = {
    'fields':       { dirty: data.fieldsDirty, saving: data.savingSection === 'fields', save: data.saveFields, reset: data.resetFields },
    'lead-stages':  { dirty: data.stagesDirty, saving: data.savingSection === 'lead-stages', save: data.saveStages, reset: data.resetStages },
    'lead-buckets': { dirty: false, saving: false, save: async () => {}, reset: () => {} },
    'opp-stages':   { dirty: data.oppStagesDirty, saving: data.savingSection === 'opp-stages', save: data.saveOppStages, reset: data.resetOppStages },
    'opp-buckets':  { dirty: false, saving: false, save: async () => {}, reset: () => {} },
    'lead-sources': { dirty: data.sourcesDirty, saving: data.savingSection === 'lead-sources', save: data.saveLeadSources, reset: data.resetLeadSources },
    'opp-sources':  { dirty: data.oppSourcesDirty, saving: data.savingSection === 'opp-sources', save: data.saveOppLeadSources, reset: data.resetOppLeadSources },
    'campaigns':    { dirty: data.campaignsDirty, saving: data.savingSection === 'campaigns', save: data.saveCampaigns, reset: data.resetCampaigns },
  }
  const activeSave = sectionSaveInfo[active.id]

  // Dependency gate: the entire mapping surface is meaningless until Salesforce
  // is connected. Show the gate once the connection status has resolved (so we
  // don't flash it before we know), instead of spinning on SF data that can't load.
  if (conn.ready && !conn.isConnected('salesforce')) {
    return (
      <>
        <PageBar eyebrow={SF_EYEBROW} title="Salesforce Mapping" tag={SF_TAG} />
        <SfIntro />
        <SetupGate service="Salesforce" action="map your CRM fields" onGoToConnections={onGoToConnections} />
      </>
    )
  }

  if (data.loading) {
    return (
      <>
        <PageBar eyebrow={SF_EYEBROW} title="Salesforce Mapping" tag={SF_TAG} />
        <div className="card" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 64, gap: 12 }}>
          <Loader2 className="animate-spin" style={{ color: 'var(--accent)' }} />
          <span style={{ color: 'var(--ink-soft)' }}>Loading Salesforce data…</span>
        </div>
      </>
    )
  }

  if (data.error) {
    return (
      <>
        <PageBar eyebrow={SF_EYEBROW} title="Salesforce Mapping" tag={SF_TAG} />
        <div className="card">
          <div className="msg error">
            <Icon name="alert" size={14} /> {data.error}
          </div>
          <button className="btn btn-secondary btn-sm" onClick={() => data.refresh()}>
            <Icon name="refresh" size={14} /> Try again
          </button>
        </div>
      </>
    )
  }

  if (data.discoveryPending) {
    const timedOut = data.discoveryAttempts >= 24
    return (
      <>
        <PageBar eyebrow={SF_EYEBROW} title="Salesforce Mapping" tag={SF_TAG} />
        <div className="card" style={{ textAlign: 'center', padding: 56 }}>
          <div style={{ display: 'inline-flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
            {timedOut ? <Icon name="alert" size={20} /> : <Loader2 className="animate-spin" />}
          </div>
          <h3 style={{ margin: 0, fontFamily: 'var(--f-display)', fontSize: 18, fontWeight: 700 }}>
            {timedOut ? 'Discovery is taking longer than expected' : 'Discovering your Salesforce fields'}
          </h3>
          <p style={{ color: 'var(--ink-soft)', maxWidth: 480, margin: '8px auto 0' }}>
            {timedOut
              ? 'This can happen with large orgs. You can keep waiting or come back later.'
              : 'Scanning your Salesforce org for available fields. This usually takes 30–60 seconds.'}
          </p>
        </div>
      </>
    )
  }

  return (
    <>
      <PageBar
        eyebrow={SF_EYEBROW}
        title="Salesforce Mapping"
        tag={SF_TAG}
        right={
          <>
            <button className="btn btn-secondary btn-sm" onClick={() => data.refresh()}>
              <Icon name="refresh" size={14} /> Refresh
            </button>
          </>
        }
      />

      <SfIntro />

      {showWelcome && (
        <div className="sf-welcome-banner" role="status">
          <div className="sf-welcome-icon">
            <Icon name="sparkle" size={18} />
          </div>
          <div style={{ flex: 1, minWidth: 0 }}>
            <div className="sf-welcome-title">
              Salesforce connected. Let's finish setup<span className="dot">.</span>
            </div>
            <div className="sf-welcome-sub">
              Each of the 8 sections below maps one piece of your Salesforce data into Clarion.
              Start with <b>Section 01 · Field Mapping</b> — that's the one that unlocks every other section.
            </div>
          </div>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={() => setActiveId('fields')}
          >
            Start with Field Mapping <Icon name="arrow_right" size={13} />
          </button>
          <button
            type="button"
            className="sf-welcome-dismiss"
            onClick={() => setShowWelcome(false)}
            aria-label="Dismiss"
          >
            <Icon name="x" size={14} />
          </button>
        </div>
      )}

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
            <div className="sfx-ring-val">Configuration</div>
          </div>
        </div>
        <div className="sfx-strip-divider" />
        <div>
          <div className="sfx-stat-eye">Sections complete</div>
          <div className="sfx-stat-val">
            {completeCount}
            <span style={{ color: 'var(--ink-mute)', fontWeight: 500 }}> / {totalSections.length}</span>
          </div>
          <div className="sfx-stat-sub">{incompleteCount} need attention</div>
        </div>
        <div>
          <div className="sfx-stat-eye">Values to map</div>
          <div className={`sfx-stat-val${unmapped > 0 ? ' alert' : ''}`}>{unmapped}</div>
          <div className="sfx-stat-sub">Across {incompleteCount} sections</div>
        </div>
        <div>
          <div className="sfx-stat-eye">Required fields</div>
          <div className="sfx-stat-val" style={{ fontSize: 14, fontFamily: 'var(--f-mono)', letterSpacing: 0 }}>
            {data.mappingStatus?.missing_required_fields?.length === 0
              ? 'All mapped'
              : `${data.mappingStatus?.missing_required_fields?.length ?? 0} missing`}
          </div>
          <div className="sfx-stat-sub" style={{ color: 'var(--accent)' }}>● Live</div>
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4, alignItems: 'flex-end' }}>
          <div className="sfx-stat-eye">Save status</div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontFamily: 'var(--f-mono)', fontSize: 11, fontWeight: 700, letterSpacing: '0.14em', color: 'var(--accent)' }}>
            <span style={{ width: 8, height: 8, borderRadius: '50%', background: 'var(--accent)' }} />
            PER-SECTION SAVE
          </div>
          <div className="sfx-stat-sub">Edit · Save · Continue</div>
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
              const pct = p.total > 0 ? Math.round((p.done / p.total) * 100) : (status === 'complete' ? 100 : 0)
              const disabled = status === 'unavailable'
              const rail = statusToRail(status)
              return (
                <button
                  key={s.id}
                  type="button"
                  className={`sfx-rail-item${activeId === s.id ? ' on' : ''}${disabled ? ' disabled' : ''}`}
                  onClick={() => !disabled && setActiveId(s.id)}
                  disabled={disabled}
                >
                  <span className="sfx-rail-num">{s.num}</span>
                  <span className="sfx-rail-body">
                    <span className="sfx-rail-name">{s.name}</span>
                    <span className="sfx-rail-meta">
                      {disabled ? (
                        <span style={{ fontFamily: 'var(--f-mono)', fontSize: 9.5, letterSpacing: '0.14em', color: 'var(--ink-mute)', textTransform: 'uppercase' }}>
                          {s.requires ? `Requires ${s.requires}` : 'Not available'}
                        </span>
                      ) : (
                        <>
                          <span className="sfx-rail-bar"><div style={{ width: pct + '%' }} /></span>
                          <span className="sfx-rail-pct">
                            {p.total > 0 ? `${p.done}/${p.total}` : status === 'complete' ? 'OK' : '—'}
                          </span>
                        </>
                      )}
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
              <div className="sfx-pane-eye">Section {active.num} · {active.eyebrow}</div>
              <h2 className="sfx-pane-title">
                {active.name}
                {activeBadge && (
                  <span className={`badge badge-${activeBadge.kind}`}>
                    <Icon name={activeBadge.icon} size={10} />
                    {activeBadge.label}
                  </span>
                )}
              </h2>
              <p className="sfx-pane-sub">{active.sub}</p>
            </div>
            <div>
              <div style={{ textAlign: 'right' }}>
                <div className="sfx-pane-prog-text">
                  {activeProgress.total > 0 ? `${activeProgress.done} / ${activeProgress.total}` : activeStatus === 'complete' ? 'Configured' : ''}
                </div>
                <div className="sfx-pane-prog-bar">
                  <div
                    style={{
                      width: activeProgress.total > 0
                        ? (activeProgress.done / activeProgress.total) * 100 + '%'
                        : activeStatus === 'complete' ? '100%' : '0%',
                    }}
                  />
                </div>
              </div>
            </div>
          </div>

          <div className="sfx-pane-body">
            {data.sectionError && (
              <div className="msg error" style={{ marginBottom: 16 }}>
                <Icon name="alert" size={14} /> {data.sectionError}
              </div>
            )}
            {data.sectionSuccess === active.id && (
              <div className="msg success" style={{ marginBottom: 16 }}>
                <Icon name="check" size={14} /> Saved
              </div>
            )}

            {active.id === 'fields' && <FieldMappingBody data={data} />}
            {active.id === 'lead-stages' && <LeadStageBody data={data} kind="lead" />}
            {active.id === 'lead-buckets' && <PipelineBucketsBody data={data} scope="Lead" />}
            {active.id === 'opp-stages' && <OppStageBody data={data} />}
            {active.id === 'opp-buckets' && <PipelineBucketsBody data={data} scope="Opportunity" />}
            {active.id === 'lead-sources' && <LeadSourceBody data={data} kind="lead" />}
            {active.id === 'opp-sources' && (
              data.oppLeadSourceValues.length === 0
                ? <NotAvailableBody
                    title="Not available yet"
                    body="This section requires the Lead Source (Opportunity object) field to be mapped in Section 01 · Field Mapping before opportunity-side sources can be grouped into channels."
                    cta={{ label: 'Go to Field Mapping', onClick: () => setActiveId('fields') }}
                  />
                : <LeadSourceBody data={data} kind="opp" />
            )}
            {active.id === 'campaigns' && <CampaignBody data={data} />}
          </div>

          <div className="sfx-pane-foot">
            <div className="sfx-pane-nav">
              <button className="btn btn-secondary btn-sm" onClick={goPrev} disabled={activeIdx === 0}>
                <Icon name="chevron_l" size={14} /> Previous
              </button>
              <button className="btn btn-secondary btn-sm" onClick={goNext} disabled={activeIdx === SECTIONS.length - 1}>
                Next <Icon name="chevron_r" size={14} />
              </button>
            </div>
            <div style={{ display: 'flex', gap: 10 }}>
              <button
                className="btn btn-ghost btn-sm"
                onClick={activeSave.reset}
                disabled={!activeSave.dirty || activeSave.saving}
              >
                Reset section
              </button>
              <button
                className="btn btn-primary btn-sm"
                onClick={() => activeSave.save()}
                disabled={!activeSave.dirty || activeSave.saving}
              >
                {activeSave.saving ? <Loader2 className="animate-spin" size={14} /> : <Icon name="save" size={14} />}
                Save section
              </button>
            </div>
          </div>
        </div>
      </div>
    </>
  )
}
