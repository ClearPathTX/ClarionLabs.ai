import { Info, AlertTriangle, AlertOctagon } from 'lucide-react'
import type {
  MethodologyCalloutBlock,
  MethodologySeverity,
} from '../../../types/analystBlocks'

/**
 * Methodology callout — auto-surfaced data-quality caveat.
 *
 * Phase 1 Track B. Rendered alongside other blocks in the assistant message
 * stream. Severity drives the chip tone:
 *   info     -> info  (blue)  — neutral context
 *   warn     -> warn  (amber) — actionable but not breaking
 *   critical -> bad   (red)   — affects answer reliability
 *
 * Per the Logo Polarity memory rule, never hardcode #ffffff. All colors
 * derive from `var(--accent-line)`, `var(--ink)`, `var(--ink-soft)` and
 * the `data-tone` token on `.cla-pill-status`.
 */

type Tone = 'good' | 'warn' | 'bad' | 'info' | 'mute'

function toneFor(severity: MethodologySeverity): Tone {
  if (severity === 'critical') return 'bad'
  if (severity === 'warn') return 'warn'
  return 'info'
}

function iconFor(severity: MethodologySeverity) {
  if (severity === 'critical') return <AlertOctagon size={13} />
  if (severity === 'warn') return <AlertTriangle size={13} />
  return <Info size={13} />
}

function platformLabel(platform: string): string {
  switch (platform) {
    case 'google_ads':
      return 'Google Ads'
    case 'meta_ads':
      return 'Meta Ads'
    case 'salesforce':
      return 'Salesforce'
    case 'ctm':
      return 'CTM'
    case 'power_dialer':
      return 'Power Dialer'
    default:
      return platform
  }
}

export function MethodologyCalloutBlockView({
  block,
}: {
  block: MethodologyCalloutBlock
  // accept-and-ignore to match BlockDispatcherProps shape
  projectId?: number | null
  sourceMessageId?: number
  sourceConversationId?: number
}) {
  const tone = toneFor(block.severity)

  return (
    <div
      className="cla-pill-status"
      data-tone={tone}
      data-block-id={block.block_id}
      data-trigger-rule={block.trigger_rule}
      style={{
        alignSelf: 'flex-start',
        padding: '8px 12px',
        marginTop: 10,
        gap: 8,
        fontSize: 11,
        letterSpacing: '0.04em',
        textTransform: 'none',
        fontFamily: "'Inter', sans-serif",
        fontWeight: 500,
        display: 'inline-flex',
        alignItems: 'flex-start',
        maxWidth: '100%',
        // Use design tokens for any non-tone-bound styling. The
        // .cla-pill-status data-tone variants supply background/border/color.
        color: 'var(--ink)',
      }}
    >
      <span style={{ marginTop: 1, flexShrink: 0 }}>{iconFor(block.severity)}</span>
      <span style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
        <span
          style={{
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 9.5,
            fontWeight: 700,
            letterSpacing: '0.16em',
            textTransform: 'uppercase',
            color: 'var(--ink-soft)',
          }}
        >
          {platformLabel(block.platform)} · methodology
        </span>
        <span style={{ color: 'var(--ink)', lineHeight: 1.45 }}>{block.body}</span>
      </span>
    </div>
  )
}
