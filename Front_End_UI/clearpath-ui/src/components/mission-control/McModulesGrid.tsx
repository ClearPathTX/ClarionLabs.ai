import { McIcon } from './McIcon'
import { McModuleCard } from './McModuleCard'
import type { CategoryKey, ModuleDecoration } from './data/demoData'

/* ============================================================
 * McModulesGrid — grouped sections of module cards
 * ------------------------------------------------------------
 * Renders one <section class="mc-mod-section"> per category.
 * Each section has a category-color accent dot, eyebrow + label,
 * and its own grid below. The wrapping <section id="mc-modules">
 * preserves the scroll target for the Modules tab in the header.
 * ============================================================ */

export interface McModuleEntry {
  /** Stable id from src/config/modules.ts. */
  id: string
  /** Display name (Module.title). */
  name: string
  /** Decoration (default + override merge handled by caller). */
  decoration: ModuleDecoration
  /** Where clicking the card should navigate (Module.path). */
  path: string
}

export interface McCategorySection {
  /** Category slug — drives accent color via CSS data-cat. */
  key: CategoryKey | string
  /** Display label ("AI Intelligence", "Analytics & Data", etc.). */
  label: string
  /** Mono eyebrow text. Defaults to derive from key. */
  eyebrow?: string
  /** Modules in this section, in render order. */
  modules: McModuleEntry[]
}

export interface McModulesGridProps {
  /** Sections to render, in order. */
  sections: McCategorySection[]
  /** Click on any module card. Receives the entry. */
  onModuleClick: (entry: McModuleEntry) => void
}

const EYEBROW_FALLBACK: Record<string, string> = {
  ai: 'Intelligence',
  analytics: 'Data & analytics',
  content: 'Creation tools',
  productivity: 'Workflow',
}

export function McModulesGrid({ sections, onModuleClick }: McModulesGridProps) {
  // Cross-section meta: total alerts/watches across all sections, shown in the
  // first section's header so the dashboard still surfaces an at-a-glance count.
  const allModules = sections.flatMap((s) => s.modules)
  const alertCount = allModules.filter((m) => m.decoration.state === 'alert').length
  const watchCount = allModules.filter((m) => m.decoration.state === 'warning').length
  const totalMeta =
    alertCount > 0
      ? `${alertCount} alert${alertCount > 1 ? 's' : ''}${
          watchCount ? ` · ${watchCount} watch` : ''
        }`
      : `${allModules.length} sources · all healthy`

  return (
    <section id="mc-modules">
      {sections.map((section, idx) => {
        const sectionAlerts = section.modules.filter(
          (m) => m.decoration.state === 'alert'
        ).length
        const sectionWatches = section.modules.filter(
          (m) => m.decoration.state === 'warning'
        ).length
        const sectionMeta =
          sectionAlerts > 0
            ? `${sectionAlerts} alert${sectionAlerts > 1 ? 's' : ''}${
                sectionWatches ? ` · ${sectionWatches} watch` : ''
              }`
            : `${section.modules.length} healthy`

        return (
          <div
            key={section.key}
            className="mc-mod-section"
            data-cat={section.key}
          >
            <div className="mc-mod-section-head">
              <div className="mc-mod-section-head-l">
                <span className="mc-mod-section-dot" />
                <div>
                  <div className="mc-mod-section-eyebrow">
                    {section.eyebrow ?? EYEBROW_FALLBACK[section.key] ?? 'Section'}
                  </div>
                  <div className="mc-mod-section-label">{section.label}</div>
                </div>
              </div>
              <div className="mc-section-head-r">
                {/* Sort pills only on first section — visual-only chrome */}
                {idx === 0 ? (
                  <>
                    <span className="mc-sort-pill on">
                      <McIcon name="alert-octagon" />
                      Urgency
                    </span>
                    <span className="mc-sort-pill">
                      <McIcon name="layout-grid" />
                      Category
                    </span>
                    <span className="mc-sort-pill">
                      <McIcon name="trending-up" />
                      Δ
                    </span>
                    <span className="mc-mod-section-meta" title={totalMeta}>
                      {totalMeta}
                    </span>
                  </>
                ) : (
                  <span className="mc-mod-section-meta">{sectionMeta}</span>
                )}
              </div>
            </div>

            <div className="mc-mods">
              {section.modules.map((m) => (
                <McModuleCard
                  key={m.id}
                  name={m.name}
                  decoration={m.decoration}
                  onClick={() => onModuleClick(m)}
                />
              ))}
            </div>
          </div>
        )
      })}
    </section>
  )
}

export default McModulesGrid
