import type { AnalystBlock, BlockType, MessagePart } from '../../types/analystBlocks'

/**
 * Inverted-pyramid priority — most important first.
 *
 * Slot 0  — KeyTakeaways slab (Clarion's read; always lead with the verdict)
 * Slot 1  — Comparison / Trend summary hero, or the legacy Headline hero
 * Slot 2  — Free-form narrative / prose
 * Slot 3+ — Supporting evidence (KPIs, charts, tables, recommendations,
 *           data summary, methodology callouts)
 *
 * The 'text' slot sits between the hero block and the supporting evidence
 * so a streamed paragraph reads as the connective tissue between the
 * verdict and the receipts, rather than getting buried at the bottom.
 *
 * Phase 1 Track B's `methodology_callout` lands at the bottom alongside
 * data_summary — it's a caveat about the data, not the data itself, so it
 * reads best as a footnote after the supporting evidence.
 */
const TYPE_PRIORITY: Record<BlockType | 'text', number> = {
  takeaways: 0,
  comparison_summary: 1,
  trend_summary: 1,
  headline: 1,
  text: 2, // narrative
  kpi: 3,
  chart: 4,
  table: 5,
  recommendations: 6,
  data_summary: 7,
  methodology_callout: 8,
  // Phase 5 Track C1 — follow_up_chips renders inside MessageBubble, not
  // via BlockDispatcher, so this slot is effectively a no-op. We still
  // need the entry so Record<BlockType, ...> exhaustiveness holds.
  follow_up_chips: 9,
}

/**
 * Reorder a message's parts into inverted-pyramid layout. Stable sort —
 * within the same priority class, insertion order is preserved (so a
 * narrative interleaved between blocks during stream stays put relative
 * to its peers).
 *
 * Pure function. No mutation of inputs.
 */
export function sortPartsByPyramid(parts: MessagePart[]): MessagePart[] {
  return parts
    .map((p, i) => ({ p, i }))
    .sort((a, b) => {
      const pa =
        a.p.kind === 'text'
          ? TYPE_PRIORITY.text
          : TYPE_PRIORITY[(a.p.block as AnalystBlock).block_type]
      const pb =
        b.p.kind === 'text'
          ? TYPE_PRIORITY.text
          : TYPE_PRIORITY[(b.p.block as AnalystBlock).block_type]
      if (pa !== pb) return pa - pb
      return a.i - b.i
    })
    .map((x) => x.p)
}
