import type { ReactNode } from 'react'
import type { KeyTakeawaysBlock, ValueFormat } from '../../../types/analystBlocks'
import { PinButton } from '../PinButton'
import { DrillableValue } from './DrillableValue'

// Match $-prefixed currency, %-suffixed percent, or bare numbers (with
// optional thousands separators / decimals). Order matters: currency and
// percent share digit prefixes, so we check tokenized matches and decide
// the format from the matched substring.
const NUMERIC_RE = /(\$\d[\d,.]*|\d[\d,.]*%|\d[\d,.]*)/g

function detectFormatFromMatch(s: string): ValueFormat {
  if (s.startsWith('$')) return 'currency'
  if (s.endsWith('%')) return 'percent'
  return 'number'
}

function shorten(s: string, max = 50): string {
  const t = s.trim()
  return t.length <= max ? t : t.slice(0, max - 1).trimEnd() + '…'
}

/**
 * Walk a takeaway string and replace numeric matches with DrillableValue
 * spans, leaving the rest as plain text. Returns a flat list of nodes.
 */
function instrumentTakeaway(
  text: string,
  blockId: string,
  sourceMessageId: number | undefined,
): ReactNode[] {
  const shortLabel = shorten(text)
  const out: ReactNode[] = []
  let lastIndex = 0
  let matchIndex = 0
  // Reset regex state — global regex literals are stateful across calls.
  const re = new RegExp(NUMERIC_RE.source, 'g')
  let m: RegExpExecArray | null
  while ((m = re.exec(text)) !== null) {
    if (m.index > lastIndex) {
      out.push(text.slice(lastIndex, m.index))
    }
    const matched = m[0]
    out.push(
      <DrillableValue
        key={`drill-${matchIndex}`}
        payload={{
          block_id: blockId,
          message_id: sourceMessageId,
          value: matched,
          label: shortLabel,
          format: detectFormatFromMatch(matched),
          source_block_kind: 'takeaways',
        }}
      >
        {matched}
      </DrillableValue>,
    )
    lastIndex = m.index + matched.length
    matchIndex += 1
    // Defensive: zero-length match shouldn't happen with this regex, but
    // guard anyway.
    if (m.index === re.lastIndex) re.lastIndex += 1
  }
  if (lastIndex < text.length) {
    out.push(text.slice(lastIndex))
  }
  return out.length > 0 ? out : [text]
}

/**
 * Key Takeaways slab — the inverted-pyramid lead. Renders Clarion's read
 * as a slightly more emphatic slab than the default `.cla-block`: same
 * rounded chrome, a subtle accent left-border, and a louder eyebrow with
 * a literal bullet (●) glyph rather than the dot+halo pattern used by
 * `.cla-eyebrow`. The verdict line sits above the bullet list as a
 * one-line summary; the bullets are the supporting points.
 *
 * `SectionHeader` is intentionally not used here — its eyebrow CSS class
 * is hard-coded to `.cla-eyebrow`, and the takeaways slab needs a
 * stronger eyebrow treatment.
 */
export function KeyTakeawaysBlockView({
  block,
  projectId,
  sourceMessageId,
  sourceConversationId,
}: {
  block: KeyTakeawaysBlock
  projectId: number | null
  sourceMessageId?: number
  sourceConversationId?: number
}) {
  return (
    <div
      className="cla-block cla-takeaways"
      data-block-id={block.block_id}
      data-intent={block.intent}
    >
      <div className="cla-block-head">
        <div className="cla-block-head-l">
          <span className="cla-takeaways-eyebrow">CLARION&rsquo;S READ</span>
          <h3 className="cla-block-title">{block.title || 'Key Takeaways'}</h3>
          {block.subtitle ? <p className="cla-block-sub">{block.subtitle}</p> : null}
        </div>
        <div className="cla-block-head-r">
          <PinButton
            block={block}
            projectId={projectId}
            sourceMessageId={sourceMessageId}
            sourceConversationId={sourceConversationId}
          />
        </div>
      </div>
      {block.verdict ? (
        <p className="cla-takeaways-verdict">{block.verdict}</p>
      ) : null}
      {block.takeaways.length > 0 ? (
        <ul className="cla-takeaways-list">
          {block.takeaways.map((t, i) => (
            <li key={i}>{instrumentTakeaway(t, block.block_id, sourceMessageId)}</li>
          ))}
        </ul>
      ) : null}
    </div>
  )
}
