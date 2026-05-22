import { Check, Loader2, ScanSearch, X } from 'lucide-react'
import type { VOBParsePDFResponse } from '../../services/crmApi'

interface ParsedFieldsReviewPanelProps {
  result: VOBParsePDFResponse
  applying: boolean
  onApply: () => void
  onDiscard: () => void
  // When true (biller portal), lead_updates are NOT applied server-side —
  // we still show them so the biller can see what got skipped.
  leadUpdatesDeferred?: boolean
}

// Shared review surface for parsed VOB PDFs. Rendered after parse-pdf
// returns, before apply-parsed is called. Renders inline (not a floating
// modal) so it slots into either drawer's body.
export function ParsedFieldsReviewPanel({
  result,
  applying,
  onApply,
  onDiscard,
  leadUpdatesDeferred,
}: ParsedFieldsReviewPanelProps) {
  const hasVobUpdates = Object.keys(result.vob_updates).length > 0
  const hasLeadUpdates = Object.keys(result.lead_updates).length > 0
  const nothingToApply = !hasVobUpdates && !hasLeadUpdates

  return (
    <div className="rounded-xl border border-violet-500/30 bg-violet-500/5 p-4 space-y-3">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <ScanSearch className="w-4 h-4 text-violet-400" />
          <span className="text-sm font-semibold text-(--ink)">Parsed VOB Fields</span>
        </div>
        <button
          type="button"
          onClick={onDiscard}
          aria-label="Discard parsed fields"
          className="p-1 text-(--ink-mute) hover:text-(--ink)"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <div className="flex items-center gap-2">
        <span
          className={`text-[10px] font-medium px-2 py-0.5 rounded-full ${
            result.parse_quality === 'full'
              ? 'bg-emerald-500/10 text-emerald-400'
              : result.parse_quality === 'partial'
              ? 'bg-amber-500/10 text-amber-400'
              : 'bg-red-500/10 text-red-400'
          }`}
        >
          {result.parse_quality.toUpperCase()}
        </span>
        <span className="text-[10px] text-(--ink-mute)">
          {result.fields_extracted} fields with values
        </span>
      </div>

      {result.error && <p className="text-xs text-(--crit)">{result.error}</p>}

      {hasVobUpdates && (
        <div>
          <p className="text-[10px] uppercase tracking-wider text-(--ink-mute) mb-1.5">
            VOB Record Updates
          </p>
          <div className="space-y-1">
            {Object.entries(result.vob_updates).map(([col, val]) => (
              <div
                key={col}
                className="flex items-center justify-between py-1 px-2 bg-(--surface-2) rounded-lg text-xs"
              >
                <span className="text-(--ink-mute) w-32 shrink-0">{col.replace(/_/g, ' ')}</span>
                <span className="text-(--ink) text-right truncate">{String(val)}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {hasLeadUpdates && (
        <div>
          <p className="text-[10px] uppercase tracking-wider text-(--ink-mute) mb-1.5">
            Lead Updates
            {leadUpdatesDeferred && (
              <span className="ml-2 normal-case tracking-normal text-amber-400">
                — saved for manager review (not applied to the lead)
              </span>
            )}
          </p>
          <div className="space-y-1">
            {Object.entries(result.lead_updates).map(([col, val]) => (
              <div
                key={col}
                className="flex items-center justify-between py-1 px-2 bg-(--surface-2) rounded-lg text-xs"
              >
                <span className="text-(--ink-mute) w-32 shrink-0">{col.replace(/_/g, ' ')}</span>
                <span className="text-(--ink) text-right truncate">{String(val)}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {Object.entries(result.sections).filter(([, fields]) =>
        Object.values(fields).some((v) => v),
      ).length > 0 && (
        <details className="text-xs">
          <summary className="text-(--ink-mute) cursor-pointer hover:text-(--ink) py-1">
            View all extracted fields ({result.fields_extracted} with values)
          </summary>
          <div className="mt-2 space-y-2 max-h-60 overflow-y-auto">
            {Object.entries(result.sections).map(([section, fields]) => {
              const filled = Object.entries(fields).filter(([, v]) => v)
              if (filled.length === 0) return null
              return (
                <div key={section}>
                  <p className="text-[10px] uppercase tracking-wider text-violet-400 mb-1">
                    {section.replace(/_/g, ' ')}
                  </p>
                  {filled.map(([key, val]) => (
                    <div key={key} className="flex items-center justify-between py-0.5 px-2">
                      <span className="text-(--ink-mute)">{key.replace(/_/g, ' ')}</span>
                      <span className="text-(--ink) text-right truncate max-w-[180px]">{val}</span>
                    </div>
                  ))}
                </div>
              )
            })}
          </div>
        </details>
      )}

      <div className="flex items-center gap-2 pt-1">
        <button
          type="button"
          onClick={onApply}
          disabled={applying || nothingToApply}
          className="flex-1 flex items-center justify-center gap-2 py-2 text-sm font-medium rounded-xl bg-violet-500 text-white hover:bg-violet-600 transition-colors disabled:opacity-50"
        >
          {applying ? <Loader2 className="w-4 h-4 animate-spin" /> : <Check className="w-4 h-4" />}
          {applying ? 'Applying…' : 'Apply Fields'}
        </button>
        <button
          type="button"
          onClick={onDiscard}
          className="px-4 py-2 text-sm font-medium rounded-xl border border-(--hairline-2) text-(--ink-soft) hover:bg-(--surface-3)/30 transition-colors"
        >
          Discard
        </button>
      </div>
    </div>
  )
}
