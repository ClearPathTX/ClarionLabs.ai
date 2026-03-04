import { useState, useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { HelpCircle, X, Search, ChevronRight, MessageSquare, Sparkles, BookOpen } from 'lucide-react'
import { ContactSupportModal } from './ContactSupportModal'
import { FeatureRequestModal } from './FeatureRequestModal'
import { HELP_ARTICLES } from '../../content/help/articles'

const POPULAR_SLUGS = [
  'ai-analyst-overview',
  'connect-google-ads',
  'connect-meta-ads',
  'sync-status',
  'invite-team-members',
]

export const HelpWidget = () => {
  const navigate = useNavigate()
  const [isOpen, setIsOpen] = useState(false)
  const [searchQuery, setSearchQuery] = useState('')
  const [showContactModal, setShowContactModal] = useState(false)
  const [showFeatureModal, setShowFeatureModal] = useState(false)
  const panelRef = useRef<HTMLDivElement>(null)
  const buttonRef = useRef<HTMLButtonElement>(null)

  // Click outside to close
  useEffect(() => {
    if (!isOpen) return
    const handleClick = (e: MouseEvent) => {
      if (
        panelRef.current && !panelRef.current.contains(e.target as Node) &&
        buttonRef.current && !buttonRef.current.contains(e.target as Node)
      ) {
        setIsOpen(false)
      }
    }
    document.addEventListener('mousedown', handleClick)
    return () => document.removeEventListener('mousedown', handleClick)
  }, [isOpen])

  // Escape to close
  useEffect(() => {
    if (!isOpen) return
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setIsOpen(false)
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [isOpen])

  const popularArticles = POPULAR_SLUGS
    .map((slug) => HELP_ARTICLES.find((a) => a.slug === slug))
    .filter(Boolean) as typeof HELP_ARTICLES

  const searchResults = searchQuery.trim()
    ? HELP_ARTICLES.filter(
        (a) =>
          a.title.toLowerCase().includes(searchQuery.toLowerCase()) ||
          a.tags.some((t) => t.toLowerCase().includes(searchQuery.toLowerCase()))
      ).slice(0, 5)
    : []

  const displayArticles = searchQuery.trim() ? searchResults : popularArticles

  return (
    <>
      {/* Floating Button */}
      <button
        ref={buttonRef}
        onClick={() => setIsOpen(!isOpen)}
        aria-label="Open help"
        className={`fixed bottom-6 right-6 z-50 w-14 h-14 rounded-full bg-gradient-to-br from-cyan-500 to-blue-500 text-white shadow-lg shadow-cyan-500/30 hover:shadow-cyan-500/50 hover:scale-105 transition-all duration-200 flex items-center justify-center ${
          isOpen ? 'scale-90' : ''
        }`}
      >
        {isOpen ? (
          <X className="w-6 h-6" />
        ) : (
          <HelpCircle className="w-6 h-6" />
        )}
      </button>

      {/* Slide-out Panel */}
      {isOpen && (
        <div
          ref={panelRef}
          className="fixed bottom-24 right-6 z-50 w-80 max-h-[480px] bg-navy-900 border border-navy-600/50 rounded-2xl shadow-2xl shadow-black/40 overflow-hidden animate-in fade-in slide-in-from-bottom-4 duration-200 flex flex-col"
        >
          {/* Header */}
          <div className="px-5 py-4 border-b border-navy-600/30 bg-gradient-to-br from-cyan-500/10 to-blue-500/10 shrink-0">
            <h3 className="text-sm font-bold text-white">Need Help?</h3>
            <p className="text-xs text-gray-400 mt-0.5">Search articles or contact our team</p>
          </div>

          {/* Search */}
          <div className="px-4 pt-3 pb-2 shrink-0">
            <div className="relative">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-gray-500" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search articles..."
                className="w-full pl-9 pr-3 py-2 bg-navy-800/60 border border-navy-600/40 rounded-lg text-xs text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500/50 transition-colors"
              />
            </div>
          </div>

          {/* Articles */}
          <div className="flex-1 overflow-y-auto px-3 py-1">
            <p className="px-2 py-1.5 text-[10px] font-medium text-gray-500 uppercase tracking-wider">
              {searchQuery.trim() ? 'Results' : 'Popular Articles'}
            </p>
            {displayArticles.length === 0 ? (
              <p className="px-2 py-3 text-xs text-gray-500">No articles found.</p>
            ) : (
              displayArticles.map((article) => (
                <button
                  key={article.slug}
                  onClick={() => {
                    setIsOpen(false)
                    navigate(`/saas/help`)
                  }}
                  className="w-full flex items-center gap-2 px-2 py-2 rounded-lg text-left hover:bg-navy-700/30 transition-colors group"
                >
                  <div className="flex-1 min-w-0">
                    <p className="text-xs font-medium text-gray-300 group-hover:text-white truncate">
                      {article.title}
                    </p>
                  </div>
                  <ChevronRight className="w-3 h-3 text-gray-600 group-hover:text-cyan-400 shrink-0" />
                </button>
              ))
            )}
          </div>

          {/* Actions */}
          <div className="px-3 pb-3 pt-1 border-t border-navy-600/20 space-y-1.5 shrink-0">
            <button
              onClick={() => {
                setIsOpen(false)
                navigate('/saas/help')
              }}
              className="w-full flex items-center gap-2 px-3 py-2 rounded-lg text-xs font-medium text-gray-300 hover:text-white hover:bg-navy-700/30 transition-colors"
            >
              <BookOpen className="w-3.5 h-3.5 text-cyan-400" />
              View All Articles
            </button>
            <button
              onClick={() => { setIsOpen(false); setShowContactModal(true) }}
              className="w-full flex items-center gap-2 px-3 py-2 rounded-lg text-xs font-medium text-gray-300 hover:text-white hover:bg-navy-700/30 transition-colors"
            >
              <MessageSquare className="w-3.5 h-3.5 text-cyan-400" />
              Contact Support
            </button>
            <button
              onClick={() => { setIsOpen(false); setShowFeatureModal(true) }}
              className="w-full flex items-center gap-2 px-3 py-2 rounded-lg text-xs font-medium text-gray-300 hover:text-white hover:bg-navy-700/30 transition-colors"
            >
              <Sparkles className="w-3.5 h-3.5 text-amber-400" />
              Request a Feature
            </button>
          </div>
        </div>
      )}

      {/* Modals */}
      {showContactModal && <ContactSupportModal onClose={() => setShowContactModal(false)} />}
      {showFeatureModal && <FeatureRequestModal onClose={() => setShowFeatureModal(false)} />}
    </>
  )
}
