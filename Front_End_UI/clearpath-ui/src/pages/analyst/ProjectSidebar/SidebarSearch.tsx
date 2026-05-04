import { Search, X } from 'lucide-react'

export interface SidebarSearchProps {
  query: string
  onQueryChange: (q: string) => void
}

export function SidebarSearch({ query, onQueryChange }: SidebarSearchProps) {
  const showClear = query.length > 0
  return (
    <div className="cla-sb-search">
      <Search size={12} />
      <input
        placeholder="Search projects, threads & messages…"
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
  )
}
