/**
 * runDeltas.ts — Phase 7 expansion helper.
 *
 * Pure computation: given two template-runs' `result_blocks`, finds matching
 * KPI items by label and computes deltas. Used by `<RunDeltaBanner>` on
 * TemplateRunDetail's compare view. Zero DOM imports.
 *
 * "Matching" is label-based — KpiBlock items use human labels like "Spend",
 * "CPL", "Conv. rate", and the same template tends to produce the same
 * labels across runs because the underlying analyst tool emits canonical
 * labels for each metric. We match by lowercased trimmed label.
 *
 * Metric polarity (lower-is-better vs higher-is-better) is encoded inline.
 * For unknown metrics we leave the tone neutral so we never lie about which
 * direction is good — only assert it when we're confident.
 */

export type DeltaTone = 'good' | 'bad' | 'neutral'

export interface KpiDelta {
  label: string
  /** Raw value strings as rendered by the KPI block. */
  current: string
  previous: string
  /** Numeric values parsed from current / previous, if parseable. */
  currentNum: number | null
  previousNum: number | null
  /** Absolute delta as a number, when both sides parsed. */
  deltaNum: number | null
  /** Percent change (currentNum vs previousNum), when both parse and
   *  previous is non-zero. Sign carries direction. */
  deltaPct: number | null
  /** 'up' / 'down' / 'flat' / null. */
  direction: 'up' | 'down' | 'flat' | null
  tone: DeltaTone
}

interface KpiBlockShape {
  block_type: string
  items?: Array<{ label?: string; value?: string }>
}

/** Lowered-cased label fragments → polarity. */
const LOWER_IS_BETTER = [
  'spend', 'cost', 'cpa', 'cpl', 'cpc', 'cpm',
  'bounce', 'unsubscribe', 'churn',
]
const HIGHER_IS_BETTER = [
  'revenue', 'roas', 'roi', 'conv', 'conversion',
  'ctr', 'click-through', 'open rate', 'engagement',
  'sessions', 'visits', 'leads', 'signup', 'admits',
]


function inferPolarity(label: string): 'lower' | 'higher' | 'neutral' {
  const lc = label.toLowerCase()
  for (const hit of LOWER_IS_BETTER) {
    if (lc.includes(hit)) return 'lower'
  }
  for (const hit of HIGHER_IS_BETTER) {
    if (lc.includes(hit)) return 'higher'
  }
  return 'neutral'
}


/** Parse "$37,669.42" / "8.11%" / "53.19" → number. Returns null when
 *  the string holds nothing parseable. */
function parseNumeric(raw: string | undefined | null): number | null {
  if (raw == null) return null
  const cleaned = String(raw).replace(/[,$\s%]/g, '').replace(/[^0-9.\-+eE]/g, '')
  if (cleaned === '' || cleaned === '-' || cleaned === '+') return null
  const n = Number(cleaned)
  return Number.isFinite(n) ? n : null
}


function direction(current: number, previous: number): 'up' | 'down' | 'flat' {
  if (current > previous) return 'up'
  if (current < previous) return 'down'
  return 'flat'
}


function toneFor(
  dir: 'up' | 'down' | 'flat',
  polarity: 'lower' | 'higher' | 'neutral',
): DeltaTone {
  if (dir === 'flat' || polarity === 'neutral') return 'neutral'
  if (polarity === 'higher') return dir === 'up' ? 'good' : 'bad'
  return dir === 'down' ? 'good' : 'bad'
}


function extractKpiItems(
  blocks: unknown[] | null | undefined,
): Array<{ label: string; value: string }> {
  if (!Array.isArray(blocks)) return []
  const out: Array<{ label: string; value: string }> = []
  for (const b of blocks) {
    if (!b || typeof b !== 'object') continue
    const shape = b as KpiBlockShape
    if (shape.block_type !== 'kpi') continue
    if (!Array.isArray(shape.items)) continue
    for (const item of shape.items) {
      if (item && typeof item.label === 'string' && typeof item.value === 'string') {
        out.push({ label: item.label, value: item.value })
      }
    }
  }
  return out
}


/** Compare two runs' `result_blocks` and emit one delta per matched KPI
 *  label. Order matches the *current* run's KPI ordering. */
export function computeKpiDeltas(
  currentBlocks: unknown[] | null | undefined,
  previousBlocks: unknown[] | null | undefined,
): KpiDelta[] {
  const current = extractKpiItems(currentBlocks)
  const previous = extractKpiItems(previousBlocks)
  if (current.length === 0 || previous.length === 0) return []
  const prevByLabel = new Map<string, string>()
  for (const p of previous) prevByLabel.set(p.label.trim().toLowerCase(), p.value)

  const out: KpiDelta[] = []
  for (const c of current) {
    const key = c.label.trim().toLowerCase()
    const prev = prevByLabel.get(key)
    if (prev === undefined) continue
    const currentNum = parseNumeric(c.value)
    const previousNum = parseNumeric(prev)
    let deltaNum: number | null = null
    let deltaPct: number | null = null
    let dir: 'up' | 'down' | 'flat' | null = null
    if (currentNum != null && previousNum != null) {
      deltaNum = currentNum - previousNum
      dir = direction(currentNum, previousNum)
      if (previousNum !== 0) {
        deltaPct = ((currentNum - previousNum) / Math.abs(previousNum)) * 100
      }
    }
    const polarity = inferPolarity(c.label)
    const tone: DeltaTone =
      dir != null ? toneFor(dir, polarity) : 'neutral'
    out.push({
      label: c.label,
      current: c.value,
      previous: prev,
      currentNum,
      previousNum,
      deltaNum,
      deltaPct,
      direction: dir,
      tone,
    })
  }
  return out
}


/** Format a delta percent for display: "↑ 12%" / "↓ 4%" / "flat". */
export function formatDeltaPct(d: KpiDelta): string {
  if (d.direction == null) return ''
  if (d.direction === 'flat') return 'flat'
  if (d.deltaPct == null) return d.direction === 'up' ? '↑' : '↓'
  const arrow = d.direction === 'up' ? '↑' : '↓'
  const pct = Math.abs(d.deltaPct)
  const rounded = pct < 1 ? pct.toFixed(1) : Math.round(pct)
  return `${arrow} ${rounded}%`
}
