import { useEffect, useMemo, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { PageBar } from '../SettingsShell'
import { Icon, type IconName } from '../Icon'
import { SetupGate } from '../SetupGate'
import { SetupIntro } from '../SetupIntro'
import { useConnectionStatus, type ConnectablePlatform } from '../useConnectionStatus'
import { FacilitySelect } from '../facilities/FacilitySelect'
import {
  saasApi,
  type KpiBand,
  type KpiThresholdDefaults,
  type KpiThresholdsResponse,
  type KpiThresholdOut,
  type OrgEconomicsResponse,
} from '../../../services/saasApi'
import { useCurrentFacility } from '../../../context/FacilityContext'

/**
 * Custom Benchmarks (Epic 12 — KPI threshold overrides).
 *
 * Admins redefine what "good/bad" means per (platform, metric) — the full
 * 4-tier band set the analyst, Pulse, and dashboards consume — org-wide with
 * an optional per-facility override.
 *
 * Design: each metric reads as a calibrated *spectrum* — a continuous
 * excellent→action band bar (direction-aware) you can see at a glance, with
 * the precise min/max/label editor one click away. The global default is
 * ghosted behind your edits so an override always reads relative to baseline.
 */

const PLATFORMS: { id: string; label: string; icon: IconName }[] = [
  { id: 'google_ads', label: 'Google Ads', icon: 'search' },
  { id: 'meta_ads', label: 'Meta Ads', icon: 'megaphone' },
  { id: 'ctm', label: 'Call Tracking', icon: 'activity' },
  { id: 'salesforce', label: 'Salesforce', icon: 'database' },
  { id: 'funnel', label: 'Funnel', icon: 'funnel' },
]

/**
 * Benchmark platform → the connection it depends on. `funnel` is derived from
 * cross-platform data and has no single connection, so it's always available.
 * A platform isn't hard-locked — you can still pre-set bands before connecting
 * — but we hint that no live data backs the benchmark yet.
 */
const PLATFORM_CONNECTION: Record<string, ConnectablePlatform | undefined> = {
  google_ads: 'google_ads',
  meta_ads: 'meta_ads',
  ctm: 'ctm',
  salesforce: 'salesforce',
  funnel: undefined,
}

const BENCH_EYEBROW = 'Data Setup · Benchmarks'
const BENCH_TAG =
  "Define what 'good' and 'bad' mean for your metrics — the bands the AI Analyst, Pulse, and every " +
  'dashboard read. Set them org-wide, or override per facility.'

// Economic anchors the owner sets — org-wide business inputs that drive the
// back-calculated ceilings. Order = display order in the Economics panel.
const ECONOMIC_ANCHORS: {
  metric: string
  label: string
  unit: 'usd' | 'count' | 'percent'
  hint: string
}[] = [
  { metric: 'target_cost_per_admit', label: 'Max cost per admit', unit: 'usd', hint: "Most you'll pay to acquire one admitted patient" },
  { metric: 'monthly_admit_goal', label: 'Admits / month', unit: 'count', hint: 'Admits you need each month' },
  { metric: 'target_admit_rate', label: 'Target lead → admit', unit: 'percent', hint: '% of leads you expect to admit' },
  { metric: 'spend_cap', label: 'Monthly budget cap', unit: 'usd', hint: 'Ceiling on total ad spend per month' },
]

const TIER_ORDER: KpiBand['tier'][] = ['excellent', 'good', 'review', 'action']
const TIER_LABEL: Record<string, string> = {
  excellent: 'Excellent',
  good: 'Good',
  review: 'Review',
  action: 'Action',
}

// band tier → design token used for good/warn/bad coloring across the app.
const TIER_TOKEN: Record<string, string> = {
  excellent: 'var(--ok)',
  good: 'var(--accent)',
  review: 'var(--warn)',
  action: 'var(--crit)',
}
const TIER_SOFT: Record<string, string> = {
  excellent: 'var(--ok-soft)',
  good: 'var(--accent-soft)',
  review: 'var(--warn-soft)',
  action: 'var(--crit-soft)',
}

type BandDraft = { tier: string; min: string; max: string; label: string }

function bandsToDraft(bands: KpiBand[]): BandDraft[] {
  const byTier = new Map(bands.map((b) => [b.tier, b]))
  return TIER_ORDER.map((tier) => {
    const b = byTier.get(tier)
    return {
      tier,
      min: b?.min == null ? '' : String(b.min),
      max: b?.max == null ? '' : String(b.max),
      label: b?.label || '',
    }
  })
}

function draftToBands(draft: BandDraft[]): KpiBand[] {
  return draft.map((d) => {
    const band: KpiBand = { tier: d.tier as KpiBand['tier'] }
    if (d.min.trim() !== '') band.min = Number(d.min)
    if (d.max.trim() !== '') band.max = Number(d.max)
    if (d.label.trim() !== '') band.label = d.label.trim()
    return band
  })
}

/** A draft band differs from its baseline ghost? (drives the dirty dot.) */
function draftDiffersFromGhost(draft: BandDraft[], ghost: KpiBand[]): boolean {
  const byTier = new Map<string, KpiBand>(ghost.map((g) => [g.tier, g]))
  return draft.some((d) => {
    const g = byTier.get(d.tier)
    const gMin = g?.min == null ? '' : String(g.min)
    const gMax = g?.max == null ? '' : String(g.max)
    const gLabel = g?.label || ''
    return d.min !== gMin || d.max !== gMax || (d.label !== '' && d.label !== gLabel)
  })
}

/** Format a band bound for the spectrum chip, unit-aware. */
function fmtBound(v: string, unit: string | null, kind: 'min' | 'max'): string {
  if (v.trim() === '') return kind === 'min' ? '−∞' : '∞'
  const n = Number(v)
  if (!Number.isFinite(n)) return v
  switch (unit) {
    case 'usd':
      return n >= 1000 ? `$${(n / 1000).toFixed(n % 1000 === 0 ? 0 : 1)}k` : `$${n}`
    case 'percent':
      return `${n}%`
    case 'seconds':
      return n >= 60 ? `${(n / 60).toFixed(n % 60 === 0 ? 0 : 1)}m` : `${n}s`
    case 'days':
      return `${n}d`
    case 'ratio':
      return `${n}×`
    default:
      return String(n)
  }
}

/** The single value shown inside a zone (its "entry" threshold given direction). */
function zoneRange(b: BandDraft, unit: string | null): string {
  const lo = fmtBound(b.min, unit, 'min')
  const hi = fmtBound(b.max, unit, 'max')
  if (b.min.trim() === '' && b.max.trim() !== '') return `< ${hi}`
  if (b.max.trim() === '' && b.min.trim() !== '') return `≥ ${lo}`
  if (b.min.trim() === '' && b.max.trim() === '') return 'any'
  return `${lo}–${hi}`
}

function prettyMetric(metric: string): string {
  // Funnel stage rates read best as "Click → Lead", "VOB → Admit".
  const stage: Record<string, string> = {
    click_to_lead: 'Click → Lead',
    click_to_call: 'Click → Call',
    lead_to_vob: 'Lead → VOB',
    vob_to_admit: 'VOB → Admit',
    lead_to_admit: 'Lead → Admit',
  }
  if (stage[metric]) return stage[metric]
  return metric
    .replace(/_/g, ' ')
    .replace(/\bcpl\b/i, 'CPL')
    .replace(/\bcpc\b/i, 'CPC')
    .replace(/\bcpa\b/i, 'CPA')
    .replace(/\bcpm\b/i, 'CPM')
    .replace(/\bctr\b/i, 'CTR')
    .replace(/\broas\b/i, 'ROAS')
    .replace(/\bvob\b/i, 'VOB')
    .replace(/\blpv\b/i, 'LPV')
    .replace(/\bctm\b/i, 'CTM')
    .replace(/\bpct\b/i, '%')
    .replace(/\b\w/g, (c) => c.toUpperCase())
}

interface BenchmarksPageProps {
  /** Jump to the Connections area — used by the per-platform dependency hint. */
  onGoToConnections?: () => void
}

export function BenchmarksPage({ onGoToConnections }: BenchmarksPageProps) {
  const { availableFacilities, isOrgAdmin } = useCurrentFacility()
  const conn = useConnectionStatus()

  const [defaults, setDefaults] = useState<KpiThresholdDefaults | null>(null)
  const [overrides, setOverrides] = useState<KpiThresholdsResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [msg, setMsg] = useState<{ kind: 'success' | 'error'; text: string } | null>(null)

  // '' = organization default scope; otherwise a facility id.
  const [scopeFacilityId, setScopeFacilityId] = useState<string>('')
  const [platform, setPlatform] = useState<string>('google_ads')

  // Per-metric working drafts, keyed `${scope}:${platform}:${metric}`.
  const [drafts, setDrafts] = useState<Record<string, BandDraft[]>>({})
  const [savingKey, setSavingKey] = useState<string | null>(null)
  const [expanded, setExpanded] = useState<string | null>(null)

  // Org economics (anchors + back-calc). Org-wide, independent of scope.
  const [economics, setEconomics] = useState<OrgEconomicsResponse | null>(null)
  const [econDrafts, setEconDrafts] = useState<Record<string, string>>({})
  const [econSaving, setEconSaving] = useState<string | null>(null)

  const flash = (kind: 'success' | 'error', text: string) => {
    setMsg({ kind, text })
    setTimeout(() => setMsg(null), 3000)
  }

  const load = (showSpinner: boolean) => {
    if (showSpinner) setLoading(true)
    return Promise.all([saasApi.getKpiThresholdDefaults(), saasApi.getKpiThresholds()])
      .then(([d, o]) => {
        setDefaults(d)
        setOverrides(o)
        setError(null)
      })
      .catch((e) => setError(e instanceof Error ? e.message : 'Failed to load benchmarks'))
      .finally(() => setLoading(false))
  }

  // Economics is best-effort — a failure here must not block the benchmarks UI.
  const loadEconomics = () =>
    saasApi.getOrgEconomics().then(setEconomics).catch(() => setEconomics(null))

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    Promise.all([saasApi.getKpiThresholdDefaults(), saasApi.getKpiThresholds()])
      .then(([d, o]) => {
        if (cancelled) return
        setDefaults(d)
        setOverrides(o)
      })
      .catch((e) => {
        if (cancelled) return
        setError(e instanceof Error ? e.message : 'Failed to load benchmarks')
      })
      .finally(() => { if (!cancelled) setLoading(false) })
    saasApi.getOrgEconomics().then((e) => { if (!cancelled) setEconomics(e) }).catch(() => {})
    return () => { cancelled = true }
  }, [])

  // Commit an economic anchor (save on blur / Enter). Empty clears it.
  const commitEconomic = async (metric: string) => {
    const raw = econDrafts[metric]
    if (raw === undefined) return  // untouched
    const current = economics?.metrics?.[metric]?.target_value
    const trimmed = raw.trim()
    setEconSaving(metric)
    try {
      if (trimmed === '') {
        if (current !== undefined) await saasApi.deleteOrgEconomic(metric)
      } else {
        const n = Number(trimmed)
        if (!Number.isFinite(n) || n <= 0) {
          flash('error', 'Enter a positive number')
          setEconSaving(null)
          return
        }
        if (n === current) { setEconSaving(null); return }  // no-op
        await saasApi.upsertOrgEconomic(metric, n)
      }
      setEconDrafts((d) => { const next = { ...d }; delete next[metric]; return next })
      await loadEconomics()
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'Failed to save target')
    } finally {
      setEconSaving(null)
    }
  }

  // The active override row for a metric in the current scope, if any.
  const overrideFor = (metric: string): KpiThresholdOut | undefined => {
    if (!overrides) return undefined
    const list = scopeFacilityId
      ? overrides.facilities[scopeFacilityId] || []
      : overrides.org
    return list.find((r) => r.platform === platform && r.metric === metric)
  }

  const metrics = useMemo(() => {
    if (!defaults || !defaults[platform]) return []
    return Object.keys(defaults[platform])
  }, [defaults, platform])

  // Count of customized metrics per platform, for the tab badges.
  const customCounts = useMemo(() => {
    const counts: Record<string, number> = {}
    if (!overrides) return counts
    const list = scopeFacilityId
      ? overrides.facilities[scopeFacilityId] || []
      : overrides.org
    for (const r of list) counts[r.platform] = (counts[r.platform] || 0) + 1
    return counts
  }, [overrides, scopeFacilityId])

  const draftKey = (metric: string) => `${scopeFacilityId || 'org'}:${platform}:${metric}`
  const getDraft = (metric: string): BandDraft[] => {
    const key = draftKey(metric)
    if (drafts[key]) return drafts[key]
    const ov = overrideFor(metric)
    const base = ov?.bands || defaults?.[platform]?.[metric]?.bands || []
    return bandsToDraft(base)
  }

  const setBandField = (
    metric: string,
    tier: string,
    field: 'min' | 'max' | 'label',
    value: string,
  ) => {
    const key = draftKey(metric)
    const current = getDraft(metric)
    const next = current.map((b) => (b.tier === tier ? { ...b, [field]: value } : b))
    setDrafts((d) => ({ ...d, [key]: next }))
  }

  const handleSave = async (metric: string) => {
    const key = draftKey(metric)
    setSavingKey(key)
    try {
      await saasApi.upsertKpiThreshold(
        { facilityId: scopeFacilityId || null },
        platform,
        metric,
        {
          bands: draftToBands(getDraft(metric)),
          direction: defaults?.[platform]?.[metric]?.direction ?? null,
        },
      )
      flash('success', `Saved benchmark for ${prettyMetric(metric)}`)
      await load(false)
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'Failed to save')
    } finally {
      setSavingKey(null)
    }
  }

  const handleReset = async (metric: string) => {
    setSavingKey(draftKey(metric))
    try {
      await saasApi.deleteKpiThreshold({ facilityId: scopeFacilityId || null }, platform, metric)
      setDrafts((d) => {
        const next = { ...d }
        delete next[draftKey(metric)]
        return next
      })
      flash(
        'success',
        scopeFacilityId
          ? `Reverted ${prettyMetric(metric)} to org default`
          : `Reverted ${prettyMetric(metric)} to global default`,
      )
      await load(false)
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'Failed to reset')
    } finally {
      setSavingKey(null)
    }
  }

  const facilityOptions = useMemo(
    () => availableFacilities.map((f) => ({ value: f.id, label: f.name })),
    [availableFacilities],
  )

  const scopeLabel = scopeFacilityId
    ? facilityOptions.find((o) => o.value === scopeFacilityId)?.label || 'Facility'
    : 'Organization'

  // The derived ceiling (if any) that an economic anchor implies for a given
  // benchmark metric — shown as a show-only chip on the matching band. We never
  // auto-write the band; the specialist sees the connection and aligns manually.
  const derivedCeilingFor = (plat: string, metric: string): string | null => {
    const d = economics?.derived
    if (!d) return null
    if (plat === 'google_ads' && metric === 'cpl' && d.acceptable_cost_per_lead != null)
      return `Your goal implies ≤ $${d.acceptable_cost_per_lead.toLocaleString()}/lead`
    if (plat === 'google_ads' && metric === 'cpc' && d.acceptable_cost_per_click != null)
      return `Your goal implies ≤ $${d.acceptable_cost_per_click.toLocaleString()}/click`
    if (plat === 'funnel' && metric === 'lead_to_admit' && d.lead_to_admit_rate_used != null && d.lead_to_admit_source === 'target')
      return `Your target: ${d.lead_to_admit_rate_used}%`
    return null
  }

  const econValue = (metric: string): string => {
    if (econDrafts[metric] !== undefined) return econDrafts[metric]
    const v = economics?.metrics?.[metric]?.target_value
    return v == null ? '' : String(v)
  }

  return (
    <>
      <PageBar
        eyebrow={BENCH_EYEBROW}
        title="Benchmarks"
        tag={BENCH_TAG}
      />

      <SetupIntro
        area="benchmarks"
        title="What are Benchmarks?"
        what={
          <>
            Benchmarks are the targets that tell Clarion what counts as good, okay, or a problem for
            each of your numbers — like cost per lead or cost per admit. You set what "good" looks
            like for <em>your</em> business, and Clarion grades performance against it.
          </>
        }
        why="It's how Clarion flags what actually needs your attention. Instead of a generic rulebook, every alert and color is measured against your own goals."
        ifSkipped="Clarion falls back to sensible industry defaults — so it still works, it's just not tuned to your economics yet."
        whoNeeds="Anyone who wants performance judged against their own goals. Optional, but it makes every other report sharper."
      />

      {msg && (
        <div className={`msg ${msg.kind}`}>
          <Icon name={msg.kind === 'success' ? 'check' : 'alert'} size={14} />
          {msg.text}
        </div>
      )}
      {error && (
        <div className="msg error"><Icon name="alert" size={14} /> {error}</div>
      )}

      {/* === Goals & Economics (org-wide owner anchors) ================= */}
      <div className="bench-econ">
        <div className="bench-econ-head">
          <span className="bench-econ-eye"><Icon name="target" size={13} /> Goals &amp; Economics</span>
          <span className="bench-econ-sub">
            Your business targets. Clarion back-calculates acceptable ad costs from these and
            your own funnel — so it judges metrics against <em>your</em> economics, not a generic rubric.
          </span>
        </div>

        <div className="bench-econ-anchors">
          {ECONOMIC_ANCHORS.map((a) => (
            <label className="bench-anchor" key={a.metric}>
              <span className="bench-anchor-label">{a.label}</span>
              <span className={`bench-anchor-input u-${a.unit}`}>
                <input
                  type="number"
                  inputMode="decimal"
                  value={econValue(a.metric)}
                  placeholder="—"
                  onChange={(e) => setEconDrafts((d) => ({ ...d, [a.metric]: e.target.value }))}
                  onBlur={() => commitEconomic(a.metric)}
                  onKeyDown={(e) => { if (e.key === 'Enter') (e.target as HTMLInputElement).blur() }}
                  disabled={econSaving === a.metric}
                />
                {econSaving === a.metric && <Loader2 size={12} className="animate-spin" />}
              </span>
              <span className="bench-anchor-hint">{a.hint}</span>
            </label>
          ))}
        </div>

        {/* Clarion's back-calculated ceilings */}
        {economics?.derived && (
          (() => {
            const d = economics.derived
            const has =
              d.acceptable_cost_per_lead != null ||
              d.required_leads_per_month != null ||
              d.suggested_monthly_budget != null
            if (!has) {
              return (
                <p className="bench-econ-empty">
                  <Icon name="info" size={13} /> Set a max cost per admit and admits/month above,
                  and Clarion will derive your acceptable cost per lead, required lead volume, and a
                  suggested budget here.
                </p>
              )
            }
            return (
              <div className="bench-derived">
                <span className="bench-derived-eye">
                  <Icon name="bolt" size={12} /> Clarion derives
                  {d.lead_to_admit_rate_used != null && (
                    <em> · at a {d.lead_to_admit_rate_used}% lead→admit rate
                      {d.lead_to_admit_source === 'measured' ? ' (your measured)' : ' (your target)'}</em>
                  )}
                </span>
                <div className="bench-derived-grid">
                  {d.acceptable_cost_per_lead != null && (
                    <div className="bench-derived-cell">
                      <span className="bench-derived-v">${d.acceptable_cost_per_lead.toLocaleString()}</span>
                      <span className="bench-derived-k">acceptable / lead</span>
                    </div>
                  )}
                  {d.acceptable_cost_per_click != null && (
                    <div className="bench-derived-cell">
                      <span className="bench-derived-v">${d.acceptable_cost_per_click.toLocaleString()}</span>
                      <span className="bench-derived-k">acceptable / click</span>
                    </div>
                  )}
                  {d.required_leads_per_month != null && (
                    <div className="bench-derived-cell">
                      <span className="bench-derived-v">{d.required_leads_per_month.toLocaleString()}</span>
                      <span className="bench-derived-k">leads / month needed</span>
                    </div>
                  )}
                  {d.suggested_monthly_budget != null && (
                    <div className="bench-derived-cell">
                      <span className="bench-derived-v">${d.suggested_monthly_budget.toLocaleString()}</span>
                      <span className="bench-derived-k">suggested budget / mo</span>
                    </div>
                  )}
                </div>
                {economics.measured_rates && economics.measured_rates.leads > 0 && (
                  <span className="bench-derived-foot">
                    Based on {economics.measured_rates.leads.toLocaleString()} leads &amp;{' '}
                    {economics.measured_rates.admits.toLocaleString()} admits over the last{' '}
                    {economics.measured_rates.lookback_days} days.
                  </span>
                )}
              </div>
            )
          })()
        )}
      </div>

      {/* === Control surface: scope + platform tabs ===================== */}
      <div className="bench-control">
        <div className="bench-scope">
          <span className="bench-scope-label">
            <Icon name="target" size={13} />
            Editing
          </span>
          {isOrgAdmin && facilityOptions.length > 0 ? (
            <FacilitySelect
              options={facilityOptions}
              value={scopeFacilityId}
              onChange={setScopeFacilityId}
              unmappedLabel="Organization (all facilities)"
              ariaLabel="Benchmark scope"
            />
          ) : (
            <span className="bench-scope-static">Organization (all facilities)</span>
          )}
          <span className="bench-scope-hint">
            {scopeFacilityId
              ? `${scopeLabel} overrides the org. Blank bounds inherit org → global.`
              : 'Org-wide defaults. Each facility may override individually.'}
          </span>
        </div>

        <div className="bench-tabs" role="tablist" aria-label="Platform">
          {PLATFORMS.map((p) => {
            const n = customCounts[p.id] || 0
            const active = p.id === platform
            const dep = PLATFORM_CONNECTION[p.id]
            const disconnected = !!dep && conn.ready && !conn.isConnected(dep)
            return (
              <button
                key={p.id}
                role="tab"
                aria-selected={active}
                className={`bench-tab${active ? ' active' : ''}${disconnected ? ' disconnected' : ''}`}
                onClick={() => { setPlatform(p.id); setExpanded(null) }}
                title={disconnected ? `${p.label} isn't connected yet` : undefined}
              >
                <Icon name={p.icon} size={15} />
                <span>{p.label}</span>
                {n > 0 && <span className="bench-tab-count">{n}</span>}
                {disconnected && <span className="bench-tab-dot" aria-label="not connected" />}
              </button>
            )
          })}
        </div>
      </div>

      {/* Per-platform dependency hint — informational, not blocking. You can
          pre-set bands before the platform is connected; we just flag that no
          live data backs the benchmark yet. */}
      {(() => {
        const dep = PLATFORM_CONNECTION[platform]
        if (!dep || !conn.ready || conn.isConnected(dep)) return null
        const label = PLATFORMS.find((p) => p.id === platform)?.label || 'This platform'
        return (
          <SetupGate
            service={label}
            action="see these benchmarks applied to live data"
            onGoToConnections={onGoToConnections}
          />
        )
      })()}

      {/* === Spectrum rows ============================================= */}
      {loading || !defaults ? (
        <div className="bench-loading"><Loader2 className="animate-spin" /></div>
      ) : metrics.length === 0 ? (
        <div className="bench-empty">
          <Icon name="info" size={18} />
          <p>No metrics defined for this platform yet.</p>
        </div>
      ) : (
        <div className="bench-list">
          {metrics.map((metric) => {
            const def = defaults[platform][metric]
            const unit = def?.unit ?? null
            const ov = overrideFor(metric)
            const key = draftKey(metric)
            const draft = getDraft(metric)
            const ghost = def?.bands || []
            const isCustomized = Boolean(ov)
            const isDirty = draftDiffersFromGhost(draft, ghost)
            const isOpen = expanded === key
            const saving = savingKey === key
            const lowerBetter = def?.direction === 'lower_is_better'
            const derivedChip = derivedCeilingFor(platform, metric)

            return (
              <div className={`bench-row${isOpen ? ' open' : ''}`} key={metric}>
                {/* --- Header (click toggles editor) --- */}
                <button
                  className="bench-row-head"
                  onClick={() => setExpanded(isOpen ? null : key)}
                  aria-expanded={isOpen}
                >
                  <span className={`bench-chevron${isOpen ? ' open' : ''}`}>
                    <Icon name="chevron_r" size={15} />
                  </span>
                  <span className="bench-row-name">{prettyMetric(metric)}</span>
                  <span className="bench-row-dir">
                    {lowerBetter ? 'lower is better' : 'higher is better'}
                  </span>
                  {isCustomized && (
                    <span className="bench-pill custom">
                      <span className="bench-dot" /> Customized
                    </span>
                  )}
                  {!isCustomized && isDirty && (
                    <span className="bench-pill draft"><span className="bench-dot" /> Unsaved</span>
                  )}
                  {derivedChip && (
                    <span className="bench-pill derived" title="Implied by your Goals & Economics — not auto-applied">
                      <Icon name="bolt" size={11} /> {derivedChip}
                    </span>
                  )}
                  <span className="bench-row-unit">{unit || ''}</span>
                </button>

                {/* --- The spectrum bar (always visible) --- */}
                <div className="bench-spectrum">
                  {draft.map((b) => (
                    <div
                      className="bench-zone"
                      key={b.tier}
                      style={{
                        // eslint-disable-next-line @typescript-eslint/no-explicit-any
                        ...({ '--zone': TIER_TOKEN[b.tier], '--zone-soft': TIER_SOFT[b.tier] } as any),
                      }}
                    >
                      <span className="bench-zone-tier">{TIER_LABEL[b.tier]}</span>
                      <span className="bench-zone-range">{zoneRange(b, unit)}</span>
                    </div>
                  ))}
                </div>

                {def?.rationale && !isOpen && (
                  <p className="bench-row-rationale">{def.rationale}</p>
                )}

                {/* --- Inline precise editor --- */}
                {isOpen && (
                  <div className="bench-editor">
                    {def?.rationale && (
                      <p className="bench-editor-rationale">
                        <Icon name="info" size={13} /> {def.rationale}
                      </p>
                    )}
                    <div className="bench-editor-grid">
                      <div className="bench-editor-head">
                        <span>Tier</span>
                        <span>Min</span>
                        <span>Max</span>
                        <span>Label</span>
                      </div>
                      {draft.map((b) => {
                        const g = ghost.find((x) => x.tier === b.tier)
                        return (
                          <div className="bench-editor-row" key={b.tier}>
                            <span
                              className="bench-editor-tier"
                              style={{ color: TIER_TOKEN[b.tier], background: TIER_SOFT[b.tier] }}
                            >
                              {TIER_LABEL[b.tier]}
                            </span>
                            <input
                              type="number"
                              value={b.min}
                              placeholder={g?.min == null ? '−∞' : String(g.min)}
                              onChange={(e) => setBandField(metric, b.tier, 'min', e.target.value)}
                            />
                            <input
                              type="number"
                              value={b.max}
                              placeholder={g?.max == null ? '+∞' : String(g.max)}
                              onChange={(e) => setBandField(metric, b.tier, 'max', e.target.value)}
                            />
                            <input
                              type="text"
                              value={b.label}
                              placeholder={g?.label || 'Tooltip text…'}
                              onChange={(e) => setBandField(metric, b.tier, 'label', e.target.value)}
                            />
                          </div>
                        )
                      })}
                    </div>
                    <div className="bench-editor-foot">
                      <span className="bench-editor-help">
                        Inclusive min, exclusive max. Blank bound = open-ended (−∞ / +∞).
                        Placeholders show the global default.
                      </span>
                      <div className="bench-editor-actions">
                        {isCustomized && (
                          <button
                            className="btn btn-ghost btn-sm"
                            onClick={() => handleReset(metric)}
                            disabled={saving}
                          >
                            <Icon name="refresh" size={13} />
                            {scopeFacilityId ? 'Reset to org' : 'Reset to global'}
                          </button>
                        )}
                        <button
                          className="btn btn-primary btn-sm"
                          onClick={() => handleSave(metric)}
                          disabled={saving}
                        >
                          {saving ? <Loader2 size={13} className="animate-spin" /> : <Icon name="save" size={13} />}
                          Save benchmark
                        </button>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}
    </>
  )
}
