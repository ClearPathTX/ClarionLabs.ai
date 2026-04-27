/**
 * FreepikSearch — Slide-out panel for searching Freepik stock images.
 *
 * Search results display as a grid of thumbnails. Clicking a result
 * adds it to the Fabric.js canvas.
 */

import { useState, useCallback } from 'react'
import { Search, X, Loader2, ImagePlus, ChevronLeft, ChevronRight } from 'lucide-react'
import { mediaApi } from '../../services/mediaApi'
import type { FreepikSearchResult } from './types'

interface FreepikSearchProps {
  open: boolean
  onClose: () => void
  onSelectImage: (url: string) => void
}

export function FreepikSearch({ open, onClose, onSelectImage }: FreepikSearchProps) {
  const [query, setQuery] = useState('')
  const [results, setResults] = useState<FreepikSearchResult[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [searched, setSearched] = useState(false)

  const perPage = 20

  const doSearch = useCallback(async (searchPage = 1) => {
    if (!query.trim()) return
    setLoading(true)
    setError(null)
    try {
      const data = await mediaApi.searchFreepikImages(query.trim(), searchPage, perPage)
      setResults(data.results)
      setTotal(data.total)
      setPage(searchPage)
      setSearched(true)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Search failed')
    } finally {
      setLoading(false)
    }
  }, [query])

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    doSearch(1)
  }

  const totalPages = Math.ceil(total / perPage)

  if (!open) return null

  return (
    <div className="absolute inset-y-0 left-16 w-80 bg-navy-900/95 backdrop-blur-xl border-r border-navy-700/50 z-30 flex flex-col shadow-2xl shadow-black/30">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-navy-700/50">
        <div className="flex items-center gap-2">
          <Search className="w-4 h-4 text-rose-400" />
          <h3 className="text-sm font-semibold text-white">Stock Images</h3>
        </div>
        <button onClick={onClose} className="p-1.5 hover:bg-navy-700 rounded-lg transition-colors">
          <X className="w-4 h-4 text-gray-400" />
        </button>
      </div>

      {/* Search Form */}
      <form onSubmit={handleSubmit} className="px-3 py-2.5">
        <div className="flex gap-2">
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search Freepik images..."
            className="flex-1 bg-navy-800/60 border border-navy-600/50 rounded-xl px-3 py-2 text-sm text-gray-200 placeholder-gray-500 focus:outline-none focus:border-rose-500/50"
          />
          <button
            type="submit"
            disabled={loading || !query.trim()}
            className="px-3 py-2 bg-rose-500/20 hover:bg-rose-500/30 text-rose-400 rounded-xl text-sm font-medium transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
          >
            {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Search className="w-4 h-4" />}
          </button>
        </div>
      </form>

      {/* Error */}
      {error && (
        <div className="mx-3 mb-2 px-3 py-2 bg-red-900/30 border border-red-500/30 rounded-lg text-xs text-red-400">
          {error}
        </div>
      )}

      {/* Results */}
      <div className="flex-1 overflow-y-auto px-3 pb-3">
        {!searched && !loading && (
          <div className="flex items-center justify-center h-full">
            <p className="text-sm text-gray-500 text-center px-4">
              Search for stock images to add to your design
            </p>
          </div>
        )}

        {searched && results.length === 0 && !loading && (
          <div className="flex items-center justify-center h-full">
            <p className="text-sm text-gray-500">No results found</p>
          </div>
        )}

        {results.length > 0 && (
          <>
            <p className="text-[10px] text-gray-500 mb-2">{total.toLocaleString()} results</p>
            <div className="grid grid-cols-2 gap-2">
              {results.map((img) => (
                <button
                  key={img.id}
                  onClick={() => {
                    const imageUrl = img.url || img.thumbnail_url
                    if (imageUrl) onSelectImage(imageUrl)
                  }}
                  className="group relative aspect-square bg-navy-800 rounded-lg overflow-hidden border border-navy-700/50 hover:border-rose-500/50 transition-all"
                >
                  <img
                    src={img.thumbnail_url || img.url}
                    alt={img.alt_text || 'Stock image'}
                    className="w-full h-full object-cover"
                    loading="lazy"
                  />
                  <div className="absolute inset-0 bg-black/0 group-hover:bg-black/40 transition-all flex items-center justify-center">
                    <ImagePlus className="w-6 h-6 text-white opacity-0 group-hover:opacity-100 transition-opacity" />
                  </div>
                  {img.alt_text && (
                    <div className="absolute bottom-0 left-0 right-0 px-1.5 py-1 bg-gradient-to-t from-black/80 to-transparent opacity-0 group-hover:opacity-100 transition-opacity">
                      <p className="text-[9px] text-white/80 truncate">{img.alt_text}</p>
                    </div>
                  )}
                </button>
              ))}
            </div>

            {/* Pagination */}
            {totalPages > 1 && (
              <div className="flex items-center justify-center gap-3 mt-3 pt-2 border-t border-navy-700/50">
                <button
                  disabled={page <= 1 || loading}
                  onClick={() => doSearch(page - 1)}
                  className="p-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-navy-700 transition-all disabled:opacity-30 disabled:cursor-not-allowed"
                >
                  <ChevronLeft className="w-4 h-4" />
                </button>
                <span className="text-xs text-gray-400">{page} / {totalPages}</span>
                <button
                  disabled={page >= totalPages || loading}
                  onClick={() => doSearch(page + 1)}
                  className="p-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-navy-700 transition-all disabled:opacity-30 disabled:cursor-not-allowed"
                >
                  <ChevronRight className="w-4 h-4" />
                </button>
              </div>
            )}
          </>
        )}
      </div>

      {/* Attribution */}
      <div className="px-3 py-2 border-t border-navy-700/50">
        <p className="text-[9px] text-gray-600 text-center">Images provided by Freepik</p>
      </div>
    </div>
  )
}
