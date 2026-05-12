import type { AnalystBlock, BlockType, MessagePart } from '../../types/analystBlocks'

/**
 * Inverted-pyramid priority — most important first.
 *
 * Slot 0  — Hero verdict (headline / comparison_summary / trend_summary)
 *           — anchored to the response it explains; one per assistant message
 * Slot 1  — Conversational opener ("Here are my thoughts on...")
 * Slot 2  — KeyTakeaways slab (the supporting bullets under the verdict)
 * Slot 3  — Conversational bridge ("To support my read, here's...")
 * Slot 4  — KPI tiles (headline numbers)
 * Slot 5  — Chart
 * Slot 6  — Free-form narrative / interpretation prose
 * Slot 7+ — Collapsed supporting evidence (tables, recommendations,
 *           data summary, methodology callouts)
 * Slot 11 — Conversational outro ("What would you like to dig into next?")
 * Slot 12 — Follow-up chips
 */
const TYPE_PRIORITY: Record<BlockType | 'text', number> = {
  // Hero verdict — first thing in each response.
  headline: 0,
  comparison_summary: 0,
  trend_summary: 0,
  conversational_opener: 1,
  takeaways: 2,
  conversational_bridge: 3,
  kpi: 4,
  chart: 5,
  text: 6, // narrative
  table: 7,
  recommendations: 8,
  data_summary: 9,
  methodology_callout: 10,
  conversational_outro: 11,
  // Phase 5 Track C1 — follow_up_chips renders inside MessageBubble, not
  // via BlockDispatcher, so this slot is effectively a no-op. We still
  // need the entry so Record<BlockType, ...> exhaustiveness holds.
  follow_up_chips: 12,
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
