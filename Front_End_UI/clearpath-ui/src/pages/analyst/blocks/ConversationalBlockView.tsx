import type {
  ConversationalBridgeBlock,
  ConversationalOpenerBlock,
  ConversationalOutroBlock,
} from '../../../types/analystBlocks'

/**
 * Conversational frame blocks — three soft narrative lines that wrap the
 * structured answer so the response reads like a thought rather than a
 * dashboard. Opener sits above the takeaways, bridge between the verdict
 * and the supporting evidence, outro just above the follow-up chip row.
 *
 * Each block renders its `body` text directly. Reveal pacing is owned by
 * the deliberate-reveal animator in AnalystV3.tsx — the per-character
 * typewriter that used to live here was removed because it stacked
 * awkwardly on top of the block-level stagger and made the response feel
 * laggy. The animator's CSS fade-in carries the entrance now.
 */

export function ConversationalOpenerView({
  block,
}: {
  block: ConversationalOpenerBlock
}) {
  return (
    <p className="cla-conversational cla-conversational-opener">
      {block.body}
    </p>
  )
}

export function ConversationalBridgeView({
  block,
}: {
  block: ConversationalBridgeBlock
}) {
  return (
    <p className="cla-conversational cla-conversational-bridge">
      {block.body}
    </p>
  )
}

export function ConversationalOutroView({
  block,
}: {
  block: ConversationalOutroBlock
}) {
  return (
    <p className="cla-conversational cla-conversational-outro">
      {block.body}
    </p>
  )
}
