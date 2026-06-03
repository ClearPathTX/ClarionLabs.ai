import { useEffect, useMemo, useRef, useState } from 'react'
import { X, ChevronDown, Check, Search } from 'lucide-react'
import type { LeadsAdvancedFilters } from '../../services/crmApi'

// ---------------------------------------------------------------------------
// Leads advanced-filter drawer
// ---------------------------------------------------------------------------
// A right-side drawer holding the full filter set: multi-select stage /
// source / owner (incl. "Unassigned"), three date ranges, tri-state VOB /
// admitted, and the overdue / hotlist-flag / manual-entry toggles. The parent
// owns the `LeadsAdvancedFilters` value; this component is controlled.
//
// Styling mirrors the Leads page CSS-variable palette (bg-(--surface) etc.)
// rather than the Button/Select component palette so it visually belongs to
// the page. No extra dependency — the multi-selects are small popovers.

export interface OwnerOption {
  id: number | 'unassigned'
  label: string
}

interface MultiSelectProps {
  label: string
  options: { value: string; label: string }[]
  selected: string[]
  onChange: (next: string[]) => void
  placeholder?: string
  searchable?: boolean
}

/** Compact multi-select: a trigger that opens a checkbox-list popover. */
const MultiSelect = ({ label, options, selected, onChange, placeholder = 'Any', searchable }: MultiSelectProps) => {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const onDoc = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', onDoc)
    return () => document.removeEventListener('mousedown', onDoc)
  }, [open])

  const toggle = (value: string) => {
    if (selected.includes(value)) onChange(selected.filter(v => v !== value))
    else onChange([...selected, value])
  }

  const filtered = useMemo(() => {
    if (!searchable || !query.trim()) return options
    const q = query.toLowerCase()
    return options.filter(o => o.label.toLowerCase().includes(q))
  }, [options, query, searchable])

  const summary = selected.length === 0
    ? placeholder
    : selected.length === 1
      ? (options.find(o => o.value === selected[0])?.label ?? selected[0])
      : `${selected.length} selected`

  return (
    <div ref={ref} className="relative">
      <label className="block text-[10px] uppercase tracking-wider text-(--ink-mute) font-medium mb-1">{label}</label>
      <button
        type="button"
        onClick={() => setOpen(o => !o)}
        className="w-full flex items-center justify-between gap-2 px-3 py-2 rounded-lg bg-(--surface) border border-(--hairline) text-xs text-(--ink) hover:border-(--hairline-2)/60 transition-colors"
      >
        <span className={selected.length ? 'text-(--ink)' : 'text-(--ink-mute)'}>{summary}</span>
        <ChevronDown className={`w-3.5 h-3.5 text-(--ink-mute) transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <div className="absolute z-50 mt-1 w-full rounded-lg border border-(--hairline-2) bg-(--surface-2) shadow-xl shadow-black/40 py-1 max-h-64 overflow-y-auto">
          {searchable && (
            <div className="px-2 py-1.5 sticky top-0 bg-(--surface-2)">
              <div className="relative">
                <Search className="absolute left-2 top-1/2 -translate-y-1/2 w-3 h-3 text-(--ink-mute)" />
                <input
                  value={query}
                  onChange={e => setQuery(e.target.value)}
                  placeholder="Search..."
                  className="w-full pl-7 pr-2 py-1 rounded-md bg-(--surface) border border-(--hairline) text-xs text-(--ink) placeholder-gray-500 focus:outline-none focus:border-(--accent-line)"
                />
              </div>
            </div>
          )}
          {filtered.length === 0 && (
            <div className="px-3 py-2 text-xs text-(--ink-mute)">No options</div>
          )}
          {filtered.map(o => {
            const isSel = selected.includes(o.value)
            return (
              <button
                key={o.value}
                type="button"
                onClick={() => toggle(o.value)}
                className="w-full px-3 py-1.5 text-left text-xs text-(--ink-soft) hover:bg-(--surface-3) hover:text-(--ink) flex items-center gap-2 transition-colors"
              >
                <span className={`w-3.5 h-3.5 rounded border flex items-center justify-center shrink-0 ${isSel ? 'bg-(--accent) border-(--accent-line)' : 'border-(--hairline-2)/60'}`}>
                  {isSel && <Check className="w-2.5 h-2.5 text-(--ink)" />}
                </span>
                <span className="truncate">{o.label}</span>
              </button>
            )
          })}
        </div>
      )}
    </div>
  )
}

/** Tri-state segmented control: Any / Yes / No → undefined / true / false. */
const TriState = ({ label, value, onChange, yesLabel = 'Yes', noLabel = 'No' }: {
  label: string
  value: boolean | undefined
  onChange: (v: boolean | undefined) => void
  yesLabel?: string
  noLabel?: string
}) => {
  const opts: { key: string; label: string; v: boolean | undefined }[] = [
    { key: 'any', label: 'Any', v: undefined },
    { key: 'yes', label: yesLabel, v: true },
    { key: 'no', label: noLabel, v: false },
  ]
  return (
    <div>
      <label className="block text-[10px] uppercase tracking-wider text-(--ink-mute) font-medium mb-1">{label}</label>
      <div className="flex rounded-lg border border-(--hairline) overflow-hidden">
        {opts.map(o => {
          const active = value === o.v
          return (
            <button
              key={o.key}
              type="button"
              onClick={() => onChange(o.v)}
              className={`flex-1 px-2 py-1.5 text-[11px] font-medium transition-colors ${
                active ? 'bg-(--accent-soft) text-(--accent)' : 'bg-(--surface) text-(--ink-soft) hover:text-(--ink)'
              }`}
            >
              {o.label}
            </button>
          )
        })}
      </div>
    </div>
  )
}

const DateRange = ({ label, from, to, onFrom, onTo }: {
  label: string
  from?: string
  to?: string
  onFrom: (v: string | undefined) => void
  onTo: (v: string | undefined) => void
}) => (
  <div>
    <label className="block text-[10px] uppercase tracking-wider text-(--ink-mute) font-medium mb-1">{label}</label>
    <div className="flex items-center gap-2">
      <input
        type="date"
        value={from ?? ''}
        onChange={e => onFrom(e.target.value || undefined)}
        className="flex-1 px-2 py-1.5 rounded-lg bg-(--surface) border border-(--hairline) text-xs text-(--ink) focus:outline-none focus:border-(--accent-line)"
      />
      <span className="text-(--ink-mute) text-xs">to</span>
      <input
        type="date"
        value={to ?? ''}
        onChange={e => onTo(e.target.value || undefined)}
        className="flex-1 px-2 py-1.5 rounded-lg bg-(--surface) border border-(--hairline) text-xs text-(--ink) focus:outline-none focus:border-(--accent-line)"
      />
    </div>
  </div>
)

const Toggle = ({ label, checked, onChange }: { label: string; checked: boolean; onChange: (v: boolean) => void }) => (
  <button
    type="button"
    onClick={() => onChange(!checked)}
    className={`flex items-center justify-between w-full px-3 py-2 rounded-lg border text-xs font-medium transition-colors ${
      checked ? 'bg-(--accent-soft) border-(--accent-line) text-(--accent)' : 'bg-(--surface) border-(--hairline) text-(--ink-soft) hover:text-(--ink)'
    }`}
  >
    {label}
    <span className={`w-3.5 h-3.5 rounded border flex items-center justify-center ${checked ? 'bg-(--accent) border-(--accent-line)' : 'border-(--hairline-2)/60'}`}>
      {checked && <Check className="w-2.5 h-2.5 text-(--ink)" />}
    </span>
  </button>
)

interface LeadsFilterDrawerProps {
  open: boolean
  onClose: () => void
  value: LeadsAdvancedFilters
  onChange: (next: LeadsAdvancedFilters) => void
  onClear: () => void
  stageOptions: string[]
  sourceOptions: string[]
  ownerOptions: OwnerOption[]
}

export const LeadsFilterDrawer = ({
  open, onClose, value, onChange, onClear,
  stageOptions, sourceOptions, ownerOptions,
}: LeadsFilterDrawerProps) => {
  // Local patch helper keeps each control a one-liner.
  const patch = (p: Partial<LeadsAdvancedFilters>) => onChange({ ...value, ...p })

  const stageOpts = stageOptions.map(s => ({ value: s, label: s }))
  const sourceOpts = sourceOptions.map(s => ({ value: s, label: s }))
  const ownerOpts = ownerOptions.map(o => ({ value: String(o.id), label: o.label }))

  // owner_user_ids holds numbers + 'unassigned'; the MultiSelect works in
  // strings, so map across the boundary.
  const ownerSelected = (value.owner_user_ids ?? []).map(String)
  const setOwners = (vals: string[]) => patch({
    owner_user_ids: vals.map(v => (v === 'unassigned' ? 'unassigned' : Number(v))) as (number | 'unassigned')[],
  })

  return (
    <>
      {/* Scrim */}
      <div
        className={`fixed inset-0 z-[80] bg-black/40 transition-opacity ${open ? 'opacity-100' : 'opacity-0 pointer-events-none'}`}
        onClick={onClose}
      />
      {/* Drawer */}
      <aside
        className={`fixed top-0 right-0 z-[81] h-full w-[380px] max-w-[92vw] bg-(--surface-2) border-l border-(--hairline) shadow-2xl flex flex-col transition-transform ${open ? 'translate-x-0' : 'translate-x-full'}`}
        role="dialog"
        aria-label="Lead filters"
      >
        <div className="px-5 py-3.5 flex items-center justify-between border-b border-(--hairline)">
          <span className="text-sm font-medium text-(--ink)">Filters</span>
          <div className="flex items-center gap-2">
            <button onClick={onClear} className="text-[11px] text-(--ink-soft) hover:text-(--crit) transition-colors">Clear all</button>
            <button onClick={onClose} className="p-1 rounded hover:bg-(--surface-3) text-(--ink-soft) hover:text-(--ink) transition-colors">
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto px-5 py-4 space-y-5">
          {/* Core */}
          <div className="space-y-3">
            <p className="text-[10px] uppercase tracking-wider text-(--accent) font-semibold">Core</p>
            <MultiSelect label="Stage" options={stageOpts} selected={value.stage_names ?? []} onChange={v => patch({ stage_names: v })} searchable />
            <MultiSelect label="Source" options={sourceOpts} selected={value.lead_sources ?? []} onChange={v => patch({ lead_sources: v })} searchable />
            <MultiSelect label="Owner" options={ownerOpts} selected={ownerSelected} onChange={setOwners} searchable />
          </div>

          {/* Dates */}
          <div className="space-y-3">
            <p className="text-[10px] uppercase tracking-wider text-(--accent) font-semibold">Dates</p>
            <DateRange label="Created" from={value.created_from} to={value.created_to}
              onFrom={v => patch({ created_from: v })} onTo={v => patch({ created_to: v })} />
            <DateRange label="Last Activity" from={value.last_activity_from} to={value.last_activity_to}
              onFrom={v => patch({ last_activity_from: v })} onTo={v => patch({ last_activity_to: v })} />
            <DateRange label="Next Follow-up" from={value.next_follow_up_from} to={value.next_follow_up_to}
              onFrom={v => patch({ next_follow_up_from: v })} onTo={v => patch({ next_follow_up_to: v })} />
          </div>

          {/* Status & flags */}
          <div className="space-y-3">
            <p className="text-[10px] uppercase tracking-wider text-(--accent) font-semibold">Status &amp; Flags</p>
            <TriState label="VOB Verified" value={value.vob_verified} onChange={v => patch({ vob_verified: v })} yesLabel="Verified" noLabel="Not" />
            <TriState label="Admitted" value={value.admitted} onChange={v => patch({ admitted: v })} />
            <TriState label="Manual Entry" value={value.is_manual_entry} onChange={v => patch({ is_manual_entry: v })} yesLabel="Manual" noLabel="Imported" />
            <Toggle label="Overdue follow-up only" checked={!!value.overdue} onChange={v => patch({ overdue: v || undefined })} />
            <Toggle label="Hotlist-flagged only" checked={!!value.is_hotlist} onChange={v => patch({ is_hotlist: v || undefined })} />
          </div>
        </div>

        <div className="px-5 py-3 border-t border-(--hairline)">
          <button
            onClick={onClose}
            className="w-full px-4 py-2 rounded-lg bg-(--accent-soft) border border-(--accent-line) text-(--accent) hover:bg-(--accent)/25 text-sm font-medium transition-colors"
          >
            Done
          </button>
        </div>
      </aside>
    </>
  )
}

export default LeadsFilterDrawer

// ---------------------------------------------------------------------------
// Active-filter chips + helpers (used in the Leads toolbar)
// ---------------------------------------------------------------------------

/** Count how many advanced filters are active (for the "Filters (N)" badge). */
export function countActiveLeadFilters(f: LeadsAdvancedFilters): number {
  let n = 0
  if (f.stage_names?.length) n++
  if (f.lead_sources?.length) n++
  if (f.owner_user_ids?.length) n++
  if (f.created_from || f.created_to) n++
  if (f.last_activity_from || f.last_activity_to) n++
  if (f.next_follow_up_from || f.next_follow_up_to) n++
  if (f.vob_verified !== undefined) n++
  if (f.admitted !== undefined) n++
  if (f.overdue) n++
  if (f.is_hotlist) n++
  if (f.is_manual_entry) n++
  return n
}

/** True when no advanced filter is set. */
export function isLeadFiltersEmpty(f: LeadsAdvancedFilters): boolean {
  return countActiveLeadFilters(f) === 0
}

export interface ChipDescriptor {
  key: keyof LeadsAdvancedFilters | string
  label: string
  onRemove: () => void
}

/**
 * Build chip descriptors for the active advanced filters. `ownerLabel`
 * resolves a numeric owner id to a name. Each chip's onRemove clears just
 * that key via `onChange`.
 */
export function buildLeadFilterChips(
  f: LeadsAdvancedFilters,
  onChange: (next: LeadsAdvancedFilters) => void,
  ownerLabel: (id: number | 'unassigned') => string,
): ChipDescriptor[] {
  const chips: ChipDescriptor[] = []
  const clear = (keys: (keyof LeadsAdvancedFilters)[]) => {
    const next = { ...f }
    keys.forEach(k => { delete next[k] })
    onChange(next)
  }
  if (f.stage_names?.length) chips.push({ key: 'stage_names', label: `Stage: ${f.stage_names.join(', ')}`, onRemove: () => clear(['stage_names']) })
  if (f.lead_sources?.length) chips.push({ key: 'lead_sources', label: `Source: ${f.lead_sources.join(', ')}`, onRemove: () => clear(['lead_sources']) })
  if (f.owner_user_ids?.length) chips.push({ key: 'owner_user_ids', label: `Owner: ${f.owner_user_ids.map(ownerLabel).join(', ')}`, onRemove: () => clear(['owner_user_ids']) })
  if (f.created_from || f.created_to) chips.push({ key: 'created', label: `Created: ${f.created_from ?? '…'} – ${f.created_to ?? '…'}`, onRemove: () => clear(['created_from', 'created_to']) })
  if (f.last_activity_from || f.last_activity_to) chips.push({ key: 'last_activity', label: `Activity: ${f.last_activity_from ?? '…'} – ${f.last_activity_to ?? '…'}`, onRemove: () => clear(['last_activity_from', 'last_activity_to']) })
  if (f.next_follow_up_from || f.next_follow_up_to) chips.push({ key: 'next_follow_up', label: `Follow-up: ${f.next_follow_up_from ?? '…'} – ${f.next_follow_up_to ?? '…'}`, onRemove: () => clear(['next_follow_up_from', 'next_follow_up_to']) })
  if (f.vob_verified !== undefined) chips.push({ key: 'vob_verified', label: `VOB: ${f.vob_verified ? 'Verified' : 'Not verified'}`, onRemove: () => clear(['vob_verified']) })
  if (f.admitted !== undefined) chips.push({ key: 'admitted', label: `Admitted: ${f.admitted ? 'Yes' : 'No'}`, onRemove: () => clear(['admitted']) })
  if (f.is_manual_entry !== undefined) chips.push({ key: 'is_manual_entry', label: `${f.is_manual_entry ? 'Manual entry' : 'Imported'}`, onRemove: () => clear(['is_manual_entry']) })
  if (f.overdue) chips.push({ key: 'overdue', label: 'Overdue follow-up', onRemove: () => clear(['overdue']) })
  if (f.is_hotlist) chips.push({ key: 'is_hotlist', label: 'Hotlist-flagged', onRemove: () => clear(['is_hotlist']) })
  return chips
}
