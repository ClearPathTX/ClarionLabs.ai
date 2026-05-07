import { McIcon } from './McIcon'
import { BENMark } from '../brand/BENMark'
import type { LauncherIdentity, LauncherMetric, LauncherStatus } from './data/launcherMap'
import type { HeadlineMetric } from '../../services/commandCenterApi'

/* ============================================================
 * McLauncherCard — modules-as-doors
 * ------------------------------------------------------------
 * One component, four states. Identity (glyph + name + subtitle)
 * dominates. Status is one signal at top-right; analysis happens
 * after the click, never on the tile.
 *
 *   default          — glyph, name, subtitle, dot status
 *   with-status-line — default + one quiet supporting line
 *                      (sync monitor, call tracking)
 *   action           — tools: glyph, name, subtitle, action verb in
 *                      the footer; no status pill
 *   not-connected    — same shell, "Not connected" pill, footer
 *                      reads CONNECT
 *
 * v2.3 changes:
 *   - The status pill is now a single colored dot (no "HEALTHY/WATCH/
 *     ALERT" word). Three states: healthy=green, watch=amber, alert=red.
 *   - An optional inline `headlineMetric` prop renders in the bottom-right
 *     of the card, just above the "Open →" footer. Used by the 6 modules
 *     with a worth-showing key number (Meta CPM, Google CPL, etc.).
 *   - Inset top stripe (12px from each edge, identity color, 50% opacity)
 *     restores the card's identity badge without fighting the rounded corners.
 * ============================================================ */

interface LauncherGlyphProps {
  identityColor: string
  glyphSrc?: string
  glyphIcon?: string
  alt: string
}

/* Glyph treatment: tinted square with the brand mark or lucide icon
 * inside. Identity color tints the wrapper background; the mark itself
 * keeps its own colors (real brand) or picks up the identity color
 * for lucide glyphs. */
function LauncherGlyph({ identityColor, glyphSrc, glyphIcon, alt }: LauncherGlyphProps) {
  if (glyphSrc) {
    return (
      <div
        className="mc-launcher-glyph mc-launcher-glyph-brand"
        style={{
          // 18% tint for the brand-mark wrapper
          background: `${identityColor}1f`,
          borderColor: `${identityColor}40`,
        }}
      >
        <img src={glyphSrc} alt={alt} aria-hidden />
      </div>
    )
  }
  /* B.E.N. Shielded Aperture — renders as a brand mark (own colors),
   * not a monochrome lucide icon. Sized to fill the glyph box. */
  if (glyphIcon === 'ben-mark') {
    return (
      <div
        className="mc-launcher-glyph mc-launcher-glyph-brand"
        style={{
          background: 'rgba(0,195,180,0.14)',
          borderColor: 'rgba(0,195,180,0.25)',
        }}
      >
        <BENMark size={30} />
      </div>
    )
  }
  return (
    <div
      className="mc-launcher-glyph mc-launcher-glyph-icon"
      style={{
        background: `${identityColor}1f`,
        borderColor: `${identityColor}40`,
        color: identityColor,
      }}
    >
      <McIcon name={glyphIcon ?? 'activity'} size={20} />
    </div>
  )
}

export interface McLauncherCardProps {
  /** Module name (live config title). */
  name: string
  /** Identity + state from launcherMap. */
  identity: LauncherIdentity
  /** Effective status — resolved at the grid level from briefs/metrics
   *  and passed in. Falls back to identity.status when not provided. */
  status?: LauncherStatus
  /** Inline headline metric for the bottom-right of the card. Comes from
   *  the resolver (today's brief.headline_metric or the supplemental
   *  state-of-business module_metrics map). */
  metric?: HeadlineMetric | null
  /** Click handler — typically navigates to the module's route. */
  onClick?: () => void
}

/* ─────────────────────────────────────────────────────────────
 * Legacy inline metric block — used by the wider 2x1/3x1 tiles
 * (e.g. when a module is configured with `tileSize` + `metric` in
 * launcherMap). Lives in the body row alongside the title block.
 * The v2.3 headline-metric (HeadlineMetric type) renders separately
 * in the foot row, see <FooterMetric /> below.
 * ───────────────────────────────────────────────────────────── */
