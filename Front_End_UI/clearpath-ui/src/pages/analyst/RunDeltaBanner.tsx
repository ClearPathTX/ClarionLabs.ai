/**
 * RunDeltaBanner — Phase 7 expansion.
 *
 * Sits above the 2-column compare view on TemplateRunDetail. Walks both
 * runs' result_blocks, matches KPI items by label, and renders a row of
 * delta chips ("Spend $12.4K → $13.9K ↑ 12%") with directional arrows
 * and tone colors driven by metric polarity (see runDeltas.ts).
 *
 * Renders nothing when no matchable KPIs are found — comparisons across
 * runs with different block types aren't useful, so the banner just
 * silently sits out.
 */
import { useMemo } from 'react'
import type { TemplateRun } from '../../services/templatesApi'
import { computeKpiDeltas, formatDeltaPct } from './runDeltas'

interface RunDeltaBannerProps {
  currentRun: TemplateRun
  previousRun: TemplateRun
}


export function RunDeltaBanner({ currentRun, previousRun }: RunDeltaBannerProps) {
  const deltas = useMemo(
    () => computeKpiDeltas(currentRun.result_blocks, previousRun.result_blocks),
    [currentRun.result_blocks, previousRun.result_blocks],
  )

  if (deltas.length === 0) return null

  return (
    <section
      className="cla-tpl-delta-banner"
      data-testid="run-delta-banner"
      aria-label="KPI deltas vs previous run"
    >
      <div className="cla-tpl-delta-banner-head">
        <h3 className="cla-tpl-delta-banner-title">
          vs previous run
        </h3>
        <span className="cla-tpl-delta-banner-subtitle">
          {deltas.length} matched KPI{deltas.length === 1 ? '' : 's'}
        </span>
      </div>
      <ul className="cla-tpl-delta-list" role="list">
        {deltas.map((d) => {
          const pct = formatDeltaPct(d)
          return (
            <li
              key={d.label}
              className="cla-tpl-delta-chip"
              data-tone={d.tone}
              data-testid={`run-delta-chip-${d.label.toLowerCase().replace(/\s+/g, '-')}`}
              title={`${d.label}: ${d.previous} → ${d.current}`}
            >
              <span className="cla-tpl-delta-chip-label">{d.label}</span>
              <span className="cla-tpl-delta-chip-values">
                <span className="cla-tpl-delta-chip-prev">{d.previous}</span>
                <span className="cla-tpl-delta-chip-arrow">→</span>
                <span className="cla-tpl-delta-chip-curr">{d.current}</span>
              </span>
              {pct ? (
                <span className="cla-tpl-delta-chip-pct">{pct}</span>
              ) : null}
            </li>
          )
        })}
      </ul>
    </section>
  )
}

export default RunDeltaBanner
