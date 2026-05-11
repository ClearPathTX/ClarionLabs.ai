import type { AnalystBlock, BlockType, MessagePart } from '../../types/analystBlocks'

/**
 * Inverted-pyramid priority — most important first.
 *
 * Slot 0  — Conversational opener ("Here are my thoughts on...")
 * Slot 1  — KeyTakeaways slab (Clarion's read; the verdict)
 * Slot 2  — Conversational bridge ("To support my read, here's...")
 * Slot 3  — KPI tiles (headline numbers)
 * Slot 4  — Chart (trend / comparison visualization)
 * Slot 5  — Free-form narrative / interpretation prose
 * Slot 6+ — Collapsed supporting evidence (tables, recommendations,
 *           data summary, methodology callouts)
 * Slot 11 — Conversational outro ("What would you like to dig into next?")
 * Slot 12 — Follow-up chips
 *
 * Headline / Comparison / Trend blocks are hoisted to the floating hero
 * above the chat stream by `findHeroBlock` in ChatStream.tsx and filtered
 * OUT of the in-bubble parts by `extractPartsExcludingHero`. They don't
 * need a slot here — but the entries are kept so Record<BlockType, ...>
 * exhaustiveness holds when the filter ever misses (defensive). Assigning
 * them a very high slot means if they ever leak through they land at the
 * bottom rather than above the takeaways.
 */
const TYPE_PRIORITY: Record<BlockType | 'text', number> = {
  conversational_opener: 0,
  takeaways: 1,
  conversational_bridge: 2,
  kpi: 3,
  chart: 4,
  text: 5, // narrative
  table: 6,
  recommendations: 7,
  data_summary: 8,
  methodology_callout: 9,
  conversational_outro: 10,
  // Hoisted to floating hero; if these leak into the bubble they land
  // at the bottom rather than above the verdict.
  comparison_summary: 13,
  trend_summary: 13,
  headline: 13,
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