function LauncherMetricBlock({ metric }: { metric: LauncherMetric }) {
  const deltaIcon =
    metric.deltaDir === 'good-up' || metric.deltaDir === 'bad-up'
      ? 'arrow-up-right'
      : metric.deltaDir === 'good-down' || metric.deltaDir === 'bad-down'
      ? 'arrow-down-right'
      : 'arrow-right'
  return (
    <div className="mc-launcher-metric" data-deltadir={metric.deltaDir ?? 'flat'}>
      <div className="mc-launcher-metric-value">
        {metric.prefix && (
          <span className="mc-launcher-metric-prefix">{metric.prefix}</span>
        )}
        {metric.value}
        <span className="mc-launcher-metric-unit">{metric.unit}</span>
      </div>
      {metric.delta && (
        <div className="mc-launcher-metric-delta">
          <McIcon name={deltaIcon} size={11} />
          {metric.delta}
          {metric.window && (
            <span className="mc-launcher-metric-window">{metric.window}</span>
          )}
        </div>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────
 * v2.3 footer metric — bottom-right of the card, between the
 * status dot and the "Open →" verb. Renders only when a
 * HeadlineMetric is provided. Compact: value above, label below.
 * ───────────────────────────────────────────────────────────── */
function FooterMetric({ metric }: { metric: HeadlineMetric }) {
  const formatted =
    typeof metric.value === 'number'
      ? metric.value.toLocaleString(undefined, {
          // Two decimals for currency-prefixed values, integer for the rest.
          minimumFractionDigits: metric.prefix === '$' ? 2 : 0,
          maximumFractionDigits: metric.prefix === '$' ? 2 : 1,
        })
      : String(metric.value)
  return (
    <div className="mc-launcher-foot-metric" aria-label={`${metric.label}: ${formatted}`}>
      <div className="mc-launcher-foot-metric-value">
        {metric.prefix && (
          <span className="mc-launcher-foot-metric-prefix">{metric.prefix}</span>
        )}
        {formatted}
        {metric.suffix && (
          <span className="mc-launcher-foot-metric-suffix">{metric.suffix}</span>
        )}
      </div>
      <div className="mc-launcher-foot-metric-label">{metric.label}</div>
    </div>
  )
}

export function McLauncherCard({
  name,
  identity,
  status: statusProp,
  metric: metricProp,
  onClick,
}: McLauncherCardProps) {
  const isAction = identity.state === 'action'
  const isNotConnected = identity.state === 'not-connected'

  // v2.3 status-dot policy: only render the dot when the module has a
  // real operational signal driving it. Tools like Database / Tasks /
  // Messages / SMS Inbox have no failure state, so a green dot there is
  // meaningless reassurance. The launcher map opts each module in via
  // `briefKey` (daily Clarion brief) or `metricKey` (supplemental health
  // metric). Action-state and not-connected cards never get a dot.
  const hasStatusSignal =
    !isAction &&
    !isNotConnected &&
    Boolean(identity.briefKey || identity.metricKey)

  const status: LauncherStatus = isNotConnected
    ? 'not-connected'
    : statusProp ?? identity.status ?? 'healthy'
  const tileSize = identity.tileSize ?? '1x1'
  const showLegacyMetric = tileSize !== '1x1' && identity.metric != null

  const handleKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (!onClick) return
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      onClick()
    }
  }

  const footerLabel = isNotConnected
    ? 'Connect'
    : isAction
    ? identity.actionVerb ?? 'Open'
    : 'Open'

  return (
    <div
      className="mc-launcher"
      role="button"
      tabIndex={0}
      data-state={identity.state}
      data-status={status}
      data-tile-size={tileSize}
      style={{ ['--identity' as string]: identity.identityColor }}
      onClick={onClick}
      onKeyDown={handleKeyDown}
    >
      <div className="mc-launcher-head">
        <LauncherGlyph
          identityColor={identity.identityColor}
          glyphSrc={identity.glyphSrc}
          glyphIcon={identity.glyphIcon}
          alt={`${name} icon`}
        />
        {hasStatusSignal && (
          <span
            className="mc-launcher-dot"
            data-status={status}
            aria-label={`Status: ${status}`}
            title={
              status === 'alert'
                ? 'Needs attention'
                : status === 'watch'
                ? 'Watch'
                : status === 'not-connected'
                ? 'Not connected'
                : 'Healthy'
            }
          />
        )}
      </div>

      {/* v2.3a: title + metric share a single row so adding a metric
          doesn't push the title up and create height drift across cards.
          Title block on the left, metric (when present) on the right,
          both vertically centered. Cards without a metric just have the
          title block — same vertical footprint as cards with one. */}
      <div className="mc-launcher-body">
        <div className="mc-launcher-body-text">
          <div className="mc-launcher-name">{name}</div>
          <div className="mc-launcher-subtitle">{identity.subtitle}</div>
          {identity.state === 'with-status-line' && identity.statusLine && (
            <div className="mc-launcher-statusline">{identity.statusLine}</div>
          )}
        </div>
        {showLegacyMetric && identity.metric && (
          <LauncherMetricBlock metric={identity.metric} />
        )}
        {metricProp && !showLegacyMetric && (
          <FooterMetric metric={metricProp} />
        )}
      </div>

      <div className="mc-launcher-foot">
        <span className="mc-launcher-action">
          {footerLabel}
          <McIcon name="arrow-right" size={11} />
        </span>
      </div>
    </div>
  )
}

export default McLauncherCard
