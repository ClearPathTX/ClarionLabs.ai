import { useState, useMemo, useEffect } from 'react'
import { useNavigate, useLocation, useSearchParams } from 'react-router-dom'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {
  ArrowLeft, Search, Compass, Link2, BarChart3, CreditCard, Users,
  HelpCircle, ChevronRight, ChevronDown, MessageSquare, Sparkles, BookOpen,
} from 'lucide-react'
import { SaaSProfileButton } from '../../components/saas/SaaSProfileButton'
import { ContactSupportModal } from '../../components/saas/ContactSupportModal'
import { FeatureRequestModal } from '../../components/saas/FeatureRequestModal'
import { HELP_ARTICLES, HELP_CATEGORIES } from '../../content/help/articles'
import type { HelpArticle } from '../../content/help/articles'
import { GETTING_STARTED_CONTENT } from '../../content/help/gettingStarted'
import { FAQ_ENTRIES } from '../../content/help/faq'

// =============================================================================
// Icon map for categories
// =============================================================================

const CATEGORY_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  Compass, Link2, BarChart3, CreditCard, Users, HelpCircle,
}

// =============================================================================
// Types
// =============================================================================

type ActiveView = 'getting-started' | 'faq' | 'category' | 'article' | 'search'

// =============================================================================
// Main Component
// =============================================================================

