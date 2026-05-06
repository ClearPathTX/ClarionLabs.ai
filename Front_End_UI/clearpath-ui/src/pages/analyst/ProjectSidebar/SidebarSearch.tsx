import { Search, X } from 'lucide-react'

/**
 * Phase 7 Track B4 — adds a `mode` toggle to the sidebar search.
 * "messages" runs the existing FTS over conversation messages.
 * "notes" routes the query through `<NotesSearchDrawer>` instead.
 */
export type SidebarSearchMode = 'messages' | 'notes'


export interface SidebarSearchProps {
  query: string
  onQueryChange: (q: string) => void
  mode?: SidebarSearchMode
  onModeChange?: (mode: SidebarSearchMode) => void
}

export function SidebarSearch({
  query,
  onQueryChange,
  mode = 'messages',
  onModeChange,
}: SidebarSearchProps) {
  const showClear = query.length > 0
  const placeholder =
    mode === 'notes'
      ? 'Search your notes…'
      : 'Search projects, threads & messages…'
  return (
    <div className="cla-sb-search-wrap">
      <div className="cla-sb-search">
        <Search size={12} />
        <input
          placeholder={placeholder}
          value={query}
          onChange={(e) => onQueryChange(e.target.value)}
        />
        {showClear ? (
          <button
            type="button"
            className="cla-sb-search-clear"
            onClick={() => onQueryChange('')}
            aria-label="Clear search"
            title="Clear search"
          >
            <X size={11} />
          </button>
        ) : null}
      </div>
      {onModeChange ? (
        <div className="cla-sb-search-tabs" role="tablist" aria-label="Search target">
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'messages'}
            className={`cla-sb-search-tab ${
              mode === 'messages' ? 'is-active' : ''
            }`}
            onClick={() => onModeChange('messages')}
          >
            Messages
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'notes'}
            className={`cla-sb-search-tab ${
              mode === 'notes' ? 'is-active' : ''
            }`}
            onClick={() => onModeChange('notes')}
          >
            Notes
          </button>
        </div>
      ) : null}
    </div>
  )
}
