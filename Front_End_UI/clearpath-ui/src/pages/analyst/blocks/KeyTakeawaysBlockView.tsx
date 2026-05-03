import type { KeyTakeawaysBlock } from '../../../types/analystBlocks'
import { PinButton } from '../PinButton'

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
            <li key={i}>{t}</li>
          ))}
        </ul>
      ) : null}
    </div>
  )
}
