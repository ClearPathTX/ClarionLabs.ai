import { useState, useEffect, useRef } from 'react'
import { useNavigate, useLocation } from 'react-router-dom'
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
  const location = useLocation()
  const [isOpen, setIsOpen] = useState(false)
  const [searchQuery, setSearchQuery] = useState('')
  const [showContactModal, setShowContactModal] = useState(false)
  const [showFeatureModal, setShowFeatureModal] = useState(false)
  const panelRef = useRef<HTMLDivElement>(null)
  const buttonRef = useRef<HTMLButtonElement>(null)

  // Help center has two routes: /saas/help (SaaS surface, behind
  // SaaSProtectedRoute) and /help (staff surface, behind ProtectedRoute).
  // Picking the wrong one boots the user back to login because the auth
  // guards are different. Choose by current pathname so the link works
  // for both audiences without us having to know who they are.
  const helpBase = location.pathname.startsWith('/saas/') ? '/saas/help' : '/help'
  const helpUrlFor = (slug?: string) =>
    slug ? `${helpBase}?article=${encodeURIComponent(slug)}` : helpBase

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
      {/* Floating Button — uses design-system surface tokens so it tracks
          light/dark, sized 44px and tucked into the bottom-right corner.
          The previous gradient cyan blob fought with page chrome; this
          one reads as an unobtrusive utility chip. */}
      <button
        ref={buttonRef}
        onClick={() => setIsOpen(!isOpen)}
        aria-label="Open help"
        data-open={isOpen}
        className="clarion-help-button"
      >
        {isOpen ? <X size={18} /> : <HelpCircle size={18} />}
      </button>

      {/* Slide-out Panel */}
      {isOpen && (
        <div ref={panelRef} className="clarion-help-panel" role="dialog" aria-label="Help">
          <div className="clarion-help-panel__header">
            <span className="clarion-help-panel__eyebrow">Help center</span>
            <h3 className="clarion-help-panel__title">Need help?</h3>
            <p className="clarion-help-panel__sub">Search articles or contact our team</p>
          </div>

          <div className="clarion-help-search">
            <div className="clarion-help-search__wrap">
              <Search size={14} className="clarion-help-search__icon" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search articles…"
                className="clarion-help-search__input"
              />
            </div>
          </div>

          <div className="clarion-help-list">
            <p className="clarion-help-list__label">
              {searchQuery.trim() ? 'Results' : 'Popular articles'}
            </p>
            {displayArticles.length === 0 ? (
              <p className="clarion-help-list__empty">No articles found.</p>
            ) : (
              displayArticles.map((article) => (
                <button
                  key={article.slug}
                  onClick={() => {
                    setIsOpen(false)
                    navigate(helpUrlFor(article.slug))
                  }}
                  className="clarion-help-item"
                >
                  <span className="clarion-help-item__title">{article.title}</span>
                  <ChevronRight size={14} className="clarion-help-item__chevron" />
                </button>
              ))
            )}
          </div>

          <div className="clarion-help-actions">
            <button
              onClick={() => { setIsOpen(false); navigate(helpUrlFor()) }}
              className="clarion-help-action"
            >
              <BookOpen size={14} className="clarion-help-action__icon" />
              View all articles
            </button>
            <button
              onClick={() => { setIsOpen(false); setShowContactModal(true) }}
              className="clarion-help-action"
            >
              <MessageSquare size={14} className="clarion-help-action__icon" />
              Contact support
            </button>
            <button
              onClick={() => { setIsOpen(false); setShowFeatureModal(true) }}
              className="clarion-help-action"
            >
              <Sparkles size={14} className="clarion-help-action__icon clarion-help-action__icon--warn" />
              Request a feature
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
