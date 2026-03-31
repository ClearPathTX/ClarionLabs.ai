import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { Badge } from '../../components/ui/Badge'
import { saasApi } from '../../services/saasApi'
import {
  CheckCircle2,
  Loader2,
  AlertCircle,
  ArrowRight,
  ArrowLeft,
  FileText,
  CheckSquare,
  Square,
  Globe,
  Unplug,
} from 'lucide-react'

interface MetaPage {
  id: string
  name: string
  has_leadgen_forms: boolean
  is_selected: boolean
  is_subscribed: boolean
  leads_count: number
}

export const MetaPagePicker = () => {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const [pages, setPages] = useState<MetaPage[]>([])
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [disconnecting, setDisconnecting] = useState<string | null>(null)
  const [results, setResults] = useState<Array<{
    page_id: string
    page_name: string
    is_subscribed: boolean
    subscription_error: string | null
  }> | null>(null)

  const connectionId = searchParams.get('connection_id') || undefined

  useEffect(() => {
    loadPages()
  }, [])

  const loadPages = async () => {
    try {
      setError(null)
      const data = await saasApi.getMetaPages(connectionId)
      setPages(data.pages)
      // Only pre-select pages that aren't already connected
      const preSelected = data.pages
        .filter((p: MetaPage) => p.is_selected && !p.is_subscribed)
        .map((p: MetaPage) => p.id)
      if (preSelected.length > 0) {
        setSelectedIds(new Set(preSelected))
      }
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to load pages'
      setError(message)
    } finally {
      setLoading(false)
    }
  }

  const togglePage = (id: string) => {
    // Don't allow toggling already-connected pages (use disconnect instead)
    const page = pages.find(p => p.id === id)
    if (page?.is_subscribed) return

    setSelectedIds(prev => {
      const next = new Set(prev)
      if (next.has(id)) {
        next.delete(id)
      } else {
        next.add(id)
      }
      return next
    })
  }

  const unconnectedPages = pages.filter(p => !p.is_subscribed)
  const connectedPages = pages.filter(p => p.is_subscribed)
  const pagesWithForms = unconnectedPages.filter(p => p.has_leadgen_forms)

  const toggleAll = () => {
    if (selectedIds.size === pagesWithForms.length) {
      setSelectedIds(new Set())
    } else {
      setSelectedIds(new Set(pagesWithForms.map(p => p.id)))
    }
  }

  const handleSelectPages = async () => {
    if (selectedIds.size === 0) return

    setSaving(true)
    setError(null)

    try {
      const data = await saasApi.selectMetaPages(Array.from(selectedIds), connectionId)
      setResults(data.pages)
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to connect pages'
      setError(message)
      setSaving(false)
    }
  }

  const handleDisconnect = async (pageId: string) => {
    setDisconnecting(pageId)
    setError(null)
    try {
      await saasApi.disconnectMetaPage(pageId)
      // Reload pages to reflect the change
      await loadPages()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to disconnect page')
    } finally {
      setDisconnecting(null)
    }
  }

  if (loading) {
    return (
      <div className="min-h-screen bg-navy-900 flex items-center justify-center">
        <div className="text-center">
          <Loader2 className="w-12 h-12 text-cyan-500 animate-spin mx-auto mb-4" />
          <p className="text-gray-400">Loading your Facebook Pages...</p>
        </div>
      </div>
    )
  }

  // Show results after saving
  if (results) {
    const subscribed = results.filter(r => r.is_subscribed).length
    const failed = results.filter(r => !r.is_subscribed).length

    return (
      <div className="min-h-screen bg-navy-900">
        <div className="border-b border-navy-700 bg-surface/50 backdrop-blur-sm">
          <div className="max-w-2xl mx-auto px-6 py-8 text-center">
            <div className="inline-flex items-center justify-center p-3 rounded-2xl bg-emerald-500/20 mb-4">
              <CheckCircle2 className="w-8 h-8 text-emerald-400" />
            </div>
            <h1 className="text-2xl font-bold text-white mb-2">Pages Connected!</h1>
            <p className="text-gray-400">
              {subscribed} page{subscribed !== 1 ? 's' : ''} connected for lead retrieval
              {failed > 0 && `, ${failed} failed`}
            </p>
          </div>
        </div>

        <div className="max-w-2xl mx-auto px-6 py-8">
          <div className="space-y-3 mb-8">
            {results.map(r => (
              <Card key={r.page_id} className="p-4">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <Globe className="w-5 h-5 text-cyan-400" />
                    <span className="text-white font-medium">{r.page_name}</span>
                  </div>
                  {r.is_subscribed ? (
                    <Badge variant="success">Subscribed</Badge>
                  ) : (
                    <div className="text-right">
                      <Badge variant="error">Failed</Badge>
                      {r.subscription_error && (
                        <p className="text-xs text-red-400 mt-1">{r.subscription_error}</p>
                      )}
                    </div>
                  )}
                </div>
              </Card>
            ))}
          </div>

          {subscribed > 0 && (
            <div className="mb-6 p-4 bg-cyan-500/10 border border-cyan-500/20 rounded-lg flex items-start gap-3">
              <Loader2 className="w-5 h-5 text-cyan-400 animate-spin shrink-0 mt-0.5" />
              <div>
                <p className="text-cyan-300 font-medium text-sm">Importing historical leads</p>
                <p className="text-cyan-400/70 text-xs mt-0.5">
                  We're fetching existing leads from your connected pages. This may take a few minutes — leads will appear on the Leads page as they are imported.
                </p>
              </div>
            </div>
          )}

          <div className="flex gap-3">
            <Button
              variant="tertiary"
              className="flex-1"
              onClick={() => navigate('/saas/settings?tab=connections')}
            >
              Back to Connections
            </Button>
            <Button
              variant="glow"
              className="flex-1 flex items-center justify-center gap-2"
              onClick={() => navigate('/saas/meta?tab=leads?just_connected=true')}
            >
              View Leads
              <ArrowRight className="w-4 h-4" />
            </Button>
          </div>
        </div>
      </div>
    )
  }

  const allSelected = pagesWithForms.length > 0 && selectedIds.size === pagesWithForms.length

  return (
    <div className="min-h-screen bg-navy-900">
      {/* Header */}
      <div className="border-b border-navy-700 bg-surface/50 backdrop-blur-sm">
        <div className="max-w-2xl mx-auto px-6 py-8">
          <button
            onClick={() => navigate('/saas/settings?tab=connections')}
            className="flex items-center gap-1.5 text-sm text-gray-400 hover:text-white transition-colors mb-4"
          >
            <ArrowLeft className="w-4 h-4" />
            Back to Connections
          </button>
          <div className="text-center">
            <div className="inline-flex items-center justify-center p-3 rounded-2xl bg-indigo-500/20 mb-4">
              <FileText className="w-8 h-8 text-indigo-400" />
            </div>
            <h1 className="text-2xl font-bold text-white mb-2">Manage Pages</h1>
            <p className="text-gray-400">
              Connect or disconnect Facebook Pages for lead form submissions.
            </p>
          </div>
        </div>
      </div>

      {/* Content */}
      <div className="max-w-2xl mx-auto px-6 py-8">
        {error && (
          <div className="mb-6 p-4 bg-red-500/10 border border-red-500/30 rounded-lg flex items-start gap-3">
            <AlertCircle className="w-5 h-5 text-red-400 shrink-0 mt-0.5" />
            <div>
              <p className="text-red-400 font-medium">Error</p>
              <p className="text-red-300/80 text-sm">{error}</p>
            </div>
          </div>
        )}

        {pages.length === 0 ? (
          <Card className="p-8 text-center">
            <AlertCircle className="w-12 h-12 text-yellow-400 mx-auto mb-4" />
            <h3 className="text-lg font-semibold text-white mb-2">No Pages Found</h3>
            <p className="text-gray-400 mb-6">
              No Facebook Pages found for your account. Make sure you manage at least one
              Page with lead forms.
            </p>
            <Button variant="secondary" onClick={() => navigate('/saas/settings?tab=connections')}>
              Back to Connections
            </Button>
          </Card>
        ) : (
          <>
            {/* Connected Pages Section */}
            {connectedPages.length > 0 && (
              <div className="mb-8">
                <h3 className="text-sm font-medium text-gray-300 mb-3 flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                  Connected Pages ({connectedPages.length})
                </h3>
                <div className="space-y-3">
                  {connectedPages.map(page => (
                    <Card key={page.id} className="p-4 ring-1 ring-emerald-500/20 bg-emerald-500/5">
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-4">
                          <div className="w-10 h-10 rounded-lg flex items-center justify-center bg-emerald-500/20">
                            <Globe className="w-5 h-5 text-emerald-400" />
                          </div>
                          <div>
                            <h3 className="font-medium text-white">{page.name}</h3>
                            <span className="text-sm text-gray-500">ID: {page.id}</span>
                          </div>
                        </div>

                        <div className="flex items-center gap-3">
                          <div className="flex items-center gap-2">
                            {page.has_leadgen_forms && (
                              <Badge variant="success">Has Lead Forms</Badge>
                            )}
                            <Badge variant="success">Connected</Badge>
                            {page.leads_count > 0 && (
                              <span className="text-xs text-gray-500">{page.leads_count} leads</span>
                            )}
                          </div>
                          <button
                            onClick={() => handleDisconnect(page.id)}
                            disabled={disconnecting === page.id}
                            className="p-2 rounded-lg text-gray-500 hover:text-red-400 hover:bg-red-500/10 transition-colors"
                            title="Disconnect page"
                          >
                            {disconnecting === page.id ? (
                              <Loader2 className="w-4 h-4 animate-spin" />
                            ) : (
                              <Unplug className="w-4 h-4" />
                            )}
                          </button>
                        </div>
                      </div>
                    </Card>
                  ))}
                </div>
              </div>
            )}

            {/* Available Pages Section */}
            {unconnectedPages.length > 0 && (
              <div>
                <h3 className="text-sm font-medium text-gray-300 mb-3">
                  {connectedPages.length > 0 ? 'Available Pages' : 'Select Pages to Connect'}
                </h3>

                {/* Select All (only for unconnected pages with forms) */}
                {pagesWithForms.length > 1 && (
                  <div className="mb-4 flex items-center justify-between">
                    <button
                      onClick={toggleAll}
                      className="flex items-center gap-2 px-3 py-1.5 rounded-lg text-sm font-medium text-gray-300 hover:text-white hover:bg-navy-700/50 transition-colors"
                    >
                      {allSelected ? (
                        <CheckSquare className="w-4 h-4 text-cyan-400" />
                      ) : (
                        <Square className="w-4 h-4 text-gray-500" />
                      )}
                      {allSelected ? 'Deselect All' : 'Select All with Forms'}
                    </button>
                    <span className="text-sm text-gray-500">
                      {selectedIds.size} selected
                    </span>
                  </div>
                )}

                {/* Page List */}
                <div className="space-y-3 mb-8">
                  {unconnectedPages.map(page => {
                    const isSelected = selectedIds.has(page.id)
                    return (
                      <Card
                        key={page.id}
                        className={`p-4 cursor-pointer transition-all ${
                          isSelected
                            ? 'ring-2 ring-cyan-500 bg-cyan-500/10'
                            : 'hover:bg-navy-700/50'
                        }`}
                        onClick={() => togglePage(page.id)}
                      >
                        <div className="flex items-center justify-between">
                          <div className="flex items-center gap-4">
                            <div className={`w-10 h-10 rounded-lg flex items-center justify-center ${
                              isSelected ? 'bg-cyan-500/20' : 'bg-navy-700'
                            }`}>
                              {isSelected ? (
                                <CheckCircle2 className="w-5 h-5 text-cyan-400" />
                              ) : (
                                <Globe className="w-5 h-5 text-gray-400" />
                              )}
                            </div>
                            <div>
                              <h3 className="font-medium text-white">{page.name}</h3>
                              <span className="text-sm text-gray-500">ID: {page.id}</span>
                            </div>
                          </div>

                          <div className="flex items-center gap-2">
                            {page.has_leadgen_forms && (
                              <Badge variant="success">Has Lead Forms</Badge>
                            )}
                          </div>
                        </div>
                      </Card>
                    )
                  })}
                </div>

                {/* Action Buttons */}
                <div className="flex gap-3">
                  <Button
                    variant="tertiary"
                    className="flex-1"
                    onClick={() => navigate('/saas/settings?tab=connections')}
                  >
                    {connectedPages.length > 0 ? 'Back to Connections' : 'Skip for now'}
                  </Button>
                  <Button
                    variant="glow"
                    className="flex-1 flex items-center justify-center gap-2"
                    onClick={handleSelectPages}
                    disabled={selectedIds.size === 0 || saving}
                    isLoading={saving}
                  >
                    {!saving && (
                      <>
                        Connect {selectedIds.size} Page{selectedIds.size !== 1 ? 's' : ''}
                        <ArrowRight className="w-4 h-4" />
                      </>
                    )}
                  </Button>
                </div>
              </div>
            )}

            {/* All pages already connected */}
            {unconnectedPages.length === 0 && connectedPages.length > 0 && (
              <div className="text-center py-4">
                <p className="text-gray-400 text-sm mb-4">All available pages are connected.</p>
                <Button variant="glow" onClick={() => navigate('/saas/settings?tab=connections')}>
                  <ArrowRight className="w-4 h-4 mr-1.5" />
                  Back to Connections
                </Button>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  )
}