export const SaaSHelpCenter = () => {
  const navigate = useNavigate()
  const location = useLocation()
  const [searchParams] = useSearchParams()

  // The help center is mounted on two routes (/help for staff, /saas/help
  // for SaaS users). Decide where to send "Back" based on which one we're
  // on — defaulting to the matching dashboard so the user always lands
  // somewhere they can navigate from.
  const isSaaSSurface = location.pathname.startsWith('/saas/')
  const backDestination = isSaaSSurface ? '/saas/dashboard' : '/home'

  // Allow deep-linking from the floating help widget. Visiting
  // /help?article=connect-google-ads (for example) opens that article on
  // mount instead of the generic "Getting started" landing.
  const initialSlug = searchParams.get('article')
  const initialView: ActiveView = initialSlug ? 'article' : 'getting-started'

  const [activeView, setActiveView] = useState<ActiveView>(initialView)
  const [activeCategory, setActiveCategory] = useState('')
  const [activeArticleSlug, setActiveArticleSlug] = useState<string | null>(initialSlug)
  const [searchQuery, setSearchQuery] = useState('')
  const [showContactModal, setShowContactModal] = useState(false)
  const [showFeatureModal, setShowFeatureModal] = useState(false)
  const [expandedFAQ, setExpandedFAQ] = useState<number | null>(null)

  // Re-sync when the ?article= param changes (e.g., user clicks another
  // article from the in-app help widget while already on the page).
  useEffect(() => {
    const slug = searchParams.get('article')
    if (slug) {
      setActiveArticleSlug(slug)
      setActiveView('article')
    }
  }, [searchParams])

  // Search logic
  const searchResults = useMemo(() => {
    if (!searchQuery.trim()) return []
    const q = searchQuery.toLowerCase()

    const articleMatches = HELP_ARTICLES.filter(
      (a) =>
        a.title.toLowerCase().includes(q) ||
        a.summary.toLowerCase().includes(q) ||
        a.content.toLowerCase().includes(q) ||
        a.tags.some((t) => t.toLowerCase().includes(q))
    )

    const faqMatches = FAQ_ENTRIES.filter(
      (f) =>
        f.question.toLowerCase().includes(q) ||
        f.answer.toLowerCase().includes(q)
    ).map((f, i) => ({
      slug: `faq-${i}`,
      title: f.question,
      category: 'faq',
      summary: f.answer.slice(0, 120) + '...',
      content: f.answer,
      tags: ['faq'],
    }))

    return [...articleMatches, ...faqMatches]
  }, [searchQuery])

  const handleSearch = (query: string) => {
    setSearchQuery(query)
    if (query.trim()) {
      setActiveView('search')
    }
  }

  const openArticle = (slug: string) => {
    setActiveArticleSlug(slug)
    setActiveView('article')
    setSearchQuery('')
  }

  const openCategory = (categoryId: string) => {
    setActiveCategory(categoryId)
    setActiveView('category')
    setSearchQuery('')
  }

  const activeArticle = HELP_ARTICLES.find((a) => a.slug === activeArticleSlug)
  const categoryArticles = HELP_ARTICLES.filter((a) => a.category === activeCategory)
  const activeCategoryLabel = HELP_CATEGORIES.find((c) => c.id === activeCategory)?.label || ''

  return (
    <div className="min-h-screen bg-gradient-to-br from-navy-950 via-navy-900 to-navy-950">
      {/* Header */}
      <div className="sticky top-0 z-30 bg-navy-900/80 backdrop-blur-xl border-b border-navy-700/50">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
          <div className="flex items-center gap-4">
            <button
              onClick={() => navigate(backDestination)}
              className="p-2 rounded-lg text-gray-400 hover:text-white hover:bg-navy-800/60 transition-colors"
              aria-label="Back to dashboard"
            >
              <ArrowLeft className="w-5 h-5" />
            </button>
            <div className="flex items-center gap-2.5">
              <BookOpen className="w-5 h-5 text-cyan-400" />
              <h1 className="text-lg font-bold text-white">Help Center</h1>
            </div>
          </div>
          <SaaSProfileButton />
        </div>
      </div>

      {/* Content */}
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <div className="grid grid-cols-1 lg:grid-cols-[280px_1fr] gap-8">
          {/* Sidebar */}
          <aside className="lg:sticky lg:top-24 lg:self-start space-y-4">
            {/* Search */}
            <div className="relative">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-500" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => handleSearch(e.target.value)}
                placeholder="Search help articles..."
                className="w-full pl-10 pr-4 py-2.5 bg-navy-800/60 border border-navy-600/40 rounded-xl text-sm text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500/50 focus:ring-1 focus:ring-cyan-500/20 transition-colors"
              />
            </div>

            {/* Nav */}
            <nav className="bg-navy-800/30 border border-navy-600/20 rounded-2xl overflow-hidden">
              {/* Getting Started */}
              <button
                onClick={() => { setActiveView('getting-started'); setSearchQuery('') }}
                className={`w-full flex items-center gap-3 px-4 py-3 text-sm font-medium transition-colors ${
                  activeView === 'getting-started'
                    ? 'text-cyan-400 bg-cyan-500/10 border-l-2 border-cyan-400'
                    : 'text-gray-300 hover:text-white hover:bg-navy-700/30'
                }`}
              >
                <Compass className="w-4 h-4" />
                Getting Started
              </button>

              {/* Categories */}
              {HELP_CATEGORIES.filter(c => c.id !== 'getting-started').map((cat) => {
                const Icon = CATEGORY_ICONS[cat.icon] || HelpCircle
                const isActive = activeView === 'category' && activeCategory === cat.id
                return (
                  <button
                    key={cat.id}
                    onClick={() => openCategory(cat.id)}
                    className={`w-full flex items-center gap-3 px-4 py-3 text-sm font-medium transition-colors ${
                      isActive
                        ? 'text-cyan-400 bg-cyan-500/10 border-l-2 border-cyan-400'
                        : 'text-gray-300 hover:text-white hover:bg-navy-700/30'
                    }`}
                  >
                    <Icon className="w-4 h-4" />
                    {cat.label}
                  </button>
                )
              })}

              {/* FAQ */}
              <button
                onClick={() => { setActiveView('faq'); setSearchQuery('') }}
                className={`w-full flex items-center gap-3 px-4 py-3 text-sm font-medium transition-colors ${
                  activeView === 'faq'
                    ? 'text-cyan-400 bg-cyan-500/10 border-l-2 border-cyan-400'
                    : 'text-gray-300 hover:text-white hover:bg-navy-700/30'
                }`}
              >
                <HelpCircle className="w-4 h-4" />
                FAQ
              </button>
            </nav>

            {/* Support Actions */}
            <div className="space-y-2">
              <button
                onClick={() => setShowContactModal(true)}
                className="w-full flex items-center gap-3 px-4 py-3 bg-navy-800/40 border border-navy-600/20 rounded-xl text-sm font-medium text-gray-300 hover:text-white hover:border-cyan-500/30 hover:bg-cyan-500/5 transition-all group"
              >
                <MessageSquare className="w-4 h-4 text-cyan-400 group-hover:text-cyan-300" />
                Contact Support
              </button>
              <button
                onClick={() => setShowFeatureModal(true)}
                className="w-full flex items-center gap-3 px-4 py-3 bg-navy-800/40 border border-navy-600/20 rounded-xl text-sm font-medium text-gray-300 hover:text-white hover:border-amber-500/30 hover:bg-amber-500/5 transition-all group"
              >
                <Sparkles className="w-4 h-4 text-amber-400 group-hover:text-amber-300" />
                Request a Feature
              </button>
            </div>
          </aside>

          {/* Main Content */}
          <main className="min-w-0">
            {activeView === 'getting-started' && (
              <ContentCard>
                <MarkdownContent content={GETTING_STARTED_CONTENT} />
              </ContentCard>
            )}

            {activeView === 'faq' && (
              <ContentCard title="Frequently Asked Questions">
                <div className="space-y-2">
                  {FAQ_ENTRIES.map((entry, i) => (
                    <div
                      key={i}
                      className="border border-navy-600/20 rounded-xl overflow-hidden"
                    >
                      <button
                        onClick={() => setExpandedFAQ(expandedFAQ === i ? null : i)}
                        className="w-full flex items-center justify-between px-4 py-3 text-sm font-medium text-gray-200 hover:text-white hover:bg-navy-700/20 transition-colors text-left"
                      >
                        <span>{entry.question}</span>
                        <ChevronDown
                          className={`w-4 h-4 text-gray-500 shrink-0 ml-2 transition-transform duration-200 ${
                            expandedFAQ === i ? 'rotate-180' : ''
                          }`}
                        />
                      </button>
                      {expandedFAQ === i && (
                        <div className="px-4 pb-4 border-t border-navy-600/20">
                          <div className="pt-3">
                            <MarkdownContent content={entry.answer} />
                          </div>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </ContentCard>
            )}

            {activeView === 'category' && (
              <ContentCard title={activeCategoryLabel}>
                {categoryArticles.length === 0 ? (
                  <p className="text-sm text-gray-500">No articles in this category yet.</p>
                ) : (
                  <div className="space-y-2">
                    {categoryArticles.map((article) => (
                      <ArticleCard key={article.slug} article={article} onClick={() => openArticle(article.slug)} />
                    ))}
                  </div>
                )}
              </ContentCard>
            )}

            {activeView === 'article' && activeArticle && (
              <div>
                <button
                  onClick={() => openCategory(activeArticle.category)}
                  className="flex items-center gap-1 text-xs text-gray-500 hover:text-cyan-400 mb-4 transition-colors"
                >
                  <ArrowLeft className="w-3 h-3" />
                  Back to {HELP_CATEGORIES.find((c) => c.id === activeArticle.category)?.label || 'articles'}
                </button>
                <ContentCard>
                  <MarkdownContent content={activeArticle.content} />
                </ContentCard>
              </div>
            )}

            {activeView === 'search' && (
              <ContentCard title={`Search results for "${searchQuery}"`}>
                {searchResults.length === 0 ? (
                  <div className="text-center py-8">
                    <Search className="w-10 h-10 text-gray-600 mx-auto mb-3" />
                    <p className="text-sm text-gray-500">No results found. Try different keywords.</p>
                  </div>
                ) : (
                  <div className="space-y-2">
                    {searchResults.map((result) => (
                      <ArticleCard
                        key={result.slug}
                        article={result}
                        onClick={() => {
                          if (result.category === 'faq') {
                            setActiveView('faq')
                            setSearchQuery('')
                          } else {
                            openArticle(result.slug)
                          }
                        }}
                      />
                    ))}
                  </div>
                )}
              </ContentCard>
            )}
          </main>
        </div>
      </div>

      {/* Modals */}
      {showContactModal && <ContactSupportModal onClose={() => setShowContactModal(false)} />}
      {showFeatureModal && <FeatureRequestModal onClose={() => setShowFeatureModal(false)} />}
    </div>
  )
}

// =============================================================================
// Sub-components
// =============================================================================

const ContentCard = ({ title, children }: { title?: string; children: React.ReactNode }) => (
  <div className="bg-navy-800/50 border border-navy-600/30 rounded-2xl p-6 lg:p-8">
    {title && <h2 className="text-xl font-bold text-white mb-6">{title}</h2>}
    {children}
  </div>
)

const MarkdownContent = ({ content }: { content: string }) => (
  <div className="prose prose-invert prose-cyan max-w-none prose-headings:font-bold prose-h2:text-xl prose-h3:text-lg prose-p:text-gray-300 prose-li:text-gray-300 prose-strong:text-white prose-a:text-cyan-400 prose-hr:border-navy-600/30 prose-code:text-cyan-300 prose-code:bg-navy-700/50 prose-code:px-1.5 prose-code:py-0.5 prose-code:rounded prose-blockquote:border-cyan-500/30 prose-blockquote:text-gray-400">
    <ReactMarkdown remarkPlugins={[remarkGfm]}>{content}</ReactMarkdown>
  </div>
)

const ArticleCard = ({ article, onClick }: { article: HelpArticle; onClick: () => void }) => (
  <button
    onClick={onClick}
    className="w-full flex items-center justify-between px-4 py-3.5 bg-navy-800/30 border border-navy-600/20 rounded-xl text-left hover:border-cyan-500/25 hover:bg-navy-700/20 transition-all group"
  >
    <div className="min-w-0 flex-1">
      <h3 className="text-sm font-semibold text-gray-200 group-hover:text-white truncate">
        {article.title}
      </h3>
      <p className="text-xs text-gray-500 mt-0.5 truncate">{article.summary}</p>
    </div>
    <ChevronRight className="w-4 h-4 text-gray-600 group-hover:text-cyan-400 shrink-0 ml-3 transition-colors" />
  </button>
)
