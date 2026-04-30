/**
 * Shared visual mappings for Clarion Key Takeaways — used by SynthReport's
 * KeyTakeawaysView and the new Pulse page so the two surfaces stay visually
 * coherent.
 *
 * Two maps:
 *   - INSIGHT_STYLES: per insight category (severity color, tag bg/text)
 *   - PRIORITY_STYLES: per recommended-action priority (badge styling)
 */

export const INSIGHT_STYLES: Record<
  string,
  { border: string; tagBg: string; tagText: string; label: string }
> = {
  CRITICAL:    { border: 'border-red-500',   tagBg: 'bg-red-500/15',   tagText: 'text-red-400',   label: 'Critical Issue' },
  TREND:       { border: 'border-amber-500', tagBg: 'bg-amber-500/15', tagText: 'text-amber-400', label: 'Trend Watch' },
  STRONG:      { border: 'border-green-500', tagBg: 'bg-green-500/15', tagText: 'text-green-400', label: 'Strong Performance' },
  OPPORTUNITY: { border: 'border-cyan-500',  tagBg: 'bg-cyan-500/15',  tagText: 'text-cyan-400',  label: 'Opportunity' },
}

export const PRIORITY_STYLES: Record<string, string> = {
  HIGH:    'bg-red-500/15 text-red-400 border-red-500/20',
  MEDIUM:  'bg-amber-500/15 text-amber-400 border-amber-500/20',
  ONGOING: 'bg-cyan-500/15 text-cyan-400 border-cyan-500/20',
}
