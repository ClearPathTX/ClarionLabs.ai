import { useEffect, useRef, useState } from 'react'
import { ChevronDown, Check, Star, Share2, Trash2, Plus, Pencil } from 'lucide-react'
import type { CRMListView } from '../../services/crmApi'

// ---------------------------------------------------------------------------
// Leads saved-views switcher
// ---------------------------------------------------------------------------
// Replaces the no-op "Leads in Pipeline ⌄" header button with a real view
// switcher backed by /crm/list-views. Lists the user's + shared views, applies
// one (filter_json + sort), saves current filters as a new view, sets default,
// toggles share, and deletes. The org's Hotlist system view (view_kind ===
// 'hotlist') is shown specially: admins get an "Edit Hotlist criteria" action;
// non-admins see it read-only.

const HOTLIST_VIEW_KIND = 'hotlist'

interface LeadsViewSwitcherProps {
  views: CRMListView[]
  activeViewId: number | null
  /** Label shown when no view is active (e.g. "Leads in Pipeline"). */
  fallbackLabel: string
  /** True when the active view's filters/sort have drifted from what's saved. */
  dirty: boolean
  isAdmin: boolean
  onApply: (view: CRMListView) => void
  onClearView: () => void
  onSaveAsNew: () => void
  onSaveChanges: () => void
  onSetDefault: (view: CRMListView) => void
  onToggleShare: (view: CRMListView) => void
  onDelete: (view: CRMListView) => void
  onEditHotlist: (view: CRMListView) => void
}

export const LeadsViewSwitcher = ({
  views, activeViewId, fallbackLabel, dirty, isAdmin,
  onApply, onClearView, onSaveAsNew, onSaveChanges,
  onSetDefault, onToggleShare, onDelete, onEditHotlist,
}: LeadsViewSwitcherProps) => {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const onDoc = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', onDoc)
    return () => document.removeEventListener('mousedown', onDoc)
  }, [open])

  const active = views.find(v => v.id === activeViewId) ?? null
  const hotlistView = views.find(v => v.view_kind === HOTLIST_VIEW_KIND) ?? null
  const userViews = views.filter(v => v.view_kind !== HOTLIST_VIEW_KIND)

  const label = active?.name ?? fallbackLabel

  return (
    <div ref={ref} className="relative">
      <button
        onClick={() => setOpen(o => !o)}
        className="flex items-center gap-1.5 text-(--ink) font-medium text-sm hover:text-(--accent) transition-colors"
      >
        {label}
        {dirty && <span className="text-[10px] text-(--warn)" title="Unsaved filter changes">•</span>}
        <ChevronDown className="w-4 h-4" />
      </button>

      {open && (
        <div className="absolute z-[70] mt-2 w-72 rounded-lg border border-(--hairline-2) bg-(--surface-2) shadow-xl shadow-black/40 py-1">
          {/* All leads (no view) */}
          <button
            onClick={() => { onClearView(); setOpen(false) }}
            className="w-full px-3 py-1.5 text-left text-xs text-(--ink-soft) hover:bg-(--surface-3) hover:text-(--ink) flex items-center gap-2 transition-colors"
          >
            <span className="w-3.5 shrink-0">{activeViewId === null && <Check className="w-3.5 h-3.5 text-(--accent)" />}</span>
            <span>{fallbackLabel}</span>
          </button>

          {/* User + shared views */}
          {userViews.length > 0 && (
            <>
              <div className="px-3 py-1 text-[10px] uppercase tracking-wider text-(--ink-mute) font-medium border-t border-(--hairline) mt-1">Saved Views</div>
              {userViews.map(v => (
                <div key={v.id} className="group flex items-center hover:bg-(--surface-3) transition-colors">
                  <button
                    onClick={() => { onApply(v); setOpen(false) }}
                    className="flex-1 px-3 py-1.5 text-left text-xs text-(--ink-soft) group-hover:text-(--ink) flex items-center gap-2 min-w-0"
                  >
                    <span className="w-3.5 shrink-0">{v.id === activeViewId && <Check className="w-3.5 h-3.5 text-(--accent)" />}</span>
                    <span className="truncate">{v.name}</span>
                    {v.is_default && <Star className="w-3 h-3 text-(--warn) shrink-0" aria-label="Default" />}
                    {v.is_shared && <Share2 className="w-3 h-3 text-(--ink-mute) shrink-0" aria-label="Shared" />}
                  </button>
                  <div className="hidden group-hover:flex items-center gap-0.5 pr-2">
                    <button onClick={() => onSetDefault(v)} title="Set as default" className="p-1 rounded hover:bg-(--surface) text-(--ink-mute) hover:text-(--warn)">
                      <Star className="w-3 h-3" />
                    </button>
                    <button onClick={() => onToggleShare(v)} title={v.is_shared ? 'Unshare' : 'Share with org'} className="p-1 rounded hover:bg-(--surface) text-(--ink-mute) hover:text-(--accent)">
                      <Share2 className="w-3 h-3" />
                    </button>
                    <button onClick={() => onDelete(v)} title="Delete view" className="p-1 rounded hover:bg-(--surface) text-(--ink-mute) hover:text-(--crit)">
                      <Trash2 className="w-3 h-3" />
                    </button>
                  </div>
                </div>
              ))}
            </>
          )}

          {/* Hotlist system view */}
          {hotlistView && (
            <>
              <div className="px-3 py-1 text-[10px] uppercase tracking-wider text-(--ink-mute) font-medium border-t border-(--hairline) mt-1">System</div>
              <div className="group flex items-center hover:bg-(--surface-3) transition-colors">
                <button
                  onClick={() => { onApply(hotlistView); setOpen(false) }}
                  className="flex-1 px-3 py-1.5 text-left text-xs text-(--ink-soft) group-hover:text-(--ink) flex items-center gap-2 min-w-0"
                >
                  <span className="w-3.5 shrink-0">{hotlistView.id === activeViewId && <Check className="w-3.5 h-3.5 text-(--accent)" />}</span>
                  <span className="truncate">🔥 {hotlistView.name}</span>
                </button>
                {isAdmin && (
                  <div className="flex items-center gap-0.5 pr-2">
                    <button onClick={() => { onEditHotlist(hotlistView); setOpen(false) }} title="Edit Hotlist criteria (admin)" className="p-1 rounded hover:bg-(--surface) text-(--ink-mute) hover:text-(--accent)">
                      <Pencil className="w-3 h-3" />
                    </button>
                  </div>
                )}
              </div>
            </>
          )}

          {/* Save actions */}
          <div className="border-t border-(--hairline) mt-1 pt-1">
            {active && dirty && (
              <button
                onClick={() => { onSaveChanges(); setOpen(false) }}
                className="w-full px-3 py-1.5 text-left text-xs text-(--accent) hover:bg-(--surface-3) flex items-center gap-2 transition-colors"
              >
                <Check className="w-3.5 h-3.5" /> Save changes to "{active.name}"
              </button>
            )}
            <button
              onClick={() => { onSaveAsNew(); setOpen(false) }}
              className="w-full px-3 py-1.5 text-left text-xs text-(--ink-soft) hover:bg-(--surface-3) hover:text-(--ink) flex items-center gap-2 transition-colors"
            >
              <Plus className="w-3.5 h-3.5" /> Save current filters as new view…
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

export default LeadsViewSwitcher
