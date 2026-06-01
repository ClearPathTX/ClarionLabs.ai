import { useEffect, useMemo, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { PageBar } from '../SettingsShell'
import { Icon } from '../Icon'
import { FacilitySelect } from '../facilities/FacilitySelect'
import {
  saasApi,
  type KpiBand,
  type KpiThresholdDefaults,
  type KpiThresholdsResponse,
  type KpiThresholdOut,
} from '../../../services/saasApi'
import { useCurrentFacility } from '../../../context/FacilityContext'

/**
 * Custom Benchmarks (Epic 12 — KPI threshold overrides).
 *
 * Admins redefine what "good/bad" means per (platform, metric) — the full
 * 4-tier band set the analyst, Pulse, and dashboards consume — org-wide with
 * an optional per-facility override. The global behavioral-health defaults are
 * shown as ghost placeholders so edits are made relative to the baseline.
 */

const PLATFORMS: { id: string; label: string }[] = [
  { id: 'google_ads', label: 'Google Ads' },
  { id: 'meta_ads', label: 'Meta Ads' },
  { id: 'ctm', label: 'CTM' },
  { id: 'salesforce', label: 'Salesforce' },
]

const TIER_ORDER: KpiBand['tier'][] = ['excellent', 'good', 'review', 'action']
const TIER_LABEL: Record<string, string> = {
  excellent: 'Excellent',
  good: 'Good',
  review: 'Review',
  action: 'Action',
}

// band tier → design token color used elsewhere for good/warn/bad.
const TIER_TOKEN: Record<string, string> = {
  excellent: 'var(--ok)',
  good: 'var(--ok)',
  review: 'var(--warn)',
  action: 'var(--crit)',
}

type BandDraft = { tier: string; min: string; max: string; label: string }

function bandsToDraft(bands: KpiBand[]): BandDraft[] {
  // Normalise to the canonical tier order so the editor rows are stable.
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

export function BenchmarksPage() {
  const { availableFacilities, isOrgAdmin } = useCurrentFacility()

  const [defaults, setDefaults] = useState<KpiThresholdDefaults | null>(null)
  const [overrides, setOverrides] = useState<KpiThresholdsResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [msg, setMsg] = useState<{ kind: 'success' | 'error'; text: string } | null>(null)

  // '' = organization default scope; otherwise a facility id.
  const [scopeFacilityId, setScopeFacilityId] = useState<string>('')
  const [platform, setPlatform] = useState<string>('google_ads')

  // Per-metric working drafts, keyed `${platform}:${metric}`.
  const [drafts, setDrafts] = useState<Record<string, BandDraft[]>>({})
  const [savingKey, setSavingKey] = useState<string | null>(null)

  const flash = (kind: 'success' | 'error', text: string) => {
    setMsg({ kind, text })
    setTimeout(() => setMsg(null), 3000)
  }

  const reload = () => {
    setLoading(true)
    Promise.all([saasApi.getKpiThresholdDefaults(), saasApi.getKpiThresholds()])
      .then(([d, o]) => {
        setDefaults(d)
        setOverrides(o)
        setError(null)
      })
      .catch((e) => setError(e instanceof Error ? e.message : 'Failed to load benchmarks'))
      .finally(() => setLoading(false))
  }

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
    return () => { cancelled = true }
  }, [])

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

  // Seed/refresh a metric's draft from its override (if any) else the default.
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
      flash('success', `Saved benchmark for ${metric}`)
      reload()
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
      // Drop the local draft so it re-seeds from the default/org value.
      setDrafts((d) => {
        const next = { ...d }
        delete next[draftKey(metric)]
        return next
      })
      flash('success', scopeFacilityId ? `Reverted ${metric} to org default` : `Reverted ${metric} to global default`)
      reload()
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

  return (
    <>
      <PageBar
        eyebrow="10 · Benchmarks"
        title="Benchmarks"
        tag="Define what 'good' and 'bad' mean for your metrics. Used by the AI Analyst, Pulse, and every dashboard."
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

      {/* Scope + platform selectors */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon"><Icon name="settings" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">Scope</div>
            <h3 className="card-title">Whose benchmarks?</h3>
            <p className="card-sub">
              Organization defaults apply everywhere. A facility can optionally override any
              metric — otherwise it inherits the org value.
            </p>
          </div>
        </div>
        <div className="form-grid">
          <div className="field">
            <label>Scope</label>
            {isOrgAdmin && facilityOptions.length > 0 ? (
              <FacilitySelect
                options={facilityOptions}
                value={scopeFacilityId}
                onChange={setScopeFacilityId}
                unmappedLabel="Organization default"
                ariaLabel="Benchmark scope"
              />
            ) : (
              <input value="Organization default" disabled />
            )}
            <span className="field-help">
              {scopeFacilityId
                ? 'Editing this facility. Blank fields fall back to the org / global value.'
                : 'Editing organization-wide defaults.'}
            </span>
          </div>
          <div className="field">
            <label>Platform</label>
            <select value={platform} onChange={(e) => setPlatform(e.target.value)}>
              {PLATFORMS.map((p) => (
                <option key={p.id} value={p.id}>{p.label}</option>
              ))}
            </select>
          </div>
        </div>
      </div>

      {/* Per-metric band editors */}
      {loading || !defaults ? (
        <div style={{ display: 'flex', justifyContent: 'center', padding: 40 }}>
          <Loader2 className="animate-spin" />
        </div>
      ) : metrics.length === 0 ? (
        <div className="card"><p className="card-sub">No metrics defined for this platform.</p></div>
      ) : (
        metrics.map((metric) => {
          const def = defaults[platform][metric]
          const ov = overrideFor(metric)
          const key = draftKey(metric)
          const draft = getDraft(metric)
          const isCustomized = Boolean(ov)
          return (
            <div className="card" key={metric}>
              <div className="card-head">
                <div className="card-titles">
                  <div className="card-eyebrow">
                    {def?.unit || ''}{def?.direction ? ` · ${def.direction.replace(/_/g, ' ')}` : ''}
                  </div>
                  <h3 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    {metric}
                    {isCustomized && (
                      <span
                        className="preview-chip"
                        style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
                      >
                        Customized
                      </span>
                    )}
                  </h3>
                  {def?.rationale && <p className="card-sub">{def.rationale}</p>}
                </div>
                <div className="card-aside" style={{ display: 'flex', gap: 8 }}>
                  {isCustomized && (
                    <button
                      className="btn btn-ghost btn-sm"
                      onClick={() => handleReset(metric)}
                      disabled={savingKey === key}
                    >
                      {scopeFacilityId ? 'Reset to org' : 'Reset to global'}
                    </button>
                  )}
                  <button
                    className="btn btn-primary btn-sm"
                    onClick={() => handleSave(metric)}
                    disabled={savingKey === key}
                  >
                    {savingKey === key ? <Loader2 size={13} className="animate-spin" /> : <Icon name="save" size={13} />}
                    Save
                  </button>
                </div>
              </div>

              <div className="benchmark-bands">
                {draft.map((b) => {
                  const ghost = def?.bands.find((g) => g.tier === b.tier)
                  return (
                    <div className="benchmark-band-row" key={b.tier}>
                      <span
                        className="benchmark-band-tier"
                        style={{ color: TIER_TOKEN[b.tier], fontWeight: 600, minWidth: 84 }}
                      >
                        {TIER_LABEL[b.tier]}
                      </span>
                      <label className="benchmark-band-field">
                        <span>min</span>
                        <input
                          type="number"
                          value={b.min}
                          placeholder={ghost?.min == null ? '—∞' : String(ghost.min)}
                          onChange={(e) => setBandField(metric, b.tier, 'min', e.target.value)}
                        />
                      </label>
                      <label className="benchmark-band-field">
                        <span>max</span>
                        <input
                          type="number"
                          value={b.max}
                          placeholder={ghost?.max == null ? '+∞' : String(ghost.max)}
                          onChange={(e) => setBandField(metric, b.tier, 'max', e.target.value)}
                        />
                      </label>
                      <label className="benchmark-band-field grow">
                        <span>label</span>
                        <input
                          type="text"
                          value={b.label}
                          placeholder={ghost?.label || ''}
                          onChange={(e) => setBandField(metric, b.tier, 'label', e.target.value)}
                        />
                      </label>
                    </div>
                  )
                })}
              </div>
              <p className="field-help" style={{ marginTop: 8 }}>
                Bands are inclusive on min, exclusive on max. Leave a bound blank for open-ended
                (−∞ / +∞). Empty fields show the global default as a placeholder.
              </p>
            </div>
          )
        })
      )}
    </>
  )
}
